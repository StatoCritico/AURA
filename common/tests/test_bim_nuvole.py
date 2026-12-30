"""Rilievi della voce BIM: lettura di LAS, LAZ, PLY ed E57, sfoltimento, ottanti e precisione con coordinate geografiche
(common/bim/nuvole_prepara.py), allineamento, formati rifiutati con la conversione da fare (common/bim/nuvole.py).
    python -m unittest common.tests.test_bim_nuvole        (servono numpy, lazrs e pye57: worker/requirements.txt)
"""

from __future__ import annotations

import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]

import numpy as np  # noqa: E402
from nuvole_finte import leggi_preparata, scrivi_e57, scrivi_las, scrivi_ply, stanza  # noqa: E402

from common.bim import archivio as A  # noqa: E402
from common.bim import nuvole as N  # noqa: E402
from common.bim import nuvole_prepara as P  # noqa: E402


def _celle(p, passo=0.002):
    """Insieme delle celle occupate, per confrontare due nuvole senza un albero di ricerca."""
    return set(map(tuple, np.floor(p / passo).astype(np.int64)))


class Preparazione(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)

    def _prepara(self, f, **k):
        esito = P.prepara(f, self.t / "out", self.t / "tmp", **k)
        self.assertEqual(list((self.t / "tmp").iterdir()), [], "i provvisori si tolgono strada facendo")
        self.assertEqual(sorted(p.name for p in (self.t / "out").iterdir()), ["indice.json", "punti.bin"])
        return esito, *leggi_preparata(self.t / "out")

    def _uguali(self, trovati, attesi, tolleranza=0.0004):
        """Ogni punto preparato è un punto del file (nessuna media, nessuna invenzione): stesso ordine lessicografico."""
        self.assertEqual(len(trovati), len(attesi))
        a, b = (p[np.lexsort(np.round(p - attesi.min(axis=0), 2).T)] for p in (trovati, attesi))
        # l'arrotondamento può scambiare due vicini: si confrontano le distribuzioni e l'insieme delle celle allargate
        self.assertLess(np.abs(a.mean(axis=0) - b.mean(axis=0)).max(), tolleranza)
        vicine = {tuple(c + np.array(s)) for c in np.floor(b / 0.002).astype(np.int64) for s in np.ndindex(3, 3, 3)}
        self.assertTrue({(x + 1, y + 1, z + 1) for x, y, z in _celle(a)} <= vicine)

    def test_formati(self):
        xyz, rgb, inte = stanza(8000)
        for nome, f in {
            "las 2": scrivi_las(self.t / "a.las", xyz, rgb, inte), "las 3 a 8 bit": scrivi_las(self.t / "b.las", xyz, rgb, inte, formato=3, bit8=True),
            "las 1.4": scrivi_las(self.t / "c.las", xyz, rgb, inte, formato=7), "laz": scrivi_las(self.t / "d.laz", xyz, rgb, inte, compresso=True),
            "laz 1.4": scrivi_las(self.t / "e.laz", xyz, rgb, inte, formato=7, compresso=True), "ply": scrivi_ply(self.t / "f.ply", xyz, rgb, inte),
            "ply big": scrivi_ply(self.t / "g.ply", xyz, rgb, inte, codifica="binary_big_endian", tipo="float"),
            "ply ascii": scrivi_ply(self.t / "h.ply", xyz, rgb, inte, codifica="ascii"),
        }.items():  # fmt: skip
            with self.subTest(nome):
                e, i, p, c, q, _ = self._prepara(f, passo_mm=0)
                self.assertEqual((e["punti_originali"], e["punti"], i["punti"]), (8000, 8000, 8000))
                self._uguali(p, xyz)
                rosse = np.abs(p[:, 0]) < 0.01
                self.assertEqual(len(np.unique(c, axis=0)), 6)
                self.assertGreater((c[rosse] == [200, 40, 40]).all(axis=1).mean(), 0.9)
                self.assertTrue(i["colore"] and i["intensita"] and q.max() == 65535 and q.min() == 0)

    def test_e57_con_piu_scansioni(self):
        xyz, rgb, inte = stanza(9000)
        giro, sposta = (math.cos(math.pi / 8), 0, 0, math.sin(math.pi / 8)), (700_010.0, 4_900_020.0, 5.0)  # 45 gradi
        c, s = math.cos(math.pi / 4), math.sin(math.pi / 4)
        brutti = np.zeros(4000, bool)
        brutti[:50] = True
        locali = xyz[:4000].copy()
        locali[:50] = 0
        f = scrivi_e57(self.t / "a.e57", [(locali, rgb[:4000], inte[:4000], giro, sposta, brutti),
                                          (xyz[4000:], None, inte[4000:], (1, 0, 0, 0), sposta, np.zeros(5000, bool))])  # fmt: skip
        e, i, p, c_, _, _ = self._prepara(f, passo_mm=0)
        attesi = np.concatenate([xyz[50:4000] @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]), xyz[4000:]]) + np.array(sposta)
        self.assertEqual(e["punti"], 8950)
        self._uguali(p, attesi)
        self.assertIn("1 scansioni su 2 sono senza colore", e["avvisi"][0])
        self.assertGreater((c_ == 160).all(axis=1).sum(), 4900)

    def test_precisione_con_coordinate_geografiche(self):
        xyz, rgb, inte = stanza(5000, origine=(706_123.4567, 4_923_456.789, 12.345))
        e, i, p, *_ = self._prepara(scrivi_las(self.t / "a.las", xyz, rgb, inte), passo_mm=0)
        self.assertTrue(all(float(v).is_integer() for v in i["origine"]))
        # ogni punto ha il suo originale entro mezzo millimetro
        for k in range(0, 5000, 97):
            self.assertLess(np.linalg.norm(xyz - p[k], axis=1).min(), 0.0005)

    def test_livelli_e_sfoltimento(self):
        xyz, rgb, inte = stanza(400_000)
        f = scrivi_las(self.t / "a.las", xyz, rgb, inte)
        with mock.patch.multiple(P, SECCHIO=30_000):  # più secchi: i livelli alti si compongono da pezzi diversi
            e, i, p, _, _, liv = self._prepara(f, passo_mm=10)
        self.assertEqual(e["punti"], len(p))
        attese = len(np.unique(np.floor((xyz - i["origine"]) / 0.01).astype(np.int64), axis=0))
        self.assertLess(abs(len(p) / attese - 1), 0.02)
        nodi = {tuple(n[:4]): n[5] for n in i["nodi"]}
        self.assertEqual(len(nodi), len(i["nodi"]), "nessun nodo doppio")
        for d, x, y, z in nodi:
            self.assertTrue(d == 0 or (d - 1, x >> 1, y >> 1, z >> 1) in nodi, "ogni nodo ha il padre: senza, non si vedrebbe mai")
        self.assertLess(max(nodi.values()), 60_000)
        self.assertGreater((liv == 0).sum(), 3000)
        # la radice da sola copre tutta la stanza
        r = p[liv == 0]
        self.assertTrue((np.ptp(r, axis=0) > [5.9, 3.9, 2.9]).all())
        byte = sorted((n[4], n[5]) for n in i["nodi"])
        self.assertEqual([b for b, _ in byte], [0, *np.cumsum([n * N.BYTE_PUNTO for _, n in byte])[:-1].tolist()])

    def test_massimo_di_punti(self):
        xyz, rgb, inte = stanza(300_000)
        e, *_ = self._prepara(scrivi_las(self.t / "a.las", xyz, rgb, inte), passo_mm=1, punti_massimi=50_000)
        self.assertTrue(25_000 < e["punti"] <= 51_000, e["punti"])
        self.assertIn("Sfoltimento allargato da 1 a", e["avvisi"][0])
        with self.assertRaisesRegex(N.NuvolaNonValida, "milioni di punti"):
            self._prepara(self.t / "a.las", punti_letti_massimi=1000)

    def test_unita_asse_e_punti_errati(self):
        xyz, rgb, inte = stanza(5000)
        storta = np.column_stack([xyz[:, 0], xyz[:, 2], -xyz[:, 1]]) * 1000  # Y in alto, millimetri
        storta[0] = np.nan
        e, _, p, *_ = self._prepara(scrivi_ply(self.t / "a.ply", storta, rgb, inte), passo_mm=0, unita="mm", asse_su="y")
        self.assertEqual(e["punti"], 4999)
        self._uguali(p, xyz[1:])
        self.assertIn("1 punti senza coordinate valide", e["avvisi"][0])
        lontano = xyz.copy()
        lontano[0] = 9e6
        with self.assertRaisesRegex(N.NuvolaNonValida, "unità di misura"):
            self._prepara(scrivi_ply(self.t / "b.ply", lontano, rgb, inte))
        lontano[0] = 3000
        e, *_ = self._prepara(scrivi_ply(self.t / "c.ply", lontano, rgb, inte))
        self.assertIn("punti isolati", e["avvisi"][0])

    def test_disco_pieno(self):
        f = scrivi_las(self.t / "a.las", *stanza(1000))
        with mock.patch.object(P.shutil, "disk_usage", return_value=mock.Mock(free=1000)), self.assertRaisesRegex(N.NuvolaNonValida, "Spazio insufficiente"):
            P.prepara(f, self.t / "out", self.t / "tmp")

    def test_file_rovinati(self):
        xyz, rgb, inte = stanza(3000)
        intero = {e: f.read_bytes() for e, f in {"las": scrivi_las(self.t / "a.las", xyz, rgb, inte), "ply": scrivi_ply(self.t / "a.ply", xyz, rgb, inte)}.items()}
        for est, b in intero.items():
            (self.t / f"x.{est}").write_bytes(b[:-100])
            with self.assertRaisesRegex(N.NuvolaNonValida, "incompleto"):
                N.esamina(self.t / f"x.{est}")
        laz = scrivi_las(self.t / "a.laz", xyz, rgb, inte, compresso=True).read_bytes()
        (self.t / "x.laz").write_bytes(laz[: len(laz) // 2])
        with self.assertRaisesRegex(N.NuvolaNonValida, "incompleto o rovinato"):
            P.prepara(self.t / "x.laz", self.t / "out", self.t / "tmp")
        for contenuto, parola in ((b"ciao", "non è una nuvola"), (b"ply\nformat ascii 1.0\nelement vertex 0\nproperty float x\nproperty float y\nproperty float z\nend_header\n", "non contiene punti"),
                                  (b"ply\nformat ascii 1.0\nelement vertex 1\nproperty float x\nproperty float y\nproperty float z\nproperty float f_dc_0\nend_header\n1 2 3 4\n", "splat")):  # fmt: skip
            (self.t / "x").write_bytes(contenuto)
            with self.assertRaisesRegex(N.NuvolaNonValida, parola):
                N.esamina(self.t / "x")
        (self.t / "x.e57").write_bytes(b"ASTM-E57" + b"\0" * 5000)
        with self.assertRaisesRegex(N.NuvolaNonValida, "E57"):
            P.prepara(self.t / "x.e57", self.t / "out", self.t / "tmp")


class E57Ostile(unittest.TestCase):
    def test_dtd(self):
        """L'XML di un E57 con un DTD (entità esterne, testo che si moltiplica) si rifiuta prima di darlo alla libreria."""
        with tempfile.TemporaryDirectory() as t:
            punti, rgb, inte = stanza(500)
            f = scrivi_e57(Path(t) / "a.e57", [(punti, rgb, inte, [1, 0, 0, 0], [0, 0, 0], np.zeros(len(punti), bool))])
            self.assertEqual(N.esamina(f)["formato"], "e57")
            buono = f.read_bytes()
            i = buono.index(b"<?xml")
            for male in (b"<!DOCTYPE x [", b"<!entity a", "<!DOCTYPE".encode("utf-16-le")):
                f.write_bytes(buono[:i] + male + buono[i + len(male) :])
                with self.assertRaisesRegex(N.NuvolaNonValida, "DTD"):
                    N.esamina(f)
            f.write_bytes(buono[:32] + b"\xff" * 16 + buono[48:])
            with self.assertRaisesRegex(N.NuvolaNonValida, "intestazione"):
                N.esamina(f)


class Allineamento(unittest.TestCase):
    def test_coppie(self):
        vero = {"rotazione": 33.0, "perno": [10.0, 20.0, 0.0], "traslazione": [706_000.0, 4_923_000.0, 12.0]}
        punti = [[1.0, 2.0, 0.0], [9.0, 2.5, 0.1], [4.0, 7.0, 3.0]]
        coppie = [{"nuvola": p, "modello": N.applica(vero, p)} for p in punti]
        for quante in (2, 3):
            r = N.allinea(coppie[:quante])
            self.assertAlmostEqual(r["rotazione"], 33.0, 6)
            self.assertLess(r["errore_mm"], 0.1)
            self.assertLess(math.dist(N.applica(r, [100.0, -50.0, 2.0]), N.applica(vero, [100.0, -50.0, 2.0])), 1e-4)
        # un punto preso male di 30 mm si vede negli scarti
        coppie[2]["modello"][0] += 0.03
        r = N.allinea(coppie)
        self.assertTrue(5 < r["errore_mm"] < 30 and max(r["scarti_mm"]) > 10, r)
        with self.assertRaisesRegex(N.NuvolaNonValida, "uno sopra l'altro"):
            N.allinea([{"nuvola": [0.0, 0.0, 0.0], "modello": [0.0, 0.0, 0.0]}, {"nuvola": [0.0, 0.0, 3.0], "modello": [0.0, 0.0, 3.0]}])
        with self.assertRaises(N.NuvolaNonValida):
            N.allinea(coppie[:1])

    def test_formati_rifiutati(self):
        for nome, parola in (("a.rcp", "ReCap ed esportarlo in E57"), ("a.xyz", "CloudCompare"), ("a.splat", "gaussian"), ("a.dwg", "LAS, LAZ, PLY o E57"), ("a", "senza estensione")):
            self.assertIn(parola, N.rifiuta_formato(nome))
        self.assertIsNone(N.rifiuta_formato("Piano terra.LAZ"))

    def test_svuota_solo_i_rilievi(self):
        with tempfile.TemporaryDirectory() as t:
            for c in ("", "_nuvole", "_nuvole/", "_nuvole/..", "altro/x"):
                with self.assertRaises(A.ErroreArchivio):
                    N.svuota(Path(t), c)


if __name__ == "__main__":
    unittest.main()
