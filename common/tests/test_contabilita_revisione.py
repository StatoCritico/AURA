"""Revisione dei prezzi: tabella B dell'allegato II.2-bis, testo originario, diminuzione, dati mancanti."""

import unittest

from common.contabilita.numeri import d, euro
from common.contabilita.revisione import DatiNonValidi, calcola

UN_INDICE = [{"nome": "Edilizia", "base": "100", "periodo": ["107", "109"]}]


def dati(**altri):
    return {"importo_periodo": "100000", "soglia": "3", "quota": "90", "solo_eccedenza": True, "indici": UN_INDICE, **altri}


class Revisione(unittest.TestCase):
    def test_tabella_b(self):
        r = calcola(dati())
        self.assertEqual((r["variazione"], r["supera"], r["revisione"]), ("0.0800", True, "4500.00"))  # 100.000 × 0,9 × 0,05

    def test_intera_variazione_e_diminuzione(self):
        self.assertEqual(calcola(dati(soglia="5", quota="80", solo_eccedenza=False))["revisione"], "6400.00")
        r = calcola(dati(indici=[{"nome": "x", "base": "100", "periodo": ["92"]}]))
        self.assertEqual(r["revisione"], "-4500.00")

    def test_entro_la_soglia(self):
        r = calcola(dati(indici=[{"nome": "x", "base": "100", "periodo": ["103"]}]))
        self.assertEqual((r["supera"], d(r["revisione"])), (False, 0))

    def test_media_ponderata(self):
        r = calcola(dati(indici=[{"nome": "a", "peso": "60", "base": "100", "periodo": ["110"]},
                                 {"nome": "b", "peso": "40", "base": "120", "periodo": ["120"]}]))  # fmt: skip
        self.assertEqual((r["indice_base"], r["indice_periodo"], r["variazione"]), ("100.000", "106.000", "0.0600"))  # 60 × 110/100 + 40 × 120/120

    def test_esempio_pubblicato(self):
        """BibLus: aggiudicazione giugno 2026, SAL di 50.000 euro, indice sintetico 104,88 → 846 euro."""
        self.assertEqual(calcola(dati(importo_periodo="50000", indici=[{"nome": "Is", "base": "100", "periodo": ["104.88"]}]))["revisione"], "846.00")

    def test_tabella_c(self):
        voci = [{"nome": "a", "peso": "50", "peso_sal": "100", "base": "100", "periodo": ["110"]}, {"nome": "b", "peso": "50", "base": "100", "periodo": ["100"]}]
        r = calcola(dati(metodo="C", indici=voci))
        self.assertEqual((r["variazione"], r["variazione_sal"], r["revisione"]), ("0.0500", "0.1000", "6300.00"))  # 100.000 × 0,9 × 0,07
        voci[0]["peso_sal"], voci[1]["peso_sal"] = "10", "90"  # il SAL cresce solo dell'1%
        r = calcola(dati(metodo="C", indici=voci))
        self.assertEqual((r["supera"], d(r["revisione"])), (False, 0))
        for x in ({"solo_eccedenza": False}, {"indici": UN_INDICE}, {"metodo": "Z"}):
            with self.subTest(x), self.assertRaises(DatiNonValidi):
                calcola(dati(**{"metodo": "C", "indici": voci, **x}))

    def test_dati_mancanti(self):
        for x in ({"importo_periodo": None}, {"solo_eccedenza": None}, {"indici": []}, {"indici": [{"nome": "a", "peso": "50", "base": "1", "periodo": ["1"]}]},
                  {"indici": [{"nome": "a", "base": "0", "periodo": ["1"]}]}, {"soglia": "abc"}):  # fmt: skip
            with self.subTest(x), self.assertRaises(DatiNonValidi):
                calcola(dati(**x))

    def test_numeri(self):
        self.assertEqual([str(d(x)) for x in ("1.234,56", "1,234.56", "0,5", "12.5", " € 3 ")], ["1234.56", "1234.56", "0.5", "12.5", "3"])
        self.assertEqual((euro(d("1234567.895")), euro(None)), ("1.234.567,90", ""))
        for x in ("abc", "NaN", True):
            with self.assertRaises(ValueError):
                d(x)


if __name__ == "__main__":
    unittest.main()
