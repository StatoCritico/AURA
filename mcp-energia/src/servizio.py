"""mcp-energia: server MCP dei dati dell'energia (progettazione/aura_energia_collegamenti.md).

Espone gli strumenti di common/energia/strumenti.py con il protocollo MCP di common/mcp_server (POST /mcp, /healthz,
/ready). SOLA lettura sulle tabelle `energia_*` di AURA (nel database dei dati, NOCOBASE_DATABASE_URL; vuoto = lo
stesso di AURA); nessuna richiesta verso l'esterno, nessun nominativo nelle risposte.

Un server per ente: `ENERGIA_MCP_ENTE` (codice; vuoto = `NOCOBASE_ENTE` o l'unico ente attivo). Chiave facoltativa
`ENERGIA_MCP_CHIAVE`, nell'intestazione `ENERGIA_MCP_INTESTAZIONE` (predefinita Authorization), da scrivere anche in
Archivi → Server MCP.

    uvicorn --factory servizio:crea_app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.energia import strumenti as ST
from common.mcp_server.asgi import App, ServizioMcp
from common.mcp_server.protocollo import ErroreStrumento, Server, Strumento
from common.models import Ente

log = logging.getLogger("mcp_energia")

NOME = "aura-energia"
VERSIONE = "1.0"
ISTRUZIONI = (
    "Dati dell'energia dell'ente dagli archivi di AURA (sola lettura): sedi, APE e diagnosi, impianti di autoproduzione, "
    "consumi, comunità energetiche e pratiche GSE. Per una sede usa cerca_sedi e poi scheda_energetica; per i confronti "
    "consumi, impianti e copertura_certificazioni. Cita sempre anno e unità di misura e riporta gli avvisi: un dato che "
    "manca in AURA non significa che non esista."
)


class Servizio(ServizioMcp):
    def __init__(self, sessioni: async_sessionmaker[AsyncSession], *, sessioni_dati: async_sessionmaker[AsyncSession] | None = None,
                 ente: str = "", ente_dati: str = "", chiave: str = "", intestazione: str = "Authorization"):  # fmt: skip
        """[sessioni_dati]: database dei dati dell'energia (lo stesso di AURA se non indicato); [ente_dati]: l'ente a cui
        appartengono (NOCOBASE_ENTE; vuoto = l'ente servito)."""
        self.sessioni = sessioni
        self.sessioni_dati = sessioni_dati or sessioni
        self.ente_codice, self.ente_dati = ente.strip(), ente_dati.strip()
        self._ente: str | None = None
        server = Server(NOME, VERSIONE, [self._strumento(d) for d in ST.STRUMENTI], ISTRUZIONI, titolo="AURA – Energia")
        super().__init__(server, chiave=chiave, intestazione=intestazione, pronto=self._pronto_db, log=log)

    def _strumento(self, d: ST.Definizione) -> Strumento:
        async def esegui(argomenti: dict[str, Any]) -> dict[str, Any]:
            codice = await self.ente()
            async with self.sessioni_dati() as dati:
                return await d.funzione(dati, ST.Ambito(codice), argomenti)

        return Strumento(d.nome, d.titolo, d.descrizione, d.schema, esegui)

    async def ente(self) -> str:
        """Codice dell'ente servito, solo se i dati dell'energia sono suoi (sono di un ente solo: NOCOBASE_ENTE)."""
        if self._ente is None:
            async with self.sessioni() as db:
                if self.ente_codice:
                    codice = await db.scalar(select(Ente.codice).where(Ente.codice == self.ente_codice))
                    if codice is None:
                        raise ErroreStrumento(f"Ente «{self.ente_codice}» non trovato (ENERGIA_MCP_ENTE)")
                else:
                    attivi = (await db.scalars(select(Ente.codice).where(Ente.attivo.is_(True)).limit(2))).all()
                    if len(attivi) != 1:
                        raise ErroreStrumento("Più enti nell'installazione: indicare l'ente con ENERGIA_MCP_ENTE")
                    codice = attivi[0]
            if self.ente_dati and self.ente_dati != codice:
                raise ErroreStrumento(f"I dati dell'energia di questa installazione non sono dell'ente «{codice}»")
            self._ente = codice
            log.info("Server MCP dei dati dell'energia per l'ente %s", codice)
        return self._ente

    async def _pronto_db(self) -> tuple[bool, str]:
        async with self.sessioni_dati() as dati:
            await dati.execute(text("SELECT 1"))
        return True, await self.ente()


def crea_app() -> App:
    """Applicazione configurata dall'ambiente (stesse variabili del database dell'API)."""
    from common.config import get_settings
    from common.db import crea_engine, crea_sessionmaker
    from common.log import configura_da_ambiente
    from common.nocobase.db import crea_engine_nocobase

    configura_da_ambiente()
    s = get_settings()
    engine = crea_engine(s.database_url)
    engine_dati = crea_engine_nocobase(s.nocobase_database_url)
    servizio = Servizio(crea_sessionmaker(engine), sessioni_dati=crea_sessionmaker(engine_dati) if engine_dati else None,
                        ente=s.energia_mcp_ente or s.nocobase_ente, ente_dati=s.nocobase_ente, chiave=s.energia_mcp_chiave,
                        intestazione=s.energia_mcp_intestazione)  # fmt: skip
    if not servizio.chiave:
        log.info("Server MCP senza chiave d'accesso: raggiungibile solo dalla rete interna")

    async def chiudi() -> None:
        await engine.dispose()
        if engine_dati is not None:
            await engine_dati.dispose()

    return App(servizio, chiudi)
