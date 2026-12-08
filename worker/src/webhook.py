"""Giri dei webhook (Archivi → Webhook, progettazione/aura_bitrix.md): RUP dei contratti da AURA a
Bitrix24. Il messaggio arriva sulla coda «archivi» ({"giro_webhook_id"}); ogni minuto la
manutenzione esegue i giri rimasti in coda (messaggio perso) e chiude quelli interrotti.
Nessun giro notturno: il riallineamento notturno lo fanno le copie notturne (fuori da AURA)."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.nocobase.db import crea_engine_nocobase
from common.db import crea_sessionmaker
from common.webhook import giri

log = logging.getLogger("worker.webhook")

ATTESA_REINVIO = timedelta(minutes=2)
TEMPO_MASSIMO = timedelta(hours=1)


class LavoriWebhook:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], settings, sessionmaker_nocobase=None, http=None):
        self.sessionmaker = sessionmaker
        self.settings = settings
        self.http = http
        if sessionmaker_nocobase is None:
            motore = crea_engine_nocobase(getattr(settings, "nocobase_database_url", ""))
            sessionmaker_nocobase = crea_sessionmaker(motore) if motore is not None else sessionmaker
        self.sessionmaker_nocobase = sessionmaker_nocobase
        self._turno = asyncio.Lock()  # un giro alla volta: il limite di Bitrix24 è per webhook
        self._in_corso: set[asyncio.Task] = set()

    async def gestisci(self, dati: dict) -> None:
        """Messaggio della coda: il giro prosegue in un task (il messaggio si conferma subito)."""
        task = asyncio.create_task(self.esegui(dati["giro_webhook_id"]))
        self._in_corso.add(task)
        task.add_done_callback(self._in_corso.discard)

    async def esegui(self, giro_id: str) -> str | None:
        async with self._turno:
            return await giri.esegui_giro(self.sessionmaker, self.sessionmaker_nocobase, giro_id,
                                          self.settings.chiave_cifratura, http=self.http,
                                          nocobase_ente=(getattr(self.settings, "nocobase_ente", "") or "").strip() or None)  # fmt: skip

    async def manutenzione(self) -> None:
        try:
            async with self.sessionmaker() as db:
                if chiusi := await giri.chiudi_interrotti(db, TEMPO_MASSIMO):
                    log.warning("%d giri dei webhook interrotti chiusi con errore", chiusi)
                fermi = await giri.in_attesa(db, ATTESA_REINVIO)
            for giro_id in fermi:
                await self.esegui(giro_id)
        except Exception:
            log.exception("Errore nella manutenzione dei giri dei webhook")

    async def attendi_tutti(self) -> None:
        if self._in_corso:
            await asyncio.gather(*self._in_corso, return_exceptions=True)
