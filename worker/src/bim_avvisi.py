"""BIM (25/12/2026): avvisi per e-mail delle segnalazioni, delle approvazioni e dei controlli automatici.

Ogni minuto si guardano gli avvisi in coda (`bim_avvisi`): quando da due minuti non ne arrivano altri alla stessa persona (o il
primo aspetta da dieci) diventano una sola e-mail in `notifiche_email`, che spedisce la posta dell'ente con le sue attese
(common/posta.py). Ogni ora si cercano le segnalazioni che stanno per scadere. Regole e testi in common/bim/avvisi.py."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from common.bim import avvisi as A

log = logging.getLogger("worker.bim_avvisi")
OGNI_QUANTO_SCADENZE = timedelta(hours=1)


class LavoriAvvisiBim:
    def __init__(self, sessionmaker):
        self.sessionmaker = sessionmaker
        self._scadenze = datetime.min

    async def controlla(self) -> dict[str, int]:
        """Un giro: scadenze (al massimo una volta all'ora) e avvisi pronti."""
        if datetime.now() - self._scadenze >= OGNI_QUANTO_SCADENZE:
            self._scadenze = datetime.now()
            async with self.sessionmaker() as db:
                n = await A.scadenze(db)
                await db.commit()
            if n:
                log.info("BIM: %d avvisi di scadenza", n)
        async with self.sessionmaker() as db:
            conti = await A.invia_in_coda(db)
            await db.commit()
        if any(conti.values()):
            log.info("BIM: %(avvisi)d avvisi in %(email)d e-mail, %(non_inviati)d non inviati", conti)
        return conti
