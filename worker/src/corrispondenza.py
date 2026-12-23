"""Corrispondenza dei contratti (common/corrispondenza): ricostruzione dalle cartelle e incrocio con il protocollo.

Ogni minuto la manutenzione del worker chiama `controlla()`: ogni CORRISPONDENZA_MINUTI (10; 0 = spento), o subito dopo «Aggiorna
ora», parte un giro in un task a parte, uno alla volta. Prima i documenti nuovi o cambiati, poi i numeri da cercare nel protocollo.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.corrispondenza.aggiorna import Ricostruzione
from common.corrispondenza.modelli import ProtocolloImpostazioni
from common.corrispondenza.registro import Incrocio

log = logging.getLogger("worker.corrispondenza")

PRIMO_GIRO = 150  # secondi dall'avvio: dopo il primo giro dei testi dei documenti


class LavoriCorrispondenza:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], settings, sessionmaker_nocobase=None):
        ente = (getattr(settings, "nocobase_ente", "") or "").strip()
        self.sessionmaker = sessionmaker
        self.minuti = int(getattr(settings, "corrispondenza_minuti", 10))
        self.ricostruzione = Ricostruzione(sessionmaker, sessionmaker_nocobase, ente_archivio=ente)
        self.incrocio = Incrocio(sessionmaker, sessionmaker_nocobase, getattr(settings, "chiave_cifratura", "") or "", ente_archivio=ente)
        self._task: asyncio.Task | None = None
        self._prossimo = datetime.now() + timedelta(seconds=PRIMO_GIRO)
        self._ripreso = False

    async def controlla(self, adesso: datetime | None = None) -> bool:
        adesso = adesso or datetime.now()
        if self.minuti <= 0 or (self._task is not None and not self._task.done()):
            return False
        if adesso < self._prossimo:
            async with self.sessionmaker() as db:
                if not await db.scalar(select(ProtocolloImpostazioni.ente_id).where(ProtocolloImpostazioni.richiesto_il.is_not(None)).limit(1)):
                    return False
        self._prossimo = adesso + timedelta(minutes=self.minuti)
        self._task = asyncio.create_task(self._esegui())
        return True

    async def _esegui(self) -> None:
        try:
            if not self._ripreso:  # un giro «in corso» all'avvio è un giro interrotto
                async with self.sessionmaker() as db:
                    await db.execute(update(ProtocolloImpostazioni).values(in_corso_dal=None))
                    await db.commit()
                self._ripreso = True
            esito = await self.ricostruzione.giro()
            if esito["documenti"]:
                log.info("Corrispondenza: %d documenti esaminati, %d contratti ricomposti", esito["documenti"], esito["contratti"])
            letti = await self.incrocio.giro()
            if letti["letti"] or letti["collegati"]:
                log.info("Protocollo: %(letti)d numeri cercati, %(trovati)d trovati, %(collegati)d registrazioni collegate", letti)
            async with self.sessionmaker() as db:  # richiesta di un ente senza protocollo attivo: la ricostruzione è fatta
                await db.execute(update(ProtocolloImpostazioni).where(ProtocolloImpostazioni.attivo.is_(False)).values(richiesto_il=None))
                await db.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore nel giro della corrispondenza")

    async def ferma(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
