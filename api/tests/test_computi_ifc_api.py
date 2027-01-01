"""Computi dal modello IFC, via HTTP (dati inventati).

    cd api/tests && python test_computi_ifc_api.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

import test_contabilita_prezzari_api as T  # noqa: E402 - i suoi test non si ripetono qui
from bim_modelli_finti import elemento, modello  # noqa: E402
from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from test_contabilita_bozze_api import Bozze  # noqa: E402
from test_contabilita_prezzari_api import A25, A26  # noqa: E402

from common.models import Ente, GruppoVoce  # noqa: E402

del Bozze.test_percorso, Bozze.test_planimetria, Bozze.test_modello_e_permessi
AREA = {"campo": "NetSideArea"}


def muro(n, area, piano=1, **altro):
    return elemento(n, "IFCWALL", f"Muro {n}", piano=piano, quantita={"NetSideArea": area} if area is not None else {}, **altro)


class Computi(Bozze):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.url = cls.app.state.settings.database_url
        archivio = Path(cls.app.state.settings.archivio_dir) / "cartelle"
        (archivio / "BIM").mkdir(parents=True)
        cls.env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(archivio), "AURA_SOTTOCARTELLA_BIM": "BIM"})
        cls.env.start()

        async def dati():
            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                ente = (await db.scalars(select(Ente).order_by(Ente.id))).all()
                miei = next(e for e in ente if e.codice == cls.app.state.settings.ente_dati or len(ente) == 1)
                uno = [muro(1, 12.5), muro(2, 7.25, 2), muro(3, None), elemento(9, "IFCSLAB", "Solaio", quantita={"NetVolume": 3})]
                due = [muro(1, 20), muro(3, 4), muro(4, 1)]
                cls.modello, cls.versioni = modello(db, archivio / "BIM", miei.id, 1, "Architettonico", [uno, due, None])
                _, (cls.senza_sede,) = modello(db, archivio / "BIM", miei.id, None, "Vecchio", [uno])
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        super().tearDownClass()

    def voce_bim(self, permesso):
        async def cambia():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                await db.execute(update(GruppoVoce).where(GruppoVoce.voce.startswith("bim")).values(permesso=permesso))
                await db.commit()
            await motore.dispose()

        asyncio.run(cambia())

    def prepara(self, nome):
        pid, voci = self.prezzario(A26, nome)
        b = self.ok("post", "/bozze", 201, json={"titolo": nome, "prezzario_id": pid, "contratto_id": 1})
        return pid, voci["RER26-C01.001"], b

    def regola(self, voce, stato=201, **altro):
        return self.ok("post", "/computi-ifc/regole", stato, json={"nome": "Muri", "filtri": [{"campo": "classe", "op": "=", "valore": "IFCWALL"}], "misura": AREA,
                                                                  "voce_id": voce["id"], "categoria": "Finiture"} | altro)  # fmt: skip

    def test_dal_modello(self):
        _, voce, b = self.prepara("Dal modello")
        r = self.regola(voce)
        self.assertEqual((r["voce_codice"], r["voce_um"], r["versione"]), ("RER26-C01.001", voce["um"], 1))
        self.regola(voce, 422, misura={"campo": "NetVolume"})  # volume su una voce a m²
        self.regola(voce, 422, filtri=[])
        self.regola(voce, 422, filtri=[{"campo": "boh"}])
        self.regola(voce, 422, voce_id=999999)
        mod = self.ok("get", f"/computi-ifc/modelli?bozza_id={b['id']}")["modelli"]
        self.assertEqual([(m["titolo"], len(m["versioni"]), m["righe"]) for m in mod], [("Architettonico", 2, 0), ("Vecchio", 1, 0)])
        campi = self.ok("get", f"/computi-ifc/campi?versione={self.versioni[0]}")
        self.assertIn({"nome": "NetSideArea", "grandezza": "area", "certa": True}, campi["quantita"])
        scelta = {"bozza_id": b["id"], "versione": self.versioni[0], "regole": [r["id"]]}
        a = self.ok("post", "/computi-ifc/anteprima", json=scelta)
        x = a["regole"][0]
        self.assertEqual((x["elementi"], x["quantita"], x["n_senza_quantita"], x["blocco"], x["gia_nel_computo"]), (2, "19.75", 1, None, False))
        self.assertEqual([(c["classe"], c["liberi"]) for c in a["copertura"]], [("IfcSlab", 1), ("IfcWall", 0)])
        self.assertEqual(self.ok("get", f"/bozze/{b['id']}")["versione"], 1)  # l'anteprima non salva
        self.assertEqual(len(self.ok("post", "/computi-ifc/anteprima?righe=tutte", json=scelta)["regole"][0]["misure"]), 2)
        self.ok("post", "/computi-ifc/anteprima", 409, json=scelta | {"versione": self.versioni[2]})  # non convertita
        self.ok("post", "/computi-ifc/anteprima", 404, json=scelta | {"versione": "x"})
        self.ok("post", "/computi-ifc/anteprima", 422, json=scelta | {"regole": ["x"]})

        self.ok("post", "/computi-ifc/applica", 409, json=scelta | {"versione_bozza": 7})
        d = self.ok("post", "/computi-ifc/applica", json=scelta | {"versione_bozza": 1})
        self.assertEqual((d["versione"], d["importi"][0]["quantita"], d["voci"][0]["codice"], d["voci"][0]["categoria"]), (2, "19.75", "RER26-C01.001", "Finiture"))
        o = d["voci"][0]["misure"][0]["origine"]
        self.assertEqual((o["tipo"], o["versione"], o["guid"]), ("ifc", self.versioni[0], f"{1:022d}"))
        self.ok("post", "/computi-ifc/applica", 422, json=scelta | {"versione_bozza": 2})  # già applicata

        # l'app corregge una riga e salva: l'origine resta
        voci = [{k: v[k] for k in ("voce_id", "categoria", "misure")} for v in d["voci"]]
        voci[0]["misure"][0]["lunghezza"] = "13"
        d = self.ok("put", f"/bozze/{b['id']}", json={"versione": 2, "titolo": "Dal modello", "voci": voci})
        self.assertEqual(d["voci"][0]["misure"][0]["origine"], o)
        nuova = {"bozza_id": b["id"], "versione": self.versioni[1]}
        c = self.ok("post", "/computi-ifc/confronto", json=nuova)
        self.assertEqual({k: v for k, v in c["conteggi"].items() if v}, {"corretta": 1, "tolta": 1, "aggiunta": 2})
        self.assertEqual((c["voci"][0]["quantita_prima"], c["voci"][0]["quantita_dopo"]), ("20.25", "18.00"))
        self.ok("post", "/computi-ifc/aggiorna", 409, json=nuova | {"versione_bozza": 3, "firma": "x"})
        self.ok("post", "/computi-ifc/aggiorna", 409, json=nuova | {"versione_bozza": 2, "firma": c["firma"]})
        d = self.ok("post", "/computi-ifc/aggiorna", json=nuova | {"versione_bozza": 3, "firma": c["firma"]})
        self.assertEqual(([m["lunghezza"] for m in d["voci"][0]["misure"]], d["voci"][0]["da_verificare"]), (["13", "4", "1"], True))
        self.assertFalse(self.ok("post", "/computi-ifc/confronto", json=nuova)["cambia"])

        # dalla misura all'elemento e viceversa
        e = self.ok("post", "/computi-ifc/elementi", json={"versione": self.versioni[1], "guid": [f"{1:022d}"]})
        self.assertEqual((e["sede"]["id"], e["modelli"][0]["numero"], e["elementi"]), (1, 2, [{"versione": self.versioni[1], "guid": f"{1:022d}"}]))
        self.assertIn("non ha una sede", str(self.ok("post", "/computi-ifc/elementi", 422, json={"versione": self.senza_sede, "guid": ["g"]})))
        dove = self.ok("get", f"/computi-ifc/dove?guid={1:022d}")["righe"]
        self.assertEqual([(x["computo"], x["voce"], x["formula"], x["a_mano"]) for x in dove if x["bozza_id"] == b["id"]], [("Dal modello", 1, "13", True)])
        self.assertEqual(self.ok("get", "/computi-ifc/dove?guid=nessuno")["righe"], [])
        self.ok("get", "/computi-ifc/dove?guid=%25", 422)

        # la copia del computo tiene le origini e si aggiorna da sola; una regola eliminata resta com'era
        copia = self.ok("post", "/bozze", 201, json={"titolo": "Copia", "da": b["id"]})
        self.assertEqual(copia["voci"][0]["misure"][0]["origine"]["versione"], self.versioni[1])
        self.ok("delete", f"/computi-ifc/regole/{r['id']}", 204)
        c = self.ok("post", "/computi-ifc/confronto", json={"bozza_id": copia["id"], "versione": self.versioni[0]})
        self.assertIn("è stata eliminata", c["avvisi"][0])
        self.assertTrue(c["cambia"])

    def test_regole_e_altro_prezzario(self):
        _, voce, _ = self.prepara("Edizione nuova")
        r = self.regola(voce, nome="Per edizioni")
        corpo = {"nome": "Rinominata", "filtri": [{"campo": "piano", "op": "contiene", "valore": "terra"}], "misura": AREA}
        u = f"/computi-ifc/regole/{r['id']}"
        self.assertEqual(self.ok("put", u, json=corpo | {"versione": 1})["versione"], 2)
        self.ok("put", u, 409, json=corpo | {"versione": 1})
        self.ok("put", u, 422, json=corpo | {"versione": 2, "misura": {"campo": "NetVolume"}})  # la voce di prima è a m²
        self.ok("post", "/computi-ifc/regole", 422, json=corpo)  # una regola nuova vuole la voce
        self.assertIn("Rinominata", [x["nome"] for x in self.ok("get", "/computi-ifc/regole")["regole"]])
        vecchio, voci25 = self.prezzario(A25, "Edizione vecchia")
        b = self.ok("post", "/bozze", 201, json={"titolo": "Vecchio", "prezzario_id": vecchio})
        x = self.ok("post", "/computi-ifc/anteprima", json={"bozza_id": b["id"], "versione": self.versioni[0], "regole": [r["id"]]})["regole"][0]
        stessa = next((v for c, v in voci25.items() if c.endswith("C01.001")), None)  # la voce si ritrova nell'altra edizione, se c'è
        self.assertEqual(x["voce"] and x["voce"]["codice"], stessa and stessa["codice"])
        if stessa is None:
            self.assertIn("non è nel prezzario", x["blocco"])
        self.ok("delete", u, 204)
        self.ok("put", u, 404, json=corpo | {"versione": 2})

    def test_permessi(self):
        _, voce, b = self.prepara("Permessi")
        r = self.regola(voce, nome="Permessi")
        scelta = {"bozza_id": b["id"], "versione": self.versioni[0], "regole": [r["id"]], "versione_bozza": 1}
        self.permesso("mostra")
        try:
            self.ok("post", "/computi-ifc/anteprima", json=scelta)
            self.ok("post", "/computi-ifc/applica", 403, json=scelta)
            self.ok("post", "/computi-ifc/anteprima?righe=tutte", 403, json=scelta)
            self.regola(voce, 403)
        finally:
            self.permesso("usa")
        self.permesso("inattivo")
        try:
            self.ok("get", "/computi-ifc/regole", 403)
        finally:
            self.permesso("usa")
        self.voce_bim("inattivo")  # chi non vede il BIM non legge i modelli da qui
        try:
            self.ok("get", "/computi-ifc/regole")
            for metodo, u, altro in (("get", "/computi-ifc/modelli", {}), ("get", f"/computi-ifc/campi?versione={self.versioni[0]}", {}), ("get", "/computi-ifc/dove?guid=g", {}),
                                     ("post", "/computi-ifc/anteprima", {"json": scelta}), ("post", "/computi-ifc/applica", {"json": scelta}),
                                     ("post", "/computi-ifc/confronto", {"json": scelta}), ("post", "/computi-ifc/elementi", {"json": {"versione": self.versioni[0], "guid": ["g"]}})):  # fmt: skip
                self.ok(metodo, u, 403, **altro)
        finally:
            self.voce_bim("usa")


del Bozze, T

if __name__ == "__main__":
    unittest.main()
