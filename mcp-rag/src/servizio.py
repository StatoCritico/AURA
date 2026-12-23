"""mcp-rag: server MCP che collega AURA (o un client MCP) a un RAG degli archivi dell'ente
(progettazione/aura_rag_mcp.md).

Espone gli strumenti del contratto di common/rag_archivi/contratto.py (descrivi, elenca_archivi,
cerca_passaggi, elenca_documenti, testo_documento), tutti di sola lettura, e li traduce nelle API del RAG
collegato con un adattatore (common/rag_archivi/adattatori: `francesco74` = github.com/francesco74/rag,
`memoria` = archivio di prova). È un «ponte»: un RAG che parla già MCP con il contratto non ne ha bisogno.

Configurazione (variabili d'ambiente, come mcp-specialistica):

    RAG_MCP_ADATTATORE     francesco74 (predefinito) o memoria
    RAG_MCP_URL            indirizzo dell'API del RAG; vuoto = quello di Amministrazione → Configurazione → Collegamento al
    RAG_MCP_CHIAVE_RAG     RAG dell'ente (enti.rag_json, chiave decifrata con CHIAVE_CIFRATURA): si
                           configura una volta sola, nell'interfaccia di AURA, e vale subito (riletta ogni
                           minuto)
    RAG_MCP_ENTE           codice dell'ente servito (vuoto = NOCOBASE_ENTE o l'unico ente attivo)
    RAG_MCP_ARCHIVI        archivi (topic) ammessi, separati da virgole; vuoto = tutti quelli della chiave
    RAG_MCP_CHIAVE         chiave d'accesso facoltativa al server (da scrivere anche in Archivi → Server
    RAG_MCP_INTESTAZIONE   MCP), nell'intestazione indicata (predefinita Authorization, «Bearer» facoltativo)
    RAG_MCP_FILE_MEMORIA   con l'adattatore «memoria»: file JSON dei documenti

Trasporto, chiave, salute e prontezza: common/mcp_server/asgi.py (POST /mcp, /healthz, /ready, come mcp-siseps). Il registro dice
strumento, esito e durata di ogni chiamata, mai argomenti né risultati (la domanda dell'utente non va nel log).

    uvicorn --factory servizio:crea_app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

import httpx

from common.mcp_server.asgi import App, ServizioMcp
from common.mcp_server.protocollo import ErroreStrumento, Server, Strumento
from common.rag_archivi import adattatori as AD
from common.rag_archivi import contratto as C
from common.rag_archivi import strumenti as ST

log = logging.getLogger("mcp_rag")

NOME = "aura-rag"
VERSIONE = "1.0"
RILETTURA_SECONDI = 60.0
ISTRUZIONI = (
    "Archivi documentali dell'ente (atti, contratti, normativa, documentazione tecnica) in un RAG. Usa "
    "elenca_archivi per i codici degli archivi, poi cerca_passaggi con la domanda: restituisce i passaggi dei "
    "documenti, non risposte. Cita sempre documento e parte dei passaggi usati; testo_documento legge un "
    "documento intero a pezzi."
)


class Configurazione:
    """Da dove viene il RAG: variabili d'ambiente o Collegamento al RAG dell'ente nel database."""

    def __init__(self, *, adattatore: str = "francesco74", url: str = "", chiave_rag: str = "", ente: str = "",
                 file_memoria: str = "", sessioni=None, chiave_cifratura: str = "",
                 http: httpx.AsyncClient | None = None, timeout: float = 30.0,
                 orologio: Callable[[], float] = time.monotonic):  # fmt: skip
        self.nome_adattatore = (adattatore or "francesco74").strip().lower()
        self.url, self.chiave_rag = url.strip(), chiave_rag.strip()
        self.ente_codice = ente.strip()
        self.file_memoria = file_memoria.strip()
        self.sessioni = sessioni
        self.chiave_cifratura = chiave_cifratura
        self.http = http
        self.timeout = timeout
        self.orologio = orologio
        self._ente_risolto: str | None = None
        self._adattatore: AD.Adattatore | None = None
        self._chiave_adattatore: tuple | None = None
        self._letta_il: float | None = None
        self._dal_database: tuple[str, str] | None = None

    @property
    def usa_database(self) -> bool:
        return self.nome_adattatore != "memoria" and not self.url

    async def _ente(self, db):
        from sqlalchemy import select

        from common.models import Ente

        if self.ente_codice:
            ente = await db.scalar(select(Ente).where(Ente.codice == self.ente_codice))
            if ente is None:
                raise ErroreStrumento(f"Ente «{self.ente_codice}» non trovato (RAG_MCP_ENTE)")
            return ente
        attivi = (await db.scalars(select(Ente).where(Ente.attivo.is_(True)).limit(2))).all()
        if len(attivi) != 1:
            raise ErroreStrumento("Più enti nell'installazione: indicare l'ente con RAG_MCP_ENTE")
        return attivi[0]

    async def ente(self) -> str | None:
        """Codice dell'ente servito; None se il server non lo sa (RAG dalle variabili e nessun ente indicato)."""
        if self._ente_risolto is not None:
            return self._ente_risolto
        if self.sessioni is None:
            return self.ente_codice or None
        async with self.sessioni() as db:
            self._ente_risolto = (await self._ente(db)).codice
        return self._ente_risolto

    async def _collegamento(self) -> tuple[str, str]:
        """Indirizzo e chiave del RAG dal Collegamento al RAG dell'ente (rilette ogni minuto)."""
        adesso = self.orologio()
        if self._dal_database is not None and self._letta_il is not None and adesso - self._letta_il < RILETTURA_SECONDI:
            return self._dal_database
        if self.sessioni is None:
            raise ErroreStrumento("RAG non configurato: indicare RAG_MCP_URL e RAG_MCP_CHIAVE_RAG")
        from common.rag import RagError, decifra

        async with self.sessioni() as db:
            ente = await self._ente(db)
            self._ente_risolto = ente.codice
            rag = ente.rag_json or {}
        if not rag.get("url") or not rag.get("chiave_cifrata"):
            raise ErroreStrumento(f"L'ente «{ente.codice}» non ha il Collegamento al RAG (Amministrazione → "
                                  "Collegamento al RAG)")  # fmt: skip
        try:
            chiave = decifra(rag["chiave_cifrata"], self.chiave_cifratura)
        except RagError as e:
            raise ErroreStrumento(f"Chiave del RAG non decifrabile: {e} (stessa CHIAVE_CIFRATURA dell'API?)") from e
        self._dal_database, self._letta_il = (rag["url"], chiave), adesso
        return self._dal_database

    async def adattatore(self) -> AD.Adattatore:
        if self.nome_adattatore == "memoria":
            chiave: tuple = ("memoria", self.file_memoria)
            conf: dict[str, Any] = {"file": self.file_memoria}
        else:
            url, chiave_rag = await self._collegamento() if self.usa_database else (self.url, self.chiave_rag)
            if not url or not chiave_rag:
                raise ErroreStrumento("RAG non configurato: manca l'indirizzo o la chiave (RAG_MCP_URL, "
                                      "RAG_MCP_CHIAVE_RAG o Collegamento al RAG dell'ente)")  # fmt: skip
            chiave = (self.nome_adattatore, url, chiave_rag)
            conf = {"url": url, "chiave": chiave_rag, "http": self.http, "timeout": self.timeout}
        if self._adattatore is None or self._chiave_adattatore != chiave:
            if self._adattatore is not None:
                await self._adattatore.chiudi()
            try:
                self._adattatore = AD.crea(self.nome_adattatore, **conf)
            except (ValueError, OSError) as e:
                raise ErroreStrumento(str(e)) from e
            self._chiave_adattatore = chiave
        return self._adattatore

    async def chiudi(self) -> None:
        if self._adattatore is not None:
            await self._adattatore.chiudi()


class Servizio(ServizioMcp):
    """Il server MCP del contratto con la configurazione del RAG (common/mcp_server/asgi.ServizioMcp)."""

    def __init__(self, configurazione: Configurazione, *, chiave: str = "", intestazione: str = "Authorization",
                 archivi: str | list[str] = "", passaggi: int = 8):  # fmt: skip
        self.conf = configurazione
        if isinstance(archivi, str):
            archivi = [a.strip() for a in archivi.split(",") if a.strip()]
        self.ambito = ST.Ambito(ente=None, adattatore=self.conf.adattatore, archivi_ammessi=list(archivi),
                                passaggi_predefiniti=passaggi)  # fmt: skip
        server = Server(NOME, VERSIONE, [self._strumento(d) for d in C.DEFINIZIONI], ISTRUZIONI,
                        titolo="AURA – RAG degli archivi")  # fmt: skip
        super().__init__(server, chiave=chiave, intestazione=intestazione, pronto=self._pronto, log=log)

    def _strumento(self, d: C.Definizione) -> Strumento:
        async def esegui(argomenti: dict[str, Any]) -> dict[str, Any]:
            self.ambito.ente = await self.conf.ente()
            return await ST.esegui(self.ambito, d.nome, argomenti)

        return Strumento(d.nome, d.titolo, d.descrizione, d.schema, esegui, esterno=False)

    async def _pronto(self) -> tuple[bool, str]:
        """Pronto se la configurazione si legge e il RAG elenca gli archivi della chiave."""
        ente = await self.conf.ente()
        ad = await self.conf.adattatore()
        archivi = await ad.archivi()
        if self.ambito.archivi_ammessi:
            archivi = [a for a in archivi if a["codice"] in self.ambito.archivi_ammessi]
        return True, f"{ente or '-'}, adattatore {ad.nome}, {len(archivi)} archivi consultabili"


def crea_app() -> App:
    """Applicazione configurata dall'ambiente."""
    from common.config import get_settings
    from common.log import configura_da_ambiente

    configura_da_ambiente()
    settings = get_settings()
    usa_db = settings.rag_mcp_adattatore.strip().lower() != "memoria" and not settings.rag_mcp_url.strip()
    engine = sessioni = None
    if usa_db or settings.rag_mcp_ente or settings.nocobase_ente:
        from common.db import crea_engine, crea_sessionmaker

        engine = crea_engine(settings.database_url)
        sessioni = crea_sessionmaker(engine)
    http = httpx.AsyncClient(timeout=max(5.0, float(settings.rag_mcp_timeout or 20.0)))
    conf = Configurazione(adattatore=settings.rag_mcp_adattatore, url=settings.rag_mcp_url,
                          chiave_rag=settings.rag_mcp_chiave_rag,
                          ente=settings.rag_mcp_ente or settings.nocobase_ente, file_memoria=settings.rag_mcp_file_memoria,
                          sessioni=sessioni, chiave_cifratura=settings.chiave_cifratura, http=http)  # fmt: skip
    servizio = Servizio(conf, chiave=settings.rag_mcp_chiave, intestazione=settings.rag_mcp_intestazione,
                        archivi=settings.rag_mcp_archivi, passaggi=settings.rag_mcp_passaggi)  # fmt: skip
    if not servizio.chiave:
        log.info("Server MCP senza chiave d'accesso: raggiungibile solo dalla rete interna")
    log.info("RAG degli archivi: adattatore %s, %s", conf.nome_adattatore,
             "Collegamento al RAG dell'ente" if conf.usa_database else "configurazione dalle variabili")  # fmt: skip

    async def chiudi() -> None:
        await conf.chiudi()
        await http.aclose()
        if engine is not None:
            await engine.dispose()

    return App(servizio, chiudi)
