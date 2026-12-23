"""mcp-protocollo: server MCP del protocollo informatico e della corrispondenza dei contratti (progettazione/aura_corrispondenza.md).

Espone gli strumenti di common/corrispondenza/strumenti.py con il protocollo MCP di common/mcp_server (POST /mcp, /healthz,
/ready). Legge la corrispondenza ricostruita dal worker; solo `verifica_protocollo` chiede in linea al web service SOAP del
protocollo (Maggioli J-Iride / Sicr@Web), con l'indirizzo e l'accesso scritti in Archivi → Server MCP. Sola lettura.

Un server per ente: `PROTOCOLLO_MCP_ENTE` (codice; vuoto = `NOCOBASE_ENTE` o l'unico ente attivo). Chiave facoltativa
`PROTOCOLLO_MCP_CHIAVE`, nell'intestazione `PROTOCOLLO_MCP_INTESTAZIONE` (predefinita Authorization), da scrivere anche in
Archivi → Server MCP. `CHIAVE_CIFRATURA` come nell'API, per leggere il CID salvato.

    uvicorn --factory servizio:crea_app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.corrispondenza import strumenti as ST
from common.corrispondenza.registro import collegamento
from common.mcp_server.asgi import App, ServizioMcp
from common.mcp_server.protocollo import ErroreStrumento, Server, Strumento
from common.models import Ente
from common.protocollo.maggioli import Protocollo

log = logging.getLogger("mcp_protocollo")

NOME = "aura-protocollo"
VERSIONE = "1.0"
ISTRUZIONI = (
    "Corrispondenza dei contratti dell'ente (lettere, PEC, e-mail) e numeri del protocollo informatico, in sola lettura. Per la "
    "storia di un contratto usa cronologia_contratto; per una ricerca cerca_corrispondenza. Cita sempre numero e data di protocollo "
    "e segnala le righe da verificare. Una lettera assente non è per forza mai arrivata: può non essere archiviata nella cartella."
)


class Servizio(ServizioMcp):
    def __init__(self, sessioni: async_sessionmaker[AsyncSession], *, sessioni_archivio: async_sessionmaker[AsyncSession] | None = None,
                 ente: str = "", ente_archivio: str = "", chiave: str = "", intestazione: str = "Authorization", chiave_cifratura: str = "",
                 crea_protocollo=Protocollo):  # fmt: skip
        self.sessioni = sessioni
        self.sessioni_archivio = sessioni_archivio or sessioni
        self.ente_codice, self.ente_archivio = ente.strip(), ente_archivio.strip()
        self.chiave_cifratura = chiave_cifratura
        self.crea_protocollo = crea_protocollo
        self._ente: tuple[str, str] | None = None
        server = Server(NOME, VERSIONE, [self._strumento(d) for d in ST.STRUMENTI], ISTRUZIONI, titolo="AURA – Protocollo e corrispondenza")
        super().__init__(server, chiave=chiave, intestazione=intestazione, pronto=self._pronto_db, log=log)

    def _protocollo(self, imp) -> Protocollo | None:
        c = collegamento(imp, self.chiave_cifratura)
        return self.crea_protocollo(c) if c is not None else None

    def _strumento(self, d: ST.Definizione) -> Strumento:
        async def esegui(argomenti: dict[str, Any]) -> dict[str, Any]:
            async with self.sessioni() as db, self.sessioni_archivio() as dbn:
                ente_id, codice = await self.ente(db)
                propri = not self.ente_archivio or self.ente_archivio == codice
                return await d.funzione(db, ST.Ambito(ente_id, codice, dbn if propri else None, self._protocollo), argomenti)

        return Strumento(d.nome, d.titolo, d.descrizione, d.schema, esegui)

    async def ente(self, db: AsyncSession) -> tuple[str, str]:
        if self._ente is None:
            if self.ente_codice:
                trovato = await db.scalar(select(Ente).where(Ente.codice == self.ente_codice))
                if trovato is None:
                    raise ErroreStrumento(f"Ente «{self.ente_codice}» non trovato (PROTOCOLLO_MCP_ENTE)")
            else:
                attivi = (await db.scalars(select(Ente).where(Ente.attivo.is_(True)).limit(2))).all()
                if len(attivi) != 1:
                    raise ErroreStrumento("Più enti nell'installazione: indicare l'ente con PROTOCOLLO_MCP_ENTE")
                trovato = attivi[0]
            self._ente = trovato.id, trovato.codice
        return self._ente

    async def _pronto_db(self) -> tuple[bool, str]:
        async with self.sessioni() as db:
            await db.execute(text("SELECT 1"))
            return True, (await self.ente(db))[1]


def crea_app() -> App:
    """Applicazione configurata dall'ambiente (stesse variabili del database dell'API)."""
    from common.config import get_settings
    from common.db import crea_engine, crea_sessionmaker
    from common.log import configura_da_ambiente
    from common.nocobase.db import crea_engine_nocobase

    configura_da_ambiente()
    s = get_settings()
    engine = crea_engine(s.database_url)
    engine_archivio = crea_engine_nocobase(s.nocobase_database_url)
    servizio = Servizio(crea_sessionmaker(engine), sessioni_archivio=crea_sessionmaker(engine_archivio) if engine_archivio else None,
                        ente=s.protocollo_mcp_ente or s.nocobase_ente, ente_archivio=s.nocobase_ente, chiave=s.protocollo_mcp_chiave,
                        intestazione=s.protocollo_mcp_intestazione, chiave_cifratura=s.chiave_cifratura)  # fmt: skip
    if not servizio.chiave:
        log.info("Server MCP senza chiave d'accesso: raggiungibile solo dalla rete interna")

    async def chiudi() -> None:
        await engine.dispose()
        if engine_archivio is not None:
            await engine_archivio.dispose()

    return App(servizio, chiudi)
