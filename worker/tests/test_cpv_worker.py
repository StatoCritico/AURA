"""Vocabolario CPV nel worker (worker/src/cpv.py): con la tabella vuota carica il seme, esegue «Controlla
ora» (repository di AURA finto: prima nessuna novità, poi un seme più nuovo), il controllo periodico si
spegne con CPV_AGGIORNA_GIORNI=0.
    cd worker/tests && python test_cpv_worker.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

import httpx  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import common.cpv.modelli  # noqa: E402,F401
from common.cpv import aggiornamento as AG  # noqa: E402
from common.cpv import vocabolario as V  # noqa: E402
from common.cpv.modelli import AggiornamentoCpv, CodiceCpv  # noqa: E402
from common.models import Base  # noqa: E402
from cpv import LavoriCpv  # noqa: E402


class CpvWorker(unittest.TestCase):
    def test_seme_aggiorna_ora_e_pianificazione(self):
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        self.addCleanup(V.imposta, None)
        seme = V.leggi_seme()
        manifesto = V.leggi_manifesto()
        nuovo = tempfile.TemporaryDirectory()
        self.addCleanup(nuovo.cleanup)
        righe = [(c, k, f"it {d}") for c, k, d in seme]
        m_nuovo = AG.scrivi_seme(righe, Path(nuovo.name), "2008 (2027-01-10)", date(2027, 1, 10))
        servito = {"versione.json": manifesto}

        def repository(req: httpx.Request) -> httpx.Response:
            nome = req.url.path.rsplit("/", 1)[-1]
            if nome == "versione.json":
                return httpx.Response(200, json=servito["versione.json"])
            return httpx.Response(200, content=(Path(nuovo.name) / nome).read_bytes())

        vero_client = httpx.AsyncClient

        def client_finto(*a, **k):
            k.pop("transport", None)
            return vero_client(*a, transport=httpx.MockTransport(repository), **k)

        async def prova():
            motore = create_async_engine(f"sqlite+aiosqlite:///{cartella.name}/w.db")
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            sm = async_sessionmaker(motore, expire_on_commit=False)
            lavori = LavoriCpv(sm)
            with mock.patch.dict(os.environ, {"CPV_AGGIORNA_GIORNI": "0"}):
                self.assertTrue(await lavori.controlla())  # tabella vuota: il seme
                await lavori._task
                async with sm() as s:
                    self.assertEqual(await s.scalar(select(func.count()).select_from(CodiceCpv)), 9454)
                self.assertFalse(await lavori.controlla())  # niente da fare: periodico spento
                for atteso in ("Nessuna versione nuova", None):
                    if atteso is None:
                        servito["versione.json"] = m_nuovo  # pubblicato un seme più nuovo
                    async with sm() as s:  # «Controlla ora» dall'API
                        await AG.richiedi(s, "repository", "admin")
                        await s.commit()
                    with mock.patch("httpx.AsyncClient", client_finto):
                        self.assertTrue(await lavori.controlla())
                        await lavori._task
                    async with sm() as s:
                        ultimo = await s.scalar(select(AggiornamentoCpv).order_by(AggiornamentoCpv.id.desc()).limit(1))
                        self.assertEqual((ultimo.fonte, ultimo.stato), ("repository", "fatto"))
                        r = await s.get(CodiceCpv, "45331000")
                        if atteso:
                            self.assertIn(atteso, ultimo.messaggio)
                            self.assertEqual(ultimo.versione, manifesto["versione"])
                            self.assertNotEqual(r.descrizione_it[:3], "it ")
                        else:
                            self.assertEqual((ultimo.versione, ultimo.sha256, ultimo.modificati),
                                             ("2008 (2027-01-10)", m_nuovo["sha256"], 9454))  # fmt: skip
                            self.assertEqual(r.descrizione_it[:3], "it ")
                self.assertFalse(await lavori.controlla())
            await lavori.ferma()
            await motore.dispose()

        asyncio.run(prova())


if __name__ == "__main__":
    unittest.main()
