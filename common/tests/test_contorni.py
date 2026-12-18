"""Contorni catastali delle sedi (common/patrimonio/contorni.py): lettura del GML del WFS AdE,
scelta delle particelle e file conservati.
    python -m unittest common.tests.test_contorni
"""

import tempfile
import time
import unittest
from pathlib import Path

from common.patrimonio import contorni as c

GML = """<?xml version='1.0' encoding="UTF-8" ?>
<wfs:FeatureCollection xmlns:CP="http://mapserver.gis.umn.edu/mapserver" xmlns:gml="http://www.opengis.net/gml/3.2"
  xmlns:wfs="http://www.opengis.net/wfs/2.0">
 <wfs:member><CP:CadastralParcel gml:id="a"><CP:msGeometry><gml:Polygon><gml:exterior><gml:LinearRing>
  <gml:posList srsDimension="2">44.0 12.0 44.0 12.01 44.01 12.01 44.01 12.0 44.0 12.0</gml:posList></gml:LinearRing></gml:exterior>
  <gml:interior><gml:LinearRing><gml:posList>44.004 12.004 44.004 12.006 44.006 12.006 44.006 12.004 44.004 12.004</gml:posList>
  </gml:LinearRing></gml:interior></gml:Polygon></CP:msGeometry>
  <CP:NATIONALCADASTRALREFERENCE>H199A012400.00308</CP:NATIONALCADASTRALREFERENCE></CP:CadastralParcel></wfs:member>
 <wfs:member><CP:CadastralParcel gml:id="b"><CP:msGeometry><gml:MultiSurface><gml:surfaceMember><gml:Polygon><gml:exterior>
  <gml:LinearRing><gml:posList>44.02 12.02 44.02 12.03 44.03 12.03 44.02 12.02</gml:posList></gml:LinearRing></gml:exterior>
  </gml:Polygon></gml:surfaceMember></gml:MultiSurface></CP:msGeometry>
  <CP:NATIONALCADASTRALREFERENCE>C573_001500.A12</CP:NATIONALCADASTRALREFERENCE></CP:CadastralParcel></wfs:member>
</wfs:FeatureCollection>"""


class Contorni(unittest.TestCase):
    def test_gml_e_scelta(self):
        p = c.leggi_gml(GML)
        self.assertEqual([(x.comune, x.sezione, x.foglio, x.numero) for x in p], [("H199", "A", 124, "308"), ("C573", "", 15, "A12")])
        self.assertEqual(len(p[0].anelli), 2)  # esterno e buco
        self.assertEqual(p[0].anelli[0][0], [12.0, 44.0])  # lon, lat
        self.assertTrue(c.contiene(p[0], 12.002, 44.002))
        self.assertFalse(c.contiene(p[0], 12.005, 44.005))  # nel buco
        # senza catasto: la particella del punto; con il catasto: quelle elencate (foglio e numero normalizzati)
        self.assertEqual(c.scegli(p, 44.002, 12.002, [])[1], "punto")
        scelte, esito, mancanti = c.scegli(p, 44.002, 12.002, c.riferimenti([("15", "a12"), ("0124", "0308"), ("124", "308"), ("", "1")]))
        self.assertEqual(mancanti, [])
        self.assertEqual(esito, "catasto")
        self.assertEqual([x.rif for x in scelte], ["H199A012400.00308"])  # stesso comune del punto
        self.assertEqual(c.scegli(p, 44.025, 12.028, c.riferimenti([("15", "A12")]))[1], "catasto")
        self.assertEqual(c.scegli(p, 45.0, 12.0, [])[1], "nessuna")
        self.assertEqual(c.scegli(p, 44.002, 12.002, c.riferimenti([("99", "1")]))[1], "punto")
        r = c.risultato(*c.scegli(p, 44.002, 12.002, []))
        self.assertEqual(len(r["geometria"]["coordinates"]), 2)
        self.assertEqual(r["particelle"], [{"rif": "H199A012400.00308", "comune": "H199", "foglio": 124, "numero": "308"}])
        self.assertEqual(r["mancanti"], [])
        with self.assertRaises(ValueError):
            c.leggi_gml('<ServiceExceptionReport><ServiceException>Richiesta non valida</ServiceException></ServiceExceptionReport>')

    def test_url_e_cache(self):
        u = c.url(c.riquadro(44.4, 12.2, 100), "https://wfs.example.it/owfs")
        self.assertTrue(u.startswith("https://wfs.example.it/owfs?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=CP:CadastralParcel"))
        self.assertIn("BBOX=44.399102,12.198743,44.400898,12.201257,urn:ogc:def:crs:EPSG::6706", u)
        with tempfile.TemporaryDirectory() as d:
            cartella = Path(d) / "x"
            k = c.chiave_cache(44.4, 12.2, [(124, "308")])
            self.assertNotEqual(k, c.chiave_cache(44.4, 12.2, []))
            self.assertIsNone(c.leggi_cache(cartella, 9, k))
            c.scrivi_cache(cartella, 9, k, {"esito": "punto", "geometria": {"type": "MultiPolygon"}})
            self.assertEqual(c.leggi_cache(cartella, 9, k)["esito"], "punto")
            self.assertIsNone(c.leggi_cache(cartella, 9, "altra"))
            # senza contorno si riprova dopo un giorno
            c.scrivi_cache(cartella, 9, k, {"esito": "nessuna", "geometria": None})
            vecchio = time.time
            try:
                c.time.time = lambda: vecchio() + c.DURATA_VUOTO + 10
                self.assertIsNone(c.leggi_cache(cartella, 9, k))
            finally:
                c.time.time = vecchio


if __name__ == "__main__":
    unittest.main()
