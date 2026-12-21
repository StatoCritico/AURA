"""Prev. incendi nel worker (worker/src/prevenzione_incendi.py): il lunedì dalle 7 un'e-mail con i rinnovi
antincendio in scadenza ai destinatari «Scadenze antincendio» (senza scelte: il gruppo Tecnici), una volta sola;
niente gli altri giorni o senza scadenze.
    cd worker/tests && python test_prevenzione_incendi_worker.py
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
from prevenzione_incendi import LavoriPrevenzioneIncendi  # noqa: E402
from prevenzione_incendi import testo_email as componi_email  # noqa: E402

LUNEDI = datetime(2031, 12, 1, 8, 0)  # lunedì


class EmailScadenze(unittest.TestCase):
    def test_testo(self):
        righe = [{"prossimo_rinnovo": "2031-11-20", "giorni": -11, "sede": "1ABC – Ospedale", "codice": "68.3.B",
                  "num_pos": "123", "descrizione": None},
                 {"prossimo_rinnovo": "2032-02-01", "giorni": 62, "sede": "1ABC – Ospedale", "codice": "74.1.A",
                  "num_pos": None, "descrizione": "Centrale termica"}]  # fmt: skip
        oggetto, testo = componi_email(righe, 180, "https://aura.example.it")
        self.assertIn("1 scaduti, 1 entro 180 giorni", oggetto)
        self.assertIn("20/11/2031 (SCADUTO da 11 giorni): 1ABC – Ospedale – attività 68.3.B, pos. VVF 123", testo)
        self.assertIn("01/02/2032 (tra 62 giorni)", testo)
        self.assertIn("https://aura.example.it/#prevenzione_incendi", testo)

    def test_lunedi_una_volta(self):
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
                gruppi = await G.assicura_gruppi(db, ente.id)
                db.add(User(ente_id=ente.id, username="t1", email="t1@example.it", origine="LOCALE", ruoli=[],
                            gruppo_id=gruppi["TECNICI"].id))  # fmt: skip
                from common.nocobase.modelli import Sede
                from common.prevenzione_incendi.modelli import AttivitaPI, SedeAttivitaPI

                sede = (await db.scalars(select(Sede).limit(1))).first()
                a = AttivitaPI(codice="68.3.B", numero=68, sottoclasse=3, categoria="B", descrizione="Sanità", rinnovo_anni=5)
                db.add(a)
                await db.flush()
                db.add(SedeAttivitaPI(sede_id=sede.id, attivita_id=a.id, numero=68, stato="attiva",
                                      prossimo_rinnovo=date(2032, 3, 1)))  # fmt: skip
                await db.commit()
            lavori = LavoriPrevenzioneIncendi(fabbrica, SimpleNamespace(nocobase_ente="ausl"))
            self.assertEqual(await lavori.controlla(datetime(2031, 12, 2, 8, 0)), 0)  # martedì
            self.assertEqual(await lavori.controlla(datetime(2031, 12, 1, 6, 0)), 0)  # lunedì prima delle 7
            self.assertEqual(await lavori.controlla(LUNEDI), 1)
            self.assertEqual(await lavori.controlla(LUNEDI.replace(hour=9)), 0)  # già fatto oggi
            async with fabbrica() as db:
                email = (await db.scalars(select(NotificaEmail))).all()
                self.assertEqual([e.destinatario for e in email], ["t1@example.it"])
                self.assertIn("68.3.B", email[0].testo)
            # più di 180 giorni prima: niente
            lavori2 = LavoriPrevenzioneIncendi(fabbrica, SimpleNamespace(nocobase_ente="ausl"))
            self.assertEqual(await lavori2.controlla(datetime(2031, 6, 2, 8, 0)), 0)
            await motore.dispose()
            cartella.cleanup()

        asyncio.run(principale())


if __name__ == "__main__":
    unittest.main()
