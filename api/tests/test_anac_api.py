"""Copia dei contratti ANAC nell'API: stato, impostazioni, «Aggiorna ora» e Popola da banche dati dalla copia.
    cd api/tests && python test_anac_api.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common.anac import modelli as M  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Ruolo, User  # noqa: E402
from common.nocobase import prova  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://anac.example.it"
P = "/api/v1/anac/stato"


class PopolaApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[])
                db.add(ente)
                await db.flush()
                cls.ente_id = ente.id
                db.add(EnteDominio(dominio="anac.example.it", ente_id=ente.id))
                for nome, ruoli in (("admin", [Ruolo.ADMIN]), ("utente", [Ruolo.REDATTORE])):
                    db.add(User(ente_id=ente.id, username=nome, origine="LOCALE",
                                password_hash=pw.calcola(PASSWORD), ruoli=ruoli))  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=2,
            rabbitmq_url="amqp://nessuno:nessuno@127.0.0.1:1/", chiave_cifratura="chiave-di-prova-dei-segreti",
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def _client(self, username="admin"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _db(self, funzione):
        async def esegui():
            motore = create_async_engine(self.url)
            try:
                async with AsyncSession(motore, expire_on_commit=False) as db:
                    risultato = await funzione(db)
                    await db.commit()
                    return risultato
            finally:
                await motore.dispose()

        return asyncio.run(esegui())

    def _conta(self, sql):
        async def f(db):
            return (await db.execute(text(sql))).scalar()

        return self._db(f)

    def test_1_stato_e_impostazioni(self):
        c = self._client()
        s = c.get(P, base_url=ENTE).get_json()
        self.assertEqual((s["scaricata"], s["attivo"], s["dal_anno"]), (False, True, 2019))
        self.assertEqual(c.post(P.replace("stato", "aggiorna"), base_url=ENTE).status_code, 422)  # manca il codice fiscale
        r = c.put(P.replace("stato", "impostazioni"), base_url=ENTE, json={"codice_fiscale": "01234567890", "dal_anno": 2023})
        self.assertEqual((r.status_code, r.get_json()["codice_fiscale"]), (200, "01234567890"))
        r = c.post(P.replace("stato", "aggiorna"), base_url=ENTE)
        self.assertEqual(r.status_code, 202)
        self.assertTrue(r.get_json()["richiesto_il"])
        self.assertEqual(self._client("utente").post(P.replace("stato", "aggiorna"), base_url=ENTE).status_code, 403)

    def test_2_popola_dalla_copia(self):
        async def copia(db):
            db.add(M.AnacCig(ente_id=self.ente_id, cig="B123456789", anno=2025, importo=40000, oggetto="Caldaia"))
            db.add(M.AnacScheda(ente_id=self.ente_id, cig="B123456789", tipo="aggiudicazioni", chiave="a",
                                dati={"id_aggiudicazione": "7", "importo_aggiudicazione": "39000"}))
            db.add(M.AnacScheda(ente_id=self.ente_id, cig="B123456789", tipo="avvio-contratto", chiave="b",
                                dati={"id_aggiudicazione": "7", "data_stipula_contratto": "2025-03-01"}))

        c = self._client()
        U = "/api/v1/archivi/popola/contratti"
        self.assertEqual(c.post(U, base_url=ENTE).status_code, 409)  # niente copia, niente scaricato
        self._db(copia)
        self.assertEqual(c.get("/api/v1/archivi/popola", base_url=ENTE).get_json()["copia_anac"]["cig"], 1)
        a = c.post(U, base_url=ENTE).get_json()
        self.assertTrue(a["da_copia"])
        self.assertIn("data di stipula", a["mancanti"][0]["differenze"])
        r = c.post(U, base_url=ENTE, json={"conferma": True, "aggiorna": "tutti"})
        self.assertEqual(r.status_code, 422)
        r = c.post(U, base_url=ENTE, json={"conferma": True, "aggiorna": ["B123456789", "B123456789|importo"]}).get_json()
        self.assertEqual(r["aggiornati"], 1, r)
        self.assertEqual(float(self._conta("SELECT importo FROM contratti WHERE cig = 'B123456789'")), 39000.0)
        self.assertEqual(r["diversi"], [])


if __name__ == "__main__":
    unittest.main()
