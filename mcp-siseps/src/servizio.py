"""mcp-siseps: server MCP dei dati ospedalieri SISEPS di AURA (progettazione/aura_siseps.md).

Espone gli strumenti di common/siseps/strumenti.py (elenca_strutture, posti_letto, giornate_degenza,
stato_aggiornamento) con il protocollo MCP di common/mcp_server/protocollo.py sul trasporto Streamable HTTP
(common/mcp_server/asgi.py: POST /mcp, /healthz, /ready). Legge solo la copia locale nel database di AURA
(tabelle siseps_*, aggiornate dal worker), mai ReportER in tempo reale.

Un server per ente: `SISEPS_MCP_ENTE` (codice; vuoto = `NOCOBASE_ENTE` o l'unico ente attivo). Chiave
facoltativa: con `SISEPS_MCP_CHIAVE` ogni richiesta a /mcp deve portarla nell'intestazione
`SISEPS_MCP_INTESTAZIONE` (predefinita Authorization, «Bearer» facoltativo), come la chiave che
l'amministratore scrive in Archivi → Server MCP.

    uvicorn --factory servizio:crea_app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.mcp_server.asgi import App, ServizioMcp
from common.mcp_server.protocollo import ErroreStrumento, Server, Strumento
from common.models import Ente
from common.siseps import strumenti as ST

log = logging.getLogger("mcp_siseps")

NOME = "aura-siseps"
VERSIONE = "1.0"
ISTRUZIONI = (
    "Dati ospedalieri dell'azienda sanitaria da SISEPS (ReportER, Regione Emilia-Romagna), copia locale di AURA: "
    "posti letto (Anagrafe strutture) e giornate di degenza e dimessi (banca dati SDO) per presidio, stabilimento "
    "(ospedale fisico), disciplina, distretto e sede di AURA. Usa elenca_strutture per i nomi, poi posti_letto o "
    "giornate_degenza; stato_aggiornamento dice quanto sono recenti. Il dato più fine è lo stabilimento: riporta "
    "sempre gli avvisi quando un valore vale per più sedi insieme, e cita anno e data di rilevazione."
)


class ErroreEnte(ErroreStrumento):
    pass


class Servizio(ServizioMcp):
    def __init__(self, sessioni: async_sessionmaker[AsyncSession], *, ente: str = "", chiave: str = "",
                 intestazione: str = "Authorization"):  # fmt: skip
        self.sessioni = sessioni
        self.ente_codice = ente.strip()
        self._ambito: ST.Ambito | None = None
        server = Server(NOME, VERSIONE, [self._strumento(d) for d in ST.STRUMENTI], ISTRUZIONI,
                        titolo="AURA – Dati ospedalieri SISEPS")  # fmt: skip
        super().__init__(server, chiave=chiave, intestazione=intestazione, pronto=self._pronto_db, log=log)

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
                raise ErroreEnte(f"Ente «{self.ente_codice}» non trovato (SISEPS_MCP_ENTE)")
        else:
            attivi = (await db.scalars(select(Ente).where(Ente.attivo.is_(True)).limit(2))).all()
            if len(attivi) != 1:
                raise ErroreEnte("Più enti nell'installazione: indicare l'ente con SISEPS_MCP_ENTE")
            ente = attivi[0]
        self._ambito = ST.Ambito(ente.id, ente.codice)
        log.info("Server MCP dei dati SISEPS per l'ente %s", ente.codice)
        return self._ambito

    async def _pronto_db(self) -> tuple[bool, str]:
        async with self.sessioni() as db:
            await db.execute(text("SELECT 1"))
            amb = await self.ambito(db)
        return True, amb.ente_codice


def crea_app() -> App:
    """Applicazione configurata dall'ambiente (stesse variabili del database dell'API)."""
    from common.config import get_settings
    from common.db import crea_engine, crea_sessionmaker
    from common.log import configura_da_ambiente

    configura_da_ambiente()
    settings = get_settings()
    engine = crea_engine(settings.database_url)
    servizio = Servizio(crea_sessionmaker(engine), ente=settings.siseps_mcp_ente or settings.nocobase_ente,
                        chiave=settings.siseps_mcp_chiave, intestazione=settings.siseps_mcp_intestazione)  # fmt: skip
    if not servizio.chiave:
        log.info("Server MCP senza chiave d'accesso: raggiungibile solo dalla rete interna")
    return App(servizio, engine.dispose)
