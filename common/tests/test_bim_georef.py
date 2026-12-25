"""Georeferenziazione degli IFC (common/bim/georef.py).   cd common/tests && python test_bim_georef.py"""

from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common.bim import georef as G


class Georef(unittest.TestCase):
    def test_utm(self):
        # sul meridiano centrale: 45° N ha nord 4982950,400 (arco di meridiano WGS 84 per 0,9996)
        lat, lon, convergenza = G.da_utm(500_000, 4_982_950.400, 9)
        self.assertAlmostEqual(lat, 45, 7)
        self.assertAlmostEqual(lon, 9, 9)
        self.assertAlmostEqual(convergenza, 0, 9)
        for est, nord in ((276_000, 4_921_000), (740_000, 4_900_000)):
            a, b = G.da_utm(est, nord, 15), G.da_utm(est + 1000, nord, 15)
            self.assertAlmostEqual(G.distanza(*a[:2], *b[:2]), 1000, delta=4)
        self.assertLess(G.da_utm(276_000, 4_921_000, 15)[2], 0)
        self.assertGreater(G.da_utm(740_000, 4_921_000, 9)[2], 0)
        # posti simmetrici nei due fusi: stessa latitudine, stessa distanza dal meridiano centrale
        a, b = G.da_utm(738_957.6, 4_876_249.1, 9), G.da_utm(261_042.4, 4_876_249.1, 15)
        self.assertAlmostEqual(a[0], b[0], 9)
        self.assertAlmostEqual(a[1] - 9, 15 - b[1], 9)

    def test_mappa(self):
        def ifc(crs, est="276000.", nord="4921000.", x="0.", y="1."):
            return (f"#5=IFCPROJECTEDCRS({crs});\n#6= IFCMAPCONVERSION(#2,#5,{est},{nord},12.5,{x},{y},1.);").encode()

        r = G.da_testo(ifc("'EPSG:7792','RDN2008; fuso ''33''',$,$,$,$,$"))
        self.assertEqual((r["origine"], r["sistema"], r["quota"]), ("crs", "EPSG:7792", 12.5))
        # asse X del modello verso il nord della griglia: l'asse Y guarda a ovest (−90°), più la convergenza
        self.assertAlmostEqual(r["rotazione"], -90 + G.da_utm(276_000, 4_921_000, 15)[2], 3)
        self.assertIn("EPSG:3003", G.da_testo(ifc("'EPSG:3003',$,$,$,$,$,$"))["avviso"])
        self.assertEqual(G.da_testo(ifc("'EPSG:32633',$,$,$,$,$,$", "0.", "0.")), {})

    def test_sito(self):
        sito = b"#1=IFCSITE('a;b',$,'Sito (1)',$,$,#3,$,$,.ELEMENT.,(44,24,24,120000),(12,11,10),2.5,$,$);"
        r = G.da_testo(sito)
        self.assertAlmostEqual(r["lat"], 44 + 24 / 60 + 24.12 / 3600, 7)
        self.assertAlmostEqual(r["lon"], 12 + 11 / 60 + 10 / 3600, 7)
        self.assertEqual((r["quota"], r["rotazione"], r["origine"]), (2.5, 0.0, "sito"))
        self.assertEqual(G.da_testo(b"#1=IFCSITE('a',$,$,$,$,$,$,$,.ELEMENT.,(0,0,0),(0,0,0),$,$,$);"), {})
        self.assertEqual(G.da_testo(b"#1=IFCSITE('a',$,$,$,$,$,$,$,.ELEMENT.,$,$,$,$,$);"), {})

    def test_coordinate_dirette(self):
        self.assertEqual(G.da_coordinate(12, 30), [])
        self.assertEqual([x["sistema"] for x in G.da_coordinate(276_000, 4_921_000)], ["EPSG:32632", "EPSG:32633"])

    def test_file(self):
        testo = b"#1=IFCSITE('a',$,$,$,$,$,$,$,.ELEMENT.,(44,24,24),(12,11,10),0.,$,$);"
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "x.ifc"
            f.write_bytes(testo)
            self.assertEqual(G.leggi(f)["origine"], "sito")
            with zipfile.ZipFile(Path(t) / "x.ifczip", "w") as z:
                z.writestr("m.ifc", testo)
            self.assertEqual(G.leggi(Path(t) / "x.ifczip")["origine"], "sito")
            f.write_bytes(b"")
            self.assertEqual(G.leggi(f), {})
            self.assertEqual(G.leggi(Path(t) / "manca.ifc"), {})


if __name__ == "__main__":
    unittest.main()
