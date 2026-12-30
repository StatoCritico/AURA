"""Coda dei rilievi nel worker (worker/src/bim_nuvole.py), con il processo di preparazione vero: file caricato e file in
archivio, originale da non conservare, errori definitivi, interruzioni, eliminazione durante il lavoro, ripresa.
    cd worker/tests && python test_bim_nuvole_worker.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import types
import unittest
import uuid
from datetime import timedelta
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src"), str(RADICE / "common" / "tests")]

from nuvole_finte import leggi_preparata, scrivi_las, stanza  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import bim_nuvole as W  # noqa: E402
from common.bim import modelli as M  # noqa: E402
from common.bim.modelli_nuvole import BimNuvola  # noqa: E402
from common.models import Base, Ente  # noqa: E402


class Nuvole(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        self.radice = self.t / "archivio"
        self.bim = self.radice / "BIM"
        self.bim.mkdir(parents=True)
        (self.t / "tmp").mkdir()
        env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(self.radice), "AURA_SOTTOCARTELLA_BIM": "BIM", "ARCHIVI_TMP": str(self.t / "tmp")})
        env.start()
        self.addCleanup(env.stop)
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.t}/x.db")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.S() as db:
            ente = Ente(codice="e", nome="Ente", dati_json={}, moduli_json=[])
            db.add(ente)
            await db.commit()
            self.ente = ente.id
        self.w = self._worker()

    async def asyncTearDown(self):
        await self.w.ferma()
        await self.motore.dispose()
        self.assertEqual(list((self.t / "tmp").iterdir()), [])

    def _worker(self):
        return W.LavoriNuvole(self.S, types.SimpleNamespace(worker_max_tentativi=3))

    async def _nuvola(self, n=20_000, **k) -> str:
        id_ = str(uuid.uuid4())
        cartella = self.bim / "_nuvole" / id_
        cartella.mkdir(parents=True)
        f = scrivi_las(cartella / "originale.las", *stanza(n))
        async with self.S() as db:
            db.add(BimNuvola(id=id_, ente_id=self.ente, titolo="R", nome_file="r.las", formato="las", dimensione=f.stat().st_size,
                             spazio_originale=f.stat().st_size, cartella=f"_nuvole/{id_}", **k))  # fmt: skip
            await db.commit()
        return id_

    async def _leggi(self, id_) -> BimNuvola:
        async with self.S() as db:
            return await db.get(BimNuvola, id_)

    async def _giro(self) -> int:
        n = await self.w.giro()
        await self.w.attendi()
        return n

    async def test_preparazione(self):
        a, b = await self._nuvola(), await self._nuvola(conserva_originale=False)
        self.assertEqual([await self._giro(), await self._giro(), await self._giro()], [1, 1, 0])  # una per volta
        v = await self._leggi(a)
        self.assertEqual((v.stato, v.errore, v.punti_originali, v.avanzamento, v.worker), ("pronto", None, 20_000, 100, None))
        _, p, *_ = leggi_preparata(self.bim / v.cartella / v.impronta)
        self.assertEqual((len(p), v.spazio_dati), (v.punti, sum(f.stat().st_size for f in (self.bim / v.cartella / v.impronta).iterdir())))
        self.assertTrue(v.spazio_originale and v.statistiche["memoria_mb"])
        v = await self._leggi(b)
        self.assertEqual((v.spazio_originale, [x.name for x in (self.bim / v.cartella).iterdir()]), (0, [v.impronta]))

    async def test_riprepara_e_file_in_archivio(self):
        id_ = await self._nuvola()
        await self._giro()
        prima = await self._leggi(id_)
        os.rename(self.bim / prima.cartella / "originale.las", self.radice / "rilievo.las")
        async with self.S() as db:
            v = await db.get(BimNuvola, id_)
            v.origine_percorso, v.stato, v.passo_mm = "rilievo.las", M.IN_CODA, 200
            await db.commit()
        await self._giro()
        dopo = await self._leggi(id_)
        self.assertNotEqual(prima.impronta, dopo.impronta)
        self.assertLess(dopo.punti, prima.punti / 3)
        self.assertEqual([x.name for x in (self.bim / dopo.cartella).iterdir()], [dopo.impronta])
        self.assertTrue((self.radice / "rilievo.las").is_file(), "il file dell'archivio non si tocca")

    async def test_errori(self):
        id_ = await self._nuvola()
        f = self.bim / "_nuvole" / id_ / "originale.las"
        f.write_bytes(f.read_bytes()[:1000])
        await self._giro()
        v = await self._leggi(id_)
        self.assertEqual(v.stato, "errore")
        self.assertIn("incompleto", v.errore)
        self.assertEqual([x.name for x in f.parent.iterdir()], ["originale.las"])
        f.unlink()
        async with self.S() as db:
            (await db.get(BimNuvola, id_)).stato = M.IN_CODA
            await db.commit()
        await self._giro()
        self.assertIn("non è più nell'archivio", (await self._leggi(id_)).errore)
        # il processo ucciso dal sistema (memoria) si ritenta
        id_ = await self._nuvola()
        with mock.patch.object(W.sys, "executable", "/bin/false"):
            await self._giro()
        v = await self._leggi(id_)
        self.assertEqual((v.stato, v.tentativi), ("in_coda", 1))
        self.assertIn("Si riprova da solo", v.errore)

    async def test_fermata_eliminazione_e_ripresa(self):
        id_ = await self._nuvola(400_000)
        await self.w.giro()
        await asyncio.sleep(0.6)
        await self.w.ferma()
        v = await self._leggi(id_)
        self.assertEqual((v.stato, v.tentativi), ("in_coda", 0))
        self.assertEqual([x.name for x in (self.bim / v.cartella).iterdir()], ["originale.las"])
        self.w = self._worker()
        await self.w.giro()
        await asyncio.sleep(0.4)
        async with self.S() as db:
            (await db.get(BimNuvola, id_)).eliminato_il = M.adesso()
            await db.commit()
        await self.w.attendi()
        v = await self._leggi(id_)
        self.assertIsNone(v.impronta)
        self.assertEqual(await self._giro(), 0)
        async with self.S() as db:  # worker sparito a metà
            v = await db.get(BimNuvola, id_)
            v.eliminato_il, v.stato, v.worker, v.battito_il = None, M.IN_CORSO, "altro:1", M.adesso() - timedelta(minutes=9)
            await db.commit()
        self.assertEqual(await self._giro(), 1)
        self.assertEqual((await self._leggi(id_)).stato, "pronto")


if __name__ == "__main__":
    unittest.main()
