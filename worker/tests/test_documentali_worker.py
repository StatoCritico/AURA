"""Lavori documentali nella coda «assistente»: un passo per messaggio, il resto torna in coda; la manutenzione ripubblica quelli fermi.
    cd worker/tests && python test_documentali_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

import documentali  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402
from worker import Worker  # noqa: E402

from common import coda, letture  # noqa: E402
from common.models import Base, Ente, User  # noqa: E402
from common.tabelle_estrazione.modelli import Tabella  # noqa: E402

MESSAGGIO = {"documentale": "tabelle", "id": "t"}


class CodaFinta:
    def __init__(self):
        self.messaggi = []

    async def pubblica(self, nome, dati):
        self.messaggi.append((nome, dati))


class Documentali(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.w = Worker.__new__(Worker)
        self.w.coda, self.w.heartbeat, self.w._ritardati = CodaFinta(), None, set()
        self.w._in_lavorazione_assistente = asyncio.Lock()
        self.w.documentali = documentali.LavoriDocumentali(None, None, None, None, None, None)

    async def _passo(self, esito):
        async def passo(contesto, ident):
            self.assertEqual(ident, "t")
            return esito

        with mock.patch.dict(documentali.PASSI, tabelle=passo):
            await self.w.gestisci_assistente(MESSAGGIO)

    async def test_un_passo_per_messaggio(self):
        await self._passo(0)
        self.assertEqual(self.w.coda.messaggi, [(coda.ASSISTENTE, MESSAGGIO)])  # in fondo alla coda, dietro alle domande degli utenti
        await self._passo(None)
        self.assertEqual(len(self.w.coda.messaggi), 1)  # finito
        with mock.patch("worker.asyncio.sleep") as attesa:
            await self._passo(60)
            await asyncio.gather(*self.w._ritardati)
        attesa.assert_any_await(60)
        self.assertEqual(len(self.w.coda.messaggi), 2)

    async def test_lavori_fermi(self):
        motore = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        async with motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        sessioni = async_sessionmaker(motore, expire_on_commit=False)
        self.w.documentali.contesto.sessionmaker = sessioni
        async with sessioni() as db:
            ente = Ente(codice="e", nome="Ente", dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            u = User(ente_id=ente.id, username="u", origine="LOCALE", ruoli=[])
            db.add(u)
            await db.flush()
            for ident, stato, minuti in (("ferma", "in_coda", 30), ("viva", "in_coda", 1), ("finita", "completata", 30)):
                db.add(Tabella(id=ident, ente_id=ente.id, utente_id=u.id, titolo="T", colonne=[], stato=stato, toccata_il=letture.ora() - timedelta(minutes=minuti)))
            await db.commit()
        self.assertEqual(await self.w.documentali.fermi(timedelta(minutes=10)), [{"documentale": "tabelle", "id": "ferma"}])
        await motore.dispose()


if __name__ == "__main__":
    unittest.main()
