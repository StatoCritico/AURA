"""Importazione da CSV in Energia (23/12/2026), dati inventati."""

import unittest
from datetime import datetime

from common.energia import importa as I
from common.energia import tabelle_csv as TC
from common.energia.importa_forniture import leggi_consumi
from common.patrimonio import fogli as F


def _leggi(testo: str, nome="prova.csv", codifica="utf-8-sig"):
    return I.leggi_fogli(testo.encode(codifica), nome)


def _importa(fogli):
    return [r for x in TC.importatori() if x.riconosce(fogli) for r in x.leggi(fogli)]


class FoglioCsv(unittest.TestCase):
    def test_foglio_salvato_in_csv(self):
        f = _leggi("Data;Numero;Codice;Migliaia;Testo\n05/03/2024;12,5;00123;1.234;città\n", codifica="cp1252")
        self.assertEqual(f["prova"][1], [datetime(2024, 3, 5), 12.5, "00123", 1234, "città"])

    def test_separatori(self):
        self.assertEqual(_leggi("a,b\n1,2\n")["prova"][1], [1, 2])
        self.assertEqual(_leggi('a\tb\n1\t"x\ny"\n')["prova"][1], [1, "x\ny"])

    def test_vuoto(self):
        with self.assertRaises(ValueError):
            _leggi("\n;;\n")


class CsvDiAura(unittest.TestCase):
    def test_etichette_e_nomi_tecnici(self):
        for intestazione in ("tabella;sede;Descrizione;Data di redazione", "tabella;sede;descrizione;data_redazione"):
            r = _importa(_leggi(f"{intestazione}\nenergia_ape;1ABC;Edificio;05/03/2024\n"))
            self.assertEqual(len(r), 1)
            self.assertEqual({k: v for k, v in r[0].valori.items() if v}, {"sede_codice": "1ABC", "descrizione": "Edificio", "data_redazione": "05/03/2024"})
            self.assertEqual(r[0].chiave, ("sede_id", "descrizione", "data_redazione"))

    def test_zeri_iniziali_e_colonna_sconosciuta(self):
        r = _importa(_leggi("tabella;Vettore;Codice del punto;Altro\nenergia_contatori;Gas;00001234567890;x\n"))[0]
        self.assertEqual(r.valori["codice"], "00001234567890")
        self.assertIn("altro", r.avvisi[0])

    def test_modelli_si_rileggono_senza_colonne_ignote(self):
        for t in TC.CHIAVI:
            titoli = TC.titoli(t)
            r = _importa(I.leggi_fogli(F.scrivi("csv", titoli, [[t] + ["1"] * (len(titoli) - 1)]), "m.csv"))
            self.assertEqual((len(r), r[0].avvisi), (1, []), t)
            self.assertLessEqual(set(r[0].chiave) - {"sede_id"}, set(r[0].valori), t)

    def test_consumi(self):
        letti = leggi_consumi(_leggi("tabella;vettore;codice;anno;mese;consumo;costo\nenergia_consumi;Gas;00001234567890;2024;3;1.234,5;10\n"
                                     "energia_consumi;Vento;1;2024;3;1;1\n"))  # fmt: skip
        self.assertEqual([(r.codice, r.anno, r.mese, r.valori) for r in letti.righe], [("00001234567890", 2024, 3, {"consumo": 1234.5, "costo": 10.0})])
        self.assertEqual(len(letti.avvisi), 1)


if __name__ == "__main__":
    unittest.main()
