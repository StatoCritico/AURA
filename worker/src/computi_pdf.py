"""Lettura dei computi in PDF lunghi o scansionati (common/contabilita/computo_pdf_lavoro.py; Contabilità → Computi e SAL → «Computo da PDF»).

Uno alla volta, in un task a parte: parte quando arriva il messaggio della coda «archivi» e, se il messaggio si perde, a ogni giro della
manutenzione. Lo stato sta nella tabella contab_computi_pdf."""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.contabilita import computo_pdf_lavoro as J

log = logging.getLogger("worker.computi_pdf")


class LavoriComputiPdf:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], settings):
        self.sessionmaker, self.settings = sessionmaker, settings
        self._task: asyncio.Task | None = None

    def controlla(self) -> bool:
        """Avvia il giro se non ce n'è già uno."""
        if self._task is not None and not self._task.done():
            return False
        self._task = asyncio.create_task(self._esegui())
        return True

    async def _esegui(self) -> None:
        visti: set[str] = set()
        try:
            while nuovi := [i for i in await J.in_attesa(self.sessionmaker) if i not in visti]:  # anche quelli arrivati nel frattempo
                visti.add(nuovi[0])
                await J.esegui(self.sessionmaker, self.settings.archivio_dir, nuovi[0])
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore nella lettura dei computi in PDF")
