"""Energia via HTTP: CER, GSE, ARERA e rendicontazioni con la griglia di Patrimonio, riepiloghi, scheda della sede,
esportazione e permessi. Dati inventati.

    cd api/tests && python test_energia_cer_api.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from sqlalchemy import update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common.config import Settings  # noqa: E402
from common.energia import registro as R  # noqa: E402
from common.models import GruppoVoce  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

P = "/api/v1/patrimonio"
E = "/api/v1/energia"


class EnergiaCerApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url)
        cls._permessi("usa")
        settings = Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5,
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    @classmethod
    def _permessi(cls, livello):
        async def scrivi():
            from aiuti_gruppi import abilita_tecnici

            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, ("energia",))
                await db.execute(update(GruppoVoce).where(GruppoVoce.voce.like("energia.%")).values(permesso=livello))
                await db.commit()
            await motore.dispose()

        asyncio.run(scrivi())

    def setUp(self):
        self.c = self.app.test_client()
        self._ok(self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD}))

    def _ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _get(self, percorso, **q):
        return self._ok(self.c.get(percorso, base_url=ENTE, query_string=q))

    def _crea(self, tabella, codice_http=201, /, **campi):
        return self._ok(self.c.post(f"{P}/{tabella}", base_url=ENTE, json=campi), codice_http)

    def test_cer_gse_rendicontazioni(self):
        sede = self._get(P + "/sedi")["righe"][0]["id"]
        a = self._crea("energia_cer", denominazione="CER Prova", documenti_link="https://esempio.it/doc")
        self._crea("energia_cer", 422, denominazione="CER Prova", sito="javascript:alert(1)")
        k = self._crea("energia_cer_cabine", cer_id=a["id"], codice_ac="AC000E00001")
        self._crea("energia_cer_cabine", 422, cer_id=a["id"], codice_ac="AC1")
        self._crea("energia_cer_ruoli", cer_id=a["id"], ruolo="socio fondatore")
        self._crea("energia_cer_pod", cer_id=a["id"], pod="IT001E00000001", ruolo="consumer", cabina_id=k["id"], sede_id=sede)
        self._crea("energia_cer_pod", 409, cer_id=a["id"], pod="IT001E00000001", ruolo="prosumer")
        # la griglia salva a blocchi
        self._ok(self.c.post(f"{P}/energia_cer_pod/blocco", base_url=ENTE, json={
            "nuove": [{"cer_id": a["id"], "pod": "IT001E00000002", "ruolo": "consumer"}]}))  # fmt: skip
        r = self._get(E + "/gse/cer/riepilogo")
        self.assertEqual((r["cer"][0]["pod"], r["cer"][0]["ruoli"], len(r["avvisi"])), (2, ["socio fondatore"], 1))
        self._crea("energia_gse_convenzioni", tipo="Conto energia IV", numero="N1", sede_id=sede, attivita="istituzionale", stato="attiva")
        self._crea("energia_gse_conto_termico", sede_id=sede, intervento="Infissi", versione="2.0", modalita="prenotazione")
        self.assertEqual(self._get(f"{P}/energia_gse_convenzioni", **{"f.attivita": "commerciale"})["totale"], 0)
        self._crea("energia_rendicontazioni", anno=2026, oggetto="Consumi")
        self.assertEqual(self._get(f"{P}/energia_rendicontazioni", **{"f.destinatario": "Regione"})["totale"], 1)
        titoli = [z["titolo"] for z in self._get(f"{E}/sedi/{sede}")["sezioni"]]
        self.assertEqual([t for t in titoli if t in ("Comunità energetiche", "Convenzioni GSE", "Conto termico")],
                         ["Comunità energetiche", "Convenzioni GSE", "Conto termico"])  # fmt: skip

    def test_arera(self):
        self._crea("energia_arera_anagrafica", 409, sezione="delegato", denominazione="Anna Verdi VRDNNA80A41H501X")
        a = self._crea("energia_arera_anagrafica", sezione="delegato", denominazione="Anna Verdi", data_variazione="2026-12-01")
        self.assertEqual(a["termine_comunicazione"], "2026-12-16")
        self._crea("energia_arera_adempimenti", tipo="contributo", anno=2026, scadenza="2026-12-14", importo=24, ricavi_a1=100000)
        r = self._get(E + "/arera/riepilogo")
        self.assertEqual((r["scadenze"][0]["importo"], len(r["variazioni"])), (24.0, 1))
        self.assertEqual(self.c.get(E + "/arera/produzioni", base_url=ENTE, query_string={"anno": "x"}).status_code, 422)
        self.assertEqual(self._get(E + "/arera/produzioni", anno=2001)["righe"], 0)

    @unittest.skipUnless("energia_impianti" in R.tabelle(), "tabella energia_impianti non ancora presente")
    def test_arera_produzioni(self):
        sede = self._get(P + "/sedi")["righe"][0]["id"]
        self._crea("energia_impianti", sede_id=sede, denominazione="FV Prova", tipo="Fotovoltaico", potenza_kw=50, stato="esercizio")
        self.assertEqual(self._ok(self.c.post(E + "/arera/produzioni/prepara", base_url=ENTE, json={"anno": 2025})),
                         {"anno": 2025, "create": 1})  # fmt: skip
        self.assertEqual(self._ok(self.c.post(E + "/arera/produzioni/prepara", base_url=ENTE, json={"anno": 2025}))["create"], 0)
        riga = self._get(P + "/energia_arera_produzioni")["righe"][0]
        self._ok(self.c.patch(f"{P}/energia_arera_produzioni/{riga['id']}", base_url=ENTE, json={
            "potenza_lorda_kw": 50, "potenza_netta_kw": 50, "generazione_lorda_kwh": 60000, "generazione_netta_kwh": 60000,
            "autoconsumi_kwh": 50000, "immissioni_kwh": 9000}))  # fmt: skip
        d = self._get(E + "/arera/produzioni", anno=2025)
        self.assertEqual((len(d["da_controllare"]), d["mancanti"], d["totali"]["autoconsumi_kwh"]), (1, [], 50000.0))
        self.assertIn("1.000 kWh", d["da_controllare"][0]["controlli"][0])
        r = self.c.get(E + "/arera/produzioni/esporta", base_url=ENTE, query_string={"anno": 2025})
        self.assertEqual(r.status_code, 200)
        import openpyxl

        righe = list(openpyxl.load_workbook(BytesIO(r.data)).active.iter_rows(values_only=True))
        self.assertEqual((len(righe), righe[-1][1], righe[-1][10]), (3, "Totale", 60000))

    def test_zz_permessi(self):
        self.assertEqual(self.app.test_client().get(E + "/arera/riepilogo", base_url=ENTE).status_code, 401)
        self._permessi("mostra")
        try:
            self._get(E + "/arera/riepilogo")
            self._get(E + "/gse/cer/riepilogo")
            self._crea("energia_cer", 403, denominazione="X")
            self.assertEqual(self.c.get(E + "/arera/produzioni/esporta", base_url=ENTE).status_code, 403)
            self.assertEqual(self.c.post(E + "/arera/produzioni/prepara", base_url=ENTE, json={}).status_code, 403)
        finally:
            self._permessi("usa")


if __name__ == "__main__":
    unittest.main()
