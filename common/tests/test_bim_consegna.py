"""Consegna as built (common/bim/consegna.py): configurazione, estrazione di locali e asset, documenti attesi, controlli, fogli, pacchetto, impianti
da proporre. Dati inventati.   python -m unittest common.tests.test_bim_consegna"""

from __future__ import annotations

import copy
import hashlib
import io
import tempfile
import unittest
import zipfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as N

from openpyxl import load_workbook

from common.bim import codici as C
from common.bim import consegna as S

PIANI = [{"id": 1, "guid": "p1", "nome": "Piano terra", "quota": 0.0}, {"id": 2, "guid": "p2", "nome": "Piano primo", "quota": 4.0}]
MARCA, MATRICOLA = "Pset_ManufacturerTypeInformation", "Pset_ManufacturerOccurrence"


def el(n, classe, nome=None, codice=None, piano=1, **altro):
    return {"id": n, "guid": f"{n:022d}", "classe": classe, "tipo": None, "tipo_predefinito": None, "nome": nome, "codice": codice, "piano": piano, "materiali": [],
            "pset": {}, "quantita": {}, **altro}  # fmt: skip


ELEMENTI = [
    el(1, "IFCSPACE", "L-001", nome_lungo="Ambulatorio", quantita={"NetFloorArea": 18.55555, "GrossFloorArea": 20, "Height": "3,00", "NetVolume": 55.6, "FinishCeilingHeight": 2.7}),
    el(2, "IFCSPACE", "L-002", quantita={"GrossFloorArea": 9}),
    el(3, "IFCSPACE", "L-002", piano=2, quantita={"NetFloorArea": "nove"}),
    el(10, "IFCBOILER", "Caldaia centrale", "CAL-1", tipo="Condensazione", pset={MARCA: {"Manufacturer": "Marca Uno", "ModelReference": "X100"}, MATRICOLA: {"SerialNumber": 12345}}),
    el(11, "IFCPUMP", "Pompa", "P-1", tipo="Circolatore", pset={MARCA: {"Manufacturer": "Marca Due", "ModelLabel": "Etichetta"}}),
    el(12, "IFCPUMP", "Pompa", None, tipo="Circolatore", piano=None, pset={MARCA: {"Manufacturer": "Marca Due", "ModelLabel": "Etichetta"}, "Pset_Mio": {"Stanza": "a mano"}}),
    el(13, "IFCPIPESEGMENT", "Tubo"), el(14, "IFCWALL", "Muro"),
    el(15, "IFCSOLARDEVICE", "Modulo", "FV-1", tipo_predefinito="SOLARPANEL"), el(16, "IFCSOLARDEVICE", "Modulo", "FV-2", tipo_predefinito="SOLARPANEL"),
]  # fmt: skip
ALBERO = {"id": 90, "classe": "IFCPROJECT", "figli": [{"id": 1, "classe": "IFCSPACE", "elementi": [10], "figli": [{"id": 11, "classe": "IFCPUMP", "figli": [], "elementi": []}]}],
          "elementi": [12, 13]}  # fmt: skip


def modello(elementi=ELEMENTI, nome="uno", albero=ALBERO):
    testata = {"schema": "IFC4", "piani": PIANI, "progetto": {"guid": f"prog-{nome}", "nome": "Prova"}}

    def scorri():
        for e in copy.deepcopy(elementi):
            yield testata, e
        testata["spaziale"] = albero  # come nell'indice vero: arriva dopo gli elementi

    return C.Modello(f"v-{nome}", f"m-{nome}", nome, scorri())


def estrai(config=None, codici=C.VUOTA, modelli=None):
    return S.estrai(S.norma(config or {}), codici, modelli or [modello()])


def riga(r, tipo, n):
    return next(x for x in r[tipo] if x["guid"] == f"{n:022d}")


def colonna(r, tipo, campo):
    return next(c for c in r["riepilogo"][tipo]["colonne"] if c["campo"] == campo)


class Configurazione(unittest.TestCase):
    def test_predefinita_e_errori(self):
        self.assertEqual(S.norma(S.norma({})), S.norma(S.PREDEFINITA))
        for dati, parola in (
            ([], "leggibile"), ({"locali": []}, "da 1 a"), ({"locali": [{"campo": "nome", "titolo": "Nome"}]}, "codice"),
            ({"asset": [{"campo": "codice", "titolo": "A"}, {"campo": "b", "titolo": "a"}]}, "due volte"), ({"asset": [{"campo": "codice", "titolo": "A", "fonti": ["pset.x"]}]}, "pset."),
            ({"locali": [{"campo": "codice", "titolo": "A", "fonti": ["@locale"]}]}, "locale"), ({"classi_asset": ["IfcBoh"]}, "classe IFC"), ({"classi_asset": []}, "almeno una"),
            ({"documenti": [{"nome": "X", "chiave": "altro"}]}, "riservata"), ({"asset": [{"campo": "Co dice", "titolo": "A"}]}, "minuscolo"),
            ({"asset": [{"campo": "codice", "titolo": "A", "esporta": False}]}, "nessuna colonna"),
        ):  # fmt: skip
            with self.assertRaises(S.ConsegnaNonValida, msg=str(dati)) as e:
                S.norma(dati)
            self.assertIn(parola, str(e.exception))


class Estrazione(unittest.TestCase):
    def test_locali(self):
        r = estrai()
        self.assertEqual(len(r["locali"]), 3)
        self.assertEqual(riga(r, "locali", 1)["valori"], {"codice": "L-001", "nome": "Ambulatorio", "piano": "Piano terra", "superficie": 18.556, "altezza": 3.0, "volume": 55.6})
        # la superficie lorda non prende il posto di quella netta, e un testo non è un numero
        self.assertNotIn("superficie", riga(r, "locali", 2)["valori"])
        s = colonna(r, "locali", "superficie")
        self.assertEqual((s["presenti"], s["mancanti"], s["non_numerici"], s["fonti"]), (1, 2, 1, {"quantita.NetFloorArea": 1}))
        self.assertEqual((r["riepilogo"]["locali"]["codici_doppi"], r["riepilogo"]["locali"]["numero_doppi"]), (["L-002"], 1))
        self.assertEqual(riga(r, "locali", 1)["cobie"], {"lordo": 20.0, "netto": 18.556, "utile": 2.7})

    def test_asset(self):
        r = estrai()
        self.assertEqual({x["id"] for x in r["asset"]}, {10, 11, 12, 15, 16})  # niente tubi né muri
        c = riga(r, "asset", 10)["valori"]
        self.assertEqual((c["codice"], c["marca"], c["modello"], c["matricola"], c["categoria"], c["locale"]), ("CAL-1", "Marca Uno", "X100", 12345, "Caldaia", "L-001"))
        p = riga(r, "asset", 11)["valori"]
        self.assertEqual((p["modello"], p["locale"]), ("Etichetta", "L-001"))  # la seconda proprietà; il locale anche per un nodo dell'albero
        senza = riga(r, "asset", 12)["valori"]
        self.assertFalse({"codice", "locale", "piano", "matricola"} & senza.keys())
        self.assertEqual(colonna(r, "asset", "matricola")["mancanti"], 4)
        self.assertEqual(r["asset"][-1]["id"], 12)  # chi non ha codice in fondo

    def test_ordine_delle_fonti_con_il_locale(self):
        def config(fonti):
            return {"asset": [{"campo": "codice", "titolo": "C", "fonti": ["codice"]}, {"campo": "locale", "titolo": "L", "fonti": fonti}]}

        elementi = [el(1, "IFCSPACE", "L-001"), el(12, "IFCPUMP", pset={"Pset_Mio": {"Stanza": "a mano"}}), el(10, "IFCPUMP")]
        albero = {"id": 1, "elementi": [12, 10], "figli": []}
        for fonti, atteso, conti in ((["pset.Pset_Mio.Stanza", "@locale"], "a mano", {"pset.Pset_Mio.Stanza": 1, "@locale": 1}),
                                     (["@locale", "pset.Pset_Mio.Stanza"], "L-001", {"@locale": 2})):  # fmt: skip
            r = estrai(config(fonti), modelli=[modello(elementi, albero=albero)])
            self.assertEqual(riga(r, "asset", 12)["valori"]["locale"], atteso)
            c = colonna(r, "asset", "locale")
            self.assertEqual((c["presenti"], c["mancanti"], c["fonti"]), (2, 0, conti))
            self.assertNotIn("da", r["asset"][0])

    def test_codice_dalle_regole_dell_ente(self):
        codici = C.norma({"formati": [{"nome": "F", "segmenti": [{"nome": "N", "regola": "cifre", "minimo": 1, "massimo": 4}]}],
                          "regole": [{"tipo": "asset", "classi": ["IfcPump"], "campo": "pset.Pset_Mio.Codice", "parte": "prima_parola", "formati": ["F"]}]})  # fmt: skip
        r = estrai(codici=codici, modelli=[modello([el(1, "IFCPUMP", codice="TAG", pset={"Pset_Mio": {"Codice": "0012 nota"}}), el(2, "IFCPUMP", codice="TAG"), el(3, "IFCBOILER", codice="C1")])])
        self.assertEqual(riga(r, "asset", 1)["valori"]["codice"], "0012")
        self.assertNotIn("codice", riga(r, "asset", 2)["valori"])  # la regola dice dove sta: il Tag non lo sostituisce
        self.assertEqual(riga(r, "asset", 3)["valori"]["codice"], "C1")  # nessuna regola per questa classe

    def test_stesso_elemento_in_due_modelli(self):
        r = estrai(modelli=[modello(), modello(nome="due")])
        self.assertEqual((len(r["locali"]), len(r["asset"]), r["riepilogo"]["ripetuti"]), (3, 5, 8))
        self.assertEqual({x["versione"] for x in r["asset"]}, {"v-uno"})

    def test_locale_ripetuto_in_un_altro_modello(self):
        # gli stessi locali esportati anche nel modello degli impianti: i suoi asset non devono perdere il locale
        locali, impianti = [e for e in ELEMENTI if e["classe"] == "IFCSPACE"], [e for e in ELEMENTI if e["classe"] in ("IFCSPACE", "IFCBOILER", "IFCPUMP")]
        r = estrai(modelli=[modello(locali, "edificio"), modello(impianti, "impianti")])
        self.assertEqual((len(r["locali"]), r["riepilogo"]["ripetuti"]), (3, 3))
        self.assertEqual([riga(r, "asset", n)["valori"].get("locale") for n in (10, 11, 12)], ["L-001", "L-001", None])

    def test_vuoto(self):
        r = estrai(modelli=[modello([el(1, "IFCWALL")], albero={})])
        self.assertEqual((r["locali"], r["asset"], r["riepilogo"]["asset"]["totale"]), ([], [], 0))
        self.assertEqual(S.punto_dati(r["riepilogo"])["esito"], S.PROBLEMI)


class Documenti(unittest.TestCase):
    def setUp(self):
        self.config, self.r = S.norma({}), estrai()
        self.pompe = S.chiave_tipo(riga(self.r, "asset", 11))

    def test_copertura(self):
        tutto = N(tipo="conformita", copre={"modo": "tutto", "valori": []})
        manuale = N(tipo="manuale", copre={"modo": "tipi", "valori": [self.pompe]})
        uno = N(tipo="manuale", copre={"modo": "asset", "valori": [f"{15:022d}"]})
        tipi = S.tipi_asset(self.config, self.r, [tutto, manuale, uno])
        self.assertEqual([t["asset"] for t in tipi if t["chiave"] == self.pompe], [2])
        mancano = S.mancanti_documenti(tipi)
        self.assertEqual({m["documento"] for m in mancano}, {"Manuale d'uso e manutenzione"})
        self.assertEqual(sorted((m["mancanti"], m["asset"]) for m in mancano), [(1, 1), (1, 2)])  # la caldaia e uno dei due moduli
        self.assertGreater(len(S.mancanti_documenti(tipi, solo_obbligatori=False)), len(mancano))
        self.assertEqual(S.punto_documenti(tipi)["esito"], S.PROBLEMI)
        self.assertEqual(S.punto_documenti([])["esito"], S.NON_ESEGUITO)

    def test_classi_del_documento(self):
        config = S.norma({"documenti": [{"chiave": "libretto", "nome": "Libretto", "classi": ["IfcEnergyConversionDevice"], "obbligatorio": True}]})
        tipi = S.tipi_asset(config, self.r, [])
        self.assertEqual({t["classe"] for t in tipi if t["attesi"]}, {"IfcBoiler", "IfcSolarDevice"})

    def test_norma_copertura(self):
        self.assertEqual(S.norma_copertura({"modo": "tutto", "valori": ["x"]}, None), {"modo": "tutto", "valori": []})
        self.assertEqual(S.norma_copertura({"modo": "tipi", "valori": [self.pompe, self.pompe]}, self.r)["valori"], [self.pompe])
        for v in (None, {"modo": "boh"}, {"modo": "asset", "valori": []}, {"modo": "asset", "valori": ["x"]}):
            with self.assertRaises(S.ConsegnaNonValida):
                S.norma_copertura(v, self.r)


class Controlli(unittest.TestCase):
    def test_ids(self):
        buona = {"superate": 2, "non_superate": 0, "non_eseguite": 0, "specifiche": []}
        cattiva = {"superate": 1, "non_superate": 1, "non_eseguite": 0, "specifiche": [{"nome": "Porte", "esito": "non_superata"}]}
        ferma = {"superate": 1, "non_superate": 0, "non_eseguite": 1, "specifiche": [{"nome": "Muri", "esito": "non_eseguita"}]}
        altro_schema = {"superate": 1, "non_superate": 0, "non_eseguite": 1, "specifiche": [
            {"nome": "Muri", "esito": "superata"}, {"nome": "Muri", "esito": "non_eseguita", "nota": "Vale per IFC4X3_ADD2: i modelli aperti hanno uno schema diverso."}]}  # fmt: skip
        for dati, esito in (([("a", buona, "1")], S.OK), ([("a", None, None)], S.NON_ESEGUITO), ([("a", buona, "1"), ("b", None, None)], S.NON_ESEGUITO),
                            ([("a", ferma, "1")], S.NON_ESEGUITO), ([("a", altro_schema, "1")], S.OK), ([("a", cattiva, "1"), ("b", None, None)], S.PROBLEMI)):  # fmt: skip
            self.assertEqual(S.punto_ids(dati)["esito"], esito, dati)

    def test_dati(self):
        p = S.punto_dati(estrai()["riepilogo"])
        self.assertEqual(p["esito"], S.PROBLEMI)
        self.assertTrue(any("«Matricola»: manca in 4 su 5" in d for d in p["dettagli"]), p)
        self.assertTrue(any("non sono numeri" in d for d in p["dettagli"]))


class Uscite(unittest.TestCase):
    def test_foglio_gestionale(self):
        config = S.norma({"asset": [{"campo": "matricola", "titolo": "Serie", "fonti": ["pset.Pset_ManufacturerOccurrence.SerialNumber"]}, {"campo": "codice", "titolo": "Cod", "fonti": ["codice"]},
                                    {"campo": "piano", "titolo": "P", "fonti": ["piano"], "esporta": False}]})  # fmt: skip
        r = S.estrai(config, C.VUOTA, [modello([el(1, "IFCPUMP", codice="=1+1"), el(2, "IFCSPACE", "L")])])
        wb = load_workbook(io.BytesIO(S.foglio_gestionale(config, r)))
        self.assertEqual(wb.sheetnames, ["Locali", "Asset"])
        self.assertEqual([c.value for c in wb["Asset"][1]], ["Serie", "Cod"])
        self.assertEqual((wb["Asset"]["A2"].value, wb["Asset"]["B2"].value, wb["Asset"]["B2"].data_type), (None, "=1+1", "s"))
        self.assertEqual(load_workbook(io.BytesIO(S.foglio_gestionale(config, r, lambda t, _: t == "locali")))["Asset"].max_row, 1)

    def test_cobie(self):
        r = estrai()
        pompe = S.chiave_tipo(riga(r, "asset", 11))
        documenti = [{"nome": "manuale.pdf", "tipo_nome": "Manuale", "copre": {"modo": "tipi", "valori": [pompe]}, "cartella": "Documenti/Manuale"},
                     {"nome": "dico.pdf", "tipo_nome": "Conformità", "copre": {"modo": "tutto"}, "cartella": "Documenti/Conformità"}]  # fmt: skip
        wb = load_workbook(io.BytesIO(S.cobie(r, documenti, "tecnico", datetime(2026, 5, 4, 10), {"nome": "Edificio di prova", "codice": "1ABC", "indirizzo": None}, "26L01 Lavori")))
        self.assertEqual(wb.sheetnames, ["Leggimi", "Facility", "Floor", "Space", "Type", "Component", "System", "Document"])

        def righe(foglio):
            v = list(wb[foglio].values)
            return [dict(zip(v[0], x, strict=True)) for x in v[1:]]

        self.assertEqual([x["Name"] for x in righe("Space")], ["L-001", "L-002", "L-002 (2)"])  # Name è la chiave: unico
        self.assertEqual((righe("Space")[0]["NetArea"], righe("Space")[0]["GrossArea"], righe("Space")[0]["UsableHeight"]), (18.556, 20, 2.7))
        self.assertEqual(len(righe("Type")), 3)
        componenti = {x["Name"]: x for x in righe("Component")}
        self.assertEqual((componenti["CAL-1"]["Space"], componenti["CAL-1"]["SerialNumber"], componenti["CAL-1"]["InstallationDate"]), ("L-001", 12345, None))
        self.assertTrue(all(x["TypeName"] in {t["Name"] for t in righe("Type")} for x in componenti.values()))
        self.assertEqual({(x["SheetName"], x["File"]) for x in righe("Document")}, {("Type", "manuale.pdf"), ("Facility", "dico.pdf")})
        self.assertEqual(righe("System"), [])
        detto = {(x["Foglio"], x["Colonna"]): x for x in righe("Leggimi")}
        self.assertIn("sistema", detto["System", "(tutte)"]["Che cosa manca"])
        self.assertEqual(detto["Component", "SerialNumber"]["Righe con il dato"], 1)
        self.assertEqual(detto["Component", "InstallationDate"]["Che cosa manca"], "non disponibile")
        self.assertNotIn(("Space", "Name"), detto)
        self.assertEqual(detto["Type", "Category"]["Che cosa manca"], "non disponibile")
        self.assertIn("Garanzie", detto["Type", "WarrantyDurationUnit"]["Che cosa manca"])

    def test_pacchetto(self):
        with tempfile.TemporaryDirectory() as t:
            ifc, doc = Path(t) / "a.ifc", Path(t) / "b.pdf"
            ifc.write_bytes(b"ISO-10303-21;" * 200_000)
            doc.write_bytes(b"%PDF")
            pezzi = list(S.scrivi_pacchetto(
                [{"nome": "IFC/a.ifc", "che_cosa": "Modello", "origine": ifc}, {"nome": "Documenti/b.pdf", "che_cosa": "Manuale", "origine": doc},
                 {"nome": "Documenti/b.pdf", "che_cosa": "Altro", "origine": doc}, {"nome": "Documenti/c.pdf", "che_cosa": "Perso", "origine": Path(t) / "c.pdf"}],
                [("Dati/x.xlsx", "Elenchi", b"PK")], [S.punto("ids", S.NON_ESEGUITO, "niente")], []))  # fmt: skip
            self.assertGreater(len(pezzi), 2)  # a pezzi, non tutto insieme
            z = zipfile.ZipFile(io.BytesIO(b"".join(pezzi)))
            self.assertIsNone(z.testzip())
            self.assertEqual(z.namelist(), ["IFC/a.ifc", "Documenti/b.pdf", "Documenti/b (2).pdf", "Dati/x.xlsx", "Indice.xlsx"])
            self.assertEqual(z.read("IFC/a.ifc"), ifc.read_bytes())
            self.assertLess(z.getinfo("IFC/a.ifc").compress_size, 100_000)
            wb = load_workbook(io.BytesIO(z.read("Indice.xlsx")))
            righe = {x[0]: x for x in list(wb["File"].values)[1:]}
            self.assertEqual(righe["IFC/a.ifc"][3], hashlib.sha256(ifc.read_bytes()).hexdigest())
            self.assertTrue(righe["Documenti/c.pdf"][4].startswith("MANCA"))
            self.assertEqual(list(wb["Controlli"].values)[1][1], "NON ESEGUITO")

    def test_nomi_dei_file(self):
        self.assertEqual(S.nome_file('../a:b*"c".pdf'), "_a_b_c_.pdf")
        self.assertEqual(len(S.nome_file("x" * 300 + ".pdf")), 120)


class Impianti(unittest.TestCase):
    def test_proposta(self):
        from common.manutenzione.nuovi_impianti import TIPI

        self.assertTrue({x[2] for x in S.IMPIANTI} <= TIPI.keys())
        elenco = {i["tipo"]: i for i in S.impianti_nuovi(estrai())}
        self.assertEqual(elenco.keys(), {"caldaia", "fotovoltaico"})  # le pompe non aprono adempimenti
        self.assertEqual((elenco["caldaia"]["codice_impianto"], elenco["caldaia"]["descrizione"], elenco["caldaia"]["ubicazione"]),
                         ("CAL-1", "Marca Uno X100, matricola 12345", "Piano terra, L-001"))  # fmt: skip
        self.assertEqual((len(elenco["fotovoltaico"]["asset"]), elenco["fotovoltaico"]["chiave"], elenco["fotovoltaico"]["codice_impianto"]), (2, "tutti:fotovoltaico", None))
        self.assertIn("2 × ", elenco["fotovoltaico"]["descrizione"])


if __name__ == "__main__":
    unittest.main()
