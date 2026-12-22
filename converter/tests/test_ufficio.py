"""AURA: fogli di calcolo e presentazioni (xlsx/ods, pptx/odp) nel converter (ufficio.py):
PDF, formato equivalente Office <-> OpenDocument, testo in Markdown delle presentazioni.
Servono LibreOffice con Calc e Impress; per le presentazioni di prova python-pptx.
    cd converter/tests && python test_ufficio.py
"""

from __future__ import annotations

import io
import shutil
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from main import Settings, create_app  # noqa: E402

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None
try:
    import pptx
except ImportError:  # pragma: no cover
    pptx = None

SOFFICE = shutil.which("soffice") is not None


def xlsx() -> bytes:
    libro = openpyxl.Workbook()
    foglio = libro.active
    foglio.append(["Edificio", "Superficie"])
    foglio.append(["Ospedale Bufalini", 1200])
    uscita = io.BytesIO()
    libro.save(uscita)
    return uscita.getvalue()


def presentazione() -> bytes:
    p = pptx.Presentation()
    diapositiva = p.slides.add_slide(p.slide_layouts[1])
    diapositiva.shapes.title.text = "Piano di manutenzione"
    diapositiva.placeholders[1].text = (
        "Interventi programmati nel 2027 negli ospedali e nelle sedi territoriali dell'azienda: "
        "verifiche semestrali delle unità di trattamento aria, sostituzione dei filtri, controllo "
        "degli impianti antincendio e degli impianti elevatori secondo il calendario concordato."
    )
    uscita = io.BytesIO()
    p.save(uscita)
    return uscita.getvalue()


def mimetype(contenuto: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
        return z.read("mimetype").decode()


@unittest.skipUnless(SOFFICE, "LibreOffice non installato")
class Ufficio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = create_app(Settings(_env_file=None)).test_client()

    def _converti(self, contenuto: bytes, nome: str, formato: str):
        return self.c.post(f"/converti?formato={formato}", data={"file": (io.BytesIO(contenuto), nome)},
                           content_type="multipart/form-data")  # fmt: skip

    @unittest.skipIf(openpyxl is None, "openpyxl non installato")
    def test_foglio_xlsx_in_pdf_e_ods(self):
        r = self._converti(xlsx(), "edifici.xlsx", "pdf")
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertTrue(r.data.startswith(b"%PDF"))
        r = self._converti(xlsx(), "edifici.xlsx", "ods")
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(mimetype(r.data), "application/vnd.oasis.opendocument.spreadsheet")
        # e ritorno
        r = self._converti(r.data, "edifici.ods", "xlsx")
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.mimetype, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        # un foglio non diventa un testo
        self.assertEqual(self._converti(xlsx(), "edifici.xlsx", "docx").status_code, 422)

    @unittest.skipIf(openpyxl is None, "openpyxl non installato")
    def test_formule_calcolate_in_italiano(self):
        """Modelli Excel di AURA: i risultati delle formule, con numeri e date all'italiana."""
        libro = openpyxl.load_workbook(io.BytesIO(xlsx()))
        libro.active["B3"] = '="euro "&FIXED(B2+0.5,2)'
        uscita = io.BytesIO()
        libro.save(uscita)
        r = self._converti(uscita.getvalue(), "atto.xlsx", "xlsx")
        self.assertEqual(r.status_code, 200, r.data[:300])
        calcolato = openpyxl.load_workbook(io.BytesIO(r.data), data_only=True)
        self.assertEqual(calcolato.active["B3"].value, "euro 1.200,50")

    @unittest.skipIf(pptx is None, "python-pptx non installato")
    def test_presentazione_pptx_in_pdf_odp_e_markdown(self):
        r = self._converti(presentazione(), "piano.pptx", "pdf")
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertTrue(r.data.startswith(b"%PDF"))
        r = self._converti(presentazione(), "piano.pptx", "odp")
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(mimetype(r.data), "application/vnd.oasis.opendocument.presentation")
        odp = r.data
        for contenuto, nome in ((presentazione(), "piano.pptx"), (odp, "piano.odp")):
            r = self.c.post("/markdown", data={"file": (io.BytesIO(contenuto), nome)}, content_type="multipart/form-data")
            self.assertEqual(r.status_code, 200, r.data[:300])
            self.assertIn("Piano di manutenzione", r.get_json()["markdown"])

    def test_testi_restano_a_pa_common(self):
        r = self._converti(b"<html><body><h1>Determinazione</h1></body></html>", "atto.html", "docx")
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(self._converti(b"x", "atto.exe", "pdf").status_code, 415)


if __name__ == "__main__":
    unittest.main()
