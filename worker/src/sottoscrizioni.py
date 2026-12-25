"""Manutenzione → Referenti (25/12/2026): ogni giorno dalle 7 apre le richieste di sottoscrizione programmate e le manda per e-mail con
il modulo da firmare e le planimetrie dei locali medici; poi al più due solleciti (common/manutenzione/referenti.py). Senza una data scritta dall'ufficio, o
senza la posta dell'ente, non parte niente. Ogni invio si salva subito: un errore su uno non ferma né ripete gli altri."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from common import posta
from common.documenti import DocumentiError
from common.manutenzione import referenti as R
from common.models import Ente

log = logging.getLogger("atti_worker.sottoscrizioni")


class LavoriSottoscrizioni:
    def __init__(self, sessionmaker, settings, documenti=None, sessionmaker_nocobase=None, invio=posta.invia_messaggio):
        self.sessionmaker = sessionmaker
        self.sessionmaker_nocobase = sessionmaker_nocobase or sessionmaker
        self.settings = settings
        self.documenti = documenti
        self.invio = invio
        self._ultima: date | None = None
        self._dopo: datetime | None = None  # dopo un errore temporaneo si riprova fra mezz'ora

    async def controlla(self, adesso: datetime | None = None) -> int:
        """Una volta al giorno, dalle 7; restituisce quante e-mail sono partite."""
        adesso = (adesso or datetime.now()).replace(microsecond=0)
        if adesso.hour < 7 or self._ultima == adesso.date() or self.documenti is None or (self._dopo and adesso < self._dopo):
            return 0
        codice = (getattr(self.settings, "nocobase_ente", "") or "").strip()
        async with self.sessionmaker() as db:
            enti = [e for e in (await db.scalars(select(Ente).where(Ente.attivo.is_(True)))).all() if not codice or e.codice == codice][:1]
            config = posta.config_ente(enti[0].smtp_json) if enti else None
            if config is None:
                self._ultima = adesso.date()
                return 0
            nome_ente = enti[0].nome
        async with self.sessionmaker_nocobase() as s:
            try:
                await R.programma(s, adesso.date())
                await s.commit()
                ids = [x.id for x in await R.da_spedire(s, adesso.date())]
            except DBAPIError as e:  # la migrazione 0168 non c'è ancora
                log.debug("Richieste di sottoscrizione non lette: %s", type(e).__name__)
                self._ultima = adesso.date()
                return 0
        inviate = 0
        temporaneo = False
        for id_ in ids:
            esito = await self._una(id_, config, nome_ente, adesso)
            inviate += esito is True
            temporaneo |= esito is None
        self._dopo = adesso + timedelta(minutes=30) if temporaneo else None
        if not temporaneo:
            self._ultima = adesso.date()
        if inviate:
            log.info("Manutenzione: %d richieste di sottoscrizione inviate", inviate)
        return inviate

    async def _una(self, id_: int, config, nome_ente: str, adesso: datetime) -> bool | None:
        """True inviata; False non si può (il motivo è scritto nella richiesta); None errore temporaneo."""
        async with self.sessionmaker_nocobase() as s:
            # con più worker la richiesta la prende uno solo, e si ricontrolla che sia ancora da mandare
            o = await s.get(R.Sottoscrizione, id_, with_for_update=None if s.bind.dialect.name == "sqlite" else {"skip_locked": True})
            if o is None or not any(x.id == id_ for x in await R.da_spedire(s, adesso.date())):
                return False
            r = await s.get(R.Referente, o.referente_id)

            async def ferma(motivo: str) -> bool:
                if o.stato == R.DA_INVIARE:
                    o.stato = R.ERRORE
                o.errore, o.sollecito_il = motivo[:255], None
                await s.commit()
                return False

            if r is None or r.valido_al is not None or not r.attivo:
                return await ferma("il referente non è più attivo")
            if not posta.indirizzo_valido(r.email):
                return await ferma("il referente non ha un'e-mail valida")
            righe = list((await s.scalars(R.planimetrie(r))).all())
            if not righe:
                return await ferma("nessuna planimetria dei locali medici registrata per questo referente")
            sede = await R.nome_sede(s, r)
            try:
                pdf = await self.documenti.converti(R.pagina(sede, r, righe, nome_ente, adesso.date()).encode(), "locali_medici.html", "pdf")
            except DocumentiError as e:
                log.warning("Richiesta di sottoscrizione %d: PDF non prodotto, si riprova: %s", id_, e)
                return None
            allegati = []
            for nome, file in (await R.file_pdf(s, righe)).values():
                try:
                    allegati.append(posta.Allegato(nome, await asyncio.to_thread(file.read_bytes), "application/pdf"))
                except OSError as e:
                    log.warning("Richiesta di sottoscrizione %d: planimetria non letta: %s", id_, type(e).__name__)
            oggetto, testo = R.messaggio(r, sede, len(righe), len(allegati), o.stato == R.INVIATA)
            nome = re.sub(r"[^\w.-]+", "_", f"locali_medici_{sede.split(' ')[0]}_{adesso:%Y%m%d}.pdf")
            try:
                await asyncio.to_thread(self.invio, config, self.settings.chiave_cifratura, [r.email], oggetto, testo,
                                        allegati=[posta.Allegato(nome, pdf, "application/pdf"), *allegati])
            except posta.ErrorePosta as e:
                if e.definitivo:
                    return await ferma(str(e))
                log.warning("Richiesta di sottoscrizione %d non inviata, si riprova: %s", id_, e)
                return None
            R.spedita(o, r, adesso, len(righe))
            await s.commit()
            return True
