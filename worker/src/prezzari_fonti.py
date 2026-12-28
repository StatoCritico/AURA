"""Controllo settimanale, di notte, dei siti ufficiali dei prezzari regionali (common/contabilita/fonti_prezzari.py, Contabilità → Prezzari →
Aggiornamenti).

Ogni minuto la manutenzione chiama `controlla()`: il giro parte in un task a parte, uno alla volta, per tutte le fonti del
catalogo, nella notte di PREZZARI_GIORNO dopo PREZZARI_ORA oppure subito dopo «Controlla ora»; poi importa le edizioni messe in coda.
Le fonti accese si scaricano, delle altre si avvisa soltanto. Prima di ogni lavoro segna
che è partito: se il worker si ferma a metà, non lo ripete ogni minuto. Alla fine un'e-mail per ente con le novità.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common import collegamenti
from common import destinatari_email as DE
from common import posta
from common.contabilita import fonti_prezzari as F
from common.contabilita.modelli import EdizionePrezzario, FontePrezzario
from common.models import Ente

log = logging.getLogger("worker.prezzari")
TIPO = ORIGINE = "prezzari"
CONTROLLI_ERRORE = 3  # dopo tanti controlli falliti di seguito si avvisa, una volta


class LavoriPrezzari:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], settings, rete: F.Rete | None = None):
        self.sessionmaker, self.settings, self.rete = sessionmaker, settings, rete
        self.ora = int(getattr(settings, "prezzari_ora", 3))
        self.giorno = min(max(int(getattr(settings, "prezzari_giorno", 7)), 0), 7)
        self._task: asyncio.Task | None = None
        self._prossimo = datetime.min

    def controlla(self, adesso: datetime | None = None) -> bool:
        adesso = adesso or datetime.now()
        if (self._task is not None and not self._task.done()) or adesso < self._prossimo:
            return False
        self._prossimo = adesso + timedelta(seconds=55)
        self._task = asyncio.create_task(self._esegui(adesso.replace(microsecond=0)))
        return True

    async def _esegui(self, adesso: datetime) -> None:
        try:
            async with self.sessionmaker() as db:
                q = (select(FontePrezzario).join(Ente, Ente.id == FontePrezzario.ente_id).where(Ente.attivo.is_(True))
                     .order_by(FontePrezzario.ente_id, FontePrezzario.sigla))  # fmt: skip
                righe = (await db.scalars(q)).all()
                if F.di_notte(adesso, self.ora):  # anche le Regioni che nessuno ha acceso si controllano
                    presenti = {(f.ente_id, f.sigla) for f in righe}
                    nuove = [FontePrezzario(ente_id=e, sigla=k, attiva=False, importa=True, da_controllare=False, errori=0)
                             for e in (await db.scalars(select(Ente.id).where(Ente.attivo.is_(True)))).all()
                             for k, f in F.catalogo().items() if f.controllabile and (e, k) not in presenti]  # fmt: skip
                    if nuove:
                        db.add_all(nuove)
                        await db.commit()
                        righe = (await db.scalars(q)).all()
                fonti = [f.id for f in righe if f.sigla in F.catalogo() and F.catalogo()[f.sigla].controllabile and F.dovuta(f, adesso, self.ora, self.giorno)]
                coda = list(await db.scalars(select(EdizionePrezzario.id).where(EdizionePrezzario.stato == F.IN_CODA)))
            if not fonti and not coda:
                return
            novita: dict[str, list[str]] = {}
            http = None if self.rete is not None else F.crea_http()
            try:
                rete = self.rete or F.Rete(http)
                for id_ in fonti:
                    await self._protetto(self._fonte(id_, rete, adesso, novita))
            finally:
                if http is not None:
                    await http.aclose()
            for id_ in coda:
                await self._protetto(self._importa(id_, forza=True))
            for ente_id, righe in novita.items():
                await self._protetto(self._avvisa(ente_id, righe))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore nel controllo dei prezzari")

    async def _protetto(self, lavoro) -> None:
        try:
            await lavoro
        except Exception:  # una fonte rotta non ferma le altre
            log.exception("Prezzari: lavoro non riuscito")

    async def _fonte(self, id_: str, rete: F.Rete, adesso: datetime, novita: dict[str, list[str]]) -> None:
        async with self.sessionmaker() as s:
            f = await s.get(FontePrezzario, id_)
            if f is None:
                return
            f.da_controllare, f.ultimo_controllo, f.esito, f.messaggio = False, adesso, F.IN_CORSO, None
            await s.commit()
            fonte = F.catalogo()[f.sigla]
            e = await F.controlla(s, f, rete, self.settings.archivio_dir, adesso)
            ente_id, attiva, importa, errori, messaggio = f.ente_id, f.attiva, f.importa, f.errori, f.messaggio
            edizione = e.id if e is not None else None
            await s.commit()
            log.info("Prezzari, %s: %s", fonte.territorio, messaggio or f.esito)
        if edizione is None:
            if attiva and errori == CONTROLLI_ERRORE:
                novita.setdefault(ente_id, []).append(f"{fonte.territorio}: il sito non si legge da {errori} controlli. {messaggio}\n  {fonte.pagina}")
            return
        if not attiva and e.motivo == F.PRIMA:
            return  # l'edizione già in linea alla prima visita non è una novità
        if attiva and importa and fonte.automatica:
            await self._importa(edizione)
        async with self.sessionmaker() as s:
            novita.setdefault(ente_id, []).append(riga(fonte, await s.get(EdizionePrezzario, edizione)))

    async def _importa(self, id_: str, forza: bool = False) -> None:
        async with self.sessionmaker() as s:
            e = await s.get(EdizionePrezzario, id_)
            if e is None or e.sigla not in F.catalogo():
                return
            e.stato, e.messaggio = F.DA_VEDERE, "Lettura in corso: se resta così, riprova con «Importa»"
            await s.commit()
            await F.importa(s, e, F.catalogo()[e.sigla], self.settings.archivio_dir, forza)
            await s.commit()
            log.info("Prezzari, %s %s: %s, %s voci", e.sigla, e.anno, e.stato, e.voci)

    async def _avvisa(self, ente_id: str, righe: list[str]) -> None:
        async with self.sessionmaker() as s:
            ente = await s.get(Ente, ente_id)
            a = [u.email for u in await DE.destinatari(s, ente_id, TIPO)]
            indirizzo = await posta.indirizzo_app(s, ente)
            testo = ("Dal controllo dei siti ufficiali dei prezzari:\n\n" + "\n\n".join(f"- {r}" for r in righe)
                     + "\n\nUn'edizione nuova si aggiunge alle altre: i computi già fatti restano con la loro."
                     + (f"\n\nContabilità → Prezzari → Aggiornamenti: {collegamenti.pagina(indirizzo, 'contabilita', 'Prezzari', 'Aggiornamenti')}" if indirizzo else "\n\nVedi Contabilità → Prezzari → Aggiornamenti."))  # fmt: skip
            if posta.accoda(s, ente, a, "AURA – prezzari regionali: " + ("una novità" if len(righe) == 1 else f"{len(righe)} novità"), testo, origine=ORIGINE):
                await s.commit()

    async def ferma(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass


def riga(fonte: F.Fonte, e: EdizionePrezzario) -> str:
    che = {F.PRIMA: "edizione in linea", F.NUOVA: "edizione nuova", F.CORRETTA: "file corretto dalla Regione"}[e.motivo]
    fatto = {F.IMPORTATA: f"aggiunta ai prezzari{f' con {e.voci} voci' if e.voci else ''}", F.SCARICATA: "scaricata, da importare",
             F.ANNUNCIATA: "sul sito; accendi la fonte per aggiungerla" if fonte.automatica else "da scaricare a mano"}.get(e.stato, "scaricata ma non importata")  # fmt: skip
    return f"{fonte.territorio} {e.anno}, {che}: {fatto}." + (f" {e.messaggio}." if e.messaggio and e.stato == F.DA_VEDERE else "") + f"\n  {fonte.pagina}"
