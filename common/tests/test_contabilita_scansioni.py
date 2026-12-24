"""Fatture scansionate e stampe del gestionale (24/12/2026): posizioni, controlli e lettura con Tesseract. Dati inventati, con la
stessa struttura della stampa «Rappresentazione UBL PEPPOL BIS 3»."""

from __future__ import annotations

import asyncio
import re
import unittest
import zlib
from datetime import date
from decimal import Decimal as D

from common.contabilita import fattura_pdf as PDF
from common.contabilita import fattura_stampa as S
from common.contabilita import ocr
from common.tests import fatture_finte as FF


def stampa(numero="2/24", imponibile="1.676,33", scadenza="", cig=FF.CIG1) -> bytes:
    """PDF con testo in posizione, una tabella con le righe e i valori sotto le etichette."""
    testi = [(40, 800, 14, "Fattura"), (40, 780, 9, "Rappresentazione UBL PEPPOL BIS 3"),
             (40, 768, 6, "CustomizationID: urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0#urn:www.agid.gov.it:trns:fattura:3"),
             (40, 740, 9, "Fornitore"), (300, 740, 9, "Numero fattura"), (390, 740, 9, "Data fattura"), (460, 740, 9, "Data scadenza"), (540, 740, 9, "Valuta"),
             (460, 729, 9, "pagamento"), (40, 712, 9, "Denominazione: IMPRESA ESEMPIO S.R.L."), (300, 712, 9, numero), (390, 712, 9, "16/11/2026"),
             (460, 712, 9, scadenza), (540, 712, 9, "EUR"), (40, 698, 9, "CF: 01234567890"), (40, 684, 9, f"P.IVA: IT{FF.PIVA_IMPRESA}"),
             (40, 660, 9, "Cliente"), (40, 646, 9, "Denominazione: Ente di prova"), (40, 632, 9, f"P.IVA: IT{FF.PIVA_ENTE}"),
             (40, 600, 9, "Tipo Documento"), (40, 588, 9, "TD01"), (300, 600, 9, "Codice CIG:"), (300, 588, 9, cig),
             (40, 560, 9, f"Lavori di prova 1,00 C62 {imponibile}"), (40, 520, 9, "Riepilogo per imposta"), (40, 506, 9, "IVA Esigibilita: S (split payment)"),
             (40, 480, 9, f"{imponibile} 22,00% 368,79"), (40, 440, 9, "Totale Documento: 2.045,12 EUR")]  # fmt: skip
    comandi = " ".join(f"BT /F1 {c} Tf {x} {y} Td ({t.replace('(', '[').replace(')', ']')}) Tj ET" for x, y, c, t in testi if t)
    # i bordi delle celle, attaccati al numero come nella stampa vera
    comandi += " 0.7 w " + " ".join(f"{x} 670 m {x} 752 l S" for x in (36, 297, 386, 456, 536, 580)) + " 36 752 m 580 752 l S 36 725 m 580 725 l S 36 670 m 580 670 l S"
    return _pdf(comandi.encode("cp1252"), b"/Font << /F1 4 0 R >>", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")


def _pdf(flusso: bytes, risorse: bytes, quarto: bytes) -> bytes:
    oggetti = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << " + risorse + b" >> /Contents 5 0 R >>", quarto,
               b"<< /Length %d >>\nstream\n" % len(flusso) + flusso + b"\nendstream"]  # fmt: skip
    out, posizioni = b"%PDF-1.4\n", []
    for i, o in enumerate(oggetti, 1):
        posizioni.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    inizio = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in posizioni)
    return out + b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % inizio


def scansione(pdf: bytes) -> bytes:
    """Lo stesso foglio come immagine, senza testo."""
    import pypdfium2 as P

    b = P.PdfDocument(pdf)[0].render(scale=200 / 72, grayscale=True)
    dati = zlib.compress(b"".join(bytes(b.buffer)[y * b.stride : y * b.stride + b.width] for y in range(b.height)))
    immagine = (b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n"
                % (b.width, b.height, len(dati)) + dati + b"\nendstream")  # fmt: skip
    return _pdf(b"q 595 0 0 842 0 0 cm /I1 Do Q", b"/XObject << /I1 4 0 R >>", immagine)


try:
    import pypdfium2  # noqa: F401

    _PDFIUM = True
except ImportError:
    _PDFIUM = False


class Stampa(unittest.TestCase):
    def _controlla(self, f, metodo, numero="2/24"):
        self.assertEqual((f.numero, f.data, f.fornitore, f.fornitore_piva), (numero, date(2026, 11, 16), "IMPRESA ESEMPIO S.R.L.", FF.PIVA_IMPRESA))
        self.assertEqual((f.imponibile, f.iva, f.totale, f.cig, f.split_payment), (D("1676.33"), D("368.79"), D("2045.12"), [FF.CIG1], True))
        self.assertEqual((f.dati["lettura"]["metodo"], f.dati["lettura"]["mancano"]), (metodo, []))

    @unittest.skipUnless(_PDFIUM, "pypdfium2 non installato")
    def test_con_il_testo(self):
        f = asyncio.run(PDF.leggi_pdf(stampa(scadenza="16/12/2026"), None, FF.PIVA_ENTE))
        self._controlla(f, "testo")  # il numero non è il «3» di «billing:3.0» e «fattura:3»
        self.assertEqual((f.dati["lettura"]["scadenza_indicata"], f.avvisi), ("2026-12-16", []))

    @unittest.skipUnless(ocr.disponibile(), "Tesseract non installato")
    def test_scansione(self):
        b = scansione(stampa())
        self.assertEqual(PDF.testo_pdf(b), "")
        f = asyncio.run(PDF.leggi_pdf(b, None, FF.PIVA_ENTE))
        self._controlla(f, "scansione")
        self.assertIn("scansione", f.avvisi[0])
        self.assertIn("2/24", f.dati["lettura"]["fonti"]["numero"])
        # senza tempo per leggerla resta da scrivere a mano
        self.assertEqual(asyncio.run(PDF.leggi_pdf(b, ocr_ammesso=False)).dati["lettura"]["metodo"], "nessuno")

    def test_importi(self):
        v = S._importi("5.120,00 24.830,03 22,00% 1.126,40 Totale Documento: 6.246,40 EUR")  # imponibile letto male
        self.assertEqual((v["imponibile"], v["iva"], v["totale"]), (D("5120.00"), D("1126.40"), D("6246.40")))
        v = S._importi("Riepilogo per imposta 100,00 22,00% 22,00 200,00 10,00% 20,00 Totale Documento: 342,00 EUR")
        self.assertEqual((v["imponibile"], v["iva"]), (D("300.00"), D("42.00")))
        self.assertEqual(S._importi("100,00 22,00% 23,00 Totale Documento: 123,00 EUR"), {"totale": D("123.00")})

    def test_codici_letti_male(self):
        self.assertEqual(S._cig(f"CIG {FF.CIG1.replace('0', 'O', 1)}"), [FF.CIG1])
        self.assertEqual(S._cig("CIG 1234567890 e niente altro"), [])
        self.assertEqual(S._partita_iva(f"P.IVA: 17{FF.PIVA_IMPRESA}\n", None), FF.PIVA_IMPRESA)
        self.assertEqual(S._partita_iva(f"P.IVA: IT{FF.PIVA_IMPRESA[:4]} {FF.PIVA_IMPRESA[4:]}\n", None), FF.PIVA_IMPRESA)
        self.assertIsNone(S._partita_iva(f"P.IVA: IT{FF.PIVA_IMPRESA[:-1]}{(int(FF.PIVA_IMPRESA[-1]) + 1) % 10}\n", None))

    def test_senza_linee(self):
        w, h = 200, 40
        punti = bytearray(b"\xff" * (w * h))
        punti[10 * w : 10 * w + 150] = b"\x00" * 150  # una riga lunga e un tratto corto
        punti[30 * w : 30 * w + 20] = b"\x00" * 20
        dopo = ocr.senza_linee(bytes(punti), w, h)
        self.assertEqual((dopo[10 * w : 11 * w].count(0), dopo[30 * w : 31 * w].count(0)), (0, 20))

    def test_numero_seguito_dalla_data(self):
        v, _ = PDF.leggi_testo("Fattura K2200417 del 05.07.26\nspedito con DDT 5")
        self.assertEqual((v["numero"], v["data"]), ("K2200417", date(2026, 7, 5)))
        self.assertTrue(re.fullmatch(r"\w+", v["numero"]))


if __name__ == "__main__":
    unittest.main()
