"""Energia: geometria degli impianti sulla mappa (common/energia/geometria.py): area, controlli e avvisi.
    python -m unittest common.tests.test_energia_mappa
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import unittest
from pathlib import Path

from common.energia import geometria as GE

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src"
CASI = FRONTEND / "test" / "dati" / "fv_posa.json"  # gli stessi di energia_mappa_test.dart

LON, LAT = 12.0, 42.0  # punto di prova
SEDE = (LON, LAT)


def rettangolo(x: float, y: float, largo: float, alto: float) -> list[list[float]]:
    """Anello di un rettangolo in metri dal punto di prova."""
    kx, ky = GE.metri_per_grado(LAT)
    return [[LON + a / kx, LAT + b / ky] for a, b in ((x, y), (x + largo, y), (x + largo, y + alto), (x, y + alto))]


def superfici(*anelli, **altro) -> dict:
    return {"tipo": "superfici", "superfici": [{"anello": a, "quota_m": 8, **altro} for a in anelli]}


class Geometria(unittest.TestCase):
    def _fv(self, dati, tipologia="tetto", sede=SEDE):
        return GE.valida(dati, tipo="Fotovoltaico", tipologia=tipologia, sede=sede)

    def _rifiuta(self, testo, *a, **k):
        with self.assertRaises(GE.GeometriaNonValida) as e:
            self._fv(*a, **k)
        self.assertIn(testo, str(e.exception))

    def test_metri_per_grado(self):
        # valori dell'ellissoide WGS84 a 45° (111.132 km e 78.847 km per grado)
        kx, ky = GE.metri_per_grado(45)
        self.assertAlmostEqual(ky, 111132, delta=2)
        self.assertAlmostEqual(kx, 78847, delta=2)

    def test_area_e_pulizia(self):
        g, avvisi = self._fv(superfici(rettangolo(0, 0, 40, 25)))
        self.assertEqual((g["area_m2"], avvisi), (1000.0, []))
        s = g["superfici"][0]
        self.assertEqual((s["quota_m"], s["altezza_m"], s["inclinazione"], s["azimut"]), (8.0, 0.3, None, None))
        # anello chiuso e vertice ripetuto (doppio clic): stessa area, 4 vertici; area_m2 del client ignorata
        r = rettangolo(0, 0, 40, 25)
        g2, _ = self._fv({**superfici([*r, r[3], r[0]], inclinazione="15", azimut=180), "area_m2": 9})
        self.assertEqual((g2["area_m2"], len(g2["superfici"][0]["anello"]), g2["superfici"][0]["inclinazione"]), (1000.0, 4, 15.0))
        # concavo (a L): 100 + 50
        kx, ky = GE.metri_per_grado(LAT)
        elle = [[LON + a / kx, LAT + b / ky] for a, b in ((0, 0), (10, 0), (10, 10), (5, 10), (5, 20), (0, 20))]
        self.assertEqual(self._fv(superfici(elle))[0]["area_m2"], 150.0)

    def test_tipologie(self):
        r = rettangolo(0, 0, 10, 10)
        self._rifiuta("quota del tetto", {"tipo": "superfici", "superfici": [{"anello": r}]})
        g, _ = self._fv(superfici(r), "terra")
        self.assertEqual((g["superfici"][0]["quota_m"], g["superfici"][0]["altezza_m"]), (0.0, 0.8))
        g, _ = self._fv(superfici(r, altezza_m=4.5), "pensilina")
        self.assertEqual((g["superfici"][0]["quota_m"], g["superfici"][0]["altezza_m"]), (0.0, 4.5))
        for fuori in (2.4, 5.1):
            self._rifiuta("ammesso da 2,5 a 5", superfici(r, altezza_m=fuori), "pensilina")

    def test_posa(self):
        r = rettangolo(0, 0, 40, 25)
        s = self._fv(superfici(r))[0]["superfici"][0]
        self.assertEqual((s["posa"], s["area_m2"], s["area_moduli_m2"]), ("piano", 1000.0, 1000.0))
        # tetto piano con un'inclinazione: file; a terra file a 30° verso sud; pensilina piano unico
        s = self._fv(superfici(r, posa="piano", inclinazione=10))[0]["superfici"][0]
        self.assertEqual((s["posa"], s["azimut"], s["area_moduli_m2"]), ("file", 180.0, 736.0))
        g = self._fv(superfici(r), "terra")[0]
        self.assertEqual([g["superfici"][0][k] for k in ("posa", "inclinazione", "azimut")], ["file", 30.0, 180.0])
        self.assertEqual((g["area_m2"], g["area_moduli_m2"]), (1000.0, 552.0))  # 6 file di 2,3 m
        s = self._fv(superfici(r, inclinazione=10), "pensilina")[0]["superfici"][0]
        self.assertEqual((s["posa"], s["azimut"], s["area_moduli_m2"]), ("piano", 180.0, 1015.5))
        # due pose nello stesso impianto: totali
        g, avvisi = self._fv({"tipo": "superfici", "superfici": [
            {"anello": r, "quota_m": 8, "posa": "aderente", "inclinazione": 60, "azimut": 90},
            {"anello": rettangolo(50, 0, 10, 10), "quota_m": 8, "posa": "aderente"}]})  # fmt: skip
        self.assertEqual((g["area_m2"], g["area_moduli_m2"], g["superfici"][1]["altezza_m"]), (1100.0, 2100.0, 0.15))
        self.assertIn("Superficie 2: inclinazione della falda", avvisi[0])
        self.assertEqual(GE.stima_kw(g, "Fotovoltaico", "tetto"), 420.0)
        self.assertIsNone(GE.stima_kw(g, "Solare termico", None))
        self.assertIsNone(GE.stima_kw({"tipo": "punto"}, "Cogenerazione", None))
        self._rifiuta("posa non valida", superfici(r, posa="aderente"), "terra")
        self._rifiuta("posa non valida", superfici(r, posa="appesa"))
        self._rifiuta("inclinazione: ammesso da 0 a 20", superfici(r, inclinazione=25), "pensilina")
        self._rifiuta("inclinazione: ammesso da 0 a 60", superfici(r, inclinazione=70), "terra")

    def test_passo_senza_ombra(self):
        # a mezzogiorno del solstizio il sole è alto 90 - 44 - 23,44 = 22,56°: l'ombra del bordo alto arriva alla fila dopo
        profonda, passo = GE.passo_file(30, 180, 44)
        self.assertAlmostEqual(profonda, 2.3 * math.cos(math.radians(30)))
        self.assertAlmostEqual((passo - profonda) * math.tan(math.radians(22.56)), 1.15, places=6)
        self.assertAlmostEqual(GE.passo_file(0, 180, 44)[1], 2.8)  # orizzontali: solo il passaggio
        self.assertLess(GE.passo_file(30, 120, 44)[1], passo)

    def test_casi_comuni(self):
        for c in json.loads(CASI.read_text("utf-8")):
            s = c["superficie"]
            posa = GE.posa_di(s, c["tipologia"])
            self.assertEqual(posa, c["posa"], c["nome"])
            self.assertAlmostEqual(GE.area(s["anello"]), c["area_m2"], places=2)
            self.assertAlmostEqual(GE.area_moduli(s["anello"], posa, s["inclinazione"], s["azimut"]), c["area_moduli_m2"], places=2)
            self.assertEqual(GE.stima_kw({"tipo": "superfici", "superfici": [s]}, "Fotovoltaico", c["tipologia"]), c["stima_kw"])

    @unittest.skipUnless(shutil.which("node"), "serve node")
    def test_casi_comuni_nella_mappa(self):
        """aura_fv.js: stessi numeri, e la geometria disegnata ha la stessa area (triangoli della faccia superiore)."""
        programma = """
          const F = require(process.argv[1]), casi = require(process.argv[2]);
          const kg = (lat) => { const f = lat * Math.PI / 180; return [111412.84 * Math.cos(f) - 93.5 * Math.cos(3 * f) + 0.118 * Math.cos(5 * f),
            111132.92 - 559.82 * Math.cos(2 * f) + 1.175 * Math.cos(4 * f) - 0.0023 * Math.cos(6 * f)]; };
          console.log(JSON.stringify(casi.map((c) => {
            const s = c.superficie, o = s.anello[0], [kx, ky] = kg(o[1]), p = s.anello.map((v) => [(v[0] - o[0]) * kx, (v[1] - o[1]) * ky]);
            const posa = F.posaDi(s, c.tipologia), C = F.costruttore((q) => q), opz = { inclinazione: s.inclinazione, azimut: s.azimut, base: 5, alto: 0.3, colore: [0, 0, 1], lat: o[1] };
            if (posa === "file") F.file(C, p, opz); else F.pianoUnico(C, p, opz);
            let area = 0, basso = 1e9; const V = C.V, N = F.CAMPI;
            for (let i = 0; i < V.length; i += 3 * N) { if (V[i + N - 1] !== 1) continue;
              const [a, b, d] = [0, 1, 2].map((k) => V.slice(i + k * N, i + k * N + 3)), u = b.map((x, k) => x - a[k]), w = d.map((x, k) => x - a[k]);
              area += Math.hypot(u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]) / 2; basso = Math.min(basso, a[2], b[2], d[2]); }
            return { posa, pianta: F.area(p), moduli: F.areaModuli(p, posa, s.inclinazione, s.azimut, o[1]), kw: F.stima(p, posa, s.inclinazione, s.azimut, o[1]), disegnata: area, basso };
          })));"""
        esito = subprocess.run(["node", "-e", programma, str(FRONTEND / "web" / "mappa3d" / "aura_fv.js"), str(CASI)],
                               capture_output=True, text=True, check=True)  # fmt: skip
        for c, r in zip(json.loads(CASI.read_text("utf-8")), json.loads(esito.stdout), strict=True):
            self.assertEqual(r["posa"], c["posa"], c["nome"])
            self.assertAlmostEqual(r["pianta"], c["area_m2"], places=2, msg=c["nome"])
            self.assertAlmostEqual(r["moduli"], c["area_moduli_m2"], places=2, msg=c["nome"])
            self.assertAlmostEqual(r["kw"], c["stima_kw"], delta=0.051, msg=c["nome"])
            self.assertAlmostEqual(r["disegnata"], c["area_moduli_m2"], delta=0.02 + c["area_moduli_m2"] * 1e-4, msg=c["nome"])
            self.assertGreaterEqual(r["basso"], 5.3 - 1e-6, c["nome"])

    @unittest.skipUnless(shutil.which("node"), "serve node")
    def test_aderente_sulle_falde(self):
        """aura_fv.js: il disegno a cavallo del colmo si divide esattamente fra le due falde, staccato di 15 cm."""
        programma = """
          const F = require(process.argv[1]), tan = Math.tan(22 * Math.PI / 180), C = F.costruttore((q) => q);
          const falde = [{ pts: [[0, 0], [20, 0], [20, 5], [0, 5]], z: (p) => 6 + p[1] * tan }, { pts: [[0, 5], [20, 5], [20, 10], [0, 10]], z: (p) => 6 + (10 - p[1]) * tan }];
          const elle = [[2, 1], [18, 1], [18, 8], [10, 8], [10, 6], [2, 6]], parti = F.sulleFalde(elle, falde);
          const bordi = F.aderenti(C, elle, parti, { alto: 0.15, colore: [0, 0, 1] });
          let area = 0, stacco = []; const N = F.CAMPI, tetto = (p) => 6 + Math.min(p[1], 10 - p[1]) * tan;
          for (let i = 0; i < C.V.length; i += N) stacco.push(C.V[i + 2] - tetto([C.V[i], C.V[i + 1]]));
          console.log(JSON.stringify({ aree: parti.map((x) => x.area), pendenze: parti.map((x) => F.pendenza(x.falda)), min: Math.min(...stacco), max: Math.max(...stacco), bordi: bordi.length,
            fuori: F.sulleFalde([[30, 0], [40, 0], [40, 5]], falde).length }));"""
        esito = subprocess.run(["node", "-e", programma, str(FRONTEND / "web" / "mappa3d" / "aura_fv.js")],
                               capture_output=True, text=True, check=True)  # fmt: skip
        r = json.loads(esito.stdout)
        self.assertAlmostEqual(r["aree"][0], 64, places=6)
        self.assertAlmostEqual(r["aree"][1], 16 + 16, places=6)
        self.assertEqual(r["pendenze"], [{"inclinazione": 22, "azimut": 180}, {"inclinazione": 22, "azimut": 0}])
        self.assertAlmostEqual(r["max"], 0.15, places=6)
        self.assertAlmostEqual(r["min"], 0.10, places=6)  # faccia sotto dei moduli, spessi 5 cm
        self.assertEqual((r["bordi"], r["fuori"]), (8, 0))

    def test_poligoni_non_validi(self):
        r = rettangolo(0, 0, 10, 10)
        self._rifiuta("si incrociano", superfici([r[0], r[2], r[1], r[3]]))
        self._rifiuta("si incrociano", superfici([r[0], r[1], r[0], r[2]]))
        self._rifiuta("almeno 3 vertici", superfici([r[0], r[1], r[0]]))
        self._rifiuta("inferiore a 1", superfici(rettangolo(0, 0, 0.5, 0.5)))
        self._rifiuta("almeno una superficie", superfici())
        self._rifiuta("Al più 20", superfici(*[rettangolo(12 * i, 0, 10, 10) for i in range(21)]))
        cerchio = [rettangolo(30 * math.cos(i / 32), 30 * math.sin(i / 32), 1, 1)[0] for i in range(201)]
        self._rifiuta("200 vertici", superfici(cerchio))
        self.assertGreater(self._fv(superfici(cerchio[:200]))[0]["area_m2"], 2700)
        for male in (None, [], {"tipo": "superfici"}, superfici("x"), superfici([[1], [2], [3]]), superfici([["a", 1]] * 4)):
            with self.assertRaises(GE.GeometriaNonValida):
                self._fv(male)
        self._rifiuta("Coordinate", superfici([[float("nan"), LAT], r[1], r[2]]))

    def test_posizione(self):
        self._rifiuta("fuori dall'Italia", superfici([[2.3, 48.8], [2.31, 48.8], [2.31, 48.81]]))
        self._rifiuta("più di 2 km", superfici(rettangolo(2100, 0, 10, 10)))
        self.assertEqual(self._fv(superfici(rettangolo(1900, 0, 10, 10)))[0]["area_m2"], 100.0)
        _, avvisi = self._fv(superfici(rettangolo(9000, 0, 10, 10)), sede=None)
        self.assertIn("non ha coordinate", avvisi[0])

    def test_sovrapposte(self):
        a = rettangolo(0, 0, 10, 10)
        self.assertEqual(self._fv(superfici(a, rettangolo(10, 0, 10, 10)))[1], [])  # affiancate
        for b in (rettangolo(5, 5, 10, 10), rettangolo(2, 2, 3, 3), a):
            g, avvisi = self._fv(superfici(a, b))
            self.assertIn("1 e 2", avvisi[0], b)
            self.assertGreater(g["area_m2"], 100)

    def test_punto(self):
        def v(**d):
            return GE.valida({"tipo": "punto", "lon": LON, "lat": LAT, **d}, tipo="Cogenerazione", sede=SEDE)[0]

        self.assertEqual(v(), {"tipo": "punto", "lon": LON, "lat": LAT, "livello": "terra", "quota_m": 0.0})
        self.assertEqual(v(livello="copertura", quota_m="12.5")["quota_m"], 12.5)
        self.assertIsNone(v(livello="interrato")["quota_m"])
        self.assertEqual(v(livello="interrato", quota_m=-4)["quota_m"], -4.0)
        for male in ({"livello": "copertura"}, {"livello": "soffitta"}, {"livello": "interrato", "quota_m": 3}, {"lat": "x"}):
            with self.assertRaises(GE.GeometriaNonValida):
                v(**male)
        # la forma dipende dal tipo di impianto
        with self.assertRaises(GE.GeometriaNonValida):
            GE.valida(superfici(rettangolo(0, 0, 9, 9)), tipo="Cogenerazione", sede=SEDE)
        with self.assertRaises(GE.GeometriaNonValida):
            GE.valida({"tipo": "punto", "lon": LON, "lat": LAT}, tipo="Fotovoltaico", sede=SEDE)

    def test_leggi(self):
        self.assertEqual(GE.leggi('{"tipo": "punto"}'), {"tipo": "punto"})
        for v in (None, "", "x", "null", [], {"tipo": "altro"}):
            self.assertIsNone(GE.leggi(v))


if __name__ == "__main__":
    unittest.main()
