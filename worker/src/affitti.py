"""Affitti: indice FOI dall'ISTAT (24/12/2026, common/affitti/foi.py), in un task a parte perché può durare più di un minuto, e
(23/12/2026) ogni lunedì (dalle 7) un'e-mail con le scadenze passate o entro 90 giorni di locazioni, spese
condominiali e aste, ai destinatari del tipo «Scadenze degli affitti» o, senza scelte, al gruppo Patrimonio: contiene i nomi dei
conduttori. Una sola e-mail a settimana per ente; nessuna se non c'è niente in scadenza.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime

from sqlalchemy import select

from common import collegamenti
from common import destinatari_email as DE
from common import posta
from common.affitti import analisi as A
from common.affitti import foi as FOI
from common.models import Ente
from common.scadenzario.modelli import email_unica

log = logging.getLogger("atti_worker.affitti")
TIPO = "scadenze_affitti"
GIORNI = 90
MASSIMO = 100  # righe nell'e-mail: le altre in AURA


def testo_email(righe: list[dict], indirizzo: str | None) -> tuple[str, str]:
    passate = sum(1 for r in righe if r["giorni"] < 0)
    corpo = ["Scadenze di locazioni, spese condominiali e aste:", ""]
    for r in righe[:MASSIMO]:
        quando = f"PASSATA da {-r['giorni']} giorni" if r["giorni"] < 0 else f"tra {r['giorni']} giorni"
        corpo.append(f"- {r['data']:%d/%m/%Y} ({quando}): {' – '.join(x for x in (r['tipo'], r['soggetto'], r['sede'], r['dettaglio']) if x)}")
    if len(righe) > MASSIMO:
        corpo.append(f"… e altre {len(righe) - MASSIMO}")
    corpo += ["", f"Elenco completo: {collegamenti.pagina(indirizzo, 'affitti', 'Scadenze')} (Affitti → Scadenze)" if indirizzo else "Elenco completo in AURA: Affitti → Scadenze."]
    return f"AURA – scadenze degli affitti: {passate} passate, {len(righe) - passate} entro {GIORNI} giorni", "\n".join(corpo)


class LavoriAffitti:
    def __init__(self, sessionmaker, settings, sessionmaker_dati=None):
        self.sessionmaker = sessionmaker
        self.sessionmaker_dati = sessionmaker_dati or sessionmaker
        self.settings = settings
        self._ultima: date | None = None
        self._foi: asyncio.Task | None = None

    async def _enti(self, db) -> list[Ente]:
        """L'ente dei dati delle sedi: uno solo."""
        codice = (getattr(self.settings, "ente_dati", "") or "").strip()
        return [e for e in (await db.scalars(select(Ente).where(Ente.attivo.is_(True)))).all() if not codice or e.codice == codice][:1]

    def avvia_foi(self) -> bool:
        """Avvia il controllo dell'indice FOI, uno alla volta."""
        if self._foi is not None and not self._foi.done():
            return False
        self._foi = asyncio.create_task(self._esegui_foi())
        return True

    async def _esegui_foi(self) -> None:
        try:
            await self.aggiorna_foi()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore nell'aggiornamento dell'indice FOI")

    async def aggiorna_foi(self, adesso: datetime | None = None, http=None) -> str | None:
        """L'esito, o None se non è il momento."""
        adesso = adesso or datetime.now()
        async with self.sessionmaker() as db, self.sessionmaker_dati() as dbn:
            for ente in await self._enti(db):
                if not await FOI.da_fare(db, dbn, ente.id, adesso):
                    return None
                esito = await FOI.aggiorna(db, dbn, ente.id, self.settings, adesso, http)
                log.log(logging.INFO if esito == FOI.OK else logging.WARNING, "Indice FOI: %s", esito)
                return esito
        return None

    async def ferma(self) -> None:
        if self._foi is not None and not self._foi.done():
            self._foi.cancel()
            try:
                await self._foi
            except (asyncio.CancelledError, Exception):
                pass

    async def messaggi(self, db, ente: Ente, adesso: datetime) -> list[tuple[list[str], str, str]]:
        """(destinatari, oggetto, testo) dell'e-mail di oggi; vuoto se non c'è niente da dire o a chi dirlo."""
        if not (utenti := await DE.destinatari(db, ente.id, TIPO)):
            return []
        async with self.sessionmaker_dati() as dbn:
            righe = A.scadenze(await A.leggi(dbn, adesso.date()), GIORNI)
        return [([u.email for u in utenti], *testo_email(righe, await posta.indirizzo_app(db, ente)))] if righe else []

    async def controlla(self, adesso: datetime | None = None) -> int:
        """Se è il momento, accoda le e-mail; restituisce quante."""
        adesso = adesso or datetime.now()
        if adesso.weekday() != 0 or adesso.hour < 7 or self._ultima == adesso.date():
            return 0
        self._ultima = adesso.date()
        inviate = 0
        async with self.sessionmaker() as db:
            for ente in await self._enti(db):
                if await email_unica(db, ente.id):  # la prepara lo scadenzario, con lo stesso testo (scadenzario.py)
                    continue
                for emails, oggetto, testo in await self.messaggi(db, ente, adesso):
                    inviate += posta.accoda(db, ente, emails, oggetto, testo, origine="affitti")
            await db.commit()
        if inviate:
            log.info("Affitti: %d e-mail sulle scadenze", inviate)
        return inviate
