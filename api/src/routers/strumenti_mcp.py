"""Strumenti dei server MCP e richieste di scrittura da approvare (proposte A5 e A6, ramo
mikeoss/strumenti, progettazione/mikeoss_strumenti.md). La logica è in common/strumenti_mcp.py.

- Archivi → Server MCP, sezione «Strumenti»: elenco degli strumenti di un server con la
  classificazione lettura/scrittura (chi vede Archivi); «Aggiorna elenco», correzione della
  classificazione e attiva/disattiva (amministratore dell'ente, come la configurazione dei server).
- Richieste di scrittura: ogni utente vede SOLO le proprie (quelle nate dalle sue conversazioni) e
  solo lui le approva o le rifiuta. L'approvazione esegue gli argomenti salvati nella richiesta, mai
  dati mandati dal browser, una volta sola.

    GET   /api/v1/strumenti-mcp/server/<server_id>/strumenti
    POST  /api/v1/strumenti-mcp/server/<server_id>/strumenti/aggiorna
    PATCH /api/v1/strumenti-mcp/strumenti/<id>            {classificazione: lettura|scrittura|null, attivo}
    GET   /api/v1/strumenti-mcp/richieste?tutte=1
    GET   /api/v1/strumenti-mcp/richieste/<id>
    POST  /api/v1/strumenti-mcp/richieste/<id>/approva
    POST  /api/v1/strumenti-mcp/richieste/<id>/rifiuta
"""

from __future__ import annotations

from http import HTTPStatus
from typing import Literal

from flask import Blueprint, request
from pydantic import BaseModel

from common import strumenti_mcp as S
from common.archivi.modelli import ServerMcp
from deps import amministratore_ente, autenticato, db, ente_id, impostazioni, utente
from web import ErroreApi, corpo

try:  # matrice dei permessi (api/src/auth/gruppi.py): lettura dell'elenco con «Mostra» su Archivi
    from auth.gruppi import richiede_voce  # type: ignore[import-not-found]

    puo_vedere = richiede_voce("archivi", "mostra")
except ImportError:  # pragma: no cover
    puo_vedere = amministratore_ente

bp = Blueprint("strumenti_mcp", __name__, url_prefix="/api/v1/strumenti-mcp")

# le richieste sono dell'utente, qualunque sia il modulo da cui sono nate (assistente, fase 3)
utente_collegato = autenticato(modulo=None)

STATO_HTTP = {"non_trovato": HTTPStatus.NOT_FOUND, "conflitto": HTTPStatus.CONFLICT,
              "non_valido": HTTPStatus.UNPROCESSABLE_ENTITY, "non_consentito": HTTPStatus.FORBIDDEN,
              "non_permesso": HTTPStatus.FORBIDDEN, "server": HTTPStatus.BAD_GATEWAY}  # fmt: skip

_HTTP = None  # i test sostituiscono il client HTTP verso i server MCP


def _errore(e: S.ErroreStrumenti) -> ErroreApi:
    return ErroreApi(STATO_HTTP.get(e.tipo, HTTPStatus.UNPROCESSABLE_ENTITY), str(e))


async def _server(server_id: str) -> ServerMcp:
    m = await db().get(ServerMcp, server_id)
    if m is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Server MCP non trovato")
    return m


class StrumentoModifica(BaseModel):
    classificazione: Literal["lettura", "scrittura"] | None = None  # null: torna quella automatica
    attivo: bool | None = None


# --- strumenti di un server ----------------------------------------------------------------------


@bp.get("/server/<server_id>/strumenti")
@puo_vedere
async def strumenti(server_id: str):
    server = await _server(server_id)
    righe = await S.strumenti(db(), ente_id(), server.id)
    return {"strumenti": [S.vista_strumento(s) for s in righe], "validazione": S.modalita_validazione(),
            "scadenza_minuti": int(S.scadenza().total_seconds() // 60)}  # fmt: skip


@bp.post("/server/<server_id>/strumenti/aggiorna")
@amministratore_ente
async def aggiorna(server_id: str):
    server = await _server(server_id)
    sessione = db()
    try:
        righe = await S.aggiorna_elenco(sessione, ente_id(), server, chiave_cifratura=impostazioni().chiave_cifratura,
                                        utente_id=utente().id, utente_nome=utente().username, http=_HTTP)  # fmt: skip
    except S.ErroreStrumenti as e:
        await sessione.commit()  # il registro delle uscite (diniego) resta
        raise _errore(e) from e
    await sessione.commit()
    return {"strumenti": [S.vista_strumento(s) for s in righe], "validazione": S.modalita_validazione(),
            "scadenza_minuti": int(S.scadenza().total_seconds() // 60)}  # fmt: skip


@bp.route("/strumenti/<strumento_id>", methods=["PATCH", "PUT"])
@amministratore_ente
async def modifica(strumento_id: str):
    dati = corpo(StrumentoModifica)
    inviati = dati.model_fields_set
    sessione = db()
    try:
        s = await S.modifica(sessione, ente_id(), strumento_id, utente_id=utente().id,
                             classificazione=dati.classificazione if "classificazione" in inviati else ...,
                             attivo=dati.attivo)  # fmt: skip
    except S.ErroreStrumenti as e:
        raise _errore(e) from e
    await sessione.commit()
    return S.vista_strumento(s)


# --- richieste di scrittura ----------------------------------------------------------------------


@bp.get("/richieste")
@utente_collegato
async def richieste():
    """Le richieste dell'utente collegato: in attesa (predefinito) o tutte le recenti (`tutte=1`)."""
    sessione = db()
    if await S.scadi(sessione, ente_id()):
        await sessione.commit()
    tutte = request.args.get("tutte") in ("1", "true", "si")
    righe = await S.richieste(sessione, ente_id(), utente().id, None if tutte else (S.IN_ATTESA,), limite=100)
    return {"richieste": [S.vista_richiesta(r) for r in righe]}


@bp.get("/richieste/<richiesta_id>")
@utente_collegato
async def richiesta(richiesta_id: str):
    sessione = db()
    if await S.scadi(sessione, ente_id()):
        await sessione.commit()
    righe = await S.richieste(sessione, ente_id(), utente().id, None, limite=1000)
    for r in righe:
        if r.id == richiesta_id:
            return S.vista_richiesta(r)
    raise ErroreApi(HTTPStatus.NOT_FOUND, "Richiesta non trovata")


@bp.post("/richieste/<richiesta_id>/approva")
@utente_collegato
async def approva(richiesta_id: str):
    """Esegue l'azione approvata (solo chi l'ha generata, una volta sola): 200 con la richiesta in stato
    «eseguita» o «fallita» (con il motivo); 404 se non è dell'utente; 409 se già decisa o scaduta."""
    try:
        r = await S.approva(db(), richiesta_id, ente_id=ente_id(), utente_id=utente().id,
                            chiave_cifratura=impostazioni().chiave_cifratura, utente_nome=utente().username,
                            http=_HTTP)  # fmt: skip
    except S.ErroreStrumenti as e:
        raise _errore(e) from e
    return S.vista_richiesta(r)


@bp.post("/richieste/<richiesta_id>/rifiuta")
@utente_collegato
async def rifiuta(richiesta_id: str):
    try:
        r = await S.rifiuta(db(), richiesta_id, ente_id=ente_id(), utente_id=utente().id)
    except S.ErroreStrumenti as e:
        raise _errore(e) from e
    return S.vista_richiesta(r)
