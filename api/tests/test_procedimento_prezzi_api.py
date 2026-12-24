"""Procedimento → Prezzi via HTTP: file, adeguamento, documento, indici TOL, revisione, permessi (dati inventati).

    cd api/tests && python test_procedimento_prezzi_api.py
"""

from __future__ import annotations

import asyncio
import io
import json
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
from common.tests.test_contabilita_adeguamento import RIGHE, ods, xlsx  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

B = "/api/v1/procedimento/prezzi"
C = "/api/v1/contabilita"
LISTINO = xlsx([["Codice", "Descrizione", "U.M.", "Prezzo", "Capitolo"], ["RER26-A01.001", "Scavo di sbancamento", "m³", 12, "Scavi"],
                ["RER26-B01.001", "Muratura", "m³", 190.5, "Murature"]])  # fmt: skip


class PrezziApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url)
        cls.permesso("usa", "usa")
        cls.app = create_app(Settings(_env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
                                      llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    @classmethod
    def permesso(cls, procedimento: str, contabilita: str) -> None:
        async def scrivi():
            from aiuti_gruppi import abilita_tecnici

            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, ("contabilita", "procedimento"))
                for voce, p in (("procedimento.%", procedimento), ("contabilita.%", contabilita)):
                    await db.execute(text("UPDATE gruppo_voci SET permesso = :p WHERE voce LIKE :v"), {"p": p, "v": voce})
                await db.commit()
            await motore.dispose()

        asyncio.run(scrivi())

    def setUp(self):
        self.c = self.app.test_client()
        r = self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def _chiama(self, metodo, percorso, stato=200, **k):
        r = getattr(self.c, metodo)(percorso, base_url=ENTE, **k)
        self.assertEqual(r.status_code, stato, r.data[:400])
        return r

    def _file(self, percorso, contenuto, nome, stato=200, **campi):
        return self._chiama("post", percorso, stato, data={"file": (io.BytesIO(contenuto), nome), **campi}).get_json()

    def test_giro_completo(self):
        prezzario = self._file(C + "/prezzari/importa", LISTINO, "l.xlsx", conferma="1", opzioni=json.dumps({"dati": {"nome": "Regionale 2026", "anno": 2026, "territorio": "Prova"}}))["prezzario"]["id"]
        letto = self._file(B + "/file", ods(RIGHE), "sal.ods")
        self.assertEqual((letto["formato"], len(letto["righe"]), letto["totale"]), ("OpenDocument", 2, "3005.00"))
        self._file(B + "/file", b"x", "sal.doc", 422)
        dati = {"righe": letto["righe"], "prezzario_id": prezzario, "offerte_entro": "2022-05-10", "periodo_dal": "2026-01-01", "periodo_al": "2026-06-30", "ribasso": "10"}
        r = self._chiama("post", B + "/adeguamento/calcola", json=dati).get_json()
        self.assertEqual((r["differenza"], r["riconosciuto"], r["completo"]), ("90.00", "72.00", True))
        self._chiama("post", B + "/adeguamento/calcola", 422, json={**dati, "offerte_entro": "2024-01-01"})
        self._chiama("post", B + "/adeguamento/calcola", 404, json={**dati, "prezzario_id": "no"})
        self.assertEqual(self._chiama("post", B + "/importo", json={"righe": letto["righe"], "ribasso": "10"}).get_json()["importo"], "2704.50")
        cid = self._chiama("get", C + "/contratti?q=").get_json()["contratti"][0]["id"]
        s = {"titolo": "SAL 7", "sal_numero": 7, "nome_file": "sal.ods", "dati": {**dati, "copertura": {"imprevisti": "1000"}}}
        a = self._chiama("post", f"{B}/adeguamento/contratto/{cid}", 201, json=s).get_json()
        self._chiama("put", f"{B}/adeguamento/{a['id']}", json={**s, "dati": {**dati, "scelte": {"2": {"escludi": True}}}})
        elenco = self._chiama("get", f"{B}/adeguamento/contratto/{cid}").get_json()
        self.assertEqual((elenco["totale"], elenco["adeguamenti"][0]["sal_numero"]), ("144.00", 7))
        d = self._chiama("get", f"{B}/adeguamento/{a['id']}/documento?formato=xlsx")
        celle = [c for riga in load_workbook(io.BytesIO(d.data)).active.iter_rows() for c in riga]
        self.assertTrue(any(c.value == 144 for c in celle))
        self.assertIn("RER26-A01.001", self._chiama("get", f"{B}/adeguamento/{a['id']}/documento?formato=csv").data.decode("utf-8-sig"))
        self._chiama("delete", f"{B}/adeguamento/{a['id']}", 204)
        self._chiama("get", f"{B}/adeguamento/{a['id']}", 404)

    def test_regole(self):
        r = self._chiama("get", B + "/regole?offerte=2021-06-01&avvio=2026-05-01").get_json()
        self.assertTrue(r["adeguamento"]["si_applica"])
        self.assertEqual(r["revisione"]["codice"], "lavori")
        self.assertFalse(self._chiama("get", B + "/regole?offerte=2024-06-01").get_json()["adeguamento"]["si_applica"])
        self._chiama("get", B + "/regole?offerte=ieri", 422)

    def test_indici(self):
        r = self._chiama("get", B + "/indici").get_json()
        self.assertEqual((len(r["tol"]), r["valori"]["14"]["2026-09"]), (20, "110.7"))
        r = self._file(B + "/indici/importa", b"TOL;gen-25;set-26\nTOL.14;100,5;110,7\nTOL.15;101,5;110,9\n", "i.csv")
        self.assertEqual((r["nuovi"], r["uguali"], r["cambiati"], r["dal"]), (2, 1, 1, "2025-01"))
        self._chiama("put", B + "/indici", json={"tol": 15, "mese": "2025-02", "valore": "101.7"})
        self._chiama("put", B + "/indici", 422, json={"tol": 21, "mese": "2025-02", "valore": "1"})
        r = self._chiama("get", B + "/indici").get_json()
        self.assertEqual((r["valori"]["15"]["2026-09"], r["valori"]["15"]["2025-02"], r["mesi"][0]), ("110.9", "101.7", "2025-01"))

    def test_permessi(self):
        try:
            self.permesso("usa", "inattivo")  # senza Contabilità: revisione, contratti e voci dei prezzari si usano lo stesso
            cid = self._chiama("get", C + "/contratti?q=").get_json()["contratti"][0]["id"]
            self._chiama("get", C + "/prezzari")
            self._chiama("get", C + "/prezzari/voci")
            self._chiama("get", C + "/revisioni/regole")
            self._chiama("get", f"{C}/revisioni/contratto/{cid}")
            self._chiama("get", C + "/prezzari/file-computi", 403)
            self.permesso("mostra", "inattivo")
            self._chiama("get", B + "/indici")
            self._chiama("put", B + "/indici", 403, json={"tol": 1, "mese": "2025-02", "valore": "1"})
            self._chiama("post", f"{B}/adeguamento/contratto/{cid}", 403, json={})
            self.permesso("inattivo", "usa")
            self._chiama("get", B + "/indici")  # serve anche a Contabilità → Revisione prezzi
            self._chiama("get", f"{B}/adeguamento/contratto/{cid}")
            self.permesso("inattivo", "inattivo")
            self._chiama("get", f"{B}/adeguamento/contratto/{cid}", 403)
        finally:
            self.permesso("usa", "usa")


if __name__ == "__main__":
    unittest.main()
