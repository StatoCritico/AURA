"""Client MCP minimo (Streamable HTTP) per la pagina Archivi → Server MCP di AURA.

Serve a provare la connessione a un server MCP configurato e a elencarne gli strumenti
(`tools/list`), senza dipendere dall'SDK: una POST JSON-RPC per messaggio, risposta in JSON
o in Server-Sent Events (`data: {...}`), intestazione `Mcp-Session-Id` se il server la dà.

Compatibilità: prima la stretta di mano classica (`initialize` + `notifications/initialized`);
se il server la rifiuta (es. server di epoca 2026-07-28 come zornade, che accetta le richieste
senza sessione) si chiede `tools/list` direttamente.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import httpx

VERSIONE_PROTOCOLLO = "2025-06-18"
CLIENT = {"name": "AURA", "version": "1.0"}


class ErroreMcp(Exception):
    pass


@dataclass
class EsitoMcp:
    server: dict[str, Any] = field(default_factory=dict)  # serverInfo (nome, versione)
    protocollo: str | None = None
    strumenti: list[dict[str, Any]] = field(default_factory=list)  # name, description
    senza_sessione: bool = False


def _messaggio(r: httpx.Response, id_atteso: int) -> dict[str, Any]:
    """Il messaggio JSON-RPC con l'id atteso, da JSON o da SSE."""
    tipo = r.headers.get("content-type", "")
    candidati: list[Any] = []
    if "text/event-stream" in tipo:
        for blocco in r.text.split("\n\n"):
            dati = "\n".join(riga[5:].lstrip() for riga in blocco.splitlines() if riga.startswith("data:"))
            if dati:
                try:
                    candidati.append(json.loads(dati))
                except ValueError:
                    continue
    else:
        try:
            corpo = r.json()
        except ValueError as e:
            raise ErroreMcp(f"Risposta non JSON (HTTP {r.status_code})") from e
        candidati = corpo if isinstance(corpo, list) else [corpo]
    for m in candidati:
        if isinstance(m, dict) and m.get("id") == id_atteso:
            if "error" in m:
                err = m["error"] or {}
                raise ErroreMcp(f"Errore del server MCP: {err.get('message') or err}")
            return m.get("result") or {}
    raise ErroreMcp("Il server non ha risposto alla richiesta")


class _Sessione:
    def __init__(self, http: httpx.AsyncClient, url: str, intestazioni: dict[str, str] | None):
        self.http, self.url = http, url
        self.base = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
                     **(intestazioni or {})}
        self.sessione: str | None = None
        self.protocollo: str | None = None
        self._id = 0

    def _intestazioni(self) -> dict[str, str]:
        h = dict(self.base)
        if self.sessione:
            h["Mcp-Session-Id"] = self.sessione
        if self.protocollo:
            h["MCP-Protocol-Version"] = self.protocollo
        return h

    async def richiesta(self, metodo: str, parametri: dict | None = None) -> dict[str, Any]:
        self._id += 1
        corpo = {"jsonrpc": "2.0", "id": self._id, "method": metodo, "params": parametri or {}}
        r = await self.http.post(self.url, json=corpo, headers=self._intestazioni())
        if r.status_code in (401, 403):
            raise ErroreMcp(f"Accesso negato (HTTP {r.status_code}): controlla la chiave")
        if r.status_code >= 400:
            raise ErroreMcp(f"HTTP {r.status_code}: {r.text[:200]}")
        if sid := r.headers.get("mcp-session-id"):
            self.sessione = sid
        return _messaggio(r, self._id)

    async def notifica(self, metodo: str) -> None:
        await self.http.post(self.url, json={"jsonrpc": "2.0", "method": metodo}, headers=self._intestazioni())

    async def chiudi(self) -> None:
        if self.sessione:
            try:
                await self.http.delete(self.url, headers=self._intestazioni())
            except httpx.HTTPError:
                pass


async def prova(url: str, intestazioni: dict[str, str] | None = None, http: httpx.AsyncClient | None = None,
                timeout: float = 30.0) -> EsitoMcp:
    """Si collega al server e ne elenca gli strumenti. Solleva ErroreMcp se non riesce."""
    proprio = http is None
    http = http or httpx.AsyncClient(timeout=timeout, follow_redirects=True)
    s = _Sessione(http, url, intestazioni)
    esito = EsitoMcp()
    try:
        try:
            init = await s.richiesta("initialize", {"protocolVersion": VERSIONE_PROTOCOLLO, "capabilities": {},
                                                    "clientInfo": CLIENT})
            esito.server = init.get("serverInfo") or {}
            esito.protocollo = s.protocollo = init.get("protocolVersion") or VERSIONE_PROTOCOLLO
            await s.notifica("notifications/initialized")
        except ErroreMcp as e:
            if "Accesso negato" in str(e):
                raise
            esito.senza_sessione = True  # server senza stretta di mano classica
            s.sessione = s.protocollo = None
        cursore: str | None = None
        for _ in range(20):  # al massimo 20 pagine
            ris = await s.richiesta("tools/list", {"cursor": cursore} if cursore else {})
            for t in ris.get("tools") or []:
                esito.strumenti.append({"nome": t.get("name"), "descrizione": (t.get("description") or "")[:500]})
            cursore = ris.get("nextCursor")
            if not cursore:
                break
        return esito
    except httpx.HTTPError as e:
        raise ErroreMcp(f"Server non raggiungibile: {e.__class__.__name__} {e}".strip()) from e
    finally:
        await s.chiudi()
        if proprio:
            await http.aclose()
