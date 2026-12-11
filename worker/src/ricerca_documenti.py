"""A2 - giro periodico dei testi dei documenti per la ricerca (common/testi_documenti.py).

La manutenzione del worker (ogni minuto) chiama `manutenzione`: ogni RICERCA_DOCUMENTI_INTERVALLO_MINUTI
(10) parte un giro in un task, che allinea i file della cartella CONTRATTI e il testo degli atti e
poi estrae al più RICERCA_DOCUMENTI_MAX_FILE documenti in attesa. Un giro alla volta; il primo
circa un minuto dopo l'avvio. Il giro non blocca le code: il lavoro su disco gira in un thread e
l'estrazione aspetta il converter. All'arresto del worker il giro si interrompe: i documenti
restano «in attesa» e li riprende il giro successivo.
"""

from __future__ import annotations

import asyncio
import logging
import time

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.db import crea_sessionmaker
from common.nocobase.db import crea_engine_nocobase
from common.testi_documenti import Impostazioni, Indicizzatore

log = logging.getLogger("worker.ricerca_documenti")

PRIMO_GIRO = 60  # secondi dall'avvio


class LavoriRicercaDocumenti:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], settings, documenti, rag_http=None, *,
                 sessionmaker_nocobase=None, impostazioni: Impostazioni | None = None):  # fmt: skip
        self.impostazioni = impostazioni or Impostazioni.da_ambiente()
        if sessionmaker_nocobase is None:
            motore = crea_engine_nocobase(getattr(settings, "nocobase_database_url", ""))
            sessionmaker_nocobase = crea_sessionmaker(motore) if motore is not None else sessionmaker
        self.indicizzatore = Indicizzatore(
            sessionmaker, sessionmaker_nocobase, documenti, self.impostazioni, rag_http=rag_http,
            chiave_cifratura=getattr(settings, "chiave_cifratura", ""),
            nocobase_ente=getattr(settings, "nocobase_ente", "") or None,
        )  # fmt: skip
        intervallo = self.impostazioni.intervallo_minuti * 60
        self._ultimo = time.monotonic() - intervallo + PRIMO_GIRO
        self._giro: asyncio.Task | None = None

    def dovuto(self) -> bool:
        if not self.impostazioni.attiva or (self._giro is not None and not self._giro.done()):
            return False
        return time.monotonic() - self._ultimo >= self.impostazioni.intervallo_minuti * 60

    async def manutenzione(self) -> None:
        """Avvia il giro se è il momento (non lo aspetta)."""
        if self.dovuto():
            self._ultimo = time.monotonic()
            self._giro = asyncio.create_task(self.giro())

    async def giro(self) -> dict[str, int] | None:
        inizio = time.monotonic()
        try:
            esiti = await self.indicizzatore.giro()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore nel giro dei testi dei documenti")
            return None
        if any(esiti.values()):
            log.info("Testi dei documenti (%.0f s): %s", time.monotonic() - inizio,
                     ", ".join(f"{n} {k}" for k, n in esiti.items()))  # fmt: skip
        return esiti

    async def ferma(self) -> None:
        if self._giro is not None and not self._giro.done():
            self._giro.cancel()
            await asyncio.gather(self._giro, return_exceptions=True)
