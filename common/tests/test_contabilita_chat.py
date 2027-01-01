"""Computo in Chat AI: letture, controllo dei numeri, una modifica alla volta.

    python -m unittest common.tests.test_contabilita_chat
"""

from __future__ import annotations

import unittest
from copy import deepcopy
from decimal import Decimal

from common.contabilita import computo_bozza as B
from common.contabilita import computo_chat as C


def voce(codice, prezzo, categoria, *misure, **altro):
    return {"voce_id": 1, "codice": codice, "descrizione": f"Voce {codice}", "um": "mq", "prezzo": prezzo, "categoria": categoria, "misure": list(misure), **altro}


DATI = {"voci": [voce("A01", "10", "Demolizioni", {"lunghezza": "5", "altezza": "3"}, {"descrizione": "porta", "lunghezza": "2", "detrazione": True}),
                 voce("B02", "100", "Finiture", {"parti": "2"}), voce("B03", "1", "Finiture", quantita="7"), voce("B04", None, None)]}  # fmt: skip


class Letture(unittest.TestCase):
    doc = B.documento(DATI)

    def test_voci(self):
        r = C.voci(self.doc, "voce b")
        self.assertEqual((r["righe_trovate"], r["importo_di_tutte_le_trovate"], r["totale_del_computo"]), (3, "207.00", "337.00"))
        self.assertEqual([v["codice"] for v in C.voci(self.doc, ordina="importo", limite=2)["voci"]], ["B02", "A01"])
        self.assertEqual([v["voce"] for v in C.voci(self.doc, senza_misure=True)["voci"]], [3, 4])
        self.assertEqual(C.voci(self.doc, categoria_="finit")["righe_trovate"], 2)
        self.assertEqual([m["misura"] for m in C.voce(self.doc, 1)["misure"]], ["5 × 3", "− 2"])
        with self.assertRaises(C.ModificaNonValida):
            C.voce(self.doc, 9)

    def test_totali(self):
        r = C.totali(self.doc)
        self.assertEqual([(x["categoria"], x["importo"], x["percentuale"]) for x in r["categorie"]],
                         [("Finiture", "207.00", "61.42"), ("Demolizioni", "130.00", "38.58"), ("Senza categoria", "0", "0.00")])  # fmt: skip
        self.assertEqual((r["voci_senza_misure"], r["voci_senza_importo"], r["voci_piu_pesanti"][0]["codice"]), (2, 1, "B02"))
        self.assertIsNone(C.totali(B.documento({"voci": [voce("A", None, None)]}))["voci_piu_pesanti"][0]["percentuale"])

    def test_confronto(self):
        altra = deepcopy(DATI)
        altra["voci"][1]["misure"][0]["parti"] = "3"
        del altra["voci"][2]
        r = C.confronto(self.doc, B.documento(altra))
        self.assertEqual((r["righe_trovate"], r["differenza"], r["differenze_maggiori"][0]["codice"]), (2, "93.00", "B02"))


class Numeri(unittest.TestCase):
    def test_numeri_scritti(self):
        for testo, attesi in (("metti 5 x 3 con altezza 2,70 m", {"5", "3", "2.70"}), ("voce 3 riga 2: 12,5 mq", {"12.5"}), ("A05.001 lunghezza 4.20", {"4.20"}),
                              ("due pareti 5x3x2,7", {"2", "5", "3", "2.7"}), ("1.250,50 euro", {"1250.50"}), ("il 31/12/2026 la voce 01.02.003 vale 7", {"7"}),
                              ("voci 3 e 4, larghezza 5", {"5"}), ("1.250 mq", {"1250", "1.250"}), ("superficie 12mq", {"12"}), ("SAL 2 del piano 1", set())):  # fmt: skip
            self.assertEqual(C.numeri(testo), {Decimal(x) for x in attesi}, testo)

    def test_misura_solo_con_i_numeri_dell_utente(self):
        self.assertEqual(C.controlla_misura({"lunghezza": "5.00", "altezza": "2,7", "descrizione": "Parete nord"}, ["una parete da 5 x 2,70"]),
                         {"lunghezza": "5,00", "altezza": "2,7", "descrizione": "Parete nord"})  # fmt: skip
        self.assertEqual(C.controlla_misura({"lunghezza": "2*(4,00+3,00)"}, ["perimetro 2 x (4,00 + 3,00)"]), {"lunghezza": "2*(4,00+3,00)"})
        for misura, messaggi in (({"lunghezza": "6"}, ["5 x 3"]), ({"lunghezza": "5+3"}, ["5 x 3"]), ({"lunghezza": "15"}, ["5 x 3"]), ({"lunghezza": "3"}, ["cambia la voce 3"]),
                                 ({"lunghezza": "5", "altezza": "2,70"}, ["è lunga 5"]), ({}, ["5"]), ({"lunghezza": "boh"}, ["boh"]), ({"lunghezza": "5"}, []),
                                 ({"lunghezza": "5", "descrizione": "parete da 40 mq"}, ["lunga 5"])):  # fmt: skip
            with self.assertRaises(C.ModificaNonValida, msg=str((misura, messaggi))):
                C.controlla_misura(misura, messaggi)

    def test_numeri_della_risposta(self):
        letti = [{"totale": "12340.25", "voci": [{"quantita": "15.50", "percentuale": 61.42}]}]
        self.assertEqual(C.non_letti("Il totale è 12.340,25 € (circa 12.340 €): 15,5 mq, il 61,4%.", letti, []), [])
        self.assertEqual(C.non_letti("Costa 99,50 € e sono 20 mq, voce 3 del 31/12/2026", letti, []), ["99,50", "20"])
        self.assertEqual(C.non_letti("Hai scritto 20 mq", letti, ["metti 20 mq"]), [])
        self.assertEqual(C.nascondi("Costa 99,50 €, non 199,50 €", ["99,50"]), "Costa [numero non presente nei dati] €, non 199,50 €")


class Modifiche(unittest.TestCase):
    def test_una_modifica(self):
        prima = deepcopy(DATI)
        d = C.applica(DATI, {"azione": C.MISURA, "voce": 1, "codice": "A01", "riga": 1, "misura": {"lunghezza": "6"}})
        self.assertEqual(d["voci"][0]["misure"][0], {"lunghezza": "6"})
        e = C.effetto(DATI, d, {"azione": C.MISURA, "voce": 1, "codice": "A01", "riga": 1, "misura": {"lunghezza": "6"}})
        self.assertEqual((e["misura_prima"], e["misura_dopo"], e["quantita_prima"], e["quantita_dopo"], e["differenza"]), ("5 × 3", "6", "13.00", "4.00", "-90.00"))
        self.assertEqual(len(C.applica(DATI, {"azione": C.TOGLI, "voce": 2, "codice": "b02"})["voci"]), 3)
        nuova = C.applica(DATI, {"azione": C.AGGIUNGI, "codice": "Z", "misura": {"parti": "3"}, "categoria": "Finiture"}, voce("Z", "2", None))
        self.assertEqual((nuova["voci"][-1]["prezzo"], nuova["voci"][-1]["categoria"]), ("2", "Finiture"))
        self.assertEqual(C.effetto(DATI, nuova, {"azione": C.AGGIUNGI, "misura": {"parti": "3"}})["importo_dopo"], "6.00")
        self.assertEqual(DATI, prima)

    def test_rifiutate(self):
        for m in ({"azione": C.TOGLI, "voce": 2, "codice": "A01"}, {"azione": C.TOGLI, "voce": 9, "codice": "A01"}, {"azione": "altro", "voce": 1, "codice": "A01"},
                  {"azione": C.MISURA, "voce": 1, "codice": "A01", "riga": 5, "misura": {}}, {"azione": C.MISURA, "voce": 3, "codice": "B03", "misura": {"parti": "1"}},
                  {"azione": C.AGGIUNGI, "codice": "Z"}):  # fmt: skip
            with self.assertRaises(C.ModificaNonValida, msg=str(m)):
                C.applica(DATI, m)

    def test_l_origine_resta(self):
        o = {"tipo": "ifc", "versione": "v", "guid": "g", "regola": "r", "scritto": {"lunghezza": "5"}}
        d = {"voci": [voce("A01", "1", None, {"descrizione": "Muro", "lunghezza": "5", "origine": o})]}
        self.assertEqual(C.applica(d, {"azione": C.MISURA, "voce": 1, "codice": "A01", "riga": 1, "misura": {"lunghezza": "6"}})["voci"][0]["misure"],
                         [{"descrizione": "Muro", "lunghezza": "6", "origine": o}])  # fmt: skip


if __name__ == "__main__":
    unittest.main()
