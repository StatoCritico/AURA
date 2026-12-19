"""CCNL dell'Archivio del CNEL (20/12/2026, common/ccnl/aggiornamento.py): ogni minuto la manutenzione del
worker chiama `manutenzione()`, che guarda se c'è un aggiornamento da fare (chiesto con «Aggiorna ora»,
tabella vuota, ultimo scaricamento più vecchio di CCNL_AGGIORNA_GIORNI giorni, predefiniti 7; 0 = solo a
mano) e lo esegue in un task che non ferma il resto del worker (tre file, circa 1,3 MB). Dopo un errore
si riprova dopo 12 ore; intanto restano i CCNL di prima (o il seme incluso in AURA)."""

from __future__ import annotations

import asyncio
import logging

from common.ccnl import aggiornamento

log = logging.getLogger("worker.ccnl")


class LavoriCcnl:
    def __init__(self, sessionmaker, client=None):
        self.sessionmaker = sessionmaker
        self.client = client  # httpx.AsyncClient (nei test)
        self._task: asyncio.Task | None = None

    async def manutenzione(self) -> bool:
        """Avvia gli aggiornamenti dovuti; vero se ne è partito uno."""
        if self._task is not None and not self._task.done():
            return False
        try:
            async with self.sessionmaker() as s:
                ids = await aggiornamento.dovuti(s)
                await s.commit()
        except Exception:  # noqa: BLE001 - tabelle non ancora create (migrazione 0130 non eseguita)
            log.debug("CCNL: controllo degli aggiornamenti non riuscito", exc_info=True)
            return False
        if not ids:
            return False
        self._task = asyncio.create_task(self._esegui(ids))
        return True

    async def _esegui(self, ids: list[int]) -> None:
        for i in ids:
            try:
                a = await aggiornamento.esegui(self.sessionmaker, i, client=self.client)
                if a.stato == "fatto":
                    log.info("CCNL aggiornati dal CNEL (%s): %s validi, %s aggiunti, %s modificati, %s ritirati",
                             a.versione, a.contratti, a.aggiunti, a.modificati, a.ritirati)  # fmt: skip
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Errore nell'aggiornamento dei CCNL")

    async def ferma(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
