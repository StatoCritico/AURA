"""Promemoria della fine dei lavori (common/patrimonio/cantieri.py): i giorni e i contratti che dicono chi è il RUP; e i codici delle
sedi con gli ambiti da 10 in su (common/patrimonio/codici_sede.py)."""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from types import SimpleNamespace as N

from common.bim.codici import sede_uguale
from common.energia.codici import Sedi
from common.manutenzione.archivio import codice_nel_nome
from common.patrimonio import cantieri as C
from common.patrimonio import catasto_agenzia as CA
from common.patrimonio import codici_sede as CS

FINE = date(2026, 3, 1)


def comparse(aperture: list[int]) -> list[int]:
    """Giorni dalla scadenza in cui l'avviso compare, aprendo AURA nei giorni dati."""
    uscita, ultimo = [], None
    for n in aperture:
        oggi = FINE + timedelta(days=n)
        if C.da_mostrare(FINE, oggi, ultimo):
            uscita.append(n)
            ultimo = oggi
    return uscita


class Giorni(unittest.TestCase):
    def test_ogni_giorno(self):
        self.assertEqual(comparse(list(range(-5, 100))), [1, 2, 3, 30, 60, 90])

    def test_giorni_senza_aprire_aura(self):
        self.assertEqual(comparse([1, 5, 6, 40, 41, 59, 60]), [1, 5, 40, 60])  # quello del giorno 2-3 al 5, quello del 30 al 40
        self.assertEqual(comparse([200, 201, 210]), [200, 210])  # più avvisi persi: uno solo, poi il 210

    def test_arretrati(self):
        g = lambda n: FINE + timedelta(days=n)  # noqa: E731
        di = lambda n, visto=None: [(d - FINE).days for d in C.arretrati(FINE, g(n), None if visto is None else g(visto))]  # noqa: E731
        self.assertEqual([di(1), di(2), di(30), di(95)], [[], [1], [1, 2, 3], [1, 2, 3, 30, 60, 90]])
        self.assertEqual([di(65, 2), di(60, 30), di(61, 60)], [[3, 30, 60], [], []])

    def test_una_volta_al_giorno(self):
        self.assertEqual(comparse([0, 1, 1, 1, 2, 2]), [1, 2])


class Rup(unittest.TestCase):
    LEGAMI = [C.Legame(1, 10), C.Legame(2, 10), C.Legame(3, 10, 7), C.Legame(4, 11)]

    def di(self, oggetto, id_, sede, lavori):
        return C.contratti_di(oggetto, id_, sede, self.LEGAMI, set(lavori))

    def test_sede(self):
        self.assertEqual(self.di("sede", 10, 10, [2]), {2})  # i lavori vincono sugli altri contratti
        self.assertEqual(self.di("sede", 10, 10, []), set())  # gli altri contratti non dicono chi è il RUP dei lavori
        self.assertEqual(self.di("sede", 99, 99, [1]), set())

    def test_padiglione(self):
        self.assertEqual(self.di("padiglione", 7, 10, [1, 3]), {3})  # i lavori suoi
        self.assertEqual(self.di("padiglione", 7, 10, [1]), {1})  # il suo contratto non è di lavori: i lavori della sede
        self.assertEqual(self.di("padiglione", 8, 10, [1]), {1})  # senza un contratto suo: i lavori della sede
        self.assertEqual(self.di("padiglione", 8, 10, []), set())  # la manutenzione della sede non dice chi segue il cantiere


class Codici(unittest.TestCase):
    def test_ambito(self):
        for codice, ambito in (("1ABC", 1), ("9XYZ", 9), ("12AB", 1), ("12ABC", 12), ("99000", 99), ("1000", 1), ("10ABC", 10)):
            self.assertEqual(CS.ambito(codice), ambito, codice)
        for codice in ("0ABC", "02ABC", "1AB", "1ABCD", "123ABC", "ABC", "", None):
            self.assertIsNone(CS.ambito(codice), codice)

    def test_scritto_a_mano(self):
        for testo, codice in ((" 1 abc", "1ABC"), ("012ABC", "12ABC"), ("12 ABC", "12ABC"), ("01ABC", "1ABC"), ("012AB", "12AB"),
                              ("1 2ABC", None), ("1ABCD", None), ("1ABC001", None)):  # fmt: skip
            self.assertEqual(CS.scritto(testo), codice, testo)

    def test_sede_di_ambito(self):
        self.assertTrue(CA.e_sede_ambito("1XXX") and CA.e_sede_ambito("12XXX"))
        self.assertFalse(CA.e_sede_ambito("12XX") or CA.e_sede_ambito("XXX"))
        self.assertEqual(CA.codice_libero(12, "Nuovo", {"12NUA"}), "12NUB")

    def test_cartelle(self):
        codici = {"1ABC", "2ABC", "12ABC"}
        for nome, atteso in (("12ABC città", "12ABC"), ("d12ABC via", "12ABC"), ("t_12ABC", "12ABC"), ("12 ABC Ospedale", "12ABC"),
                             ("1 2ABC città", "2ABC"), ("1ABC-UPS0001", "1ABC"), ("d1ABC", "1ABC"), ("1ABCD", None), ("112ABC", None)):  # fmt: skip
            self.assertEqual(codice_nel_nome(nome, codici), atteso, nome)
        self.assertIsNone(codice_nel_nome("12ABC città", codici - {"12ABC"}))  # ambito 12 senza quella sede: non è 1ABC né 2ABC

    def test_riferimenti_di_energia(self):
        sedi = Sedi([N(id=i, codice=c, denominazione="", localita="", indirizzo="") for i, c in ((1, "2ABC"), (2, "12ABC"), (3, "12XXX"), (4, "12AB"))], {})
        self.assertEqual([sedi.id_da_codice(x) for x in ("12 ABC - nome", "2ABC", "1 2ABC", "12ab", "22ABC")], [2, 1, None, 4, None])
        self.assertEqual(sedi.di_ambito, {3: 12})

    def test_codici_bim(self):
        self.assertTrue(sede_uguale({"ambito": "12", "sede": "ABC"}, "12ABC") and sede_uguale({"sede": "ABC"}, "12ABC") and sede_uguale({"ambito": "12"}, "12ABC"))
        self.assertFalse(sede_uguale({"sede": "2ABC"}, "12ABC") or sede_uguale({"ambito": "1"}, "12ABC") or sede_uguale({"ambito": "2", "sede": "ABC"}, "12ABC"))


if __name__ == "__main__":
    unittest.main()
