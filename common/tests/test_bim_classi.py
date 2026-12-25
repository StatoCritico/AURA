"""Classi openBIM (common/bim/classi.py): file IFC incluso, bSDD finto, file JSON e CSV, tabella bim_classi.

    python -m unittest common.tests.test_bim_classi
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import unittest

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common.bim import classi as K
from common.models import Base, Ente
from common.riservatezza import modelli as _tabelle  # noqa: F401 - tabelle del registro delle uscite
from common.riservatezza import uscite
from common.tests.bim_finti import DIZIONARIO, FintoBsdd


class Incluso(unittest.TestCase):
    def test_gerarchia_tipi_e_pset(self):
        for v in K.VERSIONI_IFC:
            classi = K.schema_ifc(v)["classi"]
            self.assertGreater(len(classi), 400)
            self.assertTrue(all(c["padre"] in classi for k, c in classi.items() if k != "IfcRoot"))
            self.assertEqual(K.antenate("IfcPump", v)[:2], ["IfcPump", "IfcFlowMovingDevice"])
            self.assertEqual(K.antenate("IfcPump", v)[-1], "IfcRoot")
            self.assertIn("CIRCULATOR", classi["IfcPump"]["tipi"])
        self.assertIn("IfcWallStandardCase", K.discendenti("IfcWall", "IFC4"))
        self.assertNotIn("IfcBridge", K.schema_ifc("IFC4")["classi"])
        self.assertIn("IfcBridge", K.schema_ifc("IFC4X3")["classi"])
        pset = {p["nome"]: p for p in K.pset_di("IfcWall", "IFC4")}
        self.assertIn({"nome": "IsExternal", "modo": "singlevalue", "tipo": "IfcBoolean"}, pset["Pset_WallCommon"]["proprieta"])
        self.assertIn("Qto_WallBaseQuantities", pset)
        self.assertEqual(pset["Pset_WallCommon"]["da"], "IfcWall")
        # i Pset delle classi superiori valgono anche per le figlie
        self.assertIn("Pset_WallCommon", {p["nome"] for p in K.pset_di("IfcWallStandardCase", "IFC4")})

    def test_nomi(self):
        self.assertEqual(K.nome_ifc("IFCPUMP"), "IfcPump")
        self.assertIsNone(K.nome_ifc("IfcPompa"))
        tutte = set(K.schema_ifc("IFC4")["classi"]) | set(K.schema_ifc("IFC4X3")["classi"])
        self.assertLessEqual(set(K.nomi_italiani()), tutte)
        nomi = {c.codice: c.nome_it for c in K.elenco_ifc("IFC4").classi}
        self.assertEqual(nomi["IfcPump"], "Pompa")
        self.assertIsNone(nomi["IfcUnitaryEquipment"])  # traduzione non sicura: resta il nome IFC

    def test_nessuna_definizione_copiata(self):
        """Solo identificatori: nessun campo con i testi di buildingSMART (CC BY-ND)."""
        for s in K._incluso()["schemi"].values():
            self.assertLessEqual({k for c in s["classi"].values() for k in c}, {"padre", "astratta", "tipi"})
            self.assertLessEqual({k for p in s["pset"].values() for q in p["proprieta"] for k in q}, {"nome", "modo", "tipo", "valori"})

    @unittest.skipUnless(importlib.util.find_spec("ifcopenshell"), "ifcopenshell non installato")
    def test_il_file_corrisponde_allo_script(self):
        import ifcopenshell

        if K._incluso()["generato_con"] != f"ifcopenshell {ifcopenshell.version}":
            self.skipTest("versione di ifcopenshell diversa da quella del file")
        r = subprocess.run([sys.executable, str(K.DATI / "genera_classi.py"), "--verifica"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class File(unittest.TestCase):
    def test_csv_e_json(self):
        e = K.leggi_file("codice;nome;padre\nA;Àncora;\nB;Bì;A\n;senza;\nB;Doppio;A\n".encode("cp1252"), "classi.csv")
        self.assertEqual([(c.codice, c.nome, c.padre) for c in e.classi], [("A", "Àncora", None), ("B", "Doppio", "A")])
        self.assertEqual((e.sistema, e.versione, len(e.avvisi)), ("altro", "classi", 2))
        e = K.leggi_file(json.dumps({"versione": "v1", "classi": [{"codice": "A", "nome": "Uno", "dati": {"x": 1}}]}).encode(), "c.json")
        self.assertEqual((e.versione, e.classi[0].dati), ("v1", {"x": 1}))
        bsdd = {"OrganizationCode": "o", "DictionaryCode": "d", "DictionaryVersion": "1", "Classes": [{"Code": "A", "Name": "Uno", "ParentClassCode": ""}]}
        self.assertEqual(K.leggi_file(json.dumps(bsdd).encode(), "d.json").versione, "o/d/1")
        for contenuto, nome in ((b"{", "x.json"), (b"[]", "x.json"), (b"{}", "x.json"), (b"nome\nA\n", "x.csv"), (b"", "x.pdf")):
            with self.assertRaises(K.ErroreClassi):
                K.leggi_file(contenuto, nome)


class Database(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore = create_async_engine("sqlite+aiosqlite://")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        S = async_sessionmaker(self.motore, expire_on_commit=False)
        uscite.configura(S, None, lavoro=False)
        self.db = S()
        ente, altro = Ente(codice="uno", nome="Uno", dati_json={}, moduli_json=[]), Ente(codice="due", nome="Due", dati_json={}, moduli_json=[])
        self.db.add_all([ente, altro])
        await self.db.commit()
        self.ente, self.altro = ente.id, altro.id
        self.bsdd = FintoBsdd()

    async def asyncTearDown(self):
        await self.db.close()
        await self.motore.dispose()
        uscite.reimposta_configurazione()

    async def importa(self, uri):
        async with K.Bsdd(self.bsdd.http(), ente_id=self.ente, sessione=self.db) as b:
            b.attese = (0,)
            return await K.salva(self.db, self.ente, await b.importa(uri))

    async def test_ifc_incluso_e_importato(self):
        prima = await K.elenca(self.db, self.ente, padre="IfcFlowMovingDevice", versione="IFC4")
        self.assertEqual((prima["origine"], [c["codice"] for c in prima["classi"]]), ("incluso", ["IfcCompressor", "IfcFan", "IfcPump"]))
        esito = await K.salva(self.db, self.ente, K.elenco_ifc("IFC4"))
        self.assertEqual(esito["aggiunte"], len(K.schema_ifc("IFC4")["classi"]))
        dopo = await K.elenca(self.db, self.ente, padre="IfcFlowMovingDevice", versione="IFC4")
        self.assertEqual(dopo["origine"], "importato")
        self.assertEqual(dopo["classi"], prima["classi"])
        self.assertEqual((await K.salva(self.db, self.ente, K.elenco_ifc("IFC4")))["aggiornate"], 0)  # rieseguibile
        self.assertEqual([c["codice"] for c in (await K.elenca(self.db, self.ente, versione="IFC4", q="pompa"))["classi"]], ["IfcPump"])
        self.assertEqual([c["codice"] for c in (await K.elenca(self.db, self.ente, versione="IFC4"))["classi"]], ["IfcRoot"])
        self.assertEqual((await K.elenca(self.db, self.altro, versione="IFC4"))["origine"], "incluso")  # ogni ente ha i suoi

    async def test_bsdd_dizionario_a_pagine(self):
        self.bsdd = FintoBsdd(classi=2300)
        esito = await self.importa(DIZIONARIO)
        self.assertEqual((esito["versione"], esito["aggiunte"], esito["avvisi"]), ("prova/impianti/1.0", 2299, []))  # il gruppo non è una classe
        self.assertEqual(len(self.bsdd.richieste), 3)
        self.assertEqual(self.bsdd.richieste[0].headers["User-Agent"], "AURA/1.0")
        self.assertEqual(self.bsdd.richieste[0].url.host, "api.bsdd.buildingsmart.org")
        r = await K.elenca(self.db, self.ente, sistema="bsdd", padre="Macchina", per_pagina=10, pagina=2)
        self.assertEqual((r["totale"], len(r["classi"]), r["classi"][0]["dati"]["licenza"]), (2298, 10, "CC BY 4.0"))
        self.bsdd = FintoBsdd(classi=5)  # versione più corta: le classi sparite si tolgono
        self.assertEqual((await self.importa(DIZIONARIO))["tolte"], 2295)

    async def test_bsdd_una_classe(self):
        await self.importa(DIZIONARIO)
        esito = await self.importa(DIZIONARIO + "/class/Macchina")
        self.assertEqual((esito["parziale"], esito["tolte"]), (True, 0))
        s = await K.scheda(self.db, self.ente, "bsdd", "prova/impianti/1.0", "Macchina")
        self.assertEqual((len(s["dati"]["proprieta"]), s["dati"]["proprieta"][1199]["valori"]), (1200, ["A", "B"]))  # due pagine
        self.assertEqual((s["dati"]["ifc"], s["elenco_figlie"]), (["IfcPump"], ["M0", "M1"]))
        figlia = await K.scheda(self.db, self.ente, "bsdd", "prova/impianti/1.0", "M0")
        self.assertEqual((figlia["antenate"], figlia["dati"]["descrizione_breve"]), (["Macchina"], "Description 0"))

    async def test_bsdd_errori(self):
        with self.assertRaisesRegex(K.ErroreClassi, "not found"):
            await self.importa(DIZIONARIO + "/class/Boh")
        for uri in ("https://example.org/uri/a/b/1", "http://169.254.169.254/uri/a/b/1", "https://identifier.buildingsmart.org/uri/a/b/1/class/x?y=1", ""):
            with self.assertRaisesRegex(K.ErroreClassi, "Serve un URI"):
                await self.importa(uri)
        for guasto in (503, 429, 200, httpx.ConnectError("no")):
            self.bsdd.guasto = guasto
            with self.assertRaises(K.BsddNonRaggiungibile):
                await self.importa(DIZIONARIO)

    async def test_bsdd_chiede_di_rallentare(self):
        self.bsdd.lenti = 1
        self.assertEqual((await self.importa(DIZIONARIO))["aggiunte"], 3)
        self.bsdd.lenti = 2
        with self.assertRaisesRegex(K.BsddNonRaggiungibile, "rallentare"):
            await self.importa(DIZIONARIO)

    async def test_ricerca_bsdd(self):
        async with K.Bsdd(self.bsdd.http(), ente_id=self.ente, sessione=self.db) as b:
            r = await b.cerca("machine")
            self.assertEqual((r[0]["codice"], r[0]["dizionario"]), ("Macchina", "Impianti di prova 1.0"))
            with self.assertRaises(K.ErroreClassi):
                await b.cerca("m")

    async def test_gerarchia_circolare_nel_file(self):
        e = K.leggi_file(b"codice,nome,padre\nA,A,B\nB,B,C\nC,C,A\n", "x.csv")
        esito = await K.salva(self.db, self.ente, e)
        self.assertIn("circolare", esito["avvisi"][0])
        r = await K.elenca(self.db, self.ente, sistema="altro")
        self.assertEqual(r["totale"], 1)  # una sola radice: l'albero si può percorrere


if __name__ == "__main__":
    unittest.main()
