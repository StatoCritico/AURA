"""Versione generale: valori propri dell'ente presi dal profilo (migrazione 0118) o dall'ambiente,
con valori generici quando mancano."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common.dati_ente import modelli as N  # noqa: E402
from common.patrimonio import allinea, mappa, province  # noqa: E402


class ProfiloTerritorioTest(unittest.TestCase):
    def test_riquadro_e_territorio(self):
        vuoto = SimpleNamespace(mappa_riquadro_json=None, territorio=None)
        self.assertEqual(mappa.riquadro_ente(vuoto), mappa.RIQUADRO_ITALIA)
        self.assertEqual(mappa.territorio_ente(vuoto), "Territorio")
        e = SimpleNamespace(mappa_riquadro_json=[["43.7", 11.4], [44.8, 12.85]], territorio=" Romagna ")
        self.assertEqual(mappa.riquadro_ente(e), [[43.7, 11.4], [44.8, 12.85]])
        self.assertEqual(mappa.territorio_ente(e), "Romagna")
        for sbagliato in ([[1, 2]], [[1, 2], [3]], "x", [[None, 1], [2, 3]]):
            self.assertEqual(mappa.riquadro_ente(SimpleNamespace(mappa_riquadro_json=sbagliato)), mappa.RIQUADRO_ITALIA)
        self.assertNotIn("Romagna", mappa.AGENTE)

    def test_codice_fiscale_predefinito(self):
        with mock.patch.dict(os.environ, {"PATRIMONIO_CF_ENTE": ""}):
            self.assertEqual(allinea.cf_predefinito(None), "")
            self.assertEqual(allinea.cf_predefinito(SimpleNamespace(codice_fiscale=" 01234567890 ")), "01234567890")
        with mock.patch.dict(os.environ, {"PATRIMONIO_CF_ENTE": "09876543210, 01234567890"}):
            self.assertEqual(allinea.cf_predefinito(SimpleNamespace(codice_fiscale=None)), "09876543210")
            self.assertEqual(allinea.cf_predefinito(SimpleNamespace(codice_fiscale="11111111111")), "11111111111")

    def test_etichette_delle_categorie(self):
        self.assertEqual(N._etichette_categorie("a=Alluvione; X=Nuova; R= ;L=Lavori pubblici"),
                         {"A": "Alluvione", "L": "Lavori pubblici"})  # fmt: skip
        self.assertEqual(N._etichette_categorie(""), {})

    def test_tutte_le_province(self):
        self.assertEqual(len(province.PROVINCE), 107)
        self.assertEqual((province.PROVINCE["RM"], province.PROVINCE["FC"]), ("Roma", "Forli'-Cesena"))


if __name__ == "__main__":
    unittest.main()
