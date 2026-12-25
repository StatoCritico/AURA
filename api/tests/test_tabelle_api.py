"""Scaricamento generico delle tabelle (POST /api/v1/tabelle/scarica): permesso «Usa» sulla voce, formati, numeri,
date, formule neutralizzate, limiti; i tre formati delle esportazioni che erano solo CSV o solo Excel.
    cd api/tests && python test_tabelle_api.py
"""

from __future__ import annotations

import io
import unittest
from datetime import date, datetime

import test_mostra_api as base  # stesso ente di prova: consulta («Mostra» ovunque), opera («Usa»), admin

from common.patrimonio import fogli
from routers import tabelle

P = "/api/v1/tabelle/scarica"
CORPO = {"voce": "contratti.contratti", "titolo": "Elenco / contratti: prova", "formato": "csv",
         "intestazioni": ["Codice", "Importo", "Data", "Nota"], "righe": [["A1", 10.5, "2026-12-23", "ciao"]]}  # fmt: skip


class TabelleApi(unittest.TestCase):
    _client = base.MostraApi._client

    @classmethod
    def setUpClass(cls):
        base.MostraApi.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def _scarica(self, stato=200, utente="opera", **campi):
        r = self._client(utente).post(P, base_url=base.ENTE, json=CORPO | campi)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:300] if stato != 200 or r.status_code != 200 else "")
        return r

    def test_permessi(self):
        self.assertEqual(self._scarica(403, "consulta").get_json()["detail"], base.SOLO_CONSULTAZIONE)
        self._scarica(403, "consulta", voce="home")
        self._scarica(200, "admin", voce="amministrazione.utenti")
        self._scarica(200, voce="contratti.operatori")
        for campi in ({"voce": "amministrazione.rup"}, {"persone": True}):  # elenchi di persone: solo l'amministratore
            self._scarica(403, **campi)
            self._scarica(200, "admin", **campi)
        self._scarica(422, voce="non.esiste")
        self.assertEqual(self.app.test_client().post(P, base_url=base.ENTE, json=CORPO).status_code, 401)

    def test_formati_e_nome(self):
        for formato in fogli.FORMATI:
            r = self._scarica(formato=formato)
            self.assertEqual(r.headers["Content-Type"], fogli.FORMATI[formato])
            self.assertIn(f'filename="elenco_contratti_prova_{date.today():%Y%m%d}.{formato}"', r.headers["Content-Disposition"])
            titoli, righe = fogli.leggi(r.data, f"x.{formato}")
            self.assertEqual((titoli, len(righe)), (CORPO["intestazioni"], 1))
        self._scarica(422, formato="pdf")

    def test_tipi_e_formule(self):
        from openpyxl import load_workbook

        testi = ["=HYPERLINK(1)", "+39 0541", "-SUM(A1)", "@x", "\tx", "00123", "1234567890"]
        dati = self._scarica(formato="xlsx", intestazioni=["=T", "v"], righe=[[t, -3] for t in testi]).data
        foglio = load_workbook(io.BytesIO(dati)).active
        self.assertEqual(foglio["A1"].data_type, "s")
        for i, t in enumerate(testi, 2):
            self.assertEqual((foglio.cell(i, 1).value, foglio.cell(i, 1).data_type, foglio.cell(i, 2).value), (t, "s", -3))
        testo = self._scarica(righe=[["=1+1", "-2,5", "23/12/2026", None], ["-x", True, "31/02/2026", "\x00a"]]).data.decode("utf-8-sig")
        self.assertEqual(testo.splitlines()[1:], ["'=1+1;-2,5;23/12/2026;", "'-x;sì;31/02/2026;a"])
        self.assertEqual([tabelle.valore(v) for v in ("2026-12-23", "2026-12-23T10:20:30.5", "-7", "7", "-007")],
                         [date(2026, 12, 23), datetime(2026, 12, 23, 10, 20, 30), -7, "7", "-007"])  # fmt: skip

    def test_limiti(self):
        r = self._scarica(413, intestazioni=["a"], righe=[["x"]] * (tabelle.MAX_RIGHE + 1))
        self.assertIn("restringi i filtri", r.get_json()["detail"])
        self._scarica(413, intestazioni=["a"] * 100, righe=[["x"]] * 3001)
        self._scarica(422, intestazioni=["a"] * 101, righe=[])
        self._scarica(422, intestazioni=[], righe=[])
        self._scarica(422, intestazioni=["a"], righe=[["x", "y"]])
        self._scarica(422, intestazioni=["a"], righe=[[{"x": 1}]])

    def test_esportazioni_nei_tre_formati(self):
        c = self._client("admin")
        for percorso in ("contratti/operatori/csv", "ente/strutture/esporta", "registro-ia/esporta", "ricerche/esporta/feedback",
                         "ricerche/esporta/senza-risposta", "anticorruzione/monitoraggio/2026/esporta",
                         "trasparenza-sito/contratti/da-pubblicare.xlsx", "trasparenza-sito/contratti/sito"):  # fmt: skip
            for formato in fogli.FORMATI:
                with self.subTest(percorso=percorso, formato=formato):
                    r = c.get(f"/api/v1/{percorso}?formato={formato}", base_url=base.ENTE)
                    self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:200] if r.status_code != 200 else "")
                    self.assertTrue(r.headers["Content-Disposition"].endswith(f'.{formato}"'))
            self.assertEqual(c.get(f"/api/v1/{percorso}?formato=pdf", base_url=base.ENTE).status_code, 422)


if __name__ == "__main__":
    unittest.main()
