"""Giro periodico del collegamento al gestionale contabile (common/contabilita/gestionale, Contabilità → Gestionale contabile).

Ogni minuto la manutenzione chiama `controlla()`: il giro parte in un task a parte, uno alla volta, per gli enti con il
collegamento attivo e un intervallo, passato l'intervallo dall'ultimo e non prima dell'ora scelta. Registra le novità solo se
l'ente ha scelto «Registra da solo»; altrimenti le conta e le scrive nel registro, da confermare nell'app. Sola lettura verso il
gestionale. CONTABILITA_GIRO=false lo spegne.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.cifratura import ErroreCifratura
from common.contabilita.gestionale import collegamento as CO
from common.contabilita.gestionale import sincronizza as SI
from common.contabilita.gestionale import soap as S
from common.contabilita.gestionale.modelli import CollegamentoContabile
from common.models import Ente

log = logging.getLogger("worker.contabilita")
GIORNI = 120  # periodo riletto a ogni giro: comprende le fatture registrate in ritardo nel gestionale


def dovuto(c: CollegamentoContabile, adesso: datetime) -> bool:
    if not (c.attivo and c.intervallo_ore):
        return False
    if c.ora is not None and adesso.hour < c.ora:
        return False
    return c.ultimo_giro is None or adesso - c.ultimo_giro >= timedelta(hours=c.intervallo_ore) - timedelta(minutes=5)


class LavoriContabilita:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], settings, sessionmaker_nocobase=None, http=None):
        self.sessionmaker, self.sessionmaker_nocobase = sessionmaker, sessionmaker_nocobase or sessionmaker
        self.settings, self.http = settings, http
        self.acceso = bool(getattr(settings, "contabilita_giro", True))
        self.ente_archivio = (getattr(settings, "nocobase_ente", "") or "").strip()
        self._task: asyncio.Task | None = None
        self._prossimo = datetime.min

    def controlla(self, adesso: datetime | None = None) -> bool:
        adesso = adesso or datetime.now()
        if not self.acceso or (self._task is not None and not self._task.done()) or adesso < self._prossimo:
            return False
        self._prossimo = adesso + timedelta(seconds=55)
        self._task = asyncio.create_task(self._esegui(adesso))
        return True

    async def _esegui(self, adesso: datetime) -> None:
        try:
            async with self.sessionmaker() as db:
                righe = (await db.execute(select(CollegamentoContabile, Ente.codice).join(Ente, Ente.id == CollegamentoContabile.ente_id)
                                          .where(CollegamentoContabile.attivo.is_(True), Ente.attivo.is_(True)))).all()  # fmt: skip
                enti = [c.ente_id for c, codice in righe if dovuto(c, adesso) and self.ente_archivio in ("", codice)]
            for ente_id in enti:
                await self._ente(ente_id, adesso)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore nel giro del gestionale contabile")

    async def _ente(self, ente_id: str, adesso: datetime) -> None:
        avviata = adesso.replace(microsecond=0)
        dal, al = (adesso - timedelta(days=GIORNI)).date(), adesso.date()
        async with self.sessionmaker() as s, self.sessionmaker_nocobase() as sd:
            c = await CO.dell_ente(s, ente_id)
            piano = esito = errore = http = None
            if c.tipo != "soap":  # nella cartella conta il file, non la data della fattura
                dal = al = None
            try:
                http = self.http or (S.crea_http_da(self.settings) if c.tipo == "soap" else None)
                ad = CO.crea_adattatore(c, self.settings, http)
                piano = await SI.prepara(s, sd, ente_id, ad, dal=dal, al=al)
                if c.automatico:
                    esito = await SI.applica(s, sd, ente_id, ad, piano, None, None, archivio_dir=self.settings.archivio_dir,
                                             massimo=self.settings.upload_max_mb * 1024 * 1024)  # fmt: skip
            except (S.ErroreSoap, ErroreCifratura, ValueError) as e:
                errore = str(e)
            except Exception as e:  # noqa: BLE001 - un giro fallito si scrive nel registro e non si ripete ogni minuto
                log.exception("Giro del gestionale contabile non riuscito")
                await s.rollback()
                c = await CO.dell_ente(s, ente_id)
                errore = f"Errore interno ({type(e).__name__}): vedere il log del worker"
            finally:
                if http is not None and http is not self.http:
                    await http.aclose()
            r = SI.annota(s, c, piano, esito, avviata, origine="periodica", utente=None, dal=dal, al=al, errore=errore)
            c.ultimo_giro = avviata
            CO.segna_controllo(c, r.esito, errore or _riassunto(piano, esito))
            await s.commit()
            log.log(logging.WARNING if errore else logging.INFO, "Gestionale contabile: %s", errore or c.ultimo_messaggio)

    async def ferma(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass


def _riassunto(piano: SI.Piano, esito: dict | None) -> str:
    n = piano.conteggi()
    if esito is not None:
        fermate = len(esito["non_salvate"])
        return f"Giro periodico: {esito['registrate']} fatture registrate, {esito['aggiornate']} aggiornate" + (f", {fermate} non riuscite" if fermate else "")
    return f"Giro periodico: {n.get(SI.NUOVA, 0)} fatture nuove e {n.get(SI.AGGIORNA, 0)} aggiornamenti da confermare in «Sincronizza»"
