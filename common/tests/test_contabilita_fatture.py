"""Lettura delle fatture elettroniche e dei PDF, controlli sulla fattura.  python -m unittest common.tests.test_contabilita_fatture"""

from __future__ import annotations

import asyncio
import base64
import io
import unittest
import zipfile
from datetime import date
from decimal import Decimal as D

from common.contabilita import controlli_fatture as CF
from common.contabilita import fattura_pdf as PDF
from common.contabilita import fatturapa as FP
from common.tests import fatture_finte as X


def una(contenuto: bytes, nome="f.xml") -> FP.FatturaLetta:
    return FP.leggi_file(contenuto, nome).file[0].fatture[0]


def livelli(f) -> dict[str, str]:
    return {v["codice"]: v["livello"] for v in CF.controlli_documento(f)}


class Lettura(unittest.TestCase):
    def test_semplice(self):
        f = una(X.semplice(sal=2))
        self.assertEqual((f.numero, f.data, f.tipo_documento, f.segno), ("12/PA", date(2026, 3, 10), "TD01", 1))
        self.assertEqual((f.fornitore, f.fornitore_piva), ("Impresa Esempio S.r.l.", X.PIVA_IMPRESA))
        self.assertEqual((f.imponibile, f.iva, f.totale, f.netto_a_pagare), (D("10000.00"), D("2200.00"), D("12200.00"), D("10000.00")))
        self.assertEqual((f.cig, f.cup, f.split_payment, f.data_scadenza), ([X.CIG1], [X.CUP1], True, date(2026, 5, 9)))
        self.assertEqual(f.dati["sal"], ["2"])
        self.assertEqual(f.dati["cessionario"]["piva"], X.PIVA_ENTE)
        self.assertNotIn(X.IBAN, str(f))
        self.assertEqual(f.dati["pagamenti_previsti"][0]["iban"], "IT60 … 3456")
        self.assertEqual(set(livelli(f).values()), {"ok"})

    def test_prefissi_e_codifiche(self):
        base = una(X.semplice())
        for variante in (X.con_prefisso(X.semplice(), "p"), X.con_prefisso(X.semplice(), "ns2"), X.con_tutto_prefissato(X.semplice()),
                         b"\xef\xbb\xbf" + X.semplice(), X.semplice().decode().replace("UTF-8", "UTF-16").encode("utf-16")):  # fmt: skip
            self.assertEqual(una(variante), base)

    def test_lotto(self):
        fatture = FP.leggi_file(X.lotto(), "lotto.xml").file[0].fatture
        self.assertEqual([(f.numero, f.cig, f.imponibile, f.posizione) for f in fatture],
                         [("L/1", [X.CIG1], D("500.00"), 1), ("L/2", [X.CIG2], D("700.00"), 2)])  # fmt: skip
        self.assertEqual(fatture[1].dati["lotto"], {"posizione": 2, "totale": 2})

    def test_parcella(self):
        f = una(X.parcella())
        self.assertEqual((f.cassa, f.ritenuta, f.imponibile, f.iva, f.totale), (D("40.00"), D("200.00"), D("1040.00"), D("228.80"), D("1268.80")))
        self.assertEqual((f.split_payment, f.netto_a_pagare), (False, D("1068.80")))  # 1040 + 228,80 - 200
        v = livelli(f)
        self.assertEqual((v["imponibile"], v["totale"], v["scissione"], v["pagamento"]), ("ok", "info", "ok", "ok"))

    def test_nota_di_credito(self):
        f = una(X.semplice("NC1", imponibile="300.00", tipo="TD04", collegata="12/PA"))
        self.assertEqual((f.segno, f.imponibile), (-1, D("300.00")))
        self.assertNotIn("nota_credito", livelli(f))
        self.assertEqual(livelli(una(X.semplice(tipo="TD04")))["nota_credito"], "attenzione")
        negativa = una(X.semplice(imponibile="-300.00", tipo="TD04"))
        self.assertEqual((negativa.segno, negativa.imponibile, negativa.iva, negativa.totale, negativa.netto_a_pagare), (-1, D(300), D(66), D(366), D(300)))

    def test_firme(self):
        firmata = X.firma(X.semplice())
        for contenuto in (firmata, base64.b64encode(firmata), base64.encodebytes(firmata), X.firma(firmata),
                          b"-----BEGIN PKCS7-----\n" + base64.encodebytes(firmata) + b"-----END PKCS7-----\n"):  # fmt: skip
            file = FP.leggi_file(contenuto, "IT01234567897_00001.xml.p7m").file[0]
            self.assertEqual((file.tipo, file.fatture[0].numero, file.contenuto), ("p7m", "12/PA", contenuto))
            self.assertTrue(file.xml.startswith(b"<?xml"))

    def test_zip_con_metadati(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("a/IT1_00001.xml", X.semplice("1"))
            z.writestr("a/IT1_00002.xml.p7m", X.firma(X.semplice("2")))
            z.writestr("a/IT1_00001_MT_001.xml", X.metadati("IT1_00001.xml", "987654321"))
            z.writestr("copia.pdf", X.pdf(X.PDF_COMPLETO))
            z.writestr("leggimi.txt", "ciao")
            z.writestr("__MACOSX/._a.xml", "x")
        r = FP.leggi_file(b.getvalue(), "tutte.zip")
        self.assertEqual([(f.nome, f.tipo, f.identificativo_sdi) for f in r.file],
                         [("IT1_00001.xml", "xml", "987654321"), ("IT1_00002.xml.p7m", "p7m", None), ("copia.pdf", "pdf", None)])  # fmt: skip
        self.assertEqual([n for n, _ in r.avvisi], ["IT1_00001_MT_001.xml", "leggimi.txt"])
        with self.assertRaisesRegex(FP.FatturaNonLeggibile, "troppo grande"):
            FP.leggi_file(b.getvalue(), "tutte.zip", massimo=2000)

    def test_file_ostili_o_sbagliati(self):
        entita = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/passwd">]>' + X.semplice().split(b"?>", 1)[1]
        casi = {"DOCTYPE": entita, "vuoto": b"", "non è un XML": b"ciao", "zip non si apre": b"PK\x03\x04rotto",
                "Non è una fattura": b"<html/>", "incompleta": b"<FatturaElettronica/>",
                "non è un numero": X.semplice().replace(b"<Imposta>2200.00", b"<Imposta>duemila"),
                "plausibile": X.semplice().replace(b"<Imposta>2200.00", b"<Imposta>1E+40")}  # fmt: skip
        for messaggio, contenuto in casi.items():
            with self.subTest(messaggio), self.assertRaisesRegex(FP.FatturaNonLeggibile, messaggio):
                FP.leggi_file(contenuto, "f.xml")
        doppio = X.semplice().decode().replace("UTF-8", "UTF-16").replace("<FatturaElettronica ", "<!DOCTYPE a><FatturaElettronica ", 1)
        with self.assertRaisesRegex(FP.FatturaNonLeggibile, "DOCTYPE"):
            FP.leggi_file(doppio.encode("utf-16"), "f.xml")

    def test_cig_nel_testo_e_piu_blocchi(self):
        xml = X.semplice(cig_=None, cup=None).replace(b"Lavori di manutenzione", f"Lavori CIG: {X.CIG2} CUP {X.CUP2}".encode())
        f = una(xml)
        self.assertEqual((f.cig, f.cup), ([X.CIG2], [X.CUP2]))
        self.assertEqual(livelli(f)["cig_testo"], "info")
        blocchi = "".join(X.contratto(c, blocco=b) for c, b in ((X.CIG1, "DatiOrdineAcquisto"), (X.CIG2, "DatiConvenzione"), (X.CIG3, "DatiRicezione"),
                                                                (X.CIG1, "DatiFattureCollegate")))  # fmt: skip
        f = una(X.fattura(X.corpo("1", "2026-01-01", [X.riga(1, "a", "1.00")], [X.riepilogo("1.00", "0.22")], totale="1.22", altri=blocchi)))
        self.assertEqual(f.cig, [X.CIG1, X.CIG2, X.CIG3])

    def test_allegati(self):
        xml = X.fattura(X.corpo("1", "2026-01-01", [X.riga(1, "a", "1.00")], [X.riepilogo("1.00", "0.22")], totale="1.22",
                                allegati=X.allegato("note.txt", b"abc", "TXT") + X.allegato("..\\f.pdf", X.pdf("x"))))  # fmt: skip
        self.assertEqual([a["nome"] for a in una(xml).dati["allegati"]], ["note.txt", "f.pdf"])
        self.assertEqual(FP.allegato(xml, 1, 0), ("note.txt", b"abc"))
        self.assertEqual(FP.pdf_allegato(xml, 1), X.pdf("x"))
        with self.assertRaises(FP.FatturaNonLeggibile):
            FP.allegato(xml, 1, 9)

    def test_iban_nel_testo(self):
        self.assertEqual(FP.senza_iban(f"Bonifico su {X.IBAN} entro"), "Bonifico su IT60 … 3456 entro")
        self.assertEqual(FP.senza_iban("Bonifico IT60 X054 2811 1010 0000 0123 456"), "Bonifico IT60 … 3456")
        for t in ("Categoria OS30 IMPIANTI INTERNI ELETTRICI", f"CUP {X.CUP1}", "OG11 LAVORIEDILIZIGENERALI"):
            self.assertEqual(FP.senza_iban(t), t)


class Controlli(unittest.TestCase):
    def _f(self, righe, riepiloghi, totale):
        return una(X.fattura(X.corpo("1", "2026-01-01", righe, riepiloghi, totale=totale, altri=X.contratto(X.CIG1))))

    def test_tolleranze(self):
        # 3 x 3,335 = 10,005: 10,00 e 10,01 vanno bene, 10,03 no
        for totale, atteso in (("10.00", "ok"), ("10.01", "ok"), ("10.03", "errore")):
            f = self._f([X.riga(1, "a", totale, quantita="3.00", prezzo="3.335")], [X.riepilogo("10.00", "2.20")], "12.20")
            self.assertEqual(livelli(f)["righe"], atteso, totale)
        for imponibile, iva, atteso in (("101.00", "22.22", "ok"), ("101.01", "22.22", "errore")):  # 1 euro
            f = self._f([X.riga(1, "a", "100.00")], [X.riepilogo(imponibile, iva)], None)
            self.assertEqual(livelli(f)["imponibile"], atteso)
        for iva, atteso in (("22.01", "ok"), ("22.02", "errore")):
            f = self._f([X.riga(1, "a", "100.00")], [X.riepilogo("100.00", iva)], None)
            self.assertEqual(livelli(f)["iva"], atteso)

    def test_sconti_aliquote_e_natura(self):
        sconto = "<ScontoMaggiorazione><Tipo>SC</Tipo><Percentuale>10.00</Percentuale></ScontoMaggiorazione>"
        f = self._f([X.riga(1, "a", "180.00", quantita="2.00", prezzo="100.00", extra=sconto), X.riga(2, "b", "50.00", aliquota="10.00"),
                     X.riga(3, "bollo", "2.00", aliquota="0.00", natura="N1")],
                    [X.riepilogo("180.00", "39.60"), X.riepilogo("50.00", "5.00", aliquota="10.00"), X.riepilogo("2.00", "0.00", aliquota="0.00", natura="N1", esigibilita=None)],
                    "276.60")  # fmt: skip
        self.assertEqual(set(livelli(f).values()), {"ok"})
        self.assertEqual(f.imponibile, D("232.00"))

    def test_scissione_totale_e_codici(self):
        f = self._f([X.riga(1, "a", "100.00")], [X.riepilogo("100.00", "22.00", esigibilita="I")], "130.00")
        v = livelli(f)
        self.assertEqual((v["scissione"], v["totale"]), ("attenzione", "attenzione"))
        self.assertEqual(f.netto_a_pagare, D("122.00"))
        f = una(X.semplice(cig_="B123", cup="ABC"))
        self.assertEqual((livelli(f)["cig"], livelli(f)["cup"]), ("attenzione", "attenzione"))
        self.assertEqual(livelli(una(X.semplice(cig_=None)))["cig"], "attenzione")

    def test_certificato_netto_o_lordo(self):
        c = CF.confronta_certificato
        self.assertEqual(c(D(9950), D(9950), D(50), D(1)), ("netto", D(0)))
        self.assertEqual(c(D(10000), D(9950), D(50), D(1)), ("lordo", D(0)))
        self.assertEqual(c(D(9000), D(9950), D(50), D(1)), (None, D(-950)))
        self.assertEqual(c(D("9950.5"), D(9950), None, D(1)), ("uguale", D("0.5")))

    def test_scadenza(self):
        oggi = date(2026, 5, 10)
        self.assertEqual([CF.controllo_scadenza(s, "ricevuta", oggi)["livello"] for s in (date(2026, 5, 9), oggi, date(2026, 6, 30), None)],
                         ["errore", "attenzione", "ok", "info"])  # fmt: skip
        self.assertIsNone(CF.controllo_scadenza(date(2026, 1, 1), "pagata", oggi))


class ModelloFinto:
    def __init__(self, risposta):
        self.risposta, self.messaggi = risposta, []

    async def dati_json(self, sistema, testo, schema, *, interattiva=False):
        self.messaggi.append(testo)
        if isinstance(self.risposta, Exception):
            raise self.risposta
        return self.risposta


class Pdf(unittest.TestCase):
    def _leggi(self, testo, llm=None):
        return asyncio.run(PDF.leggi_pdf(X.pdf(testo), llm, X.PIVA_ENTE))

    def test_completo(self):
        v, fonti = PDF.leggi_testo(PDF.testo_pdf(X.pdf(X.PDF_COMPLETO)), X.PIVA_ENTE)
        self.assertEqual({k: v[k] for k in ("numero", "data", "fornitore_piva", "imponibile", "iva", "totale", "cig", "cup")},
                         {"numero": "45/2026", "data": date(2026, 4, 15), "fornitore_piva": X.PIVA_IMPRESA, "imponibile": D("2000.00"), "iva": D("440.00"),
                          "totale": D("2440.00"), "cig": [X.CIG1], "cup": [X.CUP1]})  # fmt: skip
        self.assertIn("Totale documento 2.440,00", fonti["totale"])
        # senza conoscere la partita IVA dell'ente: la riconosce dalle parole vicine
        self.assertEqual(PDF.leggi_testo(X.PDF_COMPLETO)[0]["fornitore_piva"], X.PIVA_IMPRESA)

    def test_importi_che_non_tornano_non_si_prendono(self):
        v, _ = PDF.leggi_testo(X.PDF_COMPLETO.replace("IVA 22% 440,00", "IVA 22% 441,00"))
        self.assertNotIn("imponibile", v)
        self.assertEqual(v["totale"], D("2440.00"))

    def test_scansione(self):
        f = self._leggi("")
        self.assertIn("scansione", f.avvisi[0])
        self.assertIsNone(f.imponibile)
        with self.assertRaises(FP.FatturaNonLeggibile):
            PDF.testo_pdf(b"%PDF-1.4 rotto")

    def test_modello_solo_valori_nel_testo(self):
        testo = X.PDF_COMPLETO.replace("Fattura n. 45/2026 del 15/04/2026", "Doc 45/2026 emesso il 15 aprile 2026")
        llm = ModelloFinto({"numero": "45/2026", "data": "2026-04-15", "fornitore": "Impresa Esempio S.r.l.", "fornitore_piva": None, "imponibile": "9.999,00",
                            "iva": "440,00", "totale": "2.440,00", "cig": [X.CIG3], "cup": []})  # fmt: skip
        f = self._leggi(testo, llm)
        self.assertEqual((f.numero, f.data, f.fornitore, f.imponibile, f.cig), ("45/2026", date(2026, 4, 15), "Impresa Esempio S.r.l.", D("2000.00"), [X.CIG1]))
        self.assertEqual(sorted(f.dati["lettura"]["dal_modello"]), ["data", "fornitore", "numero"])
        self.assertNotIn(X.IBAN, llm.messaggi[0])
        self.assertNotIn(X.IBAN, str(f))
        inventato = PDF.accetta({"numero": "46/2026", "data": "2026-04-16", "fornitore": "Altra", "fornitore_piva": X.PIVA_ESTRANEA, "imponibile": "1,00",
                                 "iva": "x", "totale": None, "cig": [X.CIG2, "zzz"], "cup": None}, testo)  # fmt: skip
        self.assertEqual(inventato, ({}, {}))

    def test_modello_esterno_o_fermo(self):
        from common.riservatezza.instradamento import ClientInstradato, UscitaBloccata

        testo = X.PDF_COMPLETO.replace("Fattura n. 45/2026", "Documento")
        for errore, parola in ((UscitaBloccata("no"), "esterno"), (RuntimeError("giù"), "non ha risposto")):
            f = self._leggi(testo, ModelloFinto(errore))
            self.assertIn(parola, f.avvisi[0])

        class Esterno(ModelloFinto):
            provider, modello, timeout, timeout_redazione, max_caratteri_atto = "openai", "m", 1, 1, 1
            chiamato = False

            async def _chiama(self, *a, **k):
                Esterno.chiamato = True
                return "{}"

        f = self._leggi(testo, ClientInstradato(None, Esterno({})))
        self.assertFalse(Esterno.chiamato)
        self.assertIn("esterno", f.avvisi[0])


if __name__ == "__main__":
    unittest.main()
