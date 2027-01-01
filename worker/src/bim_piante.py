"""BIM → Piante DXF (31/12/2026): la coda `bim_piante`. Ogni disegno si legge in un processo a parte (common/bim/piante.py), con la
memoria e il tempo limitati; il disegno preparato va in una sottocartella nuova e finché non è pronta si vede quello di prima."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sys
import uuid
from pathlib import Path

from bim import LavoroPerso
from bim_correzioni import CodaSemplice
from common.bim import archivio as A
from common.bim import piante as P
from common.bim.cliente import ErroreBim, LavoroRifiutato
from common.bim.modelli import PRONTO
from common.bim.modelli_piante import BimPianta

log = logging.getLogger("worker.bim_piante")
RADICE = Path(A.__file__).resolve().parents[2]  # la cartella che contiene il pacchetto common


class LavoriPiante(CodaSemplice):
    classe = BimPianta

    async def esegui_uno(self, id_: str) -> None:
        async with self.sessionmaker() as db:
            p = await db.get(BimPianta, id_)
            base = await self._cartella(db, p.ente_id, True)
        cartella = await asyncio.to_thread(A.dentro, base, p.cartella)
        sorgente = cartella / P.ORIGINALE
        if not await asyncio.to_thread(sorgente.is_file):
            raise LavoroRifiutato("Il file del disegno non è più nell'archivio")
        impronta = str(uuid.uuid4())
        uscita = cartella / impronta
        await asyncio.to_thread(uscita.mkdir)
        try:
            esito = await self._processo({"sorgente": str(sorgente), "uscita": str(uscita / P.DISEGNO), "memoria_mb": P.MEMORIA_MB})
            layer = esito.pop("layer")
            valori = {"unita_file": esito.pop("unita_file"), "layer": layer, "statistiche": esito, "impronta": impronta}
            if p.unita is None:  # una unità scelta a mano resta
                valori["unita"] = esito["unita"]
            if p.aspetto is None:
                valori["aspetto"] = {"layer_spenti": [x["nome"] for x in layer if x["spento"]]}
            if not await self._aggiorna(BimPianta, id_, stato=PRONTO, worker=None, errore=None, revisione=BimPianta.revisione + 1, **valori):
                raise LavoroPerso
        except BaseException:
            await asyncio.shield(asyncio.to_thread(shutil.rmtree, uscita, True))
            raise
        await asyncio.to_thread(self._togli_vecchi, cartella, impronta)
        log.info("Pianta %s pronta: %s linee, %s punti", id_, esito["linee"], esito["punti"])

    @staticmethod
    def _togli_vecchi(cartella: Path, tieni: str) -> None:
        for c in cartella.iterdir():
            if c.is_dir() and c.name != tieni and A._ID.match(c.name):
                shutil.rmtree(c, ignore_errors=True)

    async def _processo(self, parametri: dict) -> dict:
        ambiente = {**os.environ, "PYTHONPATH": os.pathsep.join(x for x in (str(RADICE), os.environ.get("PYTHONPATH")) if x), "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
        p = await asyncio.create_subprocess_exec(sys.executable, "-m", "common.bim.piante", json.dumps(parametri), env=ambiente, stdin=asyncio.subprocess.DEVNULL,
                                                 stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, preexec_fn=lambda: os.nice(10))  # fmt: skip
        try:
            uscita, errori = await asyncio.wait_for(p.communicate(), P.TEMPO_S)
        except TimeoutError as e:
            raise LavoroRifiutato(f"La lettura del disegno dura più di {P.TEMPO_S // 60} minuti: lasciare solo la pianta che serve e salvare di nuovo") from e
        finally:
            if p.returncode is None:
                p.kill()
                await p.wait()
        try:
            r = json.loads(uscita.splitlines()[-1])
        except (ValueError, IndexError):
            log.error("Pianta: processo finito con %s\n%s", p.returncode, errori[-4000:].decode("utf-8", "replace"))
            raise ErroreBim("La lettura del disegno si è interrotta (il dettaglio è nel registro del worker)") from None
        if "errore" in r:
            raise LavoroRifiutato(r["errore"])
        return r["esito"]
