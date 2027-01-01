"""Simulazione 4D e 5D: stati alle date, curva, attività ritrovate in un cronoprogramma nuovo, elementi, proposta dal computo.

    python -m unittest common.tests.test_bim_simulazione
"""

from __future__ import annotations

import json
import random
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from common.bim import simulazione as S
from common.bim.esplora import RicercaNonValida
from common.contabilita.numeri import cent
from common.esecuzione import cronoprogramma_economia as E
from common.esecuzione.cronoprogramma import Attivita

CASI = json.loads((Path(__file__).resolve().parents[2] / "bim" / "tests" / "dati" / "simulazione_casi.json").read_text("utf-8"))
D = date.fromisoformat


def g(t):
    return D(t) if t else None


def att(id_, codice, nome, inizio=None, fine=None, importo=None, **altro):
    return Attivita(id_, codice, nome, g(inizio), g(fine), Decimal(importo) if importo else None, **altro)


def el(n, classe="IFCWALL", **altro):
    return {"id": n, "guid": f"g{n}", "classe": classe, "nome": f"E{n}", "tipo": None, "piano": 1, "materiali": [], "pset": {}, "quantita": {}, "box": [0, 0, 0, 1, 1, 1], **altro}


def indice(*elementi, spaziale=None):
    t = {"piani": [{"id": 1, "guid": "p1", "nome": "Terra"}], "spaziale": spaziale or {}}
    return [(t, e) for e in elementi]


class Stati(unittest.TestCase):
    def test_casi_comuni_con_il_visualizzatore(self):
        for c in CASI["stati"]:
            a = [(t, g(i), g(f)) for t, i, f in c["attivita"]]
            for giorno, atteso in c["casi"].items():
                self.assertEqual(S.stato(a, D(giorno)), atteso, f"{c['nome']} al {giorno}")
                self.assertEqual(S.stato(reversed(a), D(giorno)), atteso, f"{c['nome']} al {giorno}, ordine inverso")

    def test_confronti(self):
        for c in CASI["confronti"]:
            a = att("a", "1", "A", c["inizio"], c["fine"], avanzamento=Decimal(c["avanzamento"]))
            for giorno, (previsto, esito) in c["casi"].items():
                self.assertEqual(S.previsto(a, D(giorno)), Decimal(previsto) if previsto else None)
                self.assertEqual(S.confronto(a, D(giorno), D(c["oggi"])), esito, giorno)

    def test_nomi_di_ogni_stato(self):
        self.assertEqual({s for c in CASI["stati"] for s in c["casi"].values()}, set(S.STATI))


class Curva(unittest.TestCase):
    def test_uguale_alla_curva_del_cronoprogramma(self):
        sorte = random.Random(24)
        for _ in range(25):
            tutte = []
            for n in range(sorte.randint(1, 12)):
                i = date(2027, 1, 1) + timedelta(sorte.randint(0, 200))
                tutte.append(Attivita(str(n), str(n), "x", i, i + timedelta(sorte.randint(0, 90)), Decimal(sorte.randint(1, 10**8)) / 100))
            dal, valori = S.previsto_per_giorno(tutte)
            buone = E.con_importo(tutte)
            for n, v in enumerate(valori):
                self.assertEqual(v, cent(E.maturato(buone, dal + timedelta(n))))
            for p in E.curva(tutte):  # gli stessi punti che si vedono nel cronoprogramma
                self.assertEqual(valori[(p["data"] - dal).days], p["importo"])
            self.assertEqual((valori[0], valori[-1]), (0, sum(a.importo for a in buone)))

    def test_gruppi_e_senza_importo(self):
        gruppo = att("g", "1", "G", "2027-01-01", "2027-01-10", "100", gruppo=True)
        self.assertIsNone(S.previsto_per_giorno([gruppo, att("a", "2", "A", "2027-01-01", "2027-01-02"), att("b", "3", "B", importo="5")]))
        self.assertEqual(S.previsto_per_giorno([gruppo, att("a", "2", "A", "2027-01-01", "2027-01-02", "100")])[1], [Decimal(0), Decimal(50), Decimal(100)])
        self.assertIsNone(S.previsto_per_giorno([att("a", "2", "A", "1990-01-01", "2090-01-02", "100")]))

    def test_sal(self):
        punti = [{"data": D("2027-02-01"), "importo": 1}, {"data": D("2027-03-01"), "importo": 2}]
        self.assertIsNone(S.alla_data(punti, D("2027-01-31")))
        self.assertEqual([S.alla_data(punti, D(x))["importo"] for x in ("2027-02-01", "2027-02-28", "2027-03-01", "2028-01-01")], [1, 1, 2, 2])


class Ritrova(unittest.TestCase):
    def test_versione_nuova(self):
        prima = [S.Legame("l1", "v1-1", "1", "Scavi"), S.Legame("l2", "v1-2", "2", "Getti"), S.Legame("l3", "v1-3", "3", "Muri"), S.Legame("l4", "v1-4", "4", "Tetto"),
                 S.Legame("l5", "v1-5", "5", "Impianti"), S.Legame("l6", "v1-6", "6", "Finiture")]  # fmt: skip
        dopo = [att("a", "1", "Scavi"), att("b", "3", "getti "), att("c", "7", "Altro"), att("d", "4", "Copertura"), att("e", "5", "Impianti", gruppo=True)]
        r = {x.legame.id: x for x in S.ritrova(prima, dopo)}
        self.assertEqual({k: (x.attivita.id if x.attivita else None, x.come) for k, x in r.items()},
                         {"l1": ("a", "uguale"), "l2": ("b", "nome"), "l3": (None, ""), "l4": ("d", "codice"), "l5": (None, ""), "l6": (None, "")})  # fmt: skip
        self.assertIn("controlla", r["l4"].motivo)
        self.assertIn("era 2, ora è 3", r["l2"].motivo)
        self.assertIn("gruppo", r["l5"].motivo)
        self.assertIn("Non è più", r["l6"].motivo)

    def test_id_prima_di_tutto(self):
        r = S.ritrova([S.Legame("l", "x", "1", "Vecchio nome")], [att("x", "9", "Nome nuovo"), att("y", "1", "Vecchio nome")])
        self.assertEqual((r[0].attivita.id, r[0].come, r[0].motivo), ("x", "id", ""))

    def test_nomi_e_codici_ripetuti_non_si_indovinano(self):
        r = S.ritrova([S.Legame("l", "x", "8", "Muri")], [att("a", "1", "Muri"), att("b", "2", "Muri")])
        self.assertIsNone(r[0].attivita)
        r = S.ritrova([S.Legame("l", "x", "1", "Muri"), S.Legame("m", "y", "1", "Muri")], [att("a", "1", "Muri")])
        self.assertEqual([x.attivita and x.attivita.id for x in r], ["a", None])
        self.assertEqual(S.ritrova([S.Legame("l", "x", "1", "Muri")], [])[0].attivita, None)


class Elementi(unittest.TestCase):
    MURI = [{"campo": "classe", "op": "=", "valore": "IFCWALL"}]

    def test_regola_mano_e_persi(self):
        i = indice(el(1), el(2, "IFCSLAB"), el(3), {**el(4), "guid": None})
        r = S.leggi_elementi({"a": S.Scelta(self.MURI, "tutti", ["g2", "g3", "vecchio"]), "b": S.Scelta(None, "tutti", ["g1"]),
                              "c": S.Scelta([{"campo": "boh", "op": "=", "valore": "1"}], "tutti", ["g1"])}, i)  # fmt: skip
        self.assertEqual((r["a"].da_regola, r["a"].a_mano, r["a"].persi, r["a"].tutti), (["g1", "g3"], ["g2", "g3"], ["vecchio"], ["g1", "g3", "g2"]))
        self.assertEqual((r["b"].tutti, r["b"].errore), (["g1"], None))
        self.assertIn("boh", r["c"].errore)
        self.assertEqual(r["c"].tutti, ["g1"])

    def test_regola_vuota(self):
        with self.assertRaises(RicercaNonValida):
            S.controlla_regola([], "tutti")

    def test_insiemi_locali_e_conteggi(self):
        albero = {"id": 100, "classe": "IFCPROJECT", "figli": [{"id": 101, "classe": "IFCBUILDINGSTOREY", "figli": [
            {"id": 1, "classe": "IFCSTAIR", "figli": [{"id": 5, "classe": "IFCELEMENTASSEMBLY", "figli": [], "elementi": [6]}], "elementi": [2, 3]}], "elementi": [4, 7, 8]}], "elementi": []}
        i = indice(el(1, "IFCSTAIR", box=None), el(2, "IFCSTAIRFLIGHT"), el(3, "IFCRAILING"), el(4), el(5, "IFCELEMENTASSEMBLY", box=None), el(6, "IFCPLATE"), el(7, "IFCSPACE"),
                   el(8, "IFCSPACE"), spaziale=albero)  # fmt: skip
        r = {e["guid"]: e["attivita"] for e in S.elementi_per_attivita({"a": ["g1", "g8"], "b": ["g3"]}, i)}
        self.assertEqual(r, {"g2": ["a"], "g3": ["a", "b"], "g4": [], "g6": ["a"], "g8": ["a"]})
        self.assertEqual(S.elementi_per_attivita({}, []), [])

    def test_nomi(self):
        self.assertEqual(S.nomi(["g1", "x"], indice(el(1), el(2))), {"g1": "IfcWall E1"})


class Computo(unittest.TestCase):
    def dati(self):
        def riga(*guid, **altro):
            o = {"tipo": "ifc", "versione": "v1", "guid": guid[0]}
            return {"origine": o | ({"elementi": {x: "1" for x in guid}} if len(guid) > 1 else {}), **altro}

        return {"voci": [{"categoria": "Edili > Muri", "capitolo": "C1", "misure": [riga("g1"), riga("g2", "g3"), riga("g9", detrazione=True), {"descrizione": "a mano"}]},
                         {"categoria": "Impianti", "capitolo": "C1", "misure": [riga("g4"), riga("g1")]}, {"categoria": "", "misure": [riga("g5")]},
                         {"categoria": "Solo a mano", "misure": [{"lunghezza": "2"}]}]}  # fmt: skip

    def test_per_nome(self):
        a = [att("E", "1", "Edili", gruppo=True), att("m", "2", "muri", padre_id="E"), att("I", "3", "Impianti", gruppo=True), att("i", "4", "Impianti", padre_id="I"),
             att("m2", "5", "Muri")]  # fmt: skip
        r = {p.gruppo: p for p in S.proponi(self.dati(), S.CATEGORIE, a)}
        self.assertEqual({k: (p.attivita and p.attivita.id, p.guid["v1"]) for k, p in r.items()},
                         {"Edili > Muri": ("m", ["g1", "g2", "g3"]), "Impianti": ("i", ["g4", "g1"]), "Senza categoria": (None, ["g5"])})  # fmt: skip
        self.assertEqual(r["Edili > Muri"].detrazioni, 1)
        self.assertIn("Nessuna", r["Senza categoria"].motivo)
        uno = S.proponi(self.dati(), S.CAPITOLI, [att("x", "1", "C1"), att("y", "2", "c1")])[0]
        self.assertEqual((uno.gruppo, uno.attivita), ("C1", None))
        self.assertIn("2 attività", uno.motivo)


if __name__ == "__main__":
    unittest.main()
