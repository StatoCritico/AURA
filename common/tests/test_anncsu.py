"""Indirizzario ANNCSU (common/archivi/anncsu.py): normalizzazione degli indirizzi (DUG abbreviate,
accenti, apostrofi, esponenti, snc), lettura del file nel formato reale (ZIP con CSV, virgola decimale,
ETRF2000), coordinate in WGS84, abbinamento delle sedi (civico esatto, civico vicino, solo via, non
trovata) e scaricamento con un trasporto HTTP finto.
    python -m unittest common.tests.test_anncsu
"""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from common import rete
from common.archivi import anncsu as a
from common.tests.anncsu_finto import SEDI, csv_finto, zip_finto


def _indice(comuni=None):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "INDIR_EMIL.zip"
        p.write_bytes(zip_finto())
        return a.leggi_indice(a.righe_file(p), comuni)


class Normalizzazione(unittest.TestCase):
    def test_dug_accenti_apostrofi(self):
        self.assertEqual(a.parole_via("V.le Randi"), ["VIALE", "RANDI"])
        self.assertEqual(a.parole_via("VLE RANDI"), ["VIALE", "RANDI"])
        self.assertEqual(a.parole_via("P.zza della Libertà"), ["PIAZZA", "DELLA", "LIBERTA"])
        self.assertEqual(a.chiave_via("PIAZZA DELLA LIBERTA'"), a.chiave_via("P.za della libertà"))
        self.assertEqual(a.chiave_via("VIA PORT'AUREA"), a.chiave_via("Via Port’Aurea"))
        self.assertEqual(a.parole_via("Via F.lli Rosselli"), ["VIA", "FRATELLI", "ROSSELLI"])
        self.assertEqual(a.parole_via("C.so Garibaldi"), ["CORSO", "GARIBALDI"])
        self.assertEqual(a.parole_via("V. Roma"), ["VIA", "ROMA"])
        # numeri romani in cifre (XX Settembre = 20 Settembre), ma non le iniziali né la DUG
        self.assertEqual(a.chiave_via("Via XX Settembre"), a.chiave_via("VIA 20 SETTEMBRE"))
        self.assertEqual(a.parole_via("Via C. Battisti"), ["VIA", "C", "BATTISTI"])

    def test_civici(self):
        casi = {
            "Viale Vincenzo Randi, 5": ("VIALE VINCENZO RANDI", 5, "", False),
            "V.le Randi 5/A": ("VIALE RANDI", 5, "A", False),
            "Via Asili Baldini, 23/a": ("VIA ASILI BALDINI", 23, "A", False),
            "Via Roma n. 12 bis": ("VIA ROMA", 12, "BIS", False),
            "Via Roma 12bis": ("VIA ROMA", 12, "BIS", False),
            "Via Roma, 12 B": ("VIA ROMA", 12, "B", False),
            "Via Roma N° 5": ("VIA ROMA", 5, "", False),
            "Corso Mazzini 12-14": ("CORSO MAZZINI", 12, "", False),
            "Via Missiroli snc": ("VIA MISSIROLI", None, "", True),
            "Via Roma s.n.": ("VIA ROMA", None, "", True),
            "Via Roma, S.N.C.": ("VIA ROMA", None, "", True),
            "Via XX Settembre": ("VIA 20 SETTEMBRE", None, "", False),
            "Via 2 Giugno 15": ("VIA 2 GIUGNO", 15, "", False),
            "Piazza della Libertà, 1 A": ("PIAZZA DELLA LIBERTA", 1, "A", False),
            "Via Roma, 5 Faenza": ("VIA ROMA", 5, "", False),
        }
        for testo, atteso in casi.items():
            i = a.leggi_indirizzo(testo)
            self.assertEqual((" ".join(i.via), i.civico, i.esponente, i.snc), atteso, testo)
        self.assertEqual(a.leggi_indirizzo("V.le Randi 5/A").testo_civico(), "5/A")
        self.assertEqual(a.leggi_indirizzo("Via Missiroli snc").testo_civico(), "snc")


class Coordinate(unittest.TestCase):
    def test_wgs84_e_distanza(self):
        # ETRF2000 → WGS84: trasformazione EPSG:1149 a parametri nulli (1 m): stessi valori, 6 decimali
        self.assertEqual(a.a_wgs84(12.1905530, 44.4100635), (44.410063, 12.190553))
        self.assertEqual(a.numero("44,4100635"), 44.4100635)
        self.assertIsNone(a.numero(""))
        self.assertTrue(a.in_italia(44.41, 12.19))
        self.assertFalse(a.in_italia(48.85, 2.35))
        # un grado di latitudine ~ 111,2 km; due civici vicini di viale Randi a ~150 m
        self.assertAlmostEqual(a.distanza_m(44, 12, 45, 12), 111195, delta=5)
        self.assertAlmostEqual(a.distanza_m(44.4100635, 12.190553, 44.4101712, 12.1924205), 149, delta=2)
        try:  # se pyproj c'è, conferma che PROJ non sposta i punti fra ETRF2000 (EPSG:6706) e WGS84
            from pyproj import Transformer
        except ImportError:
            return
        t = Transformer.from_crs("EPSG:6706", "EPSG:4326", always_xy=True)
        lon, lat = t.transform(12.190553, 44.4100635)
        self.assertLess(a.distanza_m(lat, lon, *a.a_wgs84(12.190553, 44.4100635)), 1.5)

    def test_url(self):
        self.assertTrue(a.url_regione(None, "emil").endswith("getds.php?INDIR_EMIL"))
        self.assertEqual(a.url_regione("https://esempio.it/x.zip", "EMIL"), "https://esempio.it/x.zip")


class LetturaEAbbinamento(unittest.TestCase):
    def test_lettura(self):
        indice = _indice({"039014", "039004", "040007", "099014"})
        self.assertEqual(indice.righe, len(csv_finto().decode().splitlines()) - 1)
        self.assertNotIn("037006", indice.comuni)  # provincia non richiesta
        randi = indice.comuni["039014"].vie[a.chiave_via("VIALE VINCENZO RANDI")]
        self.assertEqual([c.testo for c in randi.civici], ["5", "8", "10/B", "10"])  # 10/C senza coordinate
        self.assertEqual(indice.senza_coordinate, 2)  # 10/C e il punto a Parigi
        self.assertEqual((randi.civici[0].lat, randi.civici[0].lon), (44.410063, 12.190553))

    def test_abbinamenti(self):
        indice = _indice()
        esiti = {s["codice"]: a.abbina(s, indice) for s in SEDI}
        e = esiti["1RAU"]
        self.assertEqual((e["tipo"], e["via"], e["odonimo"], e["civico"]), ("ESATTO", "esatta", "VIA PORT'AUREA", "57"))
        self.assertEqual((e["lat"], e["lon"]), (44.414364, 12.192637))
        # F.lli = FRATELLI; il 76 non c'è: il più vicino è il 74 o il 78 (pari distanza): il 74 senza esponente
        e = esiti["2FBR"]
        self.assertEqual((e["tipo"], e["civico"], e["differenza"]), ("VICINO", "74", -2))
        # «S. Egidio» = «SANT'EGIDIO»: via abbinata per parole
        e = esiti["4CCE"]
        self.assertEqual((e["tipo"], e["via"], e["odonimo"]), ("ESATTO", "parziale", "VIA CERCHIA DI SANT'EGIDIO"))

        def sede(indirizzo, istat="039014"):
            return a.abbina({"id": 1, "codice": "X", "indirizzo": indirizzo, "istat": istat}, indice)

        self.assertEqual(sede("V.le Randi 10/b")["civico"], "10/B")  # abbreviazioni, esponente minuscolo
        e = sede("Viale Vincenzo Randi 10/C")  # 10/C senza coordinate: stesso numero, altro esponente
        self.assertEqual((e["tipo"], e["differenza"], e["civico"]), ("VICINO", 0, "10"))
        e = sede("Viale Vincenzo Randi 7")  # l'8 dista 1, il 5 dista 2
        self.assertEqual((e["tipo"], e["civico"], e["differenza"]), ("VICINO", "8", 1))
        e = sede("Piazza del Popolo")
        self.assertEqual((e["tipo"], e["civici_via"]), ("VIA", 3))
        self.assertAlmostEqual(e["lat"], 44.417457, places=5)
        self.assertEqual(sede("Piazza del Popolo snc")["tipo"], "VIA")
        e = sede("Via Randi, 5")  # DUG diversa (via/viale): abbinata ma da controllare
        self.assertEqual((e["tipo"], e["via"]), ("ESATTO", "simile"))
        self.assertIn("somiglianza", e["avviso"])
        e = sede("Viale Vincenzo Randy, 5")  # errore di battitura
        self.assertEqual((e["tipo"], e["via"]), ("ESATTO", "simile"))
        self.assertEqual(sede("Via Inesistente 3")["tipo"], "NON_TROVATA")
        self.assertIn("altra regione", sede("Via Roma 1", "058091")["nota"])
        self.assertIn("ISTAT", sede("Via Roma 1", None)["nota"])
        # Rimini: «Asili Baldini» = «ASILI ALESSANDRO BALDINI»; il civico finto lontano ha l'avviso
        e = sede("Via Asili Baldini, 23/a", "099014")
        self.assertEqual((e["tipo"], e["via"], e["civico"], e["avviso"]), ("ESATTO", "parziale", "23/A", None))
        e = sede("Via del Punto Lontano 1", "099014")
        self.assertEqual(e["tipo"], "ESATTO")
        self.assertIn("lontano", e["avviso"])
        self.assertEqual(a.riepilogo(esiti.values()), {"ESATTO": 3, "VICINO": 1, "VIA": 0, "NON_TROVATA": 0})

    def test_scaricamento(self):
        chieste = []

        def sito(req: httpx.Request) -> httpx.Response:
            chieste.append(str(req.url))
            if req.url.params.get("INDIR_EMIL") is not None or str(req.url).endswith("INDIR_EMIL"):
                return httpx.Response(200, content=zip_finto(), headers={
                    "content-disposition": 'attachment; filename="indirizzarioEmilia-romagna20261102.zip"'})
            return httpx.Response(403)

        async def prova():
            avvisi = []
            async with httpx.AsyncClient(transport=httpx.MockTransport(sito)) as http:
                with tempfile.TemporaryDirectory() as tmp:
                    esiti, indice = await a.scarica_e_abbina(http, a.url_regione(None, "EMIL"), SEDI, avvisi.append, tmp)
                    self.assertEqual(list(Path(tmp).iterdir()), [])  # file temporaneo tolto
                with self.assertRaises(a.ErroreAnncsu):
                    await a.scarica_e_abbina(http, a.url_regione(None, "LOMB"), SEDI)
            return esiti, indice, avvisi

        with mock.patch.object(rete, "_host_pubblico", return_value=True):  # sito finto: pubblico
            esiti, indice, avvisi = asyncio.run(prova())
        self.assertEqual(indice.file, "indirizzarioEmilia-romagna20261102.zip")
        self.assertEqual(set(esiti), {"8", "9", "50", "100"})
        self.assertEqual(esiti["9"]["tipo"], "ESATTO")
        self.assertTrue(any("Lettura dei civici di 3 comuni" in x for x in avvisi))
        self.assertIn("INDIR_EMIL", chieste[0])


if __name__ == "__main__":
    unittest.main()
