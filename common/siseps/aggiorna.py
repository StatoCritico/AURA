"""Copia locale di SISEPS: controllo notturno delle variazioni e scaricamento (decisione dell'utente del
19/12/2026: «copia periodica, ma aggiornata ogni settimana al massimo; i dati vanno controllati ogni notte se
variati, sono aggiornati a intervalli irregolari»).

Ogni notte, per ogni ente con SISEPS attivo, e per ogni fonte (posti letto, degenze, anagrafe ospedali):

1. **controllo leggero** (2-5 richieste per fonte): anni disponibili e data di rilevazione, data dell'ultimo
   aggiornamento pubblicata da ReportER (`lastUpdateDate`), dati a livello di azienda degli ultimi due anni;
   l'impronta SHA-256 di queste informazioni si confronta con quella salvata;
2. **scaricamento** della fonte se l'impronta è cambiata, se l'ultimo scaricamento ha più di SISEPS_GIORNI
   giorni (7), se l'utente ha chiesto «Aggiorna ora» o se non c'è ancora nulla: anni più recenti
   (SISEPS_ANNI, 5), solo l'azienda dell'ente; i dati di quegli anni si sostituiscono in una transazione.

Ogni controllo lascia una riga in siseps_versioni (esito INVARIATO, SCARICATO o ERRORE, data di aggiornamento
della fonte, impronta, richieste, durata). Un errore di rete non ferma le altre fonti né gli altri enti e
lascia i dati di prima.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.models import Ente
from common.siseps import modelli as M
from common.siseps import reporter as R

log = logging.getLogger("siseps")


@dataclass
class Parametri:
    giorni: int = 7  # scaricamento completo almeno ogni N giorni
    anni: int = 5  # anni da tenere (i più recenti)
    azienda: str = ""  # SISEPS_AZIENDA: nome in ReportER o codice; vuoto = impostazioni o nome dell'ente
    ora: int = 2  # il controllo notturno parte dopo quest'ora

    @classmethod
    def da(cls, settings) -> Parametri:
        return cls(giorni=int(getattr(settings, "siseps_giorni", 7) or 0), anni=int(getattr(settings, "siseps_anni", 5) or 5),
                   azienda=(getattr(settings, "siseps_azienda", "") or "").strip(),
                   ora=int(getattr(settings, "siseps_ora", 2) or 0))  # fmt: skip


@dataclass
class Esito:
    enti: int = 0
    controlli: int = 0
    scaricate: int = 0
    errori: int = 0
    dettagli: list[str] = field(default_factory=list)


def impronta(dati: Any) -> str:
    return hashlib.sha256(json.dumps(dati, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def _normalizza(nome: str) -> str:
    return " ".join("".join(c if c.isalnum() else " " for c in (nome or "").upper()).split())


# --------------------------------------------------------------------------- azienda dell'ente

async def risolvi_azienda(client: R.ClientReporter, ente: Ente, imp: M.SisepsImpostazioni, preferita: str = "") -> tuple[str, str | None]:
    """(nome in ReportER, codice dell'anagrafe Ospedali o None). In ordine: SISEPS_AZIENDA, impostazioni
    dell'ente (Archivi → Server MCP → SISEPS), nome dell'ente («Azienda USL di Parma» → PARMA)."""
    filtri = R.aziende_e_distretti(await client.ospedali_filtri())
    codici = {v["codice"]: k for k, v in filtri.items()}
    for candidato in (preferita, imp.azienda or "", imp.azienda_codice or ""):
        c = candidato.strip()
        if not c:
            continue
        if c in codici:
            return codici[c], c
        nome = _normalizza(c)
        if nome in filtri:
            return nome, filtri[nome]["codice"]
        # aziende ospedaliere (AOSPU PARMA, IRCCS S. ORSOLA, I.O.R.): non sono nell'elenco dell'anagrafe
        # Ospedali (che è per azienda di ubicazione): il nome si prende com'è, senza codice
        return c.upper(), (imp.azienda_codice or None)
    parole = set(_normalizza(f"{ente.nome} {ente.codice}").split())
    trovate = [k for k in filtri if set(k.split()) <= parole]
    if len(trovate) == 1:
        return trovate[0], filtri[trovate[0]]["codice"]
    raise R.ErroreReporter(
        "Azienda dell'ente non riconosciuta in ReportER: indicarla in Archivi → Server MCP → SISEPS o con "
        f"SISEPS_AZIENDA (aziende sanitarie locali: {', '.join(sorted(filtri))})")


# --------------------------------------------------------------------------- controllo leggero

async def _livello_azienda(client: R.ClientReporter, s: R.Sorgente, valore: str, azienda: str) -> tuple[list, str | None]:
    contenuto = await client.report(s, valore)
    colonne, righe = R.tabella(contenuto)
    riga = next((celle for percorso, celle in righe if percorso and percorso[-1].upper() == azienda.upper()), None)
    if riga is None:
        raise R.ErroreReporter(f"Azienda «{azienda}» non presente nel report {s.codice}")
    return [colonne, riga], R.metadati(contenuto).get("lastUpdateDate")


async def controllo_leggero(client: R.ClientReporter, fonte: str, azienda: str, codice: str | None) -> tuple[str, str | None]:
    """(impronta, data di aggiornamento pubblicata) della fonte per l'azienda, con poche richieste."""
    if fonte == M.OSPEDALI:
        voci = await client.ospedali(_filtro_azienda(await client.ospedali_filtri(), azienda, codice))
        return impronta(sorted((v.get("title") or "", json.dumps(v.get("content"), sort_keys=True)) for v in voci)), None
    sorgenti = [R.POSTI_LETTO] if fonte == M.POSTI_LETTO else [R.GIORNATE, R.DIMESSI]
    parti, date = [], []
    for s in sorgenti:
        anni = await client.anni(s)
        parti.append([(a, v, e) for a, v, e in anni])
        for _anno, valore, _etichetta in anni[:2]:
            dati, data = await _livello_azienda(client, s, valore, azienda)
            parti.append(dati)
            if data:
                date.append(data)
    return impronta([parti, sorted(set(date))]), max(date, key=_data_ordinabile) if date else None


def _data_ordinabile(testo: str) -> str:
    g, m, a = (testo.split("/") + ["", "", ""])[:3]
    return f"{a}{m}{g}"


def _filtro_azienda(filtri: dict[str, Any], azienda: str, codice: str | None) -> dict[str, list[str]]:
    aziende = R.aziende_e_distretti(filtri)
    voce = aziende.get(azienda.upper())
    if voce and (codice or voce["codice"]):
        return {voce["filtro"]: [codice or voce["codice"]]}
    return {}  # azienda ospedaliera: tutta la regione, poi si tengono gli stabilimenti dell'azienda


# --------------------------------------------------------------------------- scaricamento

async def scarica_posti_letto(client: R.ClientReporter, azienda: str, anni: int) -> dict[str, Any]:
    """Posti letto dell'azienda per gli anni più recenti: due richieste per anno (presidi dell'azienda;
    tabella presidio → stabilimento → disciplina di tutta la regione, filtrata sui presidi dell'azienda)."""
    s = R.POSTI_LETTO
    righe: list[dict[str, Any]] = []
    strutture: dict[str, str] = {}  # stabilimento → presidio
    scelti = (await client.anni(s))[:anni]
    data = None
    for anno, valore, etichetta in scelti:
        presidi_c = await client.report(s, valore, percorso=[azienda], livello=R.LIVELLI_PL[0])
        presidi = {p[-1] for p, _ in R.tabella(presidi_c)[1] if p and p[-1] != R.TOTALE}
        contenuto = await client.report(s, valore, righe=R.RIGHE_PL_DETTAGLIO)
        data = data or R.metadati(contenuto).get("lastUpdateDate")
        colonne, tab = R.tabella(contenuto)
        i_dh, i_ord = R.colonna(colonne, "DAY-HOSPITAL", "DAY HOSPITAL"), R.colonna(colonne, "ORDINARIO")
        i_ds, i_tot = R.colonna(colonne, "DAY-SURGERY", "DAY SURGERY"), R.colonna(colonne, "TOTALE")
        for percorso, celle in tab:
            if len(percorso) != 3 or R.TOTALE in percorso or percorso[0] not in presidi:
                continue
            presidio, stabilimento, disc = percorso
            codice, nome = R.disciplina(disc)
            v = lambda i: R.numero(celle[i]) if i is not None and i < len(celle) else 0  # noqa: E731
            righe.append({"anno": anno, "data_rilevazione": etichetta[:10], "presidio": presidio,
                          "stabilimento": stabilimento, "disciplina_codice": codice or nome[:5], "disciplina": nome,
                          "day_hospital": v(i_dh), "ordinario": v(i_ord), "day_surgery": v(i_ds),
                          "totale": v(i_tot) if i_tot is not None else v(i_dh) + v(i_ord) + v(i_ds)})  # fmt: skip
            strutture[stabilimento] = presidio
        for p in presidi:
            strutture.setdefault(f"\x00{p}", p)  # presidi senza posti letto nell'anno: restano presidi
    return {"righe": righe, "strutture": strutture, "anni": [a for a, _, _ in scelti], "data": data}


async def _presidi_sdo(client: R.ClientReporter, azienda: str, valore: str, noti: dict[str, str]) -> dict[str, str]:
    """Stabilimento → presidio delle SDO di un anno. Le SDO non danno presidio e stabilimento nella stessa
    tabella: si parte da quelli già noti (posti letto, strutture salvate), poi i presidi con lo stesso nome
    dello stabilimento (ospedali privati), e solo per i presidi che restano una richiesta ciascuno."""
    s = R.GIORNATE
    stab_c = await client.report(s, valore, percorso=[azienda, None], livello=R.LIVELLI_SDO[1])
    stabilimenti = [p[-1] for p, _c in R.tabella(stab_c)[1] if p and p[-1] != R.TOTALE]
    pres_c = await client.report(s, valore, percorso=[azienda], livello=R.LIVELLI_SDO[0])
    presidi = [p[-1] for p, _c in R.tabella(pres_c)[1] if p and p[-1] != R.TOTALE]
    mappa = {st: noti[st] for st in stabilimenti if noti.get(st) in presidi}
    for st in stabilimenti:
        if st not in mappa and st in presidi:
            mappa[st] = st
    restanti = [p for p in presidi if p not in set(mappa.values())]
    for presidio in restanti:
        if all(st in mappa for st in stabilimenti):
            break
        st_c = await client.report(s, valore, percorso=[azienda, presidio], livello=R.LIVELLI_SDO[1])
        for st_percorso, _c in R.tabella(st_c)[1]:
            if st_percorso[-1] != R.TOTALE:
                mappa[st_percorso[-1]] = presidio
    for st in stabilimenti:
        mappa.setdefault(st, st)  # non dovrebbe succedere: lo stabilimento fa da presidio di sé stesso
    return mappa


async def _scarica_sdo(client: R.ClientReporter, s: R.Sorgente, azienda: str, valore: str,
                       stabilimenti: list[str]) -> tuple[dict, str | None]:  # fmt: skip
    """{(stabilimento, disciplina): (ordinario, day hospital)} di un anno: una richiesta per stabilimento
    (circa 10 secondi l'una: la banca dati SDO è grande)."""
    valori: dict[tuple[str, str], tuple[int, int]] = {}
    data = None
    for stabilimento in stabilimenti:
        d_c = await client.report(s, valore, percorso=[azienda, None, stabilimento], livello=R.LIVELLI_SDO[2])
        data = data or R.metadati(d_c).get("lastUpdateDate")
        colonne, tab = R.tabella(d_c)
        i_ord, i_dh = R.colonna(colonne, "DEGENZA ORDINARIA", "ORDINARIO"), R.colonna(colonne, "DAY-HOSPITAL", "DAY HOSPITAL")
        for d_percorso, celle in tab:
            disc = d_percorso[-1]
            if disc == R.TOTALE:
                continue
            v = lambda i: R.numero(celle[i]) if i is not None and i < len(celle) else 0  # noqa: E731
            valori[(stabilimento, disc)] = (v(i_ord), v(i_dh))
    return valori, data


async def scarica_degenze(client: R.ClientReporter, azienda: str, anni: int, *, noti: dict[str, str] | None = None,
                          solo_anni: set[int] | None = None) -> dict[str, Any]:  # fmt: skip
    """Giornate (accessi in DH) e dimessi dell'azienda per stabilimento e disciplina di dimissione.
    [noti]: stabilimento → presidio già noti; [solo_anni]: scarica solo questi tra gli anni scelti."""
    scelti = [x for x in (await client.anni(R.GIORNATE))[:anni] if solo_anni is None or x[0] in solo_anni]
    righe: list[dict[str, Any]] = []
    strutture: dict[str, str] = {}
    noti = dict(noti or {})
    data = None
    for anno, valore, etichetta in scelti:
        mappa = await _presidi_sdo(client, azienda, valore, noti)
        noti.update(mappa)
        giornate, d1 = await _scarica_sdo(client, R.GIORNATE, azienda, valore, list(mappa))
        dimessi, d2 = await _scarica_sdo(client, R.DIMESSI, azienda, valore, list(mappa))
        data = data or d1 or d2
        for chiave in sorted(set(giornate) | set(dimessi)):
            stabilimento, disc = chiave
            codice, nome = R.disciplina(disc)
            g, d = giornate.get(chiave, (0, 0)), dimessi.get(chiave, (0, 0))
            righe.append({"anno": anno, "provvisorio": "provvisori" in etichetta.lower(), "presidio": mappa[stabilimento],
                          "stabilimento": stabilimento, "disciplina_codice": codice or nome[:5], "disciplina": nome,
                          "giornate_ordinario": g[0], "accessi_dh": g[1], "dimessi_ordinario": d[0],
                          "dimessi_dh": d[1]})  # fmt: skip
            strutture[stabilimento] = mappa[stabilimento]
    return {"righe": righe, "strutture": strutture, "anni": [a for a, _, _ in scelti], "data": data}


async def scarica_ospedali(client: R.ClientReporter, azienda: str, codice: str | None) -> dict[str, Any]:
    """Anagrafe Ospedali dell'azienda con il distretto di ogni stabilimento (una richiesta per distretto)."""
    filtri = await client.ospedali_filtri()
    voci = await client.ospedali(_filtro_azienda(filtri, azienda, codice))
    ospedali = {o["nome"]: o for o in (R.ospedale(v) for v in voci) if o["nome"]}
    info = R.aziende_e_distretti(filtri).get(azienda.upper())
    if info and _filtro_azienda(filtri, azienda, codice):
        for d_codice, d_nome in info["distretti"].items():
            for v in await client.ospedali({info["filtro"]: [codice or info["codice"]], info["filtro_distretto"]: [d_codice]}):
                o = ospedali.get(R.pulisci(v.get("title")))
                if o is not None:
                    o["distretto_codice"], o["distretto"] = d_codice, d_nome
    return {"ospedali": ospedali}


# --------------------------------------------------------------------------- salvataggio

async def _sostituisci(db: AsyncSession, modello, ente_id: str, anni: list[int], righe: list[dict], versione_id: int) -> None:
    if anni:
        await db.execute(delete(modello).where(modello.ente_id == ente_id, modello.anno.in_(anni)))
    for r in righe:
        db.add(modello(ente_id=ente_id, versione_id=versione_id, **r))


async def salva_strutture(db: AsyncSession, ente_id: str, *, stabilimenti: dict[str, str] | None = None,
                          ospedali: dict[str, dict] | None = None, adesso: datetime | None = None) -> int:  # fmt: skip
    """Presidi e stabilimenti (da posti letto e SDO) e dati dell'anagrafe Ospedali. Le strutture che non
    compaiono più restano (con gli abbinamenti) ma `attiva` = FALSE solo quando arriva un elenco completo."""
    adesso = adesso or M.adesso()
    esistenti = {(s.livello, s.nome): s for s in (await db.scalars(
        select(M.SisepsStruttura).where(M.SisepsStruttura.ente_id == ente_id))).all()}  # fmt: skip
    nuove = 0

    def prendi(livello: str, nome: str) -> M.SisepsStruttura:
        nonlocal nuove
        s = esistenti.get((livello, nome))
        if s is None:
            s = M.SisepsStruttura(ente_id=ente_id, livello=livello, nome=nome, attiva=True, prima_vista=adesso,
                                  ultima_vista=adesso, pubblica=R.pubblica(nome))  # fmt: skip
            db.add(s)
            esistenti[(livello, nome)] = s
            nuove += 1
        s.ultima_vista, s.attiva = adesso, True
        return s

    for stabilimento, presidio in (stabilimenti or {}).items():
        p = prendi(M.PRESIDIO, presidio)
        if not stabilimento.startswith("\x00"):
            st = prendi(M.STABILIMENTO, stabilimento)
            st.presidio = presidio
            if st.pubblica is None:
                st.pubblica = R.pubblica(stabilimento)
            if p.pubblica is None:
                p.pubblica = st.pubblica
    for nome, o in (ospedali or {}).items():
        st = esistenti.get((M.STABILIMENTO, nome))
        if st is None:
            continue  # stabilimento senza ricoveri né posti letto (es. poliambulatori): non serve
        for campo in ("tipo", "pubblica", "indirizzo", "cap", "comune", "provincia", "telefono", "distretto_codice", "distretto"):
            if o.get(campo) is not None:
                setattr(st, campo, o[campo])
        p = esistenti.get((M.PRESIDIO, st.presidio or ""))
        if p is not None and o.get("pubblica") is not None:
            p.pubblica = o["pubblica"]
    return nuove


# --------------------------------------------------------------------------- giro

async def enti_serviti(db: AsyncSession, preferito: str = "") -> list[Ente]:
    """Enti con SISEPS: quelli con le impostazioni attive; se nessuno le ha ancora, l'ente indicato
    (SISEPS_MCP_ENTE o NOCOBASE_ENTE) o l'unico ente attivo."""
    righe = (await db.execute(select(Ente, M.SisepsImpostazioni).outerjoin(
        M.SisepsImpostazioni, M.SisepsImpostazioni.ente_id == Ente.id).where(Ente.attivo.is_(True)))).all()  # fmt: skip
    if any(imp is not None for _e, imp in righe):
        return [e for e, imp in righe if imp is not None and imp.attivo]
    if preferito:
        return [e for e, _imp in righe if e.codice == preferito]
    return [e for e, _imp in righe] if len(righe) == 1 else []


def dovuto(imp: M.SisepsImpostazioni | None, adesso: datetime, ora: int) -> bool:
    """Vero se per l'ente tocca un giro: «Aggiorna ora» o controllo notturno non ancora fatto oggi."""
    if imp is not None and not imp.attivo:
        return False
    if imp is not None and imp.richiesto_il is not None:
        return True
    if adesso.hour < ora:
        return False
    return imp is None or imp.ultima_verifica is None or imp.ultima_verifica.date() < adesso.date()


async def aggiorna_ente(sessioni: async_sessionmaker[AsyncSession], ente_id: str, client: R.ClientReporter,
                        par: Parametri, *, adesso: Callable[[], datetime] = M.adesso, forza: bool = False,
                        dopo_strutture: Callable[[str], Any] | None = None) -> Esito:  # fmt: skip
    """Controllo (e scaricamento se serve) di tutte le fonti per un ente."""
    esito = Esito(enti=1)
    async with sessioni() as db:
        ente = await db.get(Ente, ente_id)
        imp = await M.impostazioni(db, ente_id, crea=True)
        richiesto = imp.richiesto_il is not None
        imp.in_corso_dal, imp.richiesto_il = adesso(), None
        try:
            azienda, codice = await risolvi_azienda(client, ente, imp, par.azienda)
        except R.ErroreReporter as e:
            imp.in_corso_dal, imp.ultima_verifica, imp.esito, imp.messaggio = None, adesso(), M.ERRORE, str(e)[:2000]
            db.add(M.SisepsVersione(ente_id=ente_id, fonte="azienda", esito=M.ERRORE, messaggio=str(e)[:2000],
                                    controllato_il=adesso()))  # fmt: skip
            await db.commit()
            esito.errori += 1
            esito.dettagli.append(str(e))
            return esito
        imp.azienda, imp.azienda_codice = azienda, codice or imp.azienda_codice
        anni = max(1, int(imp.anni or par.anni))
        stato: dict[str, Any] = dict(imp.stato or {})
        await db.commit()

    variate = False
    for fonte in M.FONTI:
        inizio, prima = time.monotonic(), client.richieste
        voce = dict(stato.get(fonte) or {})
        versione = {"fonte": fonte, "controllato_il": adesso()}
        try:
            nuova, data = await controllo_leggero(client, fonte, azienda, codice)
            esito.controlli += 1
            scaricato = _data(voce.get("scaricato_il"))
            motivo = ("richiesto" if (richiesto or forza) else "primo" if scaricato is None
                      else "variato" if nuova != voce.get("impronta")
                      else "settimanale" if par.giorni and adesso() - scaricato >= timedelta(days=par.giorni)
                      else "strutture" if fonte == M.OSPEDALI and esito.scaricate  # dettagli dei nuovi stabilimenti
                      else None)  # fmt: skip
            voce.update(verificato_il=adesso().isoformat(), data_aggiornamento=data or voce.get("data_aggiornamento"))
            if nuova != voce.get("impronta") and voce.get("impronta"):
                voce["variato_il"] = adesso().isoformat()
                variate = True
            if motivo is None:
                versione.update(esito=M.INVARIATO, impronta=nuova, data_aggiornamento=data)
            else:
                async with sessioni() as db:
                    riga = M.SisepsVersione(ente_id=ente_id, fonte=fonte, esito=M.SCARICATO, motivo=motivo,
                                            impronta=nuova, data_aggiornamento=data, controllato_il=adesso())  # fmt: skip
                    db.add(riga)
                    await db.flush()
                    n, anni_scaricati = await _scarica_e_salva(db, client, fonte, ente_id, azienda, codice, anni, riga.id,
                                                           motivo)
                    riga.righe, riga.anni = n, ",".join(map(str, anni_scaricati)) or None
                    riga.richieste, riga.durata_ms = client.richieste - prima, int((time.monotonic() - inizio) * 1000)
                    await db.commit()
                voce.update(impronta=nuova, scaricato_il=adesso().isoformat(), anni=anni_scaricati, righe=n)
                esito.scaricate += 1
                esito.dettagli.append(f"{fonte}: scaricata ({motivo}, {n} righe)")
                versione = None
            voce.update(esito=M.SCARICATO if versione is None else M.INVARIATO, messaggio=None)
        except R.ErroreReporter as e:
            esito.errori += 1
            esito.dettagli.append(f"{fonte}: {e}")
            voce.update(verificato_il=adesso().isoformat(), esito=M.ERRORE, messaggio=str(e)[:500])
            versione.update(esito=M.ERRORE, messaggio=str(e)[:2000])
            log.warning("SISEPS %s: %s", fonte, e)
        if versione is not None:
            versione.update(richieste=client.richieste - prima, durata_ms=int((time.monotonic() - inizio) * 1000))
            async with sessioni() as db:
                db.add(M.SisepsVersione(ente_id=ente_id, **versione))
                await db.commit()
        stato[fonte] = voce

    async with sessioni() as db:
        imp = await M.impostazioni(db, ente_id, crea=True)
        imp.stato, imp.in_corso_dal, imp.ultima_verifica = stato, None, adesso()
        if variate:
            imp.ultima_variazione = adesso()
        if esito.scaricate:
            imp.ultimo_scaricamento = adesso()
        imp.esito = M.ERRORE if esito.errori else (M.SCARICATO if esito.scaricate else M.INVARIATO)
        imp.messaggio = "; ".join(esito.dettagli)[:2000] or None
        await db.commit()
    if esito.scaricate and dopo_strutture is not None:
        try:
            await dopo_strutture(ente_id)
        except Exception:  # noqa: BLE001 - le proposte di abbinamento non devono rompere il giro
            log.exception("SISEPS: proposta di abbinamento alle sedi non riuscita")
    return esito


def _data(testo: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(testo) if testo else None
    except ValueError:
        return None


async def _scarica_e_salva(db: AsyncSession, client: R.ClientReporter, fonte: str, ente_id: str, azienda: str,
                           codice: str | None, anni: int, versione_id: int, motivo: str = "") -> tuple[int, list[int]]:  # fmt: skip
    if fonte == M.POSTI_LETTO:
        dati = await scarica_posti_letto(client, azienda, anni)
        await _sostituisci(db, M.SisepsPostiLetto, ente_id, dati["anni"], dati["righe"], versione_id)
        await salva_strutture(db, ente_id, stabilimenti=dati["strutture"])
        return len(dati["righe"]), dati["anni"]
    if fonte == M.DEGENZE:
        noti = {s.nome: s.presidio for s in (await db.scalars(select(M.SisepsStruttura).where(
            M.SisepsStruttura.ente_id == ente_id, M.SisepsStruttura.livello == M.STABILIMENTO))).all() if s.presidio}
        solo = None
        if motivo not in ("primo", "richiesto"):
            # le SDO sono lente (una richiesta per stabilimento, circa 10 s): fuori dal primo scaricamento e da
            # «Aggiorna ora» si riscaricano gli ultimi due anni (quelli che cambiano) e gli anni che mancano
            presenti = set((await db.scalars(select(M.SisepsDegenza.anno).where(
                M.SisepsDegenza.ente_id == ente_id).distinct())).all())  # fmt: skip
            disponibili = [a for a, _v, _e in (await client.anni(R.GIORNATE))[:anni]]
            solo = set(disponibili[:2]) | {a for a in disponibili if a not in presenti}
        dati = await scarica_degenze(client, azienda, anni, noti=noti, solo_anni=solo)
        await _sostituisci(db, M.SisepsDegenza, ente_id, dati["anni"], dati["righe"], versione_id)
        await salva_strutture(db, ente_id, stabilimenti=dati["strutture"])
        return len(dati["righe"]), dati["anni"]
    dati = await scarica_ospedali(client, azienda, codice)
    await db.flush()
    await salva_strutture(db, ente_id, ospedali=dati["ospedali"])
    return len(dati["ospedali"]), []


async def giro(sessioni: async_sessionmaker[AsyncSession], settings, *, client: R.ClientReporter | None = None,
               adesso: Callable[[], datetime] = M.adesso, preferito: str = "",
               dopo_strutture: Callable[[str], Any] | None = None) -> Esito:  # fmt: skip
    """Giro di tutti gli enti a cui tocca (dovuto): lo chiama il worker ogni minuto."""
    par = Parametri.da(settings)
    totale = Esito()
    if par.giorni <= 0:
        return totale
    async with sessioni() as db:
        enti = await enti_serviti(db, preferito)
        da_fare = [e.id for e in enti if dovuto(await M.impostazioni(db, e.id), adesso(), par.ora)]
    if not da_fare:
        return totale
    proprio = client is None
    client = client or R.ClientReporter(base=getattr(settings, "siseps_url", R.BASE),
                                        pausa=float(getattr(settings, "siseps_pausa_secondi", 0.3)),
                                        timeout=float(getattr(settings, "siseps_timeout", 90.0)))  # fmt: skip
    try:
        for ente_id in da_fare:
            e = await aggiorna_ente(sessioni, ente_id, client, par, adesso=adesso, dopo_strutture=dopo_strutture)
            totale.enti += 1
            totale.controlli += e.controlli
            totale.scaricate += e.scaricate
            totale.errori += e.errori
            totale.dettagli += e.dettagli
    finally:
        if proprio:
            await client.chiudi()
    return totale
