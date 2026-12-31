"""Relazioni guidate: limiti dell'art. 120, casi possibili, controlli sul testo del modello, documento.
    python3 -m unittest common.tests.test_redazione
"""

from __future__ import annotations

import asyncio
import io
import unittest
import zipfile
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

from common.odt import nuovo_odt
from common.procedimento import regole as R
from common.redazione import controlli as K
from common.redazione import documento, motore
from common.redazione import limiti_modifiche as L
from common.redazione.parere import certezza
from common.testing import FakeNormattiva

GIORNO = date(2026, 12, 31)


class Limiti(unittest.TestCase):
    def test_minore_importo_lavori(self):
        """L'esempio della descrizione: 400.000, il 15% è 60.000, usati 35.000: ne restano 25.000 e 30.000 non ci stanno."""
        k = L.calcola(L.Importi(D(400_000), D(30_000), D(35_000)), R.LAVORI, GIORNO)
        x = k.del_caso(L.MINORI)[0]
        self.assertEqual((x.massimo, x.residuo, x.dopo, x.rispettato), (D(60_000), D(25_000), D(-5_000), False))
        self.assertFalse(k.ammesso(L.MINORI))
        self.assertTrue(L.calcola(L.Importi(D(400_000), D("24999.99"), D(35_000)), R.LAVORI, GIORNO).ammesso(L.MINORI))
        self.assertFalse(L.calcola(L.Importi(D(400_000), D(25_000), D(35_000)), R.LAVORI, GIORNO).ammesso(L.MINORI))  # «al di sotto»: il massimo non basta
        self.assertTrue(L.calcola(L.Importi(D(400_000), D(30_000), D(35_000), D(0)), R.LAVORI, GIORNO).ammesso(L.MINORI))  # le altre erano di un altro caso

    def test_servizi_e_soglia_europea(self):
        k = L.calcola(L.Importi(D(3_000_000), D(250_000)), R.SERVIZI, GIORNO)
        percento, soglia = k.del_caso(L.MINORI)
        self.assertEqual((percento.massimo, percento.rispettato), (D(300_000), True))
        self.assertEqual((soglia.massimo, soglia.rispettato), (D(216_000), False))  # soglia in vigore dal 1/1/2026
        self.assertFalse(k.ammesso(L.MINORI))

    def test_cinquanta_per_cento_per_ciascuna(self):
        k = L.calcola(L.Importi(D(100_000), D(50_000), D(45_000)), R.LAVORI, GIORNO)
        self.assertTrue(k.ammesso(L.SUPPLEMENTARI))  # le precedenti non si sommano, il 50% si può raggiungere
        self.assertFalse(L.calcola(L.Importi(D(100_000), D("50000.01")), R.LAVORI, GIORNO).ammesso(L.IMPREVISTE))
        self.assertTrue(L.calcola(L.Importi(D(100_000), D("-60000")), R.LAVORI, GIORNO).ammesso(L.IMPREVISTE))  # il limite è sull'aumento
        self.assertTrue(L.calcola(L.Importi(D(100_000), D(52_000), revisione=D(5_000)), R.LAVORI, GIORNO).ammesso(L.IMPREVISTE))  # comma 4

    def test_quinto_sul_contratto_con_le_varianti(self):
        x = L.calcola(L.Importi(D(100_000), D(21_000), D(10_000)), R.LAVORI, GIORNO).del_caso(L.QUINTO)[0]
        self.assertEqual((x.base, x.massimo, x.rispettato), (D(110_000), D(22_000), True))
        self.assertFalse(L.calcola(L.Importi(D(100_000), D(-21_000)), R.LAVORI, GIORNO).ammesso(L.QUINTO))
        with self.assertRaises(ValueError):
            L.calcola(L.Importi(D(0), D(1)), R.LAVORI)

    def test_casi(self):
        def esiti(**k):
            return {c["codice"]: c["esito"] for c in L.casi(L.Fatti(**k))}

        self.assertNotIn(L.POSSIBILE, set(esiti().values()))  # senza risposte non si propone niente
        e = esiti(circostanza="rinvenimenti", prevedibile=False, struttura_inalterata=True, supplementari=True, contraente_sostituibile=False)
        self.assertEqual((e[L.IMPREVISTE], e[L.SUPPLEMENTARI], e[L.MINORI]), (L.POSSIBILE,) * 3)  # più casi: sceglie il RUP
        self.assertEqual(esiti(circostanza="rinvenimenti", prevedibile=True, struttura_inalterata=True)[L.IMPREVISTE], L.ESCLUSO)
        self.assertEqual(esiti(circostanza="geologiche", prevedibile=False, struttura_inalterata=True, errore_progetto=True)[L.IMPREVISTE], L.ESCLUSO)
        self.assertEqual(esiti(struttura_inalterata=False)[L.MINORI], L.ESCLUSO)
        self.assertEqual(esiti(squilibrio=True)[L.RINEGOZIAZIONE], L.DA_CHIARIRE)

    def test_adempimenti(self):
        k = L.calcola(L.Importi(D(6_000_000), D(700_000)), R.LAVORI, GIORNO)
        testo = str(L.adempimenti(L.IMPREVISTE, k, D(6_000_000), R.LAVORI, date(2026, 12, 1)))
        self.assertIn("31/12/2026", testo)  # 30 giorni dall'approvazione
        self.assertIn("Gazzetta ufficiale dell'Unione europea", testo)
        k = L.calcola(L.Importi(D(100_000), D(20_000)), R.LAVORI, GIORNO)
        testo = str(L.adempimenti(L.IMPREVISTE, k, D(100_000), R.LAVORI, None, True))
        self.assertIn("ambito nazionale", testo)
        self.assertNotIn("validazione", testo)
        self.assertIn("comma 15-bis", testo)
        self.assertIn("sottomissione", str(L.adempimenti(L.QUINTO, k, D(100_000), R.LAVORI)))


class Controlli(unittest.TestCase):
    FATTI = {"importo": "1.234.567,89", "ribasso": "12,50%", "fine": "12/05/2026", "n": 3, "norma": "art. 120, comma 2, del D.Lgs. 36/2023",
             "fonti": [{"estremi": "Consiglio di Stato, sezione V, n. 1234/2025"}]}  # fmt: skip

    def test_numeri(self):
        buono = "L'importo è 1.234.567,89 euro, con ribasso del 12,5%. Finisce il 12 maggio 2026. Sono 3 SAL (art. 120, comma 2, del D.Lgs. 36/2023)."
        self.assertEqual(K.numeri(buono, self.FATTI), [])
        self.assertEqual(K.numeri("Importo 1.234.567,80 e fine 13/05/2026, dopo 45 giorni.", self.FATTI), ["13/05/2026", "1.234.567,80", "45"])
        self.assertEqual(K.numeri("1. Primo\n2. Secondo", self.FATTI), [])

    def test_sentenze(self):
        self.assertEqual(K.sentenze("Così il Consiglio di Stato, sez. V, n. 1234/2025.", self.FATTI), [])
        trovate = K.sentenze("Così Cons. Stato, Sez. IV, 3 marzo 2024, n. 999/2024 e TAR Lazio, n. 55 del 2023.", self.FATTI)
        self.assertEqual(len(trovate), 2)

    def test_toglie_le_frasi(self):
        testo = "La proroga è ammessa dall'art. 120 del D.Lgs. 36/2023. Lo conferma Cons. Stato, Sez. V, n. 7/2020. Resta la verifica dei costi.\n\nSecondo capoverso."
        pulito, tolte = K.senza(testo, K.sentenze(testo, self.FATTI))
        self.assertEqual(pulito, "La proroga è ammessa dall'art. 120 del D.Lgs. 36/2023. Resta la verifica dei costi.\n\nSecondo capoverso.")
        self.assertEqual(len(tolte), 1)
        self.assertEqual("".join(K.frasi(testo)), testo)
        self.assertEqual(len(K.frasi("Testo della sezione. Costa molto. Lo dice l'ing. Rossi, art. 3.")), 3)
        self.assertEqual(K.senza_percentuali("La certezza è dell'80%. Il limite è il 50 per cento.")[0], "Il limite è il 50 per cento.")

    def test_norme(self):
        ctx = SimpleNamespace(normattiva=None, sessione=None, ente_id="x")
        norme = asyncio.run(K.norme(ctx, "Si applicano l'art. 120, comma 2, del D.Lgs. 36/2023 e l'art. 9 della L. 241/1990.", self.FATTI, GIORNO))
        self.assertEqual([(n["grave"], "241/1990" in n["testo"]) for n in norme], [(True, True)])
        ctx.normattiva = FakeNormattiva()
        self.assertEqual(asyncio.run(K.norme(ctx, "Nessuna norma.", self.FATTI, GIORNO)), [])

    def test_certezza_a_parole(self):
        norma, documento_ = {"categoria": "norma"}, {"categoria": "documento"}
        self.assertEqual([certezza(*x)[0] for x in (([], 0), ([documento_], 0), ([norma], 0), ([norma, documento_], 0), ([norma, documento_], 1))],
                         ["nullo", "basso", "medio", "alto", "basso"])  # fmt: skip


class Motore(unittest.TestCase):
    def test_italiano_e_risposte(self):
        self.assertEqual(motore.italiano({"a": D("1234.5"), "b": date(2026, 1, 2), "c": True, "d": [D("0.12345")], "e": 3}),
                         {"a": "1.234,50", "b": "02/01/2026", "c": "sì", "d": ["0,12345"], "e": 3})  # fmt: skip
        d = {"tipo": "numero", "testo": "Importo", "opzioni": []}
        self.assertEqual([motore.converti(d, x) for x in ("1.234,50", "1234.5", 7, "", "-3.000,00")], [D("1234.50"), D("1234.5"), D(7), None, D("-3000.00")])
        for x in ("abc", "NaN", "Infinity"):
            with self.assertRaises(motore.ErroreRelazione):
                motore.converti(d, x)
        self.assertIs(motore.converti({"tipo": "si_no", "testo": "?", "opzioni": []}, "no"), False)
        with self.assertRaises(motore.ErroreRelazione):
            motore.converti({"tipo": "scelta", "testo": "?", "opzioni": [["a", "A"]]}, "b")

    def test_numeri_all_italiana(self):
        casi = {"1.500": 1500, "1.500.000": 1_500_000, "1.500,50": "1500.50", "1500,5": "1500.5", "0,5": "0.5", "12.5": "12.5", "-1.500": -1500, "€ 2.000": 2000, "10 %": 10}
        self.assertEqual({k: motore.leggi_numero(k) for k in casi}, {k: (D(v), False) for k, v in casi.items()})
        self.assertEqual([motore.leggi_numero(x) for x in ("1,500", "0.125")], [(D("1.5"), True), (D("0.125"), True)])
        for x in ("1.50.000", "1,500.25", "1.500.00", "10e3", ""):
            with self.assertRaises(ArithmeticError):
                motore.leggi_numero(x)
        d = {"codice": "n", "tipo": "numero", "testo": "Costo", "opzioni": []}
        self.assertEqual((motore.converti(d, "1.500"), motore.converti(d, 1.5), motore.converti(d, "1.500", ipotesi=True)), (D(1500), D("1.5"), D("1.500")))
        self.assertEqual(motore.numeri_ambigui([d], {"n": "1,500"}), ["«Costo» 1,500 = 1,50"])

    def test_un_modulo_che_manca_non_ferma_gli_altri(self):
        self.assertLessEqual({"rup_stato", "variante", "parere"}, set(motore.tipi()))

    def test_documento(self):
        s = {"titolo": "Importi", "testo": "Primo <capoverso> con 45 giorni.\n- voce\nDa verificare: la data", "avvisi": [{"testo": "45"}], "da_verificare": ["il SAL"],
             "tabelle": [{"titolo": "SAL", "intestazioni": ["N.", "Euro"], "righe": [["1", "10,00"]]}],
             "fonti": [{"etichetta": "SAL n. 1", "documento": None, "pagina": None}]}  # fmt: skip
        blocchi = documento.blocchi("Relazione", "sotto", [s], ["manca il CIG"], "nota")
        for carta in (nuovo_odt(["Ente", "{{intestazione}}", "{{preambolo}}", "{{dispositivo}}", "{{chiusura}}", "piede"]), nuovo_odt(["Solo la carta"])):
            odt = documento.componi(carta, documento.blocchi("Relazione", "sotto", [s], ["manca il CIG"], "nota"))
            xml = zipfile.ZipFile(io.BytesIO(odt)).read("content.xml").decode()
            for x in ("1. Importi", "&lt;capoverso&gt;", ">45</", "table:table-cell", "Da verificare: il SAL", "manca il CIG", "Sezione 1: SAL n. 1"):
                self.assertIn(x, xml)
            self.assertNotIn("{{", xml)
        self.assertGreater(len(blocchi), 8)


class NumeriFuoriScala(unittest.TestCase):
    def test_percentuali_e_durate(self):
        from common.redazione import motore

        for testo, buono, troppo in (("Imprevisti (% dei lavori)?", "10", "1.500"), ("Gara: quanti mesi?", "18", "1.500.000"), ("Giorni in più", "-30", "99.999"),
                                     ("Durata dell'analisi (anni, massimo 50)?", "20", "2.027")):  # fmt: skip
            d = {"tipo": "numero", "testo": testo, "opzioni": []}
            self.assertEqual(motore.converti(d, buono), int(buono))
            with self.assertRaises(motore.ErroreRelazione):
                motore.converti(d, troppo)
        self.assertEqual(motore.converti({"tipo": "numero", "testo": "Importo dei lavori (€)?", "opzioni": []}, "1.500.000"), 1_500_000)

if __name__ == "__main__":
    unittest.main()
