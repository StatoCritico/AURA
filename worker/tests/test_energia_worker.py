"""Convenzioni di fornitura finite che diventano «scaduta» da sole (30/12/2026).
    cd worker/tests && python test_energia_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from common.dati_ente import prova  # noqa: E402
from common.energia.forniture import Convenzione, prepara  # noqa: E402
from energia import LavoriEnergia  # noqa: E402

OGGI = date(2031, 12, 1)


class Convenzioni(unittest.TestCase):
    def test_scadono_con_la_data(self):
        async def principale():
            with tempfile.TemporaryDirectory() as cartella:
                motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/w.db")
                lavori = LavoriEnergia(async_sessionmaker(motore, expire_on_commit=False))
                self.assertEqual(await lavori.controlla(OGGI - timedelta(days=9)), 0)  # senza le tabelle
                await prova.prepara(motore)
                async with lavori.sessionmaker() as s:
                    for nome, stato, fine in (("finita", "attiva", OGGI - timedelta(days=1)), ("ultimo giorno", "attiva", OGGI), ("aperta", "attiva", None),
                                              ("mai partita", "in adesione", OGGI - timedelta(days=9)), ("chiusa", "chiusa", OGGI - timedelta(days=9))):
                        s.add(Convenzione(nome=nome, vettore="Energia elettrica", stato=stato, data_fine=fine))
                    await s.commit()
                self.assertEqual([await lavori.controlla(OGGI), await lavori.controlla(OGGI)], [2, 0])
                async with lavori.sessionmaker() as s:
                    stati = dict((await s.execute(select(Convenzione.nome, Convenzione.stato))).all())
                    self.assertEqual(stati, {"finita": "scaduta", "ultimo giorno": "attiva", "aperta": "attiva", "mai partita": "scaduta", "chiusa": "chiusa"})
                    # anche salvando a mano una convenzione già finita
                    v = await prepara(s, "energia_convenzioni", {"stato": "attiva", "data_fine": date.today() - timedelta(days=1)})
                    self.assertEqual(v["stato"], "scaduta")
                self.assertEqual(await lavori.controlla(OGGI + timedelta(days=1)), 1)
                await motore.dispose()

        asyncio.run(principale())


if __name__ == "__main__":
    unittest.main()
