"""AURA, modelli Excel (common/foglio.py).
    python -m pytest common/tests/test_foglio.py
"""

from __future__ import annotations

import copy
import io
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]

import openpyxl  # noqa: E402

from common import foglio as F  # noqa: E402
from common.modelli import DatiBozza, ModelloNonValido, Valutazione, errore_formato, leggi_modello  # noqa: E402
from foglio_finto import modello  # noqa: E402

VALORI = {"oggetto_contratto": "=1+1 <Lavori> & «prova»\x07", "operatore_denominazione": "Alfa", "totale": "1.234,50",
          "ribasso": "21,2", "data_adozione": "2026-12-22",
          "acconti": [{"data": "2026-01-31", "importo": "100,10"}, {"data": "2026-02-28", "importo": "50"}]}  # fmt: skip


def libro(dati: bytes, **k):
    return openpyxl.load_workbook(io.BytesIO(dati), **k)


class Fogli(unittest.TestCase):
    def _valuta(self, valori=None, risposte=None, d=None):
        return Valutazione(leggi_modello(d or modello()),
                           DatiBozza(risposte={"ha_ribasso": True} if risposte is None else risposte,
                                     valori=VALORI if valori is None else valori))  # fmt: skip

    def test_celle_tipizzate_formule_e_formati(self):
        b = libro(F.compila(self._valuta()))
        f = b["Conto"]
        self.assertEqual(f["B1"].value, "=1+1 <Lavori> & «prova»")
        self.assertEqual(f["B1"].data_type, "s")  # il testo di chi compila non diventa mai una formula
        self.assertEqual(f["B2"].value, "=1234.50+0")
        self.assertEqual((f["B3"].value, f["B3"].number_format), (0.212, "0.000%"))
        self.assertEqual(f["B4"].value, "=B2*(1-B3)")  # le formule del file restano
        self.assertEqual(f["B6"].value, datetime(2026, 12, 22))
        self.assertEqual([f[c].value for c in ("B10", "B11", "B12")], [100.10, 50, None])
        self.assertEqual(b["Altro foglio"]["C7"].value, "Data: 22/12/2026")
        self.assertEqual(b["Altro foglio"]["A1"].value, "resta com'è")

    def test_dati_mancanti_si_vedono(self):
        f = libro(F.compila(self._valuta({}, {})))["Conto"]
        self.assertEqual(f["B1"].value, "[[oggetto_contratto]]")
        self.assertEqual(f["B2"].value, "=NA()+0")
        self.assertEqual(f["B3"].value, "=0")  # caso predefinito

    def test_righe_oltre_il_massimo(self):
        valori = {**VALORI, "acconti": [{"data": "2026-01-31", "importo": "1"}] * 4}
        with self.assertRaisesRegex(F.FoglioNonValido, "posto per 3 righe, ce ne sono 4"):
            F.compila(self._valuta(valori))

    def test_risultati_delle_formule(self):
        xlsx = F.compila(self._valuta())
        calcolato = libro(xlsx)
        calcolato["Conto"]["B4"] = 972.79
        calcolato["Conto"]["B5"] = "Netto euro 972,79"
        calcolato["Conto"]["B2"] = "#N/A"
        uscita = io.BytesIO()
        calcolato.save(uscita)
        finale = F.con_risultati(xlsx, uscita.getvalue())
        self.assertEqual(libro(finale)["Conto"]["B4"].value, "=B2*(1-B3)")
        v = libro(finale, data_only=True)["Conto"]
        self.assertEqual((v["B4"].value, v["B5"].value, v["B2"].value), (972.79, "Netto euro 972,79", "#N/A"))

    def test_controlli_del_modello(self):
        def errori(cambia):
            d = copy.deepcopy(modello())
            cambia(d)
            with self.assertRaises(ModelloNonValido) as e:
                leggi_modello(d)
            return " ".join(e.exception.errori)

        self.assertIn("'inesistente'", errori(lambda d: d["foglio"]["celle"].update(B1="{{inesistente}}")).replace("{{", "'").replace("}}", "'"))
        self.assertIn("non ha il foglio", errori(lambda d: d["foglio"]["celle"].update({"Manca!A1": "x"})))
        self.assertIn("non valida", errori(lambda d: d["foglio"]["celle"].update({"1A": "x"})))
        self.assertIn("base64", errori(lambda d: d["foglio"].update(contenuto="???")))
        self.assertIn("non è un foglio Excel", errori(lambda d: d["foglio"].update(contenuto="YWJj")))
        self.assertIn("nessun capoverso", errori(lambda d: d["fasi"][3]["sezioni"][0]["capoversi"][0].update(testo="oggi")))
        self.assertIn("sottocampo", errori(lambda d: d["foglio"]["elenchi"][0]["colonne"].update(C="nota")))

    def test_percentuale(self):
        for buono in ("21,2", "21.215", "0,5%", "100", "0"):
            self.assertIsNone(errore_formato("percentuale", buono), buono)
        for cattivo in ("101", "-1", "abc", "NaN"):
            self.assertIsNotNone(errore_formato("percentuale", cattivo), cattivo)
        self.assertIn("Ribasso 21,215%", self._valuta({**VALORI, "ribasso": "21.215 %"}).testo())


if __name__ == "__main__":
    unittest.main()
