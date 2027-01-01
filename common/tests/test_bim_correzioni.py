"""Correzione dei dati IFC da Excel (common/bim/correzioni.py): colonne, Excel da compilare, anteprima cella per cella, controlli dopo la scrittura.
    python -m unittest common.tests.test_bim_correzioni
"""

from __future__ import annotations

import io
import unittest
from datetime import datetime

from openpyxl import Workbook, load_workbook

from common.bim import correzioni as C

M, P, S = "0ptC4ay7HORRONSjvYg4sM", "31eBV14YLVHRSNJtuldl1t", "2ESC9Tz9LIlOOC5ZMqGa5g"
ELEMENTI = [{"guid": M, "classe": "IfcWall", "nome": "Muro 1", "piano": "Terra"}, {"guid": P, "classe": "IfcDoor", "nome": "=Porta", "piano": "Terra"},
            {"guid": S, "classe": "IfcSpace", "nome": None, "piano": None}]  # fmt: skip
COLONNE = C.norma_colonne([{"attributo": "Name"}, {"attributo": "Tag"}, {"pset": "Pset_WallCommon", "nome": "IsExternal"}, {"pset": "Pset_WallCommon", "nome": "U"},
                           {"pset": "Dati", "nome": "Reparto"}, {"pset": "Dati", "nome": "Posti", "tipo": "intero"}, {"pset": "Dati", "nome": "Stati"}])  # fmt: skip
VUOTO = {"v": None, "t": None, "o": None}


def lettura() -> dict:
    def e(classe, attributi, *p):
        return {"classe": classe, "attributi": attributi, "proprieta": [*p]}

    return {"schema": "IFC4", "ripetuti": [], "mancanti": [], "elementi": {
        M: e("IFCWALL", {"Name": "Muro 1", "Description": None, "ObjectType": None, "Tag": "0012"}, {"v": True, "t": "IFCBOOLEAN", "o": "elemento"},
             {"v": 0.28, "t": "IFCTHERMALTRANSMITTANCEMEASURE", "o": "elemento"}, {"v": "A\r\nB", "t": "IFCLABEL", "o": "elemento", "c": True}, dict(VUOTO),
             {"v": None, "t": None, "o": "elemento", "x": "non è una proprietà con un valore solo"}),
        P: e("IFCDOOR", {"Name": "=Porta", "Description": None, "ObjectType": None, "Tag": None}, dict(VUOTO), dict(VUOTO), {"v": "X", "t": "IFCLABEL", "o": "tipo"},
             dict(VUOTO), dict(VUOTO)),
        S: e("IFCSPACE", {"Name": "", "Description": None, "ObjectType": None, "LongName": "Atrio"}, *[dict(VUOTO) for _ in range(5)])}}  # fmt: skip


class Colonne(unittest.TestCase):
    def test_norma(self):
        self.assertEqual([C.titolo(c) for c in COLONNE][:3], ["Nome [Name]", "Codice [Tag]", "Pset_WallCommon.IsExternal"])
        self.assertEqual(len(C.norma_colonne([{"attributo": "Name"}, {"attributo": "Name"}])), 1)
        for x in ([], None, [{"attributo": "GlobalId"}], [{"pset": "A"}], [{"pset": "A", "nome": "B", "tipo": "x"}], [{"pset": "A", "nome": "b\nc"}],
                  [{"pset": "A", "nome": str(i)} for i in range(C.MAX_COLONNE + 1)]):  # fmt: skip
            with self.assertRaises(C.CorrezioneNonValida):
                C.norma_colonne(x)

    def test_da_campo(self):
        self.assertEqual(C.da_campo("codice"), {"attributo": "Tag"})
        self.assertEqual(C.da_campo("pset.Note.uso.sigla.a", ["Note", "Note.uso"]), {"pset": "Note.uso", "nome": "sigla.a", "tipo": None})
        for campo in ("classe", "piano", "quantita.Area", "pset.*.X", "pset.Solo", "tipo"):
            self.assertIsNone(C.da_campo(campo), campo)


class Excel(unittest.TestCase):
    def scarica(self, elementi=None, **k):
        return C.scrivi_excel(elementi or ELEMENTI, COLONNE, lettura() | k, "Prova")

    def cambia(self, celle: dict, contenuto=None, salva=True) -> bytes:
        libro = load_workbook(io.BytesIO(contenuto or self.scarica()))
        for posto, v in celle.items():
            libro[C.NOME_FOGLIO][posto] = v
        u = io.BytesIO()
        libro.save(u)
        return u.getvalue()

    def confronta(self, celle, **k):
        return C.confronta_foglio(self.cambia(celle, **k), "x.xlsx", ELEMENTI, COLONNE, lettura())

    def test_foglio(self):
        f = load_workbook(io.BytesIO(self.scarica()))[C.NOME_FOGLIO]
        self.assertEqual([c.value for c in f[1]], ["GUID", "Classe", "Elemento", "Piano", *[C.titolo(c) for c in COLONNE]])
        self.assertEqual([c.value for c in f[2]][4:], ["Muro 1", "0012", "sì", 0.28, "A\nB", None, None])
        self.assertEqual((f["F2"].number_format, f["E3"].data_type, f["C3"].value), ("@", "s", "=Porta"))
        self.assertEqual(f["K2"].fill.fgColor.rgb, f["A2"].fill.fgColor.rgb, "la proprietà a elenco è grigia")
        self.assertEqual(f["F4"].fill.fgColor.rgb, f["A2"].fill.fgColor.rgb, "un locale non ha il Tag")
        self.assertNotEqual(f["E2"].fill.fgColor.rgb, f["A2"].fill.fgColor.rgb)
        con = load_workbook(io.BytesIO(self.scarica([ELEMENTI[0] | {"problema": "codice mancante"}])))[C.NOME_FOGLIO]
        self.assertEqual((con["E1"].value, con["E2"].value), ("Problema", "codice mancante"))

    def test_non_toccato_non_cambia_niente(self):
        r, righe = self.confronta({})
        self.assertEqual((righe, r["cambiano"], r["errori"], r["righe"], r["avvisi"]), ([], 0, 0, 3, []))
        # salvato da un altro programma: ODS
        from common.patrimonio import fogli

        titoli, dati = fogli.leggi(self.scarica(), "x.xlsx", C.NOME_FOGLIO)
        self.assertEqual(C.confronta_foglio(fogli.scrivi("ods", titoli, dati), "x.ods", ELEMENTI, COLONNE, lettura())[1], [])

    def test_modifiche(self):
        r, righe = self.confronta({"E2": "Parete d'ingresso", "G2": "NO", "H2": "0,35", "I2": "C", "J2": 4.0, "I3": "Y", "J3": 3, "F3": 12, "E4": "Atrio"})
        self.assertEqual((r["cambiano"], r["errori"], r["elementi"]), (9, 0, 3))
        per = {(x["guid"], x["campo"]): x for x in righe}
        self.assertEqual((per[M, "Pset_WallCommon.IsExternal"]["prima"], per[M, "Pset_WallCommon.IsExternal"]["dopo"]), (True, False))
        self.assertEqual(per[M, "Pset_WallCommon.U"]["dopo"], 0.35)
        self.assertEqual((per[M, "Dati.Posti"]["dopo"], per[M, "Dati.Posti"]["tipo"]), (4, "IFCINTEGER"))
        self.assertIn("restano come sono", per[M, "Dati.Reparto"]["motivo"])
        self.assertIn("viene dal tipo", per[P, "Dati.Reparto"]["motivo"])
        self.assertEqual(per[P, "Codice [Tag]"]["dopo"], "12")
        m = {x["guid"]: x for x in C.modifiche(righe, False)}
        self.assertEqual(m[S], {"guid": S, "attributi": {"Name": "Atrio"}, "proprieta": []})
        self.assertEqual(m[P]["proprieta"], [{"pset": "Dati", "nome": "Reparto", "valore": "Y", "tipo": "IFCLABEL"}, {"pset": "Dati", "nome": "Posti", "valore": 3, "tipo": "IFCINTEGER"}])

    def test_svuotate(self):
        r, righe = self.confronta({"F2": None, "H2": "  ", "I3": None})
        self.assertEqual((r["cambiano"], r["svuotate"], r["errori"]), (0, 2, 1))
        self.assertIn("viene dal tipo", next(x for x in righe if x["esito"] == "errore")["motivo"])
        self.assertEqual(C.modifiche(righe, False), [])
        self.assertEqual(C.modifiche(righe, True), [{"guid": M, "attributi": {"Tag": None}, "proprieta": [{"pset": "Pset_WallCommon", "nome": "U", "valore": None, "tipo": "IFCTHERMALTRANSMITTANCEMEASURE"}]}])

    def test_errori(self):
        r, righe = self.confronta({"G2": "forse", "H2": "1.234,5", "J2": 1.5, "K2": "x", "F4": "T1", "E2": "x" * 256, "E3": "#N/D"})
        self.assertEqual((r["errori"], r["cambiano"]), (7, 0))
        motivi = " ".join(x["motivo"] for x in righe)
        for t in ("serve sì o no", "senza punti delle migliaia", "numero intero", "valore solo", "non hanno Tag", "256 caratteri", "errore di Excel"):
            self.assertIn(t, motivi)

    def test_guid(self):
        r, righe = self.confronta({"A3": "AAAAAAAAAAAAAAAAAAAAAA", "A4": M, "E2": "nuovo"})
        self.assertEqual((r["sconosciuti"], r["esempi_sconosciuti"], r["assenti"]), (1, ["AAAAAAAAAAAAAAAAAAAAAA"], 2))
        self.assertEqual([x["esito"] for x in righe], ["errore"])
        self.assertIn("più righe", righe[0]["motivo"])

    def test_colonne_nuove_tolte_e_non_riconosciute(self):
        r, righe = self.confronta({"L1": "Gestione.Verificato", "L2": "sì", "L3": "no", "M1": "Gestione.Data", "M2": datetime(2026, 12, 31), "N1": "appunti", "N2": "x",
                                   "O1": "Gestione.Costo", "O2": 1, "O3": 2.5, "C2": "altro nome"})  # fmt: skip
        self.assertEqual(r["nuove"], [{"campo": "Gestione.Verificato", "tipo": "sì/no"}, {"campo": "Gestione.Data", "tipo": "data"}, {"campo": "Gestione.Costo", "tipo": "numero"}])
        self.assertEqual({x["campo"]: x["dopo"] for x in righe if x["guid"] == M}, {"Gestione.Verificato": True, "Gestione.Data": "2026-12-31", "Gestione.Costo": 1})
        self.assertEqual(len(r["avvisi"]), 2)
        self.assertIn("appunti", r["avvisi"][0])
        libro = load_workbook(io.BytesIO(self.scarica()))
        libro[C.NOME_FOGLIO].delete_cols(6)
        u = io.BytesIO()
        libro.save(u)
        r, righe = C.confronta_foglio(u.getvalue(), "x.xlsx", ELEMENTI, COLONNE, lettura())
        self.assertEqual(righe, [])
        self.assertIn("Codice [Tag]", r["avvisi"][0])

    def test_file_sbagliati(self):
        libro = Workbook()
        libro.active.append(["Nome"])
        libro.active.append(["x"])
        u = io.BytesIO()
        libro.save(u)
        for contenuto, nome, atteso in ((u.getvalue(), "x.xlsx", "GUID"), (b"ciao", "x.xlsx", "leggibile"), (b"ciao", "x.doc", "Formato"),
                                        (self.cambia({"E2": "=1+1"}), "x.xlsx", "formule"), (self.cambia({"F1": "Nome [Name]"}), "x.xlsx", "ripetute")):  # fmt: skip
            with self.assertRaises(C.CorrezioneNonValida, msg=atteso) as e:
                C.confronta_foglio(contenuto, nome, ELEMENTI, COLONNE, lettura())
            self.assertIn(atteso, str(e.exception))

    def test_converti(self):
        for v, t, atteso in (("31/12/2026", "IFCDATE", "2026-12-31"), ("3,5", "IFCREAL", 3.5), (True, "IFCBOOLEAN", True), ("sconosciuto", "IFCLOGICAL", "sconosciuto"),
                             (12.5, "IFCLABEL", "12,5"), ("1e3", "IFCREAL", 1000.0)):  # fmt: skip
            self.assertEqual(C.converti(v, t), atteso)
        for v, t in (("31/02/2026", "IFCDATE"), (0, "IFCPOSITIVELENGTHMEASURE"), (-1, "IFCNONNEGATIVELENGTHMEASURE"), (2, "IFCNORMALISEDRATIOMEASURE"), (True, "IFCREAL"),
                     ("nan", "IFCREAL"), ("1e999", "IFCREAL"), (1, "IFCBOOLEAN"), (True, "IFCLABEL"), (datetime(2026, 1, 1), "IFCREAL")):  # fmt: skip
            with self.assertRaises(ValueError, msg=f"{v} {t}"):
                C.converti(v, t)


class DopoLaScrittura(unittest.TestCase):
    CHIESTE = [{"guid": M, "attributi": {"Name": "N"}, "proprieta": [{"pset": "Dati", "nome": "Reparto", "valore": "B", "tipo": "IFCLABEL"}]}]

    def test_non_chieste(self):
        def r(*campi, guid=M, **k):
            return {"modificati": [{"guid": guid, "classe": "IfcWall", "nome": "Muro", "modifiche": [{"campo": c} for c in campi]}], **k}

        self.assertEqual(C.non_chieste(r("nome", "pset.Dati.Reparto"), self.CHIESTE), [])
        self.assertIn("box", C.non_chieste(r("nome", "box"), self.CHIESTE)[0])
        self.assertIn("nome", C.non_chieste(r("nome", guid=P), self.CHIESTE)[0])
        self.assertIn("in meno", C.non_chieste({"tolti": [{"guid": P, "classe": "IfcDoor", "nome": None}]}, self.CHIESTE)[0])

    def test_non_scritte(self):
        letto = {"elementi": {M: {"attributi": {"Name": "N"}, "proprieta": [{"v": "B"}]}}}
        self.assertEqual(C.non_scritte(letto, self.CHIESTE, [["Dati", "Reparto"]]), [])
        letto["elementi"][M]["proprieta"][0]["v"] = "A"
        self.assertEqual(C.non_scritte(letto, self.CHIESTE, [["Dati", "Reparto"]]), [f"{M}: Dati.Reparto"])

    def test_nota_e_nome(self):
        righe = [{"guid": M, "campo": "Nome [Name]", "esito": "cambia"}, {"guid": P, "campo": "Nome [Name]", "esito": "svuota"}]
        self.assertEqual(C.nota_versione(righe, False, 3, None), "Dati corretti da Excel sulla versione 3: 1 valore di 1 elemento (Nome [Name]).")
        self.assertIn("di cui 1 cancellati. Controllati", C.nota_versione(righe, True, 3, " Controllati "))
        self.assertEqual((C.nome_corretto("a.ifc"), C.nome_corretto("a_corretto.ifc")), ("a_corretto.ifc", "a_corretto.ifc"))


if __name__ == "__main__":
    unittest.main()
