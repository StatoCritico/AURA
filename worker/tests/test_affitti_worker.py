"""Affitti nel worker: il lunedì dalle 7 un'e-mail con le scadenze, solo ai destinatari scelti o al gruppo Patrimonio;
l'indice FOI letto dall'ISTAT.
    cd worker/tests && python test_affitti_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import common.patrimonio.modelli  # noqa: E402, F401
from affitti import LavoriAffitti  # noqa: E402
from common import destinatari_email as DE  # noqa: E402
from common.affitti import foi as FOI  # noqa: E402
from common.affitti.impostazioni import impostazioni  # noqa: E402
from common.affitti.modelli import IndiceFoi as IndiceFoi_  # noqa: E402
from common.affitti.modelli import LocazioneAttiva  # noqa: E402
from common.models import Base, Ente, NotificaEmail, User  # noqa: E402
from common.nocobase import prova  # noqa: E402

LUNEDI = datetime(2031, 12, 1, 8, 0)


class EmailScadenze(unittest.TestCase):
    def test_solo_ai_destinatari_scelti(self):
        async def principale():
            cartella = tempfile.TemporaryDirectory()
            motore = create_async_engine(f"sqlite+aiosqlite:///{cartella.name}/w.db")
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            fabbrica = async_sessionmaker(motore, expire_on_commit=False)
            async with fabbrica() as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[],
                            smtp_json={"host": "smtp.example.it", "porta": 587, "mittente": "aura@example.it"})  # fmt: skip
                db.add(ente)
                await db.flush()
                u = User(ente_id=ente.id, username="p1", email="p1@example.it", origine="LOCALE", ruoli=[])
                db.add_all([u, LocazioneAttiva(sede_id=9, controparte="Bar Prova", data_decorrenza=date(2026, 1, 1), data_scadenza=date(2031, 12, 31))])
                await db.commit()
            lavori = LavoriAffitti(fabbrica, SimpleNamespace(nocobase_ente="ausl"))
            self.assertEqual(await lavori.controlla(LUNEDI), 0)  # nessun destinatario
            async with fabbrica() as db:
                await DE.imposta(db, ente.id, "scadenze_affitti", [u.id])
                await db.commit()
            lavori = LavoriAffitti(fabbrica, SimpleNamespace(nocobase_ente="ausl"))
            self.assertEqual(await lavori.controlla(LUNEDI.replace(day=2)), 0)
            self.assertEqual(await lavori.controlla(LUNEDI), 1)
            self.assertEqual(await lavori.controlla(LUNEDI.replace(hour=9)), 0)
            async with fabbrica() as db:
                (e,) = (await db.scalars(select(NotificaEmail))).all()
                self.assertIn("31/12/2031 (tra 30 giorni): Fine del contratto – Bar Prova", e.testo)
            await motore.dispose()
            cartella.cleanup()

        asyncio.run(principale())


class IndiceFoi(unittest.TestCase):
    def test_giro(self):
        async def principale():
            cartella = tempfile.TemporaryDirectory()
            motore = create_async_engine(f"sqlite+aiosqlite:///{cartella.name}/w.db")
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            fabbrica = async_sessionmaker(motore, expire_on_commit=False)
            async with fabbrica() as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[])
                db.add_all([ente, IndiceFoi_(anno=2031, mese=9, variazione=2)])
                await db.commit()
            lavori = LavoriAffitti(fabbrica, SimpleNamespace(nocobase_ente="ausl", chiave_cifratura=""))

            async def stato():
                async with fabbrica() as db:
                    i = await impostazioni(db, ente.id)
                    return i.foi_esito, i.foi_messaggio, i.foi_richiesto

            self.assertEqual(await lavori.aggiorna_foi(LUNEDI), "ERRORE")  # manca ottobre, ma il server MCP non c'è
            self.assertIn("non è attivo", (await stato())[1])
            self.assertIsNone(await lavori.aggiorna_foi(LUNEDI.replace(hour=13)))  # riprova dopo sei ore
            with mock.patch.object(FOI, "scarica", mock.AsyncMock(return_value={(2031, 9): Decimal("2.1"), (2031, 10): Decimal("2.5")})):
                self.assertEqual(await lavori.aggiorna_foi(LUNEDI.replace(hour=14)), "OK")
                esito, messaggio, _ = await stato()
                self.assertIn("Aggiunti: 10/2031", messaggio)
                self.assertIn("09/2031: in AURA 2%, ISTAT 2,1%", messaggio)
                self.assertIsNone(await lavori.aggiorna_foi(LUNEDI.replace(day=5)))  # il mese atteso c'è
                async with fabbrica() as db:
                    (await impostazioni(db, ente.id)).foi_richiesto = LUNEDI
                    await db.commit()
                self.assertEqual(await lavori.aggiorna_foi(LUNEDI.replace(day=5, hour=3)), "OK")  # chiesto dal pulsante
                self.assertEqual((await stato())[1:], ((await stato())[1], None))
            async with fabbrica() as db:
                self.assertEqual(sorted((await FOI.presenti(db)).items()), [((2031, 9), Decimal("2.000")), ((2031, 10), Decimal("2.500"))])
            await motore.dispose()
            cartella.cleanup()

        asyncio.run(principale())


if __name__ == "__main__":
    unittest.main()
