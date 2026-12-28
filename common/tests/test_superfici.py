"""Superfici di una sede (common/patrimonio/superfici.py): le voci hanno un posto nello schema dell'app, i controlli."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from common.dati_ente.modelli import Sede
from common.patrimonio import superfici as S

RADICE = Path(__file__).resolve().parents[2]


class Superfici(unittest.TestCase):
    def test_voci_e_schema(self):
        chiavi = [v.chiave for v in S.VOCI]
        self.assertEqual(len(chiavi), len(set(chiavi)))
        disegno = (RADICE / "frontend/src/lib/ui/patrimonio/schema_superfici.dart").read_text("utf-8")
        self.assertEqual(set(re.findall(r"^  '(\w+)': ZonaSchema", disegno, re.M)), set(chiavi))
        for v in S.VOCI:
            self.assertIn(v.gruppo, S.GRUPPI)
            if v.campo:
                self.assertIn(v.campo, Sede.__table__.columns)

    def test_tutte_le_superfici_della_sede_ci_sono(self):
        campi = {c.name for c in Sede.__table__.columns if c.name.startswith("superficie_")}
        self.assertEqual(campi - {v.campo for v in S.VOCI}, set())

    def test_controlli(self):
        self.assertEqual(S.controlli({"interna": 1000.0, "lorda": 1150.0, "terreno": 3000.0, "verde": 500.0, "pavimentata": 900.0}), [])
        tutti = " ".join(S.controlli({"interna": 1000.0, "lorda": 900.0, "padiglioni_interna": 1200.0, "terreno": 1000.0,
                                      "verde": 800.0, "pavimentata": 1234.5, "utile_energia": 5000.0}))  # fmt: skip
        for parole in ("scambiate", "I padiglioni sommati (1.200 m²)", "(2.034,5 m²) superano i terreni", "La superficie utile della diagnosi"):
            self.assertIn(parole, tutti)
        self.assertIn("Manca la superficie interna", S.controlli({"interna": None})[0])


if __name__ == "__main__":
    unittest.main()
