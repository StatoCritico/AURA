"""Completamento delle colonne di testo (common/patrimonio/suggerimenti.py)."""

import unittest

from common.patrimonio import suggerimenti as S
from common.patrimonio.tabelle import MODELLI


class Suggerimenti(unittest.TestCase):
    def test_elenchi(self):
        for tabella, campo, atteso in (("pi_gruppo", "utente", S.UTENTI), ("pi_gruppo", "nome", S.PERSONE), ("sedi", "denominazione", None)):
            self.assertEqual(S.elenco_di(tabella, campo), atteso, (tabella, campo))
        for tabella, campo in S._PRECISE:
            self.assertIn(campo, MODELLI[tabella].__table__.columns)
        colonne = {c.name for m in MODELLI.values() for c in m.__table__.columns}
        self.assertEqual({c for c in S._COLONNE if c not in colonne}, set())  # niente nomi che non esistono

    def test_unisci(self):
        self.assertEqual(S.unisci("ros", ["Maria Rossi", "rossi mario", None, " "], ["ROSSI MARIO", "Ross & C."]), ["Ross & C.", "rossi mario", "Maria Rossi"])
        self.assertEqual(len(S.unisci("a", [f"a{i}" for i in range(99)], ["a" * 300])), S.MASSIMO)


if __name__ == "__main__":
    unittest.main()
