"""Copia locale dei contratti dell'ente dagli open data di ANAC (common/anac/aggiorna.py, server MCP mcp-anac).

Ogni minuto la manutenzione del worker chiama `controlla()`: il giro parte in un task a parte, uno alla volta, con
«Aggiorna ora» (Archivi → Server MCP → Contratti pubblici) o di notte dopo ANAC_ORA (le 4) ogni tre giorni. Il primo
scaricamento parte solo dal pulsante. ANAC_ORA negativo lo spegne. Se il worker si riavvia a metà giro, il giro
riprende dai file non ancora letti.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.anac import aggiorna
from common.anac.confronto import cig_di_aura
from common.anac.modelli import AnacImpostazioni, adesso as ora_attuale

log = logging.getLogger("worker.anac")


class LavoriAnac:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], settings, sessionmaker_nocobase=None):
        self.sessionmaker = sessionmaker
        self.sessionmaker_nocobase = sessionmaker_nocobase or sessionmaker
        self.ora = int(getattr(settings, "anac_ora", 4))
        self.ente_archivio = (getattr(settings, "nocobase_ente", "") or "").strip()
        self._task: asyncio.Task | None = None
        self._prossimo = datetime.min
        self._ripreso = False

    def controlla(self, adesso: datetime | None = None) -> bool:
        adesso = adesso or datetime.now()
        if self.ora < 0 or (self._task is not None and not self._task.done()) or adesso < self._prossimo:
            return False
        self._prossimo = adesso + timedelta(seconds=55)
        self._task = asyncio.create_task(self._esegui())
        return True

    async def _riprendi(self) -> None:
        """All'avvio del worker un giro «in corso» è un giro interrotto: si rimette in coda."""
        async with self.sessionmaker() as db:
            r = await db.execute(update(AnacImpostazioni).where(AnacImpostazioni.in_corso_dal.is_not(None))
                                 .values(in_corso_dal=None, avanzamento=None, richiesto_il=ora_attuale()))  # fmt: skip
            await db.commit()
        if r.rowcount:
            log.info("ANAC: ripreso il giro interrotto")
        self._ripreso = True

    async def _cig_di_aura(self, codice_ente: str) -> set[str]:
        if self.ente_archivio and self.ente_archivio != codice_ente:
            return set()
        async with self.sessionmaker_nocobase() as dbn:
            return {v.cig for v in await cig_di_aura(dbn)}

    async def _esegui(self) -> None:
        try:
            if not self._ripreso:
                await self._riprendi()
            esito = await aggiorna.giro(self.sessionmaker, ora=self.ora, altri_cig=self._cig_di_aura,
                                        cartella=os.environ.get("ARCHIVI_TMP") or None)  # fmt: skip
            if esito.enti:
                log.log(logging.WARNING if esito.errori else logging.INFO, "ANAC: %d file letti, %d righe dell'ente%s", esito.file,
                        esito.righe, f", errori: {'; '.join(esito.errori[:5])}" if esito.errori else "")  # fmt: skip
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore nel giro dei dati ANAC")

    async def ferma(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
