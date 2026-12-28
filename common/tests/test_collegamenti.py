"""Indirizzi delle pagine per le e-mail (common/collegamenti.py): stessa regola dell'app, ed esistono tutti."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from common import collegamenti as C
from common import gruppi

RADICE = Path(__file__).resolve().parents[2]


class Collegamenti(unittest.TestCase):
    def test_pezzo_e_pagina(self):
        self.assertEqual(C.pezzo("Attività soggette"), "attivita-soggette")
        self.assertEqual(C.pezzo("Rivelazione incendi (IRAI)"), "rivelazione-incendi-irai")
        self.assertEqual(C.pezzo("Modelli di atto (12)"), "modelli-di-atto")
        self.assertEqual(C.pagina("https://aura.example.it/", "patrimonio", "Sedi", "Terreni", id=12),
                         "https://aura.example.it/vai/patrimonio/sedi/terreni?id=12")  # fmt: skip
        self.assertEqual(C.percorso("prevenzione_incendi"), "/vai/prevenzione-incendi")
        self.assertIsNone(C.pagina(None, "affitti", "Scadenze"))
        with self.assertRaises(ValueError):
            C.percorso("patrimoni")
        with self.assertRaises(ValueError):
            C.percorso("affitti", "Scadenza")

    def test_gli_indirizzi_usati_nel_codice_esistono(self):
        """Ogni pagina(…) e percorso(…) del codice è fra quelle che il test dell'app ha aperto davvero."""
        elenco = set(re.findall(r"^- `(/vai/[^`]+)`", (RADICE / "progettazione/aura_collegamenti.md").read_text("utf-8"), re.M))
        self.assertGreater(len(elenco), 300)
        for voce in gruppi.PRINCIPALI:
            if voce not in gruppi.SEMPRE:
                self.assertTrue(C.percorso(voce) in elenco, voce)
        chiamate = []
        for cartella in ("common", "api/src", "worker/src"):
            for f in (RADICE / cartella).rglob("*.py"):
                if "tests" in f.parts or f.name == "collegamenti.py":
                    continue
                for c in re.findall(r"collegamenti\.pagina\(\w+, ([^)]*)\)", f.read_text("utf-8")):
                    parti = re.findall(r"""["']([^"']+)["']""", c)
                    if "prima" not in c:
                        chiamate.append((f.name, parti))
        self.assertGreater(len(chiamate), 9)
        for nome, parti in chiamate:
            with self.subTest(file=nome, pagina=parti):
                self.assertTrue(C.percorso(*parti) in elenco, C.percorso(*parti))
        for schede in (("Attività soggette", "Scadenze"), ("Adeguamento",), ("Riferimenti",)):  # l'e-mail dell'antincendio sceglie fra queste
            self.assertTrue(C.percorso("prevenzione_incendi", *schede) in elenco, schede)


if __name__ == "__main__":
    unittest.main()
