"""Copia locale dei dati SISEPS (common/siseps/aggiorna.py; decisione dell'utente del 19/12/2026: controllo
ogni notte se i dati sono variati, scaricamento se variati e comunque almeno ogni settimana).

Ogni minuto la manutenzione del worker chiama `controlla()`: dopo SISEPS_ORA (le 2) parte un giro, al più uno
al giorno per ente (la data dell'ultimo controllo sta nel database: dopo un riavvio non si ripete), in un task
che non ferma il resto del worker; «Aggiorna ora» (Archivi → Server MCP → Dati ospedalieri SISEPS) lo fa
partire subito. SISEPS_GIORNI=0 lo spegne. Un errore di rete si registra (siseps_versioni) e lascia i dati di
prima; il giro dopo riprova. Dopo uno scaricamento AURA propone gli abbinamenti dei nuovi stabilimenti alle sedi.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.siseps import abbinamento, aggiorna

log = logging.getLogger("worker.siseps")


class LavoriSiseps:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], settings, sessionmaker_nocobase=None):
        self.sessionmaker = sessionmaker
        self.settings = settings
        self.sessionmaker_nocobase = sessionmaker_nocobase or sessionmaker  # sedi (tabelle ex NocoBase)
        self._task: asyncio.Task | None = None
        self._prossimo = datetime.min  # una lettura del database al minuto al massimo

    def controlla(self, adesso: datetime | None = None) -> bool:
        """Avvia il giro se non ce n'è già uno; il giro stesso sceglie gli enti a cui tocca. Vero se è partito."""
        adesso = adesso or datetime.now()
        if int(getattr(self.settings, "siseps_giorni", 7) or 0) <= 0:
            return False
        if self._task is not None and not self._task.done():
            return False
        if adesso < self._prossimo:
            return False
        self._prossimo = adesso + timedelta(seconds=55)
        self._task = asyncio.create_task(self._esegui())
        return True

    async def _proponi(self, ente_id: str) -> None:
        async with self.sessionmaker_nocobase() as dbn:
            sedi = await abbinamento.sedi_di_aura(dbn)
        async with self.sessionmaker() as db:
            n = await abbinamento.proponi(db, ente_id, sedi)
            await db.commit()
        if n:
            log.info("SISEPS: %d abbinamenti stabilimento → sede proposti (da confermare)", n)

    async def _esegui(self) -> None:
        try:
            esito = await aggiorna.giro(self.sessionmaker, self.settings,
                                        preferito=(getattr(self.settings, "siseps_mcp_ente", "") or
                                                   getattr(self.settings, "nocobase_ente", "") or ""),
                                        dopo_strutture=self._proponi)  # fmt: skip
            if esito.enti:
                livello = logging.WARNING if esito.errori else logging.INFO
                log.log(livello, "SISEPS: %d enti, %d controlli, %d fonti scaricate, %d errori%s", esito.enti,
                        esito.controlli, esito.scaricate, esito.errori,
                        f" ({'; '.join(esito.dettagli)})" if esito.dettagli else "")  # fmt: skip
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore nel giro dei dati SISEPS")

    async def ferma(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
