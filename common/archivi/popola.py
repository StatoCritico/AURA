"""Archivi → «Popola da banche dati»: comuni (ISTAT), catasto (Zornade), contratti e operatori
(BDNCP di ANAC) confrontati con le tabelle REALI dei dati prima di importarli. Le sedi vengono
dal censimento MEF (common/archivi/mef.py), che segue lo stesso schema.

Schema (come il censimento MEF): il worker scarica dalla fonte e salva le righe nella tabella di
appoggio `popola_dati` (una tipologia alla volta, sostituendo lo scaricamento precedente); l'API
confronta con le tabelle dei dati per chiave naturale normalizzata e mostra l'anteprima:
- **nuovi**: chiave assente nelle tabelle dei dati, si possono importare;
- **uguali**: già presenti con gli stessi dati, non si toccano;
- **diversi**: già presenti con campi che cambiano (prima → dopo), si aggiornano solo se scelti.
Chiavi: codice ISTAT del comune; comune/foglio/particella/subalterno; CIG; codice fiscale o
partita IVA. Le POSIZIONI (indirizzario ANNCSU, common/archivi/anncsu.py) sono diverse: il worker
abbina già ogni sede al civico e salva una riga per sede (chiave: id della sede); l'anteprima la
confronta con le coordinate attuali e l'importazione scrive solo latitudine e longitudine. Le righe già chiuse (valido_al) contano come presenti: mai doppioni, e mai
cancellazioni; le righe nuove hanno origine "aura" (common/dati_ente/scrittura.py).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import String, delete, func, select, type_coerce
from sqlalchemy.ext.asyncio import AsyncSession

from common.archivi import anncsu
from common.anac import confronto as _anac
from common.anac.modelli import AnacCig, AnacImpostazioni
from common.archivi.anac import norma_cf, operatori_da_contratti
from common.archivi.modelli import DatoPopola
from common.dati_ente import scrittura
from common.contratti.cig import sistema_cig
from common.dati_ente.db import colonne_tabella
from common.dati_ente.modelli import Ambito, Catasto, Cig, Comune, Contratto, Operatore, Sede

COMUNI, CATASTO, CONTRATTI, OPERATORI = "COMUNI", "CATASTO", "CONTRATTI", "OPERATORI"
POSIZIONI = "POSIZIONI"  # coordinate delle sedi dall'indirizzario ANNCSU (una riga per sede)
TIPOLOGIE = (COMUNI, POSIZIONI, CATASTO, CONTRATTI, OPERATORI)
CATEGORIA_DA_OGGETTO = {"LAVORI": "L", "FORNITURE": "F", "SERVIZI": "S"}


# --- normalizzazione ---------------------------------------------------------------------


def norma_testo(v: Any) -> str:
    """Maiuscole senza accenti né punteggiatura, spazi singoli ("S.r.l." = "SRL")."""
    t = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().upper()
    t = re.sub(r"[^A-Z0-9 ]+", "", re.sub(r"[.'’`]", "", t))
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9]+", " ", t)).strip()


def norma_istat(v: Any) -> str:
    cifre = re.sub(r"\D", "", str(v or ""))
    return cifre.zfill(6) if cifre else ""


def norma_codice(v: Any) -> str:
    """Foglio, particella, subalterno: maiuscole, senza spazi e senza zeri iniziali."""
    t = re.sub(r"\s+", "", str(v or "")).upper()
    return re.sub(r"^0+(?=[0-9A-Z])", "", t)


def chiave_catasto(comune_id: Any, foglio: Any, particella: Any, subalterno: Any = None) -> str:
    return "|".join((str(comune_id or ""), norma_codice(foglio), norma_codice(particella), norma_codice(subalterno)))


def _data(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _numero(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


# --- tabella di appoggio -----------------------------------------------------------------


async def salva(db: AsyncSession, ente_id: str, tipologia: str, righe: dict[str, dict[str, Any]], fonte: str | None,
                lavoro_id: str | None = None) -> int:  # fmt: skip
    """Sostituisce le righe scaricate della tipologia con quelle date ({chiave: dati})."""
    await db.execute(delete(DatoPopola).where(DatoPopola.ente_id == ente_id, DatoPopola.tipologia == tipologia))
    for chiave, dati in righe.items():
        db.add(DatoPopola(ente_id=ente_id, tipologia=tipologia, chiave=chiave[:120], dati=dati,
                          fonte=(fonte or "")[:500] or None, lavoro_id=lavoro_id))  # fmt: skip
    await db.flush()
    return len(righe)


async def righe(db: AsyncSession, ente_id: str, tipologia: str) -> list[DatoPopola]:
    q = select(DatoPopola).where(DatoPopola.ente_id == ente_id, DatoPopola.tipologia == tipologia).order_by(DatoPopola.id)
    return list((await db.scalars(q)).all())


async def riepilogo(db: AsyncSession, ente_id: str) -> dict[str, dict[str, Any]]:
    q = (select(DatoPopola.tipologia, func.count(), func.max(DatoPopola.scaricato_il), func.max(DatoPopola.fonte))
         .where(DatoPopola.ente_id == ente_id).group_by(DatoPopola.tipologia))
    esito = {t: {"righe": 0, "scaricato_il": None, "fonte": None} for t in TIPOLOGIE}
    for tipologia, n, quando, fonte in (await db.execute(q)).all():
        esito[tipologia] = {"righe": n, "scaricato_il": quando.isoformat() if quando else None, "fonte": fonte}
    return esito


# --- confronto generico ------------------------------------------------------------------


def confronto(fonte: list[dict[str, Any]], presenti: dict[str, dict[str, Any]], campi: dict[str, str]) -> dict[str, Any]:
    """`fonte`: voci {chiave, descrizione, valori: {campo: valore}, ...};
    `presenti`: {chiave: {id, descrizione, valori}};
    `campi`: {campo: "sovrascrivi" | "completa"} — "completa" propone il valore solo se nelle tabelle dei dati manca.
    Restituisce nuovi, uguali, diversi (con le differenze {campo: [prima, dopo]})."""
    nuovi, uguali, diversi = [], [], []
    viste: set[str] = set()
    for v in fonte:
        if v["chiave"] in viste:  # doppioni nella fonte: uno solo
            continue
        viste.add(v["chiave"])
        p = presenti.get(v["chiave"])
        if p is None:
            nuovi.append(v)
            continue
        diff = {}
        for campo, modo in campi.items() if not p.get("solo_presenza") else ():
            dopo, prima = v["valori"].get(campo), p["valori"].get(campo)
            if dopo in (None, ""):
                continue
            if modo == "completa" and prima not in (None, ""):
                continue
            uguale = (_numero(prima) == _numero(dopo)) if isinstance(dopo, (int, float)) and not isinstance(dopo, bool) \
                else norma_testo(prima) == norma_testo(dopo)
            if not uguale:
                diff[campo] = [prima if not isinstance(prima, Decimal) else float(prima), dopo]
        voce = {**v, "id": p["id"], "presente": p["descrizione"]}
        (diversi if diff else uguali).append(voce | ({"differenze": diff} if diff else {}))
    return {"nuovi": nuovi, "uguali": uguali, "diversi": diversi, "totale": len(viste)}


def _sintesi(r: dict[str, Any], cosa: str) -> str:
    return (f"{cosa}: {len(r['nuovi'])} nuovi, {len(r['diversi'])} già presenti ma diversi, "
            f"{len(r['uguali'])} già presenti uguali (su {r['totale']})")


def _scelte(valore: list[str] | str | None, voci: list[dict]) -> set[str]:
    if valore in ("tutti", "tutte"):
        return {v["chiave"] for v in voci}
    return set(valore or [])


# --- comuni (ISTAT) -----------------------------------------------------------------------


async def _ambiti(dbn: AsyncSession) -> list[dict[str, Any]]:
    q = (await scrittura.seleziona(dbn, Ambito)).order_by(Ambito.numero)
    return [{"id": a.id, "numero": a.numero, "nome": a.nome} for a in (await dbn.scalars(q)).all()]


async def confronta_comuni(db: AsyncSession, dbn: AsyncSession, ente_id: str, province: list[str] | None) -> dict[str, Any]:
    """Comuni ISTAT delle province scelte (sigle) confrontati con la tabella comuni per codice ISTAT."""
    scelte = {p.strip().upper() for p in province or [] if p.strip()}
    fonte = []
    for d in await righe(db, ente_id, COMUNI):
        r = d.dati
        if r.get("provincia") not in scelte:
            continue
        fonte.append({"chiave": norma_istat(r["codice_istat"]), "descrizione": f"{r['denominazione']} ({r['provincia']})",
                      "valori": {"denominazione": r["denominazione"], "provincia": r["provincia"]},
                      "regione": r.get("regione")})  # fmt: skip
    reali = (await dbn.scalars(await scrittura.seleziona(dbn, Comune, anche_chiusi=True))).all()
    presenti = {norma_istat(c.codice_istat): {"id": c.id, "descrizione": f"{c.denominazione} ({c.provincia or '—'})",
                                              "valori": {"denominazione": c.denominazione, "provincia": c.provincia}}
                for c in reali if c.codice_istat}  # fmt: skip
    r = confronto(fonte, presenti, {"denominazione": "sovrascrivi", "provincia": "sovrascrivi"})
    # ambito proposto per i comuni nuovi: il più frequente fra i comuni già presenti della provincia
    per_provincia: dict[str, Counter] = {}
    for c in reali:
        if c.provincia and c.ambito_id:
            per_provincia.setdefault(c.provincia.upper(), Counter())[c.ambito_id] += 1
    ambito_provincia = {p: (per_provincia[p].most_common(1)[0][0] if p in per_provincia else None) for p in sorted(scelte)}
    for v in r["nuovi"]:
        v["ambito_id"] = ambito_provincia.get(v["valori"]["provincia"])
    r |= {"province": sorted(scelte), "ambiti": await _ambiti(dbn), "ambito_provincia": ambito_provincia}
    r["messaggio"] = _sintesi(r, "Comuni") if scelte else "Scegliere almeno una provincia"
    return r


async def applica_comuni(db, dbn, ente_id: str, utente: str | None, parametri: dict[str, Any]) -> dict[str, int]:
    r = await confronta_comuni(db, dbn, ente_id, parametri.get("province"))
    ambiti_validi = {a["id"] for a in r["ambiti"]}
    per_provincia = {str(k).upper(): v for k, v in (parametri.get("ambiti") or {}).items()}
    inseriti = saltati = 0
    for v in r["nuovi"]:
        if v["chiave"] not in _scelte(parametri.get("nuovi"), r["nuovi"]):
            continue
        ambito = per_provincia.get(v["valori"]["provincia"], v.get("ambito_id"))
        if ambito not in ambiti_validi:
            saltati += 1  # l'ambito è obbligatorio nelle tabelle dei dati
            continue
        await scrittura.inserisci(dbn, Comune, utente, {
            "codice_istat": v["chiave"], "denominazione": v["valori"]["denominazione"][:100],
            "provincia": (v["valori"]["provincia"] or "")[:2] or None, "ambito_id": ambito,
            "note": "Da ISTAT, elenco dei comuni italiani"})  # fmt: skip
        inseriti += 1
    aggiornati = await _aggiorna(dbn, Comune, r["diversi"], parametri.get("aggiorna"), utente, "ISTAT",
                                 {"denominazione": 100, "provincia": 2})  # fmt: skip
    return {"inseriti": inseriti, "aggiornati": aggiornati, "saltati": saltati}


async def _aggiorna(dbn: AsyncSession, modello, diversi: list[dict], scelte, utente: str | None, fonte: str,
                    lunghezze: dict[str, int] | None = None) -> int:  # fmt: skip
    """Aggiorna le righe diverse scelte con i valori della fonte (nota aggiunta, modificato_da)."""
    aggiornati = 0
    for v in diversi:
        if v["chiave"] not in _scelte(scelte, diversi):
            continue
        o = await scrittura.leggi(dbn, modello, v["id"])
        if o is None:
            continue
        for campo, (_prima, dopo) in v["differenze"].items():
            if isinstance(dopo, str) and lunghezze and campo in lunghezze:
                dopo = dopo[: lunghezze[campo]]
            setattr(o, campo, Decimal(str(dopo)) if isinstance(dopo, float) else dopo)
        nota = f"Da {fonte}: {', '.join(v['differenze'])}"
        if hasattr(o, "note"):
            o.note = f"{o.note} | {nota}" if o.note else nota
        scrittura.segna_modifica(o, utente)
        aggiornati += 1
    await dbn.flush()
    return aggiornati


# --- catasto (Zornade) --------------------------------------------------------------------


def righe_catasto(particelle: list[dict[str, Any]], comune_id: int, comune: str) -> dict[str, dict[str, Any]]:
    """Particelle di Zornade del comune richiesto (la ricerca per nome è approssimata: si tengono
    solo quelle con lo stesso nome di comune, se la risposta lo indica)."""
    esito = {}
    for p in particelle:
        if p.get("comune") and norma_testo(p["comune"]) != norma_testo(comune):
            continue
        esito[chiave_catasto(comune_id, p["foglio"], p["particella"])] = p | {"comune_id": comune_id, "comune": comune}
    return esito


async def confronta_catasto(db: AsyncSession, dbn: AsyncSession, ente_id: str, sede_id: int | None = None) -> dict[str, Any]:
    """Particelle scaricate confrontate con la tabella catasto per comune/foglio/particella/subalterno
    (le particelle della cartografia non hanno subalterno). Una particella già presente con i soli
    subalterni dei fabbricati conta come presente. La superficie si propone solo se manca."""
    sedi = {s.id: s for s in (await dbn.scalars(await scrittura.seleziona(dbn, Sede, anche_chiusi=True))).all()}
    unita = (await dbn.scalars(await scrittura.seleziona(dbn, Catasto, anche_chiusi=True))).all()
    presenti, per_particella = {}, {}
    for u in unita:
        comune_id = u.comune_catastale_id or (sedi[u.sede_id].comune_id if u.sede_id in sedi else None)
        sede = sedi.get(u.sede_id)
        descr = f"{sede.codice if sede else u.sede_id} – fg {u.foglio} part {u.particella}" + (
            f" sub {u.subalterno}" if u.subalterno else "")
        k = chiave_catasto(comune_id, u.foglio, u.particella, u.subalterno)
        presenti[k] = {"id": u.id, "descrizione": descr,
                       "valori": {"superficie_catastale_mq": u.superficie_catastale_mq}}  # fmt: skip
        per_particella.setdefault(chiave_catasto(comune_id, u.foglio, u.particella), descr)
    fonte = []
    for d in await righe(db, ente_id, CATASTO):
        p = d.dati
        k = d.chiave
        voce = {"chiave": k, "descrizione": f"{p['comune']} fg {p['foglio']} part {p['particella']}"
                + (f" ({p['area_m2']:.0f} m²)" if p.get("area_m2") else ""),
                "valori": {"superficie_catastale_mq": _numero(p.get("area_m2"))}, "particella": p}  # fmt: skip
        if k not in presenti and k in per_particella:
            # presente con i subalterni dei fabbricati: uguale, niente da aggiornare
            presenti[k] = {"id": None, "descrizione": f"{per_particella[k]} (unità urbane)", "valori": {},
                           "solo_presenza": True}
        fonte.append(voce)
    r = confronto(fonte, presenti, {"superficie_catastale_mq": "completa"})
    r["sede_id"] = sede_id
    r["sede"] = f"{sedi[sede_id].codice} – {sedi[sede_id].denominazione}" if sede_id in sedi else None
    r["messaggio"] = _sintesi(r, "Particelle")
    return r


async def applica_catasto(db, dbn, ente_id: str, utente: str | None, parametri: dict[str, Any]) -> dict[str, int]:
    sede_id = parametri.get("sede_id")
    r = await confronta_catasto(db, dbn, ente_id, sede_id)
    scelte = _scelte(parametri.get("nuovi"), r["nuovi"])
    if scelte and r["sede"] is None:
        raise ValueError("Per le particelle nuove scegliere la sede a cui appartengono")
    inseriti = 0
    for v in r["nuovi"]:
        if v["chiave"] not in scelte:
            continue
        p = v["particella"]
        await scrittura.inserisci(dbn, Catasto, utente, {
            "sede_id": sede_id, "comune_catastale_id": p["comune_id"], "foglio": str(p["foglio"])[:10],
            "particella": str(p["particella"])[:10], "subalterno": None, "principale": False,
            "superficie_catastale_mq": Decimal(str(round(p["area_m2"], 2))) if p.get("area_m2") else None,
            "note": f"Da Zornade (cartografia catastale AdE), fid {p.get('fid')}; superficie geometrica"})  # fmt: skip
        inseriti += 1
    aggiornati = await _aggiorna(dbn, Catasto, r["diversi"], parametri.get("aggiorna"), utente,
                                 "Zornade (superficie geometrica della cartografia AdE)")  # fmt: skip
    return {"inseriti": inseriti, "aggiornati": aggiornati, "saltati": 0}


# --- operatori (ANAC) ---------------------------------------------------------------------


async def _indice_operatori(dbn: AsyncSession) -> tuple[dict[str, Operatore], list[Operatore]]:
    reali = list((await dbn.scalars(await scrittura.seleziona(dbn, Operatore, anche_chiusi=True))).all())
    indice: dict[str, Operatore] = {}
    for o in reali:
        for cf in (o.partita_iva, o.codice_fiscale):
            if cf and norma_cf(cf):
                indice.setdefault(norma_cf(cf), o)
    return indice, reali


async def confronta_operatori(db: AsyncSession, dbn: AsyncSession, ente_id: str) -> dict[str, Any]:
    """Aggiudicatari ANAC confrontati con gli operatori per codice fiscale o partita IVA."""
    indice, _ = await _indice_operatori(dbn)
    fonte, presenti = [], {}
    da_copia = await copia_anac(db, ente_id) is not None
    voci = list((await _operatori_da_copia(db, dbn, ente_id)).values()) if da_copia else \
        [d.dati for d in await righe(db, ente_id, OPERATORI)]
    for o in voci:
        k = norma_cf(o["codice_fiscale"])
        fonte.append({"chiave": k, "descrizione": f"{o['denominazione']} ({k})",
                      "valori": {"denominazione": o["denominazione"], "partita_iva": o.get("partita_iva"),
                                 "codice_fiscale": o["codice_fiscale"] if len(o["codice_fiscale"]) <= 16 else None},
                      "tipo": o.get("tipo"), "cig": o.get("cig") or []})  # fmt: skip
        if k in indice:
            p = indice[k]
            presenti[k] = {"id": p.id, "descrizione": f"{p.denominazione} ({p.partita_iva or p.codice_fiscale})",
                           "valori": {"denominazione": p.denominazione, "partita_iva": p.partita_iva,
                                      "codice_fiscale": p.codice_fiscale}}  # fmt: skip
    r = confronto(fonte, presenti, {"denominazione": "sovrascrivi", "partita_iva": "completa", "codice_fiscale": "completa"})
    r["messaggio"] = _sintesi(r, "Operatori")
    r["da_copia"] = da_copia  # con la copia i nuovi si scelgono uno per uno
    return r


async def applica_operatori(db, dbn, ente_id: str, utente: str | None, parametri: dict[str, Any]) -> dict[str, int]:
    r = await confronta_operatori(db, dbn, ente_id)
    inseriti = 0
    for v in r["nuovi"]:
        if v["chiave"] not in _scelte(parametri.get("nuovi"), r["nuovi"]):
            continue
        val = v["valori"]
        await scrittura.inserisci(dbn, Operatore, utente, {
            "denominazione": val["denominazione"][:200], "tipo": v.get("tipo") or "impresa",
            "partita_iva": val.get("partita_iva"), "codice_fiscale": val.get("codice_fiscale"),
            "note": f"Da ANAC (BDNCP), aggiudicatario dei CIG {', '.join(v['cig'][:10])}"})  # fmt: skip
        inseriti += 1
    aggiornati = await _aggiorna(dbn, Operatore, r["diversi"], parametri.get("aggiorna"), utente, "ANAC (BDNCP)",
                                 {"denominazione": 200, "codice_fiscale": 16, "partita_iva": 11})  # fmt: skip
    return {"inseriti": inseriti, "aggiornati": aggiornati, "saltati": 0}


# --- contratti (ANAC) ---------------------------------------------------------------------


def oggetto_breve(testo: str) -> str:
    """Oggetto breve per la cartella (es. "Manutenzione del verde Ospedale" -> "ManutenzioneVerdeOspedale"),
    al massimo 40 caratteri, senza parole vuote."""
    vuote = {"DI", "DEL", "DELLA", "DELLE", "DEI", "DEGLI", "E", "PER", "IL", "LA", "LE", "LO", "GLI", "I", "A", "AL",
             "ALLA", "AI", "DA", "IN", "CON", "SU", "UN", "UNA", "NEL", "NELLA", "AFFIDAMENTO", "SERVIZIO", "FORNITURA"}
    parole = [p for p in norma_testo(testo).split() if p not in vuote] or norma_testo(testo).split()
    breve = ""
    for p in parole:
        pezzo = p.capitalize()
        if len(breve) + len(pezzo) > 40:
            break
        breve += pezzo
    return breve or "DaAnac"


def _aggiudicatario(c: dict[str, Any], indice: dict[str, Operatore]) -> Operatore | None:
    elenco = c.get("aggiudicatari") or []
    ordinati = sorted(elenco, key=lambda a: 0 if "MANDATAR" in (a.get("ruolo") or "").upper() else 1)
    for a in ordinati:
        if (o := indice.get(norma_cf(a["codice_fiscale"]))) is not None:
            return o
    return None


async def confronta_contratti(db: AsyncSession, dbn: AsyncSession, ente_id: str) -> dict[str, Any]:
    """Senza la copia locale: CIG ANAC dell'ente confrontati con i contratti per CIG. Dei contratti presenti si propongono
    solo i dati mancanti (importo del lotto, operatore aggiudicatario già in anagrafica)."""
    indice, _ = await _indice_operatori(dbn)
    reali = (await dbn.scalars(await scrittura.seleziona(dbn, Contratto, anche_chiusi=True))).all()
    presenti = {c.cig.strip().upper(): {"id": c.id, "descrizione": f"{c.codice or '—'} – {c.titolo}",
                                        "valori": {"importo": c.importo, "operatore_id": c.operatore_id}}
                for c in reali if c.cig}  # fmt: skip
    fonte = []
    for d in await righe(db, ente_id, CONTRATTI):
        c = d.dati
        op = _aggiudicatario(c, indice)
        fonte.append({
            "chiave": c["cig"].upper(),
            "descrizione": f"CIG {c['cig']} – {c.get('oggetto') or ''}"[:300],
            "valori": {"importo": c.get("importo"), "operatore_id": op.id if op else None},
            "operatore": op.denominazione if op else None,
            "aggiudicatari": [a["denominazione"] for a in c.get("aggiudicatari") or []],
            "categoria": CATEGORIA_DA_OGGETTO.get((c.get("oggetto_principale") or "").upper(), "S"),
            "anno": c.get("anno"), "data_pubblicazione": c.get("data_pubblicazione"), "procedura": c.get("procedura"),
        })  # fmt: skip
    r = confronto(fonte, presenti, {"importo": "completa", "operatore_id": "completa"})
    r["senza_operatore"] = sum(1 for v in r["nuovi"] if v["aggiudicatari"] and not v["operatore"])
    r["messaggio"] = _sintesi(r, "Contratti") + (
        f"; {r['senza_operatore']} nuovi con aggiudicatari non ancora fra gli operatori (importarli prima)"
        if r["senza_operatore"] else "")
    return r


async def applica_contratti(db, dbn, ente_id: str, utente: str | None, parametri: dict[str, Any]) -> dict[str, int]:
    if await copia_anac(db, ente_id) is not None:
        return await applica_contratti_copia(db, dbn, ente_id, utente, parametri)
    r = await confronta_contratti(db, dbn, ente_id)
    righe_anac = {d.chiave.upper(): d.dati for d in await righe(db, ente_id, CONTRATTI)}
    inseriti = 0
    for v in r["nuovi"]:
        if v["chiave"] not in _scelte(parametri.get("nuovi"), r["nuovi"]):
            continue
        c = righe_anac[v["chiave"]]
        titolo = (c.get("oggetto") or c.get("oggetto_gara") or f"CIG {c['cig']}")[:255]
        await scrittura.inserisci(dbn, Contratto, utente, {
            "anno": int(c.get("anno") or parametri.get("anno")), "categoria": v["categoria"], "sigla_operatore": "XX",
            "oggetto_breve": oggetto_breve(titolo), "titolo": titolo, "cig": c["cig"][:10],
            "importo": Decimal(str(c["importo"])) if c.get("importo") is not None else None,
            "operatore_id": v["valori"]["operatore_id"], "data_avvio_procedura": _data(c.get("data_pubblicazione")),
            "note": f"Da ANAC (BDNCP): CIG {c['cig']}, {c.get('procedura') or 'procedura non indicata'}, "
                    f"pubblicato il {c.get('data_pubblicazione') or '—'}; importo del lotto",
        })  # fmt: skip
        inseriti += 1
    aggiornati = await _aggiorna(dbn, Contratto, r["diversi"], parametri.get("aggiorna"), utente, "ANAC (BDNCP)")
    return {"inseriti": inseriti, "aggiornati": aggiornati, "saltati": 0}


# --- contratti e operatori dalla copia locale di ANAC (common/anac, 22/12/2026) -------------------------


async def copia_anac(db: AsyncSession, ente_id: str) -> dict[str, Any] | None:
    """Stato della copia locale dei dati ANAC; None se non è ancora stata scaricata."""
    n = await db.scalar(select(func.count()).select_from(AnacCig).where(AnacCig.ente_id == ente_id))
    if not n:
        return None
    imp = await db.get(AnacImpostazioni, ente_id)
    quando = imp.ultimo_scaricamento if imp else None
    return {"cig": n, "aggiornata_il": quando.isoformat() if quando else None,
            "in_corso": bool(imp and imp.in_corso_dal), "dal_anno": imp.dal_anno if imp else None}  # fmt: skip


async def _cig_dell_anno(db: AsyncSession, ente_id: str, anno: int, testo: str | None, esclusi: set[str]) -> list[AnacCig]:
    q = select(AnacCig).where(AnacCig.ente_id == ente_id, AnacCig.anno == anno).order_by(AnacCig.cig)
    for parola in (testo or "").split():
        q = q.where(AnacCig.oggetto.icontains(parola, autoescape=True))
    return [x for x in (await db.scalars(q)).all() if x.cig not in esclusi]


async def confronta_contratti_copia(db: AsyncSession, dbn: AsyncSession, ente_id: str, anno: int | None = None,
                                    testo: str | None = None) -> dict[str, Any]:  # fmt: skip
    """Tutti i CIG di AURA (ogni anno) confrontati con la copia di ANAC. `mancanti`: una voce per CIG con i campi
    vuoti in AURA; `diversi`: una voce per CIG e campo, così ogni sovrascrittura si sceglie da sola. Con [anno]
    anche i CIG di quell'anno che AURA non ha (`nuovi`)."""
    voci = await _anac.confronta(db, dbn, ente_id)
    mancanti, diversi, uguali = [], [], []
    assenti = 0
    for v in voci:
        testata = {"presente": v.nome, "note": v.note}
        if v.mancanti:
            mancanti.append({"chiave": v.cig, "descrizione": f"CIG {v.cig}", **testata, "differenze": {
                _anac.ETICHETTE[k]: [None, _anac.leggibile(x)] for k, x in v.mancanti.items()}})  # fmt: skip
        for campo, (prima, dopo) in v.differenze.items():
            diversi.append({"chiave": f"{v.cig}|{campo}", "descrizione": f"CIG {v.cig} – {_anac.ETICHETTE[campo]}", **testata,
                            "differenze": {_anac.ETICHETTE[campo]: [_anac.leggibile(prima), _anac.leggibile(dopo)]}})  # fmt: skip
        if v.anac is None and not v.schede:
            assenti += 1
        elif not v.mancanti and not v.differenze:
            uguali.append({"chiave": v.cig, "descrizione": f"CIG {v.cig}", **testata})
    nuovi = []
    if anno:
        # i CIG chiusi o annullati in AURA contano come presenti: mai doppioni
        noti = {v.cig for v in voci} | {(c or "").strip().upper() for c in (await dbn.scalars(select(Contratto.cig))).all()}
        if await colonne_tabella(dbn, "cig") is not None:
            noti |= {c.strip().upper() for c in (await dbn.scalars(select(Cig.cig))).all()}
        righe_anno = await _cig_dell_anno(db, ente_id, anno, testo, noti)
        schede = await _anac.schede_di(db, ente_id, [x.cig for x in righe_anno], ["aggiudicazioni", "aggiudicatari",
                                                                                "avvio-contratto", "cup"])  # fmt: skip
        indice, _ = await _indice_operatori(dbn)
        for x in righe_anno:
            r = _anac.riassunto(x, schede.get(x.cig, {}))
            op = _aggiudicatario(r, indice)
            nuovi.append({"chiave": x.cig, "descrizione": f"CIG {x.cig} – {x.oggetto or ''}"[:300],
                          "operatore": op.denominazione if op else None, "operatore_id": op.id if op else None,
                          "aggiudicatari": [a["denominazione"] for a in r.get("aggiudicatari") or []]})  # fmt: skip
    r = {"nuovi": nuovi, "mancanti": mancanti, "diversi": diversi, "uguali": uguali, "totale": len(voci) + len(nuovi),
         "assenti": assenti, "da_copia": True}  # fmt: skip
    r["messaggio"] = (f"{len(voci)} CIG in AURA: {len(mancanti)} con dati da completare, {len(diversi)} valori diversi, "
                      f"{len(uguali)} uguali, {assenti} non presenti negli open data di ANAC"
                      + (f"; {len(nuovi)} CIG del {anno} non in AURA" if anno else ""))  # fmt: skip
    return r


async def applica_contratti_copia(db, dbn, ente_id: str, utente: str | None, parametri: dict[str, Any]) -> dict[str, int]:
    scelte = parametri.get("aggiorna") or []
    if isinstance(scelte, str):  # «tutti» sovrascriverebbe anche i valori scritti a mano
        raise ValueError("Scegliere uno per uno i dati da aggiornare")
    scelte = set(scelte)
    inseriti = aggiornati = 0
    for v in await _anac.confronta(db, dbn, ente_id):
        campi = dict(v.mancanti) if v.cig in scelte else {}
        campi |= {k: dopo for k, (_prima, dopo) in v.differenze.items() if f"{v.cig}|{k}" in scelte}
        if campi:
            await _anac.applica(dbn, v, campi, utente)
            aggiornati += 1
    nuovi = parametri.get("nuovi") or []
    if nuovi and parametri.get("anno"):
        r = await confronta_contratti_copia(db, dbn, ente_id, int(parametri["anno"]), parametri.get("testo"))
        da_creare = {n["chiave"]: n for n in r["nuovi"] if n["chiave"] in _scelte(nuovi, r["nuovi"])}
        righe_cig = await _anac.cig_di(db, ente_id, list(da_creare))
        schede = await _anac.schede_di(db, ente_id, list(da_creare), ["aggiudicazioni", "aggiudicatari", "avvio-contratto"])
        controlli = await _anac.controlli_cpv(db)
        for codice, n in da_creare.items():
            x = righe_cig[codice]
            a = _anac.riassunto(x, schede.get(codice, {}), controlli)
            titolo = (x.oggetto or f"CIG {codice}")[:255]
            contratto_id = await scrittura.inserisci(dbn, Contratto, utente, {
                "anno": x.anno, "categoria": CATEGORIA_DA_OGGETTO.get((x.natura or "").upper(), "S"),
                "sigla_operatore": "XX", "oggetto_breve": oggetto_breve(titolo), "titolo": titolo, "oggetto_esteso": x.oggetto,
                "cig": codice, "importo": a.get("aggiudicato") or a.get("importo_base"),
                "importo_base": a.get("importo_base"), "importo_sicurezza": a.get("importo_sicurezza"),
                "operatore_id": n["operatore_id"], "data_avvio_procedura": x.data_pubblicazione,
                "data_stipula": a.get("data_stipula"), "data_inizio": a.get("data_inizio"), "data_fine": a.get("data_fine"),
                "cpv": a.get("cpv"), "cui": a.get("cui") if len(a.get("cui") or "") <= 21 else None,
                "note": f"Da ANAC: CIG {codice}, {x.procedura or 'procedura non indicata'}"})  # fmt: skip
            if await colonne_tabella(dbn, "cig") is not None:
                await scrittura.inserisci(dbn, Cig, utente, {
                    "contratto_id": contratto_id, "cig": codice, "tipo": "principale", "stato": "attivo",
                    "sistema": sistema_cig(codice), "valido_dal": date.today()})  # fmt: skip
            inseriti += 1
    return {"inseriti": inseriti, "aggiornati": aggiornati, "saltati": 0}


async def _operatori_da_copia(db: AsyncSession, dbn: AsyncSession, ente_id: str) -> dict[str, dict[str, Any]]:
    """Aggiudicatari ANAC dei CIG di AURA, nella forma di anac.operatori_da_contratti."""
    codici = [v.cig for v in await _anac.cig_di_aura(dbn)]
    schede = await _anac.schede_di(db, ente_id, codici, ["aggiudicatari"])
    return operatori_da_contratti({c: {"cig": c, "aggiudicatari": [
        {"codice_fiscale": norma_cf(a["codice_fiscale"]), "denominazione": a.get("denominazione") or "",
         "tipo_soggetto": a.get("tipo_soggetto")} for a in s["aggiudicatari"] if a.get("codice_fiscale")]}
        for c, s in schede.items()})  # fmt: skip


# --- posizioni delle sedi (ANNCSU) ---------------------------------------------------------------


async def sedi_da_posizionare(dbn: AsyncSession, province: list[str] | None = None) -> list[dict[str, Any]]:
    """Sedi valide e non dismesse con indirizzo e comune (delle province scelte), per il worker; esclusi i
    raggruppamenti territoriali, che non hanno un luogo fisico (mappa.ha_posizione):
    {id, codice, denominazione, indirizzo, comune, provincia, istat}."""
    from common.patrimonio import mappa

    comuni = {c.id: c for c in (await dbn.scalars(await scrittura.seleziona(dbn, Comune, anche_chiusi=True))).all()}
    scelte = {p.strip().upper() for p in province or [] if p and p.strip()}
    q = (await scrittura.seleziona(dbn, Sede)).order_by(Sede.codice)
    esito = []
    for s in (await dbn.scalars(q)).all():
        c = comuni.get(s.comune_id)
        if not (s.indirizzo or "").strip() or c is None or s.dismessa or not mappa.ha_posizione(s.tipo):
            continue
        if scelte and (c.provincia or "").upper() not in scelte:
            continue
        esito.append({"id": s.id, "codice": s.codice, "denominazione": s.denominazione, "indirizzo": s.indirizzo.strip(),
                      "comune": c.denominazione, "provincia": (c.provincia or "").upper() or None,
                      "istat": norma_istat(c.codice_istat) or None})  # fmt: skip
    return esito


async def _posizioni_attuali(dbn: AsyncSession) -> dict[int, dict[str, Any]]:
    """Sedi valide con indirizzo e coordinate attuali; le coordinate si leggono come testo (come la
    mappa, common/patrimonio/mappa.py) e si interpretano con mappa.coordinate()."""
    from common.patrimonio import mappa

    q = select(Sede.id, Sede.codice, Sede.denominazione, Sede.indirizzo, type_coerce(Sede.latitudine, String),
               type_coerce(Sede.longitudine, String)).where(
        (Sede.valido_al.is_(None)) | (Sede.valido_al > date.today()))  # fmt: skip
    esito = {}
    for id_, codice, denominazione, indirizzo, lat, lon in (await dbn.execute(q)).all():
        la, lo, stato = mappa.coordinate(lat, lon)
        esito[id_] = {"codice": codice, "denominazione": denominazione, "indirizzo": indirizzo, "lat": la, "lon": lo,
                      "ha_posizione": stato in ("ok", "invertite"), "stato_coordinate": stato}  # fmt: skip
    return esito


def _preselezionata(v: dict[str, Any]) -> bool:
    """Spuntate all'inizio: solo le sedi senza posizione con civico esatto su una via abbinata per nome
    (esatta o con le stesse parole), senza avvisi."""
    return (v["tipo"] == anncsu.ESATTO and v.get("via") in ("esatta", "parziale") and not v.get("avviso")
            and not v["ha_posizione"])  # fmt: skip


async def confronta_posizioni(db: AsyncSession, dbn: AsyncSession, ente_id: str, anche_con_posizione: bool = False) -> dict:
    """Posizioni proposte dall'ANNCSU per le sedi scaricate, con le coordinate attuali e la distanza.
    Le sedi che hanno già una posizione si propongono solo con `anche_con_posizione`."""
    attuali = await _posizioni_attuali(dbn)
    voci, nascoste, sparite = [], 0, 0
    for d in await righe(db, ente_id, POSIZIONI):
        p = d.dati
        s = attuali.get(int(p["id"]))
        if s is None:
            sparite += 1  # sede chiusa dopo lo scaricamento
            continue
        if s["ha_posizione"] and not anche_con_posizione:
            nascoste += 1
            continue
        avvisi = [p["avviso"]] if p.get("avviso") else []
        if norma_testo(s["indirizzo"]) != norma_testo(p.get("indirizzo")):
            avvisi.append(f"indirizzo cambiato dopo lo scaricamento (ora «{s['indirizzo'] or ''}»): riscaricare")
        distanza = None
        if s["ha_posizione"] and p.get("lat") is not None:
            distanza = round(anncsu.distanza_m(s["lat"], s["lon"], p["lat"], p["lon"]))
        voce = {
            "chiave": str(p["id"]), "sede_id": p["id"], "codice": s["codice"], "denominazione": s["denominazione"],
            "indirizzo": p.get("indirizzo"), "comune": p.get("comune"), "tipo": p["tipo"],
            "tipo_descrizione": anncsu.TIPI.get(p["tipo"], p["tipo"]), "via": p.get("via"),
            "anncsu": " ".join(x for x in (p.get("odonimo"), p.get("civico")) if x) or None,
            "civico_sede": p.get("civico_sede"), "differenza": p.get("differenza"), "civici_via": p.get("civici_via"),
            "lat": p.get("lat"), "lon": p.get("lon"), "lat_attuale": s["lat"], "lon_attuale": s["lon"],
            "ha_posizione": s["ha_posizione"], "distanza_m": distanza, "nota": p.get("nota"),
            "avviso": "; ".join(avvisi) or None,
        }  # fmt: skip
        voce["preselezionata"] = _preselezionata(voce)
        voci.append(voce)
    ordine = {t: i for i, t in enumerate(anncsu.TIPI)}
    voci.sort(key=lambda v: (ordine.get(v["tipo"], 9), v["codice"] or ""))
    conteggi = anncsu.riepilogo(voci)
    messaggio = (f"{len(voci)} sedi: {conteggi[anncsu.ESATTO]} con il civico esatto, {conteggi[anncsu.VICINO]} con un "
                 f"civico vicino, {conteggi[anncsu.VIA]} solo con la via, {conteggi[anncsu.NON_TROVATA]} non trovate")
    if nascoste:
        messaggio += f"; {nascoste} sedi hanno già una posizione (non proposte)"
    if sparite:
        messaggio += f"; {sparite} sedi non più valide"
    return {"voci": voci, "conteggi": conteggi, "con_posizione_nascoste": nascoste, "totale": len(voci),
            "preselezionate": sum(v["preselezionata"] for v in voci), "anche_con_posizione": anche_con_posizione,
            "sistema": anncsu.SISTEMA, "messaggio": messaggio,
            # per il riepilogo generico di «Popola da banche dati»
            "nuovi": [], "uguali": [], "diversi": []}  # fmt: skip


async def applica_posizioni(db, dbn, ente_id: str, utente: str | None, parametri: dict[str, Any]) -> dict[str, int]:
    """Scrive latitudine e longitudine delle sedi scelte (`aggiorna`: chiavi o "tutti"), solo dove l'ANNCSU
    ha dato un punto; le altre colonne non si toccano e nulla si cancella."""
    r = await confronta_posizioni(db, dbn, ente_id, bool(parametri.get("anche_con_posizione")))
    scelte = _scelte(parametri.get("aggiorna"), r["voci"])
    aggiornati = saltati = 0
    for v in r["voci"]:
        if v["chiave"] not in scelte:
            continue
        if v["lat"] is None or v["lon"] is None:
            saltati += 1
            continue
        # già in WGS84 (anncsu.a_wgs84 nel worker), 6 decimali come NUMERIC(9,6)
        campi = {"latitudine": Decimal(f"{v['lat']:.6f}"), "longitudine": Decimal(f"{v['lon']:.6f}")}
        if await scrittura.aggiorna_campi(dbn, Sede, v["sede_id"], utente, campi):
            aggiornati += 1
    await dbn.flush()
    return {"inseriti": 0, "aggiornati": aggiornati, "saltati": saltati}


CONFRONTI = {COMUNI: confronta_comuni, CATASTO: confronta_catasto, CONTRATTI: confronta_contratti,
             OPERATORI: confronta_operatori}  # fmt: skip
APPLICAZIONI = {COMUNI: applica_comuni, CATASTO: applica_catasto, CONTRATTI: applica_contratti,
                OPERATORI: applica_operatori, POSIZIONI: applica_posizioni}  # fmt: skip


async def confronta(tipologia: str, db: AsyncSession, dbn: AsyncSession, ente_id: str, parametri: dict[str, Any]) -> dict:
    if tipologia == COMUNI:
        return await confronta_comuni(db, dbn, ente_id, parametri.get("province"))
    if tipologia == CATASTO:
        return await confronta_catasto(db, dbn, ente_id, parametri.get("sede_id"))
    if tipologia == POSIZIONI:
        return await confronta_posizioni(db, dbn, ente_id, bool(parametri.get("anche_con_posizione")))
    if tipologia == CONTRATTI and await copia_anac(db, ente_id) is not None:
        return await confronta_contratti_copia(db, dbn, ente_id, parametri.get("anno"), parametri.get("testo"))
    return await CONFRONTI[tipologia](db, dbn, ente_id)
