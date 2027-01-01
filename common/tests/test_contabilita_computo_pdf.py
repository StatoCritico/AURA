"""Computi da PDF (common/contabilita/computo_pdf.py): cinque impaginazioni, scansioni, conti rifatti ed errori trovati. Dati inventati.

    python -m unittest common.tests.test_contabilita_computo_pdf
"""

from __future__ import annotations

import random
import shutil
import unittest
from decimal import Decimal as D

from common.contabilita import computo_pdf as C
from common.contabilita import computo_pdf_pagine as G
from common.tests import computi_pdf_prova as T

PAROLE = "scavo muratura intonaco civile di per il la con laterizio cemento armato posa opera compreso ogni onere tubazione in rame diametro 22 mm spessore 1,5 classe C25/30 a norma".split()


def a_caso(n: int, seme: int) -> list[tuple]:
    r, fuori, categoria = random.Random(seme), [], "Opere edili"
    for i in range(n):
        if r.random() < 0.12:
            categoria = r.choice(["Scavi", "Impianto elettrico", "Opere in ferro", "Serramenti"])
        righe = [(" ".join(r.choice(PAROLE) for _ in range(r.randint(0, 5))), r.choice([None, str(r.randint(1, 30))]), f"{r.uniform(0.1, 45):.2f}",
                  r.choice([None, f"{r.uniform(0.1, 9):.2f}"]), r.choice([None, f"{r.uniform(0.1, 3):.2f}"]), False) for _ in range(r.randint(1, 9))]  # fmt: skip
        fuori.append((f"Y{r.randint(1, 40):02d}.{i:03d}.{r.choice('abc')}", " ".join(r.choice(PAROLE) for _ in range(r.randint(9, 60))).capitalize(),
                      r.choice(["m²", "m³", "cad", "kg", "a corpo"]), f"{r.uniform(0.5, 250):.2f}", categoria, righe))  # fmt: skip
    return fuori


class Lettura(unittest.TestCase):
    maxDiff = 4000

    def controlla(self, pdf: bytes, voci=T.VOCI, *, misure=True, quantita=True, categorie=True, um=True):
        dati = C.leggi(pdf)
        letti = [(v["codice"], v["descrizione"], D(v["prezzo"])) for v in dati["voci"]]
        self.assertEqual(letti, [(v[0], v[1], D(v[3])) for v in voci])
        if um:
            self.assertEqual([v["um"] for v in dati["voci"]], [v[2] for v in voci])
        if quantita:
            self.assertEqual([(D(v["quantita"]), D(v["importo"])) for v in dati["voci"]], [(T.quantita(v), T.importo(v)) for v in voci])
        if categorie:
            self.assertEqual([v["categoria"].lower() for v in dati["voci"]], [v[4].lower() for v in voci])
        if misure:
            self.assertEqual([[(m["descrizione"], D(m["quantita"])) for m in v["misure"]] for v in dati["voci"]],
                             [[(r[0], q) for r, q in zip(v[5], T.misure(v), strict=True)] for v in voci])  # fmt: skip
        esito = C.verifica(dati)
        if quantita:
            self.assertEqual((esito["uguale"], esito["totale"], esito["segnalazioni"]), (True, str(T.totale(voci)), []))
        return dati, esito

    def test_con_misure_e_riporti(self):
        dati, _ = self.controlla(T.con_misure(per_pagina=200))
        self.assertEqual((dati["tipo"], dati["pagine"], dati["totale_pdf"]), ("computo", 3, str(T.totale())))
        self.assertEqual([r["verso"] for r in dati["riporti"]], ["a_riportare", "riporto"] * 2)
        self.assertEqual([m["detrazione"] for m in dati["voci"][1]["misure"]], [False, True])
        self.assertEqual({k: dati["voci"][0]["misure"][1][k] for k in C.FATTORI}, {"parti": "2.00", "lunghezza": "3.00", "larghezza": "2.50", "altezza": "0.60"})

    def test_a_righe_con_e_senza_bordi(self):
        for linee in (True, False):
            self.controlla(T.a_righe(linee=linee), misure=False)

    def test_elenco_prezzi(self):
        dati, esito = self.controlla(T.elenco(), misure=False, quantita=False, categorie=False)
        self.assertEqual((dati["tipo"], esito["totale"], esito["conteggi"]["errore"]), ("elenco", None, 0))

    def test_voci_lunghe_su_piu_pagine(self):
        for seme in (1, 2, 3):
            voci = a_caso(40, seme)
            self.controlla(T.con_misure(voci, per_pagina=640), voci)
            self.controlla(T.a_righe(voci), voci, misure=False)

    @unittest.skipUnless(T.SOFFICE, "LibreOffice non c'è")
    def test_stampati_da_libreoffice(self):
        self.controlla(T.foglio(), categorie=False)
        self.controlla(T.documento(), misure=False)

    @unittest.skipUnless(shutil.which("tesseract"), "Tesseract non c'è")
    def test_scansioni(self):
        for pdf, misure in ((T.scansione(T.con_misure()), True), (T.scansione(T.a_righe(), 0.008), False)):
            dati, esito = C.leggi(pdf), None
            esito = C.verifica(dati)
            self.assertEqual((dati["scansioni"], esito["totale"], esito["uguale"], len(dati["voci"])), (dati["pagine"], str(T.totale()), True, 5))
            self.assertEqual([D(v["quantita"]) for v in dati["voci"]], [T.quantita(v) for v in T.VOCI])
            self.assertEqual([len(v["misure"]) for v in dati["voci"]], [2, 2, 2, 1, 1] if misure else [0] * 5)

    def test_pagina_ruotata(self):
        import io

        from pypdf import PdfReader, PdfWriter

        w = PdfWriter()
        for p in PdfReader(io.BytesIO(T.con_misure())).pages:  # il foglio girato e poi raddrizzato con /Rotate
            p.add_transformation((0, 1, -1, 0, 841.89, 0))
            p.mediabox.upper_right = (841.89, 595.28)
            p.cropbox.upper_right = (841.89, 595.28)
            w.add_page(p).rotate(90)
        b = io.BytesIO()
        w.write(b)
        self.controlla(b.getvalue())

    def test_file_sbagliati(self):
        for contenuto, parola in ((b"PK\x03\x04", "non è un PDF"), (b"%PDF-1.4 rotto", "danneggiato")):
            with self.assertRaisesRegex(C.PdfNonValido, parola):
                C.leggi(contenuto)
        with self.assertRaisesRegex(C.PdfNonValido, "non c'è testo"):
            C.interpreta([G.Pagina(1, 595, 842)])
        with self.assertRaisesRegex(C.PdfNonValido, "scansione"):
            C.interpreta([G.Pagina(1, 595, 842, scansione=True, letta=False)])
        f = T._Foglio()
        f.testo(50, 50, "Relazione tecnica senza alcuna tabella dei prezzi")
        with self.assertRaisesRegex(C.PdfNonValido, "titoli delle colonne"):
            C.leggi(f.byte())

    def test_immagine_della_pagina(self):
        self.assertEqual(G.immagine(T.elenco(), 1)[:8], b"\x89PNG\r\n\x1a\n")
        self.assertIsNone(G.immagine(T.elenco(), 9))


class Verifica(unittest.TestCase):
    def esito(self, **cambia):
        chiavi = {"q": lambda x: ("q", 1, 1), "somma": lambda x: ("somma", 2), "importo": lambda x: ("importo", 3), "prezzo": lambda x: ("prezzo", 4)}
        dati = C.leggi(T.con_misure(per_pagina=200, cambia={chiavi[k](v): D(v) for k, v in cambia.items()}))
        return dati, C.verifica(dati)

    def test_misura_sbagliata(self):
        _, e = self.esito(q="125.00")
        s = [x for x in e["segnalazioni"] if x["controllo"] == "misura"][0]
        self.assertEqual((s["voce"], s["riga"], s["pagina"], s["nel_pdf"], s["calcolato"]), ("1 X01.001.a", 1, 1, "125.00", "120.00"))
        self.assertEqual(e["dubbie"], ["v1"])

    def test_somma_e_importo(self):
        _, e = self.esito(somma="52.42", importo="11798.27")
        per = {s["controllo"]: s for s in e["segnalazioni"]}
        self.assertEqual((per["somma"]["nel_pdf"], per["somma"]["calcolato"]), ("52.42", "42.42"))
        self.assertEqual((per["importo"]["voce"], per["importo"]["nel_pdf"], per["importo"]["calcolato"]), ("3 X02.010.005", "11798.27", "10798.27"))
        # il totale stampato segue l'importo sbagliato: AURA lo dice
        self.assertEqual((e["uguale"], e["differenza"], e["totale"]), (False, "-1000.00", str(T.totale())))
        self.assertIn("in meno", e["messaggio"])

    def test_virgola_spostata(self):
        for pdf, k in (("10501.00", 10), ("10.501", None)):
            _, e = self.esito(prezzo=pdf) if k else (None, None)
            if e:
                s = [x for x in e["segnalazioni"] if x["controllo"] == "fattore"]
                self.assertEqual(s[0]["voce"], "4 X02.015")
                self.assertIn(f"fattore {k}", s[0]["messaggio"])
        self.assertEqual([C.fattore(D(a), D(b)) for a, b in (("100", "10"), ("1", "100"), ("99", "100"), ("0", "5"), ("-10", "1"))], [10, 100, None, None, None])

    def test_arrotondamento_e_solo_una_nota(self):
        _, e = self.esito(importo="10798.28")
        self.assertEqual([(s["gravita"], s["controllo"]) for s in e["segnalazioni"] if s["voce"]], [("nota", "arrotondamento")])
        self.assertEqual(e["dubbie"], [])

    def test_voce_tolta_si_vede_dai_riporti(self):
        dati, _ = self.esito()
        dati["voci"].pop(2)
        controlli = {s["controllo"] for s in C.verifica(dati)["segnalazioni"]}
        self.assertLessEqual({"riporto", "numerazione", "totale"}, controlli)

    def test_totale_che_manca_o_diverso(self):
        dati = C.leggi(T.con_misure(totale_stampato=D("999.99")))
        self.assertEqual(dati["totale_pdf"], str(T.totale()))  # il parziale torna; l'altro si segnala
        self.assertIn("999,99", " ".join(s["messaggio"] for s in C.verifica(dati)["segnalazioni"]))
        dati["totali"], dati["totale_pdf"] = [], None
        e = C.verifica(dati)
        self.assertIsNone(e["uguale"])
        self.assertIn("non trovo un totale", e["messaggio"])

    def test_correzioni_dell_utente(self):
        dati, e = self.esito(q="125.00")
        dati["voci"][0]["controllata"] = True
        e = C.verifica(dati)
        self.assertEqual((e["dubbie"], [s["controllata"] for s in e["segnalazioni"]]), ([], [True]))
        dati["voci"][0]["misure"][0]["lunghezza"] = "due"
        self.assertIn("non è una formula", C.verifica(dati)["segnalazioni"][0]["messaggio"])
        dati["voci"][0]["prezzo"] = "x"
        with self.assertRaises(C.PdfNonValido):
            C.verifica(dati)

    def test_stesso_codice_con_prezzo_diverso(self):
        dati, _ = self.esito()
        dati["voci"][1]["codice"] = dati["voci"][0]["codice"]
        self.assertLessEqual({"prezzo_diverso", "um_diversa"}, {s["controllo"] for s in C.verifica(dati)["segnalazioni"]})

    def test_numeri(self):
        casi = {"1.234,56": "1234.56", "1'234,5": "1234.5", "(12,00)": "-12.00", "-3,5": "-3.5", "1.234": "1234", "2.5": "2.5", "12": "12", "1.2.3": None, "abc": None, "": None}
        for t, atteso in casi.items():
            self.assertEqual(C.numero(t), None if atteso is None else D(atteso), t)
        self.assertEqual((C.numero("1,234.56", "."), C.numero("1.234", ".")), (D("1234.56"), D("1.234")))
        self.assertEqual(C._fattore("2*(4,00+3,00)", ",")[0], D(14))

    def test_riporto_di_terreno_non_e_un_riporto(self):
        voci = [("X1", "Riporto di terreno per la formazione di rilevati", "m³", "3.00", "Terre", [("riporto", None, "10.00", "2.00", "1.00", False)]), *T.VOCI]
        dati = C.leggi(T.con_misure(voci))
        self.assertEqual((len(dati["voci"]), dati["voci"][0]["misure"][0]["quantita"]), (6, "20.00"))

    def test_numero_allineato_a_destra_attaccato_al_codice(self):
        """Un Excel stampato: «1» sta a destra nella sua casella, oltre la fine del titolo «Num. Ord.» e a un punto dal codice."""
        def riga(y, *celle):
            return G.Riga([G.Parola(t, a, b, y, y + 6) for t, a, b in celle])

        titoli = [C._Titolo("numero", 55, 68, 0), C._Titolo("codice", 77, 99, 0), C._Titolo("descrizione", 126, 194, 0)]
        corpo = [riga(10 * i, (str(i), 73, 76), ("A01.010.a", 77.2, 101), ("Demolizione", 126, 155)) for i in range(1, 8)]
        c = C._confini(titoli, corpo, 595)
        self.assertEqual([c.di(p.cx) for p in corpo[0].parole], ["numero", "codice", "descrizione"])


if __name__ == "__main__":
    unittest.main()
