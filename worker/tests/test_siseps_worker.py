"""Dati SISEPS nel worker (worker/src/siseps.py): il giro parte dalla manutenzione, al più uno alla volta e
una lettura del database al minuto, scarica dal ReportER finto (risposte vere registrate) e propone gli
abbinamenti stabilimento → sede con le sedi del campione dei dati (Ospedale di Ravenna → 1RAV); con
SISEPS_GIORNI=0 non parte. Nessuna rete.
    cd worker/tests && python test_siseps_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import siseps as W  # noqa: E402
from common.models import Base, Ente  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.siseps import aggiorna as A  # noqa: E402
from common.siseps import modelli as M  # noqa: E402
from common.tests.siseps_finti import ADESSO, client_finto, impostazioni_prova  # noqa: E402


class SisepsWorker(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore = create_async_engine("sqlite+aiosqlite://")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(self.motore)
        self.sessioni = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.sessioni() as db:
            db.add(Ente(codice="ausl", nome="Azienda USL della Romagna", dati_json={}, moduli_json=[]))
            await db.commit()
        self.giri = 0
        vero = A.giro

        async def giro_finto(sessioni, settings, **kw):
            self.giri += 1
            client, _t = client_finto()
            async with sessioni() as db:  # un anno, come la registrazione
                for e in (await db.scalars(select(Ente))).all():
                    imp = await M.impostazioni(db, e.id, crea=True)
                    imp.anni = 1
                await db.commit()
            return await vero(sessioni, settings, client=client, adesso=lambda: ADESSO, **kw)

        patch = mock.patch.object(W.aggiorna, "giro", giro_finto)
        patch.start()
        self.addCleanup(patch.stop)

    async def asyncTearDown(self):
        await self.motore.dispose()

    async def test_giro_e_proposte(self):
        lavori = W.LavoriSiseps(self.sessioni, impostazioni_prova())
        self.assertTrue(lavori.controlla(ADESSO))
        self.assertFalse(lavori.controlla(ADESSO))  # già in corso
        await lavori._task
        self.assertFalse(lavori.controlla(ADESSO + timedelta(seconds=10)))  # al più una volta al minuto
        self.assertEqual(self.giri, 1)
        async with self.sessioni() as db:
            self.assertGreater(len((await db.scalars(select(M.SisepsPostiLetto))).all()), 100)
            rav = await db.scalar(select(M.SisepsStruttura).where(M.SisepsStruttura.nome == "OSPEDALE RAVENNA",
                                                                M.SisepsStruttura.livello == M.STABILIMENTO))
            proposte = (await db.scalars(select(M.SisepsAbbinamento).where(M.SisepsAbbinamento.struttura_id == rav.id))).all()
            self.assertEqual([(a.sede_codice, a.origine, a.confermato) for a in proposte], [("1RAV", "proposta", False)])
            self.assertIn("stessa via", proposte[0].motivo)
        self.assertTrue(lavori.controlla(ADESSO + timedelta(minutes=2)))
        await lavori._task
        await lavori.ferma()

    async def test_spento(self):
        lavori = W.LavoriSiseps(self.sessioni, impostazioni_prova(siseps_giorni=0))
        self.assertFalse(lavori.controlla(datetime(2026, 12, 19, 3)))
        await lavori.ferma()
        self.assertEqual(self.giri, 0)


if __name__ == "__main__":
    unittest.main()
