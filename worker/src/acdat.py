"""Collegamenti con ACDat esterni (24/12/2026, common/acdat/, progettazione/aura_acdat.md):

- **verifiche delle capacità**: tutte all'avvio, insieme e con un tempo massimo, senza far aspettare il resto del worker; poi
  una volta al giorno (dopo un'ora se l'ACDat era spento). Un ACDat spento non ferma né AURA né gli altri collegamenti;
- **allineamento periodico dall'ACDat**: segnalazioni e versioni nuove dei documenti seguiti, ogni `ogni_minuti` del progetto;
- **documenti in coda** da scaricare e **invii confermati** da una persona, con ripresa se il worker si ferma a metà.

Verso l'ACDat non parte niente da solo: gli invii arrivano qui solo dopo l'anteprima, la conferma e il passaggio nel browser.
Le code stanno nel database e si prendono con un UPDATE condizionato: due worker non fanno lo stesso lavoro."""

from __future__ import annotations

import asyncio
import logging
import os
import socket
from datetime import datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.exc import OperationalError, ProgrammingError

from common.acdat import capacita as K
from common.acdat import documenti as D
from common.acdat.accesso import apri, crea_cliente, utente_da_usare
from common.acdat.allineamento import allinea_progetto
from common.acdat.modelli import (ANNULLATA, ANTEPRIMA, ATTESA, ERRORE, FATTA, IN_CODA, IN_CORSO, INVIO_DOCUMENTI, PRONTA, AcdatCollegamento,
                                  AcdatDocumento, AcdatOperazione, AcdatProgetto, registra)  # fmt: skip
from common.acdat.rete import ErroreAcdat, Irraggiungibile
from common.bim.archivio import ErroreArchivio
from common.bim.modelli import adesso

log = logging.getLogger("worker.acdat")

INTERVALLO = 5.0
INSIEME = 4  # verifiche o allineamenti insieme
SCARICAMENTI = 2
SENZA_BATTITO = timedelta(minutes=5)
CONSERVA_OPERAZIONI = timedelta(days=30)
SENZA_TABELLE = 600.0


class LavoriAcdat:
    def __init__(self, sessionmaker, settings, sessionmaker_dati=None, http=None):
        self.sessionmaker = sessionmaker
        self.sessionmaker_dati = sessionmaker_dati or sessionmaker
        self.settings = settings
        self.http = http  # solo per le prove
        self.nome = f"{socket.gethostname()}:{os.getpid()}"[:255]
        self.massimo_tentativi = max(1, int(getattr(settings, "worker_max_tentativi", 3)))
        self.fuso = settings.tz
        self._ciclo: asyncio.Task | None = None
        self._lavori: dict[str, asyncio.Task] = {}
        self._avviato = False
        self._avvisato = False
        self._ultima_pulizia = datetime.min

    # --- ciclo ---------------------------------------------------------------------------------------------

    def controlla(self) -> bool:
        """Dalla manutenzione del worker: tiene acceso il ciclo, senza aspettarlo."""
        if self._ciclo is not None and not self._ciclo.done():
            return False
        self._ciclo = asyncio.create_task(self._gira())
        return True

    async def _gira(self) -> None:
        while True:
            attesa = INTERVALLO
            try:
                await self.giro()
                self._avvisato = False
            except (ProgrammingError, OperationalError) as e:
                attesa = SENZA_TABELLE if isinstance(e, ProgrammingError) else 60
                if not self._avvisato:
                    log.warning("Collegamenti con gli ACDat fermi: manca la migrazione 0213 o il database non risponde (%s)", type(e.orig).__name__)
                self._avvisato = True
            except Exception:
                log.exception("Errore nei collegamenti con gli ACDat")
                attesa = 60
            await asyncio.sleep(attesa)

    async def ferma(self) -> None:
        compiti = [t for t in (self._ciclo, *self._lavori.values()) if t is not None and not t.done()]
        for t in compiti:
            t.cancel()
        await asyncio.gather(*compiti, return_exceptions=True)

    async def attendi(self) -> None:
        """Per le prove: finché ci sono lavori."""
        while self._lavori:
            await asyncio.gather(*self._lavori.values(), return_exceptions=True)
            await asyncio.sleep(0)

    def _avvia(self, chiave: str, lavoro) -> None:
        if chiave in self._lavori:
            lavoro.close()
            return
        t = asyncio.create_task(lavoro)
        self._lavori[chiave] = t

        def finito(fatto: asyncio.Task) -> None:
            self._lavori.pop(chiave, None)
            if not fatto.cancelled() and fatto.exception() is not None:
                log.error("Lavoro ACDat %s non riuscito", chiave.split(":")[0], exc_info=fatto.exception())

        t.add_done_callback(finito)

    def _in_corso(self, tipo: str) -> int:
        return sum(k.startswith(tipo + ":") for k in self._lavori)

    async def giro(self) -> None:
        if not self._avviato:
            await self._riprendi(True)
            await self._all_avvio()
            self._avviato = True
        else:
            await self._verifiche_dovute()
        await self._riprendi(False)
        await self._allineamenti_dovuti()
        await self._coda_documenti()
        await self._coda_invii()
        await self._pulisci()

    # --- verifiche -------------------------------------------------------------------------------------------

    async def _all_avvio(self) -> None:
        async with self.sessionmaker() as db:
            ids = (await db.scalars(select(AcdatCollegamento.id).where(AcdatCollegamento.attivo.is_(True), AcdatCollegamento.eliminato_il.is_(None)))).all()
        if ids:
            log.info("ACDat: verifica di %d collegamenti all'avvio", len(ids))
            self._avvia("avvio:", self._verifica_tutti(list(ids)))

    async def _verifica_tutti(self, ids: list[str]) -> None:
        posti = asyncio.Semaphore(INSIEME)

        async def una(id_: str) -> None:
            async with posti:
                await self.verifica(id_)

        await asyncio.gather(*(una(i) for i in ids), return_exceptions=True)

    async def verifica(self, id_: str) -> None:
        c = await K.verifica(self.sessionmaker, self.settings, id_, http=self.http)
        if c is not None:
            log.info("ACDat %s: %s%s", c.id, c.stato, f" ({c.esito})" if c.esito else "")

    async def _verifiche_dovute(self) -> None:
        async with self.sessionmaker() as db:
            dovute = (await db.scalars(select(AcdatCollegamento.id).where(
                AcdatCollegamento.attivo.is_(True), AcdatCollegamento.eliminato_il.is_(None), AcdatCollegamento.prossima_verifica <= adesso())
                .limit(20))).all()  # fmt: skip
            for id_ in dovute:
                # si prenota: se il processo si ferma si riprova dopo un'ora
                presa = await db.execute(update(AcdatCollegamento).where(AcdatCollegamento.id == id_, AcdatCollegamento.prossima_verifica <= adesso())
                                         .values(prossima_verifica=adesso() + K.RIPROVA))  # fmt: skip
                await db.commit()
                if presa.rowcount and self._in_corso("verifica") < INSIEME:
                    self._avvia(f"verifica:{id_}", self.verifica(id_))

    # --- allineamento dall'ACDat --------------------------------------------------------------------------------

    async def _allineamenti_dovuti(self) -> None:
        async with self.sessionmaker() as db:
            q = (select(AcdatProgetto.id, AcdatProgetto.ogni_minuti).join(AcdatCollegamento, AcdatCollegamento.id == AcdatProgetto.collegamento_id)
                 .where(AcdatCollegamento.attivo.is_(True), AcdatCollegamento.eliminato_il.is_(None), AcdatCollegamento.capacita.is_not(None),
                        AcdatProgetto.eliminato_il.is_(None), AcdatProgetto.ogni_minuti > 0,
                        or_(AcdatProgetto.prossimo_il.is_(None), AcdatProgetto.prossimo_il <= adesso())).limit(20))  # fmt: skip
            for id_, minuti in (await db.execute(q)).all():
                if self._in_corso("allinea") >= INSIEME:
                    break
                presa = await db.execute(update(AcdatProgetto).where(
                    AcdatProgetto.id == id_, or_(AcdatProgetto.prossimo_il.is_(None), AcdatProgetto.prossimo_il <= adesso()))
                    .values(prossimo_il=adesso() + timedelta(minutes=minuti)))  # fmt: skip
                await db.commit()
                if presa.rowcount:
                    self._avvia(f"allinea:{id_}", self.allinea(id_))

    async def allinea(self, progetto_id: str) -> None:
        async with self.sessionmaker() as db:
            p = await db.get(AcdatProgetto, progetto_id)
            c = await db.get(AcdatCollegamento, p.collegamento_id)
        esito = await allinea_progetto(self.sessionmaker, self.settings, c, p, http=self.http)
        log.info("ACDat %s, progetto %s: %s", c.id, p.id, esito)

    # --- documenti da prendere ----------------------------------------------------------------------------------

    async def _riprendi(self, avvio: bool) -> None:
        """Lavori rimasti a un worker fermato: gli scaricamenti ripartono; un invio a metà no, si dice alla persona."""
        async with self.sessionmaker() as db:
            for classe, valori in ((AcdatDocumento, {"stato": IN_CODA, "worker": None}),
                                   (AcdatOperazione, {"stato": ERRORE, "worker": None, "finita_il": adesso(), "errore":
                                                      "Interrotto a metà: controlla nell'ACDat che cosa è arrivato e, se serve, ripeti l'invio"})):  # fmt: skip
                fermi = or_(classe.battito_il.is_(None), classe.battito_il < adesso() - SENZA_BATTITO)
                if avvio:
                    fermi = or_(fermi, classe.worker.like(f"{socket.gethostname()}:%"))
                await db.execute(update(classe).where(classe.stato == IN_CORSO, fermi, classe.worker.is_not(None)).values(**valori))
            await db.commit()

    async def _coda_documenti(self) -> None:
        async with self.sessionmaker() as db:
            while self._in_corso("documento") < SCARICAMENTI:
                id_ = await db.scalar(select(AcdatDocumento.id).join(AcdatCollegamento, AcdatCollegamento.id == AcdatDocumento.collegamento_id).where(
                    AcdatDocumento.stato == IN_CODA, AcdatCollegamento.attivo.is_(True), AcdatCollegamento.eliminato_il.is_(None),
                    or_(AcdatDocumento.prossimo_il.is_(None), AcdatDocumento.prossimo_il <= adesso())).order_by(AcdatDocumento.creato_il).limit(1))  # fmt: skip
                if id_ is None:
                    return
                presa = await db.execute(update(AcdatDocumento).where(AcdatDocumento.id == id_, AcdatDocumento.stato == IN_CODA).values(
                    stato=IN_CORSO, worker=self.nome, battito_il=adesso(), tentativi=AcdatDocumento.tentativi + 1))  # fmt: skip
                await db.commit()
                if presa.rowcount:
                    self._avvia(f"documento:{id_}", self._documento(id_))

    async def _documento(self, id_: str) -> None:
        battito = asyncio.create_task(self._batti(AcdatDocumento, id_))
        async with self.sessionmaker() as db:
            d = await db.get(AcdatDocumento, id_)
            c = await db.get(AcdatCollegamento, d.collegamento_id)
        try:
            async with self.sessionmaker() as db:
                chi = await utente_da_usare(db, c, d.richiesto_da)
            async with crea_cliente(self.sessionmaker, self.settings, c, chi, http=self.http) as cliente:
                await D.importa(self.sessionmaker, self.sessionmaker_dati, cliente, id_)
            log.info("ACDat: preso un documento (%s byte)", d.dimensione)
        except asyncio.CancelledError:
            raise
        except Irraggiungibile as e:  # l'ACDat è spento: si riprova senza limite di tentativi, sempre più tardi
            await self._rimanda(id_, d.tentativi, str(e), definitivo=False)
        except ErroreArchivio as e:
            await self._rimanda(id_, d.tentativi, str(e), definitivo=not e.temporaneo)
        except (ErroreAcdat, D.ErroreDocumento) as e:
            await self._rimanda(id_, d.tentativi, str(e), definitivo=True)
        except Exception as e:
            log.exception("Documento dell'ACDat %s", id_)
            await self._rimanda(id_, d.tentativi, f"Errore imprevisto ({type(e).__name__})", definitivo=d.tentativi >= self.massimo_tentativi)
        finally:
            battito.cancel()

    async def _rimanda(self, id_: str, tentativi: int, motivo: str, *, definitivo: bool) -> None:
        async with self.sessionmaker() as db:
            d = await db.get(AcdatDocumento, id_)
            d.errore, d.worker = motivo, None
            d.stato = ERRORE if definitivo else IN_CODA
            d.prossimo_il = None if definitivo else adesso() + timedelta(minutes=min(60, 2 ** min(tentativi, 6)))
            if definitivo:
                d.finito_il = adesso()
                registra(db, await db.get(AcdatCollegamento, d.collegamento_id), "documento_preso", utente=d.richiesto_nome, direzione="entrata",
                         oggetto=f"{d.titolo} ({d.versione_esterna})", esito="errore", dettaglio={"errore": motivo})  # fmt: skip
            await db.commit()

    async def _batti(self, classe, id_: str) -> None:
        while True:
            await asyncio.sleep(30)
            try:
                async with self.sessionmaker() as db:
                    await db.execute(update(classe).where(classe.id == id_).values(battito_il=adesso()))
                    await db.commit()
            except Exception as e:
                log.warning("Segno di vita di un lavoro ACDat non scritto: %s", type(e).__name__)

    # --- invii confermati -----------------------------------------------------------------------------------------

    async def _coda_invii(self) -> None:
        async with self.sessionmaker() as db:
            ids = (await db.scalars(select(AcdatOperazione.id).where(AcdatOperazione.tipo == INVIO_DOCUMENTI, AcdatOperazione.stato == PRONTA)
                                    .order_by(AcdatOperazione.creato_il).limit(5))).all()  # fmt: skip
            for id_ in ids:
                if self._in_corso("invio") >= 1:
                    return
                presa = await db.execute(update(AcdatOperazione).where(AcdatOperazione.id == id_, AcdatOperazione.stato == PRONTA)
                                         .values(stato=IN_CORSO, worker=self.nome, battito_il=adesso()))  # fmt: skip
                await db.commit()
                if presa.rowcount:
                    self._avvia(f"invio:{id_}", self._invio(id_))

    async def _invio(self, id_: str) -> None:
        battito = asyncio.create_task(self._batti(AcdatOperazione, id_))
        async with self.sessionmaker() as db:
            o = await db.get(AcdatOperazione, id_)
            c = await db.get(AcdatCollegamento, o.collegamento_id)
        esito, errore = None, None
        try:
            K.richiedi(c, "documenti.invio")
            url = apri(o.segreti_cifrati, self.settings.chiave_cifratura)
            async with self.sessionmaker() as db:
                chi = await utente_da_usare(db, c, o.user_id, scrive=True)
            async with crea_cliente(self.sessionmaker, self.settings, c, chi, http=self.http) as cliente:
                esito = await D.invia(self.sessionmaker, cliente, id_, url)
        except asyncio.CancelledError:
            raise
        except ErroreAcdat as e:
            errore = str(e)
        except Exception as e:
            log.exception("Invio di documenti all'ACDat %s", c.id)
            errore = f"Errore imprevisto ({type(e).__name__})"
        finally:
            battito.cancel()
        async with self.sessionmaker() as db:
            o = await db.get(AcdatOperazione, id_)
            o.esito, o.errore, o.segreti_cifrati, o.worker, o.finita_il = esito, errore, None, None, adesso()
            if esito and esito["non_riusciti"] and not errore:
                o.errore = f"{esito['non_riusciti']} file su {len(esito['file'])} non inviati"
            o.stato = FATTA if esito and not esito["non_riusciti"] else ERRORE
            if errore:
                registra(db, c, "documento_inviato", utente=o.username, direzione="uscita", esito="errore", dettaglio={"errore": errore})
            await db.commit()

    async def _pulisci(self) -> None:
        if adesso() - self._ultima_pulizia < timedelta(minutes=10):
            return
        self._ultima_pulizia = adesso()
        async with self.sessionmaker() as db:
            await db.execute(update(AcdatOperazione).where(AcdatOperazione.stato.in_((ANTEPRIMA, ATTESA)), AcdatOperazione.scade_il < adesso()).values(
                stato=ANNULLATA, errore="Scaduta", segreti_cifrati=None, finita_il=adesso()))  # fmt: skip
            # gli invii di segnalazioni li esegue l'API nella richiesta: se è caduta a metà nessuno li chiude
            await db.execute(update(AcdatOperazione).where(AcdatOperazione.stato == IN_CORSO, AcdatOperazione.worker.is_(None),
                                                           AcdatOperazione.scade_il < adesso() - timedelta(hours=1)).values(
                stato=ERRORE, finita_il=adesso(), errore="Interrotto a metà: rifai l'anteprima, mostra che cosa manca ancora"))  # fmt: skip
            await db.execute(AcdatOperazione.__table__.delete().where(AcdatOperazione.finita_il < adesso() - CONSERVA_OPERAZIONI))
            await db.commit()
