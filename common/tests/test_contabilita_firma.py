"""Firme digitali e PDF di AURA (common/contabilita/firma.py, pdf_semplice.py): CAdES, PAdES, annidate, manomissioni, certificati
scaduti, riconoscimento della persona e del documento.

    python -m unittest common.tests.test_contabilita_firma
"""

from __future__ import annotations

import hashlib
import io
import unittest

from pypdf import PdfReader, PdfWriter

from common.contabilita import firma as FI
from common.contabilita.pdf_semplice import Pdf, a_capo, larghezza
from common.tests.fatture_finte import semplice
from common.tests.firme_finte import Persona

CF = "RSSMRA70A01H501S"


def pdf(testo: str = "Fattura n. 12/PA del 10/03/2026") -> bytes:
    p = Pdf("Prova", "piede")
    p.paragrafo(testo, 14, True)
    p.tabella(["N.", "Descrizione", "Totale"], [[str(i), "Riga lunga di prova " * 9, "1.234,56"] for i in range(60)], [10, 70, 20], {2})
    return p.byte()


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Pdf_(unittest.TestCase):
    def test_pdf_leggibile(self):
        b = pdf("Importo 1.500,00 € – «prova» (a) \\ 漢")
        lettore = PdfReader(io.BytesIO(b), strict=True)
        self.assertGreater(len(lettore.pages), 2)
        t = lettore.pages[0].extract_text()
        for x in ("Importo 1.500,00 € – «prova» (a) \\ ?", "Descrizione", "Pagina 1 di"):
            self.assertIn(x, t)
        self.assertIn("Descrizione", lettore.pages[1].extract_text())  # intestazione ripetuta
        self.assertEqual("".join(p.extract_text() for p in lettore.pages).count("1.234,56"), 60)

    def test_a_capo(self):
        for t in ("parola " * 40, "x" * 300, "", "a\nb"):
            righe = a_capo(t, 120, 9)
            self.assertTrue(all(larghezza(r, 9) <= 120 for r in righe))
            self.assertEqual("".join(righe).replace(" ", ""), t.replace(" ", "").replace("\n", ""))


class Firme(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mario = Persona("Mario", "Rossi", CF)
        cls.rsa = Persona("Anna", "Verdi", ellittica=False)
        cls.pdf, cls.xml = pdf(), semplice()

    def _uno(self, contenuto: bytes, originale: bytes):
        letto = FI.analizza(contenuto)
        r = FI.corrisponde(letto, sha(originale), len(originale))
        return letto, r, FI.firme_del_documento(letto, r[0], len(originale)) if r else []

    def test_cades(self):
        for chi in (self.mario, self.rsa):
            for b64 in (False, True):
                _, r, firme = self._uno(chi.cades(self.xml, b64), self.xml)
                self.assertEqual(r, (1, False))
                self.assertEqual([(f.integra, f.errori) for f in firme], [(True, [])])
        f = firme[0]
        self.assertEqual((f.firmatario, f.emittente), ("ANNA VERDI", "Prestatore di prova"))
        self.assertNotIn(CF, str(FI.analizza(self.mario.cades(self.xml)).firme[0].vista()))

    def test_cades_annidate_e_firma_precedente(self):
        fornitore = self.rsa.cades(self.xml)  # la fattura arriva già in p7m
        letto, r, firme = self._uno(self.mario.cades(fornitore), fornitore)
        self.assertEqual((len(letto.firme), r[0], [f.firmatario for f in firme]), (2, 1, ["MARIO ROSSI"]))
        _, r, firme = self._uno(fornitore, fornitore)  # ricaricata com'era: la firma del fornitore non vale
        self.assertEqual((r[0], firme), (0, []))

    def test_cades_manomesso(self):
        busta = self.mario.cades(self.xml)
        falso = busta.replace(b"10000.00", b"90000.00")
        letto = FI.analizza(falso)
        self.assertFalse(letto.firme[0].integra)
        self.assertIn("modificato dopo la firma", letto.firme[0].errori[0])
        posizione = busta.rindex(self.mario.cert.serial_number.to_bytes(20, "big").lstrip(b"\0"))
        rotta = bytearray(busta)
        rotta[-5] ^= 0xFF  # la firma, in fondo
        self.assertFalse(FI.analizza(bytes(rotta)).firme[0].integra)
        self.assertGreater(posizione, 0)
        with self.assertRaises(FI.FirmaNonLeggibile):
            FI.analizza(busta[: len(busta) // 2])

    def test_pades(self):
        for chi in (self.mario, self.rsa):
            firmato = chi.pades(self.pdf)
            self.assertTrue(firmato.startswith(self.pdf))
            PdfReader(io.BytesIO(firmato), strict=True)
            _, r, firme = self._uno(firmato, self.pdf)
            self.assertEqual((r, [f.errori for f in firme]), ((0, False), [[]]))
            self.assertTrue(FI.aggiunte_innocue(self.pdf, firmato))
        # .pdf.p7m di un PDF già firmato: due firme sullo stesso documento
        _, r, firme = self._uno(self.mario.cades(firmato), self.pdf)
        self.assertEqual((r, {f.tipo for f in firme}), ((1, False), {"cades", "pades"}))
        # firma del fornitore nel PDF scaricato: conta solo quella aggiunta dopo
        _, _, firme = self._uno(firmato, firmato)
        self.assertEqual(firme, [])

    def test_pades_manomesso(self):
        firmato = bytearray(self.mario.pades(self.pdf))
        firmato[len(self.pdf) - 60] ^= 1
        self.assertIn("modificato dopo la firma", FI.analizza(bytes(firmato)).firme[0].errori[0])
        buono = self.mario.pades(self.pdf)
        w = PdfWriter(clone_from=PdfReader(io.BytesIO(buono)))  # riscritto: la firma non torna più
        w.pages[0].rotate(90)
        b = io.BytesIO()
        w.write(b)
        self.assertFalse(any(f.integra for f in FI.analizza(b.getvalue()).firme))

    def test_pdf_riscritto_prima_della_firma(self):
        """Alcuni programmi riscrivono il PDF e poi lo firmano: stesse pagine, byte diversi."""
        w = PdfWriter(clone_from=PdfReader(io.BytesIO(self.pdf)))
        b = io.BytesIO()
        w.write(b)
        self.assertEqual(FI.impronta_pagine(b.getvalue()), FI.impronta_pagine(self.pdf))
        self.assertNotEqual(FI.impronta_pagine(pdf("Fattura n. 13/PA")), FI.impronta_pagine(self.pdf))
        self.assertIsNone(FI.impronta_pagine(b"%PDF-1.4 rovinato"))

    def test_aggiunta_dopo_la_firma(self):
        from pypdf.annotations import FreeText

        firmato = self.mario.pades(self.pdf)
        w = PdfWriter(io.BytesIO(firmato), incremental=True)
        w.add_annotation(0, FreeText(text="Importo 1.000.000", rect=(50, 550, 200, 650)))
        b = io.BytesIO()
        w.write(b)
        letto, r, firme = self._uno(b.getvalue(), self.pdf)
        self.assertTrue(firme[0].integra and firme[0].avvisi)  # la firma è integra ma copre meno del file
        self.assertFalse(FI.aggiunte_innocue(self.pdf, letto.documento))

    def test_certificato(self):
        scaduto = Persona("Mario", "Rossi", CF, giorni=-30)
        self.assertIn("scaduto", FI.analizza(scaduto.cades(self.xml)).firme[0].errori[0])
        cns = Persona("Mario", "Rossi", CF, uso_firma=False)
        f = FI.analizza(cns.cades(self.xml)).firme[0]
        self.assertTrue(f.integra)
        self.assertIn("autenticazione", f.avvisi[0])

    def test_persona(self):
        f = FI.analizza(self.mario.cades(self.xml)).firme[0]
        self.assertEqual(f.codice_fiscale, CF)
        self.assertTrue(FI.stessa_persona(f, None, "Ing. Mario Rossi"))
        self.assertTrue(FI.stessa_persona(f, None, "Rossi Màrio Luigi"))
        self.assertFalse(FI.stessa_persona(f, None, "Luca Verdi"))
        self.assertFalse(FI.stessa_persona(f, False, "Mario Rossi"))
        self.assertIsNone(FI.stessa_persona(f, None, "mrossi"))

    def test_non_firmati(self):
        for c in (self.pdf, self.xml, b"ciao", b"", b"MIIprova"):
            self.assertEqual(FI.analizza(c).firme, [])


if __name__ == "__main__":
    unittest.main()
