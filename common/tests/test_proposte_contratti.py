"""Modulo RUP (20/12/2026): controllo dei CIG e dei CUP, nature e campi per natura, sicurezza, importi
calcolati, soglia, controllo assistito degli importi, titoli simili, oggetto compatto, cartella con la fase
01_Istruttoria (anche AQ e contratti applicativi) su una radice temporanea,
codice di riserva, dichiarazioni di conflitto di interessi di RUP e DEC/DL in ODT (senza codice fiscale
né data di nascita, anche da un modello dell'ufficio).
    python -m pytest common/tests/test_proposte_contratti.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

from common import odt  # noqa: E402
from common.contratti import cig as C  # noqa: E402
from common.contratti import moduli_avvio as M  # noqa: E402
from common.contratti import proposte as P  # noqa: E402

# CIG reali (pubblici, dall'ANAC) dei tre sistemi
VALIDI = ("7873253DE6", "Z43256D3A4", "B16115C15A", "A0097FEE5B")
NON_VALIDI = ("945275977F", "Z286855492")

# modulo completo per i lavori (persone e imprese inventate)
COMPLETA = {
    "categoria": "L", "natura": "lavori", "dec_nome": "Ing. Carla Esempio", "dec_email": "carla.esempio@esempio.it",
    "dec_esterno": False, "cse_esterno": True,
    "cse_nome": "Geom. Ugo Prova", "soa_categorie": ["OG1", "OS28"], "tipo_intervento": "manutenzione_straordinaria",
    "cpv_rup": "45261000-4", "oggetto_rup": "Rifacimento della copertura del padiglione principale",
    "motivazione": "Infiltrazioni d'acqua nei reparti", "finanziamento": "aziendale", "opzione": True,
    "importo_opzioni": "10000", "data_completamento": "2027-06-30", "data_opzione": "2027-12-31",
    "sicurezza": "psc_specifico", "importo_base": "100000", "oneri_sicurezza": "5000", "sconto_tipo": "percentuale",
    "sconto_percentuale": "10", "manodopera_tipo": "euro", "manodopera_euro": "42000", "iva_percentuale": "22",
    "piu_preventivi": False, "operatore_nome": "Edilizia Esempio S.r.l.",
    "dichiara_esperienze": True, "dichiara_congruita": True,
}  # fmt: skip
ESTESO = "Lavori di rifacimento della copertura del padiglione principale dell'Ospedale di prova"


class Cig(unittest.TestCase):
    def test_validi_e_sistemi(self):
        for c in VALIDI:
            self.assertTrue(C.cig_valido(c), c)
            self.assertIsNone(C.messaggio_cig(c))
        self.assertTrue(C.cig_valido(" 7873253de6 "))  # spazi e minuscole
        self.assertEqual([C.sistema_cig(c) for c in VALIDI], ["simog", "smartcig", "pcp", "pcp"])

    def test_non_validi(self):
        for c in NON_VALIDI:
            self.assertFalse(C.cig_valido(c), c)
            self.assertIn("controllo", C.messaggio_cig(c))
        for c in ("", "123", "ZZZZZZZZZZ", "Q123456789", "B12345678G"):
            self.assertFalse(C.cig_valido(c), c)
        self.assertIn("10 caratteri", C.messaggio_cig("123"))

    def test_correzioni(self):
        # un carattere sbagliato e due vicini scambiati: la correzione giusta è fra le proposte
        self.assertIn("7873253DE6", C.correzioni_possibili("7873253DE7"))
        self.assertIn("Z43256D3A4", C.correzioni_possibili("Z43265D3A4"))
        self.assertEqual(C.correzioni_possibili("7873253DE6"), [])
        self.assertTrue(all(C.cig_valido(x) for x in C.correzioni_possibili("945275977F")))

    def test_cup(self):
        self.assertTrue(C.cup_valido("J91B25000010005"))
        self.assertTrue(C.cup_valido("j91b25000010005"))
        self.assertFalse(C.cup_valido("J91B2500001000"))
        self.assertFalse(C.cup_valido("191B25000010005"))


class Controllo(unittest.TestCase):
    def test_vuota_e_completa(self):
        errori = P.controlla({}, allegati=0)
        for campo in ("categoria", "natura", "dec_nome", "oggetto_rup", "motivazione", "opzione", "sicurezza",
                      "importo_base", "sconto", "piu_preventivi", "data_completamento", "operatore_nome",
                      "dichiara_esperienze", "dichiara_congruita", "allegati"):
            self.assertIn(campo, errori, campo)
        self.assertNotIn("cpv", errori)  # CPV e CCNL li sceglie l'attivatore
        self.assertEqual(P.controlla(COMPLETA, allegati=1), {})
        self.assertEqual(P.controlla(COMPLETA), {})  # allegati non controllati

    def test_nature_e_categorie(self):
        self.assertEqual(P.nature_ammesse("L"), ("lavori",))
        self.assertEqual(P.natura_predefinita("O"), "servizi_intellettuali")
        self.assertEqual(P.natura_predefinita("U"), "fornitura")  # per la scheda del contratto
        self.assertIn("categoria", P.controlla({**COMPLETA, "categoria": "U", "natura": "fornitura"}))
        self.assertNotIn("U", [c["codice"] for c in P.regole_modulo()["categorie"]])
        self.assertEqual(P.nature_ammesse("F"), ("fornitura", "fornitura_posa"))
        self.assertIsNone(P.natura_predefinita("F"))
        self.assertEqual(len(P.nature_ammesse("R")), 5)
        self.assertIn("natura", P.controlla({**COMPLETA, "natura": "servizi"}))
        self.assertIn("campi", P.regole_modulo()["nature"][0])
        self.assertEqual(P.regole_modulo()["soa_frequenti"], ["OG1", "OG11", "OS28", "OS30"])

    def test_campi_per_natura(self):
        lavori, intellettuali, fornitura = (set(P.campi_visibili(n)) for n in ("lavori", "servizi_intellettuali", "fornitura"))
        self.assertTrue({"cse_nome", "soa_categorie", "iva_percentuale", "manodopera_euro", "oneri_sicurezza"} <= lavori)
        self.assertFalse({"cse_nome", "oneri_sicurezza", "manodopera_euro"} & intellettuali)
        self.assertFalse({"oneri_sicurezza", "manodopera_euro"} & fornitura)  # solo lavori, servizi e posa
        for natura in ("servizi", "fornitura_posa"):
            self.assertTrue({"oneri_sicurezza", "manodopera_euro"} <= set(P.campi_visibili(natura)), natura)
        for natura in P.NATURE:  # DEC, CPV proposto e IVA sempre; l'importo del preventivo è calcolato
            self.assertTrue({"dec_nome", "cpv_rup", "iva_percentuale", "importo_offerto"} <= set(P.campi_visibili(natura)))
            self.assertNotIn("importo_preventivo", P.campi_visibili(natura))
        self.assertNotIn("cpv", lavori)
        self.assertNotIn("ccnl", lavori)
        # date prima dei campi condizionali (ordine del modulo)
        comuni = list(P.CAMPI_COMUNI)
        self.assertLess(comuni.index("data_opzione"), comuni.index("sicurezza"))

    def test_sicurezza_per_natura(self):
        self.assertIn("sicurezza", P.controlla({**COMPLETA, "sicurezza": "informativa_forniture"}))
        servizi = {o.codice for o in P.sicurezza_ammesse("servizi_intellettuali")}
        self.assertEqual(servizi, {"informativa_intellettuali", "esclusione_obblighi"})
        self.assertIn("duvri_semplificato", {o.codice for o in P.sicurezza_ammesse("fornitura_posa")})
        avvisi = P.avvisi_modulo({**COMPLETA, "sicurezza": "duvri_specifico"})
        self.assertTrue(any("prevenzione e protezione" in a for a in avvisi))

    def test_importi(self):
        v = P.calcola(COMPLETA)
        self.assertEqual(v["valore_complessivo"], Decimal("115000.00"))  # base + oneri + opzione
        self.assertEqual(v["sconto_euro"], Decimal("10000.00"))
        self.assertEqual(v["importo_contrattuale"], Decimal("95000.00"))  # base - sconto + oneri
        self.assertEqual(v["manodopera_percentuale"], Decimal("40.0000"))  # su base + oneri
        v = P.calcola({**COMPLETA, "sconto_tipo": "euro", "sconto_euro": "2500", "manodopera_tipo": "percentuale",
                       "manodopera_percentuale": "20"})  # fmt: skip
        self.assertEqual((v["sconto_percentuale"], v["manodopera_euro"]), (Decimal("2.5000"), Decimal("21000.00")))
        # servizi intellettuali: niente oneri
        v = P.calcola({**COMPLETA, "natura": "servizi_intellettuali", "opzione": False})
        self.assertEqual((v["valore_complessivo"], v["importo_contrattuale"], v["manodopera_euro"]),
                         (Decimal("100000.00"), Decimal("90000.00"), None))  # fmt: skip
        self.assertEqual(P.euro("12345.6"), "12.345,60 €")

    def test_soglia_e_date(self):
        e = P.controlla({**COMPLETA, "importo_opzioni": "45000"})  # 100000 + 5000 + 45000 = 150000
        self.assertIn("150.000,00", e["valore_complessivo"])
        self.assertNotIn("valore_complessivo", P.controlla({**COMPLETA, "importo_opzioni": "44999.99"}))
        self.assertIn("successiva", P.controlla({**COMPLETA, "data_opzione": "2027-06-30"})["data_opzione"])
        self.assertEqual(P.data_fine_contratto(COMPLETA), date(2027, 12, 31))
        self.assertEqual(P.data_fine_contratto({**COMPLETA, "opzione": False}), date(2027, 6, 30))
        self.assertIn("motivazione", P.controlla({**COMPLETA, "motivazione": "x" * 1001}))
        # la bozza di AURA con le parti che solo il RUP conosce non si invia finché non è completa
        m = "Il contratto serve per [DA COMPLETARE: perché]."
        self.assertIn("DA COMPLETARE", P.controlla({**COMPLETA, "motivazione": m})["motivazione"])

    def test_dipendente_o_esterno(self):
        """21/12/2026: con il nome indicato, DEC/DL e CSE dicono se sono dipendenti o esterni (cambia la dichiarazione)."""
        e = P.controlla({**COMPLETA, "dec_esterno": None, "cse_esterno": None}, allegati=1)
        self.assertEqual(set(e), {"dec_esterno", "cse_esterno"})
        self.assertNotIn("cse_esterno", P.controlla({**COMPLETA, "cse_nome": None, "cse_esterno": None}, allegati=1))
        servizi = {**COMPLETA, "categoria": "S", "natura": "servizi", "cse_esterno": None}
        self.assertNotIn("cse_esterno", P.controlla(servizi, allegati=1))

    def test_regole(self):
        e = P.controlla({**COMPLETA, "oggetto_rup": "corto", "dec_email": "non-email", "sconto_percentuale": "120",
                         "soa_categorie": ["OG99"], "operatore_piva": "123"})  # fmt: skip
        self.assertEqual(set(e), {"oggetto_rup", "dec_email", "sconto", "soa_categorie", "operatore_piva"})
        self.assertIn("importo_base", P.controlla({**COMPLETA, "importo_base": 0}))
        self.assertIn("manodopera", P.controlla({**COMPLETA, "manodopera_euro": "999999"}))
        self.assertIn("numero_preventivi", P.controlla({**COMPLETA, "piu_preventivi": True, "numero_preventivi": 1}))
        self.assertNotIn("numero_preventivi", P.controlla({**COMPLETA, "piu_preventivi": True, "numero_preventivi": 3}))
        self.assertIn("dichiara_congruita", P.controlla({**COMPLETA, "dichiara_congruita": False}))
        # CUP: può mancare anche con Stato o Regione (22/12/2026); se c'è, ognuno valido
        self.assertEqual(P.controlla({**COMPLETA, "finanziamento": "regione,stato", "cup": None}), {})
        self.assertIn("X1", P.controlla({**COMPLETA, "cup": ["J91B25000010005", "x1"]})["cup"])
        self.assertEqual(P.controlla({**COMPLETA, "finanziamento": "stato", "cup": ["J91B25000010005"]}), {})
        self.assertEqual(P.codici_cup("j91b25000010005"), ["J91B25000010005"])
        self.assertEqual(P.finanziamenti("regione, stato"), ["stato", "regione"])
        self.assertEqual(P.categorie_soa("og1, os12-a"), ["OG1", "OS12-A"])
        self.assertIn("categoria", P.controlla({**COMPLETA, "categoria": "Q"}))

    def test_correzioni_modulo_2212(self):
        """DEC sempre obbligatorio, oneri e manodopera (mai zero), scadenza con le opzioni successiva, IVA, CPV."""
        for natura, categoria in (("servizi_intellettuali", "I"), ("fornitura", "F"), ("servizi", "S")):
            e = P.controlla({**COMPLETA, "categoria": categoria, "natura": natura, "dec_nome": " "})
            self.assertIn("obbligatorio", e["dec_nome"], natura)
        senza = P.controlla({**COMPLETA, "oneri_sicurezza": None, "manodopera_euro": None})
        self.assertEqual(set(senza), {"oneri_sicurezza", "manodopera"})
        for zero in ({"oneri_sicurezza": 0}, {"oneri_sicurezza_tipo": "percentuale", "oneri_sicurezza_percentuale": 0}):
            self.assertEqual(set(P.controlla({**COMPLETA, **zero})), {"oneri_sicurezza"}, zero)
        for zero in ({"manodopera_euro": 0}, {"manodopera_tipo": "percentuale", "manodopera_percentuale": 0}):
            self.assertEqual(set(P.controlla({**COMPLETA, **zero})), {"manodopera"}, zero)
        self.assertEqual(set(P.controlla({**COMPLETA, "cpv_rup": None})), {"cpv_rup"})
        self.assertIn("data_opzione", P.controlla({**COMPLETA, "data_opzione": COMPLETA["data_completamento"]}))
        self.assertIn("iva_percentuale", P.controlla({**COMPLETA, "iva_percentuale": 21}))
        self.assertEqual(P.controlla({**COMPLETA, "iva_percentuale": None}), {})  # vale il 22
        self.assertIn("cpv_rup", P.controlla({**COMPLETA, "cpv_rup": "4526"}))
        self.assertEqual(P.controlla({**COMPLETA, "cpv_rup": "45261000-4", "oggetto_rup": "Lavori di prova " * 100}), {})

    def test_offerta_a_prezzi_unitari(self):
        pu = {**COMPLETA, "sconto_tipo": "offerta_pu", "sconto_percentuale": None, "importo_offerto": "92000"}
        v = P.calcola(pu)
        self.assertEqual((v["sconto_euro"], v["sconto_percentuale"], v["importo_contrattuale"]),
                         (Decimal("8000.00"), Decimal("8.0000"), Decimal("97000.00")))  # fmt: skip
        self.assertEqual(P.controlla(pu), {})
        self.assertIn("sconto", P.controlla({**pu, "importo_offerto": None}))
        self.assertIn("sconto", P.controlla({**pu, "importo_offerto": "100001"}))
        self.assertIn("97.000,00 €", P.dichiarazioni(pu)[1])
        # base con gli oneri inclusi: anche il totale offerto li comprende (stessa base ribassabile, stesso contratto)
        inclusi = {**pu, "importo_base": "105000", "oneri_inclusi": True, "importo_offerto": "97000"}
        v = P.calcola(inclusi)
        self.assertEqual((v["sconto_euro"], v["sconto_percentuale"], v["importo_contrattuale"]),
                         (Decimal("8000.00"), Decimal("8.0000"), Decimal("97000.00")))  # fmt: skip
        self.assertEqual(P.controlla(inclusi), {})
        self.assertIn("sconto", P.controlla({**inclusi, "importo_offerto": "105001"}))

    def test_dichiarazioni(self):
        testi = P.dichiarazioni(COMPLETA)
        self.assertIn("Edilizia Esempio S.r.l.", testi[0])
        self.assertIn("95.000,00 €", testi[1])

    def test_oggetto_esteso_dell_amministrativo(self):
        self.assertEqual(P.controlla_oggetto_esteso("  "), {"oggetto_esteso": P.CONFERMA_OGGETTO})
        self.assertIn("oggetto compatto", P.controlla_oggetto_esteso("di del della")["oggetto_esteso"])
        self.assertEqual(P.controlla_oggetto_esteso(ESTESO), {})
        self.assertEqual(P.proponi_oggetto_compatto(ESTESO), "LavoriRifacimento")

    def test_oggetto_compatto(self):
        self.assertEqual(P.proponi_oggetto_compatto("Manutenzione del verde delle sedi di pianura"), "ManutenzioneVerdeSedi")
        self.assertEqual(P.proponi_oggetto_compatto("Lavori PNRR all'Ospedale di Prova"), "LavoriPNRROspedaleProva")
        self.assertEqual(P.proponi_oggetto_compatto("Città più già"), "CittaPiuGia")
        self.assertLessEqual(len(P.proponi_oggetto_compatto("Elettrocardiografopolifunzionale portatile")), 25)
        self.assertEqual(P.proponi_oggetto_compatto(None), "")
        for testo, valido in (("Copertura_Padiglione_A", True), ("Verde", True), ("a b", False), ("___", False),
                              ("Città", False), ("A" * 26, False), ("..\\x", False)):  # fmt: skip
            self.assertEqual(P.compatto_valido(testo), valido, testo)

    def test_titoli_simili(self):
        candidati = [{"tipo": "contratto", "id": 1, "codice": "25L07", "titolo": "Rifacimento copertura padiglione principale"},
                     {"tipo": "contratto", "id": 2, "codice": "25S01", "titolo": "Pulizie delle sedi"},
                     {"tipo": "proposta", "id": "x", "codice": None, "titolo": "Manutenzione del verde"}]  # fmt: skip
        simili = P.titoli_simili("Lavori di rifacimento della copertura del padiglione principale", candidati)
        self.assertEqual([x["id"] for x in simili], [1])
        self.assertGreaterEqual(simili[0]["punteggio"], P.SOGLIA_SIMILI)
        self.assertLess(P.somiglianza("Pulizie delle sedi", "Rifacimento copertura"), 0.3)
        self.assertEqual(P.somiglianza("", "x"), 0.0)


class ControlloImporti(unittest.TestCase):
    TESTO = ("Preventivo n. 12 – Edilizia Esempio S.r.l.\nLavori a corpo: € 100.000,00\nSconto 10%\n"
             "Oneri per la sicurezza non soggetti a ribasso 5.000,00 euro\nTOTALE OFFERTA 95.000,00 €\nIVA 22%")

    def test_importi_nel_testo(self):
        valori = {x["valore"] for x in P.importi_nel_testo(self.TESTO)}
        self.assertEqual(valori, {Decimal("100000.00"), Decimal("5000.00"), Decimal("95000.00")})
        self.assertEqual([x["valore"] for x in P.importi_nel_testo("EUR 1,234.56 e 12.345")], [Decimal("1234.56")])
        tabella = {x["valore"] for x in P.importi_nel_testo("riga 1 4.500,00\n", anche_senza_valuta=True)}
        self.assertEqual(tabella, {Decimal("4500.00")})

    def test_confronto(self):
        trovati = [x["valore"] for x in P.importi_nel_testo(self.TESTO)]
        esito = P.confronta_importi(COMPLETA, trovati)
        self.assertTrue(esito["coerente"])
        self.assertEqual({v["esito"] for v in esito["voci"]}, {"coerente"})
        esito = P.confronta_importi({**COMPLETA, "sconto_percentuale": "8"}, trovati)
        self.assertFalse(esito["coerente"])
        self.assertTrue(any("mporto contrattuale" in m for m in esito["messaggi"]), esito["messaggi"])
        esito = P.confronta_importi(COMPLETA, trovati, dal_modello={"totale": 96000, "iva_percentuale": 10})
        self.assertEqual(len(esito["messaggi"]), 2)

    def test_compila_dal_preventivo(self):
        letti = P.importi_dal_testo(self.TESTO)
        campi = P.compila_importi({"natura": "lavori", "iva_percentuale": 22}, letti)
        self.assertEqual((campi["importo_base"], campi["oneri_sicurezza"], campi["sconto_percentuale"], campi["iva_percentuale"]),
                         (Decimal("100000.00"), Decimal("5000.00"), Decimal("10"), Decimal("22")))  # fmt: skip
        self.assertEqual(P.calcola({"natura": "lavori", **campi})["importo_contrattuale"], Decimal("95000.00"))
        # i campi già scritti restano, a meno di chiederlo; niente oneri nei servizi intellettuali
        dati = {"natura": "lavori", "importo_base": 1, "oneri_sicurezza": 100, "sconto_euro": 0, "iva_percentuale": 10}
        self.assertEqual(P.compila_importi(dati, letti), {})
        self.assertIn("importo_base", P.compila_importi(dati, letti, sostituisci=True))
        self.assertNotIn("oneri_sicurezza", P.compila_importi({"natura": "servizi_intellettuali"}, letti))
        # solo il totale: base = totale e nessuno sconto inventato; il totale con l'IVA non conta
        solo = P.importi_dal_testo("Totale imponibile € 8.000,00\nIVA 10% € 800,00\nTotale IVA inclusa € 8.800,00")
        campi = P.compila_importi({"natura": "fornitura", "iva_percentuale": 22}, solo)
        self.assertEqual((campi["importo_base"], campi["iva_percentuale"]), (Decimal("8000.00"), Decimal("10")))
        self.assertEqual(P.compila_importi({"natura": "lavori"}, P.importi_dal_testo("")), {})

    def test_confronto_non_verificabile(self):
        """Un modulo senza importi o un preventivo senza importi non sono «coerenti» (22/12/2026)."""
        trovati = [x["valore"] for x in P.importi_nel_testo(self.TESTO)]
        vuoto = P.confronta_importi({"natura": "servizi_intellettuali"}, trovati)
        self.assertIsNone(vuoto["coerente"])
        self.assertIn("Nel modulo manca ancora l'importo contrattuale", vuoto["messaggi"][0])
        senza = P.confronta_importi(COMPLETA, [])
        self.assertEqual((senza["coerente"], senza["messaggi"]), (None, [P.NESSUN_IMPORTO]))
        solo_uno = P.confronta_importi({**COMPLETA, "sconto_percentuale": None}, trovati)
        self.assertIsNone(solo_uno["coerente"])
        ind = P.importi_individuati(P.importi_nel_testo("Primo anno € 40.000 secondo € 34.000 totale € 108.000,00"),
                                    {"totale": 108000})  # fmt: skip
        self.assertEqual([int(x["valore"]) for x in ind], [108000, 40000, 34000])
        self.assertEqual(ind[0]["etichetta"], "Totale offerto, IVA esclusa")
        lungo = "Offerta di prova. " + "premessa " * 3000 + "Totale € 108.000,00 oltre IVA"
        self.assertIn("108.000,00", P.testo_per_importi(lungo))
        self.assertLessEqual(len(P.testo_per_importi(lungo)), 12100)

    def test_oneri_in_percentuale_e_inclusi(self):
        d = {"natura": "lavori", "importo_base": 100000, "oneri_sicurezza_tipo": "percentuale",
             "oneri_sicurezza_percentuale": 5, "sconto_tipo": "percentuale", "sconto_percentuale": 10}  # fmt: skip
        v = P.calcola(d)
        self.assertEqual([int(v[k]) for k in ("oneri_euro", "base_ribassabile", "valore_complessivo", "importo_contrattuale")],
                         [5000, 100000, 105000, 95000])  # fmt: skip
        v = P.calcola({**d, "importo_base": 105000, "oneri_inclusi": True})  # a scorporo: 105.000 × 100/105
        self.assertEqual([int(v[k]) for k in ("oneri_euro", "base_ribassabile", "valore_complessivo", "importo_contrattuale")],
                         [5000, 100000, 105000, 95000])  # fmt: skip
        v = P.calcola({**d, "oneri_inclusi": True})  # non tondo: i due pezzi ridanno sempre l'importo scritto
        self.assertEqual((str(v["base_ribassabile"]), str(v["oneri_euro"]), str(v["valore_complessivo"])),
                         ("95238.10", "4761.90", "100000.00"))  # fmt: skip
        v = P.calcola({**d, "importo_base": 105000, "oneri_inclusi": True, "oneri_sicurezza_tipo": "euro", "oneri_sicurezza": 5000})
        self.assertEqual(v["oneri_percentuale"], 5)
        # modulo di prima: solo gli euro, senza tipo
        self.assertEqual(int(P.calcola({"natura": "lavori", "importo_base": 100000, "oneri_sicurezza": 2000})["oneri_euro"]), 2000)
        self.assertNotIn("oneri_sicurezza", P.controlla({**COMPLETA, **d}))
        self.assertIn("oneri_sicurezza", P.controlla({**COMPLETA, **d, "oneri_sicurezza_percentuale": None}))
        self.assertIn("oneri_sicurezza", P.controlla({**COMPLETA, **d, "oneri_sicurezza_percentuale": 120}))
        self.assertIn("oneri_sicurezza", P.controlla({**COMPLETA, "oneri_sicurezza_tipo": "euro", "oneri_sicurezza": 100000,
                                                      "oneri_inclusi": True}))  # fmt: skip

    def test_testo_per_cpv_e_file(self):
        testo = P.testo_per_cpv({**COMPLETA, "oggetto_esteso": ESTESO}, ["Preventivo tetto"])
        for atteso in ("rifacimento", "Infiltrazioni", "Manutenzione straordinaria", "OS28", "Preventivo tetto"):
            self.assertIn(atteso, testo)
        self.assertEqual(P.tipo_file("a.pdf", b"%PDF-1.4"), ".pdf")
        self.assertIsNone(P.tipo_file("a.pdf", b"PK\x03\x04"))
        self.assertIsNone(P.tipo_file("a.exe", b"MZ"))
        self.assertEqual(P.tipo_file("foto.JPG", b"\xff\xd8\xff\xe0"), ".jpg")
        self.assertEqual(P.nome_allegato('../pre:vent"ivo.pdf'), "pre vent ivo.pdf")


class Cartella(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.radice = Path(self.tmp.name) / "CONTRATTI"
        self.radice.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_regole_cartelle(self):
        self.assertEqual(P.cartella_relativa("26L20", "AS", "TettoLugo"), "26/L/26L20_AS_TettoLugo")
        self.assertEqual(P.cartella_relativa("AQ03", "AS", "ManutVerde"), "AQ03_ManutVerde")
        self.assertEqual(P.cartella_relativa("AQ03CA02", "AS", "VerdeLugo", "AQ03_ManutVerde"),
                         "AQ03_ManutVerde/AQ03CA02_VerdeLugo")  # fmt: skip
        self.assertEqual(P.percorso_cartella_db("26/L/26L20_AS_TettoLugo"), "CONTRATTI\\26\\L\\26L20_AS_TettoLugo")

    def test_crea_senza_sovrascrivere(self):
        cartella, avvisi = P.crea_cartella(self.radice, "26/L/26L20_AS_TettoLugo")
        self.assertEqual(avvisi, [])
        self.assertTrue((cartella / "01_Istruttoria").is_dir())  # fase v06 01 (modulo RUP, dichiarazioni, preventivo)
        (cartella / "01_Istruttoria" / "esistente.txt").write_text("non toccare")
        di_nuovo, avvisi = P.crea_cartella(self.radice, "26/L/26L20_AS_TettoLugo")
        self.assertEqual(di_nuovo, cartella)
        self.assertIn("esisteva già", avvisi[0])
        self.assertEqual((cartella / "01_Istruttoria" / "esistente.txt").read_text(), "non toccare")
        aq, _ = P.crea_cartella(self.radice, "AQ03_ManutVerde/AQ03CA02_VerdeLugo")
        self.assertTrue((self.radice / "AQ03_ManutVerde" / "AQ03CA02_VerdeLugo" / "01_Istruttoria").is_dir())
        self.assertIsNotNone(aq)

    def test_fuori_radice_e_senza_radice(self):
        self.assertIsNone(P.crea_cartella(self.radice, "../fuori")[0])
        self.assertFalse((Path(self.tmp.name) / "fuori").exists())
        cartella, avvisi = P.crea_cartella(Path(self.tmp.name) / "non_montata", "26/L/X")
        self.assertIsNone(cartella)
        self.assertIn("Cartella non creata", avvisi[0])

    def test_radice_da_ambiente(self):
        from common import percorsi

        vecchia = os.environ.get(percorsi.AMBIENTE_RADICE)
        os.environ[percorsi.AMBIENTE_RADICE] = str(self.radice)
        try:
            self.assertEqual(percorsi.percorso("contratti"), self.radice)
        finally:
            if vecchia is None:
                os.environ.pop(percorsi.AMBIENTE_RADICE)
            else:
                os.environ[percorsi.AMBIENTE_RADICE] = vecchia

    def test_codice_di_riserva(self):
        self.assertEqual(P.codice_di_riserva(2026, "L", progressivi=[3, 19]), ("26L20", 20))
        self.assertEqual(P.codice_di_riserva(2026, "S", progressivi=[99]), ("26S100", 100))
        self.assertEqual(P.codice_di_riserva(2026, "S", progressivi=[], tipo="AQ", codici_aq=["AQ01", "AQ07"]), ("AQ08", None))
        self.assertEqual(P.codice_di_riserva(2026, "S", progressivi=[], tipo="CA", codice_padre="AQ03",
                                             codici_figli=["AQ03CA01", "AQ03CA04"]), ("AQ03CA05", None))  # fmt: skip


class Dichiarazioni(unittest.TestCase):
    DATI = {"codice": "26L20", "oggetto_esteso": "Rifacimento della copertura", "cig": "7873253DE6",
            "cup": "J91B25000010005", "rup_nome": "Ing. Mario Esempio", "dec_nome": "Carla Esempio",
            "dec_ruolo": "DL", "data": None,
            # dati che NON devono finire nei file (decisione dell'11/12)
            "rup_codice_fiscale": "XXXYYY70A01Z000X", "rup_data_nascita": "01/01/1970"}  # fmt: skip

    def test_segnaposto_rup_e_dl(self):
        with tempfile.TemporaryDirectory() as t:
            cartella = Path(t)
            file, avvisi = M.scrivi_dichiarazioni(cartella, self.DATI, modelli=Path(t) / "nessun_modello")
            self.assertEqual([f.name for f in file],
                             ["01_DichiarazioneConflittoRUP_26L20.odt", "01_DichiarazioneConflittoDL_26L20.odt"])  # fmt: skip
            self.assertEqual(avvisi, [])
            rup = odt.estrai_testo(file[0].read_bytes())
            self.assertTrue(rup.startswith(M.BOZZA))
            for atteso in ("26L20", "Rifacimento della copertura", "7873253DE6", "J91B25000010005",
                           "Ing. Mario Esempio", "art. 16", "Responsabile Unico del Progetto", "Luogo e data", "Firma"):
                self.assertIn(atteso, rup)
            dl = odt.estrai_testo(file[1].read_bytes())
            self.assertIn("Direttore dei lavori (DL)", dl)
            self.assertIn("Carla Esempio", dl)
            for testo in (rup, dl):  # niente codice fiscale né data di nascita
                self.assertNotIn("XXXYYY70A01Z000X", testo)
                self.assertNotIn("01/01/1970", testo)
                self.assertNotIn("codice fiscale", testo.lower())
                self.assertNotIn("nato/a", testo)
            file[0].write_bytes(b"modificato a mano")
            _, avvisi = M.scrivi_dichiarazioni(cartella, self.DATI)
            self.assertEqual(len(avvisi), 2)
            self.assertEqual(file[0].read_bytes(), b"modificato a mano")  # mai sovrascritto

    def test_dec_per_le_altre_categorie(self):
        self.assertEqual((M.ruolo_dec("L"), M.ruolo_dec("S"), M.ruolo_dec(None)), ("DL", "DEC", "DEC"))
        with tempfile.TemporaryDirectory() as t:
            file, _ = M.scrivi_dichiarazioni(Path(t), {**self.DATI, "dec_ruolo": "DEC"}, modelli=Path(t) / "no")
            self.assertEqual(file[1].name, "01_DichiarazioneConflittoDEC_26L20.odt")

    def test_modello_dell_ufficio(self):
        with tempfile.TemporaryDirectory() as t:
            modelli = Path(t) / "modelli"
            modelli.mkdir()
            (modelli / "DichiarazioneConflittoRUP.odt").write_bytes(
                odt.nuovo_odt(["Modello RUP {{ codice }}", "Io {{ nome }}, {{ ruolo_esteso }}: {{ oggetto_esteso }}"]))
            (modelli / "DichiarazioneConflittoDEC.odt").write_bytes(odt.nuovo_odt(["Modello DEC {{ nome }} ({{ ruolo }})"]))
            uscita = Path(t) / "01_Istruttoria"
            uscita.mkdir()
            vecchia = os.environ.get(M.AMBIENTE_MODELLI)
            os.environ[M.AMBIENTE_MODELLI] = str(modelli)
            try:
                file, avvisi = M.scrivi_dichiarazioni(uscita, self.DATI)
            finally:
                if vecchia is None:
                    os.environ.pop(M.AMBIENTE_MODELLI)
                else:
                    os.environ[M.AMBIENTE_MODELLI] = vecchia
            self.assertEqual(avvisi, [])
            rup = odt.estrai_testo(file[0].read_bytes())
            self.assertIn("Modello RUP 26L20", rup)
            self.assertIn("Io Ing. Mario Esempio, Responsabile Unico del Progetto (RUP): Rifacimento", rup)
            self.assertNotIn(M.BOZZA, rup)
            # manca il modello del DL: vale quello del DEC
            self.assertEqual(odt.estrai_testo(file[1].read_bytes()), "Modello DEC Carla Esempio (DL)")


if __name__ == "__main__":
    unittest.main()
