"""Congruità dell'offerta (common/contabilita/congruita.py, congruita_foglio.py). Importi inventati, conti rifatti a mano.

    python -m unittest common.tests.test_contabilita_congruita
"""

from __future__ import annotations

import io
import unittest
from decimal import Decimal as D

from openpyxl import load_workbook

from common.contabilita import congruita as C
from common.contabilita import congruita_foglio as F
from common.contabilita.disciplinare_word import lettera
from common.contabilita.documenti import xlsx
from common.odt import estrai_testo, nuovo_odt

PROGETTO = {"importo": "100000", "manodopera": "40000", "sicurezza": "3000", "spese_generali": "15", "utile": "10"}


def dati(offerta=None, progetto=None, **k):
    return {"natura": "lavori", "progetto": {**PROGETTO, **(progetto or {})}, "offerta": offerta or {}, **k}


def codici(r):
    return {a["codice"] for a in r["avvisi"]}, {s["codice"] for s in r["spiegazioni"]}


class Conto(unittest.TestCase):
    def test_base_del_ribasso(self):
        for base, atteso in ((C.CON_MANODOPERA, "80000.00"), (C.SENZA_MANODOPERA, "88000.00")):
            r = C.calcola(dati({"ribasso": "20", "base_ribasso": base}))
            self.assertEqual(r["importo_dal_ribasso"], D(atteso))
        self.assertEqual(r["ribasso_effettivo"], D("12.00"))
        self.assertIsNone(C.calcola(dati({"ribasso": "20", "base_ribasso": C.SENZA_MANODOPERA}, {"manodopera": None}))["importo_dal_ribasso"])

    def test_conto_economico(self):
        o = {"ribasso": "20", "manodopera": "36000", "oneri_sicurezza": "1000", "materiali": "25000", "noli": "4000", "subappalti": "0", "altri_costi": "500", "spese_generali": "8000", "utile": "5500"}
        r = C.calcola(dati(o))
        c = r["conto"]
        self.assertEqual((c["ricavo"], c["costi"], c["residuo"], c["utile"], c["completo"], c["totale_contratto"]), (D("80000.00"), D("66500"), D("13500.00"), D("5500.00"), True, D("83000.00")))
        self.assertEqual((c["residuo_percentuale"], c["residuo_sui_costi"]), (D("16.88"), D("20.30")))
        # progetto: 100000 / (1,15 × 1,10) = 79051,38; restano 20948,62, il 26,5% dei costi
        self.assertEqual((c["progetto"]["costi"], c["progetto"]["residuo"], c["progetto"]["residuo_sui_costi"]), (D("79051.38"), D("20948.62"), D("26.50")))
        self.assertEqual(codici(r), ({"manodopera", "residuo"}, {"manodopera", "residuo", "minimi"}))
        riga = next(x for x in r["righe"] if x["voce"] == "Manodopera")
        self.assertEqual((riga["differenza"], riga["scostamento"]), (D("-4000"), D("-10.00")))

    def test_dati_che_mancano_si_dicono(self):
        r = C.calcola(dati({"ribasso": "20", "manodopera": "40000"}))
        self.assertFalse(r["conto"]["completo"])
        self.assertIn("Materiali", r["conto"]["mancano"])
        self.assertIn("manca_oneri_sicurezza", codici(r)[0])
        self.assertIn("costi", codici(r)[1])
        vuoto = C.calcola({})
        self.assertEqual((vuoto["conto"]["ricavo"], vuoto["conto"]["residuo"], vuoto["ribasso_effettivo"]), (None, None, None))
        # servizi intellettuali e forniture senza posa: l'art. 108, c. 9, non li chiede
        self.assertFalse({"manca_manodopera", "manca_oneri_sicurezza"} & codici(C.calcola({"natura": "fornitura"}))[0])

    def test_costi_oltre_il_ricavo_e_utile_negativo(self):
        r = C.calcola(dati({"ribasso": "50", "manodopera": "40000", "materiali": "20000", "oneri_sicurezza": "500"}))
        self.assertEqual(r["conto"]["residuo"], D("-10500.00"))
        self.assertIn("costi_oltre", codici(r)[1])
        r = C.calcola(dati({"ribasso": "10", "manodopera": "40000", "materiali": "40000", "oneri_sicurezza": "500", "noli": "0", "subappalti": "0", "altri_costi": "0", "spese_generali": "12000"}))
        self.assertEqual(r["conto"]["utile"], D("-2500.00"))
        self.assertIn("utile", codici(r)[1])

    def test_importo_che_non_torna_con_il_ribasso(self):
        r = C.calcola(dati({"ribasso": "20", "importo": "88000"}))
        a = next(x for x in r["avvisi"] if x["codice"] == "importo")
        self.assertIn("8.000,00", a["messaggio"])
        self.assertIn("senza manodopera", a["messaggio"])  # dice quale base farebbe tornare il conto
        self.assertEqual(r["conto"]["ricavo"], D("88000"))

    def test_manodopera_maggiore_non_chiede_spiegazioni(self):
        a, s = codici(C.calcola(dati({"ribasso": "5", "manodopera": "42000"})))
        self.assertIn("manodopera_maggiore", a)
        self.assertNotIn("manodopera", s)

    def test_minimi_e_squadra(self):
        squadra = [{"qualifica": "Operaio comune", "ore": "1000", "costo": "24,50", "riferimento": "26.10"}, {"qualifica": "Specializzato", "ore": "400", "costo": "32"}]
        r = C.calcola(dati({"ribasso": "10", "manodopera": "40000"}, squadra=squadra))
        self.assertEqual((r["squadra"]["totale"], r["squadra"]["ore"]), (D("37300.00"), D("1400")))
        self.assertEqual([x["sotto_riferimento"] for x in r["squadra"]["righe"]], [True, None])
        a, s = codici(r)
        self.assertLessEqual({"minimi", "minimi_non_verificati", "squadra"}, a)
        self.assertIn("Specializzato", next(x["messaggio"] for x in r["avvisi"] if x["codice"] == "minimi_non_verificati"))
        self.assertLessEqual({"minimi", "squadra"}, s)

    def test_voci(self):
        voci = [{"codice": "Y1", "quantita": "10", "prezzo_progetto": "100", "manodopera_progetto": "40", "prezzo_offerto": "80", "manodopera": "30", "materiali": "35", "noli": "5", "sicurezza": "1",
                 "spese_generali": "6", "utile": "3"},
                {"codice": "Y2", "quantita": "2", "prezzo_progetto": "50", "manodopera_progetto": "10", "prezzo_offerto": "45", "manodopera": "5", "materiali": "30"}]  # fmt: skip
        r = C.calcola(dati({"ribasso": "10"}, voci=voci))
        self.assertEqual([(x["ribasso"], x["somma_parti"], x["differenza"], x["importo"]) for x in r["voci"]["righe"]],
                         [(D("20.00"), D(80), D(0), D("800.00")), (D("10.00"), D(35), D(10), D("90.00"))])  # fmt: skip
        self.assertEqual((r["voci"]["totale"], r["voci"]["manodopera"], r["voci"]["completo"]), (D("890.00"), D("310.00"), True))
        self.assertIn("Y2", next(x["messaggio"] for x in r["avvisi"] if x["codice"] == "voci"))
        self.assertIn("Y1", next(x["messaggio"] for x in r["avvisi"] if x["codice"] == "voci_manodopera"))

    def test_mai_un_giudizio(self):
        r = C.calcola(dati({"ribasso": "60", "importo": "1", "manodopera": "0", "oneri_sicurezza": "0", "materiali": "90000"}, squadra=[{"ore": "1", "costo": "1", "riferimento": "20"}]))
        tutto = str(r).replace(C.AVVERTENZA, "").lower()
        for parola in ("anomal", "congru", "da escludere", "inaffidabile"):
            self.assertNotIn(parola, tutto)

    def test_numeri_sbagliati(self):
        for o, p in (({"ribasso": "x"}, None), ({"ribasso": "120"}, None), ({"manodopera": "-1"}, None), ({}, {"manodopera": "100001"})):
            with self.assertRaises(ValueError):
                C.calcola(dati(o, p))

    def test_ccnl(self):
        for a, b, atteso in (("F012", "f012", False), ("F012", "X999", True), ("F012", "", False)):
            self.assertEqual("ccnl" in codici(C.calcola(dati({"ccnl": a, "ccnl_progetto": b})))[1], atteso)

    def test_progetto_da_contratto_e_computo(self):
        c = {"importo_base": D(100), "importo_sicurezza": D(5), "importo_manodopera": None}
        r = C.progetto_da(c)
        self.assertEqual(r["valori"], {"importo": D(100), "sicurezza": D(5)})
        self.assertIn("comprende la sicurezza", r["note"][0])
        r = C.progetto_da(c, {"manodopera": D(30), "senza_manodopera": 2}, D(210), D(10))
        self.assertEqual(r["valori"], {"importo": D(200), "sicurezza": D(10), "manodopera": D(30)})
        self.assertTrue(r["fonti"]["importo"].startswith("Computo"))
        self.assertIn("2 articoli", r["note"][0])


class Fogli(unittest.TestCase):
    DATI = dati({"ribasso": "20", "manodopera": "36000", "ccnl": "=F012"}, voci=[{"codice": "Y1", "descrizione": "Voce", "um": "m", "quantita": "10.5", "prezzo_progetto": "100"}],
                squadra=[{"qualifica": "Operaio", "ore": "10", "costo": "25.55"}])  # fmt: skip

    def test_modello_andata_e_ritorno(self):
        b = F.modello(self.DATI, "Gara di prova", "Impresa di Esempio", "Azienda USL di Esempio")
        r = F.leggi(b)
        self.assertEqual((r["operatore"], r["progetto"]["importo"], r["offerta"]["ribasso"], r["offerta"]["ccnl"], r["avvisi"]), ("Impresa di Esempio", "100000", "20", "=F012", []))
        self.assertEqual({k: v for k, v in r["voci"][0].items() if v}, {"codice": "Y1", "descrizione": "Voce", "um": "m", "quantita": "10.5", "prezzo_progetto": "100"})
        self.assertEqual((len(r["voci"]), r["squadra"][0]["costo"]), (1, "25.55"))
        self.assertEqual(load_workbook(io.BytesIO(b))["Dati"]["C24"].data_type != "f", True)
        # compilato dall'operatore, con le colonne delle voci in un altro ordine
        wb = load_workbook(io.BytesIO(b))
        ws = wb["Dati"]
        for riga in ws.iter_rows(max_col=3):
            if riga[0].value == "offerta.materiali":
                riga[2].value = 25000.1
        v = wb["Voci"]
        v.insert_cols(1)
        b = io.BytesIO()
        wb.save(b)
        r = F.leggi(b.getvalue())
        self.assertEqual((r["offerta"]["materiali"], r["voci"][0]["codice"]), ("25000.1", "Y1"))

    def test_fogli_sbagliati(self):
        with self.assertRaisesRegex(F.FoglioNonValido, "non è un foglio"):
            F.leggi(b"x")
        wb = load_workbook(io.BytesIO(F.modello()))
        for riga in wb["Dati"].iter_rows(max_col=3):
            if riga[0].value == "offerta.ribasso":
                riga[2].value = "venti"
        b = io.BytesIO()
        wb.save(b)
        with self.assertRaisesRegex(F.FoglioNonValido, "Ribasso offerto"):
            F.leggi(b.getvalue())
        del wb["Dati"]
        b = io.BytesIO()
        wb.save(b)
        with self.assertRaisesRegex(F.FoglioNonValido, "Manca il foglio"):
            F.leggi(b.getvalue())

    def test_prospetto(self):
        doc = F.prospetto(self.DATI, C.calcola(self.DATI), "Gara", None, [("CIG", "Z")], "Azienda USL di Esempio")
        testi = " ".join(str(c) for r in load_workbook(io.BytesIO(xlsx(doc))).active.iter_rows(values_only=True) for c in r if c is not None)
        for x in ("Confronto fra progetto e offerta", "36000", "non giudica l'offerta", "Costi non dichiarati"):
            self.assertIn(x, testi)

    def test_lettera(self):
        r = C.calcola(self.DATI)
        t = estrai_testo(lettera(nuovo_odt(["Carta", "{{dispositivo}}"]), C.lettera(self.DATI, "Lavori di prova", "Impresa <A>", r["spiegazioni"], 10, [("CIG", "Z")])))
        for x in ("Carta", "BOZZA", "Spett.le Impresa <A>", "Oggetto: Lavori di prova", "CIG: Z", "1. dimostrare", "entro 10 giorni", "minimi inderogabili", "non anticipa alcuna valutazione", "Il RUP"):
            self.assertIn(x, t)


if __name__ == "__main__":
    unittest.main()
