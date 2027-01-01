"""Congruità dell'offerta via HTTP: dati, foglio Excel, prospetto, lettera, permessi (importi inventati).

    cd api/tests && python test_computi_offerta_api.py
"""

from __future__ import annotations

import io
import unittest

from computi_documenti_prova import ALTRO, BaseComputi
from openpyxl import load_workbook

from common.odt import estrai_testo

U = "/offerte"
DATI = {"natura": "lavori", "progetto": {"importo": "100000", "manodopera": "40000", "sicurezza": "3000", "spese_generali": "15", "utile": "10"},
        "offerta": {"ribasso": "20", "manodopera": "36000", "oneri_sicurezza": "1000"}}  # fmt: skip


class Offerte(BaseComputi):
    def test_1_percorso(self):
        a = self.c("paolo")
        o = a("post", U, 201, json={"titolo": "Offerta impresa", "operatore": "Impresa di Esempio", "contratto_id": 1, "dati": DATI})
        u = f"{U}/{o['id']}"
        self.assertEqual((o["calcolo"]["conto"]["ricavo"], o["calcolo"]["manodopera"]["minore"], o["versione"]), ("80000.00", True, 1))
        self.assertEqual(o["ccnl"], {"ccnl": None, "ccnl_progetto": None})
        self.assertEqual([x["ribasso"] for x in a("get", f"{U}?contratto_id=1")["offerte"]], ["20"])
        self.assertEqual(a("get", U)["offerte"], [])
        dati = {**o["dati"], "offerta": {**o["dati"]["offerta"], "materiali": "25.000,50", "ccnl": "F012", "ccnl_progetto": "ZZZZ"}}
        s = a("put", u, json={"versione": 1, "titolo": "Offerta impresa", "dati": dati})
        self.assertEqual((s["dati"]["offerta"]["materiali"], s["versione"], s["operatore"]), ("25000.50", 2, None))
        self.assertIn("F012", str(s["ccnl"]["ccnl"]))
        self.assertIn("non è nell'elenco", s["ccnl"]["ccnl_progetto"])
        a("put", u, 409, json={"versione": 1, "titolo": "x", "dati": dati})
        for sbagliato in ({"offerta": {"ribasso": "venti"}}, {"offerta": {"ribasso": "150"}}, {"voci": [{"quantita": "x"}]}, {"lettera": {"giorni": 16}}, {"offerta": {"base_ribasso": "altro"}}):
            a("put", u, 422, json={"versione": 2, "titolo": "x", "dati": sbagliato})
        # foglio: si scarica, l'operatore lo compila, l'importazione non salva
        wb = load_workbook(io.BytesIO(a("get", f"{u}/modello")))
        for r in wb["Dati"].iter_rows(max_col=3):
            if r[0].value == "offerta.noli":
                r[2].value = 1500
            if r[0].value == "progetto.manodopera":
                r[2].value = 1
        b = io.BytesIO()
        wb.save(b)
        letto = a("post", f"{u}/importa", data={"file": (io.BytesIO(b.getvalue()), "g.xlsx")})
        self.assertEqual((letto["dati"]["offerta"]["noli"], letto["dati"]["progetto"]["manodopera"]), ("1500", "40000"))
        self.assertIn("di cui manodopera", letto["avvisi"][0])
        self.assertIsNone(a("get", u)["dati"]["offerta"]["noli"])
        a("post", f"{u}/importa", 422, data={"file": (io.BytesIO(b"x"), "g.xlsx")})
        a("post", f"{u}/importa", 422, data={"file": (io.BytesIO(b"x"), "g.pdf")})
        self.assertEqual(a("get", f"{U}/modello")[:2], b"PK")
        # prospetto e lettera
        self.assertEqual(a("get", f"{u}/prospetto?formato=xlsx")[:2], b"PK")
        t = estrai_testo(a("get", f"{u}/lettera?formato=odt"))
        for x in ("BOZZA", "[operatore economico]", "entro 15 giorni", "CIG", "inferiore di 4.000,00"):
            self.assertIn(x, t)
        dati["lettera"] = {"giorni": 10, "escluse": ["costi", "minimi"], "testi": {"manodopera": "Spiegare le ore previste"}, "aggiunte": ["inviare il listino"]}
        a("put", u, json={"versione": 2, "titolo": "Offerta impresa", "operatore": "Impresa di Esempio", "dati": dati})
        t = estrai_testo(a("get", f"{u}/lettera?formato=odt"))
        self.assertIn("1. spiegare le ore previste", t)
        self.assertIn("2. trasmettere la dichiarazione di equivalenza", t)
        self.assertIn("3. inviare il listino", t)
        self.assertNotIn("4. ", t)
        self.assertIn("Impresa di Esempio", t)
        a("delete", u, 204)
        a("get", u, 404)

    def test_2_dati_del_progetto(self):
        a = self.c()
        self.sql("UPDATE contratti SET importo_base=100000, importo_sicurezza=3000 WHERE id=1")
        r = a("get", f"{U}/progetto?contratto_id=1")
        self.assertEqual((r["valori"]["importo"], r["valori"]["sicurezza"]), ("100000.00", "3000.00"))
        self.assertTrue(r["note"])
        pid = self.prezzario(a, [["Y1", "Voce con manodopera", "m", 10, 40, "Opere"], ["Y2", "Voce senza", "m", 5, None, "Opere"]], "Prezzi offerte")
        voci = {v["codice"]: v["id"] for v in a("get", f"/prezzari/voci?prezzario={pid}")["voci"]}
        b = a("post", "/bozze", 201, json={"titolo": "C", "prezzario_id": pid, "contratto_id": 1})
        a("put", f"/bozze/{b['id']}", json={"versione": 1, "titolo": "C", "voci": [{"voce_id": voci["Y1"], "quantita": "100"}, {"voce_id": voci["Y1"], "quantita": "10"}, {"voce_id": voci["Y2"], "quantita": "20"},
                                                                                       {"codice": "S1", "descrizione": "Ponteggi per la sicurezza", "um": "m", "prezzo": "7", "quantita": "10", "sicurezza": True}]})  # fmt: skip
        r = a("get", f"{U}/progetto?contratto_id=1&computo_tipo=bozza&computo_id={b['id']}")
        self.assertEqual(r["valori"], {"importo": "1200.00", "manodopera": "440.00", "sicurezza": "70.00"})
        self.assertIn("1 articoli", r["note"][0])
        self.assertEqual([(v["codice"], v["quantita"], v["manodopera_progetto"] and float(v["manodopera_progetto"])) for v in r["voci"]], [("Y1", "110", 40.0), ("Y2", "20", None)])
        self.assertEqual(a("get", f"{U}/progetto")["valori"], {})
        a("get", f"{U}/progetto?contratto_id=99999", 404)

    def test_3_permessi(self):
        admin = self.c()
        o = admin("post", U, 201, json={"titolo": "O", "contratto_id": 1, "dati": DATI})
        u, corpo = f"{U}/{o['id']}", {"versione": 1, "titolo": "O", "dati": DATI}
        admin("post", U, 404, json={"titolo": "O", "contratto_id": 99999})
        lettore, tecnico = self.c("lettore"), self.c("tecnico")
        lettore("get", u)
        lettore("get", f"{U}/progetto?contratto_id=1")
        for metodo, percorso in (("post", U), ("put", u), ("delete", u), ("get", f"{u}/modello"), ("get", f"{U}/modello"), ("post", f"{u}/importa"), ("get", f"{u}/prospetto"), ("get", f"{u}/lettera")):
            lettore(metodo, percorso, 403)
        tecnico("get", f"{u}/prospetto?formato=xlsx")
        tecnico("put", u, 403, json=corpo)
        tecnico("post", U, 403, json={"titolo": "O", "contratto_id": 1})
        tecnico("post", U, 201, json={"titolo": "Senza contratto"})
        self.c("admin", ALTRO)("get", u, 404)


if __name__ == "__main__":
    unittest.main()
