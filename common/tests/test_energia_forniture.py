"""Energia, forniture (23/12/2026): riconoscimento e compilazione dei moduli Excel di adesione senza rovinarli (elenchi
a discesa anche «estensione», fogli nascosti, formule, stili, parti del pacchetto), importazione dei contatori e dei
consumi dai fogli dell'ufficio. Tutti i dati sono inventati."""

from __future__ import annotations

import io
import re
import unittest
import warnings
import zipfile
from datetime import date, datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from common.energia import importa as I
from common.energia import importa_forniture as F
from common.energia import moduli_adesione as M
from common.energia.registro import RegolaViolata

# openpyxl avvisa che ignora le convalide «estensione»: qui si controlla che il modulo compilato le conservi
warnings.filterwarnings("ignore", message="Data Validation extension")

POD1, POD2, POD3 = "IT001E00000001", "IT001E00000002", "IT001E00000003"
EST = ('<extLst><ext uri="{CCE6A557-97BC-4b89-ADB6-D9C93CAAB3DF}" xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main">'
       '<x14:dataValidations count="1" xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main"><x14:dataValidation type="list" '
       'allowBlank="1"><x14:formula1><xm:f>%s</xm:f></x14:formula1><xm:sqref>%s</xm:sqref></x14:dataValidation></x14:dataValidations></ext>'
       '</extLst></worksheet>')  # fmt: skip


def _byte(wb: Workbook, estensioni: dict[str, tuple[str, str]] | None = None) -> bytes:
    """Il file, con gli elenchi a discesa «estensione» che openpyxl non sa scrivere: foglio → (elenco, celle)."""
    b = io.BytesIO()
    wb.save(b)
    if not estensioni:
        return b.getvalue()
    uscita = io.BytesIO()
    with zipfile.ZipFile(b) as z, zipfile.ZipFile(uscita, "w") as w:
        for n in z.namelist():
            t = z.read(n)
            for foglio, (elenco, celle) in estensioni.items():
                if n == f"xl/worksheets/sheet{wb.sheetnames.index(foglio) + 1}.xml":
                    t = t.replace(b"</worksheet>", (EST % (elenco, celle)).encode())
            w.writestr(n, t)
    return uscita.getvalue()


def modulo_elettrico(righe: int = 2) -> bytes:
    """Modulo senza istruzioni, con le sezioni sopra le intestazioni, i dati dell'ente in un altro foglio, un elenco
    con un nome definito e uno «estensione», il totale in testa e un foglio nascosto."""
    wb = Workbook()
    e = wb.active
    e.title = "Dati Ente"
    for i, (a, b) in enumerate((("Ragione Sociale:", "Vecchio nome"), ("Codice Fiscale:", None), ("Provincia sede legale:", "BO")), start=2):
        e.cell(i, 1, a)
        e.cell(i, 2, b)
    f = wb.create_sheet("Forniture")
    f["B1"], f["B2"] = "Quantitativo stimato", "=SUM(J7:J700)"
    f["A5"], f["D5"], f["K5"], f["Q5"] = "COMMITTENTE", "DATI TECNICI", "INDIRIZZO PUNTO DI FORNITURA", "INTESTAZIONE DELLA FATTURA"
    titoli = ["Ragione Sociale", "P.IVA", "CODICE FISCALE", "POD", "MERCATO", "TENSIONE DI CONSEGNA (V)", "POT. IMPEGNATA (KW)",
              "POT. DISPONIBILE (KW)", "DATA RICHIESTA DI ATTIVAZIONE DELLA FORNITURA", "Quantitativo Stimato annuo (kWh)", "TOPONIMO",
              "INDIRIZZO", "CIVICO", "CAP", "LOCALITÀ", "PROVINCIA", "INDIRIZZO", "CAP", "ACCISE", "ALIQUOTA IVA", "OPZIONE VERDE"]  # fmt: skip
    for j, t in enumerate(titoli, start=1):
        c = f.cell(6, j, t)
        c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor="FFCC00")
    for r in range(7, 7 + righe):
        dati = ["Vecchio nome", 1234567890, 1234567890, f"IT001E1000000{r}", "LIBERO", 380, 10, 10, datetime(2026, 1, 1), 5000, "VIA",
                "VECCHIA", 1, 40100, "BOLOGNA", "BO", "VIA SEDE 1", 40100, "NO", 22, "si"]  # fmt: skip
        for j, v in enumerate(dati, start=1):
            f.cell(r, j, v)
        f.cell(r, 9).number_format = "dd/mm/yyyy"
        f.cell(r, 25, "appunto dell'anno prima")
    c = wb.create_sheet("codici")
    c.sheet_state = "hidden"
    for i, (a, b) in enumerate((("SI", "Ordinarie"), ("NO", "Agevolate")), start=2):
        c.cell(i, 1, a)
        c.cell(i, 2, b)
    wb.defined_names["risposta"] = DefinedName("risposta", attr_text="codici!$A$2:$A$3")
    dv = DataValidation(type="list", formula1="risposta", allow_blank=True)
    dv.add("U7:U1000")
    f.add_data_validation(dv)
    return _byte(wb, {"Forniture": ("codici!$B$2:$B$3", "S7:S1000")})


def modulo_gas() -> bytes:
    """Modulo con la riga delle istruzioni, la numerazione (3 posti), formule CERCA.VERT, date come testo in un elenco
    e il blocco dell'ordine sopra la tabella."""
    wb = Workbook()
    f = wb.active
    f.title = "Ordinativo"
    for j, (t, o, v) in enumerate((("NUMERO ORDINE", "Obbligatorio", None), ("LOTTO", "Non modificare", 7),
                                   ("QUANTITA' ORDINATA (smc)", "CALCOLO AUTOMATICO", "=SUM(L13:L15)"),
                                   ("SOGGETTO GIURIDICO", "Obbligatorio - Scelta da elenco", None)), start=2):  # fmt: skip
        f.cell(4, j, t)
        f.cell(5, j, o)
        f.cell(6, j, v)
    f["B10"], f["N10"] = "DATI INDIRIZZO FORNITURA", "INTESTAZIONE FATTURA"
    titoli = [("PDR", "Obbligatorio"), ("REMI", "Obbligatorio"), ("TOPONIMO", "Obbligatorio"), ("INDIRIZZO", "Obbligatorio"),
              ("NUMERO CIVICO", "Obbligatorio"), ("COMUNE", "Obbligatorio"), ("PROVINCIA", "Obbligatorio - automatico"),
              ("DATA INIZIO FORNITURA", "Obbligatorio"), ("CATEGORIA D'USO", "Obbligatorio"), ("MATRICOLA CORRETTORE", "Obbligatorio solo se presente"),
              ("CONSUMO ANNUO STIMATO (SMC)", "Obbligatorio - Numerico"), ("AGEVOLAZIONE ACCISE", "Obbligatorio"),
              ("INDIRIZZO", "Obbligatorio"), ("TRATTAMENTO IVA", "Obbligatorio"), ("NOTE", "Facoltativo")]  # fmt: skip
    for j, (t, o) in enumerate(titoli, start=2):
        f.cell(11, j, t)
        f.cell(12, j, o)
    for i in range(3):
        f.cell(13 + i, 1, str(i + 1))
        f.cell(13 + i, 8, f"=VLOOKUP(G{13 + i},Comuni!$A:$B,2,0)")
    comuni = wb.create_sheet("Comuni")
    for r in (("FORLI'", "FC"), ("BOLOGNA", "BO")):
        comuni.append(r)
    for voci, celle in (("01/01/2027,01/02/2027", "I13:I15"), ("NO,SI (Modulo accise)", "M13:M15"), ("22,10 (Modulo iva)", "O13:O15"),
                        ("C1 - Riscaldamento;,C2 - Cottura cibi", "J13:J15")):  # fmt: skip
        dv = DataValidation(type="list", formula1=f'"{voci}"')
        dv.add(celle)
        f.add_data_validation(dv)
    dv = DataValidation(type="textLength", operator="equal", formula1="14")
    dv.add("B13:B15")
    f.add_data_validation(dv)
    return _byte(wb, {"Ordinativo": ("Comuni!$A$1:$A$2", "G13:G15")})


def punto(codice: str, **altro) -> M.Punto:
    return M.Punto(codice, {"codice": codice, "toponimo": "Via", "indirizzo": "di Prova", "civico": "3/A", "cap": "01234",
                            "comune": "Bologna", "provincia": "BO", "consumo_annuo": 12000, **altro})  # fmt: skip


COMUNI = {"ente.nome": "Ente di prova", "ente.codice_fiscale": "01234567890", "ente.partita_iva": "01234567890",
          "ente.toponimo": "Via", "ente.indirizzo": "Grande", "ente.civico": "9", "ente.cap": "40100",
          "data_inizio": date(2027, 1, 1), "numero_ordine": "ORD-5", "lotto": "2"}  # fmt: skip


class ModuloElettrico(unittest.TestCase):
    def setUp(self):
        self.origine = modulo_elettrico()
        self.m = M.Modulo(self.origine)

    def test_riconoscimento(self):
        d = self.m.descrivi()
        self.assertEqual((d["foglio"], d["riga_intestazioni"], d["prima_riga"], d["tipo_codice"], d["punti_presenti"]),
                         ("Forniture", 6, 7, "POD", 2))  # fmt: skip
        self.assertEqual(d["capienza"], 694)  # fin dove arriva il totale in testa
        campi = {c["colonna"]: c["campo"] for c in d["colonne"]}
        self.assertEqual([campi[k] for k in "ABDFJLQ"], ["ente.nome", "ente.partita_iva", "codice", "tensione_v", "consumo_annuo",
                                                         "indirizzo", "ente.indirizzo"])  # fmt: skip
        col = {c["colonna"]: c for c in d["colonne"]}
        self.assertEqual((col["E"]["campo"], col["E"]["suggerito"]), (None, "LIBERO"))  # valore uguale nel modulo dell'anno prima
        self.assertEqual((col["B"]["suggerito"], col["R"]["suggerito"]), ("01234567890", "40100"))  # zeri persi da Excel
        self.assertIsNone(col["O"]["suggerito"])  # un dato del punto non si propone, anche se è uguale in tutte le righe
        self.assertEqual(col["S"]["opzioni"], ["Ordinarie", "Agevolate"])  # elenco «estensione» da un foglio nascosto
        self.assertEqual({t["cella"]: t["campo"] for t in d["testata"]},
                         {"B2": "ente.nome", "B3": "ente.codice_fiscale", "B4": "ente.provincia"})  # fmt: skip

    def test_compilazione_senza_rovinare_il_file(self):
        valori = {c.chiave: c.suggerito for c in self.m.int.colonne.values() if c.suggerito is not None}
        e = self.m.compila([punto(POD1, tensione_v=15000, potenza_impegnata_kw=100.5, potenza_disponibile_kw=110, accise="Agevolate",
                                  aliquota_iva=10), punto(POD2, tensione_v=380, potenza_impegnata_kw=5, potenza_disponibile_kw=5),
                            punto(POD3, potenza_impegnata_kw=5, potenza_disponibile_kw=5, accise="Ordinarie")], COMUNI, valori=valori)  # fmt: skip
        w = load_workbook(io.BytesIO(e.contenuto))
        f = w["Forniture"]
        r7 = [f.cell(7, j).value for j in range(1, 22)]
        self.assertEqual(r7, ["Ente di prova", "01234567890", "01234567890", POD1, "LIBERO", 15000, 100.5, 110, datetime(2027, 1, 1), 12000,
                              "Via", "di Prova", "3/A", "01234", "Bologna", "BO", "Via Grande 9", "40100", "Agevolate", 10, "SI"])  # fmt: skip
        self.assertEqual(f["S8"].value, "Ordinarie")  # il «NO» dell'anno prima, scritto come vuole l'elenco
        self.assertEqual([f[f"D{r}"].value for r in (7, 8, 9, 10)], [POD1, POD2, POD3, None])
        self.assertIsNone(f["Y7"].value)  # gli appunti dell'anno prima erano di altri punti
        self.assertEqual(f["I9"].number_format, f["I7"].number_format)  # riga in più: stessi stili della prima
        self.assertEqual([(x["colonna"], x["quanti"], x["punti"]) for x in e.mancanti], [("F", 1, [POD3])])
        self.assertIn("Tolti i 2 punti", e.avvisi[0])
        self.assertEqual((w["Dati Ente"]["B2"].value, w["Dati Ente"]["B3"].value, w["Dati Ente"]["B4"].value),
                         ("Ente di prova", "01234567890", "BO"))  # fmt: skip
        # formattazione, formule, foglio nascosto, nomi definiti
        self.assertEqual((f["A6"].font.b, f["A6"].fill.fgColor.rgb, f["B2"].value), (True, "00FFCC00", "=SUM(J7:J700)"))
        self.assertEqual((w["codici"].sheet_state, w.defined_names["risposta"].attr_text), ("hidden", "codici!$A$2:$A$3"))
        with zipfile.ZipFile(io.BytesIO(self.origine)) as a, zipfile.ZipFile(io.BytesIO(e.contenuto)) as b:
            self.assertEqual(a.namelist(), b.namelist())
            cambiate = {n for n in a.namelist() if a.read(n) != b.read(n)}
            self.assertEqual(cambiate, {"xl/workbook.xml", "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"})
            foglio = b.read("xl/worksheets/sheet2.xml").decode()
            self.assertIn("codici!$B$2:$B$3</xm:f>", foglio)  # elenco «estensione» conservato
            self.assertIn('fullCalcOnLoad="1"', b.read("xl/workbook.xml").decode())
            self.assertEqual(re.findall(r"<c r=\"B2\"[^>]*><f>[^<]*</f></c>", foglio)[0].count("<v>"), 0)

    def test_valore_fuori_dall_elenco_non_si_scrive(self):
        e = self.m.compila([punto(POD1, accise="Dimezzate")], COMUNI)
        self.assertIsNone(load_workbook(io.BytesIO(e.contenuto))["Forniture"]["S7"].value)
        self.assertTrue(any("«Dimezzate» non è fra le voci" in a for a in e.avvisi))
        self.assertIn("S", [x["colonna"] for x in e.mancanti])

    def test_campo_scelto_dall_utente_e_troppi_punti(self):
        chiave = next(c.chiave for c in self.m.int.colonne.values() if c.intestazione == "MERCATO")
        e = self.m.compila([punto(POD1, uso="CAR")], COMUNI, campi={chiave: "uso"})
        self.assertEqual(load_workbook(io.BytesIO(e.contenuto))["Forniture"]["E7"].value, "CAR")
        with self.assertRaisesRegex(M.ModuloNonValido, "posto per 694 punti"):
            M.Modulo(self.origine).compila([punto(f"IT001E{i:08d}") for i in range(695)], COMUNI)

    def test_un_punto_non_esce_due_volte(self):
        e = self.m.compila([punto(POD1), punto(POD2), punto(POD1 + "7"), punto(POD1.lower())], COMUNI)
        f = load_workbook(io.BytesIO(e.contenuto))["Forniture"]
        self.assertEqual([f[f"D{r}"].value for r in range(7, 11)], [POD1, POD2, None, None])
        self.assertEqual((e.punti, e.avvisi[0]), (2, "2 punti ripetuti fra quelli scelti: scritti una volta sola"))

    def test_file_non_valido(self):
        with self.assertRaisesRegex(M.ModuloNonValido, "xlsx"):
            M.Modulo(b"non e' un file")
        vuoto = Workbook()
        vuoto.active.append(["POD", "Consumi"])
        with self.assertRaisesRegex(M.ModuloNonValido, "Nessun foglio"):
            M.Modulo(_byte(vuoto))


class ModuloGas(unittest.TestCase):
    def test_istruzioni_formule_e_ordine(self):
        m = M.Modulo(modulo_gas())
        d = m.descrivi()
        self.assertEqual((d["prima_riga"], d["capienza"], d["tipo_codice"]), (13, 3, "PDR"))
        col = {c["colonna"]: c for c in d["colonne"]}
        self.assertEqual((col["K"]["obbligatoria"], col["K"]["condizione"]), (False, "Obbligatorio solo se presente"))
        self.assertTrue(col["H"]["formula"] and col["B"]["obbligatoria"] and not col["P"]["obbligatoria"])
        pdr = "00000000000012"
        e = m.compila([punto(pdr, comune="Forlì", categoria_uso="C1 - Riscaldamento ambienti", accise="Agevolate", aliquota_iva=10,
                             remi="34600000"), punto("123", comune="Atlantide", accise="Ordinarie")], COMUNI)  # fmt: skip
        f = load_workbook(io.BytesIO(e.contenuto))["Ordinativo"]
        self.assertEqual([f[f"{c}13"].value for c in "ABGHIJLMO"], ["1", pdr, "FORLI'", "=VLOOKUP(G13,Comuni!$A:$B,2,0)", "01/01/2027",
                         "C1 - Riscaldamento;", 12000, "SI (Modulo accise)", "10 (Modulo iva)"])  # fmt: skip
        self.assertEqual((f["B6"].value, f["C6"].value, f["D6"].value), ("ORD-5", 7, "=SUM(L13:L15)"))  # «Non modificare» resta
        self.assertEqual(f["A15"].value, "3")
        mancanti = {x["colonna"]: x["quanti"] for x in e.mancanti}
        self.assertEqual(mancanti, {"C": 1, "G": 1, "J": 1, "O": 1, "E6": 1})
        self.assertTrue(any("«123» deve avere 14 caratteri" in a for a in e.avvisi))

    def test_formula_verso_un_altro_file(self):
        """Residuo di un copia e incolla: al posto della formula rotta si scrive il dato, e calcChain si toglie."""
        wb = load_workbook(io.BytesIO(modulo_gas()))
        f = wb["Ordinativo"]
        f["B13"], f["H13"] = "00000000000099", "=VLOOKUP(G13,'[1]Comuni'!$A:$B,2,0)"
        for r in (14, 15):
            f[f"H{r}"] = None
        e = M.Modulo(_byte(wb)).compila([punto("00000000000012", comune="Bologna")], COMUNI)
        self.assertEqual(load_workbook(io.BytesIO(e.contenuto))["Ordinativo"]["H13"].value, "BO")

    def test_formule_condivise(self):
        """Excel scrive le formule uguali una volta sola: scrivere sulla prima cella non deve rompere le altre."""
        origine = modulo_gas()
        uscita = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(origine)) as z, zipfile.ZipFile(uscita, "w") as w:
            for n in z.namelist():
                t = z.read(n).decode() if n.endswith("sheet1.xml") else z.read(n)
                if isinstance(t, str):
                    f = "<f>VLOOKUP(G%d,Comuni!$A:$B,2,0)</f>"
                    t = t.replace(f % 13, '<f t="shared" ref="H13:H15" si="0">VLOOKUP(G13,Comuni!$A:$B,2,0)</f>')
                    t = t.replace(f % 14, '<f t="shared" si="0"/>').replace(f % 15, '<f t="shared" si="0"/>')
                    self.assertEqual(t.count('t="shared"'), 3)
                w.writestr(n, t)
        e = M.Modulo(uscita.getvalue()).compila([punto("00000000000012")], COMUNI)
        with zipfile.ZipFile(io.BytesIO(e.contenuto)) as z:
            t = z.read("xl/worksheets/sheet1.xml").decode()
        self.assertNotIn("shared", t)
        for r in (13, 14, 15):
            self.assertIn(f"<f>VLOOKUP(G{r},Comuni!$A:$B,2,0)</f>", t)

    def test_voci_degli_elenchi(self):
        s = M.scegli_voce
        distributori = ["001 - 01234567890 - ALFA S.P.A.", "002 - 01234567891 - BETA SRL"]
        self.assertEqual(s(distributori, "distributore", "Alfa"), distributori[0])
        self.assertEqual(s(["Gamma Energia S.p.A."], "fornitore", "GAMMA ENERGIA"), "Gamma Energia S.p.A.")
        self.assertIsNone(s(["Gamma Energia S.p.A."], "fornitore", "Gamma"))
        self.assertEqual([s(["AT", "MT", "BT"], "tensione_v", v) for v in (220, 15000, 132000)], ["BT", "MT", "AT"])
        self.assertEqual((s(["SI", "NO"], "trifase", True), s(["Si", "No"], "cogeneratore", False)), ("SI", "No"))
        self.assertEqual(s([0, 10, 22], "aliquota_iva", 22), 22)
        self.assertEqual(s(["Lotto1", "Lotto2"], "lotto", "2"), "Lotto2")


class Importatori(unittest.TestCase):
    def _fogli(self):
        return {
            "POD": [["AOO", None, "POD", "Indirizzo forn", "Comune Fornitura", "MT", "Pimp", "Pdisp", "V", "SEDE"],
                    ["X", None, "it001e00000001", "VIALE Rossi, 12", "Prova", "MT", 100.0, 120.0, 15000.0, "1ABC"],
                    ["X", None, "in attivazione", "VIA Verdi", "Prova", "bT", None, None, None, "1ABC"],
                    [None] * 10],
            "PDR": [["AOO", None, "PdR", "Indirizzo Fornitura", "Comune", "CAR", "REMI", "SEDE"],
                    ["X", None, 123456789.0, "Via Rossi, Snc", "Prova", "CAR", "34600000", "1ABC"],
                    ["X", None, "00000123456789", "Via Rossi", "Prova", "se", None, "1DEF"]],
            "acqua": [["COD", "Contratto", "Servizio", "Matricola contatore", "Descrizione categoria tariffa", "Data cessazione contratto",
                       "M3 anno 2021", "M3 anno 2022", "Fatturato € anno 2022", "CAP"],
                      ["1ABC", 3010000001.0, "Acqua", "M1", "Utenza civile - Uso Antincendio", datetime(9999, 12, 31), 42.0, None, "#N/A", 1234.0],
                      ["1ABC", 3010000002.0, "Acqua", "M2", "Uso diverso", datetime(2022, 5, 1), None, 7.0, 10.5, "40100"]],
            "elet": [["Ordina", "Anno Fattura", "POD", "Indirizzo forn", "Comune Fornitura", "Consumi(k Wh) F0", "Consumi(k Wh) F1",
                      "Consumi(k Wh) F2", "Consumi(k Wh) F3", "Totale (€)", "Picco di Potenza(k W)"],
                     ["IT001E00000001-2022-1-3", 2022.0, "IT001E00000001", "", "", 0.0, 10.0, 20.0, 30.0, 100.0, 8.0],
                     ["IT001E00000001-2022-1-3", 2022.0, "IT001E00000001", "", "", 0.0, 1.0, 2.0, 3.0, 5.0, 9.0],
                     ["IT001E00000001-2022-0-3", 2022.0, "IT001E00000001", "", "", 0.0, 10.0, 20.0, 30.0, -4.0, None],
                     ["IT001E00000009-2022-1-1", 2022.0, "IT001E00000009", "Via Nuova 5", "Prova", 0.0, 1.0, 1.0, 1.0, 1.0, None],
                     ["totale", None, None, None, None, None, None, None, None, 1.0, None]],
            "se": [["chiave", "Anno", "Contratto", "Indirizzo fornitura", "Comune", "PdR", "gennaio", "febbraio", "marzo", "aprile", "maggio",
                    "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"],
                   ["", 2025.0, "X", "Via Rossi", "Prova", "00000123456789", *[10.0] * 11, "n.d."]],
        }  # fmt: skip

    def test_contatori_dal_foglio_dei_consumi(self):
        fogli = self._fogli()
        self.assertEqual([x.codice for x in F.IMPORTATORI if x.riconosce(fogli)], ["contatori_consumi"])
        righe = {(r.valori["vettore"], r.valori["codice"]): r for r in F.IMPORTATORI[0].leggi(fogli)}
        self.assertEqual({k[1] for k in righe}, {POD1, None, "00000123456789", "IT001E00000009", "3010000001", "3010000002"})
        v = righe[("Energia elettrica", POD1)].valori
        self.assertEqual((v["toponimo"], v["indirizzo"], v["civico"], v["tensione_v"], v["sede_codice"]), ("Viale", "Rossi", "12", 15000, "1ABC"))
        self.assertIn("non valido", righe[("Energia elettrica", None)].avvisi[0])
        gas = righe[("Gas", "00000123456789")]
        self.assertEqual((gas.valori["uso"], gas.valori["cogeneratore"], gas.valori["civico"]), ("CAR", True, "Snc"))
        self.assertIn("Errore nel file: PDR 00000123456789 ripetuto in PDR riga 3", gas.avvisi[0])
        self.assertIn("valori diversi in: sede_codice, uso", gas.avvisi[0])
        self.assertIn("sede da indicare", righe[("Energia elettrica", "IT001E00000009")].avvisi[0])
        a, b = righe[("Acqua", "3010000001")].valori, righe[("Acqua", "3010000002")].valori
        self.assertEqual((a["stato"], a["uso"], a["cap"], "data_cessazione" in a), ("attivo", "Uso Antincendio", "01234", False))
        self.assertEqual((b["stato"], b["data_cessazione"]), ("cessato", datetime(2022, 5, 1)))

    def test_consumi(self):
        c = F.leggi_consumi(self._fogli())
        r = {(x.codice, x.anno, x.mese): x.valori for x in c.righe}
        # due righe di consumo si sommano; la nota di credito (tipo 0) conta solo nel costo
        self.assertEqual(r[(POD1, 2022, 3)], {"f1": 11.0, "f2": 22.0, "f3": 33.0, "potenza_max": 9.0, "costo": 101.0, "consumo": 66.0})
        self.assertEqual(r[("3010000001", 2021, 0)], {"consumo": 42.0})  # 42 è un consumo: il dato mancante è #N/D
        self.assertNotIn(("3010000001", 2022, 0), r)
        self.assertEqual(r[("3010000002", 2022, 0)], {"consumo": 7.0, "costo": 10.5})
        self.assertEqual(sum(k[0] == "00000123456789" for k in r), 11)
        self.assertEqual(len(c.avvisi), 4)

    def test_teleriscaldamento(self):
        def r(chiave, tipo, ann, consumo=None, costo=None, totale=None):
            a, m = (int(x) for x in chiave.split("-")[:2])
            return [chiave, "F1", tipo, None, None, datetime(a, m, 1) if tipo != "Totale" else None, ann, consumo, costo, totale]

        fogli = {"TLR": [
            ["Ordina per n. fattura, C, mese", "fattura", "tipo", "data", "scadenza", "mese", "Ann", "consumi", "€ parziale", "€ totale"],
            r("2024-1-C-1", "C", 1.0, 1000.0, 100.5), r("2024-1-F-1", "F", 1.0, 50.0, 5.0), r("2024-1-V-1", "V", 1.0, 70.0, 7.0, 112.5),
            r("1900-1-Totale-1", "Totale", 1.0, totale=112.5), r("1900-1-Totale-", "Totale", None, totale=1.0),
            r("2024-1-E-1", "E", 1.0, 9999.0, 999.0), r("2024-2-E-1", "E", 1.0, 1.0, 1.0),
            r("2024-2-C-0", "C", 0.0, 800.0, 80.0), r("2024-2-C-0", "C", 0.0, 800.0, None, -80.0), r("2024-2-C-1", "C", 1.0, 900.0, 90.0),
            r("2024-1-V-1", "V", 1.0, None, -2.0), r("2024-2-F-1", "F", 1.0, 10.0, 1.0), r("2024-2-F-1", "F", 1.0, 20.0, 2.0),
            r("2026-3-C-1", "C", 1.0), [None, None, None, None, None, None, None, None, -5.0, None],
        ]}  # fmt: skip
        self.assertEqual([x.codice for x in F.IMPORTATORI if x.riconosce(fogli)], ["contatori_consumi"])
        punti = F.IMPORTATORI[0].leggi(fogli)
        self.assertEqual([(x.valori["vettore"], x.valori["codice"]) for x in punti],
                         [("Teleriscaldamento", "TLR-CALDO"), ("Teleraffrescamento", "TLR-FREDDO"), ("Vapore", "TLR-VAPORE")])  # fmt: skip
        self.assertEqual({x.valori["sede_codice"] for x in punti}, {F.RIF_TLR})  # la sede si abbina nella finestra
        c = F.leggi_consumi(fogli)
        self.assertEqual({(x.codice, x.anno, x.mese): x.valori for x in c.righe}, {
            ("TLR-CALDO", 2024, 1): {"consumo": 1000.0, "costo": 100.5}, ("TLR-CALDO", 2024, 2): {"consumo": 900.0, "costo": 90.0},
            ("TLR-FREDDO", 2024, 1): {"consumo": 50.0, "costo": 5.0}, ("TLR-FREDDO", 2024, 2): {"consumo": 30.0, "costo": 3.0},
            ("TLR-VAPORE", 2024, 1): {"consumo": 70.0, "costo": 5.0}})  # una nota di credito conta solo nel costo
        avvisi = " | ".join(c.avvisi)
        for atteso in ("2 righe di energia elettrica", "2 righe annullate", "1 righe senza ancora", "1 righe senza un tipo", "teleraffrescamento 02/2024"):
            self.assertIn(atteso, avvisi)

    def test_contatori_da_un_modulo_e_dalle_agevolazioni(self):
        fogli = I.leggi_fogli(modulo_elettrico(), "m.xlsx")
        self.assertEqual([x.codice for x in F.IMPORTATORI if x.riconosce(fogli)], ["contatori_moduli"])
        righe = F.IMPORTATORI[1].leggi(fogli)
        self.assertEqual(len(righe), 2)
        v = righe[0].valori
        self.assertEqual((v["codice"], v["cap"], v["tensione_v"], v["accise"], v["aliquota_iva"], v["indirizzo"], v["consumo_annuo"]),
                         ("IT001E10000007", "40100", 380, "Ordinarie", 22, "VECCHIA", 5000.0))  # fmt: skip
        titoli = ["N ", "CODICE PDR (Obbligatorio)", "UBICAZIONE", "ATTIVITÀ ESERCITATA NEL SITO (descrivere)"]
        iva = {"F": [["RICHIESTA ALIQUOTA IVA"], titoli, [1.0, 12.0, "Via X", "Cura"], [2.0, None, None, None]]}
        accise = {"F": [["RICHIESTA ACCISA"], [*titoli, "LICENZA", "AGENZIA DOGANE"], [1.0, "00000000000012", "Via X", "Cura", "L1", "Prova"]]}
        self.assertEqual([x.codice for x in F.IMPORTATORI if x.riconosce(iva)], ["contatori_agevolazioni"])
        a, b = F.IMPORTATORI[2].leggi(iva), F.IMPORTATORI[2].leggi(accise)
        self.assertEqual((len(a), a[0].valori["aliquota_iva"], "accise" in a[0].valori), (1, 10, False))
        self.assertEqual((b[0].valori["codice"], b[0].valori["accise"], b[0].valori["licenza"], "aliquota_iva" in b[0].valori),
                         ("00000000000012", "Agevolate", "L1", False))  # fmt: skip

    def test_indirizzi(self):
        for testo, atteso in (("Via Roma 12/A", ("Via", "Roma", "12/A")), ("P.zza Dante n. 5", ("Piazza", "Dante", "5")),
                              ("Via XXIV Maggio, 7", ("Via", "XXIV Maggio", "7")), ("Ospedale", (None, "Ospedale", None))):  # fmt: skip
            x = F.separa_indirizzo(testo)
            self.assertEqual((x["toponimo"], x["indirizzo"], x["civico"]), atteso)

    def test_codice_del_punto(self):
        from common.energia.forniture import codice_punto

        self.assertEqual(codice_punto("Energia elettrica", " it001e 00000001"), POD1)
        self.assertEqual(codice_punto("Gas", "12"), "00000000000012")
        self.assertEqual(codice_punto("Acqua", " A/1 "), "A/1")
        with self.assertRaises(RegolaViolata):
            codice_punto("Energia elettrica", "00000000000012")


if __name__ == "__main__":
    unittest.main()
