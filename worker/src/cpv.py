"""Vocabolario CPV (common/cpv/aggiornamento.py): caricamento del seme e aggiornamenti dal worker.

Ogni minuto la manutenzione del worker chiama `controlla()`, che in un task separato (non ferma il
resto del worker) esegue gli aggiornamenti dovuti, uno alla volta:
- il **seme** incluso in AURA, se la tabella `cpv_codici` è vuota (primo avvio dopo la migrazione 0125);
- quelli chiesti con «Controlla ora» in Archivi → Aggiornamenti (righe `in_coda` di `cpv_aggiornamenti`);
- il controllo periodico sul repository di AURA, ogni CPV_AGGIORNA_GIORNI giorni (30; 0 = spento):
  legge `versione.json` del seme pubblicato (CPV_REPOSITORY_URL) e, se è più nuovo di quello caricato,
  lo scarica e lo importa. Il file di TED caricato dall'amministratore lo importa l'API. Dopo un errore
  si riprova dopo 12 ore.
"""

from __future__ import annotations

import asyncio
import logging

from common.cpv import aggiornamento

log = logging.getLogger("worker.cpv")


class LavoriCpv:
    def __init__(self, sessionmaker):
        self.sessionmaker = sessionmaker
        self._task: asyncio.Task | None = None

    async def controlla(self) -> bool:
        """Avvia gli aggiornamenti dovuti; vero se è partito qualcosa."""
        if self._task is not None and not self._task.done():
            return False
        async with self.sessionmaker() as s:
            ids = await aggiornamento.dovuti(s)
            await s.commit()
        if not ids:
            return False
        self._task = asyncio.create_task(self._esegui(ids))
        return True

    async def _esegui(self, ids: list[int]) -> None:
        for i in ids:
            try:
                a = await aggiornamento.esegui(self.sessionmaker, i)
                if a.stato == "fatto":
                    log.info("Vocabolario CPV (%s): %s codici validi, %s aggiunti, %s modificati, %s ritirati",
                             a.fonte, a.codici, a.aggiunti, a.modificati, a.ritirati)  # fmt: skip
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Errore nell'aggiornamento del vocabolario CPV")

    async def ferma(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
