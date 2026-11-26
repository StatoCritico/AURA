"""PDF in documento modificabile (editabile.py e /editabile): intestazione, logo e numero di
pagina ripetuti spostati in intestazione e piè di pagina, nota a piè di pagina rimasta nel
testo, paragrafo spezzato tra due pagine ricomposto, immagini incorporate con le loro
dimensioni, punti elenco disegnati come immagini tolti, pagine scansionate segnalate e poi
rimesse al loro posto con le trascrizioni (del RAG), DOCX e ODT con LibreOffice. Ritocchi: foto affiancate sulla stessa riga
(ridotte se non ci stanno), tabelle con la griglia, titoli in proporzione, sottolineature
lunghe tolte, testo evidenziato in grassetto.
    cd converter/tests && python test_editabile.py
"""

from __future__ import annotations

import asyncio
import io
import re
import shutil
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import editabile  # noqa: E402
from main import Settings, create_app  # noqa: E402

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
        with self.assertRaises(editabile.PagineDaTrascrivere) as e:
            asyncio.run(editabile.pdf_in_html(pdf_di_prova(True), in_processo=False))
        self.assertEqual(e.exception.pagine, [4])  # la quarta, numerate da 1
        statistiche = editabile.Statistiche()
        html = asyncio.run(editabile.pdf_in_html(
            pdf_di_prova(True), trascrizioni={4: "Allegato scansionato: verbale di consegna."}, in_processo=False,
            statistiche=statistiche,
        ))  # fmt: skip
        self.assertIn("verbale di consegna", html)
        self.assertEqual(statistiche.pagine_ocr, 1)

    def test_separazione_senza_ripetizioni(self):
        doc = editabile.separa_intestazioni(["# Titolo\n\nTesto unico."])
        self.assertEqual((doc.intestazione, doc.pie_di_pagina, doc.pagine), ([], [], ["# Titolo\n\nTesto unico."]))
        # le righe di una tabella non sono intestazioni, anche se si ripetono
        tabella = "| Sezione | Ambito |\n|---|---|\n| A | B |"
        doc = editabile.separa_intestazioni([tabella, tabella, tabella])
        self.assertEqual(doc.intestazione, [])


def data_uri(larghezza: int, altezza: int) -> str:
    import base64

    return "data:image/png;base64," + base64.b64encode(png(larghezza, altezza)).decode()


class Ritocchi(unittest.TestCase):
    """Ritocchi dell'HTML validi per qualsiasi documento."""

    def _html(self, *pagine: str) -> str:
        return editabile.in_html(editabile.Documento(pagine=list(pagine)))

    def test_foto_affiancate_sulla_stessa_riga(self):
        import pymupdf

        documento = pymupdf.open()
        pagina = documento.new_page()
        pagina.insert_text((50, 80), "Fotografie del registro prima del restauro.", fontsize=11)
        for k in range(5):  # cinque foto in riga, larghe 110 punti l'una
            pagina.insert_image(pymupdf.Rect(50 + k * 100, 100, 140 + k * 100, 220), stream=png(300, 400, (0.6, 0.4, 0.2)))
        pagina.insert_text((50, 260), "Stato di conservazione: buono.", fontsize=11)
        html = asyncio.run(editabile.pdf_in_html(documento.tobytes(), in_processo=False))
        riga = re.search(r"<p>((?:\s*<img [^>]+>\s*){2,})</p>", html)
        self.assertIsNotNone(riga, html[:2000])
        larghezze = [int(w) for w in re.findall(r'width="(\d+)"', riga.group(1))]
        self.assertEqual(len(larghezze), 5)
        self.assertLessEqual(sum(larghezze), editabile.LARGHEZZA_MASSIMA)
        self.assertNotIn("Stato di conservazione", riga.group(0))  # il testo dopo resta un paragrafo

    def test_riga_troppo_larga_ridotta_e_immagini_grandi_separate(self):
        piccola, grande = f"![]({data_uri(450, 300)})", f"![]({data_uri(1200, 600)})"  # 288 e 768 px a 96 dpi
        html = self._html("\n".join([piccola, piccola, piccola]))
        larghezze = [int(w) for w in re.findall(r'width="(\d+)"', html)]
        self.assertEqual(len(larghezze), 3)
        self.assertLessEqual(sum(larghezze) + 2 * editabile.SPAZIO_IMMAGINI, editabile.LARGHEZZA_MASSIMA)
        html = self._html(f"{grande}\n\n{grande}")
        self.assertEqual(len(re.findall(r"<p><img ", html)), 2)  # una per paragrafo
        self.assertEqual(re.findall(r'width="(\d+)"', html), [str(editabile.LARGHEZZA_MASSIMA)] * 2)

    def test_tabelle_titoli_sottolineature_evidenziato(self):
        html = self._html(
            "# Relazione\n\n## Preventivo dei costi\n\n| Voce | Importo |\n|---|---|\n| Materiali | 350 € |\n\n"
            "<u>carte:</u> tutte le carte presentano macchie.\n\n"
            "<u>Legatura: la pergamena della coperta è molto deformata e sporca, con lacerazioni</u> e lacune.\n\n"
            "<mark>Novare Servando</mark> restauro"
        )
        self.assertIn('<table border="1" cellspacing="0" cellpadding="4">', html)
        self.assertIn('<h1 style="font-size: 16pt">Relazione</h1>', html)
        self.assertIn('<h2 style="font-size: 14pt">Preventivo dei costi</h2>', html)
        self.assertIn("<u>carte:</u>", html)  # l'etichetta breve resta sottolineata
        self.assertIn("<p>Legatura: la pergamena", html)  # la riga intera no
        self.assertIn("<b>Novare Servando</b>", html)
        self.assertNotIn("<mark>", html)


class EditabileHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = create_app(Settings(_env_file=None)).test_client()

    def _invia(self, contenuto: bytes, nome: str = "atto.pdf", formato: str = "docx", **campi):
        return self.c.post(f"/editabile?formato={formato}", data={"file": (io.BytesIO(contenuto), nome), **campi},
                           content_type="multipart/form-data")  # fmt: skip

    def test_richieste_rifiutate(self):
        self.assertEqual(self._invia(pdf_di_prova(), formato="pdf").status_code, 422)
        self.assertEqual(self._invia(b"x", nome="atto.odt").status_code, 415)
        r = self._invia(pdf_di_prova(True))
        self.assertEqual(r.status_code, 422)  # pagina scansionata senza trascrizione: la legge il RAG
        self.assertIn("scansionate", r.get_json()["detail"])
        self.assertEqual((r.get_json()["codice"], r.get_json()["pagine"]), ("pagine_scansionate", [4]))
        self.assertEqual(self._invia(pdf_di_prova(), trascrizioni="non json").status_code, 422)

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
        r = self._invia(pdf_di_prova(True), trascrizioni='{"4": "Allegato scansionato: verbale di consegna."}')
        self.assertEqual((r.status_code, r.headers["X-Pagine-Ocr"]), (200, "1"))
        with zipfile.ZipFile(io.BytesIO(r.data)) as z:
            self.assertIn("verbale di consegna", z.read("word/document.xml").decode())
        r = self._invia(pdf_di_prova(), formato="odt")
        self.assertEqual(r.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r.data)) as z:
            self.assertIn("<style:header>", z.read("styles.xml").decode())
            self.assertTrue(any(n.startswith("Pictures/") for n in z.namelist()))


if __name__ == "__main__":
    unittest.main()
