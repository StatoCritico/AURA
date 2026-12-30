"""Lenti BIM: controllo di una lente, legenda nel viewpoint, e i filtri del visualizzatore uguali a quelli di Esplora.
    cd common/tests && python test_bim_lenti.py
I casi di bim/tests/dati/filtri_casi.json li provano questo test (common/bim/esplora.py) e bim/tests/filtri.test.js
(bim/src/web/dati/filtri.ts); con Node 22 si confrontano i due anche su casi a sorte. Dopo aver cambiato i casi:
    python test_bim_lenti.py --riscrivi      (gli attesi si rileggono a mano prima di consegnarli)
"""

from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

from common.bim import bcf as BCF
from common.bim import esplora as E
from common.bim import lenti as L

CASI = RADICE / "bim/tests/dati/filtri_casi.json"


def trova(d: dict, caso: dict) -> list | None:
    """Gli id trovati da Esplora, None se la ricerca non è valida."""
    try:
        prova = E.filtro(caso["filtri"], caso.get("modo", "tutti"))
    except E.RicercaNonValida:
        return None
    piani = E._piani(d)
    return [e["id"] for e in d["elementi"] if prova(e, piani)]


def _node() -> str | None:
    node = shutil.which("node")
    if not node:
        return None
    v = subprocess.run([node, "--version"], capture_output=True, text=True, check=False).stdout.strip().lstrip("v").split(".")
    return node if (int(v[0]), int(v[1])) >= (22, 15) else None


def lente(**k) -> dict:
    return {"formato": 1, "regole": [{"nome": "Muri", "filtri": [{"campo": "classe", "op": "=", "valore": "IfcWall"}], "modo": "tutti",
                                      "colore": "#FF0000", "opacita": 1}], "altri": {"colore": None, "opacita": 0.1}, **k}  # fmt: skip


class Filtri(unittest.TestCase):
    def test_casi_scritti(self):
        d = json.loads(CASI.read_text(encoding="utf-8"))
        for c in d["casi"]:
            with self.subTest(c["filtri"]):
                self.assertEqual(trova(d, c), c["attesi"])

    @unittest.skipUnless(_node(), "serve Node 22.15 o successivo")
    def test_a_sorte_uguali_al_visualizzatore(self):
        s = random.Random(20261225)
        strani = ["", " ", "REI 60", "rei 60 ", "REI 120", "Straße", "STRASSE", "µm", "ΜM", "ΣΑΣ", "σας", "İ", "ı", "I", "à", "À", "ﬁ", "fi", "vero", "Falso",
                  "si", "Sì", ".T.", "TRUE", "no", "1", "1,0", "1.0", " 1 ", "+1", "1e3", "1000", ",5", "0,5", ".", "1,2,3", "1.", "-0", "0", "0,00001", "\u00a0x\u00a0",
                  "x", "\ufeffx", "a.b", "NEW", "new", "infinity", "nan", "null", "None", "[1, 2]", "{\"a\": 1}"]  # fmt: skip
        numeri = [0, 1, -1, 1.5, 0.5, 1000, 0.00001, 1e-7, 123456789, 1e21, 0.1, 0.30000000000000004, 0.3, 1 + 1e-10, 1 + 1e-8]
        qualsiasi = lambda: s.choice([s.choice(strani), s.choice(numeri), True, False, None])
        annidato = lambda: s.choice([qualsiasi(), qualsiasi(), [qualsiasi() for _ in range(s.randint(0, 3))], {"min": s.choice(numeri), "a": qualsiasi()}])
        elementi = [{"id": i, "guid": f"g{i}", "classe": s.choice(["IfcWall", "IFCWALL", "IfcDoor", None]), "nome": s.choice(strani), "tipo": s.choice([None, *strani]),
                     "codice": annidato(), "piano": s.choice([10, 20, 30, "p2", "Terra", None, {"nome": "Terra"}, {"guid": "p2"}, [10]]),
                     "materiali": s.choice([None, [], "Legno", ["Legno", "Calcestruzzo"], [{"nome": "Legno"}, None, ""]]),
                     "pset": {"P": {"x": annidato(), "y.z": annidato()}, "P.q": {"x": annidato(), "constructor": annidato()}, "vuoto": None, "Pset_WallCommon": {"Status": s.choice([["NEW"], "EXISTING", None])}},
                     "quantita": s.choice([None, {"Area": annidato(), "Qto": {"Lato": annidato(), "Area": 3}}, {"Lato": annidato()}])} for i in range(400)]  # fmt: skip
        for e in elementi:
            for k in s.sample(["tipo", "codice", "piano", "materiali", "pset", "quantita"], s.randint(0, 2)):
                del e[k]
        campi = ["classe", "nome", "tipo", "codice", "guid", "id", "piano", "materiale", "pset.P.x", "pset.P.y.z", "pset.P.q.x", "pset.*.x", "pset.*.Status", "pset.*.constructor",
                 "pset.P.toString", "quantita.Area", "quantita.Lato", "quantita.Qto.Lato", "quantita.valueOf", " nome ", "boh", "", "pset.x", "pset.a.", "quantita.", "disciplina"]  # fmt: skip
        uno = lambda: {"campo": s.choice(campi), "op": s.choice([*E.OPERATORI, *E.OPERATORI, "~"]), "valore": s.choice([qualsiasi(), s.choice(strani), s.choice(strani), "Terra", "Primo", "Legno", "legno", "IFCDOOR", 7])}
        casi = [{"filtri": [uno() for _ in range(s.choice([0, 1, 1, 1, 1, 2, 3]))], "modo": s.choice(["tutti", "uno"])} for _ in range(6000)]
        # l'indice lo scrive Node: passando da lui i numeri hanno la forma che hanno davvero (3.0 diventa 3)
        d = {"piani": [{"id": 10, "guid": "p1", "nome": "Terra"}, {"id": 20, "guid": "p2", "nome": "Primo"}, {"id": 30, "guid": "p3", "nome": ""}], "elementi": elementi, "casi": casi}
        giro = subprocess.run([_node(), "-e", "process.stdout.write(JSON.stringify(JSON.parse(require('fs').readFileSync(0,'utf8'))))"], input=json.dumps(d), capture_output=True, text=True, check=True)
        d = json.loads(giro.stdout)
        r = subprocess.run([_node(), str(RADICE / "bim/tests/filtri_da_fuori.js")], input=json.dumps(d), capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        suoi = json.loads(r.stdout)
        nostri = [trova(d, c) for c in d["casi"]]
        diversi = [(c, a and a[:5], b and b[:5]) for c, a, b in zip(d["casi"], nostri, suoi, strict=True) if a != b]
        self.assertEqual(diversi[:3], [], f"{len(diversi)} casi diversi su {len(casi)}")
        self.assertGreater(sum(1 for x in nostri if x), 1500)  # le prove trovano davvero qualcosa
        self.assertGreater(sum(1 for x in nostri if x is None), 300)


class Lente(unittest.TestCase):
    def test_in_ordine(self):
        x = L.controlla(lente(altro=1))
        self.assertEqual((x["regole"][0]["colore"], x["altri"]), ("#ff0000", {"colore": None, "opacita": 0.1}))
        self.assertNotIn("altro", x)
        r = {"filtri": [{"campo": " verifica.ids ", "op": "esiste", "valore": "x"}, {"campo": "disciplina", "op": "=", "valore": "idrico"}], "colore": "#000000", "spenta": True}
        x = L.controlla({"formato": 1, "regole": [r]})
        self.assertEqual(x["regole"][0], {"nome": "Regola 1", "filtri": [{"campo": "verifica.ids", "op": "esiste"}, {"campo": "disciplina", "op": "=", "valore": "idrico"}],
                                          "modo": "tutti", "colore": "#000000", "opacita": 1, "spenta": True})  # fmt: skip
        self.assertEqual(x["altri"], {"colore": None, "opacita": 1})
        self.assertEqual(L.controlla(x), x)

    def test_rifiuti(self):
        r = lente()["regole"][0]
        for cattiva, parola in (
            (None, "Non è una lente"), ({**lente(), "formato": 2}, "più nuova"), (lente(regole=[]), "da 1 a 60"), (lente(regole=[r] * 61), "da 1 a 60"),
            (lente(regole=[{**r, "colore": "rosso"}]), "Muri: il colore"), (lente(regole=[{**r, "colore": "#ff0000\n"}]), "colore"), (lente(regole=[{**r, "opacita": 2}]), "opacità"),
            (lente(regole=[{**r, "opacita": True}]), "opacità"), (lente(regole=[{**r, "modo": "boh"}]), "tutti"), (lente(regole=[{**r, "filtri": None}]), "filtri"),
            (lente(regole=[{**r, "filtri": [{"campo": "boh", "op": "esiste"}]}]), "Campo sconosciuto"), (lente(regole=[{**r, "filtri": ["x"]}]), "filtri"),
            (lente(regole=[{**r, "filtri": [{"campo": "disciplina", "op": ">", "valore": "x"}]}]), "disciplina >: serve un numero"),
            (lente(regole=[{**r, "filtri": [{"campo": "nome", "op": "=", "valore": ""}]}]), "Manca il valore"),
            (lente(regole=[{**r, "filtri": [{"campo": "nome", "op": "=", "valore": "x" * 1001}]}]), "troppo lungo"), (lente(altri={"colore": "x"}), "Altri"), (lente(altri=[1]), "Altri"),
        ):  # fmt: skip
            with self.subTest(parola), self.assertRaisesRegex(L.LenteNonValida, parola):
                L.controlla(cattiva)

    def test_viewpoint_andata_e_ritorno(self):
        g = "0aaaaaaaaaaaaaaaaaaaa1"
        v = {"guid": "3f8e0a52-7a3c-4a0f-9a51-0c6f7d2b9a11", "perspective_camera": {**{k: {"x": 1, "y": 2, "z": 3} for k in ("camera_view_point", "camera_direction", "camera_up_vector")},
             "field_of_view": 60, "aspect_ratio": 1}, "components": {"selection": [], "coloring": [{"color": "59FF0000", "components": [{"ifc_guid": g}]}]},
             "lente": {"id": "x", "titolo": " Per piano ", "voci": [{"nome": "Terra", "colore": "#FF0000", "altro": 1}, {"nome": "x", "colore": "no"}], "altri": {"colore": None, "opacita": 0.12}, "altro": 1}}  # fmt: skip
        n = BCF.normalizza_vista(v)
        self.assertEqual(n["lente"], {"id": "x", "titolo": "Per piano", "voci": [{"nome": "Terra", "colore": "#ff0000"}], "altri": {"colore": None, "opacita": 0.12}})
        for tre in (False, True):  # nel file BCF vanno i colori con la trasparenza; il nome della lente resta in AURA
            xml = BCF._scrivi_vista(n, tre)
            self.assertNotIn(b"Terra", xml)
            letta = BCF.leggi_vista(BCF._xml(xml, "v"), n["guid"])
            self.assertEqual([(c["color"], c["components"][0]["ifc_guid"]) for c in letta["components"]["coloring"]], [("59FF0000", g)])
        for strana in (None, 3, {}, {"titolo": ""}, {"titolo": "x", "altri": 4, "voci": [1]}):
            self.assertIn("coloring", BCF.normalizza_vista({**v, "lente": strana})["components"])


if __name__ == "__main__":
    if "--riscrivi" in sys.argv:
        dati = json.loads(CASI.read_text(encoding="utf-8"))
        for caso in dati["casi"]:
            caso["attesi"] = trova(dati, caso)
        righe = lambda k: ",\n  ".join(json.dumps(x, ensure_ascii=False) for x in dati[k])
        CASI.write_text(f'{{"piani": {json.dumps(dati["piani"], ensure_ascii=False)},\n "elementi": [\n  {righe("elementi")}],\n "casi": [\n  {righe("casi")}]}}\n', encoding="utf-8")
    else:
        unittest.main()
