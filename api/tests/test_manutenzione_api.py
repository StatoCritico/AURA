"""Registri della manutenzione via HTTP (23/12/2026) sul campione in SQLite: griglia, regole e permessi delle
autorizzazioni (common/manutenzione). I registri per materia hanno il loro file test_manutenzione_<materia>_api.py e
usano `BaseManutenzione`.

    cd api/tests && python test_manutenzione_api.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common.config import Settings  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

P = "/api/v1/patrimonio"


class BaseManutenzione(unittest.TestCase):
    """App di prova con il campione (sedi 9 = 1RAV, 50 = 2FBR...) e un tecnico con «Usa» su `voci`."""

    voci: tuple[str, ...] = ("manutenzione",)
    ambiente: dict[str, str] = {}

    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url)

        async def permessi():
            from aiuti_gruppi import abilita_tecnici

            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, cls.voci)
            await motore.dispose()

        asyncio.run(permessi())
        cls.env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(Path(cls.cartella.name) / "archivio"), **cls.ambiente})
        cls.env.start()
        cls.app = create_app(Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.cartella.cleanup()

    def entra(self, utente: str = "tecnico"):
        c = self.app.test_client()
        self.ok(c.post("/api/v1/auth/login", base_url=ENTE, json={"username": utente, "password": PASSWORD}))
        return c

    def ok(self, r, stato: int = 200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:600])
        return r.get_json(silent=True)

    def crea(self, c, tabella: str, atteso: int = 201, /, **campi):
        return self.ok(c.post(f"{P}/{tabella}", base_url=ENTE, json=campi), atteso)


class Autorizzazioni(BaseManutenzione):
    def test_scadenza_e_termine(self):
        c = self.entra()
        a = self.crea(c, "mt_autorizzazioni", sede_id=9, materia="aua", tipo="AUA", ente="Arpae", stato="rilasciata",
                      data_rilascio="2025-03-31", durata_mesi=180, anticipo_mesi=6)  # fmt: skip
        self.assertEqual((a["scadenza"], a["termine_rinnovo"]), ("2040-03-31", "2039-09-30"))
        a = self.ok(c.patch(f"{P}/mt_autorizzazioni/{a['id']}", base_url=ENTE, json={"scadenza": "2030-12-31"}))
        self.assertEqual(a["termine_rinnovo"], "2030-06-30")
        r = self.crea(c, "mt_autorizzazioni", 409, sede_id=9, materia="aua", tipo="AUA", data_rilascio="2025-01-01", scadenza="2024-01-01")
        self.assertIn("prima", r["detail"] if isinstance(r["detail"], str) else str(r))
        # la griglia (blocco) usa le stesse regole
        r = self.ok(c.post(f"{P}/mt_autorizzazioni/blocco", base_url=ENTE, json={"nuove": [
            {"sede_id": 50, "materia": "scarichi", "tipo": "Scarico", "data_rilascio": "2026-01-15", "durata_mesi": 48}]}))  # fmt: skip
        riga = self.ok(c.get(f"{P}/mt_autorizzazioni/{r['create'][0]}", base_url=ENTE))["riga"]
        self.assertEqual(riga["scadenza"], "2030-01-15")

    def test_importa_da_foglio_con_il_codice_della_sede(self):
        import io

        c = self.entra()
        foglio = "Sede (nome);Materia;Tipo;Rilasciata il;Durata (mesi)\n1RAV;scarichi;Scarico;2026-02-10;48\n"
        r = self.ok(c.post(f"{P}/mt_autorizzazioni/importa", base_url=ENTE, data={
            "file": (io.BytesIO(foglio.encode()), "a.csv"), "conferma": "1"}))  # fmt: skip
        self.assertTrue(r["applicata"], r)
        righe = self.ok(c.get(f"{P}/mt_autorizzazioni", base_url=ENTE, query_string={"f.tipo": "Scarico", "f.sede_id": 9}))["righe"]
        self.assertEqual(righe[0]["scadenza"], "2030-02-10")


class SenzaPermesso(BaseManutenzione):
    voci = ("prevenzione_incendi",)

    def test_non_scrive(self):
        self.crea(self.entra(), "mt_autorizzazioni", 403, sede_id=9, materia="aua", tipo="AUA")


if __name__ == "__main__":
    unittest.main()
