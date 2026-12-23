"""Ambito riconosciuto nei testi di un file (common/patrimonio/sede_ambito.py): dati inventati."""

import unittest
from types import SimpleNamespace as N

from common.patrimonio.sede_ambito import Ambiti


class Riconoscimento(unittest.TestCase):
    def setUp(self):
        ambiti = [N(id=10 * n, numero=n, nome=nome) for n, nome in ((1, "Nord"), (2, "Sud"), (3, "Mare"))]
        comuni = [N(denominazione=d, provincia=p, ambito_id=a) for d, p, a in (
            ("Altavilla", "AA", 10), ("Collefiorì", "AA", 20), ("Santarena di Sotto", "AA", 20), ("Portomare-Lido Blu", "BB", 30),
            ("Mercato Vecchio", "BB", 30), ("Fiumebianco sul Rio", "AA", 10), ("Fiumebianco al Monte", "AA", 20))]  # fmt: skip
        self.a = Ambiti(ambiti, comuni)

    def numero(self, *testi, colonna=None):
        a = self.a.riconosci(testi, colonna)
        return a.numero if a else None

    def test_comune_nel_testo(self):
        self.assertEqual(self.numero("OSPEDALE DI ALTAVILLA"), 1)
        self.assertEqual(self.numero("COLLEFIORI' area ex caserma"), 2)  # accento scritto con l'apostrofo
        self.assertEqual(self.numero("Casa Portomare"), 3)  # basta l'inizio del nome
        self.assertEqual(self.numero("CASA NUOVA", "VIA ALTAVILLA N. 38 COLLEFIORI"), 2)  # la via non è il comune
        self.assertEqual(self.numero("Fiumebianco sul Rio"), 1)

    def test_non_si_indovina(self):
        for t in ("Mercato coperto", "Fiumebianco", "Altavilla e Collefiorì", "Altavillese", "", "Via Altavilla 3"):
            self.assertIsNone(self.numero(t), t)
        self.assertEqual(self.numero("Altavilla e Collefiorì", "Altavilla"), 1)  # testo seguente

    def test_colonna_ambito(self):
        for colonna, atteso in ((2, 2), ("3", 3), ("Mare", 3), ("Ambito Nord", 1), ("BB", 3), ("AA", None), ("AA-BB", None), (None, None)):
            self.assertEqual(self.numero("Sede", colonna=colonna), atteso, colonna)
        self.assertEqual(self.numero("Altavilla", colonna="Sud"), 1)  # il comune prevale


if __name__ == "__main__":
    unittest.main()
