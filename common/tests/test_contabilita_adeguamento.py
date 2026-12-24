"""Procedimento → Prezzi: lettura del file di contabilità nei quattro formati, adeguamento straordinario (L. 199/2025, c. 490), indici TOL.
Dati inventati."""

import io
import unittest
import zipfile
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from openpyxl import Workbook

from common.contabilita import adeguamento as A
from common.contabilita import foglio_lavori as F
from common.contabilita import indici_tol as I
from common.contabilita import xpwe as X

RIGHE = [["Tariffa", "Descrizione dei lavori", "U.M.", "Quantità", "Prezzo unitario", "Importo"],
         ["RER22-A01.001", "Scavo di sbancamento", "mc", 100, 10, 1000], ["RER22-B01.001", "Muratura", "mc", 10, 200.5, 2005],
         ["TOTALE", None, None, None, None, 3005]]  # fmt: skip


def xlsx(righe) -> bytes:
    wb = Workbook()
    for r in righe:
        wb.active.append(r)
    f = io.BytesIO()
    wb.save(f)
    return f.getvalue()


def ods(righe) -> bytes:
    def cella(v):
        if v is None:
            return "<table:table-cell/>"
        if isinstance(v, int | float):
            return f'<table:table-cell office:value-type="float" office:value="{v}"><text:p>{v}</text:p></table:table-cell>'
        return f'<table:table-cell office:value-type="string"><text:p>{v}</text:p></table:table-cell>'

    corpo = "".join(f"<table:table-row>{''.join(map(cella, r))}<table:table-cell table:number-columns-repeated=\"1018\"/></table:table-row>" for r in righe)
    xml = ('<?xml version="1.0"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
           f'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:spreadsheet><table:table table:name="SAL">{corpo}'
           '<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:number-columns-repeated="1024"/></table:table-row>'
           "</table:table></office:spreadsheet></office:body></office:document-content>")  # fmt: skip
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("content.xml", xml)
    return f.getvalue()


def xpwe() -> bytes:
    def e(n, codice, prezzo):
        return X.VoceElenco(n, codice, descrizione=f"Voce {codice}", um="mc", prezzi=[Decimal(prezzo), None, None, None, None])

    return X.scrivi(X.DocumentoXpwe(elenco=[e(1, "RER22-A01.001", "10"), e(2, "RER22-B01.001", "200.50")],
                                    voci=[X.VoceComputo(1, 1, Decimal(100), numero=1), X.VoceComputo(2, 2, Decimal(10), numero=2)]))  # fmt: skip


class File(unittest.TestCase):
    def test_quattro_formati_stesse_righe(self):
        testo = "\n".join(";".join("" if v is None else str(v).replace(".", ",") if isinstance(v, float) else str(v) for v in r) for r in RIGHE)
        for nome, contenuto in (("a.xlsx", xlsx(RIGHE)), ("a.ods", ods(RIGHE)), ("a.csv", testo.encode("cp1252")), ("a.xpwe", xpwe())):
            with self.subTest(nome):
                r = F.leggi(contenuto, nome)
                self.assertEqual([(x["codice"], Decimal(x["quantita"]), Decimal(x["prezzo"])) for x in r["righe"]],
                                 [("RER22-A01.001", 100, 10), ("RER22-B01.001", 10, Decimal("200.5"))])  # fmt: skip
                self.assertEqual(Decimal(r["totale"]), 3005)

    def test_forma_della_stampa(self):
        """Titoli su due righe, numero d'ordine e tariffa nella stessa colonna, misure e SOMMANO."""
        r = F.leggi(xlsx([["Num.Ord. TARIFFA", "DESIGNAZIONE DEI LAVORI", "DIMENSIONI", None, "Quantità", "IMPORTI", None],
                          [None, None, "par.ug.", "lung.", None, "unitario", "TOTALE"], [None, "LAVORI A MISURA", None, None, None, None, None],
                          ["1", "Scavo di sbancamento", None, None, None, None, None], ["A01.001", "in terra", None, None, None, None, None],
                          [None, "lato nord", 2, 10, 20, None, None], [None, "lato sud", 1, 5, 5, None, None], [None, "SOMMANO mc", None, None, 25, 10, 250],
                          ["2", "Muratura", None, None, None, None, None], ["B01.001", None, None, None, None, None, None], [None, "SOMMANO mc", None, None, 2, 100, 200],
                          [None, "Parziale LAVORI A MISURA euro", None, None, None, None, 450]]), "a.xlsx")  # fmt: skip
        self.assertEqual([(x["codice"], x["um"], x["quantita"], x["importo"]) for x in r["righe"]], [("A01.001", "mc", "25", "250.00"), ("B01.001", "mc", "2", "200.00")])
        self.assertIn("in terra", r["righe"][0]["descrizione"])

    def test_colonne_da_abbinare_e_errori(self):
        ignoto = xlsx([["aa", "bb", "cc", "dd"], ["X1", "Voce", 2, 3]])
        self.assertEqual(F.leggi(ignoto, "a.xlsx")["righe"], [])
        r = F.leggi(ignoto, "a.xlsx", {"aa": "codice", "cc": "quantita", "dd": "prezzo"})
        self.assertEqual((r["righe"][0]["codice"], r["righe"][0]["importo"]), ("X1", "6.00"))
        for contenuto, nome in ((b"x", "a.doc"), (b"", "a.csv"), (b"PK\x03\x04rotto", "a.ods"), (b"non un foglio", "a.xlsx"), (b"<x/>", "a.xpwe")):
            with self.subTest(nome), self.assertRaises(F.FileNonValido):
                F.leggi(contenuto, nome)

    def test_importo_diverso_segnalato(self):
        r = F.leggi(xlsx([RIGHE[0], ["A", "x", "m", 2, 10, 25]]), "a.xlsx")
        self.assertTrue(any("non è quantità × prezzo" in a for a in r["avvisi"]))


def voce(id_, codice, prezzo, um="m³", descrizione=""):
    return SimpleNamespace(id=id_, codice=codice, prezzo=Decimal(prezzo), um=um, descrizione=descrizione)


NUOVE = {"RER22-A01.001": voce(1, "RER26-A01.001", "12"), "RER22-B01.001": voce(2, "RER26-B01.001", "190.50")}


def dati(**altri):
    return {"righe": F.leggi(xpwe(), "a.xpwe")["righe"], "offerte_entro": "2022-05-10", "periodo_dal": "2026-01-01", "periodo_al": "2026-06-30", "ribasso": "10", **altri}


def calcola(**altri):
    return A.calcola(dati(**altri), lambda codice, voce_id: NUOVE.get(codice) if voce_id is None else voce(voce_id, "Z", "300"))


class Adeguamento(unittest.TestCase):
    def test_saldo_e_quota(self):
        r = calcola()  # (100×2 − 10×10) = 100 lordi → 90 netti → 80%
        self.assertEqual((r["contratto"], r["aggiornato"], r["differenza"], r["riconosciuto"]), ("2704.50", "2794.50", "90.00", "72.00"))
        self.assertTrue(r["completo"])
        self.assertEqual(calcola(offerte_entro="2021-12-31")["riconosciuto"], "81.00")
        self.assertEqual(calcola(gia_riconosciuto="50")["riconosciuto"], "22.00")
        self.assertEqual(Decimal(calcola(gia_riconosciuto="500")["riconosciuto"]), 0)

    def test_diminuzione_non_riduce_il_corrispettivo(self):
        r = calcola(da_voce=2)
        self.assertEqual((r["differenza"], Decimal(r["riconosciuto"])), ("-90.00", 0))
        self.assertIn("non si riduce", r["messaggio"])

    def test_prezzi_gia_ribassati(self):
        righe = [{**r, "prezzo": str(Decimal(r["prezzo"]) * Decimal("0.9"))} for r in dati()["righe"]]
        self.assertEqual(calcola(righe=righe, prezzi_ribassati=True)["differenza"], "90.00")
        r = A.calcola(dati(righe=righe, prezzi_ribassati=True), lambda *_: None)  # nessuna voce abbinata: differenza zero
        self.assertEqual((Decimal(r["differenza"]), r["conteggi"]["da_abbinare"], r["completo"]), (0, 2, False))

    def test_sicurezza_senza_ribasso(self):
        righe = dati()["righe"]
        righe[0]["sicurezza"] = True
        self.assertEqual(calcola(righe=righe)["differenza"], "110.00")  # 200 senza ribasso − 90

    def test_scelte(self):
        self.assertEqual(calcola(scelte={"2": {"escludi": True}})["differenza"], "180.00")
        self.assertEqual(calcola(scelte={"2": {"prezzo": "200,50"}})["differenza"], "180.00")
        self.assertEqual(calcola(scelte={"2": {"voce_id": 9}})["righe"][1]["stato"], A.ABBINATA)
        NUOVE["RER22-A01.001"].um = "m²"
        try:
            r = calcola()
            self.assertEqual((r["righe"][0]["stato"], r["differenza"]), (A.UM_DIVERSA, "-90.00"))
        finally:
            NUOVE["RER22-A01.001"].um = "m³"

    def test_fuori_ambito(self):
        for x in ({"offerte_entro": "2023-07-01"}, {"offerte_entro": None}, {"periodo_dal": "2025-12-31"}, {"periodo_al": None}, {"periodo_al": "2025-01-01"},
                  {"ribasso": "100"}, {"da_voce": 9}):  # fmt: skip
            with self.subTest(x), self.assertRaises(A.DatiNonValidi):
                calcola(**x)

    def test_copertura(self):
        c = calcola(copertura={"imprevisti": "100", "imprevisti_impegnati": "50"})["copertura"]
        self.assertEqual((c["imprevisti_usabili"], c["basta"], c["reintegro"]), ("50", False, True))
        c = calcola(copertura={"imprevisti": "1000", "ribassi": "100"})["copertura"]
        self.assertEqual((c["imprevisti_usabili"], c["disponibile"], c["basta"], c["reintegro"]), ("700.00", "800.00", True, False))

    def test_importo_del_periodo(self):
        self.assertEqual(A.importo_periodo(dati()["righe"], {"ribasso": "10", "a_voce": 1})["importo"], "900.00")

    def test_regola_della_revisione(self):
        self.assertIsNone(A.regola_revisione(None))
        for giorno, lavori, codice in ((date(2023, 5, 1), True, ""), (date(2024, 5, 1), True, "originario"), (date(2025, 5, 1), True, "lavori"),
                                       (date(2026, 5, 1), True, "lavori"), (date(2026, 5, 1), False, "servizi_forniture")):  # fmt: skip
            self.assertEqual(A.regola_revisione(giorno, lavori)["codice"], codice)


class Tol(unittest.TestCase):
    def test_noti_e_mesi(self):
        self.assertEqual((len(I.NOTI), I.NOTI[14, "2026-09"], I.NOTI[6, "2026-04"]), (120, Decimal("110.7"), Decimal("92.5")))
        for t in ("2026-09", "09/2026", "set-26", "Settembre 2026", date(2026, 9, 1), "2026-09-01"):
            self.assertEqual(I.mese(t), "2026-09", t)
        self.assertIsNone(I.mese("TOL.1"))
        self.assertEqual([I.tol(t) for t in ("TOL.14", "TOL 1 - Opere", "tol_20", "TOL.21", "x")], [14, 1, 20, None, None])

    def test_tre_forme_del_file(self):
        atteso = {(1, "2025-01"): Decimal("101.2"), (1, "2025-02"): Decimal("101.5"), (2, "2025-01"): Decimal("99.0"), (2, "2025-02"): Decimal("99.4")}
        righe = xlsx([["Indici"], ["", "gen-25", "feb-25"], ["TOL.1 Opere edili", 101.2, 101.5], ["TOL.2", 99, 99.4]])
        colonne = ods([["Mese", "TOL.1", "TOL.2"], ["2025-01", 101.2, 99], ["2025-02", 101.5, 99.4]])
        lungo = b"Tipologia;TIME_PERIOD;Osservazione\nTOL.1 x;2025-01;101,2\nTOL.1 x;2025-02;101,5\nTOL.2;2025-01;99\nTOL.2;2025-02;99,4\n"
        for nome, f in (("a.xlsx", righe), ("a.ods", colonne), ("a.csv", lungo)):
            with self.subTest(nome):
                self.assertEqual(I.leggi(f, nome), atteso)
        with self.assertRaises(I.IndiciNonValidi):
            I.leggi(b"a;b\n1;2\n", "a.csv")
        with self.assertRaises(I.IndiciNonValidi):  # indice e variazione percentuale insieme
            I.leggi(lungo + b"TOL.1;2025-01;3,1\n", "a.csv")


if __name__ == "__main__":
    unittest.main()
