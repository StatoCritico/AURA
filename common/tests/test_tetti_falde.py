"""Falde dei tetti disegnate a mano (common/patrimonio/tetti.py): quote dei vertici, vertici ripetuti, rifiuti.
    python -m unittest common.tests.test_tetti_falde
"""

from __future__ import annotations

import copy
import math
import unittest

from common.energia.geometria import metri_per_grado
from common.patrimonio import tetti

LON, LAT = 12.005, 42.005
KX, KY = metri_per_grado(LAT)


def g(x: float, y: float) -> list[float]:
    return [LON + x / KX, LAT + y / KY]


def falda(*punti, **altro) -> dict:
    return {"anello": [g(*p) for p in punti], "lato": 0, "pendenza": 30, "gronda": 6, **altro}


class Falde(unittest.TestCase):
    def test_quote(self):
        attesa = 6 + 5 * math.tan(math.radians(30))
        for punti in ([(0, 0), (10, 0), (10, 5), (0, 5)], [(10, 0), (0, 0), (0, 5), (10, 5)]):  # nei due versi
            f, = tetti.valida_falde([falda(*punti)])
            self.assertEqual([v[2] for v in f["anello"]][:2], [6, 6])
            for v in f["anello"][2:]:
                self.assertAlmostEqual(v[2], attesa, 2)
        # le quote mandate dalla pagina non contano; tetto piano ammesso
        f = falda((0, 0), (10, 0), (10, 5), (0, 5), pendenza=0)
        f["anello"] = [[*v, 99] for v in f["anello"]]
        self.assertEqual({v[2] for v in tetti.valida_falde([f])[0]["anello"]}, {6})

    def test_vertici_ripetuti_e_lato(self):
        # anello chiuso con un vertice doppio prima del lato di gronda: il lato resta quello
        f, = tetti.valida_falde([falda((0, 0), (0, 0), (10, 0), (10, 5), (0, 5), (0, 0), lato=2)])
        self.assertEqual((len(f["anello"]), f["lato"]), (4, 1))
        self.assertEqual([v[2] for v in f["anello"]][1:3], [6, 6])

    def test_rifiuti(self):
        q = [(0, 0), (10, 0), (10, 5), (0, 5)]
        for motivo, falde in {
            "almeno una": [], "al più 40": [falda(*q)] * 41, "vertici non validi": [{"anello": "x"}],
            "falda 2: i lati si incrociano": [falda(*q), falda((0, 0), (10, 5), (10, 0), (0, 5))],
            "3 vertici": [falda((0, 0), (10, 0))], "lato di gronda": [falda(*q, lato=4)], "pendenza": [falda(*q, pendenza=61)],
            "quota di gronda": [falda(*q, gronda=0.4)], "troppo piccola": [falda((0, 0), (1, 0), (0, 0.5))],
            "al più 60": [falda(*[(20 * math.cos(k / 10), 20 * math.sin(k / 10)) for k in range(61)])],
            "Italia": [{**falda(*q), "anello": [[0, 0], [1, 0], [1, 1]]}], "gronda: ammessa": [falda(*q, gronda=True)],
            "lontana": [falda(*q), falda(*[(x + 1500, y) for x, y in q])], "coordinate": [falda(*q) | {"anello": [[None, 1]] * 4}],
            "sotto terra": [falda((0, 0), (10, 0), (12, -20), (14, 0), (14, 5), (0, 5), pendenza=60)],
        }.items():  # fmt: skip
            with self.subTest(motivo), self.assertRaisesRegex(ValueError, motivo):
                tetti.valida_falde(copy.deepcopy(falde))

    def test_giro_gronda_media(self):
        self.assertEqual([tetti.giro_valido(v) for v in (None, 0, 3)], [0, 0, 3])
        for v in (4, -1, 1.5, "1", True, [1]):
            self.assertRaises(ValueError, tetti.giro_valido, v)
        self.assertIsNone(tetti.gronda_valida(""))
        self.assertEqual(tetti.gronda_valida("6.504"), 6.5)
        self.assertRaises(ValueError, tetti.gronda_valida, float("nan"))
        pulite = tetti.valida_falde([falda((0, 0), (10, 0), (10, 5), (0, 5), pendenza=20), falda((0, 5), (10, 5), (10, 10), (0, 10), pendenza=40)])
        self.assertAlmostEqual(tetti.pendenza_media(pulite), 30, 1)


if __name__ == "__main__":
    unittest.main()
