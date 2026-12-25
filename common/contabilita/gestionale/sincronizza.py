"""Confronto fra il gestionale contabile (o la cartella dei file) e le fatture di AURA, poi registrazione delle sole righe
confermate. Dal gestionale si legge soltanto.

[prepara] non scrive: propone le fatture nuove dei contratti dell'ente e gli aggiornamenti di stato e pagamenti di quelle già
in AURA. [applica] registra le righe confermate, se sono rimaste uguali all'anteprima, con `common.contabilita.fatture.registra`
(unico ingresso delle fatture: riconosce i doppioni e abbina i contratti). Una fattura tolta dall'utente non rientra da sola.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from common.contabilita import numeri as N
from common.contabilita.gestionale import adattatore as A
from common.contabilita.gestionale.modelli import CARTELLA, CollegamentoContabile, Sincronizzazione
from common.contabilita.gestionale.soap import ErroreSoap
from common.contabilita.modelli import STATI_FATTURA, Fattura, PagamentoFattura
from common.dati_ente.modelli import Cig, Contratto
from common.dati_ente.scrittura import seleziona

log = logging.getLogger("contabilita.gestionale")

NUOVA, AGGIORNA, INVARIATA, SENZA_CONTRATTO, TOLTA, ERRORE = "nuova", "aggiorna", "invariata", "senza_contratto", "tolta", "errore"
APPLICABILI = (NUOVA, AGGIORNA, SENZA_CONTRATTO)
MAX_CIG = 500  # chiamate per giro, quando il gestionale cerca solo per CIG
MAX_STATI = 300  # fatture di cui si chiede lo stato in un giro
MAX_NUOVI_FILE = 3000
_ORDINE = {"ricevuta": 0, "contestata": 0, "verificata": 1, "rifiutata": 2, "liquidata": 2, "pagata": 3}


@dataclass
class Voce:
    chiave: str  # identificativo nel gestionale o percorso del file
    esito: str
    numero: str | None = None
    data: date | None = None
    fornitore: str | None = None
    totale: Decimal | None = None
    cig: list[str] = field(default_factory=list)
    contratti: list[str] = field(default_factory=list)  # codici, per l'utente
    contratto_id: int | None = None  # quando è il gestionale a dirlo (ricerca per CIG)
    messaggio: str | None = None
    fattura_id: str | None = None
    stato: str | None = None
    pagamenti: list[dict[str, Any]] = field(default_factory=list)
    altri: dict[str, Any] = field(default_factory=dict)  # identificativo_sdi, data_ricezione

    @property
    def impronta(self) -> str:
        corpo = [self.chiave, self.esito, self.numero, self.data, self.totale, self.stato, self.pagamenti, self.fattura_id]
        return hashlib.sha256(json.dumps(corpo, sort_keys=True, default=str).encode()).hexdigest()[:16]

    def come_dict(self) -> dict[str, Any]:
        return {"chiave": self.chiave, "impronta": self.impronta, "esito": self.esito, "numero": self.numero, "data": self.data and self.data.isoformat(),
                "fornitore": self.fornitore, "totale": N.testo(self.totale), "cig": self.cig, "contratti": self.contratti, "messaggio": self.messaggio,
                "stato": self.stato, "pagamenti": [{"data": p["data"] and p["data"].isoformat(), "importo": N.testo(p["importo"]), "riferimento": p["riferimento"]}
                                                   for p in self.pagamenti],
                "applicabile": self.esito in APPLICABILI, "consigliata": self.esito in (NUOVA, AGGIORNA)}  # fmt: skip


@dataclass
class Piano:
    voci: list[Voce] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)
    errori: list[str] = field(default_factory=list)

    def avvisa(self, t: str) -> None:
        if t not in self.avvisi and len(self.avvisi) < 50:
            self.avvisi.append(t)

    def conteggi(self) -> dict[str, int]:
        return {e: n for e in (NUOVA, AGGIORNA, INVARIATA, SENZA_CONTRATTO, TOLTA, ERRORE) if (n := sum(v.esito == e for v in self.voci))}


async def cig_dei_contratti(sd, contratto_id: int | None = None) -> dict[str, tuple[int, str]]:
    """{CIG: (contratto, codice)} dei contratti validi, dalla tabella dei CIG e dal CIG principale."""
    q = await seleziona(sd, Contratto)
    if contratto_id:
        q = q.where(Contratto.id == contratto_id)
    contratti = {c.id: c for c in (await sd.scalars(q)).all()}
    uscita = {c.cig.strip().upper(): (c.id, c.codice or str(c.id)) for c in contratti.values() if c.cig}
    for x in (await sd.execute(select(Cig.cig, Cig.contratto_id).where(Cig.contratto_id.is_not(None), Cig.valido_al.is_(None)))).all():
        if x.contratto_id in contratti:
            c = contratti[x.contratto_id]
            uscita[x.cig.strip().upper()] = c.id, c.codice or str(c.id)
    return uscita


async def prepara(s, sd, ente_id: str, ad: A.Adattatore, *, contratto_id: int | None = None, dal: date | None = None, al: date | None = None) -> Piano:
    piano = Piano()
    cig = await cig_dei_contratti(sd, contratto_id)
    if contratto_id and not cig:
        raise ErroreSoap("Il contratto non ha un CIG: le fatture non si possono cercare")
    if isinstance(ad, A.AdattatoreCartella):
        await _dalla_cartella(s, ente_id, ad, piano, cig, dal, al, bool(contratto_id))
    else:
        await _dal_servizio(s, ente_id, ad, piano, cig, dal, al, contratto_id)
    return piano


# --------------------------------------------------------------------------- web service


async def _dal_servizio(s, ente_id: str, ad: A.Adattatore, piano: Piano, cig: dict[str, tuple[int, str]], dal, al, contratto_id) -> None:
    from common.contabilita.fatture import chiave

    puo = ad.capacita()
    if not puo & {"elenco_fatture", "stato_fattura", "pagamenti"}:
        raise A.NonConfigurato(A.MANCANO)
    tutte = list((await s.scalars(select(Fattura).where(Fattura.ente_id == ente_id))).all())
    per_rif = {f.riferimento_esterno: f for f in sorted(tutte, key=lambda f: f.eliminato_il is None) if f.riferimento_esterno}
    per_chiave = {f.chiave: f for f in tutte if f.eliminato_il is None}
    viste: set[str] = set()
    if "elenco_fatture" in puo:
        for riga, trovato in await _righe(ad, piano, cig, dal, al, contratto_id):
            id_, numero = str(riga.get("id") or ""), str(riga.get("numero") or "")
            if not id_ or id_ in viste:
                continue
            viste.add(id_)
            suoi = A.separa_cig(riga.get("cig"))
            contratti = [cig[x] for x in suoi if x in cig] or ([trovato] if trovato else [])
            segno = -1 if riga.get("tipo_documento") == "TD04" else 1
            v = Voce(id_, NUOVA, numero or None, riga.get("data"), riga.get("fornitore"), riga.get("totale"), suoi, [c[1] for c in contratti],
                     contratti[0][0] if len(contratti) == 1 else None, altri={k: riga[k] for k in ("identificativo_sdi", "data_ricezione") if riga.get(k)})  # fmt: skip
            f = per_rif.get(id_) or per_chiave.get(chiave(riga.get("partita_iva"), None, None, numero, riga.get("data"), segno, id_))
            if f is not None:
                await _aggiornamento(s, ad, puo, piano, v, f, riga)
            elif contratto_id and not contratti:
                continue
            else:
                v.stato = _stato(riga.get("stato"), piano)
                if not contratti:
                    v.esito, v.messaggio = SENZA_CONTRATTO, "Nessun contratto di AURA con questo CIG"
                if "fattura_xml" not in puo:
                    v.esito, v.messaggio = ERRORE, "Il file della fattura non si può scaricare: abbina la funzione «File XML della fattura»"
            piano.voci.append(v)
    # le fatture già collegate e non ancora pagate che l'elenco non ha restituito (altro periodo)
    if puo & {"stato_fattura", "pagamenti"}:
        aperte = [f for f in tutte if f.eliminato_il is None and f.riferimento_esterno and f.riferimento_esterno not in viste
                  and f.stato not in ("pagata", "rifiutata") and f.origine == "nfs"
                  and (not contratto_id or any(x in cig for x in f.cig or []))]  # fmt: skip
        if len(aperte) > MAX_STATI:
            piano.avvisa(f"Stato chiesto solo per {MAX_STATI} fatture su {len(aperte)}: le altre al prossimo giro")
        for f in sorted(aperte, key=lambda f: f.updated_at or datetime.min)[:MAX_STATI]:
            v = Voce(f.riferimento_esterno, INVARIATA)
            await _aggiornamento(s, ad, puo, piano, v, f, {})
            piano.voci.append(v)


async def _righe(ad: A.AdattatoreSoap, piano: Piano, cig, dal, al, contratto_id) -> list[tuple[dict, tuple[int, str] | None]]:
    """Righe dell'elenco con il contratto trovato. Una ricerca sola per periodo se il gestionale filtra per data e dice il CIG; altrimenti
    una per CIG."""
    f = ad.mappa.funzioni["elenco_fatture"]
    per_cig, per_data = "cig" in f.parametri, bool({"dal", "al"} & set(f.parametri))
    uscita = []
    if per_cig and (contratto_id or not (per_data and "cig" in f.campi and (dal or al))):
        if len(cig) > MAX_CIG:
            piano.avvisa(f"Cercati {MAX_CIG} CIG su {len(cig)}: indica un periodo o un contratto")
        for codice, contratto in sorted(cig.items(), key=lambda x: x[1][1], reverse=True)[:MAX_CIG]:
            try:
                r = await ad.esegui("elenco_fatture", cig=codice, dal=dal, al=al)
            except ErroreSoap as e:
                piano.errori.append(f"CIG {codice}: {e}")
                if len(piano.errori) >= 5 and not uscita:  # il servizio è fermo: inutile insistere
                    raise ErroreSoap(piano.errori[-1]) from e
                continue
            for a in r.avvisi:
                piano.avvisa(a)
            uscita += [(x, contratto) for x in r.righe]
        return uscita
    if not per_data:
        raise ErroreSoap("L'elenco delle fatture non filtra né per CIG né per data: completa la mappatura")
    if not (dal or al):
        raise ErroreSoap("Indica il periodo: il gestionale non cerca per CIG")
    r = await ad.esegui("elenco_fatture", dal=dal, al=al)
    for a in r.avvisi:
        piano.avvisa(a)
    return [(x, None) for x in r.righe]


def _stato(v: str | None, piano: Piano) -> str | None:
    if v in (None, ""):
        return None
    if v.lower() in STATI_FATTURA:
        return v.lower()
    piano.avvisa(f"Stato «{v[:40]}» del gestionale non tradotto: aggiungilo nella mappatura (non viene usato)")
    return None


async def _aggiornamento(s, ad: A.Adattatore, puo: set[str], piano: Piano, v: Voce, f: Fattura, riga: dict[str, Any]) -> None:
    """Confronta stato e pagamenti di una fattura già in AURA."""
    v.fattura_id, v.numero, v.data, v.fornitore, v.totale, v.cig = f.id, f.numero, f.data, f.fornitore, f.totale, f.cig or []
    if f.eliminato_il is not None:
        v.esito, v.messaggio = TOLTA, "Tolta in AURA: non si registra di nuovo da sola"
        return
    v.esito, stato = INVARIATA, _stato(riga.get("stato"), piano)
    if f.stato != "pagata":
        try:
            if "stato_fattura" in puo:
                r = await ad.esegui("stato_fattura", id=v.chiave)
                x = r.righe[0] if r.righe else {}
                stato = _stato(x.get("stato"), piano) or stato or ("liquidata" if x.get("liquidazione_data") or x.get("liquidazione_numero") else None)
                if x.get("mandato_numero") and x.get("importo_pagato") and "pagamenti" not in puo:
                    v.pagamenti = [{"data": x.get("mandato_data"), "importo": N.cent(x["importo_pagato"]), "riferimento": str(x["mandato_numero"])[:60]}]
            if "pagamenti" in puo and "id" in ad.mappa.funzioni["pagamenti"].parametri:
                r = await ad.esegui("pagamenti", id=v.chiave)
                v.pagamenti = [{"data": x.get("data"), "importo": N.cent(x["importo"]), "riferimento": str(x["mandato_numero"])[:60]}
                               for x in r.righe if x.get("importo") and x.get("mandato_numero") and str(x.get("fattura_id") or v.chiave) == v.chiave]  # fmt: skip
        except ErroreSoap as e:
            v.esito, v.messaggio = ERRORE, str(e)
            return
    presenti = {p.riferimento: (p.data, p.importo) for p in (await s.scalars(select(PagamentoFattura).where(PagamentoFattura.fattura_id == f.id))).all()}
    if any(p["importo"] <= 0 for p in v.pagamenti):
        v.esito, v.messaggio = ERRORE, "Il gestionale riporta un pagamento negativo o nullo (storno?): da verificare a mano"
        return
    v.pagamenti = [p for p in v.pagamenti if presenti.get(p["riferimento"]) != (p["data"], p["importo"])]
    v.stato = stato if stato and stato != f.stato and _ORDINE[stato] >= _ORDINE[f.stato] else None
    cambi = [f"stato: {f.stato} → {v.stato}"] if v.stato else []
    cambi += [f"mandato {p['riferimento']}: {N.euro(p['importo'])} €" for p in v.pagamenti]
    if f.riferimento_esterno != v.chiave:
        cambi.append("collegata al gestionale")
    if cambi:
        v.esito, v.messaggio = AGGIORNA, "; ".join(cambi)


# --------------------------------------------------------------------------- cartella


async def _dalla_cartella(s, ente_id: str, ad: A.AdattatoreCartella, piano: Piano, cig, dal, al, filtro: bool) -> None:
    from common.contabilita import fatturapa as FP
    from common.contabilita.fatture import chiave

    elenco = await ad.esegui("elenco_fatture")
    for a in elenco.avvisi:
        piano.avvisa(a)
    note = (await s.execute(select(Fattura.sha256, Fattura.chiave, Fattura.eliminato_il).where(Fattura.ente_id == ente_id))).all()
    presenti = {x.sha256 for x in note if x.eliminato_il is None}
    tolte = {x.sha256 for x in note if x.eliminato_il is not None} - presenti
    chiavi = {x.chiave for x in note}
    nuovi, altri = 0, 0
    for r in elenco.righe:
        v = Voce(r["id"], INVARIATA)
        try:
            contenuto = (await ad.leggi(r["id"]))[0]
            impronta = hashlib.sha256(contenuto).hexdigest()
            if impronta in presenti or impronta in tolte:
                v.esito, v.messaggio = (INVARIATA, "Già registrata") if impronta in presenti else (TOLTA, "Tolta in AURA: non si registra di nuovo da sola")
                piano.voci.append(v)
                continue
            if nuovi >= MAX_NUOVI_FILE:
                piano.avvisa(f"Letti {MAX_NUOVI_FILE} file nuovi: gli altri al prossimo giro")
                break
            nuovi += 1
            letti = await asyncio.to_thread(FP.leggi_file, contenuto, r["nome_file"])
            fatture = [x for f in letti.file for x in f.fatture]
            if not fatture:
                if not any("Sistema di Interscambio" in m for _, m in letti.avvisi):
                    v.esito, v.messaggio = ERRORE, "; ".join(m for _, m in letti.avvisi[:3]) or "Nessuna fattura nel file"
                    piano.voci.append(v)
                continue  # metadati e notifiche dello SdI: non sono fatture
        except (ErroreSoap, FP.FatturaNonLeggibile) as e:
            v.esito, v.messaggio = ERRORE, str(e)
            piano.voci.append(v)
            continue
        suoi = sorted({c for x in fatture for c in x.cig})
        contratti = {cig[c] for c in suoi if c in cig}
        fuori = all((dal and x.data and x.data < dal) or (al and x.data and x.data > al) for x in fatture)
        if fuori or (filtro and not contratti):
            altri += 1
            continue
        prima = fatture[0]
        v.numero = ", ".join(x.numero for x in fatture[:5]) + (f" e altre {len(fatture) - 5}" if len(fatture) > 5 else "")
        v.data, v.fornitore, v.cig, v.contratti = prima.data, prima.fornitore, suoi, sorted(c[1] for c in contratti)
        v.totale = N.somma(x.totale for x in fatture) if all(x.totale is not None for x in fatture) else None
        if all(chiave(x.fornitore_piva, x.fornitore_cf, x.fornitore, x.numero, x.data, x.segno, "") in chiavi for x in fatture):
            v.messaggio = "Già registrata da un altro file"
        elif contratti:
            v.esito = NUOVA
        else:
            v.esito, v.messaggio = SENZA_CONTRATTO, "Nessun contratto di AURA con questo CIG" if suoi else "La fattura non riporta un CIG"
        piano.voci.append(v)
    if altri:
        piano.avvisa(f"{altri} file fuori dal periodo o di altri contratti, non elencati")


# --------------------------------------------------------------------------- registrazione


async def applica(s, sd, ente_id: str, ad: A.Adattatore, piano: Piano, confermate: dict[str, str] | None, utente: str | None, *, archivio_dir: str,
                  massimo: int) -> dict[str, Any]:  # fmt: skip
    """Registra le voci confermate {chiave: impronta}; None = tutte quelle consigliate (giro automatico). Un errore ferma solo la sua
    voce. Il commit lo fa chi chiama."""
    from common.contabilita import fatture as FT

    per_chiave = {v.chiave: v for v in piano.voci if v.esito in APPLICABILI}
    if confermate is None:
        confermate = {v.chiave: v.impronta for v in per_chiave.values() if v.esito in (NUOVA, AGGIORNA)}
    esito: dict[str, Any] = {"registrate": 0, "aggiornate": 0, "non_salvate": []}
    for k, impronta in confermate.items():
        v = per_chiave.get(k)
        if v is None or v.impronta != impronta:
            esito["non_salvate"].append({"chiave": k, "messaggio": "Cambiata dopo l'anteprima: ripeti il confronto"})
            continue
        try:
            async with s.begin_nested():
                if v.esito == AGGIORNA:
                    f = await s.get(Fattura, v.fattura_id)
                    f.riferimento_esterno = v.chiave[:100]
                    if v.stato:
                        f.stato = v.stato
                    await FT.aggiorna_pagamenti(s, f, v.pagamenti, FT.NFS)
                    await FT.rivedi(s, sd, f)
                    esito["aggiornate"] += 1
                    continue
                contenuto, nome = await ad.leggi(v.chiave)
                da_servizio = ad.tipo != CARTELLA
                esiti = await FT.registra(s, ente_id, contenuto, nome, FT.NFS if da_servizio else "xml", utente, v.chiave[:100] if da_servizio else None,
                                          v.stato, v.pagamenti, sessione_dati=sd, archivio_dir=archivio_dir, massimo=massimo,
                                          contratto_id=v.contratto_id, **v.altri)  # fmt: skip
                buone = [e for e in esiti if e.esito != FT.SCARTATA]
                if not buone:
                    raise ErroreSoap(esiti[0].messaggio if esiti else "Nessuna fattura nel file")
                esito["registrate"] += sum(e.esito == FT.NUOVA for e in buone)
                esito["aggiornate"] += sum(e.esito == FT.AGGIORNATA for e in buone)
        except (ErroreSoap, ValueError, OSError) as e:
            esito["non_salvate"].append({"chiave": k, "messaggio": str(e)[:500] or type(e).__name__})
        except SQLAlchemyError as e:
            log.error("Fattura %s non registrata: %s", k[:80], type(e).__name__)
            esito["non_salvate"].append({"chiave": k, "messaggio": "Errore nel salvataggio"})
    return esito


def annota(s, c: CollegamentoContabile, piano: Piano | None, esito: dict[str, Any] | None, avviata: datetime, *, origine: str, utente: str | None,
           contratto_id: int | None = None, dal: date | None = None, al: date | None = None, errore: str | None = None) -> Sincronizzazione:  # fmt: skip
    """Riga del registro e ultimo esito del collegamento."""
    errori = ([errore] if errore else []) + (piano.errori if piano else []) + [
        f"{x['chiave']}: {x['messaggio']}" for x in (esito or {}).get("non_salvate", [])] + [
        f"{v.chiave}: {v.messaggio}" for v in (piano.voci if piano else []) if v.esito == ERRORE]  # fmt: skip
    conteggi = {"trovate": piano.conteggi() if piano else {}, "registrate": (esito or {}).get("registrate"), "aggiornate": (esito or {}).get("aggiornate"),
                "avvisi": piano.avvisi if piano else []}  # fmt: skip
    r = Sincronizzazione(ente_id=c.ente_id, tipo=c.tipo, origine=origine, contratto_id=contratto_id, dal=dal, al=al,
                         esito="ERRORE" if errore else "PARZIALE" if errori else "OK", conteggi=conteggi, errori=[x[:500] for x in errori[:100]],
                         avviata_il=avviata, conclusa_il=datetime.now().replace(microsecond=0), utente=utente)  # fmt: skip
    s.add(r)
    return r


def vista_giro(r: Sincronizzazione) -> dict[str, Any]:
    t = lambda d: d.isoformat() if d else None  # noqa: E731
    return {"id": r.id, "tipo": r.tipo, "origine": r.origine, "contratto_id": r.contratto_id, "dal": t(r.dal), "al": t(r.al), "esito": r.esito,
            "conteggi": r.conteggi, "errori": r.errori or [], "avviata_il": t(r.avviata_il), "conclusa_il": t(r.conclusa_il), "utente": r.utente}  # fmt: skip
