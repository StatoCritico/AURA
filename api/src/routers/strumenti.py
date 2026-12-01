"""Strumenti (progettazione/strumenti.md): funzioni di uso quotidiano per tutti gli utenti,
non legate a un modulo. Oggi una: da PDF a documento modificabile (DOCX o ODT), con immagini,
intestazione e piè di pagina; le pagine scansionate le legge l'OCR del RAG dell'ente.

Lavora con la coda come il resto dell'app: l'API salva il PDF nell'archivio
(strumenti/<id>/) e crea il lavoro; il worker (coda "strumenti") lo fa convertire al converter
e salva il documento accanto al PDF; l'app segue lo stato e scarica il risultato. Ogni utente
vede solo le proprie conversioni; lavori e file si cancellano dopo un giorno.
"""

import asyncio
from http import HTTPStatus

from flask import Blueprint, request
from pa_common import ingresso
from pa_common.errori import FileNonValido
from sqlalchemy import select

from common import archivio, coda
from common import strumenti as st
from common.models import StatoVerifica, StrumentoLavoro
from deps import autenticato, db, ente_id, impostazioni, notifica, utente
from web import ErroreApi, allegato, file_caricato, nessun_contenuto

from auth.gruppi import con_voce, controlla_voce  # «Mostra» = sola consultazione

bp = Blueprint("strumenti", __name__, url_prefix="/api/v1/strumenti")

# tutti gli utenti dell'ente, qualunque modulo abbia
# AURA: scheda Strumenti → Da PDF a documento modificabile: elenco e stato come prima; nuova
# conversione, eliminazione e scaricamento del file «Usa»
utente_strumenti = con_voce(autenticato(modulo=None), "strumenti.da_pdf")

MAX_IN_ATTESA = 5  # conversioni in coda o in corso per utente
STATI = {StatoVerifica.IN_CODA: "in_coda", StatoVerifica.IN_CORSO: "in_corso",
         StatoVerifica.COMPLETATA: "completata", StatoVerifica.ERRORE: "errore"}  # fmt: skip


def _vista(lavoro: StrumentoLavoro) -> dict:
    richiesta, risultato = lavoro.richiesta or {}, lavoro.risultato or {}
    vista = {
        "id": lavoro.id,
        "nome_file": richiesta.get("nome"),
        "formato": richiesta.get("formato"),
        "stato": STATI.get(lavoro.stato, "in_coda"),
        "creato_il": lavoro.created_at.isoformat() if lavoro.created_at else None,
        "completato_il": lavoro.completato_il.isoformat() if lavoro.completato_il else None,
    }
    if lavoro.stato == StatoVerifica.COMPLETATA:
        vista["risultato"] = {k: risultato.get(k) for k in ("nome", "dimensione", "pagine", "pagine_ocr", "immagini")}
    elif lavoro.stato == StatoVerifica.ERRORE:
        vista["errore"] = lavoro.errore or "Conversione non riuscita"
    elif lavoro.errore:  # in coda per un nuovo tentativo
        vista["avviso"] = "Primo tentativo non riuscito: nuovo tentativo in corso"
    return vista


async def _lavoro_utente(lavoro_id: str) -> StrumentoLavoro:
    lavoro = await db().get(StrumentoLavoro, lavoro_id)
    if lavoro is None or lavoro.ente_id != ente_id() or lavoro.utente_id != utente().id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Conversione non trovata")
    return lavoro


@bp.get("/conversioni")
@utente_strumenti
async def elenco_conversioni():
    """Le conversioni dell'utente (dell'ultimo giorno), dalla più recente."""
    lavori = (await db().scalars(
        select(StrumentoLavoro)
        .where(StrumentoLavoro.ente_id == ente_id(), StrumentoLavoro.utente_id == utente().id)
        .order_by(StrumentoLavoro.created_at.desc(), StrumentoLavoro.id)
    )).all()  # fmt: skip
    return {"conversioni": [_vista(x) for x in lavori], "max_mb": impostazioni().upload_max_mb}


@bp.post("/conversioni")
@utente_strumenti
async def nuova_conversione():
    """Carica un PDF (anche firmato .p7m) da rendere modificabile: campo "file", parametro
    "formato" (docx o odt, predefinito docx). Risponde 202 con il lavoro in coda."""
    formato = (request.form.get("formato") or request.args.get("formato") or "docx").lower()
    if formato not in st.FORMATI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Formato non valido: docx o odt")
    file = file_caricato()
    nome = file.filename or "documento.pdf"
    if ingresso.estensione(nome) not in (".pdf", ".p7m"):
        raise ErroreApi(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Serve un file PDF, anche firmato (.p7m)")
    limite = impostazioni().upload_max_mb * 1024 * 1024
    contenuto = file.read(limite + 1)
    if len(contenuto) > limite:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "File troppo grande")
    try:
        pdf = await asyncio.to_thread(ingresso.verifica, contenuto, nome, {".pdf"})
    except FileNonValido as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    in_attesa = len((await db().scalars(select(StrumentoLavoro.id).where(
        StrumentoLavoro.ente_id == ente_id(), StrumentoLavoro.utente_id == utente().id,
        StrumentoLavoro.stato.in_([StatoVerifica.IN_CODA, StatoVerifica.IN_CORSO]),
    ))).all())  # fmt: skip
    if in_attesa >= MAX_IN_ATTESA:
        raise ErroreApi(
            HTTPStatus.TOO_MANY_REQUESTS, f"Hai già {in_attesa} conversioni in attesa: aspetta che finiscano"
        )
    lavoro = StrumentoLavoro(ente_id=ente_id(), utente_id=utente().id, tipo=st.PDF_EDITABILE, richiesta={})
    sessione = db()
    sessione.add(lavoro)
    await sessione.flush()
    percorso = st.percorso_originale(lavoro.id)
    await asyncio.to_thread(archivio.scrivi, impostazioni().archivio_dir, percorso, pdf.contenuto)
    lavoro.richiesta = {"nome": pdf.nome, "percorso": percorso, "formato": formato, "dimensione": len(pdf.contenuto)}
    try:
        await sessione.commit()
    except Exception:
        await asyncio.to_thread(archivio.elimina, impostazioni().archivio_dir, percorso)
        raise
    await sessione.refresh(lavoro)
    await notifica(coda.STRUMENTI, {"lavoro_id": lavoro.id})
    return _vista(lavoro), HTTPStatus.ACCEPTED


@bp.get("/conversioni/<lavoro_id>")
@utente_strumenti
async def stato_conversione(lavoro_id: str):
    return _vista(await _lavoro_utente(lavoro_id))


@bp.get("/conversioni/<lavoro_id>/file")
@utente_strumenti
@controlla_voce("strumenti.da_pdf", "usa")  # uno scaricamento
async def scarica_conversione(lavoro_id: str):
    """Il documento prodotto."""
    lavoro = await _lavoro_utente(lavoro_id)
    risultato = lavoro.risultato or {}
    if lavoro.stato != StatoVerifica.COMPLETATA or not risultato.get("percorso"):
        raise ErroreApi(HTTPStatus.CONFLICT, "La conversione non è ancora conclusa")
    try:
        contenuto = await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, risultato["percorso"])
    except archivio.FileNonInArchivio as e:
        raise ErroreApi(HTTPStatus.GONE, "Il documento non è più disponibile: ripeti la conversione") from e
    formato = (lavoro.richiesta or {}).get("formato", "docx")
    return allegato(contenuto, st.FORMATI.get(formato, "application/octet-stream"), risultato.get("nome") or f"documento.{formato}")


@bp.delete("/conversioni/<lavoro_id>")
@utente_strumenti
async def elimina_conversione(lavoro_id: str):
    """Elimina la conversione e i suoi file (anche in corso: il risultato non verrà salvato)."""
    lavoro = await _lavoro_utente(lavoro_id)
    await asyncio.to_thread(st.elimina_file, impostazioni().archivio_dir, lavoro)
    await db().delete(lavoro)
    await db().commit()
    return nessun_contenuto()
