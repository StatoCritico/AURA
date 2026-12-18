"""mcp-specialistica: server MCP dell'assistente specialistico di AURA (progettazione/aura_specialistica.md,
sezione «Server MCP»).

Espone gli strumenti di common/specialistica/strumenti.py (argomenti, regioni, ricerca nelle fonti
ufficiali, elenco e testo delle fonti, bandi aperti) con il protocollo MCP di common/mcp_server/protocollo.py
(JSON-RPC 2.0 senza SDK) sul trasporto Streamable HTTP, come normattiva-mcp:

    POST /mcp      messaggi JSON-RPC (anche in array), risposta JSON; notifiche: HTTP 202 senza corpo
    GET/DELETE /mcp  405 (nessuno stream SSE, nessuna sessione: ogni richiesta vale da sola)
    GET /healthz   {"status": "ok"} (controllo di Docker)
    GET /ready     controlla database ed ente: 200 o 503

Un server per ente: `SPECIALISTICA_MCP_ENTE` (codice; vuoto = `NOCOBASE_ENTE` o l'unico ente attivo).
Chiave facoltativa: con `SPECIALISTICA_MCP_CHIAVE` ogni richiesta a /mcp deve portarla nell'intestazione
`SPECIALISTICA_MCP_INTESTAZIONE` (predefinita Authorization, «Bearer» facoltativo), come la chiave che
l'amministratore scrive in Archivi → Server MCP. Un'intestazione Origin (richiesta da un browser) è
rifiutata: il server sta sulla rete interna e lo chiamano API, worker o client MCP, mai una pagina web.
Il registro (log) dice strumento, esito e durata di ogni chiamata, mai argomenti né risultati.

Applicazione ASGI minima (nessun framework), servita da uvicorn:
    uvicorn --factory servizio:crea_app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import hmac
import json
import logging
import time
from datetime import date
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
from common.models import Ente
from common.specialistica import strumenti as ST

log = logging.getLogger("mcp_specialistica")

NOME = "aura-specialistica"
VERSIONE = "1.0"
MAX_CORPO = 1024 * 1024
ISTRUZIONI = (
    "Fonti ufficiali dell'assistente specialistico di AURA (Ufficio tecnico): norme nazionali, europee e "
    "regionali vigenti per argomento (ambiente, edilizia, lavori pubblici, antincendio, energia, sicurezza, "
    "impianti), sentenze, pareri, regole tecniche e bandi aperti. Usa elenca_argomenti per i codici degli "
    "argomenti, poi cerca_fonti con la domanda; cita sempre gli estremi e il riferimento (articolo, comma) dei "
    "passaggi. La regione predefinita è quella dell'ente."
)


class ErroreEnte(ErroreStrumento):
    pass


class Servizio:
    """Stato del server: sessioni del database, ente servito (risolto alla prima chiamata), chiave."""

    def __init__(self, sessioni: async_sessionmaker[AsyncSession], *, ente: str = "", chiave: str = "",
                 intestazione: str = "Authorization", embedding=None, oggi: date | None = None):  # fmt: skip
        self.sessioni = sessioni
        self.ente_codice = ente.strip()
        self.chiave = chiave.strip()
        self.intestazione = (intestazione or "Authorization").strip().lower()
        self.embedding = embedding
        self.oggi = oggi
        self._ambito: ST.Ambito | None = None
        self.server = Server(NOME, VERSIONE, [self._strumento(d) for d in ST.STRUMENTI], ISTRUZIONI,
                             titolo="AURA – Assistente specialistico")  # fmt: skip

    def _strumento(self, d: ST.Definizione) -> Strumento:
        async def esegui(argomenti: dict[str, Any]) -> dict[str, Any]:
            async with self.sessioni() as db:
                return await d.funzione(db, await self.ambito(db), argomenti)

        return Strumento(d.nome, d.titolo, d.descrizione, d.schema, esegui)

    async def ambito(self, db: AsyncSession) -> ST.Ambito:
        if self._ambito is not None:
            return self._ambito
        if self.ente_codice:
            ente = await db.scalar(select(Ente).where(Ente.codice == self.ente_codice))
            if ente is None:
                raise ErroreEnte(f"Ente «{self.ente_codice}» non trovato (SPECIALISTICA_MCP_ENTE)")
        else:
            attivi = (await db.scalars(select(Ente).where(Ente.attivo.is_(True)).limit(2))).all()
            if len(attivi) != 1:
                raise ErroreEnte("Più enti nell'installazione: indicare l'ente con SPECIALISTICA_MCP_ENTE")
            ente = attivi[0]
        self._ambito = ST.Ambito(ente.id, ente.codice, embedding=self.embedding, oggi=self.oggi)
        log.info("Server MCP dell'assistente specialistico per l'ente %s", ente.codice)
        return self._ambito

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
            log.exception("Strumento %s non riuscito", s.nome)
            return risultato_strumento({"errore": "Errore interno del server MCP: vedere il log del servizio"}, True)
        finally:
            log.info("tools/call %s %s %d ms", s.nome, esito, (time.monotonic() - inizio) * 1000)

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
        try:
            async with self.sessioni() as db:
                await db.execute(text("SELECT 1"))
                amb = await self.ambito(db)
            return True, amb.ente_codice
        except Exception as e:  # noqa: BLE001
            return False, str(e)[:300]


# --- ASGI ----------------------------------------------------------------------------------------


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
    def __init__(self, servizio: Servizio, chiudi=None):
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
            return await _rispondi(send, 200 if ok else 503, {"status": "ok" if ok else "errore", "ente" if ok else
                                                              "errore": dettaglio})  # fmt: skip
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


def crea_app() -> App:
    """Applicazione configurata dall'ambiente (stesse variabili del database dell'API)."""
    from common.config import get_settings
    from common.db import crea_engine, crea_sessionmaker
    from common.embedding import crea_embedding
    from common.log import configura_da_ambiente

    configura_da_ambiente()
    settings = get_settings()
    engine = crea_engine(settings.database_url)
    try:
        embedding = crea_embedding(settings)
    except ValueError as e:
        log.warning("Ricerca semantica non disponibile: %s", e)
        embedding = None
    servizio = Servizio(crea_sessionmaker(engine), ente=settings.specialistica_mcp_ente or settings.nocobase_ente,
                        chiave=settings.specialistica_mcp_chiave,
                        intestazione=settings.specialistica_mcp_intestazione, embedding=embedding)  # fmt: skip
    if not servizio.chiave:
        log.info("Server MCP senza chiave d'accesso: raggiungibile solo dalla rete interna")

    async def chiudi() -> None:
        if embedding is not None:
            await embedding.close()
        await engine.dispose()

    return App(servizio, chiudi)
