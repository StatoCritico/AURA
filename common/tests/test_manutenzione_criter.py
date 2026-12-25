"""CRITER, F-gas, cabine e depositi (23/12/2026): soglie ai confini, cadenze, divieti e scadenze (funzioni pure)."""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace as N

from common.manutenzione import cabine_depositi as E
from common.manutenzione import criter as C
from common.manutenzione import fgas as G


def gen(tipo=C.GAS, kw="100", **k):
    base = {"potenza_kw": None if kw is None else D(kw), "potenza_elettrica_kw": None, "stato": "in esercizio", "installato_il": None,
            "cadenza_diversa_mesi": None, "manutenzione_mesi": None}  # fmt: skip
    return N(tipo=tipo, **(base | k))


def ctrl(giorno, tipo=C.EFFICIENZA):
    return N(data=date.fromisoformat(giorno), tipo=tipo)


class Criter(unittest.TestCase):
    def mesi(self, g, totale, **k):
        obbligato, f = C.regola(g, None if totale is None else D(totale), **k)
        return f.mesi if obbligato else obbligato

    def test_allegato_b_ai_confini(self):
        for tipo, totale, atteso in [
            (C.GAS, "10", False), (C.GAS, "10.01", 24), (C.GAS, "34.99", 24), (C.GAS, "35", 12), (C.GAS, "5000", 12),
            (C.LIQUIDO_SOLIDO, "10", False), (C.LIQUIDO_SOLIDO, "10.01", 12), (C.LIQUIDO_SOLIDO, "900", 12),
            (C.FRIGO, "12", False), (C.FRIGO, "12.01", 48), (C.FRIGO, "99.99", 48), (C.FRIGO, "100", 24),
            (C.PDC_MOTORE, "12", False), (C.PDC_MOTORE, "12.01", 48), (C.PDC_ASSORBIMENTO, "12.01", 24),
            (C.TELERISCALDAMENTO, "10", False), (C.TELERISCALDAMENTO, "10.01", 48),
        ]:  # fmt: skip
            with self.subTest(tipo=tipo, totale=totale):
                self.assertEqual(self.mesi(gen(tipo), totale), atteso)
        # cogeneratori: conta la potenza elettrica
        self.assertEqual(self.mesi(gen(C.COGENERATORE, potenza_elettrica_kw=D("49.99")), "900"), 48)
        self.assertEqual(self.mesi(gen(C.COGENERATORE, potenza_elettrica_kw=D(50)), "80"), 24)
        self.assertIsNone(self.mesi(gen(C.COGENERATORE), "900"))
        self.assertIsNone(self.mesi(gen(), None))
        # acqua calda sanitaria centralizzata: da 5 kW, ma non le pompe di calore
        self.assertEqual([self.mesi(gen(), x, acs=True) for x in ("4.99", "5")], [False, 24])
        self.assertIs(self.mesi(gen(C.FRIGO), "8", acs=True), False)

    def test_potenze_sommate(self):
        due = [gen(kw="20"), gen(kw="15"), gen(kw="200", stato="dismesso"), gen(kw=None)]
        self.assertEqual(C.potenza_totale(due), D(35))  # due caldaie da 20 e 15 kW: annuale, non biennale
        self.assertEqual(C.stato_generatore(due[0], [ctrl("2026-02-10")], D(35))["prossimo_controllo"], date(2027, 2, 10))
        self.assertIsNone(C.potenza_totale([gen(kw=None)]))
        # la caldaia porta il gruppo frigorifero da 80 kW oltre i 100 kW dell'impianto
        frigo = gen(C.FRIGO, "80")
        self.assertEqual(C.stato_generatore(frigo, [ctrl("2026-02-10")], D(80))["prossimo_controllo"], date(2030, 2, 10))
        self.assertEqual(C.stato_generatore(frigo, [ctrl("2026-02-10")], D(100))["prossimo_controllo"], date(2028, 2, 10))

    def test_generatori_a_gas_nuovi(self):
        g = gen(installato_il=date(2024, 2, 29))
        self.assertEqual(C.stato_generatore(g, [], D(30))["prossimo_controllo"], date(2028, 2, 29))  # 4 anni
        self.assertEqual(C.stato_generatore(g, [], D(35))["prossimo_controllo"], date(2026, 2, 28))  # 2 anni
        # il controllo della messa in esercizio non anticipa il primo; dopo, la cadenza parte dall'ultimo
        self.assertEqual(C.stato_generatore(g, [ctrl("2024-02-29")], D(30))["prossimo_controllo"], date(2028, 2, 29))
        self.assertEqual(C.stato_generatore(g, [ctrl("2028-03-10"), ctrl("2024-02-29")], D(30))["prossimo_controllo"], date(2030, 3, 10))
        # gasolio e gruppi frigoriferi: nessun periodo iniziale
        self.assertEqual(C.stato_generatore(gen(C.LIQUIDO_SOLIDO, installato_il=date(2026, 1, 31)), [], D(100))["prossimo_controllo"],
                         date(2027, 1, 31))  # fmt: skip

    def test_manutenzione_e_casi_senza_scadenza(self):
        g = gen(manutenzione_mesi=12)
        s = C.stato_generatore(g, [ctrl("2026-01-31", C.MANUTENZIONE), ctrl("2025-06-30", C.ENTRAMBI)], D(100))
        self.assertEqual((s["prossimo_controllo"], s["prossima_manutenzione"]), (date(2026, 6, 30), date(2027, 1, 31)))
        for s in (C.stato_generatore(gen(stato="dismesso"), [ctrl("2026-01-31")], D(100)),
                  C.stato_generatore(gen(), [ctrl("2026-01-31")], D(100), escluso=True),
                  C.stato_generatore(gen(kw="8"), [ctrl("2026-01-31")], D(8)), C.stato_generatore(gen(), [], D(100))):  # fmt: skip
            self.assertIsNone(s["prossimo_controllo"])
        s = C.stato_generatore(gen(cadenza_diversa_mesi=6), [ctrl("2026-08-31")], D(100))
        self.assertEqual((s["cadenza_mesi"], s["prossimo_controllo"]), (6, date(2027, 2, 28)))

    def test_invio(self):
        g = date(2026, 1, 1)
        self.assertEqual(C.invio_entro(C.EFFICIENZA, "positivo", g), date(2026, 4, 1))
        self.assertEqual(C.invio_entro(C.EFFICIENZA, "con raccomandazioni", g), date(2026, 1, 31))
        self.assertEqual(C.invio_entro(C.EFFICIENZA, "positivo", g, prescrizioni="x"), date(2026, 1, 31))
        self.assertIsNone(C.invio_entro(C.MANUTENZIONE, "positivo", g))
        self.assertEqual(C.invio_entro(C.MANUTENZIONE, "negativo", g), date(2026, 1, 31))


def app(gas="R-134a", kg="10", tipo=G.CONDIZIONAMENTO, **k):
    base = {"ermetica": False, "residenziale": False, "commutatore_esente": False, "rilevamento": False, "sotto_50": False,
            "stato": "in esercizio", "installata_il": None, "gwp": G.GAS[gas].gwp if gas in G.GAS else None}  # fmt: skip
    return N(gas=gas, carica_kg=None if kg is None else D(kg), tipo=tipo, **(base | k))


class Fgas(unittest.TestCase):
    def test_soglie_in_tonnellate(self):
        # GWP 1000: i kg sono le tonnellate
        for kg, mesi, con_rilevamento, obbligo in [
            ("4.999", None, None, False), ("5", 12, 24, False), ("49.999", 12, 24, False), ("50", 6, 12, False),
            ("499.999", 6, 12, False), ("500", 3, 6, True), ("5000", 3, 6, True),
        ]:  # fmt: skip
            with self.subTest(kg=kg):
                a = app("altro", kg, gwp=D(1000))
                self.assertEqual((G.calcola(a).mesi, G.calcola(a).rilevamento_obbligatorio), (mesi, obbligo))
                self.assertEqual(G.calcola(app("altro", kg, gwp=D(1000), rilevamento=True)).mesi, con_rilevamento)

    def test_ermetiche_e_residenziali(self):
        self.assertEqual([G.calcola(app("altro", kg, gwp=D(1000), ermetica=True)).mesi for kg in ("5", "9.999", "10")], [None, None, 12])
        self.assertEqual([G.calcola(app("R-1234yf", kg, ermetica=True)).mesi for kg in ("1.999", "2")], [None, 12])
        # 2,9 kg di R-404A = 11,4 t: solo in un edificio residenziale è esente, sotto 3 kg
        self.assertEqual(G.calcola(app("R-404A", "2.9", ermetica=True)).mesi, 12)
        self.assertIsNone(G.calcola(app("R-404A", "2.999", ermetica=True, residenziale=True)).mesi)
        self.assertEqual(G.calcola(app("R-404A", "3", ermetica=True, residenziale=True)).mesi, 12)
        self.assertEqual(G.calcola(app("R-404A", "2.9", residenziale=True)).mesi, 12)  # non ermetica: niente esenzione

    def test_gas_insaturi_e_miscele(self):
        casi = [("0.999", None), ("1", 12), ("9.999", 12), ("10", 6), ("99.999", 6), ("100", 3)]
        self.assertEqual([G.calcola(app("R-1234yf", kg)).mesi for kg, _ in casi], [m for _, m in casi])
        self.assertTrue(G.calcola(app("R-1234yf", "100")).rilevamento_obbligatorio)
        self.assertFalse(G.calcola(app("R-1234yf", "99.999")).rilevamento_obbligatorio)
        # esempio dell'agenzia federale tedesca: 1,4 kg di R-455A = 1,06 kg di gas insaturo e 0,2 t: controllo dovuto
        c = G.calcola(app("R-455A", "1.4"))
        self.assertEqual((round(c.kg2, 2), round(c.co2eq1, 1), c.mesi), (D("1.06"), D("0.2"), 12))
        self.assertIsNone(G.calcola(app("R-455A", "1.3")).mesi)
        # 20 kg di R-513A: 12,6 t (12 mesi) ma 11,2 kg di R-1234yf: ogni 6
        self.assertEqual(G.calcola(app("R-513A", "20")).mesi, 6)

    def test_commutatori(self):
        def c(kg, **k):
            return G.calcola(app("SF6", kg, tipo=G.COMMUTATORE, **k))
        self.assertEqual([c(x).mesi for x in ("5.999", "6")], [None, 6])  # 6 kg di SF6 = 145,8 t
        self.assertIsNone(c("30", commutatore_esente=True).mesi)
        self.assertEqual([c("30", installata_il=date(a, m, g)).rilevamento_obbligatorio for a, m, g in ((2016, 12, 31), (2017, 1, 1))], [False, True])

    def test_gwp_delle_miscele(self):
        """I valori pubblicati tornano dalla composizione (Allegato VI) entro l'arrotondamento."""
        p = {"32": D(675), "125": D(3500), "134a": D(1430), "143a": D(4470), "yf": G.YF, "ze": G.ZE, "227": D(3220)}
        for gas, comp in {
            "R-410A": {"32": 50, "125": 50}, "R-407C": {"32": 23, "125": 25, "134a": 52}, "R-404A": {"125": 44, "134a": 4, "143a": 52},
            "R-407F": {"32": 30, "125": 30, "134a": 40}, "R-507A": {"125": 50, "143a": 50}, "R-448A": {"32": 26, "125": 26, "134a": 21, "yf": 20, "ze": 7},
            "R-449A": {"32": "24.3", "125": "24.7", "134a": "25.7", "yf": "25.3"}, "R-452A": {"32": 11, "125": 59, "yf": 30},
            "R-452B": {"32": 67, "125": 7, "yf": 26}, "R-454B": {"32": "68.9", "yf": "31.1"}, "R-513A": {"134a": 44, "yf": 56},
            "R-427A": {"32": 15, "125": 25, "134a": 50, "143a": 10}, "R-515B": {"227": "8.9", "ze": "91.1"}, "R-450A": {"134a": 42, "ze": 58},
            "R-422D": {"125": "65.1", "134a": "31.5"}, "R-455A": {"32": "21.5", "yf": "75.5"}, "R-454C": {"32": "21.5", "yf": "78.5"},
        }.items():  # fmt: skip
            with self.subTest(gas=gas):
                self.assertLessEqual(abs(sum(p[k] * D(q) for k, q in comp.items()) / 100 - G.GAS[gas].gwp), 1)
                self.assertEqual(G.GAS[gas].quota_kg2, sum((D(comp.get(k, 0)) for k in ("yf", "ze")), D(0)) / 100)

    def test_dalla_targa(self):
        s = G.stato_apparecchiatura(app("R-410A", "30", tipo=G.CHILLER_CLIMA))
        self.assertEqual((s["co2eq_t"], s["controllo_mesi"], s["da_fare"]), (D("62.640"), 6, None))
        self.assertIn("carica", G.stato_apparecchiatura(app("R-410A", None))["da_fare"])
        self.assertIn("obbligatorio", G.stato_apparecchiatura(app("altro", "500", gwp=D(1000)))["da_fare"])
        self.assertIsNone(G.stato_apparecchiatura(app("R-410A", None, stato="dismesso"))["da_fare"])

    def test_divieti(self):
        d = lambda tipo, gwp, freddo=False: [x[0] for x in G.divieti(tipo, D(gwp), freddo)]  # noqa: E731
        self.assertEqual(d(G.CONDIZIONAMENTO, 2500), [date(2026, 1, 1)])
        self.assertEqual(d(G.CONDIZIONAMENTO, "2499.9"), [])
        self.assertEqual(d(G.REFRIGERAZIONE, 3922), [date(2025, 1, 1)])
        self.assertEqual(d(G.REFRIGERAZIONE, 14800, True), [])
        self.assertEqual(d(G.REFRIGERAZIONE, 750), [date(2032, 1, 1)])
        self.assertEqual((d(G.CHILLER_FREDDO, 750), d(G.ANTINCENDIO, 3220)), ([], []))


class CabineDepositi(unittest.TestCase):
    def cabina(self, **k):
        base = {"stato": "in esercizio", "requisiti": E.ORDINARI, "potenza_kw": D(600), "pg_installata_il": date(2020, 2, 29),
                "adeguatezza": E.ADEGUATEZZA[1], "adeguatezza_del": date(2020, 3, 1)}  # fmt: skip
        return E.stato_cabina(N(**(base | k)))["da_fare"]

    def test_cabine(self):
        self.assertIsNone(self.cabina())
        self.assertIn("da rifare", self.cabina(pg_installata_il=date(2026, 5, 4)))
        self.assertIn("da inviare", self.cabina(adeguatezza="da fare"))
        self.assertIsNone(self.cabina(requisiti=E.SEMPLIFICATI, potenza_kw=D("400")))
        self.assertIn("solo fino a 400 kW", self.cabina(requisiti=E.SEMPLIFICATI, potenza_kw=D("400.01")))
        self.assertIsNone(self.cabina(stato="dismesso", adeguatezza="da fare"))

    def test_depositi_ai_confini(self):
        for tipo, m3, atteso in [
            (E.DEPOSITO, "10", E.NESSUNO), (E.DEPOSITO, "10.001", E.COMUNICAZIONE), (E.DEPOSITO, "25", E.COMUNICAZIONE), (E.DEPOSITO, "25.001", E.LICENZA),
            (E.DISTRIBUTORE, "5", E.NESSUNO), (E.DISTRIBUTORE, "5.001", E.COMUNICAZIONE), (E.DISTRIBUTORE, "10", E.COMUNICAZIONE), (E.DISTRIBUTORE, "10.001", E.LICENZA),
        ]:  # fmt: skip
            with self.subTest(tipo=tipo, m3=m3):
                self.assertEqual(E.adempimento(tipo, D(m3), {"gasolio"}), atteso)
        self.assertEqual(E.adempimento(E.DEPOSITO, D(30), {E.OLIO}), E.LICENZA_SENZA_REGISTRO)
        self.assertEqual(E.adempimento(E.DEPOSITO, D(30), {E.OLIO, "gasolio"}), E.LICENZA)

    def test_deposito(self):
        def s(m3, **k):
            return N(**({"id": 1, "capacita_m3": D(m3), "stato": "in esercizio", "prodotto": "gasolio", "descrizione": None, "installato_il": None,
                         "ultima_tenuta": None, "tenuta_mesi": None, "esito_tenuta": None} | k))  # fmt: skip
        d = N(tipo=E.DEPOSITO, stato="in esercizio", presentata_il=date(2021, 3, 1), licenza_del=None, registro="cartaceo", prospetto_anno=None)
        r = E.stato_deposito(d, [s("6"), s("5"), s("20", stato="dismesso"), s("9", prodotto=E.GPL)])
        self.assertEqual((r["capacita_m3"], r["adempimento"], r["prossimo_termine"]), (D(11), E.COMUNICAZIONE, date(2022, 2, 28)))
        d.prospetto_anno = 2026
        self.assertEqual(E.stato_deposito(d, [s("11")])["prossimo_termine"], date(2028, 2, 29))
        r = E.stato_deposito(d, [s("5", tenuta_mesi=24, ultima_tenuta=date(2024, 2, 29), esito_tenuta="negativo")])
        self.assertEqual((r["adempimento"], r["prossimo_termine"]), (E.NESSUNO, date(2026, 2, 28)))
        self.assertIn("negativa", r["da_fare"])


if __name__ == "__main__":
    unittest.main()
