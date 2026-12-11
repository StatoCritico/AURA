"""AURA come server MCP (progettazione/aura_mcp.md, funzione B3 della relazione rev. 2).

- `POST /api/v1/mcp`: endpoint MCP (Streamable HTTP, risposte JSON, senza sessione) per i client
  esterni (LibreChat, Claude...), con l'intestazione `Authorization: Bearer <chiave personale>`. La
  chiave identifica l'utente: ogni chiamata agisce con i SUOI permessi (stesse regole di
  `controlla_voce`: chi non vede una voce non ne vede né usa gli strumenti; `tools/list` elenca solo
  quelli permessi). Ogni `tools/call` si registra in `mcp_chiamate` (utente, strumento, esito, durata;
  niente argomenti né risultati) e conta per il limite della chiave (MCP_LIMITE_CHIAMATE ogni
  MCP_FINESTRA_MINUTI minuti, oltre: HTTP 429). Il cookie e il token di sessione dell'app NON valgono qui.
- `/api/v1/mcp/chiavi`: chiavi personali (elenco, creazione con la chiave mostrata una volta sola,
  revoca). Ognuno gestisce le proprie; l'ADMIN anche quelle degli altri utenti dell'ente
  (`utente_id`).
- `/api/v1/mcp/info`: indirizzo del server, limite e strumenti che l'utente collegato può usare.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Any
import re
from urllib.parse import urlparse

from flask import Blueprint, current_app, g, request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

import strumenti_mcp
from deps import amministratore_ente, audit, autenticato, db, ente, ente_richiesta, impostazioni, utente
from web import ErroreApi, corpo, nessun_contenuto
from common import gruppi as G
from common.mcp_server import chiavi as K
from common.mcp_server import protocollo as P
from common.mcp_server.modelli import ChiamataMcp, ChiaveMcp
from common.models import Ente, Ruolo, User
from common import registro_ia  # S2

# S2: esiti delle chiamate MCP -> esiti del registro dell'IA
_ESITI_IA = {"OK": registro_ia.RIUSCITO, "NEGATO": registro_ia.RIFIUTATO, "LIMITE": registro_ia.RIFIUTATO}

log = logging.getLogger("atti_api.mcp")
bp = Blueprint("mcp", __name__, url_prefix="/api/v1/mcp")

VERSIONE = "1.0"
MAX_CHIAVI_ATTIVE = 10
SERVER = P.Server("aura", VERSIONE, strumenti_mcp.STRUMENTI, strumenti_mcp.ISTRUZIONI)


# --- endpoint MCP -----------------------------------------------------------------------------------------


def _jsonrpc(corpo_: Any, stato: int = HTTPStatus.OK, intestazioni: dict[str, str] | None = None):
    return current_app.response_class(json.dumps(corpo_, ensure_ascii=False, default=str), status=stato,
                                      mimetype="application/json", headers=intestazioni or {})  # fmt: skip


def _rifiuto(stato: int, messaggio: str, intestazioni: dict[str, str] | None = None):
    return _jsonrpc(P.errore(None, -32001 if stato == HTTPStatus.UNAUTHORIZED else -32000, messaggio), stato,
                    intestazioni)  # fmt: skip


def _origine_ammessa() -> bool:
    """Protezione dal DNS rebinding (specifica MCP): un'intestazione Origin, se c'è, deve essere
    l'host stesso o una delle origini CORS configurate."""
    origine = request.headers.get("Origin")
    if not origine:
        return True
    if urlparse(origine).netloc.lower() == request.host.lower():
        return True
    return any(o == origine or (o.startswith("^") and re.fullmatch(o, origine)) for o in impostazioni().cors_origini)


async def _chiave_della_richiesta() -> tuple[ChiaveMcp, User] | None:
    intestazione = request.headers.get("Authorization", "")
    valore = intestazione[7:].strip() if intestazione.lower().startswith("bearer ") else ""
    if not K.sembra_chiave(valore):
        return None
    sessione = db()
    chiave = await sessione.scalar(select(ChiaveMcp).where(ChiaveMcp.impronta == K.impronta(valore)))
    if chiave is None or chiave.revocata_il is not None:
        return None
    user = await sessione.get(User, chiave.user_id)
    ente_ = await sessione.get(Ente, chiave.ente_id)
    if user is None or not user.attivo or user.ente_id != chiave.ente_id or ente_ is None or not ente_.attivo:
        return None
    # dal dominio di un altro ente la chiave non vale; da un nome interno (es. http://api:8000) sì
    dominio = await ente_richiesta()
    if dominio is not None and dominio.id != ente_.id:
        return None
    g.ente = ente_
    g.utente = user
    return chiave, user


async def _permesso(s: P.Strumento, voci: dict[str, str] | None = None) -> str | None:
    """None se l'utente della richiesta può usare lo strumento, altrimenti il motivo."""
    user: User = g.utente
    admin = Ruolo.ADMIN in (user.ruoli or [])
    if s.modulo and not ente().modulo_attivo(s.modulo):
        return "Modulo non abilitato per l'ente"
    if s.ruoli and not user.ha_ruolo(Ruolo.ADMIN, *s.ruoli):
        return "Funzione non disponibile per il tuo gruppo"
    if admin or not s.voci:
        return None
    if voci is None:
        _, voci = await G.voci_utente(db(), user)
    if any(G.basta(voci.get(v), G.MOSTRA) for v in s.voci):
        return None
    return "Funzione non disponibile per il tuo gruppo"


async def visibili() -> list[P.Strumento]:
    _, voci = await G.voci_utente(db(), g.utente)
    return [s for s in SERVER.strumenti if await _permesso(s, voci) is None]


async def _ripristina(chiave: ChiaveMcp) -> None:
    """Dopo un errore imprevisto: annulla le modifiche lasciate a metà e ricarica utente ed ente (il
    rollback li fa scadere e nelle sessioni asincrone non si ricaricano da soli)."""
    sessione = db()
    await sessione.rollback()
    if g.get("db_nocobase") is not None:
        await g.db_nocobase.rollback()
    for oggetto in (g.utente, g.ente, chiave):
        await sessione.refresh(oggetto)


async def _registra(chiave: ChiaveMcp | None, strumento: str, esito: str, durata_ms: int, caratteri: int = 0) -> None:
    sessione = db()
    try:
        sessione.add(ChiamataMcp(ente_id=g.ente.id, user_id=g.utente.id, chiave_id=chiave.id if chiave else None,
                                 strumento=strumento[:60], esito=esito, durata_ms=durata_ms))  # fmt: skip
        # S2: anche nel registro dell'IA (solo metadati: caratteri del risultato inviato al client)
        await registro_ia.registra_ia(
            "mcp_server", strumento[:80], esito=_ESITI_IA.get(esito, registro_ia.ERRORE), ente_id=g.ente.id,
            utente=g.utente.username, oggetto="chiave_mcp", oggetto_id=chiave.id if chiave else None,
            caratteri_inviati=caratteri, durata_ms=durata_ms, segnalazioni={"esito_mcp": esito}, sessione=sessione)
        await sessione.commit()
    except Exception:  # noqa: BLE001 - il registro non deve far fallire la risposta
        log.exception("Registro della chiamata MCP non riuscito")


async def _oltre_il_limite(chiave: ChiaveMcp) -> bool:
    imp = impostazioni()
    if imp.mcp_limite_chiamate <= 0:
        return False
    da = datetime.now() - timedelta(minutes=imp.mcp_finestra_minuti)
    n = await db().scalar(select(func.count(ChiamataMcp.id)).where(
        ChiamataMcp.chiave_id == chiave.id, ChiamataMcp.created_at >= da, ChiamataMcp.esito != "LIMITE"))  # fmt: skip
    return (n or 0) >= imp.mcp_limite_chiamate


def _esegui_con(chiave: ChiaveMcp):
    async def chiama(s: P.Strumento, argomenti: dict[str, Any]) -> dict[str, Any]:
        inizio = time.perf_counter()
        esito = "OK"
        try:
            if motivo := await _permesso(s):
                raise P.StrumentoNegato(motivo)
            if problema := P.valida_argomenti(argomenti, s.schema):
                raise P.ErroreStrumento(problema)
            risultato = P.risultato_strumento(await s.esegui(argomenti))
        except P.ErroreStrumento as e:
            esito = e.esito
            risultato = P.risultato_strumento({"errore": str(e), "data_ora": strumenti_mcp._ora()}, errore_=True)
        except Exception:  # noqa: BLE001 - errore imprevisto: al client un messaggio generico
            log.exception("Strumento MCP %s non riuscito", s.nome)
            await _ripristina(chiave)
            esito = "ERRORE"
            risultato = P.risultato_strumento({"errore": "Errore interno del server: riprovare più tardi"},
                                              errore_=True)  # fmt: skip
        await _registra(chiave, s.nome, esito, int((time.perf_counter() - inizio) * 1000),
                        len(json.dumps(risultato, ensure_ascii=False, default=str)))  # S2: caratteri inviati
        log.info("MCP %s: utente %s, %s", s.nome, g.utente.username, esito)
        return risultato

    return chiama


@bp.post("")
async def endpoint():
    imp = impostazioni()
    if not imp.mcp_server_attivo:
        return _rifiuto(HTTPStatus.NOT_FOUND, "Server MCP di AURA non attivo (MCP_SERVER_ATTIVO)")
    if not _origine_ammessa():
        return _rifiuto(HTTPStatus.FORBIDDEN, "Origine non ammessa")
    versione = request.headers.get("MCP-Protocol-Version")
    if versione and versione not in P.VERSIONI:
        return _rifiuto(HTTPStatus.BAD_REQUEST, f"Versione del protocollo non supportata: {versione}")
    trovata = await _chiave_della_richiesta()
    if trovata is None:
        return _rifiuto(HTTPStatus.UNAUTHORIZED, "Chiave MCP mancante, non valida o revocata",
                        {"WWW-Authenticate": 'Bearer realm="AURA MCP"'})
    chiave, user = trovata
    if user.cambio_password:
        return _rifiuto(HTTPStatus.FORBIDDEN, "L'utente della chiave deve prima cambiare la password nell'app")
    adesso = datetime.now().replace(microsecond=0)
    if chiave.ultimo_uso is None or adesso - chiave.ultimo_uso >= timedelta(minutes=1):
        chiave.ultimo_uso = adesso  # al più una scrittura al minuto
        await db().commit()
    try:
        messaggio = json.loads(request.get_data(cache=False, as_text=True) or "")
    except ValueError:
        return _jsonrpc(P.errore(None, P.ERRORE_SINTASSI, "JSON non valido"), HTTPStatus.BAD_REQUEST)
    messaggi = messaggio if isinstance(messaggio, list) else [messaggio]
    if not messaggi:
        return _jsonrpc(P.errore(None, P.RICHIESTA_NON_VALIDA, "Richiesta vuota"), HTTPStatus.BAD_REQUEST)
    chiamate = sum(1 for m in messaggi if isinstance(m, dict) and m.get("method") == "tools/call")
    if chiamate and await _oltre_il_limite(chiave):
        nome = next(((m.get("params") or {}).get("name") for m in messaggi if isinstance(m, dict)
                     and m.get("method") == "tools/call"), "?")  # fmt: skip
        await _registra(chiave, str(nome), "LIMITE", 0)
        minuti = imp.mcp_finestra_minuti
        return _rifiuto(HTTPStatus.TOO_MANY_REQUESTS,
                        f"Troppe chiamate: al massimo {imp.mcp_limite_chiamate} ogni {minuti} minuti per chiave",
                        {"Retry-After": str(minuti * 60)})  # fmt: skip
    risposte = [r for m in messaggi if (r := await SERVER.gestisci(m, visibili, _esegui_con(chiave))) is not None]
    if not risposte:
        return "", HTTPStatus.ACCEPTED  # solo notifiche
    return _jsonrpc(risposte if isinstance(messaggio, list) else risposte[0])


@bp.get("")
@bp.delete("")
async def senza_stream():
    """Nessuno stream SSE né sessioni da chiudere: solo POST (specifica Streamable HTTP)."""
    return _jsonrpc(P.errore(None, P.METODO_SCONOSCIUTO, "Usare POST: il server non apre stream"),
                    HTTPStatus.METHOD_NOT_ALLOWED, {"Allow": "POST"})  # fmt: skip


# --- chiavi personali -------------------------------------------------------------------------------------


class ChiaveIn(BaseModel):
    nome: str = Field(min_length=1, max_length=100)
    utente_id: str | None = None  # solo ADMIN: chiave per un altro utente


def _vista_chiave(c: ChiaveMcp, utenti: dict[str, User] | None = None) -> dict[str, Any]:
    u = (utenti or {}).get(c.user_id)
    return {
        "id": c.id, "nome": c.nome, "prefisso": c.prefisso, "utente_id": c.user_id,
        "utente": (u.nome_completo or u.username) if u else None,
        "creata_il": c.created_at.isoformat(timespec="minutes") if c.created_at else None,
        "creata_da_admin": bool(c.creata_da and c.creata_da != c.user_id),
        "ultimo_uso": c.ultimo_uso.isoformat(timespec="minutes") if c.ultimo_uso else None,
        "revocata_il": c.revocata_il.isoformat(timespec="minutes") if c.revocata_il else None,
        "attiva": c.revocata_il is None,
    }  # fmt: skip


def _indirizzo() -> str:
    return request.host_url.rstrip("/") + "/api/v1/mcp"


async def _utente_bersaglio(utente_id: str | None) -> User:
    """L'utente di cui si gestiscono le chiavi: sé stessi, o un altro utente dell'ente se ADMIN."""
    io = utente()
    if not utente_id or utente_id == io.id:
        return io
    if not io.ha_ruolo(Ruolo.ADMIN):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Solo l'amministratore gestisce le chiavi degli altri utenti")
    u = await db().get(User, utente_id)
    if u is None or u.ente_id != ente().id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Utente non trovato")
    return u


@bp.get("/chiavi")
@autenticato(modulo=None)
async def elenco_chiavi():
    """Chiavi dell'utente (`utente_id`: di un altro utente, solo ADMIN; `tutte=1`: di tutto l'ente, solo
    ADMIN), dalle più recenti; anche le revocate."""
    sessione = db()
    q = select(ChiaveMcp).where(ChiaveMcp.ente_id == ente().id).order_by(ChiaveMcp.created_at.desc())
    if request.args.get("tutte") in ("1", "true", "si"):
        if not utente().ha_ruolo(Ruolo.ADMIN):
            raise ErroreApi(HTTPStatus.FORBIDDEN, "Solo l'amministratore vede le chiavi di tutti")
    else:
        q = q.where(ChiaveMcp.user_id == (await _utente_bersaglio(request.args.get("utente_id"))).id)
    righe = list((await sessione.scalars(q.limit(500))).all())
    ids = {c.user_id for c in righe}
    utenti = {u.id: u for u in (await sessione.scalars(select(User).where(User.id.in_(ids)))).all()} if ids else {}
    return {"chiavi": [_vista_chiave(c, utenti) for c in righe], "indirizzo": _indirizzo(),
            "attivo": impostazioni().mcp_server_attivo}  # fmt: skip


@bp.post("/chiavi")
@autenticato(modulo=None)
async def nuova_chiave():
    """Crea una chiave: il valore si restituisce SOLO qui, nel database resta l'impronta."""
    dati = corpo(ChiaveIn)
    bersaglio = await _utente_bersaglio(dati.utente_id)
    if not bersaglio.attivo:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "L'utente è disattivato")
    sessione = db()
    attive = await sessione.scalar(select(func.count(ChiaveMcp.id)).where(
        ChiaveMcp.user_id == bersaglio.id, ChiaveMcp.revocata_il.is_(None)))  # fmt: skip
    if (attive or 0) >= MAX_CHIAVI_ATTIVE:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Al massimo {MAX_CHIAVI_ATTIVE} chiavi attive: revocane una")
    valore = K.nuova()
    c = ChiaveMcp(ente_id=ente().id, user_id=bersaglio.id, nome=dati.nome.strip(), prefisso=K.prefisso(valore),
                  impronta=K.impronta(valore), creata_da=utente().id)  # fmt: skip
    sessione.add(c)
    await sessione.flush()
    audit(sessione, utente(), "mcp_chiave", c.id, "CREATA", {"utente": bersaglio.username, "nome": c.nome})
    await sessione.commit()
    await sessione.refresh(c)
    return {**_vista_chiave(c, {bersaglio.id: bersaglio}), "chiave": valore, "indirizzo": _indirizzo(),
            "avviso": "Copia la chiave ora: non sarà più mostrata."}, HTTPStatus.CREATED  # fmt: skip


@bp.delete("/chiavi/<chiave_id>")
@autenticato(modulo=None)
async def revoca_chiave(chiave_id: str):
    sessione = db()
    c = await sessione.get(ChiaveMcp, chiave_id)
    if c is None or c.ente_id != ente().id or (c.user_id != utente().id and not utente().ha_ruolo(Ruolo.ADMIN)):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Chiave non trovata")
    if c.revocata_il is None:
        c.revocata_il = datetime.now().replace(microsecond=0)
        c.revocata_da = utente().id
        audit(sessione, utente(), "mcp_chiave", c.id, "REVOCATA", {"nome": c.nome})
        await sessione.commit()
    return nessun_contenuto()


@bp.get("/info")
@autenticato(modulo=None)
async def info():
    """Indirizzo, limite e strumenti che l'utente collegato può usare con una sua chiave."""
    imp = impostazioni()
    return {
        "attivo": imp.mcp_server_attivo, "indirizzo": _indirizzo(),
        "intestazione": "Authorization: Bearer <chiave>",
        "limite": {"chiamate": imp.mcp_limite_chiamate, "minuti": imp.mcp_finestra_minuti},
        "strumenti": [{"nome": s.nome, "titolo": s.titolo, "descrizione": s.descrizione, "esterno": s.esterno}
                      for s in await visibili()],
    }  # fmt: skip


@bp.get("/chiamate")
@amministratore_ente
async def chiamate():
    """Ultime chiamate agli strumenti dell'ente (registro: utente, strumento, esito, durata)."""
    sessione = db()
    righe = list((await sessione.scalars(select(ChiamataMcp).where(ChiamataMcp.ente_id == ente().id)
                                         .order_by(ChiamataMcp.id.desc()).limit(200))).all())  # fmt: skip
    ids = {r.user_id for r in righe if r.user_id}
    utenti = {u.id: u.username for u in (await sessione.scalars(select(User).where(User.id.in_(ids)))).all()} if ids else {}
    return {"chiamate": [{"quando": r.created_at.isoformat(timespec="seconds") if r.created_at else None,
                          "utente": utenti.get(r.user_id), "strumento": r.strumento, "esito": r.esito,
                          "durata_ms": r.durata_ms} for r in righe]}  # fmt: skip
