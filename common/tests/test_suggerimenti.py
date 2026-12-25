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

    def test_cognome_prima(self):
        for nome, email, atteso in (("Maria Rossi", "maria.rossi@ente.it", "Rossi Maria"), ("Rossi Maria", "maria.rossi@ente.it", "Rossi Maria"),
                                    ("Ing. Maria De Rossi", "maria.derossi2@ente.it", "De Rossi Maria"), ("DE ROSSI Maria", None, "DE ROSSI Maria"),
                                    ("Maria ROSSI", None, "ROSSI Maria"), ("Rossi, Maria", None, "Rossi Maria"), ("Rossi Maria", None, "Rossi Maria"),
                                    ("Nicolò D'Alò", "nicolo.dalo@ente.it", "D'Alò Nicolò"), ("admin", None, "admin")):  # fmt: skip
            self.assertEqual(S.cognome_prima(nome, email), atteso)

    def test_scegli_persone(self):
        p = [("m1", "Maria Rossi", "maria.rossi@x.it"), ("m2", "Rosa Bianchi", "rosa.bianchi@x.it"), ("m3", "Bruno Verdi", "bruno.verdi@x.it"),
             ("m4", None, None), ("m1", "doppio", None), (None, "senza", None)]  # fmt: skip
        self.assertEqual(S.scegli_persone("", p)[0], ["m2", "m4", "m1", "m3"])  # in ordine di cognome
        voci, nomi = S.scegli_persone("ros", p)
        self.assertEqual((voci, nomi["m1"]), (["m1", "m2"], "Rossi Maria"))  # prima il cognome, poi il nome
        self.assertEqual(S.scegli_persone("verdi br", p)[0], ["m3"])
        self.assertEqual(S.scegli_persone("m3", p)[0], ["m3"])  # anche dal nome utente
        self.assertEqual(S.scegli_persone("ossi", p)[0], [])

    def test_unisci(self):
        self.assertEqual(S.unisci("ros", ["Maria Rossi", "rossi mario", None, " "], ["ROSSI MARIO", "Ross & C."]), ["Ross & C.", "rossi mario", "Maria Rossi"])
        self.assertEqual(len(S.unisci("a", [f"a{i}" for i in range(99)], ["a" * 300])), S.MASSIMO)


if __name__ == "__main__":
    unittest.main()
