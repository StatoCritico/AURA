"""PDF in documento modificabile (editabile.py e /editabile): intestazione, logo e numero di
pagina ripetuti spostati in intestazione e piè di pagina, nota a piè di pagina rimasta nel
testo, paragrafo spezzato tra due pagine ricomposto, immagini incorporate con le loro
dimensioni, punti elenco disegnati come immagini tolti, pagine scansionate all'OCR (o
rifiutate senza), DOCX e ODT con LibreOffice.
    cd converter/tests && python test_editabile.py
"""

from __future__ import annotations

import asyncio
import io
import shutil
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import editabile  # noqa: E402
from main import Settings, create_app  # noqa: E402
from pa_common.errori import OcrNonDisponibile  # noqa: E402

PARAGRAFO = (
    "Il dirigente, vista la proposta del responsabile del procedimento e verificata la regolarità "
    "dell'istruttoria, dispone quanto segue in merito all'affidamento del servizio"
)


def png(larghezza: int, altezza: int, colore=(0.1, 0.3, 0.7)) -> bytes:
    import pymupdf

    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, larghezza, altezza), False)
    pixmap.set_rect(pixmap.irect, tuple(int(c * 255) for c in colore))
    return pixmap.tobytes("png")


def pdf_di_prova(scansionata: bool = False) -> bytes:
    import pymupdf

    documento = pymupdf.open()
    logo = png(300, 90)
    for n in range(1, 4):
        pagina = documento.new_page()  # A4 verticale: 595 x 842 punti
        pagina.insert_image(pymupdf.Rect(50, 30, 200, 75), stream=logo)
        pagina.insert_text((220, 60), "COMUNE DI PROVA - Settore Affari generali", fontsize=10)
        y = 130
        if n == 1:
            pagina.insert_text((50, y), "Determinazione n. 12 del 3 marzo 2026", fontsize=16)
            y += 40
        for k in range(6):
            pagina.insert_textbox(pymupdf.Rect(50, y, 545, y + 60), f"{k + 1}. {PARAGRAFO} ({n}.{k}).", fontsize=11)
            y += 70
        if n == 2:
            pagina.insert_text((50, y + 10), "Elenco dei documenti:", fontsize=11)
            pagina.insert_image(pymupdf.Rect(55, y + 22, 60, y + 27), stream=png(8, 8, (0, 0, 0)))  # punto elenco
            pagina.insert_text((70, y + 28), "relazione tecnica", fontsize=11)
            pagina.insert_text((50, 760), "1 Nota: il servizio è finanziato con fondi del PNRR.", fontsize=8)
        if n == 1:  # il paragrafo continua nella pagina successiva
            pagina.insert_text((50, 780), "Il presente atto è trasmesso al servizio finanziario per", fontsize=11)
        if n == 2:
            pagina.insert_text((50, 120), "il visto di regolarità contabile.", fontsize=11)
        pagina.insert_text((290, 815), str(n), fontsize=9)
    if scansionata:
        pagina = documento.new_page()
        pagina.insert_image(pagina.rect, stream=png(400, 560, (0.95, 0.95, 0.95)))
    return documento.tobytes()


class OcrFinto:
    def __init__(self):
        self.immagini = 0

    async def trascrivi(self, immagine: bytes, *, markdown: bool = True) -> str:
        self.immagini += 1
        return "Allegato scansionato: verbale di consegna."


class Editabile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.statistiche = editabile.Statistiche()
        cls.html = asyncio.run(editabile.pdf_in_html(pdf_di_prova(), in_processo=False, statistiche=cls.statistiche))
        cls.corpo = cls.html.split('<div title="header">', 1)[1].split("</div>", 1)[1].split('<div title="footer">', 1)[0]

    def test_intestazione_e_pie_di_pagina(self):
        intestazione = self.html.split('<div title="header">', 1)[1].split("</div>", 1)[0]
        self.assertIn("COMUNE DI PROVA", intestazione)
        self.assertIn("<img ", intestazione)  # il logo
        pie = self.html.split('<div title="footer">', 1)[1].split("</div>", 1)[0]
        self.assertIn("<sdfield type=PAGE", pie)  # numero di pagina come campo
        self.assertNotIn("COMUNE DI PROVA", self.corpo)  # tolta dal testo di ogni pagina
        self.assertTrue(self.statistiche.intestazione and self.statistiche.pie_di_pagina)
        self.assertEqual(self.statistiche.pagine, 3)

    def test_testo_note_e_paragrafi(self):
        self.assertIn("Determinazione n. 12", self.corpo)
        self.assertIn("finanziato con fondi del PNRR", self.corpo)  # la nota resta nel testo
        self.assertRegex(self.corpo, r"servizio finanziario per\s+il visto di regolarità contabile")

    def test_immagini(self):
        self.assertEqual(self.corpo.count("<img "), 0)  # il punto elenco disegnato è tolto
        self.assertRegex(self.html, r'<img width="\d+" height="\d+" src="data:image/png;base64,')
        self.assertEqual(self.statistiche.immagini, self.html.count("<img "))

    def test_pagina_scansionata(self):
        ocr = OcrFinto()
        statistiche = editabile.Statistiche()
        html = asyncio.run(editabile.pdf_in_html(pdf_di_prova(True), ocr=ocr, in_processo=False, statistiche=statistiche))
        self.assertIn("verbale di consegna", html)
        self.assertEqual((ocr.immagini, statistiche.pagine_ocr), (1, 1))
        with self.assertRaises(OcrNonDisponibile):
            asyncio.run(editabile.pdf_in_html(pdf_di_prova(True), in_processo=False))

    def test_separazione_senza_ripetizioni(self):
        doc = editabile.separa_intestazioni(["# Titolo\n\nTesto unico."])
        self.assertEqual((doc.intestazione, doc.pie_di_pagina, doc.pagine), ([], [], ["# Titolo\n\nTesto unico."]))
        # le righe di una tabella non sono intestazioni, anche se si ripetono
        tabella = "| Sezione | Ambito |\n|---|---|\n| A | B |"
        doc = editabile.separa_intestazioni([tabella, tabella, tabella])
        self.assertEqual(doc.intestazione, [])


class EditabileHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = create_app(Settings(_env_file=None, ocr_provider="")).test_client()

    def _invia(self, contenuto: bytes, nome: str = "atto.pdf", formato: str = "docx"):
        return self.c.post(f"/editabile?formato={formato}", data={"file": (io.BytesIO(contenuto), nome)},
                           content_type="multipart/form-data")  # fmt: skip

    def test_richieste_rifiutate(self):
        self.assertEqual(self._invia(pdf_di_prova(), formato="pdf").status_code, 422)
        self.assertEqual(self._invia(b"x", nome="atto.odt").status_code, 415)
        r = self._invia(pdf_di_prova(True))
        self.assertEqual(r.status_code, 422)  # pagina scansionata senza OCR
        self.assertIn("scansionate", r.get_json()["detail"])

    @unittest.skipIf(shutil.which("soffice") is None, "LibreOffice non installato")
    def test_docx_e_odt(self):
        r = self._invia(pdf_di_prova(), formato="docx")
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual((r.headers["X-Pagine"], r.headers["X-Pagine-Ocr"]), ("3", "0"))
        with zipfile.ZipFile(io.BytesIO(r.data)) as z:
            nomi = z.namelist()
            self.assertTrue(any(n.startswith("word/header") for n in nomi), nomi)
            self.assertTrue(any(n.startswith("word/media/") for n in nomi), nomi)
            self.assertIn("COMUNE DI PROVA", "".join(z.read(n).decode() for n in nomi if n.startswith("word/header")))
        r = self._invia(pdf_di_prova(), formato="odt")
        self.assertEqual(r.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r.data)) as z:
            self.assertIn("<style:header>", z.read("styles.xml").decode())
            self.assertTrue(any(n.startswith("Pictures/") for n in z.namelist()))


if __name__ == "__main__":
    unittest.main()
