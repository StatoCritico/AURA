"""Giro dell'assistente specialistico nel worker (common/specialistica/giro.py).

Ogni minuto la manutenzione del worker chiude i giri interrotti e, se non ce n'è uno in corso in
questo processo, cerca i giri dovuti (in coda per «Aggiorna ora», o il notturno dopo
SPECIALISTICA_ORA_NOTTURNA) e ne avvia uno in un task: può durare decine di minuti e non deve
fermare il resto. Il messaggio {"giro_specialistica_id"} sulla coda «archivi» (POST /aggiorna) fa
solo partire subito il controllo. Più repliche del worker: la presa in carico è con SKIP LOCKED.
"""

from __future__ import annotations

import asyncio
import logging
import socket

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.specialistica import giro

log = logging.getLogger("worker.specialistica")


class LavoriSpecialistica:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], normattiva, settings, embedding=None):
        self.sessionmaker = sessionmaker
        self.normattiva = normattiva
        self.settings = settings
        self.embedding = embedding
        self.nome = socket.gethostname()
        self._task: asyncio.Task | None = None
        self._giro_id: str | None = None

    @property
    def in_corso(self) -> bool:
        return self._task is not None and not self._task.done()

    async def manutenzione(self) -> None:
        try:
            qui = {self._giro_id} if self.in_corso and self._giro_id else set()
            if chiusi := await giro.chiudi_interrotti(self.sessionmaker, in_corso_qui=qui):
                log.warning("%d giri dell'assistente specialistico interrotti chiusi con errore", chiusi)
            if self.in_corso:
                return
            for giro_id in await giro.dovuti(self.sessionmaker, self.settings.specialistica_ora_notturna):
                if await giro.prendi(self.sessionmaker, giro_id, self.nome):
                    self._giro_id = giro_id
                    self._task = asyncio.create_task(self._esegui(giro_id))
                    return
        except Exception:
            log.exception("Errore nella pianificazione dei giri dell'assistente specialistico")

    async def gestisci(self, dati: dict) -> None:
        """«Aggiorna ora»: il giro è già in coda nel database, si controlla subito."""
        await self.manutenzione()

    async def _esegui(self, giro_id: str) -> None:
        log.info("Giro dell'assistente specialistico %s avviato", giro_id)
        await giro.Giro(self.sessionmaker, self.normattiva, self.settings, embedding=self.embedding).esegui(giro_id)

    async def attendi(self) -> None:
        if self.in_corso:
            self._task.cancel()  # il giro torna in coda (Giro.esegui) e riparte al prossimo avvio del worker
            await asyncio.gather(self._task, return_exceptions=True)
