"""BIM, rilievi (25/12/2026): la coda delle nuvole di punti (`bim_nuvole`), con le stesse regole di bim.py (presa in carico
con UPDATE condizionato, battito, ripresa dopo un'interruzione, tentativi).

La preparazione (common/bim/nuvole_prepara.py) gira in un processo a parte, uno per volta: ha la memoria limitata, cede la CPU
agli altri lavori e, se il worker si ferma, si ferma anche lui. Sta nel worker e non nel servizio `bim` perché qui l'archivio
è montato: un rilievo da qualche GB si legge dov'è, senza mandarlo per HTTP e senza tenerlo due volte su disco.

I punti preparati vanno in una sottocartella nuova (`impronta`): finché non è pronta si vedono quelli di prima."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

from sqlalchemy import or_, select, update

from bim import SENZA_BATTITO, LavoriBim, LavoroPerso
from common import percorsi
from common.bim import archivio as A
from common.bim import nuvole as N
from common.bim.cliente import ErroreBim, LavoroRifiutato
from common.bim.modelli import ERRORE, IN_CODA, IN_CORSO, PRONTO, adesso
from common.bim.modelli_nuvole import BimNuvola, limiti_ente

log = logging.getLogger("worker.bim_nuvole")
SENZA_AVANZARE = 3600  # secondi senza una riga di avanzamento: il processo è bloccato e terrebbe ferma la coda
RADICE = Path(A.__file__).resolve().parents[2]  # la cartella che contiene il pacchetto common


class LavoriNuvole(LavoriBim):
    async def giro(self) -> int:
        await self._riprendi()
        if self._lavori or not (id_ := await self._prendi(BimNuvola)):
            return 0
        t = asyncio.create_task(self._esegui(BimNuvola, id_))
        self._lavori.add(t)
        t.add_done_callback(self._lavori.discard)
        return 1

    async def _riprendi(self) -> None:
        fermi = or_(BimNuvola.battito_il.is_(None), BimNuvola.battito_il < adesso() - SENZA_BATTITO)
        if not self._ripreso:  # riavvio nello stesso contenitore
            fermi = or_(fermi, BimNuvola.worker.like(f"{self.nome.rsplit(':', 1)[0]}:%"))
        async with self.sessionmaker() as db:
            persi = await db.execute(update(BimNuvola).where(BimNuvola.stato == IN_CORSO, fermi, BimNuvola.tentativi >= self.massimo_tentativi).values(
                stato=ERRORE, worker=None, errore="Interrotta più volte: il worker si ferma durante la preparazione (memoria del server?)"))  # fmt: skip
            r = await db.execute(update(BimNuvola).where(BimNuvola.stato == IN_CORSO, fermi).values(
                stato=IN_CODA, worker=None, prossimo_il=None, errore="Ripresa dopo un'interruzione"))  # fmt: skip
            await db.commit()
        if r.rowcount or persi.rowcount:
            log.info("Rilievi: %d preparazioni interrotte rimesse in coda, %d abbandonate", r.rowcount, persi.rowcount)
        self._ripreso = True

    async def _prendi(self, classe) -> str | None:
        async with self.sessionmaker() as db:
            for id_ in (await db.scalars(select(classe.id).where(classe.stato == IN_CODA, classe.eliminato_il.is_(None), or_(
                    classe.prossimo_il.is_(None), classe.prossimo_il <= adesso())).order_by(classe.creato_il).limit(20))).all():  # fmt: skip
                r = await db.execute(update(classe).where(classe.id == id_, classe.stato == IN_CODA).values(
                    stato=IN_CORSO, worker=self.nome, battito_il=adesso(), tentativi=classe.tentativi + 1, errore=None, avanzamento=0))  # fmt: skip
                await db.commit()
                if r.rowcount:
                    return id_
        return None

    async def _verifica(self, id_: str) -> None:  # chiamata da LavoriBim._esegui
        await self._prepara(id_)

    async def _prepara(self, id_: str) -> None:
        async with self.sessionmaker() as db:
            v = await db.get(BimNuvola, id_)
            limiti = await limiti_ente(db, v.ente_id)
            base = await self._cartella(db, v.ente_id, True)
        if v.origine_percorso:
            sorgente = await asyncio.to_thread(A.dentro, percorsi.radice(), v.origine_percorso)
        else:
            sorgente = await asyncio.to_thread(A.dentro, base, f"{v.cartella}/{N.nome_originale(v.formato)}")
        if not await asyncio.to_thread(sorgente.is_file):
            raise LavoroRifiutato("Il file del rilievo non è più nell'archivio")
        impronta = str(uuid.uuid4())
        cartella = await asyncio.to_thread(A.dentro, base, v.cartella)
        await asyncio.to_thread(self._togli_vecchie, cartella, v.impronta)  # resti di un tentativo interrotto
        try:
            with tempfile.TemporaryDirectory(prefix="nuvola-", dir=os.environ.get("ARCHIVI_TMP") or None) as t:
                esito = await self._processo(id_, {
                    "sorgente": str(sorgente), "uscita": str(cartella / impronta), "temporanei": t, "passo_mm": float(v.passo_mm),
                    "punti_massimi": limiti["punti_massimi"], "punti_letti_massimi": limiti["punti_letti_massimi"], "unita": v.unita,
                    "asse_su": v.asse_su, "memoria_mb": limiti["memoria_mb"]})  # fmt: skip
            async with self.sessionmaker() as db:
                valido = await db.scalar(select(BimNuvola.id).where(BimNuvola.id == id_, BimNuvola.worker == self.nome, BimNuvola.eliminato_il.is_(None)))
            if not valido:
                raise LavoroPerso
        except BaseException:
            await asyncio.shield(asyncio.to_thread(shutil.rmtree, cartella / impronta, True))
            raise
        campi = {k: esito.pop(k) for k in ("punti_originali", "punti", "spazio_dati")}
        if not await self._aggiorna(BimNuvola, id_, stato=PRONTO, worker=None, errore=None, avanzamento=100, impronta=impronta,
                                    statistiche=esito, preparata_il=adesso(), **campi):  # fmt: skip
            await asyncio.to_thread(shutil.rmtree, cartella / impronta, True)
            return
        await asyncio.to_thread(self._togli_vecchie, cartella, impronta)
        if not v.origine_percorso and not v.conserva_originale:
            await asyncio.to_thread(N.togli_originale, base, v.cartella, v.formato)
            async with self.sessionmaker() as db:
                await db.execute(update(BimNuvola).where(BimNuvola.id == id_).values(spazio_originale=0))
                await db.commit()
        log.info("Rilievo %s pronto: %s punti su %s in %s s, memoria %s MB", id_, campi["punti"], campi["punti_originali"],
                 esito.get("secondi"), esito.get("memoria_mb"))  # fmt: skip

    @staticmethod
    def _togli_vecchie(cartella: Path, tieni: str | None) -> None:
        if cartella.is_dir():
            for c in cartella.iterdir():
                if c.is_dir() and c.name != tieni and A._ID.match(c.name):
                    shutil.rmtree(c, ignore_errors=True)

    async def _processo(self, id_: str, parametri: dict) -> dict:
        ambiente = {**os.environ, "PYTHONPATH": os.pathsep.join(x for x in (str(RADICE), os.environ.get("PYTHONPATH")) if x),
                    "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}  # fmt: skip
        p = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "common.bim.nuvole_prepara", json.dumps(parametri), env=ambiente, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, preexec_fn=lambda: os.nice(10))  # fmt: skip
        coda_errori = asyncio.create_task(p.stderr.read())
        ultimo: dict = {}
        try:
            while riga := await asyncio.wait_for(p.stdout.readline(), SENZA_AVANZARE):
                try:
                    ultimo = json.loads(riga)
                except ValueError:
                    continue
                if "avanzamento" in ultimo and not await self._aggiorna(BimNuvola, id_, avanzamento=int(ultimo["avanzamento"]), battito_il=adesso()):
                    raise LavoroPerso
            codice = await p.wait()
        except TimeoutError as e:
            raise ErroreBim(f"La preparazione è ferma da {SENZA_AVANZARE // 60} minuti: interrotta") from e
        finally:
            if p.returncode is None:
                p.kill()
                await p.wait()
            errori = await coda_errori
        if "esito" in ultimo:
            return ultimo["esito"]
        if "errore" in ultimo:
            raise LavoroRifiutato(ultimo["errore"])
        if "guasto" in ultimo:
            raise ErroreBim(ultimo["guasto"])
        log.error("Rilievo %s: processo finito con %s\n%s", id_, codice, errori[-4000:].decode("utf-8", "replace"))
        if codice < 0:
            raise ErroreBim("La preparazione è stata interrotta dal sistema: probabilmente è finita la memoria del server")
        raise ErroreBim("La preparazione si è fermata per un errore imprevisto (il dettaglio è nel registro del worker)")
