"""Piante DXF sotto il modello (common/bim/piante.py): lettura, unità, layer, archi, blocchi, testi, limiti, posizione con due punti.
    python -m unittest common.tests.test_bim_piante
"""

from __future__ import annotations

import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ezdxf

from common.bim import piante as P

RADICE = Path(__file__).resolve().parents[2]


def leggi_bin(dati: bytes) -> tuple[dict, list, list]:
    assert dati[:8] == P.FIRMA
    n = struct.unpack("<I", dati[8:12])[0]
    t = json.loads(dati[12 : 12 + n])
    i = 12 + n + (-n % 4)
    punti = struct.unpack(f"<{t['punti'] * 2}f", dati[i : i + t["punti"] * 8])
    lunghezze = struct.unpack(f"<{t['linee']}I", dati[i + t["punti"] * 8 :])
    return t, [(punti[j], punti[j + 1]) for j in range(0, len(punti), 2)], list(lunghezze)


class Lettura(unittest.TestCase):
    def setUp(self):
        self.t = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.doc = ezdxf.new("R2010", setup=True)
        self.doc.header["$INSUNITS"] = 4
        self.m = self.doc.modelspace()

    def leggi(self):
        self.doc.saveas(self.t / "x.dxf")
        esito = P.prepara(self.t / "x.dxf", self.t / "x.bin")
        t, punti, lunghezze = leggi_bin((self.t / "x.bin").read_bytes())
        self.assertEqual((sum(lunghezze), len(lunghezze)), (t["punti"], t["linee"]))
        linee, i = [], 0
        for n in lunghezze:
            linee.append([(round(x + t["origine"][0], 1), round(y + t["origine"][1], 1)) for x, y in punti[i : i + n]])
            i += n
        per = {x["nome"]: linee[x["da_linea"] : x["da_linea"] + x["linee"]] for x in t["layer"]}
        for x in t["layer"]:
            self.assertEqual(x["punti"], sum(lunghezze[x["da_linea"] : x["da_linea"] + x["linee"]]))
        return esito, t, per

    def test_linee_layer_e_colori(self):
        self.doc.layers.add("MURI", color=1)
        self.doc.layers.add("ARREDI", color=3).off()
        self.doc.layers.add("VERO", true_color=ezdxf.rgb2int((1, 2, 3)))
        self.m.add_line((0, 0), (1000, 0), dxfattribs={"layer": "MURI"})
        self.m.add_lwpolyline([(0, 0), (1000, 0), (1000, 500)], close=True, dxfattribs={"layer": "muri"})
        self.m.add_line((0, 0), (0, 10), dxfattribs={"layer": "ARREDI"})
        self.m.add_line((5, 5), (5, 5), dxfattribs={"layer": "ARREDI"})  # nulla: si toglie
        self.m.add_line((0, 0), (0, 10), dxfattribs={"layer": "VERO"})
        esito, t, per = self.leggi()
        self.assertEqual((esito["unita_file"], esito["unita"], esito["avvisi"]), ("mm", "mm", []))
        self.assertEqual(per["MURI"], [[(0, 0), (1000, 0)], [(0, 0), (1000, 0), (1000, 500), (0, 0)]])
        layer = {x["nome"]: x for x in esito["layer"]}
        self.assertEqual((layer["MURI"]["colore"], layer["ARREDI"]["spento"], layer["ARREDI"]["linee"], layer["VERO"]["colore"]), ("#ff0000", True, 1, "#010203"))
        self.assertEqual(esito["riquadro"], [0, 0, 1000, 500])

    def test_archi(self):
        self.m.add_circle((0, 0), 100)
        self.m.add_arc((0, 0), 100, 350, 10)
        self.m.add_lwpolyline([(0, 0, 0, 0, 1), (100, 0, 0, 0, -1), (200, 0)], format="xyseb")  # due mezzi cerchi, uno in ogni verso
        self.m.add_ellipse((0, 0), (100, 0), 0.5)
        self.m.add_spline([(0, 0), (50, 50), (100, 0)])
        self.m.add_arc((500, 0), 100, 0, 90, dxfattribs={"extrusion": (0, 0, -1)})  # specchiato
        _, _, per = self.leggi()
        cerchio, arco, poli, ellisse, spline, specchio = per["0"]
        self.assertEqual((len(cerchio), cerchio[0]), (49, cerchio[-1]))
        self.assertTrue(all(abs(math.hypot(*p) - 100) < 0.11 for p in cerchio + arco))
        self.assertEqual(len(arco), 4)
        self.assertEqual((poli[0], poli[-1], len(poli)), ((0, 0), (200, 0), 49))
        self.assertAlmostEqual(min(y for _, y in poli), -50, delta=0.2)
        self.assertAlmostEqual(max(y for _, y in poli), 50, delta=0.2)
        self.assertAlmostEqual(max(y for _, y in ellisse), 50, delta=0.3)
        self.assertGreater(len(spline), 8)
        self.assertEqual({p[0] < -399 for p in specchio}, {True})

    def test_blocchi_testi_quote_e_altro(self):
        b = self.doc.blocks.new("PORTA")
        b.add_line((0, 0), (90, 0))
        b.add_line((0, 0), (0, 90), dxfattribs={"layer": "FISSO"})
        dentro = self.doc.blocks.new("DOPPIA")
        dentro.add_blockref("PORTA", (0, 0))
        r = self.m.add_blockref("DOPPIA", (1000, 1000), dxfattribs={"layer": "PORTE", "rotation": 90, "xscale": 2, "yscale": 2, "zscale": 2})
        r.add_attrib("COD", "P-01 è", (1000, 1100))
        self.m.add_blockref("PORTA", (0, 0), dxfattribs={"layer": "GRIGLIA", "column_count": 3, "column_spacing": 500})
        self.m.add_text("Atrio", dxfattribs={"height": 200, "rotation": 30, "layer": "TESTI"}).set_placement((100, 200))
        self.m.add_mtext("Riga 1\\PRiga 2", dxfattribs={"char_height": 150, "layer": "TESTI"}).set_location((300, 400))
        self.m.add_linear_dim(base=(0, 300), p1=(0, 0), p2=(1000, 0)).render()
        self.m.add_hatch().paths.add_polyline_path([(0, 0), (1, 0), (1, 1)])
        self.doc.add_xref_def("altro.dwg", "ESTERNO")
        self.m.add_blockref("ESTERNO", (0, 0))
        esito, t, per = self.leggi()
        self.assertEqual(per["PORTE"], [[(1000, 1000), (1000, 1180)]])
        self.assertIn([(1000, 1000), (820, 1000)], per["FISSO"])
        self.assertEqual(len(per["GRIGLIA"]), 3)
        testi = {x["t"]: x for x in t["testi"]}
        self.assertEqual((testi["Atrio"]["h"], testi["Atrio"]["r"]), (200, 30))
        self.assertIn("Riga 1 Riga 2", testi)
        self.assertIn("P-01 è", testi)
        self.assertIn("100000", testi)  # il testo della quota, con lo stile di prova
        self.assertIn("1 campiture", " ".join(esito["avvisi"]))
        self.assertIn("ESTERNO", " ".join(esito["avvisi"]))

    def test_coordinate_geografiche(self):
        self.m.add_line((752_345_678.0, 4_923_456_789.0), (752_345_679.0, 4_923_456_789.0))
        _, t, _ = self.leggi()
        self.assertAlmostEqual(t["origine"][0], 752_345_678.5)
        _, punti, _ = leggi_bin((self.t / "x.bin").read_bytes())
        self.assertEqual(punti, [(-0.5, 0), (0.5, 0)], "il millimetro resta")

    def test_unita_mancante(self):
        self.doc.header["$INSUNITS"] = 0
        for lato, attesa in ((50, "m"), (5000, "cm"), (50_000, "mm")):
            self.m.delete_all_entities()
            self.m.add_line((0, 0), (lato, 0))
            esito, *_ = self.leggi()
            self.assertEqual((esito["unita_file"], esito["unita"]), (None, attesa))
            self.assertIn("non dice l'unità", esito["avvisi"][0])

    def test_limiti_ed_errori(self):
        for dati, atteso in ((b"AC1032xxxx", "DWG"), (b"PK\x03\x04", "zip"), (b"", "vuoto"), (b"ciao a tutti", "non è un DXF")):
            (self.t / "x.dxf").write_bytes(dati)
            with self.assertRaisesRegex(P.PiantaNonValida, atteso):
                P.leggi(self.t / "x.dxf")
        with self.assertRaisesRegex(P.PiantaNonValida, "non ci sono linee"):
            self.leggi()
        for i in range(20):
            self.m.add_line((0, i), (10, i))
        for nome, valore, atteso in (("MAX_OGGETTI", 10, "troppi oggetti"), ("MAX_PUNTI", 10, "troppo pesante")):
            with mock.patch.object(P, nome, valore), self.assertRaisesRegex(P.PiantaNonValida, atteso):
                self.leggi()

    def test_processo_a_parte(self):
        self.m.add_line((0, 0), (10, 0))
        self.doc.saveas(self.t / "x.dxf")

        def lancia(sorgente):
            r = subprocess.run([sys.executable, "-m", "common.bim.piante", json.dumps({"sorgente": str(sorgente), "uscita": str(self.t / "y.bin"), "memoria_mb": 2000})],
                               cwd=RADICE, capture_output=True, text=True, check=True)  # fmt: skip
            return json.loads(r.stdout.splitlines()[-1])

        self.assertEqual(lancia(self.t / "x.dxf")["esito"]["linee"], 1)
        (self.t / "z.dxf").write_bytes(b"AC1032")
        self.assertIn("DWG", lancia(self.t / "z.dxf")["errore"])


class Posizione(unittest.TestCase):
    def test_due_punti(self):
        for giro, scala in ((0, 1), (30, 1), (-170, 1), (90, 2.5)):
            a = math.radians(giro)

            def q(x, y, a=a, scala=scala):
                x, y = x / 1000 * scala, y / 1000 * scala
                return math.cos(a) * x - math.sin(a) * y + 12, math.sin(a) * x + math.cos(a) * y - 7

            p = P.due_punti([(1000, 2000), (9000, 5000)], [q(1000, 2000), q(9000, 5000)], 0.001)
            self.assertAlmostEqual(p["rotazione"], giro, places=6)
            self.assertAlmostEqual(p["scala"], scala, places=9)
            for punto in ((1000, 2000), (9000, 5000), (-3, 77)):
                for x, y in zip(P.applica(p, punto, 0.001), q(*punto), strict=True):
                    self.assertAlmostEqual(x, y, places=6)

    def test_scala_tenuta(self):
        p = P.due_punti([(0, 0), (10, 0)], [(0, 0), (10.2, 0)], 1, tieni_scala=True)
        self.assertEqual((p["scala"], round(p["scala_trovata"], 4)), (1.0, 1.02))
        self.assertAlmostEqual(P.applica(p, (0, 0), 1)[0], 0.1)  # l'errore si divide fra i due punti

    def test_punti_sbagliati(self):
        for d, m in (([(0, 0), (0, 0)], [(0, 0), (1, 0)]), ([(0, 0), (1, 0)], [(0, 0), (0, 0)])):
            with self.assertRaises(P.PiantaNonValida):
                P.due_punti(d, m, 1)

    def test_avviso(self):
        self.assertIsNone(P.avviso_scala(1.001, "mm"))
        self.assertIn("«cm»", P.avviso_scala(10.0, "mm"))
        self.assertIn("ridotto a 0,5", P.avviso_scala(0.5, "m"))
        self.assertEqual(P.applica(None, (1000, 0), 0.001), (1, 0))


if __name__ == "__main__":
    unittest.main()
