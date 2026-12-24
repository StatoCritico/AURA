"""Giro periodico del gestionale contabile (worker/src/contabilita.py): quando parte, che cosa scrive, contro il servizio SIMULATO.
    cd worker/tests && python test_contabilita_worker.py
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

import httpx  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import contabilita as WC  # noqa: E402
from common.contabilita.gestionale import wsdl as W  # noqa: E402
from common.contabilita.gestionale.modelli import CollegamentoContabile, Sincronizzazione  # noqa: E402
from common.contabilita.modelli import Fattura  # noqa: E402
from common.models import Base, Ente  # noqa: E402
from common.nocobase import prova  # noqa: E402
from common.nocobase.db import azzera_cache  # noqa: E402
from common.nocobase.modelli import Contratto  # noqa: E402
from common.tests import contabilita_gestionale_finto as F  # noqa: E402

CIG = "A00000000A"
ORA = datetime(2026, 12, 20, 6, 0)


class Giro(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        azzera_cache()
        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/prova.db")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(self.motore)
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.S() as db:
            ente = Ente(codice="prova", nome="Ente di prova", dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            (await db.scalars(select(Contratto).order_by(Contratto.id).limit(1))).one().cig = CIG
            db.add(CollegamentoContabile(ente_id=ente.id, tipo="soap", autenticazione="nessuna", endpoint=F.BASE + "/ws", attivo=True, intervallo_ore=24, ora=5,
                                         mappatura=F.MAPPATURA, struttura=await W.leggi(file={"finto.wsdl": F.WSDL, "ws": F.XSD_TIPI})))  # fmt: skip
            await db.commit()
        self.g = F.Gestionale([("D1", "1", "05/11/2026", CIG, "1.220,00", "R")], {"D1": F.fattura_xml("1", "2026-11-05", "1000.00", CIG)})
        self.lavori = self._lavori()

    def _lavori(self, **altri):
        imp = SimpleNamespace(**{"chiave_cifratura": "x", "upload_max_mb": 5, "archivio_dir": self.cartella.name, "nocobase_ente": "", "contabilita_giro": True, **altri})
        return WC.LavoriContabilita(self.S, imp, http=self.g.http())

    async def asyncTearDown(self):
        await self.motore.dispose()

    async def giro(self, adesso, lavori=None):
        lavori = lavori or self.lavori
        avviato = lavori.controlla(adesso)
        if lavori._task:
            await lavori._task
        return avviato

    async def tutti(self, modello):
        async with self.S() as db:
            return list((await db.scalars(select(modello))).all())

    async def imposta(self, **valori):
        async with self.S() as db:
            c = (await db.scalars(select(CollegamentoContabile))).one()
            for k, v in valori.items():
                setattr(c, k, v)
            await db.commit()

    async def test_segnala_poi_registra(self):
        await self.giro(ORA.replace(hour=4))  # prima dell'ora scelta
        self.assertEqual(await self.tutti(Sincronizzazione), [])
        self.assertTrue(await self.giro(ORA))
        [r] = await self.tutti(Sincronizzazione)
        self.assertEqual((r.origine, r.esito, r.conteggi["trovate"], r.utente), ("periodica", "OK", {"nuova": 1}, None))
        self.assertEqual(await self.tutti(Fattura), [])  # senza «Registra da solo» segnala soltanto
        self.assertIn("da confermare", (await self.tutti(CollegamentoContabile))[0].ultimo_messaggio)
        await self.giro(ORA + timedelta(hours=2))  # non è ancora ora
        self.assertEqual(len(await self.tutti(Sincronizzazione)), 1)
        await self.imposta(automatico=True)
        await self.giro(ORA + timedelta(hours=24))
        self.assertEqual([f.numero for f in await self.tutti(Fattura)], ["1"])

    async def test_errore_non_si_ripete_ogni_minuto(self):
        self.g.guasto = httpx.Response(503, text="x")
        await self.giro(ORA)
        await self.giro(ORA + timedelta(minutes=2))
        [r] = await self.tutti(Sincronizzazione)
        self.assertEqual(r.esito, "ERRORE")
        self.assertIn("503", r.errori[0])

    async def test_spento(self):
        for lavori in (self._lavori(contabilita_giro=False), self._lavori(nocobase_ente="altro")):
            await self.giro(ORA, lavori)
        await self.imposta(attivo=False)
        await self.giro(ORA)
        await self.imposta(attivo=True, intervallo_ore=None)
        await self.giro(ORA + timedelta(minutes=5))
        self.assertEqual((await self.tutti(Sincronizzazione), self.g.richieste), ([], []))


if __name__ == "__main__":
    unittest.main()
