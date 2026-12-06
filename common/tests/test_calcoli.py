"""Calcoli deterministici (common/calcoli): festività, termini, revisione prezzi, fasce ARERA, conversioni.
    python -m unittest common.tests.test_calcoli
"""

from __future__ import annotations

import sys
import unittest
from datetime import date, datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

from common.calcoli import AVVERTENZA, ErroreCalcolo  # noqa: E402
from common.calcoli import conversioni, energia, revisione_prezzi, termini  # noqa: E402
from common.calcoli import festivita as F  # noqa: E402


class Festivita(unittest.TestCase):
    def test_pasqua(self):
        attese = {2024: date(2024, 3, 31), 2025: date(2025, 4, 20), 2026: date(2026, 4, 5),
                  2027: date(2027, 3, 28), 2038: date(2038, 4, 25), 2000: date(2000, 4, 23)}  # fmt: skip
        for anno, d in attese.items():
            self.assertEqual(F.pasqua(anno), d)

    def test_festivita(self):
        self.assertEqual(F.nome_festivita(date(2026, 4, 6)), "Lunedì dell'Angelo (Pasquetta)")
        self.assertEqual(F.nome_festivita(date(2026, 6, 2)), "Festa della Repubblica")
        self.assertIsNone(F.nome_festivita(date(2026, 6, 3)))
        # 4 ottobre: festivo dal 2026 (legge 151/2025), non prima
        self.assertTrue(F.festivo(date(2027, 10, 4)))
        self.assertFalse(F.festivo(date(2025, 10, 4)))
        self.assertEqual(F.nome_festivita(date(2026, 12, 6)), "Domenica")
        # patrono e sabato
        self.assertTrue(F.festivo(date(2026, 6, 24), patrono=(6, 24)))
        self.assertFalse(F.lavorativo(date(2026, 12, 5)))
        self.assertTrue(F.lavorativo(date(2026, 12, 5), sabato_lavorativo=True))
        self.assertEqual(F.leggi_patrono("24/06"), (6, 24))
        self.assertEqual(F.leggi_patrono("06-24"), (6, 24))
        self.assertIsNone(F.leggi_patrono(""))
        with self.assertRaises(ValueError):
            F.leggi_patrono("31/02")
        # 29 febbraio come patrono negli anni non bisestili: nessun errore
        self.assertFalse(F.festivo(date(2027, 3, 1), patrono=(2, 29)))


class Termini(unittest.TestCase):
    def test_naturali_con_proroga(self):
        r = termini.calcola_termine(date(2026, 9, 24), 10)
        # 4/10/2026 è domenica (e San Francesco): proroga a lunedì 5
        self.assertEqual(r["valore"], "2026-10-05")
        self.assertTrue(r["dettagli"]["proroga_applicata"])
        self.assertEqual(r["dettagli"]["scadenza_senza_proroga"], "2026-10-04")
        self.assertEqual(r["avvertenza"], AVVERTENZA)
        self.assertTrue(all({"nome", "valore", "fonte"} <= set(p) for p in r["parametri"]))
        self.assertIn("versione_modello", r)

    def test_senza_proroga_e_giorno_iniziale_escluso(self):
        r = termini.calcola_termine(date(2026, 1, 1), 30, regola_scadenza_festiva=False)
        self.assertEqual(r["valore"], "2026-01-31")  # sabato, nessuna proroga
        r = termini.calcola_termine(date(2026, 1, 1), 30)
        self.assertEqual(r["valore"], "2026-02-02")  # sabato non lavorativo, domenica: lunedì
        r = termini.calcola_termine(date(2026, 1, 1), 30, sabato_lavorativo=True)
        self.assertEqual(r["valore"], "2026-01-31")

    def test_lavorativi(self):
        # da venerdì 24/4/2026: lun 27, mar 28, mer 29, gio 30, (1/5 festa) lun 4/5
        r = termini.calcola_termine(date(2026, 4, 24), 5, tipo="lavorativi")
        self.assertEqual(r["valore"], "2026-05-04")
        self.assertIn({"data": "2026-04-25", "nome": "Festa della Liberazione"}, r["dettagli"]["festivita_nel_periodo"])
        # patrono di Ravenna (23 luglio) e sabato lavorativo
        r = termini.calcola_termine(date(2026, 7, 21), 2, tipo="lavorativi", patrono="23/07", sabato_lavorativo=True)
        self.assertEqual(r["valore"], "2026-07-24")

    def test_sospensione_feriale_solo_se_chiesta(self):
        self.assertEqual(termini.calcola_termine(date(2026, 7, 20), 30)["valore"], "2026-08-19")
        r = termini.calcola_termine(date(2026, 7, 20), 30, sospensione_feriale=True)
        # 11 giorni a luglio (21-31), poi dal 1° settembre: 19 settembre è sabato → lunedì 21
        self.assertEqual(r["dettagli"]["scadenza_senza_proroga"], "2026-09-19")
        self.assertEqual(r["valore"], "2026-09-21")
        self.assertEqual(r["dettagli"]["giorni_sospesi_agosto"], 31)

    def test_errori(self):
        for argomenti in ({"giorni": 0}, {"giorni": -5}, {"giorni": 10, "tipo": "mesi"}, {"giorni": 5, "patrono": "x"}):
            with self.assertRaises(ErroreCalcolo):
                termini.calcola_termine(date(2026, 1, 1), **argomenti)


class RevisionePrezzi(unittest.TestCase):
    def test_lavori_e_servizi(self):
        r = revisione_prezzi.revisione_prezzi(100000, 100, 110)
        self.assertEqual(r["valore"], "6300.00")  # 0,9 × (10% − 3%) × 100.000
        self.assertEqual(r["dettagli"]["variazione_percentuale"], "10%")
        self.assertIn("D.Lgs. 31 dicembre 2024, n. 209", r["parametri"][4]["fonte"])
        r = revisione_prezzi.revisione_prezzi("100000", "100", "110", tipo="servizi_forniture")
        self.assertEqual(r["valore"], "4000.00")  # 0,8 × (10% − 5%) × 100.000

    def test_sotto_soglia_e_in_diminuzione(self):
        r = revisione_prezzi.revisione_prezzi(100000, 100, 102.5)
        self.assertEqual(r["valore"], "0.00")
        self.assertFalse(r["dettagli"]["supera_la_soglia"])
        self.assertEqual(revisione_prezzi.revisione_prezzi(100000, 100, 90)["valore"], "-6300.00")

    def test_parametri_personalizzati(self):
        r = revisione_prezzi.revisione_prezzi(50000, 120, 132, soglia=5, quota=0.8)
        self.assertEqual(r["valore"], "2000.00")  # 0,8 × (10% − 5%) × 50.000
        self.assertEqual(r["parametri"][4]["fonte"], "parametro indicato")

    def test_errori(self):
        with self.assertRaises(ErroreCalcolo):
            revisione_prezzi.revisione_prezzi(1000, 0, 10)
        with self.assertRaises(ErroreCalcolo):
            revisione_prezzi.revisione_prezzi(1000, 100, 110, tipo="altro")
        with self.assertRaises(ErroreCalcolo):
            revisione_prezzi.revisione_prezzi("mille", 100, 110)
        with self.assertRaises(ErroreCalcolo):
            revisione_prezzi.revisione_prezzi(1000, 100, 110, quota=150)


class Energia(unittest.TestCase):
    def test_fasce(self):
        casi = {
            datetime(2026, 12, 7, 8, 0): "F1",  # lunedì 8:00
            datetime(2026, 12, 7, 18, 45): "F1",
            datetime(2026, 12, 7, 19, 0): "F2",
            datetime(2026, 12, 7, 7, 15): "F2",
            datetime(2026, 12, 7, 6, 45): "F3",
            datetime(2026, 12, 7, 23, 0): "F3",
            datetime(2026, 12, 5, 10, 0): "F2",  # sabato
            datetime(2026, 12, 5, 23, 15): "F3",
            datetime(2026, 12, 6, 12, 0): "F3",  # domenica
            datetime(2026, 12, 8, 12, 0): "F3",  # Immacolata
            datetime(2026, 4, 6, 12, 0): "F3",  # Pasquetta
        }
        for momento, attesa in casi.items():
            self.assertEqual(energia.fascia(momento), attesa, momento)

    def test_serie_e_convenzioni(self):
        serie = [{"data_ora": "2026-12-07T08:00", "valore": "1,5"}, {"data_ora": "2026-12-07 07:45", "valore": 2},
                 {"data": "2026-12-07", "ora": 1, "valore": 4}, {"data": "2026-12-07", "ora": 24, "valore": 8}]
        r = energia.energia_fasce(serie)
        self.assertEqual(r["valore"], {"F1": "1.5", "F2": "2", "F3": "12"})
        self.assertEqual(r["dettagli"]["totale"], "15.5")
        # «fine»: 08:00 è la fine del quarto d'ora 07:45-08:00 → F2
        r = energia.energia_fasce([{"data_ora": "2026-12-07T08:00", "valore": 1}], riferimento="fine")
        self.assertEqual(r["valore"]["F2"], "1")
        # ore 0-23: ora 8 = 08:00-09:00 → F1; ora 24 non esiste
        r = energia.energia_fasce([{"data": "2026-12-07", "ora": 8, "valore": 1}], minuti=60, numerazione_ore="0-23")
        self.assertEqual(r["valore"]["F1"], "1")
        with self.assertRaises(ErroreCalcolo):
            energia.energia_fasce([{"data": "2026-12-07", "ora": 24, "valore": 1}], numerazione_ore="0-23")
        with self.assertRaises(ErroreCalcolo):
            energia.energia_fasce([{"data": "2026-12-07", "ora": 0, "valore": 1}])
        with self.assertRaises(ErroreCalcolo):
            energia.energia_fasce([{"data_ora": "ieri", "valore": 1}])
        with self.assertRaises(ErroreCalcolo):
            energia.energia_fasce([])

    def test_ora_ripetuta(self):
        r = energia.energia_fasce([{"data_ora": "2026-10-25T02:00", "valore": 1}] * 2)
        self.assertEqual(r["valore"]["F3"], "2")
        self.assertTrue(any("ripetuti" in a for a in r["altre_avvertenze"]))


class Conversioni(unittest.TestCase):
    def test_gas(self):
        r = conversioni.converti_gas(10.69, smc=1000, fonte_coefficiente="bolletta di novembre")
        self.assertEqual(r["valore"], "10690")
        self.assertEqual(r["parametri"][1]["fonte"], "bolletta di novembre")
        self.assertEqual(conversioni.converti_gas("10,5", kwh=1050)["valore"], "100")
        for argomenti in ({}, {"smc": 1, "kwh": 1}):
            with self.assertRaises(ErroreCalcolo):
                conversioni.converti_gas(10.5, **argomenti)
        with self.assertRaises(ErroreCalcolo):
            conversioni.converti_gas(0, smc=1)

    def test_generica(self):
        r = conversioni.converti(1000, "0.000187", "kWh", "tep", "fattore indicato")
        self.assertEqual(r["valore"], "0.187")
        self.assertEqual(r["dettagli"]["unita"], "tep")
        with self.assertRaises(ErroreCalcolo):
            conversioni.converti(1, 1, "", "b")


if __name__ == "__main__":
    unittest.main()
