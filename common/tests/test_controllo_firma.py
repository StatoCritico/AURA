"""Controllo dell'atto prima della firma: confronto con il contratto, conti, parti vuote, allegati, esito.
    python -m unittest common.tests.test_controllo_firma
"""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from common.controllo_firma import controlli as C
from common.controllo_firma import esito as E
from common.controllo_firma.lavoro import da_analisi
from common.verifica import RisultatoAnalisi

CONTRATTO = C.DatiContratto(codice="26L01", cig=["A012345678"], cup=["B11B22000330004"], importo=Decimal("10000.00"), operatori=["Impianti Esempio S.r.l."],
                            rup="ing. Mario Prova", determina_numero="45", determina_data=date(2026, 3, 10), inizio=date(2026, 4, 1))  # fmt: skip
BUONO = """Determinazione di affidamento
Visto il CIG A012345678 e il CUP B11B22000330004;
Premesso che l'importo contrattuale è di € 10.000,00 oltre IVA 22% pari a € 2.200,00, per un totale di € 12.200,00;
Vista la determina n. 45 del 10/03/2026 e l'allegato I.2 al D.Lgs. 36/2023;
Il RUP è l'ing. Mario Prova; decorrenza dal 01/04/2026.
DETERMINA
di affidare i lavori alla ditta IMPIANTI ESEMPIO SRL, come da allegato A."""


def _prova(testo, contratto=CONTRATTO, **altro):
    fatti, trovati = [], []
    for f in C.DETERMINISTICI:
        x, y = f(C.Atto(testo, None, contratto, **({"allegati_noti": ["Allegato A - Capitolato.pdf"]} | altro)))
        fatti.append(x)
        trovati += y
    return {x["codice"]: x for x in fatti}, trovati


class Deterministici(unittest.TestCase):
    def test_atto_in_ordine(self):
        fatti, trovati = _prova(BUONO)
        self.assertEqual(trovati, [])
        self.assertEqual({x["stato"] for x in fatti.values()}, {E.SUPERATO})

    def _uno(self, testo, titolo, **altro):
        _, trovati = _prova(testo, **altro)
        self.assertEqual([r["titolo"] for r in trovati], [titolo], [r["dettaglio"] for r in trovati])
        return trovati[0]

    def test_codici(self):
        r = self._uno(BUONO.replace("A012345678", "A012345679"), "CIG diverso da quello del contratto")
        self.assertEqual((r["gravita"], r["da"], r["a"], r["frase"]), (E.BLOCCANTE, "A012345679", "A012345678", "A012345679"))
        self._uno(BUONO.replace(" e il CUP B11B22000330004", ""), "Manca il CUP")

    def test_importi_e_conti(self):
        r = self._uno(BUONO.replace("€ 10.000,00 oltre IVA 22% pari a € 2.200,00, per un totale di € 12.200,00", "€ 11.000,00"),
                      "Importo diverso da quello del contratto")  # fmt: skip
        self.assertEqual((r["da"], r["a"]), ("11.000,00", "10.000,00"))
        r = self._uno(BUONO.replace("2.200,00", "2.100,00").replace("12.200,00", "12.100,00"), "IVA sbagliata")
        self.assertEqual((r["da"], r["a"]), ("2.100,00", "2.200,00"))
        self.assertEqual(self._uno(BUONO.replace("12.200,00", "12.300,00"), "Totale sbagliato")["a"], "12.200,00")
        tabella = "\n| Lavori | 8.000,00 |\n| --- | --- |\n| Sicurezza | 2.000,00 |\n| Totale | {} |\n"
        self.assertEqual(_prova(BUONO + tabella.format("10.000,00"))[1], [])
        self.assertEqual(self._uno(BUONO + tabella.format("9.000,00"), "Somma sbagliata")["a"], "10.000,00")
        self.assertEqual(_prova(BUONO + "\nSpesa di € 1.500,00 (millecinquecento/00).")[1], [])
        self._uno(BUONO + "\nSpesa di € 1.500,00 (millecinquanta/00).", "Cifre e lettere diverse")

    def test_nomi_e_date(self):
        self._uno(BUONO.replace("IMPIANTI ESEMPIO", "ALTRA DITTA"), "L'operatore del contratto non compare")
        self._uno(BUONO.replace("Mario Prova", "Luca Altri"), "Il RUP del contratto non compare")
        self.assertEqual(self._uno(BUONO.replace("10/03/2026", "11/03/2026"), "Data della determina diversa")["a"], "10/03/2026")
        self._uno(BUONO.replace("01/04/2026", "31/04/2026"), "Data inesistente")
        self._uno(BUONO.replace("01/04/2026", "02/04/2026"), "Data di inizio diversa da quella del contratto")

    def test_vuoti_e_allegati(self):
        for pezzo in ("[[importo]]", "{{importo}}", "il ________", "n. XXX", "[da completare]", "Da verificare: la durata"):
            _, trovati = _prova(f"{BUONO}\n{pezzo}")
            self.assertTrue(trovati and all(r["controllo"] == "vuoti" for r in trovati), pezzo)
        fatti, trovati = _prova(BUONO + "\nAtto n. …… del ……")
        self.assertEqual((trovati, fatti["vuoti"]["stato"]), ([], E.SUPERATO))  # il numero si assegna dopo
        self._uno(BUONO.replace("allegato A.", "allegato B."), "Allegato B non trovato")
        fatti, _ = _prova(BUONO, allegati_noti=None)
        self.assertEqual(fatti["allegati"]["stato"], E.NON_FATTO)

    def test_senza_contratto_non_fatto(self):
        fatti, trovati = _prova(BUONO, contratto=None)
        self.assertEqual({k for k, x in fatti.items() if x["stato"] == E.NON_FATTO}, {"codici", "importi", "nomi", "date"})
        self.assertNotEqual(E.esito(list(fatti.values()), []), E.SUPERATI)

    def test_dividi(self):
        premesse, dispositivo = C.dividi(BUONO)
        self.assertTrue(premesse.endswith("01/04/2026.") and dispositivo.startswith("di affidare"))
        self.assertIsNone(C.dividi("DETERMINA N. 12 del 1/1/2026\nLettera senza dispositivo"))


class Esito(unittest.TestCase):
    OK = [E.controllo("codici", E.SUPERATO)]  # noqa: RUF012

    def test_esito(self):
        grave, lieve = (E.rilievo("codici", g, "t", "d", da="x", a="y") for g in (E.BLOCCANTE, E.DA_VALUTARE))
        self.assertEqual(E.esito(self.OK, []), E.SUPERATI)
        self.assertEqual(E.esito(self.OK, [lieve]), E.CORREGGERE)
        self.assertEqual(E.esito(self.OK, [lieve | {"decisione": E.IGNORATO}]), E.SUPERATI)
        self.assertEqual(E.esito(self.OK, [grave]), E.NON_FIRMARE)
        self.assertEqual(E.esito(self.OK, [grave | {"decisione": E.ACCETTATO}]), E.NON_FIRMARE)  # accettato ma non ancora corretto
        self.assertEqual(E.esito(self.OK, [grave | {"decisione": E.IGNORATO}]), E.CORREGGERE)  # ignorarlo non lo risolve
        self.assertEqual(E.esito(self.OK, [grave | {"decisione": E.ACCETTATO, "applicato": True}], True), E.CORREGGERE)  # va rifatto
        self.assertEqual(E.esito([*self.OK, E.controllo("norme", E.NON_FATTO)], []), E.CORREGGERE)

    def test_da_verifica(self):
        testo = "Visto l'art. 5 della legge 1/1900 e Mario Prova"
        ra = RisultatoAnalisi(
            riferimenti=[{"testo": "art. 5 della legge 1/1900", "occorrenze": [[8, 33]], "esito": "ABROGATO", "avvisi": ["abrogata"]},
                         {"testo": "x", "occorrenze": [], "esito": "ERRORE_VERIFICA", "avvisi": []}],
            checklist=[{"esito": "NON_CONFORME", "obbligatorio": True, "titolo": "Copertura", "motivazione": "manca", "evidenza": None, "suggerimento": "x"}],
            dati_personali=[{"categoria": "NOME", "priorita": "MEDIA", "motivo": None, "inizio": 36, "fine": 47}], dati_personali_stato="VALUTATI")  # fmt: skip
        fatti, trovati = da_analisi(ra, testo, None, True, True)
        self.assertEqual({x["codice"]: x["stato"] for x in fatti}, {"norme": E.NON_FATTO, "checklist": E.CON_RILIEVI, "dati_personali": E.CON_RILIEVI})
        self.assertEqual([r["titolo"] for r in trovati], ["Norma abrogata", "Copertura", "Dato personale da non pubblicare"])
        self.assertEqual({x["stato"] for x in da_analisi(RisultatoAnalisi(), testo, None, False, False)[0]}, {E.NON_APPLICABILE, E.NON_FATTO})


if __name__ == "__main__":
    unittest.main()
