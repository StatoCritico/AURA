"""Giro della corrispondenza nel worker: quando parte, uno alla volta, «Aggiorna ora», ripresa dopo un arresto.
    cd worker/tests && python test_corrispondenza_worker.py
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import func, select  # noqa: E402

from common.corrispondenza import modelli as M  # noqa: E402
from common.tests import test_corrispondenza as TC  # noqa: E402
from corrispondenza import LavoriCorrispondenza  # noqa: E402


class Giro(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.a = TC.Archivio("giro")
        await self.a.asyncSetUp()
        await self.a.indicizzatore.giro()
        self.lavori = LavoriCorrispondenza(self.a.fabbrica, SimpleNamespace(nocobase_ente="ausl", chiave_cifratura="x", corrispondenza_minuti=10), self.a.fabbrica)

    async def asyncTearDown(self):
        await self.lavori.ferma()
        await self.a.asyncTearDown()
        self.a.doCleanups()

    async def test_giro(self):
        ora = datetime.now()
        self.assertFalse(await self.lavori.controlla(ora))  # appena avviato
        async with self.a.fabbrica() as db:
            db.add(M.ProtocolloImpostazioni(ente_id=self.a.ente_id, attivo=False, richiesto_il=M.adesso(), in_corso_dal=M.adesso()))
            await db.commit()
        self.assertTrue(await self.lavori.controlla(ora))  # «Aggiorna ora»
        self.assertFalse(await self.lavori.controlla(ora))  # uno alla volta
        await self.lavori._task
        async with self.a.fabbrica() as db:
            self.assertEqual(await db.scalar(select(func.count(M.Corrispondenza.id))), 5)
            imp = await db.get(M.ProtocolloImpostazioni, self.a.ente_id)
            self.assertEqual((imp.richiesto_il, imp.in_corso_dal), (None, None))
        self.assertFalse(await self.lavori.controlla(ora + timedelta(minutes=9)))
        self.assertTrue(await self.lavori.controlla(ora + timedelta(minutes=11)))
        self.lavori.minuti = 0
        await self.lavori._task
        self.assertFalse(await self.lavori.controlla(ora + timedelta(days=1)))


if __name__ == "__main__":
    unittest.main()
