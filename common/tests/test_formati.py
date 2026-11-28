"""AURA: formati dei documenti d'ufficio (common/formati.py), Office e OpenDocument.
    python -m unittest common.tests.test_formati
"""

from __future__ import annotations

import io
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common import formati  # noqa: E402


def _zip(parti: dict[str, str]) -> bytes:
    uscita = io.BytesIO()
    with zipfile.ZipFile(uscita, "w") as z:
        for nome, testo in parti.items():
            z.writestr(nome, testo)
    return uscita.getvalue()


class Formati(unittest.TestCase):
    def test_famiglie(self):
        self.assertEqual(formati.UFFICIO, {".odt", ".ods", ".odp", ".docx", ".xlsx", ".pptx"})
        self.assertTrue(formati.TESTI <= formati.UFFICIO)
        for est in formati.UFFICIO:
            self.assertIn(formati.EQUIVALENTE[est], formati.UFFICIO)
            self.assertNotEqual(formati.mime(est), "application/octet-stream")
        self.assertEqual(formati.mime("pptx"), formati.MIME[".pptx"])
        self.assertEqual(formati.elenco({".odt", ".docx"}), "DOCX, ODT")

    def test_tipo_reale(self):
        casi = {
            ".odp": {"mimetype": "application/vnd.oasis.opendocument.presentation"},
            ".ods": {"mimetype": "application/vnd.oasis.opendocument.spreadsheet"},
            ".odt": {"mimetype": "application/vnd.oasis.opendocument.text"},
            ".pptx": {"[Content_Types].xml": "", "ppt/presentation.xml": ""},
            ".xlsx": {"[Content_Types].xml": "", "xl/workbook.xml": ""},
            ".docx": {"[Content_Types].xml": "", "word/document.xml": ""},
        }
        for est, parti in casi.items():
            self.assertEqual(formati.tipo_reale(_zip(parti)), est)
        self.assertIsNone(formati.tipo_reale(b"%PDF-1.7"))
        self.assertIsNone(formati.tipo_reale(_zip({"altro.txt": "x"})))


if __name__ == "__main__":
    unittest.main()
