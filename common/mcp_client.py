"""Client MCP minimo (Streamable HTTP) per la pagina Archivi → Server MCP di AURA.

Serve a provare la connessione a un server MCP configurato e a elencarne gli strumenti
(`tools/list`), senza dipendere dall'SDK: una POST JSON-RPC per messaggio, risposta in JSON
o in Server-Sent Events (`data: {...}`), intestazione `Mcp-Session-Id` se il server la dà.

`Connessione` (stretta di mano una volta, poi più `tools/call`) e `intestazioni` servono a chi usa
gli strumenti di un server configurato (es. l'assistente specialistico con mcp-specialistica).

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


def intestazioni(intestazione: str | None, segreto_cifrato: str | None, chiave_cifratura: str) -> dict[str, str]:
    """Intestazione di autenticazione di un server di Archivi → Server MCP (chiave cifrata con
    CHIAVE_CIFRATURA; «Bearer» aggiunto con Authorization se manca)."""
    if not (segreto_cifrato and intestazione):
        return {}
    from common.cifratura import decifra

    chiave = decifra(segreto_cifrato, chiave_cifratura, "La chiave del server MCP")
    if intestazione.lower() == "authorization" and not chiave.lower().startswith(("bearer ", "basic ")):
        chiave = f"Bearer {chiave}"
    return {intestazione: chiave}


class Connessione:
    """Connessione a un server MCP per chiamarne più strumenti di fila (assistente specialistico:
    server interno di AURA, strumenti di sola lettura). Prima di chiamare, il chiamante controlla con
    `common.strumenti_mcp.verifica_lettura` che lo strumento non sia classificato «scrittura» o disattivato
    (A5); per i server esterni e per le scritture l'unico punto di chiamata è `strumenti_mcp.chiama_strumento`.

        async with Connessione(url, intestazioni) as c:
            dati = await c.chiama("cerca_fonti", {...})

    `chiama` restituisce il risultato strutturato (`structuredContent`, o il JSON del testo) e solleva
    ErroreMcp se lo strumento risponde con un errore (`isError`) o il server non è raggiungibile."""

    def __init__(self, url: str, intestazioni_http: dict[str, str] | None = None, http: httpx.AsyncClient | None = None,
                 timeout: float = 30.0):  # fmt: skip
        self.url, self.intestazioni_http, self.timeout = url, intestazioni_http, timeout
        self._proprio = http is None
        self._http = http
        self._s: _Sessione | None = None
        self.server: dict[str, Any] = {}

    async def __aenter__(self) -> Connessione:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=self.timeout, follow_redirects=True)
        self._s = _Sessione(self._http, self.url, self.intestazioni_http)
        try:
            try:
                init = await self._s.richiesta("initialize", {"protocolVersion": VERSIONE_PROTOCOLLO, "capabilities": {},
                                                              "clientInfo": CLIENT})  # fmt: skip
                self.server = init.get("serverInfo") or {}
                self._s.protocollo = init.get("protocolVersion") or VERSIONE_PROTOCOLLO
                await self._s.notifica("notifications/initialized")
            except ErroreMcp as e:
                if "Accesso negato" in str(e):
                    raise
                self._s.sessione = self._s.protocollo = None  # server senza stretta di mano classica
        except httpx.HTTPError as e:
            await self._chiudi()
            raise ErroreMcp(f"Server non raggiungibile: {e.__class__.__name__} {e}".strip()) from e
        except BaseException:
            await self._chiudi()
            raise
        return self

    async def __aexit__(self, *_exc) -> None:
        await self._chiudi()

    async def _chiudi(self) -> None:
        if self._s is not None:
            try:
                await self._s.chiudi()
            except Exception:  # noqa: BLE001 - la chiusura non deve coprire l'errore vero
                pass
        if self._proprio and self._http is not None:
            await self._http.aclose()
            self._http = None

    async def chiama(self, nome: str, argomenti: dict[str, Any]) -> dict[str, Any]:
        assert self._s is not None, "usare Connessione con async with"
        try:
            ris = await self._s.richiesta("tools/call", {"name": nome, "arguments": argomenti})
        except httpx.HTTPError as e:
            raise ErroreMcp(f"Server non raggiungibile: {e.__class__.__name__} {e}".strip()) from e
        testo = "\n".join(c.get("text") or "" for c in ris.get("content") or [] if c.get("type") == "text")
        dati = ris.get("structuredContent")
        if not isinstance(dati, dict):
            try:
                dati = json.loads(testo) if testo else {}
            except ValueError:
                dati = {"testo": testo}
        if ris.get("isError"):
            messaggio = dati.get("errore") if isinstance(dati, dict) else None
            raise ErroreMcp(f"{nome}: {messaggio or testo[:300] or 'errore dello strumento'}")
        return dati if isinstance(dati, dict) else {"risultato": dati}


# --- A5 (ramo mikeoss/strumenti): elenco completo e chiamata, per common/strumenti_mcp.py ------------


class EsitoIncerto(ErroreMcp):
    """La richiesta potrebbe essere arrivata al server (risposta persa, tempo scaduto in lettura):
    non si sa se lo strumento è stato eseguito. Non si ripete in automatico."""


async def _apri(s: _Sessione) -> dict[str, Any]:
    """Stretta di mano classica se il server la accetta, altrimenti nessuna sessione (come `prova`)."""
    try:
        init = await s.richiesta("initialize", {"protocolVersion": VERSIONE_PROTOCOLLO, "capabilities": {},
                                                "clientInfo": CLIENT})
        s.protocollo = init.get("protocolVersion") or VERSIONE_PROTOCOLLO
        await s.notifica("notifications/initialized")
        return init.get("serverInfo") or {}
    except ErroreMcp as e:
        if "Accesso negato" in str(e):
            raise
        s.sessione = s.protocollo = None
        return {}


async def elenco_strumenti(url: str, intestazioni: dict[str, str] | None = None, http: httpx.AsyncClient | None = None,
                           timeout: float = 30.0) -> list[dict[str, Any]]:  # fmt: skip
    """Gli strumenti del server così come li dà `tools/list` (name, description, inputSchema,
    annotations), tutte le pagine. Solleva ErroreMcp se non riesce."""
    proprio = http is None
    http = http or httpx.AsyncClient(timeout=timeout, follow_redirects=True)
    s = _Sessione(http, url, intestazioni)
    strumenti: list[dict[str, Any]] = []
    try:
        await _apri(s)
        cursore: str | None = None
        for _ in range(20):  # al massimo 20 pagine
            ris = await s.richiesta("tools/list", {"cursor": cursore} if cursore else {})
            strumenti.extend(t for t in ris.get("tools") or [] if isinstance(t, dict) and t.get("name"))
            cursore = ris.get("nextCursor")
            if not cursore:
                break
        return strumenti
    except httpx.HTTPError as e:
        raise ErroreMcp(f"Server non raggiungibile: {e.__class__.__name__} {e}".strip()) from e
    finally:
        await s.chiudi()
        if proprio:
            await http.aclose()


async def chiama(url: str, nome: str, argomenti: dict[str, Any], intestazioni: dict[str, str] | None = None,
                 http: httpx.AsyncClient | None = None, timeout: float = 60.0) -> dict[str, Any]:  # fmt: skip
    """`tools/call`: il risultato del server (content, isError, structuredContent). Una richiesta sola,
    nessun nuovo tentativo. ErroreMcp se la richiesta certamente non è partita o il server ha risposto
    con un errore; EsitoIncerto se è partita e la risposta si è persa."""
    proprio = http is None
    http = http or httpx.AsyncClient(timeout=timeout, follow_redirects=True)
    s = _Sessione(http, url, intestazioni)
    try:
        try:
            await _apri(s)
        except httpx.HTTPError as e:
            raise ErroreMcp(f"Server non raggiungibile: {e.__class__.__name__} {e}".strip()) from e
        try:
            return await s.richiesta("tools/call", {"name": nome, "arguments": argomenti})
        except ErroreMcp as e:
            # risposta arrivata ma rotta (HTTP 5xx, non JSON, senza il messaggio atteso): la richiesta
            # era arrivata al server, l'esito non si conosce. Errore JSON-RPC o 4xx: non eseguita.
            if str(e).startswith(("HTTP 5", "Risposta non JSON", "Il server non ha risposto")):
                raise EsitoIncerto(f"{e}: non si sa se lo strumento è stato eseguito") from e
            raise
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise ErroreMcp(f"Server non raggiungibile: {e.__class__.__name__}".strip()) from e
        except httpx.HTTPError as e:
            raise EsitoIncerto(f"Risposta del server persa ({e.__class__.__name__}): non si sa se lo strumento "
                               "è stato eseguito") from e
    finally:
        await s.chiudi()
        if proprio:
            await http.aclose()


def testo_risultato(risultato: dict[str, Any]) -> str:
    """I contenuti di tipo text del risultato, uniti (come common/archivi/zornade.py)."""
    return "\n".join(c.get("text") or "" for c in risultato.get("content") or []
                     if isinstance(c, dict) and c.get("type") == "text")
