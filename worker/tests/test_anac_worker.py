"""Copia ANAC nel worker (worker/src/anac.py): il primo giro solo a richiesta, un giro alla volta, ripresa dopo un
riavvio, CIG dei contratti di AURA passati al giro, spegnimento con ANAC_ORA negativo. Nessuna rete.
    cd worker/tests && python test_anac_worker.py
"""

from __future__ import annotations

import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import anac as W  # noqa: E402
from common.anac import aggiorna as A  # noqa: E402
from common.anac import modelli as M  # noqa: E402
from common.models import Base, Ente  # noqa: E402
from common.nocobase import prova  # noqa: E402


class AnacWorker(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore = create_async_engine("sqlite+aiosqlite://")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(self.motore)
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.S() as db:
            ente = Ente(codice="ausl", nome="Azienda di prova", dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            self.ente = ente.id
            db.add(M.AnacImpostazioni(ente_id=ente.id, codice_fiscale="01234567890"))
            await db.commit()
        self.giri = []

        async def finto(sessioni, ente_id, http, *, altri_cig=None, **kw):
            self.giri.append(altri_cig)
            async with sessioni() as db:
                imp = await db.get(M.AnacImpostazioni, ente_id)
                imp.richiesto_il, imp.ultima_verifica, imp.esito = None, M.adesso(), M.COMPLETATO
                await db.commit()
            return A.Esito(enti=1, file=1)

        p = mock.patch.object(A, "aggiorna_ente", finto)
        p.start()
        self.addCleanup(p.stop)

    async def asyncTearDown(self):
        await self.motore.dispose()

    async def _imposta(self, **valori):
        async with self.S() as db:
            imp = await db.get(M.AnacImpostazioni, self.ente)
            for k, v in valori.items():
                setattr(imp, k, v)
            await db.commit()

    async def test_giro(self):
        L = W.LavoriAnac(self.S, types.SimpleNamespace(anac_ora=4, nocobase_ente="ausl"))
        t = datetime.now()
        self.assertTrue(L.controlla(t))
        self.assertFalse(L.controlla(t))  # uno alla volta
        await L._task
        self.assertEqual(self.giri, [])  # nessun «Aggiorna ora»: non si scarica da solo
        await self._imposta(richiesto_il=M.adesso())
        self.assertFalse(L.controlla(t + timedelta(seconds=10)))
        self.assertTrue(L.controlla(t + timedelta(minutes=1)))
        await L._task
        self.assertEqual(len(self.giri), 1)
        self.assertIn("B123456789", self.giri[0])

    async def test_ripresa_e_spento(self):
        await self._imposta(in_corso_dal=M.adesso(), avanzamento="File 3 di 9")
        L = W.LavoriAnac(self.S, types.SimpleNamespace(anac_ora=4, nocobase_ente="altro"))
        L.controlla()
        await L._task
        self.assertEqual(self.giri, [set()])  # ripreso; i contratti in archivio sono di un altro ente
        self.assertFalse(W.LavoriAnac(self.S, types.SimpleNamespace(anac_ora=-1)).controlla())


if __name__ == "__main__":
    unittest.main()
