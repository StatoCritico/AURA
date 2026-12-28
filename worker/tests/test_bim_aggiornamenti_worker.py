"""Versioni della libreria BIM nel worker (worker/src/bim_aggiornamenti.py): controllo notturno; il lunedì dalle 7 una sola
e-mail, solo con una versione nuova, anche dopo un riavvio; niente se il registro o il servizio non rispondono.
    cd worker/tests && python test_bim_aggiornamenti_worker.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from bim_aggiornamenti import LavoriAggiornamentiBim, testo_email as componi_email  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.bim import aggiornamenti as A  # noqa: E402
from common.models import Base, Ente, NotificaEmail, User  # noqa: E402
from common.tests import bim_registro_finto as F  # noqa: E402

LUNEDI = datetime(2031, 12, 1, 8, 0)
SMTP = {"host": "smtp.example.it", "porta": 587, "mittente": "aura@example.it"}


class Lavori(unittest.TestCase):
    def esegui(self, prova, smtp=SMTP, **ambiente):
        async def principale():
            with tempfile.TemporaryDirectory() as cartella:
                motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/w.db")
                async with motore.begin() as c:
                    await c.run_sync(Base.metadata.create_all)
                fabbrica = async_sessionmaker(motore, expire_on_commit=False)
                async with fabbrica() as db:
                    ente = Ente(codice="ente", nome="Ente", dati_json={}, moduli_json=[], smtp_json=smtp)
                    db.add(ente)
                    await db.flush()
                    gruppi = await G.assicura_gruppi(db, ente.id)
                    for nome, gruppo in (("a1", "ADMIN"), ("t1", "TECNICI")):
                        db.add(User(ente_id=ente.id, username=nome, email=f"{nome}@example.it", origine="LOCALE", ruoli=[],
                                    gruppo_id=gruppi[gruppo].id))  # fmt: skip
                    await db.commit()
                    self.ente_id = ente.id
                self.fabbrica, self.rete = fabbrica, F.Rete()
                A._TRASPORTO = self.rete.trasporto()
                await prova()
                await motore.dispose()

        with mock.patch.dict(os.environ, {"BIM_URL": F.URL, **ambiente}), mock.patch.object(A, "_TRASPORTO", None):
            asyncio.run(principale())

    async def email(self):
        async with self.fabbrica() as db:
            return list(await db.scalars(select(NotificaEmail)))

    def test_lunedi_una_volta_anche_dopo_un_riavvio(self):
        async def prova():
            self.rete.pubblica("web-ifc", "0.0.82")
            nuovo = lambda: LavoriAggiornamentiBim(self.fabbrica)  # noqa: E731 - ogni volta un worker appena avviato
            self.assertEqual(await nuovo().controlla(LUNEDI - timedelta(days=1)), 0)  # domenica: controlla, non scrive
            self.assertEqual(await nuovo().controlla(LUNEDI.replace(hour=6)), 0)
            self.assertEqual(await nuovo().controlla(LUNEDI), 1)
            self.assertEqual(await nuovo().controlla(LUNEDI.replace(hour=9)), 0)
            self.assertEqual(await nuovo().controlla(LUNEDI + timedelta(days=1)), 0)
            (e,) = await self.email()
            self.assertEqual((e.destinatario, e.oggetto), ("a1@example.it", "AURA – libreria BIM: una versione nuova"))
            self.assertIn("web-ifc: installata 0.0.81, disponibile 0.0.82 (20/12/2026, correzioni)", e.testo)
            self.assertNotIn("già segnalata", e.testo)
            # il lunedì dopo la stessa versione non si ripete; se ne esce un'altra l'e-mail le elenca tutte e due
            self.assertEqual(await nuovo().controlla(LUNEDI + timedelta(days=7)), 0)
            self.rete.pubblica("@thatopen/components", "3.6.2")
            self.assertEqual(await nuovo().controlla(LUNEDI + timedelta(days=14)), 1)
            testo = next(e.testo for e in await self.email() if "2 versioni nuove" in e.oggetto)
            self.assertEqual(testo.count("già segnalata"), 1)
            # aggiornate: basta e-mail
            self.rete.risposta_servizio["componenti"]["@thatopen/components"] = "3.6.2"
            self.rete.risposta_servizio["componenti"]["web-ifc"] = "0.0.82"
            self.assertEqual(await nuovo().controlla(LUNEDI + timedelta(days=21)), 0)

        self.esegui(prova)

    def test_niente_di_nuovo(self):
        async def prova():
            lavori = LavoriAggiornamentiBim(self.fabbrica)
            self.assertEqual(await lavori.controlla(LUNEDI), 0)
            richieste = len(self.rete.richieste)
            self.assertEqual(await LavoriAggiornamentiBim(self.fabbrica).controlla(LUNEDI.replace(hour=10)), 0)
            self.assertEqual(len(self.rete.richieste), richieste)  # settimana già valutata: nessuna richiesta in più
            self.assertEqual(await self.email(), [])

        self.esegui(prova)

    def test_guasti_senza_email_e_nuovo_tentativo(self):
        async def prova():
            self.rete.pubblica("web-ifc", "0.0.82")
            lavori = LavoriAggiornamentiBim(self.fabbrica)
            self.rete.servizio = False
            self.assertEqual(await lavori.controlla(LUNEDI), 0)
            self.rete.servizio, self.rete.guasti = True, {"three": 500}
            self.assertEqual(await lavori.controlla(LUNEDI + timedelta(minutes=5)), 0)  # non insiste prima di un'ora
            self.assertEqual(await lavori.controlla(LUNEDI + timedelta(hours=1)), 0)
            self.assertEqual(await self.email(), [])
            self.rete.guasti = {}
            self.assertEqual(await lavori.controlla(LUNEDI + timedelta(hours=2)), 1)

        self.esegui(prova)

    def test_spento(self):
        async def prova():
            self.rete.pubblica("web-ifc", "0.0.82")
            self.assertEqual(await LavoriAggiornamentiBim(self.fabbrica).controlla(LUNEDI), 0)
            self.assertEqual(await self.email(), [])

        self.esegui(prova, BIM_AGGIORNAMENTI_EMAIL="0")
        self.esegui(prova, BIM_AGGIORNAMENTI_ORA="-1")
        self.esegui(prova, BIM_URL="")

    def test_spento_dall_ente(self):
        async def prova():
            self.rete.pubblica("web-ifc", "0.0.82")
            async with self.fabbrica() as db:
                await db.execute(text("CREATE TABLE IF NOT EXISTS bim_impostazioni (ente_id CHAR(36), dati JSON)"))
                await db.execute(text("INSERT INTO bim_impostazioni (ente_id, dati) VALUES (:e, :d)"),
                                 {"e": self.ente_id, "d": '{"avviso_aggiornamenti": false}'})  # fmt: skip
                await db.commit()
            self.assertEqual(await LavoriAggiornamentiBim(self.fabbrica).controlla(LUNEDI), 0)
            self.assertEqual(await self.email(), [])

        self.esegui(prova)

    def test_senza_posta_la_settimana_resta_da_avvisare(self):
        async def prova():
            self.rete.pubblica("web-ifc", "0.0.82")
            self.assertEqual(await LavoriAggiornamentiBim(self.fabbrica).controlla(LUNEDI), 0)
            async with self.fabbrica() as db:
                self.assertIsNone((await db.get(A.ControlloVersioni, 1)).settimana)
                (await db.get(Ente, self.ente_id)).smtp_json = SMTP
                await db.commit()
            self.assertEqual(await LavoriAggiornamentiBim(self.fabbrica).controlla(LUNEDI + timedelta(hours=1)), 1)

        self.esegui(prova, smtp=None)

    def test_testo_con_incompatibilita(self):
        base = {"nuova": True, "avvisata": None, "pubblicata_il": None, "note": "https://example.org", "tipo": "minore",
                "installata": "3.6.2", "disponibile": "3.7.0"}  # fmt: skip
        oggetto, testo = componi_email({"componenti": [
            {**base, "pacchetto": "@thatopen/fragments", "incompatibile": ["X richiede Y"], "insieme": []},
            {**base, "pacchetto": "@thatopen/components", "incompatibile": [], "insieme": ["@thatopen/components-front"]}]},
            "https://aura.example.it")  # fmt: skip
        self.assertIn("2 versioni nuove", oggetto)
        self.assertIn("ATTENZIONE, non compatibile: X richiede Y", testo)
        self.assertIn("Da aggiornare insieme a: @thatopen/components-front", testo)
        self.assertIn("https://aura.example.it/vai/bim/configurazione/aggiornamenti", testo)


if __name__ == "__main__":
    unittest.main()
