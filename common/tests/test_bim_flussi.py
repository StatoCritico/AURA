"""BIM, flussi: storia di un elemento (con le stesse regole di bim/src/server/confronto.js), versione precedente, regole
dell'approvazione, testo e collegamenti delle e-mail.
    cd common/tests && python test_bim_flussi.py
"""

from __future__ import annotations

import copy
import gzip
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

from common.bim import archivio as A  # noqa: E402
from common.bim import avvisi as AV  # noqa: E402
from common.bim import flussi as F  # noqa: E402
from common.bim.modelli_flussi import BimApprovazione, BimAvviso  # noqa: E402

GUID = "0aaaaaaaaaaaaaaaaaaaa1"
ELEMENTO = {"id": 10, "guid": GUID, "classe": "IFCWALL", "tipo": "Muro 30", "tipo_predefinito": None, "nome": "Muro", "codice": None, "piano": 1,
            "materiali": ["Laterizio", "Intonaco"], "classificazioni": [{"sistema": "Uni", "codice": "EF_25", "nome": "Muri"}],
            "pset": {"Pset_WallCommon": {"FireRating": "REI 120", "IsExternal": True, "Trasmittanza": 0.3}}, "quantita": {"NetVolume": 1.5, "Height": 3},
            "box": [0, 0, 0, 1, 1, 3], "geometria": {"area": 10.0, "volume": 1.5}}  # fmt: skip
PIANI = [{"id": 1, "guid": "p1", "nome": "Terra"}, {"id": 2, "guid": "p2", "nome": "Primo"}]


def _con(**k) -> dict:
    return {**copy.deepcopy(ELEMENTO), **k}


# (nome, elemento dopo, piani dopo, campi attesi)
CASI = [
    ("uguale", _con(), PIANI, []),
    ("id e ordine dei materiali non contano", _con(id=99, materiali=["Intonaco", "Laterizio"]), PIANI, []),
    ("il piano si confronta per nome", _con(piano=7), [{"id": 7, "guid": "x", "nome": "Terra"}], []),
    ("piano diverso", _con(piano=2), PIANI, ["piano"]),
    ("nome e tipo", _con(nome="Muro nuovo", tipo=None), PIANI, ["tipo", "nome"]),
    ("vero non è uno", _con(pset={"Pset_WallCommon": {"FireRating": "REI 120", "IsExternal": 1, "Trasmittanza": 0.3}}), PIANI, ["pset.Pset_WallCommon.IsExternal"]),
    ("proprietà tolta e aggiunta", _con(pset={"Pset_WallCommon": {"FireRating": "REI 120", "Trasmittanza": 0.3}, "Ente": {"Codice": "A"}}), PIANI,
     ["pset.Ente.Codice", "pset.Pset_WallCommon.IsExternal"]),
    ("numeri uguali a meno dell'arrotondamento", _con(quantita={"NetVolume": 1.5 + 1e-12, "Height": 3.0}), PIANI, []),
    ("quantità", _con(quantita={"NetVolume": 1.6}), PIANI, ["quantita.Height", "quantita.NetVolume"]),
    ("spostato di mezzo millimetro", _con(box=[0.0005, 0, 0, 1, 1, 3]), PIANI, []),
    ("spostato di due millimetri", _con(box=[0.002, 0, 0, 1, 1, 3]), PIANI, ["box"]),
    ("senza geometria", _con(box=None, geometria=None), PIANI, ["box"]),
    ("un foro in più", _con(geometria={"area": 10.5, "volume": 1.4}), PIANI, ["geometria.volume", "geometria.area"]),
    ("classificazione", _con(classificazioni=[]), PIANI, ["classificazioni"]),
]


def _piani(elenco: list[dict]) -> dict:
    return F.E._piani({"piani": elenco})


class Storia(unittest.TestCase):
    def test_modifiche(self):
        for nome, dopo, piani, attesi in CASI:
            self.assertEqual([m["campo"] for m in F.modifiche(ELEMENTO, dopo, _piani(PIANI), _piani(piani))], attesi, nome)

    @unittest.skipUnless(shutil.which("node"), "serve node")
    def test_come_il_confronto_del_servizio(self):
        """Gli stessi casi passati al codice vero del confronto fra versioni."""
        programma = ("import {confronta} from %s; import fs from 'node:fs'; const c = JSON.parse(fs.readFileSync(0));"
                     "console.log(JSON.stringify(c.map(([a, b]) => confronta(a, b).modificati[0]?.modifiche ?? [])));")
        casi = [({"elementi": [ELEMENTO], "piani": PIANI}, {"elementi": [d], "piani": p}) for _, d, p, _ in CASI]
        r = subprocess.run(["node", "--input-type=module", "-e", programma % json.dumps((RADICE / "bim/src/server/confronto.js").as_uri())],
                           input=json.dumps(casi), capture_output=True, text=True, timeout=60, check=True)  # fmt: skip
        for (nome, dopo, piani, _), servizio in zip(CASI, json.loads(r.stdout), strict=True):
            self.assertEqual(F.modifiche(ELEMENTO, dopo, _piani(PIANI), _piani(piani)), servizio, nome)

    def test_storia(self):
        p = _piani(PIANI)
        passi = [None, (ELEMENTO, p), (_con(), p), "indice danneggiato", (_con(nome="N"), p), None, None, (_con(), p)]
        righe = F.storia(({"numero": n}, x) for n, x in enumerate(passi, 1))
        self.assertEqual([r["esito"] for r in righe], ["assente", "aggiunto", "invariato", "non_letta", "modificato", "tolto", "assente", "aggiunto"])
        self.assertEqual([r["da_versione"] for r in righe], [None, 1, 2, 3, 3, 5, 6, 7])  # la 5 si confronta con la 3
        self.assertEqual(righe[4]["campi"], [{"campo": "nome", "prima": "Muro", "dopo": "N"}])
        self.assertEqual((righe[3]["motivo"], righe[1]["elemento"]["piano"]), ("indice danneggiato", "Terra"))
        self.assertEqual(F.storia([({"numero": 4}, (ELEMENTO, p))])[0]["esito"], "presente")  # non «aggiunto»: prima non si sa

    def test_precedenti(self):
        def v(id_, modello, numero, convertita=True):
            return types.SimpleNamespace(id=id_, modello_id=modello, numero=numero, convertito_il=datetime(2026, 1, 1) if convertita else None)

        righe = [v("a3", "a", 3), v("a1", "a", 1), v("a2", "a", 2, False), v("b1", "b", 1), v("a4", "a", 4, False)]
        self.assertEqual({k: x.id for k, x in F.precedenti(righe).items()}, {"a2": "a1", "a3": "a1", "a4": "a3"})


class TrovaNellIndice(unittest.TestCase):
    """L'elemento di un GUID letto senza scorrere tutto l'indice è lo stesso che si trova scorrendolo."""

    def test_uguale_alla_lettura_intera(self):
        with tempfile.TemporaryDirectory() as t:
            piani = [{"id": 1, "guid": "p1", "nome": "Terra", "quota": 0}]
            el = [{"id": n, "guid": f"{n:022d}", "classe": "IfcWall", "nome": f"M «{n}» {{ \"guid\": \"{3:022d}\"", "piano": 1,
                   "pset": {"Rif": {"piani": [1], "guid": f"{(n + 1) % 5:022d}"}}} for n in range(5)]  # fmt: skip
            for i, d in enumerate(({"schema": "IFC4", "piani": piani, "elementi": el}, {"elementi": el, "piani": piani})):
                for separatori in ((",", ":"), (", ", ": ")):
                    p = Path(t) / f"i{i}.gz"
                    p.write_bytes(gzip.compress(json.dumps(d, separators=separatori, ensure_ascii=False).encode()))
                    for n in range(7):  # 5 e 6 non ci sono
                        interi, veloce = (F.cerca_elemento(c, p, f"{n:022d}") for c in (_Scorre(), A.CacheIndici(0)))
                        self.assertEqual(veloce, interi)
            with self.assertRaises(A.ErroreArchivio):
                F.cerca_elemento(A.CacheIndici(0), Path(t) / "manca.gz", "x")


class _Scorre:
    def trova(self, percorso, guid):
        return next(((t, e) for t, e in A.CacheIndici(0).elementi(percorso) if e["guid"] == guid), None)


class Approvazione(unittest.TestCase):
    def setUp(self):
        self.o = F.Oggetto("versione", "v", "M (v1)", "m", 1, "autore", None)
        self.persone = {n: types.SimpleNamespace(id=n, username=n) for n in ("autore", "verifica", "approva", "altro")}

    def _puo(self, a, azione, chi, admin=False, regola=False):
        return F.impedimento(azione, a, self.o, self.persone[chi], admin, regola) is None

    def test_regole(self):
        for azione in ("condividi", "manda"):
            self.assertTrue(self._puo(None, azione, "altro"))
        for azione in ("approva", "respingi", "verificata", "riapri", "riprendi"):
            self.assertFalse(self._puo(None, azione, "approva"), azione)
        a = BimApprovazione(stato=F.IN_VERIFICA, verifica_id="verifica", approva_id="approva")
        self.assertFalse(self._puo(a, "approva", "approva"))  # prima chi verifica
        self.assertTrue(self._puo(a, "verificata", "verifica"))
        self.assertFalse(self._puo(a, "verificata", "approva"))
        self.assertTrue(self._puo(a, "respingi", "verifica") and self._puo(a, "respingi", "approva"))
        self.assertFalse(self._puo(a, "respingi", "altro", admin=True))
        a.verificata_il = datetime(2026, 1, 1)
        self.assertTrue(self._puo(a, "approva", "approva"))
        self.assertFalse(self._puo(a, "approva", "verifica", admin=True))  # nemmeno un amministratore al posto di chi approva
        a.approva_id = "autore"
        self.assertFalse(self._puo(a, "approva", "autore"))
        self.assertTrue(self._puo(a, "approva", "autore", regola=True))
        self.o.pronto = False
        self.assertFalse(self._puo(a, "approva", "autore", regola=True))
        a = BimApprovazione(stato=F.APPROVATA, approva_id="approva")
        self.assertEqual([self._puo(a, "riapri", c, admin=x) for c, x in (("approva", False), ("altro", False), ("altro", True))], [True, False, True])
        superata = BimApprovazione(stato=F.SUPERATA, approva_id="approva")
        self.assertFalse(any(self._puo(superata, z, "approva", admin=True) for z in F.AZIONI))


class Email(unittest.TestCase):
    def _a(self, id_, titolo, oggetto="s1", scheda="Cantiere e BCF"):
        return BimAvviso(id=id_, titolo=titolo, testo="riga 1\nriga 2", scheda=scheda, oggetto_id=oggetto)

    def test_una_e_piu(self):
        oggetto, testo = AV.componi([self._a(1, "titolo")], "https://aura.example.it")
        self.assertEqual(oggetto, "AURA – BIM: titolo")
        self.assertIn("Titolo\nriga 1\nriga 2\nhttps://aura.example.it/vai/bim/cantiere-e-bcf?oggetto=s1\n", testo)
        oggetto, testo = AV.componi([self._a(1, "a"), self._a(2, "b", "s2"), self._a(3, "c")], "https://aura.example.it")
        self.assertEqual((oggetto, testo.count("https://")), ("AURA – BIM: 3 avvisi", 2))  # lo stesso oggetto ha un collegamento solo
        self.assertLess(testo.index("C\n"), testo.index("B\n"))
        self.assertNotIn("http", AV.componi([self._a(1, "a")], None)[1])
        self.assertEqual(AV.collegamento("https://x", self._a(1, "a", None, None)), "https://x/vai/bim")
        molti = AV.componi([self._a(n, f"n{n}", f"s{n}") for n in range(500)], "https://x")[1]
        self.assertIn("e altri 440 avvisi", molti)
        self.assertLess(len(molti.encode()), 65_000)  # colonna TEXT

    def test_chiusa(self):
        self.assertEqual([AV.chiusa(s) for s in ("Risolta", "chiusa", "Closed", "Da verificare", None)], [True, True, True, False, False])


if __name__ == "__main__":
    unittest.main()
