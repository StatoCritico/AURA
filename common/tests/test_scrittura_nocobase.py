"""Scrittura sulle tabelle create da NocoBase: colonne di sistema con la data NOT NULL senza valore
predefinito (8/12: «Field 'created_at' doesn't have a default value» importando i RUP)."""

import asyncio
import unittest

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common.nocobase import scrittura
from common.nocobase.modelli import Rup


class ColonneDataNocobase(unittest.TestCase):
    def setUp(self):
        # le colonne lette sono in una copia indicizzata dall'id del motore: un motore in memoria nuovo può
        # riprendere l'id di quello di un test precedente (con altre colonne), quindi si parte da vuoto
        from common.nocobase import db

        db._CACHE.clear()

    def _prova(self, ddl: str, attese: tuple[str, ...]):
        async def corpo():
            motore = create_async_engine("sqlite+aiosqlite:///:memory:")
            async with motore.begin() as c:
                await c.execute(text(ddl))
            async with AsyncSession(motore) as s:
                rid = await scrittura.inserisci(s, Rup, "mario", {"nome": "Rossi Mario", "email": "m@esempio.it", "attivo": True})
                await s.commit()
                riga = (await s.execute(text(f"SELECT {', '.join(attese)} FROM rup WHERE id = :i"), {"i": rid})).one()
                self.assertTrue(all(v is not None for v in riga), riga)
                prima = riga[-1]
                await s.execute(text("UPDATE rup SET " + ", ".join(f"{c} = '2000-01-01 00:00:00'" for c in attese)))
                self.assertTrue(await scrittura.aggiorna_campi(s, Rup, rid, "mario", {"attivo": False}))
                await s.commit()
                dopo = (await s.execute(text(f"SELECT {', '.join(attese)} FROM rup WHERE id = :i"), {"i": rid})).one()
                self.assertTrue(str(dopo[0]).startswith("2000-01-01"), "la data di creazione non cambia")
                self.assertFalse(str(dopo[-1]).startswith("2000-01-01"), "la data di modifica si aggiorna")
                self.assertIsNotNone(prima)
            await motore.dispose()

        asyncio.run(corpo())

    def test_created_at_updated_at_not_null(self):
        self._prova("CREATE TABLE rup (id INTEGER PRIMARY KEY AUTOINCREMENT, nome VARCHAR(255), email VARCHAR(255), "
                    "attivo BOOLEAN, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)", ("created_at", "updated_at"))

    def test_createdAt_updatedAt(self):
        self._prova('CREATE TABLE rup (id INTEGER PRIMARY KEY AUTOINCREMENT, nome VARCHAR(255), email VARCHAR(255), '
                    'attivo BOOLEAN, "createdAt" DATETIME NOT NULL, "updatedAt" DATETIME NOT NULL)', ("createdAt", "updatedAt"))

    def test_senza_colonne_di_sistema(self):
        async def corpo():
            motore = create_async_engine("sqlite+aiosqlite:///:memory:")
            async with motore.begin() as c:
                await c.execute(text("CREATE TABLE rup (id INTEGER PRIMARY KEY AUTOINCREMENT, nome VARCHAR(255), "
                                     "email VARCHAR(255), attivo BOOLEAN)"))
            async with AsyncSession(motore) as s:
                self.assertEqual(await scrittura.inserisci(s, Rup, None, {"nome": "X", "attivo": True}), 1)
            await motore.dispose()

        asyncio.run(corpo())


if __name__ == "__main__":
    unittest.main()
