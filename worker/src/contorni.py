"""Giro notturno dei contorni catastali delle sedi (common/patrimonio/contorni_notte.py).

Ogni minuto la manutenzione del worker chiama `controlla()`: dentro la finestra notturna
(PATRIMONIO_CONTORNI_NOTTE, «01:30-05:30») parte un giro, al più uno per notte, in un task che non
ferma il resto del worker. Il giro si chiude da solo alla fine della finestra; se il worker riparte
di notte il giro riprende dalle sedi che mancano ancora."""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.db import crea_sessionmaker
from common.nocobase.db import crea_engine_nocobase
from common.patrimonio import contorni_notte

log = logging.getLogger("worker.contorni")


class LavoriContorni:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], settings, sessionmaker_nocobase=None):
        self.settings = settings
        self.sessionmaker = sessionmaker  # database di AURA: particelle di Identifica (catasto_mappa)
        if sessionmaker_nocobase is None:
            motore = crea_engine_nocobase(getattr(settings, "nocobase_database_url", ""))
            sessionmaker_nocobase = crea_sessionmaker(motore) if motore is not None else sessionmaker
        self.sessionmaker_nocobase = sessionmaker_nocobase
        self._task: asyncio.Task | None = None
        self._notte: date | None = None  # data d'inizio dell'ultima notte in cui è partito un giro

    @staticmethod
    def _notte_di(adesso: datetime, inizio) -> date:
        # una finestra a cavallo della mezzanotte appartiene alla notte iniziata il giorno prima
        return (adesso - timedelta(days=1)).date() if adesso.time() < inizio else adesso.date()

    def controlla(self, adesso: datetime | None = None) -> bool:
        """Avvia il giro se è il momento; vero se è partito."""
        adesso = adesso or datetime.now()
        f = contorni_notte.finestra()
        if f is None or not contorni_notte.dentro(f, adesso):
            return False
        if self._task is not None and not self._task.done():
            return False
        notte = self._notte_di(adesso, f[0]) if f[0] > f[1] else adesso.date()
        if self._notte == notte:
            return False
        self._notte = notte
        fine = datetime.combine(adesso.date(), f[1])
        if fine <= adesso:
            fine += timedelta(days=1)
        self._task = asyncio.create_task(self._esegui(fine))
        return True

    async def _esegui(self, fine: datetime) -> None:
        try:
            esito = await contorni_notte.giro(self.sessionmaker_nocobase, self.settings.archivio_dir, fine=fine,
                                              sessionmaker_aura=self.sessionmaker)  # fmt: skip
            log.info("Contorni catastali: %d sedi da scaricare, %d scaricate (%d con particella), %d errori%s",
                     esito["sedi_da_scaricare"], esito["scaricate"], esito["trovate"], esito["errori"],
                     f"; {esito['fermato']}" if esito["fermato"] else "")  # fmt: skip
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore nel giro notturno dei contorni catastali")
        # 22/12/2026: poi le forme delle particelle del catasto dell'ente (anche non associate), comune per comune
        try:
            from common.patrimonio import catasto_ricerca

            e = await catasto_ricerca.giro_notturno(self.sessionmaker_nocobase, self.sessionmaker, self.settings.archivio_dir,
                                                    fine=fine, ente_codice=(getattr(self.settings, "nocobase_ente", "") or "").strip() or None)  # fmt: skip
            log.info("Particelle del catasto: %d comuni, %d particelle nuove%s%s", e["comuni"], e["nuove"],
                     f"; {e['fermato']}" if e["fermato"] else "", f"; errori: {e['errori'][:3]}" if e["errori"] else "")  # fmt: skip
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore nella ricerca notturna delle particelle del catasto")

    async def ferma(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
