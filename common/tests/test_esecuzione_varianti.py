"""Modifiche del contratto (common/esecuzione/varianti.py): limiti, casi al confine, scadenze, raffronto, confronto con la Contabilità.
    python -m unittest common.tests.test_esecuzione_varianti
"""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal as D

from common.contabilita import computo_bozza as B
from common.esecuzione import varianti as V
from common.procedimento import regole as R

OGGI = date(2026, 12, 31)
LAVORI = V.Contratto(R.C36, R.LAVORI, D(100000), False, D(5538000))


def m(tipo, piu=None, meno=None, numero=1, stato=V.ISTRUTTORIA, **altro):
    return V.Modifica(f"m{numero}", numero, tipo, stato, None if piu is None else D(piu), None if meno is None else D(meno), **altro)


def esiti(x, c=LAVORI, altre=(), quadri=None, oggi=OGGI):
    return {v.codice: v for v in V.verifiche(x, c, [x, *altre], quadri, oggi)}


class Limiti(unittest.TestCase):
    def test_50_per_cento_al_confine(self):
        self.assertEqual(esiti(m(V.IMPREVISTA, "50000.00"))["limite_50"].esito, V.RISPETTATA)
        self.assertEqual(esiti(m(V.IMPREVISTA, "50000.01"))["limite_50"].esito, V.SUPERATA)
        self.assertEqual(esiti(m(V.SUPPLEMENTARE, "60000", "10000"))["limite_50"].esito, V.RISPETTATA)  # conta il netto
        self.assertIn("non aumenta", esiti(m(V.IMPREVISTA, 0, 90000))["limite_50"].spiegazione)

    def test_50_vale_per_ciascuna_ma_si_segnala_l_insieme(self):
        prima = m(V.IMPREVISTA, 40000, numero=1, stato=V.APPROVATA, data_approvazione=date(2026, 5, 1))
        e = esiti(m(V.IMPREVISTA, 30000, numero=2), altre=[prima])
        self.assertEqual((e["limite_50"].esito, e["limite_50_insieme"].esito), (V.RISPETTATA, V.NON_VERIFICABILE))
        self.assertIn("70.000,00", e["limite_50_insieme"].spiegazione)

    def test_valore_limitato_cumulato_e_stretto(self):
        prima = m(V.SOTTO_SOGLIA, 10000, numero=1, stato=V.SOTTOSCRITTA, data_approvazione=date(2026, 5, 1))
        self.assertEqual(esiti(m(V.SOTTO_SOGLIA, "4999.99", numero=2), altre=[prima])["limite_valore"].esito, V.RISPETTATA)
        self.assertEqual(esiti(m(V.SOTTO_SOGLIA, "5000", numero=2), altre=[prima])["limite_valore"].esito, V.SUPERATA)  # deve restare sotto
        servizi = V.Contratto(R.C36, R.SERVIZI, D(100000), False, D(221000))
        self.assertEqual(esiti(m(V.SOTTO_SOGLIA, 10000), servizi)["limite_valore"].esito, V.SUPERATA)
        respinta = m(V.SOTTO_SOGLIA, 14000, numero=1, stato=V.RESPINTA)
        self.assertEqual(esiti(m(V.SOTTO_SOGLIA, 5000, numero=2), altre=[respinta])["limite_valore"].esito, V.RISPETTATA)
        grande = V.Contratto(R.C36, R.LAVORI, D(60_000_000), True, D(5538000))
        e = esiti(m(V.SOTTO_SOGLIA, 6_000_000), grande)
        self.assertEqual((e["soglia"].esito, e["limite_valore"].esito), (V.SUPERATA, V.RISPETTATA))

    def test_quinto(self):
        self.assertEqual(esiti(m(V.QUINTO, 20000))["quinto"].esito, V.RISPETTATA)
        self.assertEqual(esiti(m(V.QUINTO, "20000.01"))["quinto"].esito, V.SUPERATA)
        self.assertEqual(esiti(m(V.QUINTO, 0, 20001))["quinto"].esito, V.SUPERATA)  # anche in diminuzione
        prima = m(V.IMPREVISTA, 15000, numero=1, stato=V.SOTTOSCRITTA, data_approvazione=date(2026, 5, 1))
        e = esiti(m(V.QUINTO, 21000, numero=2), altre=[prima])
        self.assertEqual((e["quinto"].esito, e["quinto_cumulato"].esito), (V.RISPETTATA, V.SUPERATA))  # base 115.000; insieme 36.000 su 100.000
        self.assertNotIn("quinto_cumulato", esiti(m(V.OPZIONE, 90000, prevista_in_gara=True)))
        senza = m(V.IMPREVISTA, numero=1, stato=V.APPROVATA)
        self.assertEqual(esiti(m(V.QUINTO, 1, numero=2), altre=[senza])["quinto_cumulato"].esito, V.NON_VERIFICABILE)

    def test_una_precedente_senza_importi_non_vale_zero(self):
        vuota = m(V.SOTTO_SOGLIA, numero=1, stato=V.APPROVATA)
        e = esiti(m(V.SOTTO_SOGLIA, 1000, numero=2), altre=[vuota])
        self.assertEqual((e["soglia"].esito, e["limite_valore"].esito, e["quinto_cumulato"].esito), (V.NON_VERIFICABILE,) * 3)
        self.assertEqual(esiti(m(V.QUINTO, 1000, numero=2), altre=[vuota])["quinto"].esito, V.NON_VERIFICABILE)
        self.assertEqual(esiti(m(V.QUINTO, 1000, numero=2), altre=[m(V.CONTRAENTE, numero=1, stato=V.APPROVATA)])["quinto"].esito, V.RISPETTATA)  # il cambio di impresa non ha importi

    def test_le_successive_non_pesano_sulle_prime(self):
        uno = m(V.SOTTO_SOGLIA, 9000, numero=1, stato=V.APPROVATA, data_approvazione=date(2026, 3, 1))
        due = m(V.SOTTO_SOGLIA, 9000, numero=2, stato=V.APPROVATA, data_approvazione=date(2026, 6, 1))
        self.assertEqual(esiti(uno, altre=[due])["limite_valore"].esito, V.RISPETTATA)
        self.assertEqual(esiti(due, altre=[uno])["limite_valore"].esito, V.SUPERATA)
        self.assertEqual(V.precedenti(m(V.SOTTO_SOGLIA, 1, numero=0), [uno, due]), [uno, due])  # in istruttoria: tutte le decise

    def test_dati_che_mancano(self):
        e = esiti(m(V.IMPREVISTA))
        self.assertEqual((e["limite_50"].esito, e["quinto_cumulato"].esito, e["quadro"].esito), (V.NON_VERIFICABILE,) * 3)
        e = esiti(m(V.IMPREVISTA, 1000), V.Contratto(R.C36, R.LAVORI, None, None, None))
        self.assertIn("importo del contratto", e["limite_50"].spiegazione)
        self.assertEqual([v.codice for v in V.verifiche(m(V.IMPREVISTA, 1), V.Contratto(None, None, D(1), None, None), [])], ["codice"])
        self.assertIsNone(m(V.IMPREVISTA).netto)
        self.assertEqual(m(V.IMPREVISTA, 0).netto, 0)


class Procedura(unittest.TestCase):
    def test_in_gara(self):
        for valore, esito in ((True, V.RISPETTATA), (False, V.SUPERATA), (None, V.NON_VERIFICABILE)):
            self.assertEqual(esiti(m(V.OPZIONE, 1, prevista_in_gara=valore))["in_gara"].esito, esito)
            self.assertEqual(esiti(m(V.QUINTO, 1, prevista_in_gara=valore))["in_gara"].esito, esito)
        vecchio = V.Contratto(R.C50, R.LAVORI, D(100000), False, D(5350000))
        self.assertNotIn("in_gara", esiti(m(V.QUINTO, 1), vecchio))  # il D.Lgs. 50/2016 non lo chiede

    def test_anac(self):
        approvata = {"stato": V.APPROVATA, "data_approvazione": date(2026, 12, 1)}
        self.assertNotIn("anac", esiti(m(V.IMPREVISTA, 1)))  # non ancora approvata
        e = esiti(m(V.IMPREVISTA, 30000, **approvata))
        self.assertEqual((e["anac"].esito, "anac_documenti" in e), (V.NON_VERIFICABILE, False))  # sotto soglia: niente documenti
        sopra = V.Contratto(R.C36, R.LAVORI, D(6_000_000), True, D(5538000))
        self.assertNotIn("anac_documenti", esiti(m(V.IMPREVISTA, 600_000, **approvata), sopra))  # 10% esatto: non eccede
        v = esiti(m(V.IMPREVISTA, 600_001, **approvata), sopra)["anac_documenti"]
        self.assertEqual((v.esito, v.entro), (V.NON_VERIFICABILE, date(2026, 12, 31)))  # ultimo giorno
        self.assertEqual(esiti(m(V.IMPREVISTA, 600_001, **approvata), sopra, oggi=date(2027, 1, 1))["anac_documenti"].esito, V.SUPERATA)
        self.assertEqual(esiti(m(V.IMPREVISTA, 600_001, **approvata, data_anac_documenti=date(2026, 12, 20)), sopra)["anac_documenti"].esito, V.RISPETTATA)

    def test_codice_del_2016(self):
        vecchio = V.Contratto(R.C50, R.LAVORI, D(100000), False, D(5350000))
        e = esiti(m(V.SUPPLEMENTARE, 100, stato=V.SOTTOSCRITTA, data_approvazione=date(2026, 9, 1), data_sottoscrizione=date(2026, 10, 1), data_anac=date(2026, 11, 5)), vecchio)
        self.assertEqual((e["anac"].esito, e["anac"].entro), (V.SUPERATA, date(2026, 10, 31)))
        self.assertTrue(all("36/2023" not in v.riferimento for v in e.values()))
        self.assertNotIn(V.RINEGOZIAZIONE, V.tipi_ammessi(R.C50))
        self.assertEqual(V.riferimento(V.QUINTO, R.C50), "D.Lgs. 50/2016, art. 106, comma 12")

    def test_ogni_tipo_ha_verifiche_leggibili(self):
        for codice in (R.C36, R.C50):
            for tipo in V.tipi_ammessi(codice):
                for stato in V.STATI:
                    x = m(tipo, 1000, 200, stato=stato, data_approvazione=date(2026, 12, 1), errore_progetto=True, nuovi_prezzi=1, con_atto=True)
                    for v in V.verifiche(x, V.Contratto(codice, R.LAVORI, D(100000), None, None), [x], None, OGGI):
                        self.assertTrue(v.riferimento and v.spiegazione and "None" not in v.spiegazione, v)


class Quadro(unittest.TestCase):
    def test_copertura(self):
        q = V.Quadri(D(150000), D(110000), D(150000), D(100000))
        self.assertEqual(esiti(m(V.IMPREVISTA, 10000), quadri=q)["quadro"].esito, V.RISPETTATA)
        v = esiti(m(V.IMPREVISTA, 10000), quadri=V.Quadri(D(150001), D(1), D(150000), D(1)))["quadro"]
        self.assertEqual(v.esito, V.SUPERATA)
        self.assertIn("1,00 €", v.spiegazione)
        self.assertEqual(esiti(m(V.IMPREVISTA, 1), quadri=V.Quadri(D(1), D(1)))["quadro"].esito, V.NON_VERIFICABILE)

    def test_confronto_con_la_contabilita(self):
        righe = [m(V.IMPREVISTA, 10000, 2000, 1, V.SOTTOSCRITTA), m(V.QUINTO, 500, numero=2, stato=V.APPROVATA), m(V.QUINTO, 900, numero=3, stato=V.RESPINTA)]
        r = V.riepilogo(righe, D(100000))
        self.assertEqual((r["approvate"], r["sottoscritte"], r["aggiornato"], r["percentuale"]), (8500, 8000, 108500, D("8.50")))
        self.assertEqual(V.confronto(r, D("8000.50"), "quadro", D(1))["esito"], "uguali")
        self.assertEqual(V.confronto(r, D(8500), "quadro", D(1))["esito"], "uguali")
        self.assertEqual(V.confronto(r, D(9000), "quadro", D(1))["esito"], "diversi")
        self.assertIn("non c'è ancora una variante", V.confronto(r, D(0), None, D(1))["testo"])
        self.assertEqual(V.confronto(r, None, None, D(1))["esito"], V.NON_VERIFICABILE)
        self.assertIn("non ce ne sono", V.confronto(V.riepilogo([], D(1)), D(0), None, D(1))["testo"])

    def test_voce_a_mano(self):
        righe = [m(V.IMPREVISTA, 10000, 2000, 1, V.APPROVATA, data_approvazione=date(2026, 5, 1))]
        self.assertEqual(V.gia_nel_registro({"importo": D(8000), "numero": "n. 1"}, righe), 1)
        self.assertEqual(V.gia_nel_registro({"importo": D(8000), "data": date(2026, 5, 1)}, righe), 1)
        self.assertIsNone(V.gia_nel_registro({"importo": D(8000)}, righe))  # il solo importo non basta
        self.assertIsNone(V.gia_nel_registro({"importo": D(8001), "numero": "1"}, righe))


def doc(*voci):
    return B.documento({"voci": [{"codice": c, "descrizione": c, "um": "m", "prezzo": p, "quantita": q, "sicurezza": s} for c, p, q, s in voci]})


class Computi(unittest.TestCase):
    def test_raffronto_netto(self):
        a = doc(("A", "10", "100", False), ("B", "5", "10", False), ("S", "3", "100", True))
        b = doc(("A", "10", "150", False), ("N", "7", "10", False), ("S", "3", "120", True))
        r = V.raffronta(a, b, D(10))
        # lavori +500 +70 −50, sicurezza +60 senza ribasso
        self.assertEqual((r.lordo_piu, r.lordo_meno, r.sicurezza_piu, r.in_piu, r.in_meno), (630, 50, 60, 573, 45))
        self.assertEqual([x.codice for x in r.nuove], ["N"])
        self.assertIsNone(V.raffronta(a, b, None).in_piu)
        self.assertEqual(V.raffronta(a, a, D(10)).in_piu, 0)
        self.assertTrue(V.raffronta(a, doc(("X", None, "1", False)), D(0)).senza_importo)


if __name__ == "__main__":
    unittest.main()
