"""Registro dell'IA nel worker (S2): pulizia giornaliera (184 giorni = sei mesi predefiniti, 0 = mai, una volta
al giorno, registrata nel registro stesso) e contesto dei lavori (ente, utente che ha chiesto il
lavoro, lavoro collegato) nelle righe delle richieste al modello.

    cd worker/tests && python test_registro_ia_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from common import riservatezza as R  # noqa: E402
from common import llm as _llm  # noqa: E402
from common.llm import LlmClient  # noqa: E402
from common.models import AssistenteLavoro, Base, Ente, RegistroIa, RegistroIaEnte, User  # noqa: E402
from common.riservatezza import uscite  # noqa: E402
from worker import Worker  # noqa: E402


class ModelloFinto(LlmClient):
    provider = "openai_compatibile"

    def __init__(self):
        super().__init__("interno-prova")

    async def _completa(self, sistema, messaggi, *, formato, redazione, assistente=False):
        return "Riassunto"


class RegistroIaWorker(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/prova.db", poolclass=NullPool)
        self.sessioni = async_sessionmaker(self.motore, expire_on_commit=False)
        self.adesso = datetime(2026, 12, 11, 4, 0, 0)

        async def prepara():
            async with self.motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with self.sessioni() as db:
                db.add_all([Ente(id="e1", codice="uno", nome="Uno"), Ente(id="e2", codice="due", nome="Due")])
                db.add(User(id="u1", ente_id="e1", username="tecnico.uno", origine="LOCALE"))
                db.add(RegistroIaEnte(ente_id="e2", conservazione_giorni=0))
                for ente in ("e1", "e2"):
                    for giorni in (10, 95, 200):  # 95: dentro i sei mesi, 200: oltre
                        db.add(RegistroIa(ente_id=ente, funzione="assistente", esito="riuscito",
                                          creato_il=self.adesso - timedelta(days=giorni)))  # fmt: skip
                db.add(AssistenteLavoro(id="l1", ente_id="e1", utente_id="u1", tipo="RIASSUNTO", richiesta={}))
                await db.commit()

        asyncio.run(prepara())
        uscite.reimposta_configurazione()
        R.configura(self.sessioni, lavoro=True)
        self.worker = Worker.__new__(Worker)  # solo ciò che serve qui: il database
        self.worker.sessionmaker = self.sessioni

    def tearDown(self):
        uscite.reimposta_configurazione()
        asyncio.run(self.motore.dispose())
        self.cartella.cleanup()

    def _righe(self):
        async def leggi():
            async with self.sessioni() as db:
                return list((await db.scalars(select(RegistroIa).order_by(RegistroIa.id))).all())

        return asyncio.run(leggi())

    def test_pulizia_giornaliera(self):
        esiti = asyncio.run(self.worker.pulisci_registro_ia(self.adesso))
        self.assertEqual((esiti["e1"], esiti["e2"]), (1, 0))  # e2: 0 giorni = non si cancella mai
        rimaste = [(r.ente_id, (self.adesso - r.creato_il).days) for r in self._righe() if r.funzione == "assistente"]
        self.assertEqual(sorted(rimaste), [("e1", 10), ("e1", 95), ("e2", 10), ("e2", 95), ("e2", 200)])
        pulizie = {r.ente_id: r.segnalazioni["cancellate"] for r in self._righe() if r.funzione == "pulizia"}
        self.assertEqual(pulizie, {"e1": 1, "e2": 0})
        # una volta al giorno: un'ora dopo non si ripete, il giorno dopo sì
        self.assertIsNone(asyncio.run(self.worker.pulisci_registro_ia(self.adesso + timedelta(hours=1))))
        self.assertIsNotNone(asyncio.run(self.worker.pulisci_registro_ia(self.adesso + timedelta(days=1, minutes=1))))
        self.assertEqual(sum(r.funzione == "pulizia" for r in self._righe()), 4)

    def test_contesto_del_lavoro(self):
        async def lavoro():
            with await self.worker._contesto(AssistenteLavoro, "l1", "assistente"):
                await ModelloFinto().elabora(_llm.testo_prompt("azioni_sistema"), _llm.testo_prompt(
                    "azione_riassunto", documento="d.pdf", contenuto="Testo del documento", istruzioni=""))

        asyncio.run(lavoro())
        (r,) = self._righe()[-1:]
        self.assertEqual((r.ente_id, r.utente, r.funzione, r.compito, r.oggetto, r.oggetto_id, r.destinazione),
                         ("e1", "tecnico.uno", "azione", "azione_riassunto", "lavoro_assistente", "l1", "interno"))


if __name__ == "__main__":
    unittest.main()
