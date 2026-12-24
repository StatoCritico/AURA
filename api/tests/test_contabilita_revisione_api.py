"""Contabilità via HTTP, parti comuni e revisione dei prezzi (23/12/2026) sul campione in SQLite: scelta del contratto,
calcolo, salvataggio, documento xlsx, permessi.

    cd api/tests && python test_contabilita_revisione_api.py
"""

from __future__ import annotations

import asyncio
import io
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from openpyxl import load_workbook  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common.config import Settings  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

B = "/api/v1/contabilita"
DATI = {"importo_periodo": "100000", "soglia": "3", "quota": "90", "solo_eccedenza": True,
        "indici": [{"nome": "=Edilizia", "base": "100", "periodo": ["108"]}]}  # fmt: skip


class RevisioneApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url)
        cls.permesso("usa")
        cls.app = create_app(Settings(_env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
                                      llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    @classmethod
    def permesso(cls, livello: str) -> None:
        async def scrivi():
            from aiuti_gruppi import abilita_tecnici

            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, ("contabilita", "procedimento"))
                await db.execute(text("UPDATE gruppo_voci SET permesso = :p WHERE voce LIKE 'contabilita.%' OR voce LIKE 'procedimento.%'"), {"p": livello})
                await db.commit()
            await motore.dispose()

        asyncio.run(scrivi())

    def setUp(self):
        self.c = self.app.test_client()
        r = self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def _chiama(self, metodo, percorso, stato=200, **k):
        r = getattr(self.c, metodo)(B + percorso, base_url=ENTE, **k)
        self.assertEqual(r.status_code, stato, r.data[:300])
        return r

    def test_copie_firmate(self):
        from common.tests import fatture_finte as FF
        from common.tests.firme_finte import Persona

        cid = self._chiama("get", "/contratti?q=").get_json()["contratti"][0]["id"]
        r = self._chiama("post", f"/revisioni/contratto/{cid}", 201, json={"titolo": "Firmata", "dati": DATI}).get_json()
        p, pdf = f"/firmati/revisione/{r['id']}", FF.pdf("revisione da firmare")

        def carica(contenuto, nome, stato=200):
            return self._chiama("post", p, stato, data={"file": (io.BytesIO(contenuto), nome)}, content_type="multipart/form-data").get_json()

        self.assertEqual(self._chiama("get", p).get_json()["firmati"], [])
        carica(pdf, "senza.pdf", 422)
        uno, due = Persona("Paolo", "Bianco").cades(pdf), Persona("Ada", "Neri").cades(pdf)
        self.assertEqual(carica(uno, "rev.pdf.p7m")["firmati"][0]["firme"][0]["firmatario"], "PAOLO BIANCO")
        carica(uno, "di nuovo.p7m", 409)
        elenco = carica(due, "rev2.pdf.p7m")["firmati"]
        self.assertEqual(len(elenco), 2)
        x = next(f for f in elenco if f["nome"] == "rev.pdf.p7m")
        self.assertEqual(self._chiama("get", f"/firmati/file/{x['id']}").data, uno)
        self._chiama("delete", f"/firmati/file/{x['id']}", 204)
        self.assertEqual(len(self._chiama("get", p).get_json()["firmati"]), 1)
        self._chiama("get", "/firmati/altro/x", 404)
        self._chiama("get", "/firmati/sal/x", 404)
        self._chiama("delete", f"/revisioni/{r['id']}", 204)

    def test_giro_completo_e_permessi(self):
        elenco = self._chiama("get", "/contratti?q=").get_json()["contratti"]
        self.assertTrue(elenco)
        cid = elenco[0]["id"]
        self.assertIn("ordini", self._chiama("get", f"/contratti/{cid}").get_json())
        self.assertEqual(self._chiama("get", "/contratti?q=zzzznessuno").get_json()["contratti"], [])
        self._chiama("get", "/contratti/999999", 404)
        self.assertEqual(self._chiama("post", "/revisioni/calcola", json=DATI).get_json()["revisione"], "4500.00")
        self._chiama("post", "/revisioni/calcola", 422, json={**DATI, "indici": ["x"]})
        corpo = {"titolo": "SAL 1", "sal_numero": 1, "data": "2026-12-01", "dati": DATI}
        r = self._chiama("post", f"/revisioni/contratto/{cid}", 201, json=corpo).get_json()
        self._chiama("post", f"/revisioni/contratto/{cid}", 422, json={**corpo, "titolo": " "})
        self._chiama("put", f"/revisioni/{r['id']}", json={**corpo, "dati": {**DATI, "importo_periodo": "50000"}})
        self.assertEqual(self._chiama("get", f"/revisioni/contratto/{cid}").get_json()["totale"], "2250.00")
        d = self._chiama("get", f"/revisioni/{r['id']}/documento?formato=xlsx")
        celle = [c for riga in load_workbook(io.BytesIO(d.data)).active.iter_rows() for c in riga]
        self.assertTrue(any(c.value == 2250 for c in celle))
        self.assertFalse([c.coordinate for c in celle if c.data_type == "f"])  # nessun testo diventa una formula
        try:
            self.permesso("mostra")
            self._chiama("get", f"/revisioni/contratto/{cid}")
            self._chiama("post", f"/revisioni/contratto/{cid}", 403, json=corpo)
            self._chiama("get", f"/revisioni/{r['id']}/documento?formato=xlsx", 403)
            self.permesso("inattivo")
            self._chiama("get", "/contratti", 403)
        finally:
            self.permesso("usa")
        self._chiama("delete", f"/revisioni/{r['id']}", 204)
        self._chiama("get", f"/revisioni/{r['id']}/documento?formato=xlsx", 404)


if __name__ == "__main__":
    unittest.main()
