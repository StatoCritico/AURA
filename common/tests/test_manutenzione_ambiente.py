"""Regole di AUA ed emissioni, scarichi e pozzi, acqua e legionella (common/manutenzione): confini esatti."""

from __future__ import annotations

import unittest
from datetime import date

from common.manutenzione import acqua as A
from common.manutenzione import emissioni as E
from common.manutenzione import scarichi as S
from common.manutenzione.base import RegolaViolata
from common.manutenzione.eventi import prima_scadenza


class Emissioni(unittest.TestCase):
    PRIMA = date(2018, 12, 19)

    def c(self, potenza, uso="altro uso", esercizio=PRIMA, aggregata=None):
        r = E.classifica(potenza, uso, esercizio, aggregata)
        return r["classificazione"], r["esistente"], r["termine_domanda"], r["termine_limiti"]

    def test_soglie_di_potenza(self):
        self.assertEqual(self.c(0.999)[0], "sotto 1 MW")
        self.assertEqual(self.c(1)[0], "medio impianto di combustione")
        self.assertEqual(self.c(49.999)[0], "medio impianto di combustione")
        self.assertTrue(self.c(50)[0].startswith("grande"))
        self.assertEqual(self.c(None), (None,) * 4)

    def test_termini_273_bis(self):
        self.assertEqual(self.c(5)[2:], (date(2028, 1, 1), date(2030, 1, 1)))  # fino a 5 MW compresi
        self.assertEqual(self.c(5.001)[2:], (date(2023, 1, 1), date(2025, 1, 1)))

    def test_esistente_o_nuovo(self):
        self.assertEqual(self.c(2)[1], "esistente")
        self.assertEqual(self.c(2, esercizio=date(2018, 12, 20))[1:], ("da verificare", None, None))
        self.assertEqual(self.c(2, esercizio=date(2018, 12, 21))[1:], ("nuovo", None, None))
        self.assertEqual(self.c(2, esercizio=None)[1:], (None, None, None))

    def test_termico_civile(self):
        self.assertEqual(self.c(2.999, E.CIVILE), ("medio impianto termico civile", "esistente", date(2028, 10, 31), date(2029, 1, 1)))
        self.assertEqual(self.c(3, E.CIVILE), ("medio impianto di combustione", "esistente", date(2028, 1, 1), date(2030, 1, 1)))
        self.assertEqual(self.c(0.9, E.CIVILE)[0], "sotto 1 MW")
        self.assertEqual(self.c(2, E.CIVILE, date(2027, 3, 1))[1:3], ("nuovo", date(2026, 12, 31)))  # 60 giorni prima

    def test_aggregata_solo_se_indicata(self):
        self.assertEqual(self.c(0.8)[0], "sotto 1 MW")
        self.assertEqual(self.c(3, aggregata=6)[3], date(2025, 1, 1))

    def test_comunicazione_delle_ore(self):
        atto = date(2025, 6, 1)
        self.assertEqual(E.comunicazione_ore(atto, "esistente", []), date(2027, 3, 1))
        self.assertEqual(E.comunicazione_ore(atto, "nuovo", []), date(2026, 3, 1))
        self.assertEqual(E.comunicazione_ore(atto, "esistente", [date(2027, 2, 27)]), date(2028, 3, 1))
        self.assertIsNone(E.comunicazione_ore(None, "nuovo", []))


class ScarichiPozzi(unittest.TestCase):
    def test_titolo(self):
        self.assertIn("sempre ammesso", S.titolo_richiesto("domestiche", "pubblica fognatura"))
        self.assertIn("verificare", S.titolo_richiesto("assimilate alle domestiche", "pubblica fognatura"))
        self.assertEqual(S.titolo_richiesto("industriali", "pubblica fognatura"), "autorizzazione (art. 124 c. 1)")
        self.assertEqual(S.titolo_richiesto("domestiche", "suolo"), "autorizzazione (art. 124 c. 1)")

    def test_giorno_mese(self):
        self.assertEqual(S.giorno_mese("31/1"), (31, 1))
        self.assertEqual(S.giorno_mese("29/02"), (29, 2))
        for errato in ("31/02", "00/05", "15/13", "gennaio"):
            with self.assertRaises(RegolaViolata):
                S.giorno_mese(errato)

    def test_primo_anno_scoperto(self):
        d = date(2026, 1, 20)
        self.assertIsNone(S.anno_scoperto(None, []))
        self.assertEqual(S.anno_scoperto(2024, []), 2024)
        self.assertEqual(S.anno_scoperto(None, [(2023, d), (2025, d)]), 2024)  # il buco conta
        self.assertEqual(S.anno_scoperto(2024, [(2024, d), (2025, None)]), 2025)


class Acqua(unittest.TestCase):
    def test_fasce(self):
        casi = {0: 0, 100: 0, 101: 1, 1000: 1, 1001: 2, 10000: 2, 10001: 3}
        for ufc, i in casi.items():
            self.assertEqual(A.fascia(ufc), A.FASCE[i], ufc)
        self.assertIsNone(A.fascia(None))

    def test_percentuali(self):
        self.assertIn("sotto il 30%", A.azioni(500, 29, 100, False))
        self.assertIn("dal 30% in su", A.azioni(500, 30, 100, False))  # la tabella tace sul 30% esatto: la più severa
        self.assertIn("se confermato, disinfezione", A.azioni(1000, 31, 100, False))
        self.assertIn("sotto il 20%", A.azioni(1001, 19, 100, False))
        self.assertTrue(A.azioni(1001, 20, 100, False).startswith("positivi dal 20% in su: disinfezione"))
        self.assertIn("nessun intervento", A.azioni(100, 0, 3, False))

    def test_casi_e_oltre_10000(self):
        self.assertTrue(A.azioni(0, 0, 3, True).startswith("verifica che le misure"))
        self.assertIn("nuovo prelievo; se confermato, disinfezione", A.azioni(1000, 1, 100, True))  # Tabella 5
        self.assertTrue(A.azioni(1001, 1, 100, True).startswith("disinfezione"))
        self.assertIn("sostituzione dei terminali", A.azioni(10001, 1, 100, False))

    def test_indicazione(self):
        i = A.indicazione(A.RETE, "A", False, [("calda", False, 50), ("calda", False, 400), ("fredda", False, 0), ("calda", True, 1)])
        self.assertIn("rischio molto elevato: Legionella rilevata", i)
        self.assertIn("Acqua calda (massimo 400 UFC/L, 1 su 2 oltre 100): positivi dal 30%", i)  # il campione del reparto a parte non conta
        self.assertIn("Acqua fredda (massimo 0 UFC/L, 0 su 1 oltre 100): nessun intervento", i)
        self.assertIn("non AURA", i)

    def test_indicazione_non_applicabile(self):
        c = [("calda", False, 5000)]
        for tipo, classe in ((A.RETE, "nessuna"), (A.RETE, "C"), ("piscina o vasca", "A")):
            i = A.indicazione(tipo, classe, False, c)
            self.assertNotIn("disinfezione", i)
            self.assertIn("non AURA", i)
        self.assertIsNone(A.indicazione(A.RETE, "A", False, [("calda", False, None)]))
        self.assertIn("mancano 1", A.indicazione(A.RETE, "A", False, [*c, ("calda", False, None)]))

    def test_periodicita_proposte(self):
        self.assertEqual(A.periodicita_proposta(A.RETE, False), (12, 6))
        self.assertEqual(A.periodicita_proposta(A.RETE, True), (12, 3))
        self.assertEqual(A.periodicita_proposta(A.TORRE, False), (12, 2))
        self.assertEqual(A.periodicita_proposta(A.RIUNITO, False), (12, 3))
        self.assertEqual(A.periodicita_proposta("piscina o vasca", False), (12, 6))

    def test_prima_scadenza(self):
        self.assertEqual(prima_scadenza([(None, "a"), (date(2027, 1, 2), "b"), (date(2027, 1, 1), "c")]), (date(2027, 1, 1), "c"))
        self.assertEqual(prima_scadenza([(None, "a")]), (None, None))


if __name__ == "__main__":
    unittest.main()
