"""Registro degli eventi, rapporti di prova e frequenze (common/manutenzione): esempi inventati."""

import io
import unittest
from datetime import date

from common.manutenzione import acqua as A
from common.manutenzione import rapporti_acqua as R
from common.manutenzione import registro_eventi as E
from common.manutenzione.base import RegolaViolata


class Frequenze(unittest.TestCase):
    def test_frequenza_tll(self):
        p, u = A.prossimo_periodico, date(2026, 1, 10)
        self.assertEqual(p(u, 6, None, None), date(2026, 7, 10))
        self.assertEqual(p(u, 6, 1, None), date(2026, 2, 10))
        self.assertEqual(p(u, 6, 1, date(2026, 2, 10)), date(2026, 2, 10))
        self.assertEqual(p(u, 6, 1, date(2026, 2, 9)), date(2026, 7, 10))
        self.assertIsNone(p(None, 6, 1, None))

    def test_torri(self):
        for casi in (False, True):
            self.assertTrue(A.azioni_torre(1000, casi).startswith("verifica che"))
            self.assertIn("più biocida", A.azioni_torre(1001, casi))
            self.assertTrue(A.azioni_torre(10001, casi).startswith("disinfezione"))
            self.assertTrue(A.azioni_torre(100001, casi).startswith("fermo"))
        self.assertIn("Torre evaporativa (massimo 3100", A.indicazione(A.TORRE, None, False, [("altro", False, 3100)]))


class Rapporti(unittest.TestCase):
    BASE = ["LABORATORIO DI PROVA S.p.A.", "Rapporto di prova n° 26X01234 del 20/02/2026", "Data prelievo: 12/02/2026 ora 09:30",
            "Punto di prelievo: Bagno camera 23 – Lavabo calda (Utenza) senza filtro", "Matrice: Acqua calda sanitaria",
            "Temperatura al ricevimento 6 °C", "Temperatura dell'acqua °C 48,5", "Cloro residuo libero mg/L 0,12"]  # fmt: skip

    def test_positivo(self):
        d = R.estrai([*self.BASE, "Legionella spp UFC/L 2.100 UNI EN ISO 11731:2017", "Legionella pneumophila sierogruppo 1 UFC/L 2100 ISO 11731:2017"], "26X01234-Italiano.pdf")
        self.assertEqual((d["rapporto"], d["data"], d["ufc_l"], d["limite"], d["acqua"]), ("26X01234", date(2026, 2, 12), 2100, None, "calda"))
        self.assertEqual((d["temperatura"], d["biocida_mg_l"], d["filtro"], d["punto_tipo"]), (48.5, 0.12, "senza filtro", "utenza (senza scorrimento)"))
        self.assertIn("sierogruppo 1", d["specie"])
        self.assertEqual(d["dubbi"], [])

    def test_forme_del_risultato(self):
        casi = {"Legionella spp < 50 UFC/L UNI EN ISO 11731:2017": (0, 50), "Ricerca Legionella spp. UNI EN ISO 11731:2017 UFC/L <100": (0, 100),
                "Legionella pneumophila sg 2-14 non rilevata": (0, None), "Legionella spp 1,2 x 10^4 UFC/L": (12000, None),
                "Legionella spp ISO 11731:2017 3200 UFC/1000 ml": (3200, None), "Legionella spp UFC/L 12000 ± 3000": (12000, None),
                "Legionella spp 1 200 UFC/L": (1200, None), "Legionella spp 2,1E+03 CFU/L": (2100, None)}  # fmt: skip
        for riga, atteso in casi.items():
            d = R.legionella([riga])
            self.assertEqual((d["ufc_l"], d["limite"]), atteso, riga)
        self.assertEqual(R.legionella(["Legionella spp", "UNI EN ISO 11731:2017", "UFC/L 350"])["ufc_l"], 350)
        self.assertEqual(R.legionella(["Legionella spp <50 UFC/L", "Legionella pneumophila sg 1 400 UFC/L"])["ufc_l"], 400)  # vale il più alto

    def test_mai_un_valore_inventato(self):
        for riga in ("Ricerca di Legionella secondo UNI EN ISO 11731:2017", "Legionella spp vedi allegato 3 e 5"):
            self.assertIsNone(R.legionella([riga])["ufc_l"], riga)
        d = R.estrai(["Legionella spp"], "x.pdf", "ZONA 2026/2026_02_30_prelievi")
        self.assertEqual((d["data"], d["punto"], d["ufc_l"], d["acqua"]), (None, None, None, None))
        self.assertEqual(len(d["dubbi"]), 4)
        d = R.estrai(["Legionella spp <50 UFC/L"], "26X00001-Italiano.pdf", "ZONA 2026/2026_02_12_prelievi")
        self.assertEqual((d["rapporto"], d["data"]), ("26X00001", date(2026, 2, 12)))
        self.assertIn("data presa dal nome della cartella", d["dubbi"])

    def test_pdf_illeggibile(self):
        self.assertIn("non leggibile", R.leggi(b"niente", "a.pdf")["dubbi"][0])


class Registro(unittest.TestCase):
    def foglio(self, righe):
        from openpyxl import Workbook

        wb = Workbook()
        for r in righe:
            wb.active.append(r)
        b = io.BytesIO()
        wb.save(b)
        return b.getvalue()

    def test_foglio(self):
        r = E.leggi_foglio(self.foglio([
            ["REGISTRO DEGLI EVENTI – SEDE DI PROVA"], list(E.COLONNE),
            [1, "dal 28/08/2025 \nal 07/09/2025", "CLUSTER\n\n", "Segnalati due casi", "Corpo A\nCorpo B", None],
            [None, date(2025, 9, 10), "Interventi correttivi", "Più biocida", "Ditta X", "All. 1"],
            [None, "29/08-25/11/2025", None, "Effettuati campionamenti in autocontrollo", "Laboratorio Y", None],
            [None, None, "Esito", "UFC<50 in tutti i punti", None, None],
            [2, "2111/2025", "CAMPIONE POSITIVO", "Locale 12 - UFC=1500", None, None],
            [None, None, "CAMPIONE NEGATIVO", None, None, "Laboratorio"], [None] * 6]))
        a, b = r["eventi"]
        self.assertEqual((a["numero"], a["tipo"], a["dal"], a["ubicazione"], a["periodo"]), (1, "cluster", date(2025, 8, 28), "Corpo A, Corpo B", "dal 28/08/2025 al 07/09/2025"))
        self.assertEqual([x["tipo"] for x in a["azioni"]], ["intervento correttivo", "campionamento", "esito"])
        self.assertEqual((b["tipo"], b["dal"], b["periodo"], b["azioni"][0]["tipo"]), ("campione positivo", None, "2111/2025", "campione negativo"))
        self.assertEqual(a["azioni"][1]["dal"], date(2025, 8, 29))
        self.assertEqual(E.prima_data("20/12 - 10/01/2026"), date(2025, 12, 20))
        self.assertEqual(len(r["avvisi"]), 1)
        with self.assertRaises(RegolaViolata):
            E.leggi_foglio(self.foglio([["altro"]]))
        with self.assertRaises(RegolaViolata):
            E.leggi_foglio(b"no")

    def test_andata_e_ritorno(self):
        e = E.EventoLegionella(id=1, numero=3, periodo="01/02/2026", dal=date(2026, 2, 1), tipo="campione positivo", descrizione="=1+1", ubicazione="U")
        a = E.AzioneLegionella(id=1, evento_id=1, periodo="02/02/2026", dal=date(2026, 2, 2), tipo="campione negativo", descrizione="UFC<50")
        r = E.leggi_foglio(E.foglio("Prova", [(e, [a])]))["eventi"]
        self.assertEqual((r[0]["numero"], r[0]["tipo"], r[0]["descrizione"], r[0]["azioni"][0]["tipo"]), (3, "campione positivo", "=1+1", "campione negativo"))


class DataEOra(unittest.TestCase):
    def test_una_data_e_ora_diventa_data(self):
        """«Inviata il» è una data e ora: senza conversione il confronto con «Sottoscritta il» dava errore 500."""
        from datetime import datetime

        from common.manutenzione.base import data

        self.assertEqual(data(datetime(2026, 1, 10, 7, 0)), date(2026, 1, 10))
        self.assertIs(type(data(datetime(2026, 1, 10, 7, 0))), date)


if __name__ == "__main__":
    unittest.main()
