"""Applicazione ASGI minima per i server MCP interni di AURA (trasporto Streamable HTTP senza stream né
sessioni), con lo stesso comportamento di mcp-specialistica/src/servizio.py (19/12/2026, usata da mcp-siseps):

    POST /mcp        messaggi JSON-RPC (anche in array), risposta JSON; notifiche: HTTP 202 senza corpo
    GET/DELETE /mcp  405
    GET /healthz     {"status": "ok"} (controllo di Docker)
    GET /ready       controlla database ed ente: 200 o 503

Chiave facoltativa nell'intestazione scelta («Bearer» facoltativo); un'intestazione Origin (richiesta da un
browser) è rifiutata: il server sta sulla rete interna. Il registro dice strumento, esito e durata di ogni
chiamata, mai argomenti né risultati.
"""

from __future__ import annotations

import hmac
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from common.mcp_server.protocollo import (
    ERRORE_SINTASSI,
    VERSIONI,
    ErroreStrumento,
    Server,
    Strumento,
    errore,
    risultato_strumento,
    valida_argomenti,
)

MAX_CORPO = 1024 * 1024


class ServizioMcp:
    """Server MCP con chiave facoltativa; [pronto] dice se database ed ente rispondono."""

    def __init__(self, server: Server, *, chiave: str = "", intestazione: str = "Authorization",
                 pronto: Callable[[], Awaitable[tuple[bool, str]]] | None = None, log: logging.Logger | None = None):  # fmt: skip
        self.server = server
        self.chiave = chiave.strip()
        self.intestazione = (intestazione or "Authorization").strip().lower()
        self._pronto = pronto
        self.log = log or logging.getLogger("mcp_server")

    async def _visibili(self) -> list[Strumento]:
        return self.server.strumenti

    async def _chiama(self, s: Strumento, argomenti: dict[str, Any]) -> dict[str, Any]:
        inizio = time.monotonic()
        esito = "OK"
        try:
            if messaggio := valida_argomenti(argomenti, s.schema):
                raise ErroreStrumento(messaggio)
            return risultato_strumento(await s.esegui(argomenti))
        except ErroreStrumento as e:
            esito = e.esito
            return risultato_strumento({"errore": str(e)}, True)
        except Exception:  # noqa: BLE001 - l'errore va al modello come risultato, il dettaglio nel log
            esito = "ERRORE"
            self.log.exception("Strumento %s non riuscito", s.nome)
            return risultato_strumento({"errore": "Errore interno del server MCP: vedere il log del servizio"}, True)
        finally:
            self.log.info("tools/call %s %s %d ms", s.nome, esito, (time.monotonic() - inizio) * 1000)

    def autorizzato(self, intestazioni: dict[str, str]) -> bool:
        if not self.chiave:
            return True
        valore = intestazioni.get(self.intestazione, "").strip()
        if valore.lower().startswith("bearer "):
            valore = valore[7:].strip()
        return hmac.compare_digest(valore.encode(), self.chiave.encode())

    async def gestisci(self, messaggio: Any) -> dict[str, Any] | None:
        return await self.server.gestisci(messaggio, self._visibili, self._chiama)

    async def pronto(self) -> tuple[bool, str]:
        if self._pronto is None:
            return True, ""
        try:
            return await self._pronto()
        except Exception as e:  # noqa: BLE001
            return False, str(e)[:300]


async def _rispondi(send, stato: int, corpo: Any = None, intestazioni: dict[str, str] | None = None) -> None:
    dati = b"" if corpo is None else json.dumps(corpo, ensure_ascii=False, default=str).encode()
    h = [(b"content-length", str(len(dati)).encode())]
    if corpo is not None:
        h.append((b"content-type", b"application/json; charset=utf-8"))
    for k, v in (intestazioni or {}).items():
        h.append((k.lower().encode(), v.encode()))
    await send({"type": "http.response.start", "status": stato, "headers": h})
    await send({"type": "http.response.body", "body": dati})


async def _corpo(receive) -> bytes | None:
    dati = bytearray()
    while True:
        m = await receive()
        if m["type"] == "http.disconnect":
            return None
        dati.extend(m.get("body", b""))
        if len(dati) > MAX_CORPO:
            return None
        if not m.get("more_body"):
            return bytes(dati)


class App:
    def __init__(self, servizio: ServizioMcp, chiudi: Callable[[], Awaitable[None]] | None = None):
        self.servizio = servizio
        self._chiudi = chiudi

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "lifespan":
            while True:
                m = await receive()
                if m["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif m["type"] == "lifespan.shutdown":
                    if self._chiudi is not None:
                        await self._chiudi()
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        if scope["type"] != "http":
            return
        metodo, percorso = scope["method"], scope["path"].rstrip("/") or "/"
        h = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        if percorso == "/healthz" and metodo == "GET":
            return await _rispondi(send, 200, {"status": "ok"})
        if percorso == "/ready" and metodo == "GET":
            ok, dettaglio = await self.servizio.pronto()
            return await _rispondi(send, 200 if ok else 503,
                                   {"status": "ok" if ok else "errore", "ente" if ok else "errore": dettaglio})  # fmt: skip
        if percorso != "/mcp":
            return await _rispondi(send, 404, {"errore": "Percorso non trovato: il server MCP risponde su /mcp"})
        if metodo != "POST":
            return await _rispondi(send, 405, {"errore": "Solo POST (nessuno stream, nessuna sessione)"},
                                   {"Allow": "POST"})  # fmt: skip
        if h.get("origin"):
            return await _rispondi(send, 403, errore(None, -32600, "Richieste dal browser non ammesse"))
        if not self.servizio.autorizzato(h):
            return await _rispondi(send, 401, errore(None, -32600, "Chiave mancante o non valida"),
                                   {"WWW-Authenticate": "Bearer"})  # fmt: skip
        versione = h.get("mcp-protocol-version")
        if versione and versione not in VERSIONI:
            return await _rispondi(send, 400, errore(None, -32600, f"Versione del protocollo non supportata: {versione}"))
        corpo = await _corpo(receive)
        if corpo is None:
            return await _rispondi(send, 413, errore(None, -32600, "Richiesta troppo grande"))
        try:
            messaggio = json.loads(corpo)
        except ValueError:
            return await _rispondi(send, 400, errore(None, ERRORE_SINTASSI, "JSON non valido"))
        if isinstance(messaggio, list):
            if not messaggio:
                return await _rispondi(send, 400, errore(None, -32600, "Array vuoto"))
            risposte = [r for r in [await self.servizio.gestisci(m) for m in messaggio] if r is not None]
            return await _rispondi(send, 200, risposte) if risposte else await _rispondi(send, 202)
        risposta = await self.servizio.gestisci(messaggio)
        return await _rispondi(send, 202) if risposta is None else await _rispondi(send, 200, risposta)
