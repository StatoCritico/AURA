"""Controllo del modello di IA interno (worker/src/modello_ia.py)."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from common import gruppi as G  # noqa: E402
from common.models import Base, Ente, NotificaEmail, User  # noqa: E402
from modello_ia import ControlloModello, client_interno  # noqa: E402


class Finto:
    modello, provider = "modello-interno", "openai_compatibile"

    def __init__(self, provider="openai_compatibile"):
        self.provider, self.fermo, self.chiamate = provider, False, 0

    async def _completa(self, *_a, **_k):
        self.chiamate += 1
        if self.fermo:
            raise RuntimeError("connessione rifiutata http://utente:segreta@srv:8001/v1?key=abc")
        return "OK"


class Modello(unittest.TestCase):
    def test_solo_interno_e_configurato(self):
        si, no = SimpleNamespace(llm_base_url="http://srv/v1", llm_model=None), SimpleNamespace(llm_base_url="", llm_model=None)
        interno = Finto()
        self.assertIs(client_interno(interno, si), interno)
        self.assertIsNone(client_interno(interno, no))
        self.assertIsNone(client_interno(None, si))
        for p in ("openai", "gemini", "anthropic"):
            self.assertIsNone(client_interno(Finto(p), si))
        self.assertIs(client_interno(SimpleNamespace(interno=interno, esterno=Finto("openai")), si), interno)
        self.assertIsNone(client_interno(SimpleNamespace(interno=None, esterno=Finto("openai")), si))

    def test_avviso_ripetizione_e_ritorno(self):
        async def principale():
            with tempfile.TemporaryDirectory() as cartella:
                motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/w.db")
                async with motore.begin() as c:
                    await c.run_sync(Base.metadata.create_all)
                S = async_sessionmaker(motore, expire_on_commit=False)
                async with S() as db:
                    ente = Ente(codice="e", nome="Ente", dati_json={}, moduli_json=[],
                                smtp_json={"host": "smtp.example.it", "porta": 587, "mittente": "aura@example.it"})  # fmt: skip
                    db.add(ente)
                    await db.flush()
                    gruppi = await G.assicura_gruppi(db, ente.id)
                    for nome, g in (("admin", G.ADMIN), ("altro", "AMMINISTRATIVI")):
                        db.add(User(ente_id=ente.id, username=nome, email=f"{nome}@example.it", origine="LOCALE", ruoli=[],
                                    gruppo_id=gruppi[g].id))  # fmt: skip
                    await db.commit()
                imp = SimpleNamespace(llm_base_url="http://srv/v1", llm_model="m", archivio_dir=cartella)
                llm, t0 = Finto(), datetime(2026, 12, 21, 8, 44)
                c = ControlloModello(S, llm, imp)

                async def a(minuti, controllo=None):
                    return await (controllo or c).controlla(t0 + timedelta(minutes=minuti))

                self.assertEqual(await a(-5), 0)
                llm.fermo = True
                for m in range(0, 61, 5):  # fino a 60 minuti compresi: niente
                    self.assertEqual(await a(m), 0)
                # il worker riparte: il tempo non si azzera e l'avviso parte una volta sola
                c2 = ControlloModello(S, llm, imp)
                self.assertEqual(await a(65, c2), 1)
                self.assertEqual(await a(70, ControlloModello(S, llm, imp)), 0)
                self.assertEqual(await a(65 + 1435, c2), 0)
                self.assertEqual(await a(65 + 1440, c2), 1)
                llm.fermo = False
                self.assertEqual(await a(1600, c2), 1)
                self.assertEqual(await a(1605, c2), 0)
                async with S() as db:
                    email = (await db.scalars(select(NotificaEmail))).all()
                self.assertEqual({e.destinatario for e in email}, {"admin@example.it"})
                primo = next(e for e in email if "1 ora e 5 minuti" in e.testo)
                self.assertIn("08:44 del 21/12/2026", primo.testo)
                self.assertNotIn("segreta", primo.testo)
                self.assertNotIn("abc", primo.testo)
                self.assertTrue(any("di nuovo" in e.oggetto for e in email))

                # un guasto breve non manda nulla; dopo una lunga pausa del worker il tempo riparte
                llm.fermo = True
                self.assertEqual(await a(3000, c2), 0)
                self.assertEqual(await a(3100, c2), 0)
                llm.fermo = False
                self.assertEqual(await a(3105, c2), 0)
                await motore.dispose()

        asyncio.run(principale())

    def test_manutenzione_ogni_cinque_minuti(self):
        async def principale():
            llm = Finto()
            c = ControlloModello(None, llm, SimpleNamespace(llm_base_url="http://srv/v1", llm_model="m", archivio_dir=None))
            t = datetime(2026, 12, 22, 10)
            for m in range(0, 11):
                c.manutenzione(t + timedelta(minutes=m))
                await asyncio.sleep(0)
                await asyncio.gather(c._task)
            self.assertEqual(llm.chiamate, 3)
            await c.ferma()

        asyncio.run(principale())


if __name__ == "__main__":
    unittest.main()
