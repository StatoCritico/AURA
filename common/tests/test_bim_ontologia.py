"""Ontologia BIM dell'ente: controlli, JSON, Turtle (anche con rdflib), IDS 1.0 (anche con lo XSD e ifctester), CSV e
XLSX, database, controllo di un modello.

    python -m unittest common.tests.test_bim_ontologia

rdflib, ifctester e ifcopenshell non sono dipendenze di AURA: le prove che li usano si saltano se non ci sono.
"""

from __future__ import annotations

import copy
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

from lxml import etree
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common.bim import ontologia as O
from common.bim import ontologia_formati as F
from common.bim.modelli_ontologia import BimOntologiaClasse, BimOntologiaProprieta, BimOntologiaRelazione
from common.models import Base, Ente
from common.tests.bim_finti import INDICE, ONTOLOGIA, elemento

IDS = {"i": F.NS_IDS, "xs": F.NS_XS}


def c_e(*moduli: str) -> bool:
    return all(importlib.util.find_spec(m) for m in moduli)


def prova() -> O.Ontologia:
    return O.da_json(copy.deepcopy(ONTOLOGIA))


def con(**cambi) -> dict:
    """L'ontologia di prova con una classe in più."""
    d = copy.deepcopy(ONTOLOGIA)
    d["classi"].append({"codice": "X", "nome": "X"} | cambi)
    return d


class Controlli(unittest.TestCase):
    def test_ereditarieta(self):
        o = prova()
        self.assertEqual(o.ifc("PMP.CIR"), ("IfcPump", "CIRCULATOR"))
        self.assertEqual([(p.nome, da) for p, da in o.proprieta("PMP.CIR")], [("Codice", "PMP"), ("Potenza", "PMP"), ("Stato", "PMP")])
        o.classi["PMP.CIR"].proprieta.append(O.Proprieta("Ente_Asset", "Potenza", "IfcPowerMeasure", "W"))
        self.assertEqual({p.nome: da for p, da in o.proprieta("PMP.CIR")}["Potenza"], "PMP.CIR")

    def test_errori(self):
        casi = [({"padre": "NIENTE"}, "non esiste"), ({"padre": "X"}, "circolare"), ({"classe_ifc": "IfcPompa"}, "non esiste in IFC4"),
                ({"codice": "è"}, "non valido"), ({"codice": "pmp"}, "maiuscole"), ({"tipo_predefinito": "A"}, "vuole la classe IFC"),
                ({"colore": "rosso"}, "colore"), ({"proprieta": [{"pset": "", "nome": "a"}]}, "Pset"),
                ({"proprieta": [{"pset": "a", "nome": "a", "tipo": "boh"}]}, "non previsto"),
                ({"proprieta": [{"pset": "a", "nome": "a"}, {"pset": "a", "nome": "a"}]}, "ripetuta"),
                ({"proprieta": [{"pset": "a", "nome": "a", "valori": {"minimo": 3, "massimo": 1}}]}, "maggiore"),
                ({"proprieta": [{"pset": "a", "nome": "a", "valori": {"modello": "("}}]}, "non valido"),
                ({"proprieta": [{"pset": "a", "nome": "a", "uri": "javascript:alert(1)"}]}, "URI"), ({"proprieta": "boh"}, "tipo sbagliato")]  # fmt: skip
        for cambi, messaggio in casi:
            with self.subTest(cambi), self.assertRaisesRegex(O.ErroreOntologia, messaggio):
                O.da_json(con(**cambi))
        d = con()
        d["classi"][0]["padre"] = "PMP"  # IMP → PMP → IMP
        with self.assertRaisesRegex(O.ErroreOntologia, "circolare: IMP → PMP → IMP"):
            O.da_json(d)
        for r in ({"da": "PMP", "tipo": "Alimenta!", "a": "IMP"}, {"da": "PMP", "tipo": "alimenta", "a": "NO"}):
            with self.assertRaises(O.ErroreOntologia):
                O.da_json(con() | {"relazioni": [r]})

    def test_json(self):
        d = O.a_json(prova())
        self.assertEqual(O.a_json(O.da_json(json.loads(json.dumps(d)))), d)
        self.assertEqual({c["codice"] for c in d["classi"]}, {"IMP", "PMP", "PMP.CIR", "MUR", "QDR"})


class Tabelle(unittest.TestCase):
    def test_categorie_dell_ente(self):
        """La tabella tipica di un ente: sigla e descrizione, senza altro."""
        o = O.da_file("Categoria;Descrizione\nAAA;Unità esterne\nBBB;Unità interne\n".encode(), "categorie.csv")
        self.assertEqual({k: (c.nome, c.codice_categoria) for k, c in o.classi.items()}, {"AAA": ("Unità esterne", "AAA"), "BBB": ("Unità interne", "BBB")})

    def test_proprieta_e_unione(self):
        testo = ("codice,padre,classe ifc,pset,proprietà,tipo,unità,obbligatoria,valori\n"
                 "PMP,IMP,,Ente_Asset,Marca,testo,,sì,\nPMP,,,Ente_Asset,Stato,testo,,x,buono|guasto\nNUOVA,PMP,IfcFan,,,,,,\n")  # fmt: skip
        o, conta = O.unisci(prova(), O.da_file(testo.encode(), "p.csv"), tabella=True)
        O.valida(o)
        self.assertEqual(conta, {"aggiunte": 1, "aggiornate": 1})
        p = {x.nome: x for x in o.classi["PMP"].proprieta}
        self.assertEqual((sorted(p), p["Stato"].valori, p["Marca"].obbligatoria), (["Codice", "Marca", "Potenza", "Stato"], {"ammessi": ["buono", "guasto"]}, True))
        self.assertEqual((o.classi["PMP"].classe_ifc, o.classi["PMP"].colore), ("IfcPump", "#1F77B4"))  # il vuoto non cancella

    def test_maiuscole_diverse(self):
        o, _ = O.unisci(prova(), O.da_file(b"codice,nome,padre\npmp,Pompe,\nNUOVA,Nuova,pmp\n", "p.csv"), tabella=True)
        O.valida(o)
        self.assertEqual((o.classi["NUOVA"].padre, len(o.classi)), ("PMP", 6))

    def test_xlsx(self):
        import openpyxl

        w = openpyxl.Workbook()
        w.active.append(["Codice", "Nome", "Classe IFC"])
        w.active.append([101, "Ventilatori", "ifcfan"])
        b = io.BytesIO()
        w.save(b)
        o = O.da_file(b.getvalue(), "Categorie.XLSX")
        O.valida(o)
        self.assertEqual(o.classi["101"].classe_ifc, "IfcFan")
        for contenuto, nome in ((b"non zip", "a.xlsx"), (b"a,b\n1,2\n", "a.csv"), (b"codice\nA\nA\n", "a.csv"), (b"", "a.csv"), (b"x", "a.doc")):
            with self.assertRaises(O.ErroreOntologia):
                O.da_file(contenuto, nome)


class Turtle(unittest.TestCase):
    def test_andata_e_ritorno(self):
        o = prova()
        o.classi["PMP"].descrizione = 'Virgolette " barra \\ a capo\n tab\t e \x01 emoji 😀'
        o.classi["MUR"].proprieta[0].valori = {"ammessi": [True, "sì", 3, 2.5]}
        self.assertEqual(O.a_json(F.da_turtle(F.a_turtle(o))), O.a_json(o))

    def test_file_non_di_aura(self):
        for testo in ("", "@prefix a: <b> .", "a b c", "<a> <b> [ <c> <d> ] .", "<a> a <http://www.w3.org/2002/07/owl#Class> .", "<a> <b>",
                      "<a> <b> \"\\uZZZZ\" .", "@prefix : <x> . : : : ."):  # fmt: skip
            with self.subTest(testo), self.assertRaises(O.ErroreOntologia):
                F.da_turtle(testo)

    @unittest.skipUnless(c_e("rdflib"), "rdflib non installato")
    def test_con_rdflib(self):
        import rdflib
        from rdflib.namespace import OWL, RDF, RDFS, SKOS

        testo = F.a_turtle(prova(), 'Titolo "con" virgolette')
        g = rdflib.Graph().parse(data=testo, format="turtle")
        ente = rdflib.Namespace(F.BASE)
        self.assertEqual(len(set(g.subjects(RDF.type, OWL.Class))), 5)
        self.assertEqual(len(set(g.subjects(RDF.type, OWL.DatatypeProperty))), 4)
        self.assertEqual(len(set(g.subjects(RDF.type, OWL.ObjectProperty))), 3)
        self.assertIn((ente.PMP, RDFS.subClassOf, ente.IMP), g)
        self.assertIn((ente.QDR, rdflib.URIRef(F.AURA + "rel_alimenta"), ente.PMP), g)
        self.assertEqual(str(g.value(ente.PMP, SKOS.closeMatch)), "https://identifier.buildingsmart.org/uri/buildingsmart/ifc/4.3/class/IfcPump")
        self.assertEqual(str(g.value(ente.PMP, SKOS.definition)), ONTOLOGIA["classi"][1]["descrizione"])
        # il lettore di AURA vede le stesse triple di rdflib (le raccolte a parte, che rdflib scompone)
        mie = [t for t in F.leggi_turtle(testo) if not isinstance(t[2], list)]
        raccolte = {s for s in g.subjects(RDF.first, None)}
        loro = [t for t in g if t[0] not in raccolte and t[2] not in raccolte]
        self.assertEqual({(s, p, str(v) if isinstance(v, F._Iri) else None) for s, p, v in mie},
                         {(str(s), str(p), str(v) if isinstance(v, rdflib.URIRef) else None) for s, p, v in loro})  # fmt: skip


class Ids(unittest.TestCase):
    def ids(self, o: O.Ontologia | None = None):
        dati, avvisi = F.a_ids(o or prova())
        return dati, etree.fromstring(dati), avvisi

    def test_specifiche(self):
        _, x, avvisi = self.ids()
        # MUR due volte: IFC4 e IFC4X3 hanno sottoclassi diverse; QDR e IMP non hanno requisiti
        self.assertEqual([s.get("identifier") for s in x.iterfind(".//i:specification", IDS)], ["MUR", "MUR", "PMP", "PMP.CIR"])
        mur = x.find(".//i:specification[@ifcVersion='IFC4']", IDS)
        self.assertEqual([e.get("value") for e in mur.iterfind("i:applicability/i:entity/i:name//xs:enumeration", IDS)],
                         ["IFCWALL", "IFCWALLELEMENTEDCASE", "IFCWALLSTANDARDCASE"])  # fmt: skip
        pmp = x.find(".//i:specification[@identifier='PMP']", IDS)
        p = {e.findtext("i:baseName/i:simpleValue", namespaces=IDS): e for e in pmp.iterfind("i:requirements/i:property", IDS)}
        self.assertEqual((p["Codice"].get("cardinality"), p["Stato"].get("cardinality")), ("required", "optional"))
        potenza = p["Potenza"]
        self.assertEqual((potenza.get("dataType"), potenza.find(".//xs:minInclusive", IDS).get("value"), potenza.find(".//xs:maxInclusive", IDS).get("value")),
                         ("IFCPOWERMEASURE", "500.0", "100000.0"))  # kW → W: IDS vuole le unità SI
        self.assertEqual(avvisi, [])

    def test_unita(self):
        for v, unita, tipo, atteso in ((20, "°C", "IfcThermodynamicTemperatureMeasure", 293.15), (36, "m³/h", "IfcVolumetricFlowRateMeasure", 0.01),
                                       (5, "mm", "IfcPositiveLengthMeasure", 0.005), (50, "%", "IfcNormalisedRatioMeasure", 0.5),
                                       (5, "braccia", "IfcLengthMeasure", None), (5, None, "IfcLengthMeasure", 5)):  # fmt: skip
            self.assertEqual(F.in_si(v, unita, tipo), atteso)
        o = prova()
        o.classi["PMP"].proprieta[1].unita = "cavalli"
        _, x, avvisi = self.ids(o)
        self.assertIsNone(x.find(".//i:specification[@identifier='PMP']//xs:minInclusive", IDS))
        self.assertIn("non convertibile", avvisi[0])

    def test_avvisi(self):
        o = prova()
        o.classi["X"] = O.Classe("X", "Altre pompe", classe_ifc="IfcPump", codice_categoria="X.Y",
                                 proprieta=[O.Proprieta("Pset_Inventato", "a", obbligatoria=True)])  # fmt: skip
        o.classi["Y"] = O.Classe("Y", "Senza IFC", proprieta=[O.Proprieta("P", "a", obbligatoria=True)])
        _, x, avvisi = self.ids(o)
        testo = "\n".join(avvisi)
        for atteso in ("prefisso riservato", "Y: senza classe IFC", "vale solo per gli elementi con «X.Y» nel Tag"):
            self.assertIn(atteso, testo)
        modello = x.find(".//i:specification[@identifier='X']/i:applicability/i:attribute/i:value//xs:pattern", IDS).get("value")
        self.assertIn(r"X\.Y", modello)
        with self.assertRaisesRegex(O.ErroreOntologia, "Nessuna specifica"):
            F.a_ids(O.Ontologia({"A": O.Classe("A", "A")}))

    @unittest.skipUnless(c_e("ifctester", "xmlschema"), "ifctester non installato")
    def test_schema_ufficiale(self):
        """Lo XSD ufficiale di IDS 1.0 nella copia distribuita con ifctester (CC BY-ND: non è nel repository)."""
        import ifctester.ids
        import xmlschema

        schema = xmlschema.XMLSchema(str(Path(ifctester.ids.__file__).parent / "ids.xsd"))
        o = prova()
        o.classi["X"] = O.Classe("X", "Altre & <pompe>", "a\x02b", classe_ifc="IfcPump", codice_categoria="X-1", proprieta=[
            O.Proprieta("P", "data", "data", obbligatoria=True), O.Proprieta("P", "ok", "booleano", valori={"ammessi": [True]}),
            O.Proprieta("P", "n", "intero", valori={"ammessi": [1, 2]}), O.Proprieta("P", "url", uri="https://example.org/a?b=c&d", obbligatoria=True)])  # fmt: skip
        for x in (prova(), o):
            schema.validate(io.BytesIO(F.a_ids(x)[0]))

    @unittest.skipUnless(c_e("ifctester", "ifcopenshell"), "ifctester o ifcopenshell non installati")
    def test_con_un_modello_vero(self):
        """ifctester esegue il nostro IDS su un IFC sintetico e trova gli stessi difetti di `controlla`."""
        import ifcopenshell
        import ifcopenshell.guid
        import ifctester.ids

        f = ifcopenshell.file(schema="IFC4")
        watt = f.createIfcSIUnit(None, "POWERUNIT", None, "WATT")
        f.createIfcProject(ifcopenshell.guid.new(), Name="Prova", UnitsInContext=f.createIfcUnitAssignment([watt]))

        def crea(classe, nome, pset, valori, **altro):
            e = f.create_entity(classe, ifcopenshell.guid.new(), Name=nome, **altro)
            if valori:
                p = [f.createIfcPropertySingleValue(k, None, f.create_entity(t, v)) for k, (t, v) in valori.items()]
                f.createIfcRelDefinesByProperties(ifcopenshell.guid.new(), RelatedObjects=[e], RelatingPropertyDefinition=f.createIfcPropertySet(
                    ifcopenshell.guid.new(), None, pset, None, p))  # fmt: skip

        crea("IfcPump", "buona", "Ente_Asset", {"Codice": ("IfcLabel", "PMP-001"), "Potenza": ("IfcPowerMeasure", 5000.0), "Stato": ("IfcLabel", "buono")})
        crea("IfcPump", "potenza alta", "Ente_Asset", {"Codice": ("IfcLabel", "PMP-002"), "Potenza": ("IfcPowerMeasure", 5e6)})
        crea("IfcPump", "stato sbagliato", "Ente_Asset", {"Codice": ("IfcLabel", "PMP-003"), "Potenza": ("IfcPowerMeasure", 5e3), "Stato": ("IfcLabel", "boh")})
        crea("IfcWallStandardCase", "muro senza dati", "", {})
        crea("IfcWall", "muro", "Pset_WallCommon", {"IsExternal": ("IfcBoolean", False)})
        with tempfile.TemporaryDirectory() as t:
            percorso = Path(t) / "prova.ids"
            percorso.write_bytes(F.a_ids(prova())[0])
            ids = ifctester.ids.open(str(percorso), validate=True)
        ids.validate(f)
        falliti = {(s.name.split(" - ")[0], e.Name) for s in ids.specifications for e in s.failed_entities}
        self.assertEqual(falliti, {("PMP", "potenza alta"), ("PMP", "stato sbagliato"), ("MUR", "muro senza dati")})
        self.assertIn(("PMP", "buona"), {(s.name.split(" - ")[0], e.Name) for s in ids.specifications for e in s.applicable_entities})


class Modello(unittest.TestCase):
    def test_controlla(self):
        r = O.controlla(INDICE, prova())
        self.assertEqual({k: r["riepilogo"][k] for k in ("elementi", "coperti", "non_coperti", "ambigui", "conformi")},
                         {"elementi": 6, "coperti": 5, "non_coperti": 1, "ambigui": 0, "conformi": 2})  # fmt: skip
        self.assertEqual({c["codice"]: (c["elementi"], c["percentuale"]) for c in r["classi"]},
                         {"PMP": (1, 100.0), "PMP.CIR": (1, 0.0), "MUR": (2, 50.0), "QDR": (1, 0.0)})  # fmt: skip
        self.assertEqual((r["non_coperti"][0]["classe"], r["non_coperti"][0]["elementi"]), ("IfcDoor", 1))
        self.assertEqual({(m["id"], m["problema"], m.get("proprieta")) for m in r["mancanze"]},
                         {(2, "fuori_valori", "Codice"), (2, "fuori_valori", "Potenza"), (4, "manca", "IsExternal"), (6, "classe_ifc", None)})  # fmt: skip
        self.assertTrue(O.controlla(INDICE, prova(), massimo=1)["riepilogo"]["troncato"])
        vuoto = O.controlla({"schema": "IFC4", "elementi": []}, prova())["riepilogo"]
        self.assertIsNone(vuoto["percentuale_coperti"])  # nessun elemento: nessuna percentuale inventata

    def test_quale_classe(self):
        o = prova()
        o.classi["PIA"] = O.Classe("PIA", "Pompe speciali", classe_ifc="IfcPump", codice_categoria="PIA")
        riconosci = O.Riconoscitore(o, "IFC4")
        self.assertEqual(riconosci(elemento(1, "IfcPump")), (None, ["PIA", "PMP"]))  # due classi alla pari: non si sceglie a caso
        self.assertEqual(riconosci(elemento(1, "IFCPUMP", codice="X-PIA-07"))[0], "PIA")
        self.assertEqual(riconosci(elemento(1, "IfcPump", nome="PIA 7 mandata"))[0], "PIA")
        self.assertEqual(riconosci(elemento(1, "IfcPump", nome="Lato PIA"))[1], ["PIA", "PMP"])
        self.assertEqual(riconosci(elemento(1, "IfcPump", classificazioni=[{"sistema": "Ente", "codice": "PIA"}]))[0], "PIA")
        self.assertEqual(riconosci(elemento(1, "IfcFlowTerminal"))[0], None)

    def test_valori(self):
        P = O.Proprieta
        for v, p, buono in ((".T.", P("a", "a", "booleano"), True), ("forse", P("a", "a", "booleano"), False), (3.5, P("a", "a", "intero"), False),
                            ("2026-12-24", P("a", "a", "data"), True), ("24/12/2026", P("a", "a", "data"), False),
                            ("1,5", P("a", "a", "IfcLengthMeasure"), True), ("lungo", P("a", "a", "IfcLengthMeasure"), False),
                            (["a", "z"], P("a", "a", valori={"ammessi": ["z"]}), True), ([1, 9], P("a", "a", "numero", valori={"massimo": 5}), False),
                            (True, P("a", "a", "booleano", valori={"ammessi": ["true"]}), True), (2, P("a", "a", "numero", valori={"ammessi": [2.0]}), True)):  # fmt: skip
            with self.subTest(v=v, p=p):
                self.assertEqual(O.difetto(v, p) is None, buono)

    def test_dove_sta_il_valore(self):
        q = O.Proprieta("Qto_WallBaseQuantities", "NetSideArea", "IfcAreaMeasure")
        for e in ({"quantita": {"NetSideArea": 3}}, {"quantita": {"Qto_WallBaseQuantities.NetSideArea": 3}},
                  {"quantita": {"Qto_WallBaseQuantities": {"NetSideArea": 3}}}, {"pset": {"Qto_WallBaseQuantities": {"NetSideArea": 3}}}):  # fmt: skip
            self.assertEqual(O.leggi_proprieta(e, q), 3)
        p = O.Proprieta("P", "x")
        self.assertIsNone(O.leggi_proprieta({"pset": {"P": {"x": "  "}}, "quantita": {"x": 1}}, p))
        self.assertEqual(O.leggi_proprieta({"pset": {"P": {"x": {"min": 1, "max": 4, "valore": None}}}}, p), [1, 4])
        self.assertEqual(O.leggi_proprieta({"pset": {"P": {"x": False}}}, p), False)


class Database(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore = create_async_engine("sqlite+aiosqlite://")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.S() as db:
            enti = [Ente(codice=c, nome=c, dati_json={}, moduli_json=[]) for c in ("uno", "due")]
            db.add_all(enti)
            await db.commit()
            self.ente, self.altro = (e.id for e in enti)

    async def asyncTearDown(self):
        await self.motore.dispose()

    async def test_salva_e_carica(self):
        async with self.S() as db:
            await O.salva(db, self.ente, prova())
            await O.salva(db, self.altro, prova())
            await db.commit()
        async with self.S() as db:
            o = await O.carica(db, self.ente)
            self.assertEqual(O.a_json(o), O.a_json(prova()))
            id_pompe = o.classi["PMP"].id
            for k in ("IMP", "MUR"):  # IMP ha figlie: il file nuovo non la contiene più
                del o.classi[k]
            o.classi["PMP"].padre = o.classi["QDR"].padre = None
            o.classi["PMP"].proprieta.pop()
            o.relazioni = [r for r in o.relazioni if "IMP" not in (r.da, r.a)]
            await O.salva(db, self.ente, o)
            await db.commit()
        async with self.S() as db:
            dopo = await O.carica(db, self.ente)
            self.assertEqual(O.a_json(dopo), O.a_json(o))
            self.assertEqual(dopo.classi["PMP"].id, id_pompe)  # chi resta non cambia id
            self.assertEqual(O.a_json(await O.carica(db, self.altro)), O.a_json(prova()))
            conta = [await db.scalar(select(func.count()).select_from(t)) for t in (BimOntologiaClasse, BimOntologiaProprieta, BimOntologiaRelazione)]
            self.assertEqual(conta, [3 + 5, 2 + 4, 2 + 4])


if __name__ == "__main__":
    unittest.main()
