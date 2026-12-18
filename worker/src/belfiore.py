"""Aggiornamento periodico dei codici Belfiore dei comuni dall'elenco dell'ISTAT (18/12/2026,
common/patrimonio/belfiore.py; decisione dell'utente: il worker li aggiorna a intervalli regolari).

Ogni minuto la manutenzione del worker chiama `controlla()`: se l'elenco è più vecchio di
PATRIMONIO_ISTAT_GIORNI (7; 0 = spento) parte uno scaricamento (circa 1 MB) in un task che non ferma
il resto del worker. Dopo un errore (sito dell'ISTAT irraggiungibile, elenco troppo corto) si riprova
dopo 6 ore e intanto resta valido il file di prima o la copia inclusa in AURA.
"""

from __future__ import annotations

import asyncio
import logging

from common.patrimonio import belfiore

log = logging.getLogger("worker.belfiore")


class LavoriBelfiore:
    def __init__(self, settings):
        self.settings = settings
        self._task: asyncio.Task | None = None

    def controlla(self) -> bool:
        """Avvia l'aggiornamento se è il momento; vero se è partito."""
        archivio = getattr(self.settings, "archivio_dir", None)
        if not archivio or (self._task is not None and not self._task.done()):
            return False
        if not belfiore.dovuto(archivio):
            return False
        self._task = asyncio.create_task(self._esegui(archivio))
        return True

    async def _esegui(self, archivio) -> None:
        try:
            esito = await belfiore.aggiorna(archivio)
            if esito.get("errore"):
                log.warning("Codici Belfiore dei comuni non aggiornati: %s", esito["errore"])
            else:
                log.info("Codici Belfiore dei comuni aggiornati dall'ISTAT: %d comuni, %d cambiati",
                         esito.get("comuni") or 0, esito.get("cambiati") or 0)  # fmt: skip
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore nell'aggiornamento dei codici Belfiore")

    async def ferma(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
