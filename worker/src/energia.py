"""Energia → Utenze (30/12/2026): una volta al giorno le convenzioni di fornitura con la data di fine passata diventano «scaduta»
(common/energia/forniture.scadi_convenzioni). Senza le tabelle dell'energia non fa nulla."""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy.exc import DBAPIError

from common.energia.forniture import scadi_convenzioni

log = logging.getLogger("atti_worker.energia")


class LavoriEnergia:
    def __init__(self, sessionmaker_dati):
        self.sessionmaker = sessionmaker_dati
        self._ultima: date | None = None

    async def controlla(self, oggi: date | None = None) -> int:
        oggi = oggi or date.today()
        if self._ultima == oggi:
            return 0
        n = 0
        async with self.sessionmaker() as s:
            try:
                if n := await scadi_convenzioni(s, oggi):
                    await s.commit()
                    log.info("Energia: %d convenzioni di fornitura finite, ora «scaduta»", n)
            except DBAPIError as e:  # la migrazione delle forniture non c'è ancora
                log.debug("Convenzioni di fornitura non lette: %s", type(e).__name__)
        self._ultima = oggi
        return n
