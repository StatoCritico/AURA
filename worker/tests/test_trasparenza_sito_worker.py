"""Trasparenza → Obblighi nel worker (worker/src/trasparenza_sito.py): giro notturno e controlli chiesti, e-mail del lunedì.
    cd worker/tests && python test_trasparenza_sito_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from common import gruppi as G  # noqa: E402
from common.models import Base, Ente, NotificaEmail, User  # noqa: E402
from common.nocobase import prova  # noqa: E402
from common.trasparenza_sito import lettura as L  # noqa: E402
from common.trasparenza_sito.modelli import Obbligo  # noqa: E402
from trasparenza_sito import LavoriTrasparenzaSito  # noqa: E402


class LavoriSito(unittest.TestCase):
    def test_giro_ed_email(self):
        async def principale():
            cartella = tempfile.TemporaryDirectory()
            motore = create_async_engine(f"sqlite+aiosqlite:///{cartella.name}/w.db")
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            S = async_sessionmaker(motore, expire_on_commit=False)
            async with S() as db:
                ente = Ente(codice="ausl", nome="Ente", dati_json={}, moduli_json=[],
                            smtp_json={"host": "smtp.example.it", "porta": 587, "mittente": "aura@example.it"})  # fmt: skip
                db.add(ente)
                await db.flush()
                gruppi = await G.assicura_gruppi(db, ente.id)
                db.add(User(ente_id=ente.id, username="a1", email="a1@example.it", origine="LOCALE", ruoli=[], gruppo_id=gruppi["AMMINISTRATIVI"].id))
                db.add(Obbligo(ente_id=ente.id, codice="cup", titolo="Progetti CUP", frequenza="annuale", url="https://s.it/cup",
                               responsabile_email="resp@example.it"))  # fmt: skip
                db.add(Obbligo(ente_id=ente.id, codice="aff", titolo="Affidamenti", tabella="affidamenti", url="https://s.it/aff"))
                db.add(Obbligo(ente_id=ente.id, codice="no", titolo="Senza indirizzo"))
                await db.commit()
            letti = []

            async def lettore(url, filtro):
                letti.append(url)
                if "cup" in url:
                    return L.Lettura("portale", [L.Riga("1", "Elenco")], 1, date(2026, 1, 8), "Elenco")
                return L.Lettura("tabella", [L.Riga("1", "x", date(2027, 1, 1), "B000001000")], 1, date(2027, 1, 1), "x")

            lavori = LavoriTrasparenzaSito(S, SimpleNamespace(nocobase_ente="ausl"), lettore=lettore)
            domenica, lunedi = datetime(2027, 1, 31, 10), datetime(2027, 2, 1, 8)
            self.assertIsNone(lavori.soglia(datetime(2027, 1, 31, 3)))
            await lavori.manutenzione(domenica)
            await lavori._task
            self.assertEqual(sorted(letti), ["https://s.it/aff", "https://s.it/cup"])
            self.assertEqual(await lavori.avvisa(domenica), 0)
            self.assertEqual(await lavori.avvisa(lunedi.replace(hour=6)), 0)
            self.assertEqual(await lavori.avvisa(lunedi), 2)  # amministrativi e responsabile dell'obbligo
            self.assertEqual(await lavori.avvisa(lunedi.replace(hour=9)), 0)
            async with S() as db:
                email = {e.destinatario: e.testo for e in (await db.scalars(select(NotificaEmail))).all()}
                self.assertIn("Progetti CUP: SCADUTO da 2 giorni", email["a1@example.it"])
                self.assertIn("non risultano pubblicati", email["a1@example.it"])
                self.assertNotIn("non risultano pubblicati", email["resp@example.it"])
                # dopo un riavvio nello stesso giorno non si ripete
                for e in (await db.scalars(select(NotificaEmail))).all():
                    e.created_at = lunedi
                await db.commit()
            altro = LavoriTrasparenzaSito(S, SimpleNamespace(nocobase_ente="ausl"), lettore=lettore)
            self.assertEqual(await altro.avvisa(lunedi.replace(hour=11)), 0)
            await motore.dispose()
            cartella.cleanup()

        asyncio.run(principale())


if __name__ == "__main__":
    unittest.main()
