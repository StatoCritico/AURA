"""BIM (24/12/2026): la coda delle conversioni (`bim_versioni`) e quella delle verifiche clash, confronto, IDS e ontologia (`bim_verifiche`),
eseguite con il servizio `bim` (common/bim/cliente.py). Le code stanno nel database: niente RabbitMQ, niente si perde.

- La presa in carico è un UPDATE condizionato: due worker non prendono lo stesso lavoro.
- Chi lavora scrive `battito_il` ogni 30 secondi; un lavoro «in corso» senza battito da 3 minuti (worker fermato, server
  riavviato) torna in coda da solo. All'avvio tornano subito in coda quelli rimasti a questo worker.
- Servizio spento o non configurato, servizio occupato (429), cartella non montata: il lavoro resta in coda, con il motivo in
  `errore`, e non consuma tentativi. File o parametri rifiutati: errore subito. Altri errori: WORKER_MAX_TENTATIVI volte, con
  attese crescenti.
- Ogni ora si cancellano i caricamenti a pezzi abbandonati."""

from __future__ import annotations

import asyncio
import gzip
import logging
import os
import shutil
import socket
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.orm import undefer

from common import percorsi
from common.bim import archivio as A
from common.bim import coordinamento as C
from common.bim import verifiche as V
from common.bim.cliente import ErroreBim, LavoroRifiutato, ServizioOccupato, ServizioSpento, crea_cliente
from common.bim.modelli import (ERRORE, IN_CODA, IN_CORSO, PRONTO, BimCaricamento, BimModello, BimVerifica, BimVersione, adesso,
                                impostazioni_ente)  # fmt: skip
from common.bim.modelli_coordinamento import RICONTROLLO
from common.models import Ente

try:
    import bim_automazioni
except ModuleNotFoundError:  # le prove dell'API caricano questo file dal percorso
    sys.path.append(str(Path(__file__).parent))
    import bim_automazioni

log = logging.getLogger("worker.bim")

INTERVALLO = 5.0  # secondi fra due sguardi alla coda
SENZA_BATTITO = timedelta(minutes=3)
ATTESA_SPENTO = 60
INSIEME = 4  # lavori insieme di questo worker, su tutti gli enti


class LavoroPerso(Exception):
    """Il modello è stato eliminato o la riga non è più di questo worker: il risultato si butta."""


class LavoriBim:
    def __init__(self, sessionmaker, settings, cliente=None, sessionmaker_dati=None):
        self.sessionmaker = sessionmaker
        self.sessionmaker_dati = sessionmaker_dati or sessionmaker  # tabelle dei dati (sedi)
        self.settings = settings
        self.cliente = cliente or crea_cliente(settings)
        self.nome = f"{socket.gethostname()}:{os.getpid()}"[:255]
        self.massimo_tentativi = max(1, int(getattr(settings, "worker_max_tentativi", 3)))
        self._ciclo: asyncio.Task | None = None
        self._lavori: set[asyncio.Task] = set()
        self._fila: asyncio.Task | None = None
        self._ripreso = False
        self._ultima_pulizia = datetime.min

    # --- ciclo ------------------------------------------------------------------------------------

    def controlla(self) -> bool:
        """Dalla manutenzione del worker: tiene acceso il ciclo che guarda la coda."""
        if self._ciclo is not None and not self._ciclo.done():
            return False
        self._ciclo = asyncio.create_task(self._gira())
        return True

    async def _gira(self) -> None:
        while True:
            try:
                await self.giro()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Errore nella coda del BIM")
                await asyncio.sleep(60)
            await asyncio.sleep(INTERVALLO)

    async def ferma(self) -> None:
        """I lavori in corso tornano in coda: ripartono con il prossimo avvio."""
        compiti = [t for t in (self._ciclo, *self._lavori) if t is not None and not t.done()]
        for t in compiti:
            t.cancel()
        await asyncio.gather(*compiti, return_exceptions=True)
        await self.cliente.close()

    async def attendi(self) -> None:
        while self._lavori:
            await asyncio.gather(*self._lavori, return_exceptions=True)
            # un lavoro già finito non fa aspettare gather: qui si lascia girare chi lo toglie dall'insieme
            await asyncio.sleep(0)

    async def giro(self) -> int:
        """Riprende i lavori interrotti e prende quelli in coda finché c'è posto; quanti ne ha avviati."""
        await self._riprendi()
        await self._pulisci()
        avviati = 0
        while len(self._lavori) < INSIEME and (id_ := await self._prendi(BimVersione)):
            self._avvia(self._esegui(BimVersione, id_))
            avviati += 1
        if (self._fila is None or self._fila.done()) and (id_ := await self._prendi(BimVerifica)):
            self._fila = self._avvia(self._verifiche(id_))
            avviati += 1
        await bim_automazioni.giro(self.sessionmaker)
        return avviati

    def _avvia(self, lavoro) -> asyncio.Task:
        t = asyncio.create_task(lavoro)
        self._lavori.add(t)
        t.add_done_callback(self._lavori.discard)
        return t

    async def _verifiche(self, id_: str | None) -> None:
        """Una verifica dopo l'altra, senza pause: una matrice ne mette in coda molte e il servizio ne fa una per volta."""
        while id_:
            await self._esegui(BimVerifica, id_)
            id_ = await self._prendi(BimVerifica)

    async def _riprendi(self) -> None:
        async with self.sessionmaker() as db:
            for classe in (BimVersione, BimVerifica):
                fermi = or_(classe.battito_il.is_(None), classe.battito_il < adesso() - SENZA_BATTITO)
                if not self._ripreso:  # riavvio nello stesso contenitore
                    fermi = or_(fermi, classe.worker.like(f"{socket.gethostname()}:%"))
                persi = await db.execute(update(classe).where(classe.stato == IN_CORSO, fermi, classe.tentativi >= self.massimo_tentativi).values(
                    stato=ERRORE, worker=None, errore="Interrotta più volte: il servizio o il worker si fermano durante questo lavoro"))  # fmt: skip
                r = await db.execute(update(classe).where(classe.stato == IN_CORSO, fermi).values(
                    stato=IN_CODA, worker=None, prossimo_il=None, errore="Ripresa dopo un'interruzione"))  # fmt: skip
                if r.rowcount or persi.rowcount:
                    log.info("BIM: %d lavori interrotti rimessi in coda, %d abbandonati (%s)", r.rowcount, persi.rowcount, classe.__tablename__)
            await db.commit()
        self._ripreso = True

    async def _prendi(self, classe) -> str | None:
        async with self.sessionmaker() as db:
            q = select(classe.id, classe.ente_id).where(classe.stato == IN_CODA, or_(classe.prossimo_il.is_(None), classe.prossimo_il <= adesso()))
            if classe is BimVersione:
                q = q.join(BimModello, BimModello.id == BimVersione.modello_id).where(BimModello.eliminato_il.is_(None))
            else:
                q = q.where(BimVerifica.eliminato_il.is_(None))
            in_corso = dict((await db.execute(select(BimVersione.ente_id, func.count()).where(BimVersione.stato == IN_CORSO).group_by(BimVersione.ente_id))).all())
            # chi ricontrolla una segnalazione aspetta la risposta: passa davanti alle matrici
            prima = [case((BimVerifica.tipo == RICONTROLLO, 0), else_=1)] if classe is BimVerifica else []
            for id_, ente_id in (await db.execute(q.order_by(*prima, classe.creato_il).limit(50))).all():
                if classe is BimVersione and in_corso.get(ente_id, 0) >= (await impostazioni_ente(db, ente_id))["conversioni_parallele"]:
                    continue
                r = await db.execute(update(classe).where(classe.id == id_, classe.stato == IN_CODA).values(
                    stato=IN_CORSO, worker=self.nome, battito_il=adesso(), tentativi=classe.tentativi + 1, errore=None))  # fmt: skip
                await db.commit()
                if r.rowcount:
                    return id_
        return None

    # --- un lavoro ---------------------------------------------------------------------------------

    async def _battito(self, classe, id_: str) -> None:
        while True:
            await asyncio.sleep(30)
            try:
                async with self.sessionmaker() as db:
                    await db.execute(update(classe).where(classe.id == id_, classe.worker == self.nome).values(battito_il=adesso()))
                    await db.commit()
            except Exception:  # noqa: BLE001 - un database lento non ferma la conversione
                log.warning("BIM: battito di %s non scritto", id_, exc_info=True)

    async def _esegui(self, classe, id_: str) -> None:
        battito = asyncio.create_task(self._battito(classe, id_))
        try:
            await (self._converti(id_) if classe is BimVersione else self._verifica(id_))
        except asyncio.CancelledError:
            await asyncio.shield(self._rimetti(classe, id_, "In coda: il worker è stato fermato", 0, conta=False))
            raise
        except LavoroPerso:
            log.info("BIM: %s non più valido, risultato scartato", id_)
            await self._rimetti(classe, id_, None, 0, conta=False)
        except ServizioSpento as e:
            await self._rimetti(classe, id_, str(e), ATTESA_SPENTO, conta=False)
        except ServizioOccupato as e:
            await self._rimetti(classe, id_, str(e), e.attesa, conta=False)
        except A.ErroreArchivio as e:
            if e.temporaneo:
                await self._rimetti(classe, id_, str(e), ATTESA_SPENTO, conta=False)
            else:
                await self._fallisci(classe, id_, str(e))
        except (LavoroRifiutato, V.VerificaNonValida) as e:
            await self._fallisci(classe, id_, str(e))
        except ErroreBim as e:
            await self._ritenta(classe, id_, str(e))
        except Exception as e:
            log.exception("BIM: errore nel lavoro %s", id_)
            await self._ritenta(classe, id_, f"Errore imprevisto ({type(e).__name__})")
        finally:
            battito.cancel()

    async def _aggiorna(self, classe, id_: str, **valori) -> bool:
        """Solo se il lavoro è ancora di questo worker."""
        async with self.sessionmaker() as db:
            r = await db.execute(update(classe).where(classe.id == id_, classe.stato == IN_CORSO, classe.worker == self.nome).values(**valori))
            await db.commit()
            return bool(r.rowcount)

    async def _rimetti(self, classe, id_: str, motivo: str | None, attesa: int, conta: bool = True) -> None:
        altri = {} if conta else {"tentativi": case((classe.tentativi > 0, classe.tentativi - 1), else_=0)}
        await self._aggiorna(classe, id_, stato=IN_CODA, worker=None, errore=motivo, prossimo_il=adesso() + timedelta(seconds=attesa) if attesa else None, **altri)

    async def _fallisci(self, classe, id_: str, motivo: str) -> None:
        log.warning("BIM: %s %s: %s", classe.__tablename__, id_, motivo)
        await self._aggiorna(classe, id_, stato=ERRORE, worker=None, errore=motivo[:5000])

    async def _ritenta(self, classe, id_: str, motivo: str) -> None:
        async with self.sessionmaker() as db:
            tentativi = await db.scalar(select(classe.tentativi).where(classe.id == id_)) or 0
        if tentativi >= self.massimo_tentativi:
            await self._fallisci(classe, id_, f"{motivo}. Tentativi: {tentativi}")
        else:
            await self._rimetti(classe, id_, f"{motivo}. Si riprova da solo (tentativo {tentativi} di {self.massimo_tentativi})", 60 * tentativi)

    async def _cartella(self, db, ente_id: str, scrittura: bool = False) -> Path:
        base = await percorsi.percorso_ente(db, ente_id, "bim")
        await asyncio.to_thread(A.pronta, percorsi.radice(), base, scrittura)
        return base

    async def _file(self, base: Path, v: BimVersione, nome: str) -> Path:
        def cerca() -> Path:
            p = A.dentro(base, f"{v.cartella}/{nome}")
            if not p.is_file():
                raise A.ErroreArchivio(f"Manca {nome} della versione {v.numero} nell'archivio", 404)
            return p

        return await asyncio.to_thread(cerca)

    async def _converti(self, id_: str) -> None:
        async with self.sessionmaker() as db:
            v = await db.get(BimVersione, id_)
            base = await self._cartella(db, v.ente_id, True)
        ifc = await self._file(base, v, A.ORIGINALE)
        # disco locale del worker (o ARCHIVI_TMP), non la condivisione di rete
        with tempfile.TemporaryDirectory(prefix="bim-", dir=os.environ.get("ARCHIVI_TMP") or None) as t:
            esito = await self.cliente.converti(ifc, Path(t))
            async with self.sessionmaker() as db:
                valido = await db.scalar(select(BimVersione.id).join(BimModello, BimModello.id == BimVersione.modello_id).where(
                    BimVersione.id == id_, BimVersione.worker == self.nome, BimModello.eliminato_il.is_(None)))  # fmt: skip
            if not valido:
                raise LavoroPerso
            await asyncio.to_thread(A.salva_risultato, base, v.cartella, Path(t))
        statistiche = {**(esito.get("statistiche") or {}), "avvisi": esito.get("avvisi") or []}
        if await self._aggiorna(BimVersione, id_, stato=PRONTO, worker=None, errore=None, schema_ifc=str(esito.get("schema") or "")[:30] or None,
                                statistiche=statistiche, componenti=esito.get("componenti"), convertito_il=adesso()):  # fmt: skip
            log.info("BIM: versione %s convertita (%s elementi)", id_, statistiche.get("elementi"))
            await bim_automazioni.dopo_conversione(self.sessionmaker, id_)

    async def _verifica(self, id_: str) -> None:
        async with self.sessionmaker() as db:
            v = await db.get(BimVerifica, id_)
            base = await self._cartella(db, v.ente_id)
            righe = {x.id: x for x in (await db.scalars(select(BimVersione).join(BimModello, BimModello.id == BimVersione.modello_id).where(
                BimVersione.id.in_(v.versioni), BimVersione.ente_id == v.ente_id, BimModello.eliminato_il.is_(None)))).all()}  # fmt: skip
            p = v.parametri or {}
            da = set((p.get("cambiate_da") or {}).values())
            precedenti = {x.id: x for x in (await db.scalars(select(BimVersione).where(BimVersione.id.in_(da), BimVersione.ente_id == v.ente_id))).all()} if da else {}
            prima = await db.scalar(select(BimVerifica).options(undefer(BimVerifica.esiti)).where(
                BimVerifica.id == p["riprende"], BimVerifica.ente_id == v.ente_id)) if p.get("riprende") else None  # fmt: skip
        if len(righe) != len(v.versioni):
            raise V.VerificaNonValida("Un modello della verifica è stato eliminato")
        versioni = [righe[i] for i in v.versioni]
        file = lambda x, nome: self._file(base, x, nome)  # noqa: E731
        if v.tipo == RICONTROLLO:
            riepilogo, esiti = await C.esegui_ricontrollo(v, versioni, self.cliente, file)
        elif v.tipo == "clash":
            riepilogo, esiti = await C.esegui_clash(v, versioni, precedenti, prima, self.cliente, file)
        elif v.tipo in bim_automazioni.TIPI:  # ids, dati
            r = await bim_automazioni.esegui(self, v, [await self._file(base, x, A.FRAG if v.tipo == "ids" else A.INDICE) for x in versioni], versioni)
            riepilogo, esiti = r["riepilogo"], r["esiti"]
        else:
            with tempfile.TemporaryDirectory(prefix="bim-", dir=os.environ.get("ARCHIVI_TMP") or None) as t:
                indici = []
                for x, nome in zip(versioni, ("prima.json", "dopo.json"), strict=True):
                    indici.append(Path(t) / nome)
                    await asyncio.to_thread(_decomprimi, await self._file(base, x, A.INDICE), indici[-1])
                r = await self.cliente.confronta(*indici)
            riepilogo, esiti = dict(r.get("riepilogo") or {}), V.esiti_confronto(r, *v.versioni)
        esiti = V.con_chiavi(esiti)
        testo = await asyncio.to_thread(V.comprimi, esiti)
        async with self.sessionmaker() as db:
            riga = await db.scalar(select(BimVerifica).where(BimVerifica.id == id_, BimVerifica.worker == self.nome, BimVerifica.stato == IN_CORSO).with_for_update())
            if riga is None or riga.eliminato_il is not None:
                raise LavoroPerso
            if prima is not None:
                riepilogo.update(await C.riprendi(db, v, prima, {e["chiave"] for e in esiti}, bool(riepilogo.get("parziale"))))
            riga.stato, riga.riepilogo, riga.esiti, riga.finita_il, riga.worker, riga.errore = PRONTO, riepilogo, testo, adesso(), None, None
            await db.commit()
        log.info("BIM: verifica %s (%s) finita, %d esiti", id_, v.tipo, len(esiti))

    # --- caricamenti abbandonati -----------------------------------------------------------------------

    async def _pulisci(self) -> None:
        if datetime.now() - self._ultima_pulizia < timedelta(hours=1):
            return
        self._ultima_pulizia = datetime.now()
        async with self.sessionmaker() as db:
            for ente_id in (await db.scalars(select(Ente.id))).all():
                ore = (await impostazioni_ente(db, ente_id))["ore_caricamenti"]
                base = await percorsi.percorso_ente(db, ente_id, "bim")
                if not await asyncio.to_thread(base.is_dir):
                    continue
                limite = adesso() - timedelta(hours=ore)
                scaduti = (await db.scalars(select(BimCaricamento).where(BimCaricamento.ente_id == ente_id, BimCaricamento.attivita_il < limite))).all()
                for c in scaduti:
                    await asyncio.to_thread(A.chiudi_caricamento, base, c.id)
                    await db.delete(c)
                await db.commit()
                # di tutti gli enti: possono condividere la cartella
                vivi = set((await db.scalars(select(BimCaricamento.id))).all())
                orfani = await asyncio.to_thread(A.pulisci_orfani, base, vivi, max(ore, 24))
                if scaduti or orfani:
                    log.info("BIM: %d caricamenti abbandonati cancellati", len(scaduti) + orfani)


def _decomprimi(da: Path, a: Path) -> None:
    with gzip.open(da, "rb") as f, open(a, "wb") as g:
        shutil.copyfileobj(f, g, A.BLOCCO)
