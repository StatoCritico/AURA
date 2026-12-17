"""Giro notturno dei contorni catastali (common/patrimonio/contorni_notte.py): finestra, ordine, pausa,
massimo per notte, arresto quando il WFS chiede di rallentare, file e riepilogo.
    python -m unittest common.tests.test_contorni_notte
"""

import asyncio
import json
import tempfile
import time
import unittest
from datetime import datetime, time as t
from pathlib import Path
from unittest import mock

import httpx

from common.patrimonio import contorni as c
from common.patrimonio import contorni_notte as n

GML = """<wfs:FeatureCollection xmlns:CP="http://mapserver.gis.umn.edu/mapserver" xmlns:gml="http://www.opengis.net/gml/3.2"
  xmlns:wfs="http://www.opengis.net/wfs/2.0"><wfs:member><CP:CadastralParcel><CP:msGeometry><gml:Polygon><gml:exterior>
  <gml:LinearRing><gml:posList>44.0 12.0 44.0 12.01 44.01 12.01 44.01 12.0 44.0 12.0</gml:posList></gml:LinearRing>
  </gml:exterior></gml:Polygon></CP:msGeometry><CP:NATIONALCADASTRALREFERENCE>H199A012400.308</CP:NATIONALCADASTRALREFERENCE>
  </CP:CadastralParcel></wfs:member></wfs:FeatureCollection>"""


class _Sessione:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *a):
        return False


def _voci(k=3):
    return [n.Voce(i, 44.002, 12.002, [], c.chiave_cache(44.002, 12.002, []) + str(i), float("inf")) for i in range(1, k + 1)]


class Finestra(unittest.TestCase):
    def test_finestra(self):
        self.assertEqual(n.finestra("01:30-05:30"), (t(1, 30), t(5, 30)))
        self.assertIsNone(n.finestra("spento"))
        self.assertIsNone(n.finestra(""))
        self.assertEqual(n.finestra("sbagliata"), (t(1, 30), t(5, 30)))
        f = n.finestra("23:00-04:00")
        self.assertTrue(n.dentro(f, datetime(2026, 12, 17, 23, 30)))
        self.assertTrue(n.dentro(f, datetime(2026, 12, 18, 3, 59)))
        self.assertFalse(n.dentro(f, datetime(2026, 12, 18, 4, 0)))
        self.assertFalse(n.dentro(n.finestra("01:30-05:30"), datetime(2026, 12, 17, 13, 0)))


class Giro(unittest.TestCase):
    def _giro(self, cartella, risposte, **kw):
        chieste, pause = [], []

        async def get(url, **_):
            chieste.append(url)
            codice = risposte.pop(0) if risposte else 200
            return httpx.Response(codice, content=GML.encode() if codice == 200 else b"")

        async def dormi(s):
            pause.append(s)

        http = mock.Mock(get=get)
        with mock.patch.object(n, "elenco", mock.AsyncMock(return_value=_voci())), \
                mock.patch.object(n.asyncio, "sleep", dormi):
            esito = asyncio.run(n.giro(lambda: _Sessione(), cartella.parent, http=http, pausa=3, **kw))
        return esito, chieste, pause

    def test_scarica_con_pausa_e_massimo(self):
        with tempfile.TemporaryDirectory() as d:
            cartella = Path(d) / c.CARTELLA
            esito, chieste, pause = self._giro(cartella, [200, 500, 200])
            self.assertEqual((len(chieste), pause), (3, [3, 3]))  # una richiesta alla volta, pausa tra l'una e l'altra
            self.assertEqual((esito["scaricate"], esito["trovate"], esito["errori"], esito["fermato"]), (2, 2, 1, ""))
            self.assertEqual(json.loads((cartella / "1.json").read_text())["risultato"]["esito"], "punto")
            self.assertIn("2", json.loads((cartella / "errori.json").read_text()))
            self.assertEqual(n.riepilogo(cartella)["scaricate"], 2)
            esito, chieste, _ = self._giro(cartella, [], massimo=1)
            self.assertEqual((len(chieste), esito["fermato"]), (1, "raggiunto il massimo di 1 richieste per notte"))
            # l'errore della sede 2 resta fino a quando non riesce
            self.assertIn("2", json.loads((cartella / "errori.json").read_text()))

    def test_si_ferma_se_il_wfs_chiede_di_rallentare(self):
        with tempfile.TemporaryDirectory() as d:
            esito, chieste, _ = self._giro(Path(d) / c.CARTELLA, [200, 429, 200])
            self.assertEqual(len(chieste), 2)
            self.assertIn("429", esito["fermato"])

    def test_fine_della_finestra(self):
        with tempfile.TemporaryDirectory() as d:
            esito, chieste, _ = self._giro(Path(d) / c.CARTELLA, [], fine=datetime(2000, 1, 1))
            self.assertEqual((chieste, esito["fermato"]), ([], "fine della finestra notturna"))


class Elenco(unittest.TestCase):
    def test_ordine_e_rinnovo(self):
        """Senza file o con la chiave cambiata prima; quelli recenti saltati; vecchi oltre RINNOVO dopo."""
        with tempfile.TemporaryDirectory() as d:
            cartella = Path(d)
            k = c.chiave_cache(44.0, 12.0, [])
            c.scrivi_cache(cartella, 2, k, {"esito": "punto", "geometria": {"type": "MultiPolygon"}})
            c.scrivi_cache(cartella, 3, k, {"esito": "punto", "geometria": {"type": "MultiPolygon"}})
            p = cartella / "3.json"
            dati = json.loads(p.read_text())
            dati["quando"] = time.time() - n.RINNOVO - 100
            p.write_text(json.dumps(dati))
            sede = lambda i: mock.Mock(id=i, tipo="Edificio")  # noqa: E731
            sessione = mock.Mock()
            sessione.scalars = mock.AsyncMock(side_effect=[mock.Mock(all=lambda: [sede(1), sede(2), sede(3)]),
                                                           mock.Mock(all=lambda: [])])
            sessione.execute = mock.AsyncMock(return_value=[(1, "44.0", "12.0"), (2, "44.0", "12.0"), (3, "44.0", "12.0")])
            with mock.patch.object(n.scrittura, "seleziona", mock.AsyncMock(return_value=mock.MagicMock())), \
                    mock.patch.object(n, "select", mock.MagicMock()):
                voci = asyncio.run(n.elenco(sessione, cartella))
            self.assertEqual([v.sede_id for v in voci], [1, 3])


if __name__ == "__main__":
    unittest.main()
