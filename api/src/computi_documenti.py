"""Parti comuni ai documenti che nascono da un computo (31/12/2026): PDF, disciplinare tecnico, congruità dell'offerta."""

from __future__ import annotations

import asyncio
from http import HTTPStatus
from typing import Any

import contabilita_lavori as L
from composizione import formato_documenti
from deps import db, db_dati_ente, ente_id, impostazioni, risorse, utente
from flask import request
from sqlalchemy import select
from web import ErroreApi, allegato

from common import ricerca_documenti as rd
from common.contabilita import computo_bozza as B
from common.contabilita.modelli import BozzaComputo, FileXpwe
from common.contabilita.xpwe import DocumentoXpwe
from common.contabilita.modelli_documenti import Offerta
from common.contratti.modelli import PropostaContratto
from common.documenti import DocumentiError
from common.models import Struttura

SCHEDA = "contabilita.computi"
NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY
BOZZA, FILE = "bozza", "file"
MIME = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "odt": "application/vnd.oasis.opendocument.text", "pdf": "application/pdf"}


async def scrivibile(contratto_id: int | None) -> None:
    """403 se il contratto non è fra i propri. Solo per la congruità dell'offerta, che è una valutazione del RUP: PDF e disciplinari seguono il permesso di
    Computi e SAL, come il resto della scheda."""
    if contratto_id is not None and not (await rd.permessi(db(), db_dati_ente(), utente(), ente_id())).contratto_visibile(str(contratto_id)):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Puoi modificare solo i documenti dei tuoi contratti")


async def riga(modello, id_: str, nome: str, *, scrivi: bool = False):
    x = await L.riga(modello, id_, nome)
    if scrivi and modello is Offerta:
        await scrivibile(x.contratto_id)
    return x


async def computo(tipo: str | None, id_: str | None) -> tuple[DocumentoXpwe, BozzaComputo | FileXpwe, str]:
    """(documento, riga, titolo) di un computo in preparazione o di un file di Computi e SAL."""
    if tipo == BOZZA:
        b = await L.riga(BozzaComputo, id_, "Computo in preparazione")
        try:
            return await asyncio.to_thread(B.documento, b.dati, b.oggetto or b.titolo), b, b.titolo
        except B.BozzaNonValida as e:
            raise ErroreApi(NON_VALIDO, str(e)) from e
    if tipo == FILE:
        f = await L.riga(FileXpwe, id_, "File")
        return await L.documento(f), f, f.titolo or f.nome_file
    raise ErroreApi(NON_VALIDO, "Scegli un computo in preparazione o un file di Computi e SAL")


def caricato(estensioni: tuple[str, ...], che_cosa: str) -> tuple[bytes, str]:
    """Il file della richiesta (`file`) e il suo nome."""
    f = request.files.get("file")
    if f is None or not f.filename:
        raise ErroreApi(NON_VALIDO, f"Scegli {che_cosa}")
    nome = f.filename.replace("\\", "/").rsplit("/", 1)[-1][-255:]
    if not nome.lower().endswith(estensioni):
        raise ErroreApi(NON_VALIDO, f"Serve {che_cosa} ({', '.join(estensioni)})")
    limite = impostazioni().upload_max_mb * 1024 * 1024
    contenuto = f.read(limite + 1)
    if len(contenuto) > limite:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"File troppo grande: il massimo è {impostazioni().upload_max_mb} MB")
    return contenuto, nome


def conflitto(cosa: str) -> ErroreApi:
    return ErroreApi(HTTPStatus.CONFLICT, f"{cosa} è stato salvato da un'altra finestra o da un collega: riaprilo prima di modificarlo")


def di_chi(modello, contratto_id: int | None, ordine_id: str | None = None) -> list[Any]:
    """Condizioni comuni degli elenchi: l'ente, non eliminati, il contratto (o nessuno)."""
    c = [modello.ente_id == ente_id(), modello.eliminato_il.is_(None), modello.contratto_id.is_(None) if contratto_id is None else modello.contratto_id == contratto_id]
    if hasattr(modello, "ordine_id") and contratto_id is not None:
        c.append(modello.ordine_id.is_(None) if not ordine_id else modello.ordine_id == ordine_id)
    return c


async def struttura(contratto_id: int | None) -> Struttura | None:
    """L'unità operativa per la carta intestata: quella dell'affidamento, altrimenti quella di chi scrive (come composizione.struttura_atto)."""
    scelta = None
    if contratto_id is not None:
        scelta = await db().scalar(select(PropostaContratto.struttura_id).where(PropostaContratto.ente_id == ente_id(), PropostaContratto.contratto_id == contratto_id).limit(1))
    scelta = scelta or utente().struttura_id
    return await db().get(Struttura, scelta) if scelta else None


async def consegna(odt: bytes, nome: str):
    """Il documento nel formato chiesto (`formato`: docx, odt, pdf; predefinito quello dell'ente, di norma docx)."""
    formato = (request.args.get("formato") or await formato_documenti(db(), ente_id())).lower()
    if formato not in MIME:
        raise ErroreApi(NON_VALIDO, "Formato non previsto: docx, odt o pdf")
    if formato != "odt":
        try:
            odt = await risorse().documenti.converti(odt, "documento.odt", formato)
        except DocumentiError as e:
            raise ErroreApi(HTTPStatus.BAD_GATEWAY, f"Conversione in {formato} non riuscita: {e}. Prova con odt") from e
    return allegato(odt, MIME[formato], f"{L.nome_sicuro(nome)}.{formato}")
