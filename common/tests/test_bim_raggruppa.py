"""Interferenze raggruppate (common/bim/raggruppa.py), gruppi di elementi e segnalazione di gruppo (common/bim/coordinamento.py).
    cd common/tests && python test_bim_raggruppa.py
"""

from __future__ import annotations

import random
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common.bim import coordinamento as C  # noqa: E402
from common.bim import raggruppa as R  # noqa: E402
from common.bim import verifiche as V  # noqa: E402


def esito(n, a, b, punto=(0, 0, 0), mm=-10.0, piani=("Piano terra", "Piano terra"), **k):
    el = lambda g, p: {"modello": 0, "id": 1, "guid": g, "classe": "IfcWall" if g[0] == "M" else "IfcPipeSegment", "nome": g, "piano": p}  # noqa: E731
    x, y, z = punto
    return {"chiave": f"k{n}", "a": el(a, piani[0]), "b": el(b, piani[1]), "tipo": "rigido", "distanza_mm": mm, "punto": [x, y, z],
            "box": [x - 0.1, y - 0.1, z - 0.1, x + 0.1, y + 0.1, z + 0.1], **k}  # fmt: skip


class Raggruppa(unittest.TestCase):
    def test_elemento_comune(self):
        """Un tubo attraversa 12 pareti, un altro 2 (una in comune): due gruppi, ogni interferenza in uno solo."""
        esiti = [esito(i, f"M{i}", "T1", (i, 0, 0), mm=-i) for i in range(12)] + [esito(12, "M0", "T2"), esito(13, "M50", "T2", segnalazione_id="s", stato="accettato")]
        g = R.raggruppa(esiti)
        self.assertEqual([(x["titolo"], x["conteggio"]) for x in g], [("Tratto di tubazione T1", 12), ("Tratto di tubazione T2", 2)])
        self.assertEqual((g[0]["peggiore_mm"], g[0]["elemento"]["guid"], g[1]["segnalazioni"], g[1]["stati"]), (-11, "T1", ["s"], {"nuovo": 1, "accettato": 1}))
        self.assertEqual(g[0]["box"], [-0.1, -0.1, -0.1, 11.1, 0.1, 0.1])
        self.assertEqual(sorted(c for x in g for c in x["chiavi"]), sorted(e["chiave"] for e in esiti))
        mischiati = random.Random(3).sample(esiti, len(esiti))
        self.assertEqual({x["id"]: sorted(x["chiavi"]) for x in R.raggruppa(mischiati)}, {x["id"]: sorted(x["chiavi"]) for x in g})

    def test_vicinanza(self):
        punti = [(0, 0, 0), (0.9, 0, 0), (1.8, 0, 0), (5, 0, 0), (5, 0.99, 0), (20, 0, 0)]
        esiti = [esito(i, f"M{i}", f"T{i}", p) for i, p in enumerate(punti)]
        self.assertEqual([x["conteggio"] for x in R.raggruppa(esiti, "vicinanza", 1.0)], [3, 2, 1])
        self.assertEqual([x["conteggio"] for x in R.raggruppa(esiti, "vicinanza", 0.5)], [1] * 6)
        self.assertEqual([x["conteggio"] for x in R.raggruppa(esiti, "vicinanza", 4)], [5, 1])
        self.assertTrue(R.raggruppa(esiti, "vicinanza", 1.0)[0]["titolo"].startswith("Zona al piano terra, attorno a "))
        senza = {**esito(9, "M9", "T9"), "punto": None, "box": None}
        self.assertEqual(len(R.raggruppa([*esiti, senza], "vicinanza", 1000)), 2)
        for sbagliata in (0, -1, float("nan"), 1e9):
            self.assertRaises(R.CriterioNonValido, R.raggruppa, esiti, "vicinanza", sbagliata)
        self.assertRaises(R.CriterioNonValido, R.raggruppa, esiti, "colore")

    def test_vicinanza_come_il_confronto_di_tutte_le_coppie(self):
        caso = random.Random(11)
        for d in (0.3, 1.0, 2.5):
            punti = [(caso.uniform(0, 12), caso.uniform(0, 12), caso.uniform(0, 3)) for _ in range(400)]
            padre = list(range(400))

            def radice(i, padre=padre):
                while padre[i] != i:
                    i = padre[i]
                return i

            for i, p in enumerate(punti):
                for j, q in enumerate(punti[:i]):
                    if sum((x - y) ** 2 for x, y in zip(p, q, strict=True)) <= d * d:
                        padre[radice(i)] = radice(j)
            attesi = {}
            for i in range(400):
                attesi.setdefault(radice(i), set()).add(f"k{i}")
            avuti = R.raggruppa([esito(i, "M", "T", p) for i, p in enumerate(punti)], "vicinanza", d)
            self.assertEqual({frozenset(x["chiavi"]) for x in avuti}, {frozenset(x) for x in attesi.values()})

    def test_piano(self):
        esiti = [esito(1, "M1", "T1"), esito(2, "M2", "T1", piani=("Piano primo", "Piano terra")), esito(3, "M3", "T1", piani=(None, "Piano terra")), esito(4, "M4", "T4", piani=(None, None))]
        self.assertEqual([(x["titolo"], x["conteggio"], x["piano"]) for x in R.raggruppa(esiti, "piano")],
                         [("Piano terra", 2, "Piano terra"), ("Piano non indicato", 1, None), ("Piano primo / Piano terra", 1, "Piano primo / Piano terra")])  # fmt: skip

    def test_velocita(self):
        """5.000 esiti, anche nel caso peggiore (tutti nello stesso posto, o due folle appena troppo lontane)."""
        caso = random.Random(5)
        sparsi = [esito(i, f"M{caso.randrange(900)}", f"T{caso.randrange(300)}", (caso.uniform(0, 80), caso.uniform(0, 40), caso.uniform(0, 20))) for i in range(5000)]
        folla = [esito(i, "M1", "T1", (caso.uniform(0, 0.4) + (1.41 if i % 2 else 0), caso.uniform(0, 0.4), 0)) for i in range(5000)]
        for esiti in (sparsi, folla):
            for criterio in R.CRITERI:
                inizio = time.perf_counter()
                gruppi = R.raggruppa(esiti, criterio, 1.0)
                durata = time.perf_counter() - inizio
                self.assertEqual(sum(g["conteggio"] for g in gruppi), 5000)
                self.assertLess(durata, 3, criterio)


class Segnalazione(unittest.TestCase):
    def test_gruppo(self):
        esiti = [esito(i, f"M{i}", "T1", (i, 0, 0)) for i in range(12)]
        s = C.segnalazione_gruppo("Tratto di tubazione T1", esiti, "Matrice")
        self.assertEqual((s["titolo"], s["tipo"]), ("12 interferenze: Tratto di tubazione T1", "Interferenza"))
        self.assertIn("12. IfcWall «M11» [M11] – IfcPipeSegment «T1» [T1]: si compenetrano di 10 mm", s["descrizione"])
        c = s["viste"][0]["components"]
        self.assertEqual(len(c["selection"]), 13)
        self.assertEqual([(x["color"], len(x["components"])) for x in c["coloring"]], [("FF3B30", 1), ("34C759", 12)])
        self.assertEqual(c["coloring"][0]["components"][0]["ifc_guid"], "T1")
        # una sola: la segnalazione di sempre
        self.assertEqual(C.segnalazione_gruppo("x", esiti[:1], "V")["titolo"], V.segnalazione(esiti[0], "clash", "V")["titolo"])
        lunga = C.segnalazione_gruppo("Tutto", [esito(i, f"M{i}", f"T{i}") for i in range(3000)], "V")["descrizione"]
        self.assertLess(len(lunga), 20_000)
        self.assertIn("l'elenco completo è negli esiti", lunga)


class Gruppi(unittest.TestCase):
    TESTA = {"piani": [{"id": 1, "nome": "Terra"}]}

    def _elementi(self):
        return [(self.TESTA, e) for e in (
            {"id": 1, "guid": "a", "classe": "IfcWall", "nome": "M", "piano": 1, "pset": {"P": {"REI": "120"}}, "box": [0] * 6},
            {"id": 2, "guid": "b", "classe": "IfcSpace", "nome": "L", "piano": 1, "pset": {"P": {"REI": "120"}}, "box": [0] * 6},
            {"id": 3, "guid": None, "classe": "IfcWall", "nome": "N", "piano": None, "box": None},
            {"id": 4, "guid": "a", "classe": "IfcWall", "nome": "O", "piano": 1, "box": [0] * 6})]  # fmt: skip

    def test_anteprima(self):
        a = C.anteprima([("v", self._elementi())], [{"campo": "pset.P.REI", "op": "=", "valore": "120"}], "tutti")
        self.assertEqual((a["totale"], a["versioni"], a["esempi"][0]["piano"]), (1, {"v": 1}, "Terra"))  # i locali solo se nominati
        self.assertEqual(C.anteprima([("v", self._elementi())], [{"campo": "classe", "op": "=", "valore": "ifcspace"}], "tutti")["totale"], 1)
        a = C.anteprima([("v", self._elementi())], [], "tutti")
        self.assertEqual((a["totale"], a["con_geometria"], a["classi"]), (3, 2, [{"classe": "IfcWall", "conteggio": 3}]))

    def test_selezione(self):
        p = {"gruppi": {"a": {"modelli": [0], "filtri": [{"campo": "nome", "op": "=", "valore": "M"}]}, "b": {"modelli": [0, 1], "filtro": {}}}}
        s, id_di = C.selezione(p, ["x", "y"], None, [set(), {"a"}], elementi=lambda _: self._elementi())
        self.assertEqual((s, id_di), ({"a": [[1], None]}, [{}, {"a": 1}]))
        # senza GUID o con il GUID ripetuto non si può sapere se è cambiato: si riprova
        s, _ = C.selezione(p, ["x", "y"], [None, {"cambiati": {"b"}}], [set(), set()], elementi=lambda _: self._elementi())
        self.assertEqual(s["cambiati"], [None, [1, 2, 3, 4]])
        self.assertIsNone(C.selezione({"gruppi": {"a": {"modelli": [0]}}}, ["x"], None, [set()])[0])

    def test_parametri(self):
        g = {"modelli": ["v1"], "filtri": [{"campo": "classe", "op": "=", "valore": "IfcWall"}], "modo": "uno", "titolo": "Muri"}
        p = V.parametri_clash({"gruppi": {"a": g, "b": {"modelli": [1]}}, "cambiate_da": {"v2": "v0"}}, ["v1", "v2"])
        self.assertEqual((p["gruppi"]["a"]["modo"], p["gruppi"]["a"]["titolo"], p["cambiate_da"]), ("uno", "Muri", {"v2": "v0"}))
        servizio = C.parametri_servizio(p)
        self.assertEqual(servizio["gruppi"]["a"], {"modelli": [0], "filtro": {}})
        self.assertNotIn("cambiate_da", servizio)
        for storto in ({"cambiate_da": {"altra": "v0"}}, {"cambiate_da": {"v1": "v1"}}, {"gruppi": {"a": {"filtri": [{"campo": "boh"}]}}}):
            self.assertRaises(ValueError, V.parametri_clash, storto, ["v1", "v2"])


if __name__ == "__main__":
    unittest.main()
