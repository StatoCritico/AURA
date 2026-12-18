"""Patrimonio → Identifica (18/12/2026): codici Belfiore dall'elenco ISTAT (lettura, copia inclusa, file del
worker, aggiornamento periodico), subalterni scritti a mano, riferimenti e geometrie, contorno dalle particelle
scelte (incluse ed escluse, esito «parziale»).
    python -m unittest common.tests.test_identifica
"""

import asyncio
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx

from common.patrimonio import belfiore as b
from common.patrimonio import contorni as c
from common.patrimonio import identifica as i

CSV = ("Codice Regione;Codice Comune formato alfanumerico;Denominazione (Italiana e straniera);Denominazione in italiano;"
       "Sigla automobilistica;Codice Catastale del comune\n"
       "08;099002;Cattolica;Cattolica;RN;C357\n08;099023;Novafeltria;Novafeltria;RN;F137\n"
       "08;040008;Cesenatico;Cesenatico;FC;C574\n08;039014;Ravenna;Ravenna;RA;H199\n;;;;;\n").encode("cp1252")


class Belfiore(unittest.TestCase):
    def test_csv_e_copia_inclusa(self):
        d = b.leggi_csv(CSV)
        self.assertEqual(d["099023"], ["F137", "Novafeltria", "RN"])
        self.assertEqual(len(d), 4)
        t = b.tabella(None)  # copia inclusa in AURA
        self.assertGreater(len(t.comuni), b.MINIMO)
        self.assertEqual((t.belfiore("99002"), t.istat("c357"), t.nome("C574")), ("C357", "099002", "Cesenatico"))
        self.assertIsNone(t.belfiore(None))
        with self.assertRaises(ValueError):
            b.leggi_csv("a;b\n1;2\n")

    def test_aggiornamento_del_worker(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(b.dovuto(d))
            corto = httpx.MockTransport(lambda r: httpx.Response(200, content=CSV))
            esito = asyncio.run(b.aggiorna(d, httpx.AsyncClient(transport=corto)))
            self.assertIn("troppo corto", esito["errore"])  # tenuto il file di prima (qui: la copia inclusa)
            self.assertEqual(b.tabella(d).fonte, "copia inclusa in AURA")
            self.assertFalse(b.dovuto(d))  # dopo un errore si riprova dopo RIPROVA
            self.assertTrue(b.dovuto(d, time.time() + b.RIPROVA + 1))
            # elenco intero: la copia inclusa riscritta come CSV, letta dal worker
            righe = [f"08;{k};{v[1]};{v[1]};{v[2]};{v[0]}" for k, v in b.tabella(None).comuni.items()]
            pieno = CSV.decode("cp1252").splitlines()[0] + "\n" + "\n".join(righe)
            ok = httpx.MockTransport(lambda r: httpx.Response(200, content=pieno.encode("utf-8")))
            esito = asyncio.run(b.aggiorna(d, httpx.AsyncClient(transport=ok)))
            self.assertIsNone(esito["errore"])
            self.assertGreater(esito["comuni"], b.MINIMO)
            t = b.tabella(d)
            self.assertEqual((t.fonte, t.belfiore("039014")), (b.URL_ISTAT, "H199"))
            self.assertFalse(b.dovuto(d))
            self.assertTrue(b.dovuto(d, time.time() + b.GIORNI * 86400 + 1))
            with mock.patch.dict(os.environ, {"PATRIMONIO_ISTAT_GIORNI": "0"}):
                self.assertFalse(b.dovuto(d, time.time() + 10**9))
            # il sito risponde male: resta il file buono
            male = httpx.MockTransport(lambda r: httpx.Response(503))
            esito = asyncio.run(b.aggiorna(d, httpx.AsyncClient(transport=male)))
            self.assertIn("503", esito["errore"])
            self.assertEqual(b.tabella(d).fonte, b.URL_ISTAT)


class Identifica(unittest.TestCase):
    def test_subalterni_e_riferimenti(self):
        self.assertEqual(i.subalterni("1-3, 8; 012 a5"), ["1", "2", "3", "8", "12", "A5"])
        self.assertEqual(i.subalterni(""), [])
        for male in ("5-2", "1-500", "a/b"):
            with self.assertRaises(ValueError):
                i.subalterni(male)
        self.assertEqual(i.valida_rif("H199A012400.00308"), ("H199", "A", 124, "308"))
        self.assertEqual(i.valida_rif("C573_001500.A12"), ("C573", "", 15, "A12"))
        with self.assertRaises(ValueError):
            i.valida_rif("H199.1")
        g = i.geometria_valida({"type": "Polygon", "coordinates": [[[12, 44], [12.1, 44], [12.1, 44.1], [12, 44]]]})
        self.assertEqual(g["type"], "MultiPolygon")
        self.assertIsNone(i.geometria_valida({"type": "Point"}))
        with self.assertRaises(ValueError):
            i.geometria_valida({"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]})

    def test_contorno_dalle_particelle_scelte(self):
        lontana = {"rif": "H199A012400.308", "stato": "inclusa", "belfiore": "H199", "foglio": 124, "numero": "308",
                   "geometria": {"type": "MultiPolygon", "coordinates": [[[[12.3, 44.5], [12.31, 44.5], [12.31, 44.51], [12.3, 44.5]]]]}}
        vicina = c.Particella("H199A012500.9", "H199", "A", 125, "9", [[[12.0, 44.0], [12.01, 44.0], [12.01, 44.01], [12.0, 44.0]]])
        nel_punto = c.Particella("H199A013000.1", "H199", "A", 130, "1", [[[12.1, 44.1], [12.2, 44.1], [12.2, 44.2], [12.1, 44.1]]])
        rif = c.riferimenti([("124", "308", "H199"), ("125", "9", "H199"), ("200", "1", "H199"), ("125", "9", "C573")])
        scelte, esito, mancanti = c.scegli([vicina, nel_punto], 44.15, 12.15, rif, [lontana])
        self.assertEqual([p.rif for p in scelte], ["H199A012400.308", "H199A012500.9"])
        self.assertEqual((esito, mancanti), ("parziale", ["fg 200 part 1 (H199)", "fg 125 part 9 (C573)"]))
        # esclusa: non torna neanche come particella del punto
        esclusa = {"rif": "H199A013000.1", "stato": "esclusa", "belfiore": "H199", "foglio": 130, "numero": "1"}
        self.assertEqual(c.scegli([nel_punto], 44.15, 12.15, [], [esclusa])[1], "nessuna")
        self.assertEqual(c.scegli([nel_punto], 44.15, 12.15, [])[1], "punto")
        # tutto coperto da Identifica: nessuna richiesta al WFS
        self.assertTrue(c.basta_identifica(c.riferimenti([("124", "308", "H199")]), [lontana]))
        self.assertFalse(c.basta_identifica(rif, [lontana]))
        self.assertNotEqual(c.chiave_cache(44, 12, rif, [lontana]), c.chiave_cache(44, 12, rif, [lontana | {"stato": "esclusa"}]))
        self.assertEqual(asyncio.run(c.contorno(None, 44.15, 12.15, c.riferimenti([("124", "308")]), [lontana]))["esito"], "catasto")


class Worker(unittest.TestCase):
    def test_lavoro_periodico(self):
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "worker" / "src"))
        from belfiore import LavoriBelfiore

        async def prova():
            with tempfile.TemporaryDirectory() as d:
                l = LavoriBelfiore(mock.Mock(archivio_dir=d))  # noqa: E741
                with mock.patch.object(b, "aggiorna", mock.AsyncMock(return_value={"errore": None, "comuni": 7896})) as agg:
                    self.assertTrue(l.controlla())
                    self.assertFalse(l.controlla())  # già in corso
                    await l._task
                    agg.assert_awaited_once()
                self.assertFalse(LavoriBelfiore(mock.Mock(archivio_dir="")).controlla())
                await l.ferma()

        asyncio.run(prova())


if __name__ == "__main__":
    unittest.main()
