"""BIM, controlli automatici (25/12/2026, common/bim/automazioni.py), dal ciclo del worker del BIM (bim.py):

- [dopo_conversione]: una versione nuova è pronta, partono le automazioni che la riguardano. Un errore qui non tocca la
  conversione, che è già salvata; se il worker si ferma prima, [giro] recupera all'avvio e ogni ora le versioni convertite.
- [giro]: avvia le esecuzioni in coda («Esegui adesso») e chiude quelle con tutte le verifiche finite.
- [esegui]: le verifiche di tipo `ids` (servizio bim, POST /api/ids) e `dati` (ontologia, codici di locali e asset)
  della coda bim_verifiche."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from common.bim import archivio as A
from common.bim import automazioni as AU
from common.bim import codici as C
from common.bim import codici_controllo as CC
from common.bim import ids as I
from common.bim import ontologia as O
from common.bim import verifiche as V
from common.bim.modelli import BimVerifica

log = logging.getLogger("worker.bim_automazioni")

TIPI = ("ids", "dati")
OGNI = timedelta(hours=1)  # recupero delle versioni sfuggite
DOPO_UN_ERRORE = timedelta(minutes=5)
_prossimo_recupero = _fermo_fino = datetime.min


async def dopo_conversione(sessionmaker, versione_id: str) -> None:
    """Crea e avvia le esecuzioni per la versione. Si può chiamare più volte: la seconda non fa niente."""
    try:
        async with sessionmaker() as db:
            esecuzioni = await AU.per_versione(db, versione_id)
        for id_ in esecuzioni:
            await _avvia(sessionmaker, id_)
    except Exception:  # noqa: BLE001 - la conversione è riuscita comunque
        log.exception("BIM: automazioni della versione %s non partite", versione_id)


async def _avvia(sessionmaker, id_: str) -> None:
    try:
        async with sessionmaker() as db:
            await AU.avvia(db, id_)
    except OperationalError:  # database occupato o caduto: resta in coda e si riprova al prossimo giro
        log.warning("BIM: esecuzione %s rimandata", id_, exc_info=True)
    except Exception:
        log.exception("BIM: esecuzione %s non partita", id_)
        async with sessionmaker() as db:
            await AU.fallisci(db, id_, "Errore imprevisto all'avvio dei controlli")


async def _chiudi(sessionmaker, id_: str) -> None:
    """Un'esecuzione che non si riesce a chiudere non ferma le altre."""
    try:
        async with sessionmaker() as db:
            if await AU.chiudi(db, id_):
                log.info("BIM: esecuzione %s finita", id_)
    except OperationalError:
        log.warning("BIM: chiusura dell'esecuzione %s rimandata", id_, exc_info=True)
    except Exception:
        log.exception("BIM: esecuzione %s non chiusa", id_)
        async with sessionmaker() as db:
            await AU.fallisci(db, id_, "Errore imprevisto alla chiusura: gli esiti sono nelle verifiche")


async def giro(sessionmaker) -> None:
    """A ogni giro della coda: poche letture se non c'è niente da fare. Non solleva errori."""
    global _prossimo_recupero, _fermo_fino
    ora = datetime.now()
    if ora < _fermo_fino:
        return
    try:
        if ora >= _prossimo_recupero:
            _prossimo_recupero = ora + OGNI
            async with sessionmaker() as db:
                versioni = await AU.convertite_di_recente(db)
            for v in versioni:
                await dopo_conversione(sessionmaker, v)
        async with sessionmaker() as db:
            da_avviare, in_corso = await AU.da_seguire(db)
        for id_ in da_avviare:
            await _avvia(sessionmaker, id_)
        for id_ in in_corso:
            await _chiudi(sessionmaker, id_)
    except Exception:
        _fermo_fino = datetime.now() + DOPO_UN_ERRORE  # migrazione 0215 non ancora eseguita, database occupato...
        log.exception("BIM: errore nelle automazioni")


async def esegui(lavori, v: BimVerifica, file: list[Path], versioni: list) -> dict[str, Any]:
    """{riepilogo, esiti} di una verifica `ids` o `dati`. [lavori]: LavoriBim; [file]: .frag o indici delle versioni."""
    if v.tipo == "ids":
        return await _ids(lavori, v, file)
    if (v.parametri or {}).get("controllo") == CC.CONTROLLO:
        return await _codici(lavori, v)
    return await _dati(lavori, v, file[0], versioni[0])


async def _ids(lavori, v: BimVerifica, frag: list[Path]) -> dict[str, Any]:
    async with lavori.sessionmaker() as db:
        letto, nome, provenienza = await I.per_verifica(db, v.ente_id, v.parametri or {})
        if (v.parametri or {}).get("impronta") not in (None, provenienza["impronta"]):
            v.parametri = {k: x for k, x in v.parametri.items() if k != "riprende"}  # l'ontologia è cambiata mentre era in coda
        riprende = (v.parametri or {}).get("riprende")
        prima = await db.scalar(select(BimVerifica.riepilogo).where(BimVerifica.id == riprende, BimVerifica.ente_id == v.ente_id)) if riprende else None
    with tempfile.TemporaryDirectory(prefix="bim-", dir=os.environ.get("ARCHIVI_TMP") or None) as t:
        ids = Path(t) / "ids.json"
        await asyncio.to_thread(ids.write_text, json.dumps(letto, ensure_ascii=False), "utf-8")
        r = await lavori.cliente.ids(frag, ids, {"versioni": v.versioni, "file": nome})
    riepilogo = {**(r.get("riepilogo") or {}), "ids": provenienza}
    if not riepilogo.get("specifiche"):
        raise V.VerificaNonValida("Il servizio BIM non ha restituito gli esiti delle specifiche")
    riepilogo["senza_elemento"] = AU.senza_elemento(riepilogo)
    if prima is not None:
        riepilogo["senza_elemento_nuove"] = len(set(riepilogo["senza_elemento"]) - set(prima.get("senza_elemento") or []))
    return {"riepilogo": riepilogo, "esiti": r.get("esiti") or []}


async def _dati(lavori, v: BimVerifica, indice: Path, versione) -> dict[str, Any]:
    async with lavori.sessionmaker() as db:
        o = await O.carica(db, v.ente_id)
    if not o.classi:
        raise V.VerificaNonValida("L'ontologia dell'ente è vuota: aggiungere o importare le classi")

    def controlla() -> dict[str, Any]:
        # un elemento alla volta, senza tenere l'indice in memoria
        return O.controlla({"schema": versione.schema_ifc, "elementi": (e for _, e in A.CacheIndici(0).elementi(indice))}, o)

    r = await asyncio.to_thread(controlla)
    return {"riepilogo": r["riepilogo"], "esiti": [{"chiave": _chiave(m), **m} for m in r["mancanze"]]}


async def _codici(lavori, v: BimVerifica) -> dict[str, Any]:
    """Come POST /codici/controllo: i doppi si cercano anche negli altri modelli della sede."""
    async with lavori.sessionmaker() as db:
        config, categorie = await CC.configurazione_usabile(db, v.ente_id), await CC.categorie(db, v.ente_id)
        scelti, altri = await CC.pronti(db, v.ente_id, v.sede_id, v.versioni)
        base = await lavori._cartella(db, v.ente_id)
        try:
            async with lavori.sessionmaker_dati() as dbn:
                sede = await CC.codice_sede(db, dbn, v.ente_id, v.sede_id, getattr(lavori.settings, "ente_dati", "") or "")
        except SQLAlchemyError:  # senza il codice della sede il resto si controlla lo stesso, e lo si dice
            log.warning("BIM: codice della sede %s non letto", v.sede_id, exc_info=True)
            sede = None

    def controlla() -> tuple[dict[str, Any], list[dict[str, Any]]]:
        leggi = A.CacheIndici(0).elementi  # un elemento alla volta
        return C.controlla(config, categorie, CC.da_leggere(base, scelti, leggi), CC.da_leggere(base, altri, leggi), sede)

    riepilogo, esiti = await asyncio.to_thread(controlla)
    if sede is None:
        riepilogo["avviso"] = "codice della sede non disponibile: la sede scritta nei codici non è stata confrontata"
    return {"riepilogo": riepilogo, "esiti": esiti}


def _chiave(m: dict[str, Any]) -> str:
    """La stessa mancanza nella versione dopo ha la stessa chiave, anche se il valore sbagliato è un altro."""
    chi = m.get("guid") or m.get("id")
    return hashlib.sha256(json.dumps([chi, m.get("problema"), m.get("pset"), m.get("proprieta")]).encode()).hexdigest()[:40]
