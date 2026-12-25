"""Dati ospedalieri SISEPS via HTTP (/api/v1/siseps): stato della copia locale, impostazioni (azienda, anni,
attivo), «Aggiorna ora», strutture con le sedi abbinate, sedi di AURA (campione dei dati), abbinamento a
mano, conferma e tolta di una proposta (lo stabilimento diventa «rivisto»), proposte di AURA. Copia locale
scritta dal giro sul ReportER finto (common/tests/siseps_finti.py), nessuna rete.
    cd api/tests && python test_siseps_api.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from aiuti_gruppi import usa_ovunque  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import EnteDominio, Ruolo, User  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.siseps import modelli as M  # noqa: E402
from common.tests.siseps_finti import prepara_database  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://ausl.example.it"
P = "/api/v1/siseps"


class SisepsApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore, _sessioni, ente_id = await prepara_database(url)
            await prova.prepara(motore)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                db.add(EnteDominio(dominio="ausl.example.it", ente_id=ente_id))
                db.add(User(ente_id=ente_id, username="admin", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                            ruoli=[Ruolo.ADMIN]))  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        asyncio.run(usa_ovunque(url))
        settings = Settings(_env_file=None, database_url=url, jwt_secret="x" * 40, cookie_secure=False,
                            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
                            chiave_cifratura="segreto-di-prova", secondo_fattore_amministratori=False)  # fmt: skip
        cls.app = create_app(settings)
        cls.url = url

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def setUp(self):
        self.c = self.app.test_client()
        r = self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "admin", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def _sql(self, query):
        async def leggi():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                righe = (await db.execute(query)).all()
            await motore.dispose()
            return righe

        return asyncio.run(leggi())

    def test_stato_e_impostazioni(self):
        s = self.c.get(f"{P}/stato", base_url=ENTE).get_json()
        self.assertEqual((s["azienda"], s["azienda_codice"], s["attivo"]), ("ROMAGNA", "080114", True))
        self.assertEqual(set(s["fonti"]), {"posti_letto", "degenze", "ospedali"})
        self.assertGreater(s["strutture"]["stabilimento"], 10)
        r = self.c.put(f"{P}/impostazioni", base_url=ENTE, json={"anni": 30})
        self.assertEqual(r.status_code, 422)
        r = self.c.put(f"{P}/impostazioni", base_url=ENTE, json={"anni": 3})
        self.assertEqual(r.get_json()["anni_da_tenere"], 3)
        self.assertIsNone(r.get_json()["richiesto_il"])
        # azienda diversa: dati da riscaricare
        r = self.c.put(f"{P}/impostazioni", base_url=ENTE, json={"azienda": "080114"})
        self.assertIsNotNone(r.get_json()["richiesto_il"])
        r = self.c.post(f"{P}/aggiorna", base_url=ENTE)
        self.assertEqual(r.status_code, 202)
        self.c.put(f"{P}/impostazioni", base_url=ENTE, json={"attivo": False})
        self.assertEqual(self.c.post(f"{P}/aggiorna", base_url=ENTE).status_code, 409)
        self.c.put(f"{P}/impostazioni", base_url=ENTE, json={"attivo": True, "azienda": "ROMAGNA", "anni": 1})

    def test_abbinamenti(self):
        sedi = self.c.get(f"{P}/sedi", base_url=ENTE).get_json()["sedi"]
        self.assertIn("1RAV", [s["codice"] for s in sedi])
        strutture = self.c.get(f"{P}/strutture", base_url=ENTE).get_json()["strutture"]
        rav = next(s for s in strutture if s["nome"] == "OSPEDALE RAVENNA" and s["livello"] == "stabilimento")
        self.assertEqual((rav["livello"], rav["comune"], rav["sedi"]), ("stabilimento", "RAVENNA", []))
        catt = next(s for s in strutture if s["nome"] == "OSPEDALE CATTOLICA")
        self.assertEqual([x["codice"] for x in catt["sedi"]], ["5CAT"])
        # proposte di AURA: Ravenna → 1RAV, da confermare
        r = self.c.post(f"{P}/proponi", base_url=ENTE).get_json()
        self.assertGreaterEqual(r["proposte"], 1)
        rav = next(s for s in r["strutture"] if s["nome"] == "OSPEDALE RAVENNA" and s["livello"] == "stabilimento")
        proposta = rav["sedi"][0]
        self.assertEqual((proposta["codice"], proposta["origine"], proposta["confermato"]), ("1RAV", "proposta", False))
        r = self.c.put(f"{P}/abbinamenti/{proposta['id']}", base_url=ENTE, json={"confermato": True})
        rav = next(s for s in r.get_json()["strutture"] if s["nome"] == "OSPEDALE RAVENNA" and s["livello"] == "stabilimento")
        self.assertTrue(rav["sedi"][0]["confermato"] and rav["rivista"])
        # a mano: una seconda sede sullo stesso stabilimento; sede inesistente: 422
        casa = next(s for s in sedi if s["codice"] == "1RAU")
        r = self.c.post(f"{P}/strutture/{rav['id']}/sedi", base_url=ENTE, json={"sede_id": casa["id"]})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        rav = next(s for s in r.get_json()["strutture"] if s["nome"] == "OSPEDALE RAVENNA" and s["livello"] == "stabilimento")
        self.assertEqual(sorted(x["codice"] for x in rav["sedi"]), ["1RAU", "1RAV"])
        self.assertEqual(self.c.post(f"{P}/strutture/{rav['id']}/sedi", base_url=ENTE, json={"sede_id": 99999}).status_code, 422)
        tolta = next(x for x in rav["sedi"] if x["codice"] == "1RAU")
        self.assertEqual(self.c.delete(f"{P}/abbinamenti/{tolta['id']}", base_url=ENTE).status_code, 204)
        self.assertEqual(self.c.delete(f"{P}/abbinamenti/{tolta['id']}", base_url=ENTE).status_code, 404)
        righe = self._sql(select(M.SisepsAbbinamento.sede_codice).join(
            M.SisepsStruttura, M.SisepsStruttura.id == M.SisepsAbbinamento.struttura_id).where(
            M.SisepsStruttura.nome == "OSPEDALE RAVENNA"))  # fmt: skip
        self.assertEqual([r[0] for r in righe], ["1RAV"])
        self.assertEqual(self.c.post(f"{P}/strutture/nessuna/sedi", base_url=ENTE, json={"sede_id": 9}).status_code, 404)

    def test_senza_accesso(self):
        anonimo = self.app.test_client()
        self.assertEqual(anonimo.get(f"{P}/stato", base_url=ENTE).status_code, 401)


if __name__ == "__main__":
    unittest.main()
