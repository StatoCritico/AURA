"""Prev. incendi via HTTP (21/12/2026) sul campione di NocoBase in SQLite: attività soggette delle sedi e pratiche
con la griglia di Patrimonio (regole: una sola attività per numero nella sede, prossimo rinnovo, sottoclasse e
categoria della pratica), riepilogo della sede (squadra, classi RTV V.11, Comando VVF), scadenze, permessi.

    cd api/tests && python test_prevenzione_incendi_api.py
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

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common.config import Settings  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

P = "/api/v1/patrimonio"
PI = "/api/v1/prevenzione-incendi"


def aggiungi_dati(url: str) -> None:
    async def dati():
        motore = create_async_engine(url)
        async with motore.begin() as c:
            for codice, num, sc, cat, anni in (("68.3.B", 68, 3, "B", 5), ("74.1.A", 74, 1, "A", 5), ("64.1.A", 64, 1, "A", 10)):
                await c.execute(text(
                    "INSERT INTO pi_attivita (codice, numero, sottoclasse, categoria, descrizione, rinnovo_anni, in_evidenza, "
                    "uuid, valido_dal, origine, creato_il) VALUES (:c, :n, :s, :k, :d, :a, :e, :u, '2026-01-01', 'import', '2026-01-01 00:00:00')"),
                    {"c": codice, "n": num, "s": sc, "k": cat, "d": f"Attività {num}", "a": anni, "e": num in (68, 74),
                     "u": f"00000000-0000-0000-0000-0000000000{num}"})  # fmt: skip
        await motore.dispose()

    asyncio.run(dati())


class PrevenzioneIncendiApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url)
        aggiungi_dati(cls.url)

        async def permessi():
            from aiuti_gruppi import abilita_tecnici

            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, ("prevenzione_incendi",))
            await motore.dispose()

        asyncio.run(permessi())
        cls.env = mock.patch.dict(os.environ, {"AURA_CATASTO_DIR": str(Path(cls.cartella.name) / "catasto")})
        cls.env.start()
        settings = Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5,
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.cartella.cleanup()

    def _client(self):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def test_attivita_pratiche_riepilogo_scadenze(self):
        c = self._client()
        sedi = self._ok(c.get(P + "/sedi", base_url=ENTE))
        sede = (sedi.get("righe") or sedi.get("items") or sedi)[0]
        # elenco del DPR 151: le attività in evidenza per prime
        elenco = self._ok(c.get(P + "/pi_attivita", base_url=ENTE))
        righe = elenco.get("righe") or elenco.get("items") or elenco
        # l'elenco resta nell'ordine dell'Allegato I
        self.assertEqual([r["codice"] for r in righe], ["64.1.A", "68.3.B", "74.1.A"])
        # nelle scelte quelle in evidenza si ripetono in cima (★), nell'ordine 68, 5, 49, 74, ...; poi tutte
        voci = self._ok(c.get(P + "/pi_attivita/voci", base_url=ENTE))["voci"]
        self.assertEqual([v["etichetta"][:8] for v in voci], ["★ 68.3.B", "★ 74.1.A", "64.1.A –", "68.3.B –", "74.1.A –"])
        ids = {r["codice"]: r["id"] for r in righe}
        # dati antincendio della sede
        self._ok(c.patch(f"{P}/sedi/{sede['id']}", base_url=ENTE, json={
            "altezza_ai": 30, "scale_protette": False, "max_comparto": 6000, "posti_letto": 300, "irai_full": False,
            "num_pos": "12345"}))  # fmt: skip
        # attività della sede: numero e prossimo rinnovo calcolati
        sa = self._ok(c.post(P + "/sedi_attivita_pi", base_url=ENTE, json={
            "sede_id": sede["id"], "attivita_id": ids["68.3.B"], "tipo_permesso": "SCIA", "data_scia": "2022-05-10"}), 201)  # fmt: skip
        self.assertEqual((sa["numero"], sa["prossimo_rinnovo"]), (68, "2027-05-10"))
        r = c.post(P + "/sedi_attivita_pi", base_url=ENTE, json={"sede_id": sede["id"], "attivita_id": ids["68.3.B"]})
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        ge = self._ok(c.post(P + "/sedi_attivita_pi", base_url=ENTE, json={
            "sede_id": sede["id"], "attivita_id": ids["64.1.A"], "data_scia": "2020-01-15"}), 201)  # fmt: skip
        self.assertEqual(ge["prossimo_rinnovo"], "2030-01-15")
        # pratica di rinnovo: sottoclasse e categoria di allora, attività aggiornata
        p = self._ok(c.post(P + "/pi_pratiche", base_url=ENTE, json={
            "sede_attivita_id": sa["id"], "tipo": "Rinnovo periodico", "data": "2027-04-01", "riferimenti": "prot. 9"}), 201)  # fmt: skip
        self.assertEqual((p["codice_attivita"], p["categoria"]), ("68.3.B", "B"))
        # riepilogo della sede
        d = self._ok(c.get(f"{PI}/sedi/{sede['id']}", base_url=ENTE))
        self.assertEqual((d["squadra"]["componenti"], d["rtv_v11"]["quota"], d["rtv_v11"]["posti_letto"]), (8, "HC", "PC"))
        self.assertTrue(d["struttura_sanitaria"])
        self.assertEqual(d["dati"]["num_pos"], "12345")
        a68 = next(a for a in d["attivita"] if a["numero"] == 68)
        self.assertEqual((a68["data_rinnovo"], a68["prossimo_rinnovo"], len(a68["pratiche"])), ("2027-04-01", "2032-04-01", 1))
        # scadenze: tutte (entro=0)
        s = self._ok(c.get(f"{PI}/scadenze", base_url=ENTE, query_string={"entro": 0}))
        self.assertEqual([x["codice"] for x in s["scadenze"]], ["64.1.A", "68.3.B"])
        self.assertEqual(c.get(f"{PI}/scadenze", base_url=ENTE, query_string={"entro": "x"}).status_code, 422)
        # calcolo di prova
        q = self._ok(c.get(f"{PI}/calcola-squadra", base_url=ENTE, query_string={
            "altezza_ai": "30", "scale_protette": "1", "max_comparto": "3000", "posti_letto": "80", "irai_full": "si"}))  # fmt: skip
        self.assertEqual(q["componenti"], 2)
        self.assertEqual(self._ok(c.get(f"{PI}/fasi-2015", base_url=ENTE))["fasi"], [])  # nel campione non ci sono
        self.assertEqual(c.get(f"{PI}/sedi/999999", base_url=ENTE).status_code, 404)

    def test_senza_login(self):
        self.assertEqual(self.app.test_client().get(f"{PI}/scadenze", base_url=ENTE).status_code, 401)


if __name__ == "__main__":
    unittest.main()
