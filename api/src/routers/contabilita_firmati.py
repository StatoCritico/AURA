"""AURA – Contabilità: copie firmate di SAL, certificati e revisioni (24/12/2026).

AURA produce il documento da firmare; le firme si fanno fuori, con il programma dell'ente, e qui si ricarica il file firmato da
tutti (PDF firmato o p7m). Si controllano integrità, firmatario e scadenza, non la catena di fiducia (common/contabilita/firma.py)."""

from __future__ import annotations

import asyncio
import hashlib
from datetime import date, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any

import contabilita_lavori as LAV
from flask import Blueprint, request
from sqlalchemy import select

from auth.gruppi import richiede_voce, verifica_voce
from deps import audit, db, ente_id, impostazioni, utente
from web import ErroreApi, allegato, nessun_contenuto
from common import archivio
from common.contabilita import firma as FI
from common.contabilita.modelli import Certificato, Firmato, Revisione, Sal
from common.models import nuovo_id

bp = Blueprint("contabilita_firmati", __name__, url_prefix="/api/v1/contabilita/firmati")
TIPI = {"sal": (Sal, "SAL", "contabilita.computi"), "certificato": (Certificato, "Certificato", "contabilita.certificati"),
        "revisione": (Revisione, "Revisione", "contabilita.revisione")}  # fmt: skip
MASSIMO = 20  # copie per documento


async def _oggetto(tipo: str, oggetto_id: str, livello: str) -> Any:
    if tipo not in TIPI:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non previsto")
    modello, nome, scheda = TIPI[tipo]
    await verifica_voce(scheda, livello)
    return await LAV.riga(modello, oggetto_id, nome)


async def _firmato(firmato_id: str, livello: str) -> tuple[Firmato, Any]:
    f = await db().get(Firmato, firmato_id)
    if f is None or f.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "File firmato non trovato")
    return f, await _oggetto(f.tipo, f.oggetto_id, livello)


async def _elenco(tipo: str, oggetto_id: str) -> list[Firmato]:
    q = select(Firmato).where(Firmato.ente_id == ente_id(), Firmato.tipo == tipo, Firmato.oggetto_id == oggetto_id)
    return list((await db().scalars(q.order_by(Firmato.caricato_il.desc(), Firmato.nome))).all())


def _vista(f: Firmato) -> dict[str, Any]:
    return {"id": f.id, "nome": f.nome, "dimensione": f.dimensione, "firme": f.firme or [], "caricato_da": f.caricato_da, "caricato_il": f.caricato_il}


async def _risposta(tipo: str, oggetto_id: str) -> dict[str, Any]:
    return {"firmati": [_vista(f) for f in await _elenco(tipo, oggetto_id)], "avvertenza": FI.AVVERTENZA}


@bp.get("/<tipo>/<oggetto_id>")
@richiede_voce("contabilita", "mostra")
async def elenco(tipo: str, oggetto_id: str):
    await _oggetto(tipo, oggetto_id, "mostra")
    return await _risposta(tipo, oggetto_id)


@bp.post("/<tipo>/<oggetto_id>")
@richiede_voce("contabilita", "usa")
async def carica(tipo: str, oggetto_id: str):
    """Campo `file`: il documento firmato (PDF firmato o p7m)."""
    await _oggetto(tipo, oggetto_id, "usa")
    file, limite = request.files.get("file"), impostazioni().upload_max_mb
    if file is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nessun file")
    contenuto = await asyncio.to_thread(file.read, limite * 1024 * 1024 + 1)
    if len(contenuto) > limite * 1024 * 1024:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"File oltre {limite} MB")
    try:
        letto = await asyncio.to_thread(FI.analizza, contenuto)
    except FI.FirmaNonLeggibile as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    if not letto.firme:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il file non contiene una firma digitale (PDF firmato o p7m)")
    if errori := list(dict.fromkeys(e for f in letto.firme for e in f.errori)):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "; ".join(errori))
    gia, sha = await _elenco(tipo, oggetto_id), hashlib.sha256(contenuto).hexdigest()
    if any(f.sha256 == sha for f in gia):
        raise ErroreApi(HTTPStatus.CONFLICT, "Questo file è già caricato")
    if len(gia) >= MASSIMO:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Al massimo {MASSIMO} copie firmate: elimina quelle superate")
    nome = Path((file.filename or "firmato").replace("\\", "/")).name[-255:]
    estensione = ".pdf" if contenuto.startswith(b"%PDF-") else ".p7m"
    percorso = f"contabilita/firmati/{ente_id()}/{date.today():%Y}/{nuovo_id()}{estensione}"
    await asyncio.to_thread(archivio.scrivi, impostazioni().archivio_dir, percorso, contenuto)
    db().add(Firmato(id=nuovo_id(), ente_id=ente_id(), tipo=tipo, oggetto_id=oggetto_id, nome=nome, percorso=percorso, sha256=sha, dimensione=len(contenuto),
                     firme=[f.vista() for f in letto.firme], caricato_da=utente().username, caricato_il=datetime.now().replace(microsecond=0)))  # fmt: skip
    audit(db(), utente(), "contab_firmati", oggetto_id, "CARICATO", {"tipo": tipo, "file": nome})
    await db().commit()
    return await _risposta(tipo, oggetto_id)


@bp.get("/file/<firmato_id>")
@richiede_voce("contabilita", "usa")
async def scarica(firmato_id: str):
    f, _ = await _firmato(firmato_id, "usa")
    try:
        contenuto = await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, f.percorso)
    except archivio.FileNonInArchivio as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio di AURA") from e
    return allegato(contenuto, "application/pdf" if f.percorso.endswith(".pdf") else "application/pkcs7-mime", f.nome)


@bp.post("/file/<firmato_id>/archivia")
@richiede_voce("contabilita", "usa")
async def archivia(firmato_id: str):
    """Copia il firmato nella cartella 49_Contab del contratto, senza sovrascrivere."""
    f, x = await _firmato(firmato_id, "usa")
    a = await LAV.ambito(x.contratto_id, x.ordine_id)
    contenuto = await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, f.percorso)
    base = f.nome.removesuffix(".p7m").removesuffix(".pdf")
    percorso = await LAV.archivia(a, contenuto, f"{base} firmato", "pdf" if f.percorso.endswith(".pdf") else "pdf.p7m")
    audit(db(), utente(), "contab_firmati", f.id, "ARCHIVIATO", {"percorso": percorso})
    await db().commit()
    return {"percorso": percorso}


@bp.delete("/file/<firmato_id>")
@richiede_voce("contabilita", "usa")
async def elimina(firmato_id: str):
    f, _ = await _firmato(firmato_id, "usa")
    audit(db(), utente(), "contab_firmati", f.oggetto_id, "ELIMINATO", {"tipo": f.tipo, "file": f.nome, "sha256": f.sha256})
    await db().delete(f)
    await db().commit()
    return nessun_contenuto()
