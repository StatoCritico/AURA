"""Giro notturno dei contorni catastali nel worker (worker/src/contorni.py): parte solo nella finestra,
una volta per notte, scrive i file delle sedi con le coordinate; WFS finto, nessuna attesa vera.
    cd worker/tests && python test_contorni_worker.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

import httpx  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from common.models import Base  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.patrimonio import contorni as c  # noqa: E402
from contorni import LavoriContorni  # noqa: E402

GML = """<wfs:FeatureCollection xmlns:CP="http://mapserver.gis.umn.edu/mapserver" xmlns:gml="http://www.opengis.net/gml/3.2"
  xmlns:wfs="http://www.opengis.net/wfs/2.0"><wfs:member><CP:CadastralParcel><CP:msGeometry><gml:Polygon><gml:exterior>
  <gml:LinearRing><gml:posList>{}</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></CP:msGeometry>
  <CP:NATIONALCADASTRALREFERENCE>H199A012400.308</CP:NATIONALCADASTRALREFERENCE></CP:CadastralParcel></wfs:member>
  </wfs:FeatureCollection>"""


def _riquadro(url: str) -> str:
    """Un quadrato grande come il riquadro chiesto: contiene sempre il punto della sede."""
    s, o, n, e = (float(x) for x in url.split("BBOX=")[1].split(",")[:4])
    return f"{s} {o} {s} {e} {n} {e} {n} {o} {s} {o}"


class ContorniWorker(unittest.TestCase):
    def test_giro_notturno(self):
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        chieste = []

        async def wfs(_self, url, **_):
            chieste.append(url)
            return httpx.Response(200, content=GML.format(_riquadro(url)).encode())

        async def prova_():
            motore = create_async_engine(f"sqlite+aiosqlite:///{cartella.name}/w.db")
            async with motore.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            fabbrica = async_sessionmaker(motore, expire_on_commit=False)
            lavori = LavoriContorni(fabbrica, SimpleNamespace(archivio_dir=cartella.name), fabbrica)
            with mock.patch.dict(os.environ, {"PATRIMONIO_CONTORNI_NOTTE": "01:30-05:30", "PATRIMONIO_CONTORNI_PAUSA": "0"}), \
                    mock.patch("httpx.AsyncClient.get", wfs):
                # notti nel futuro: il giro confronta la fine della finestra con l'orologio vero
                g = datetime.combine(date.today() + timedelta(days=30), time())
                self.assertFalse(lavori.controlla(g - timedelta(hours=11)))  # di giorno no
                self.assertTrue(lavori.controlla(g + timedelta(hours=2)))
                self.assertFalse(lavori.controlla(g + timedelta(hours=2, minutes=1)))  # già in corso o fatto
                await lavori._task
                self.assertFalse(lavori.controlla(g + timedelta(hours=3)))  # una volta per notte
                fatte = len(chieste)
                self.assertGreater(fatte, 0)
                # notte dopo: i file sono freschi, nessuna richiesta
                self.assertTrue(lavori.controlla(g + timedelta(days=1, hours=2)))
                await lavori._task
                self.assertEqual(len(chieste), fatte)
            await motore.dispose()
            return fatte

        fatte = asyncio.run(prova_())
        cart = c.cartella(cartella.name)
        file_sedi = [p for p in cart.glob("*.json") if p.stem.isdigit()]
        self.assertEqual(len(file_sedi), fatte)
        riepilogo = json.loads((cart / "riepilogo.json").read_text())
        self.assertEqual((riepilogo["sedi_da_scaricare"], riepilogo["scaricate"]), (0, 0))
        dato = json.loads(file_sedi[0].read_text())
        self.assertIsNotNone(dato["risultato"]["geometria"])


if __name__ == "__main__":
    unittest.main()
