"""Elenco dei RUP in più formati (common/contratti/rup_formati.py): riconoscimento dal contenuto
(non dall'estensione), .docx, .odt, .xlsx (openpyxl, se installato), .ods costruito a mano, CSV con
separatore ; , e tabulazione in UTF-8 (con e senza BOM) e Windows-1252, intestazione non sulla
prima riga, sinonimi delle colonne, data numerica di Excel, cella con il testo discorsivo,
intestazione mancante, vecchi .doc/.xls da convertire. Dati inventati.

    python -m unittest common.tests.test_rup_formati
"""

from __future__ import annotations

import importlib.util
import io
import unittest
import zipfile
from datetime import date
from xml.sax.saxutils import escape

from common.contratti import rup_formati as rf
from common.contratti import rup_import as ri
from common.tests.test_rup_import import CF_BIANCHI, CF_ROSSI, PARAGRAFI, docx

OGGI = date(2026, 12, 8)
INTESTAZIONE = ["Titolo", "Cognome", "Nome", "Sesso", "Luogo di nascita", "Data di nascita", "C.F.", "U.O.", "E-mail"]
RIGHE = [
    ["Ing.", "Rossi", "Mario", "M", "Forlì", "01/03/1970", CF_ROSSI, "U.O. Attività tecniche", "mario.rossi@esempio.it"],
    ["Dott.ssa", "Bianchi", "Giulia", "F", "Ravenna", "1 gennaio 1980", CF_BIANCHI, "l’U.O. Progettazione", ""],
]


def csv_bytes(sep: str, codifica: str, bom: bool = False) -> bytes:
    righe = [["Elenco aggiornato al 1/12/2026"], [], INTESTAZIONE, *RIGHE]
    testo = "\r\n".join(sep.join(c for c in r) for r in righe) + "\r\n"
    return (b"\xef\xbb\xbf" if bom else b"") + testo.encode(codifica)


def odf(mimetype: str, corpo: str) -> bytes:
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
           'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
           'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
           f'office:version="1.3"><office:body>{corpo}</office:body></office:document-content>')  # fmt: skip
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), mimetype)
        z.writestr("content.xml", xml)
    return buffer.getvalue()


def odt(paragrafi: list) -> bytes:
    testi = ["".join(p) if isinstance(p, list) else p for p in paragrafi]
    corpo = "".join(f"<text:p>{escape(p).replace(chr(10), '<text:line-break/>')}</text:p>" for p in testi)
    return odf("application/vnd.oasis.opendocument.text", f"<office:text>{corpo}</office:text>")


def ods(righe: list[list]) -> bytes:
    def cella(v):
        if isinstance(v, date):
            return f'<table:table-cell office:value-type="date" office:date-value="{v.isoformat()}"><text:p>x</text:p></table:table-cell>'
        if v in (None, ""):
            return "<table:table-cell/>"
        return f'<table:table-cell office:value-type="string"><text:p>{escape(str(v))}</text:p></table:table-cell>'

    corpo = "".join(f"<table:table-row>{''.join(cella(v) for v in r)}"
                    '<table:table-cell table:number-columns-repeated="1000"/></table:table-row>' for r in righe)  # fmt: skip
    corpo += '<table:table-row table:number-rows-repeated="1048000"><table:table-cell/></table:table-row>'
    return odf("application/vnd.oasis.opendocument.spreadsheet",
               f'<office:spreadsheet><table:table table:name="RUP">{corpo}</table:table></office:spreadsheet>')


class Riconoscimento(unittest.TestCase):
    def test_dal_contenuto_non_dall_estensione(self):
        self.assertEqual(rf.riconosci(docx(["x"]), "elenco.xlsx"), rf.DOCX)
        self.assertEqual(rf.riconosci(odt(["x"]), "elenco"), rf.ODT)
        self.assertEqual(rf.riconosci(ods([["a"]]), "elenco.docx"), rf.ODS)
        self.assertEqual(rf.riconosci(csv_bytes(";", "utf-8"), "elenco.docx"), rf.CSV)
        self.assertEqual(rf.riconosci("Il sottoscritto Mario Rossi, nato a Forlì".encode(), "x.csv"), rf.TESTO)
        ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100
        self.assertEqual(rf.riconosci(ole + "WordDocument".encode("utf-16-le"), "x"), rf.DOC)
        self.assertEqual(rf.riconosci(ole + "Workbook".encode("utf-16-le"), "x"), rf.XLS)
        with self.assertRaises(rf.DaConvertire):
            rf.leggi(ole + "WordDocument".encode("utf-16-le"), "x.doc")
        with self.assertRaises(ri.ErroreDocumento):
            rf.riconosci(b"%PDF-1.7 ...", "x.pdf")


class Testo(unittest.TestCase):
    def test_docx_e_odt_con_lo_stesso_lettore(self):
        a = rf.leggi(docx(PARAGRAFI), "a.docx", oggi=OGGI)
        b = rf.leggi(odt(PARAGRAFI), "b.odt", oggi=OGGI)
        self.assertEqual((a.formato, b.formato), (rf.DOCX, rf.ODT))
        chiave = [(c.stato, c.nome, c.cognome, c.codice_fiscale, c.data_nascita) for c in a.candidati]
        self.assertEqual(chiave, [(c.stato, c.nome, c.cognome, c.codice_fiscale, c.data_nascita) for c in b.candidati])
        self.assertEqual(sum(c.stato == ri.RICONOSCIUTO for c in b.candidati), 4)


class Tabellari(unittest.TestCase):
    def _controlla(self, lettura, formato):
        self.assertEqual(lettura.formato, formato)
        self.assertEqual(lettura.riga_intestazione, 3)
        campi = {c["intestazione"]: c["campo"] for c in lettura.colonne}
        self.assertEqual(campi["C.F."], "codice_fiscale")
        self.assertEqual(campi["U.O."], "unita_operativa")
        self.assertEqual(campi["Sesso"], "forma")
        self.assertEqual(campi["E-mail"], "email")
        prima, rossi, bianchi = lettura.candidati
        self.assertEqual(prima.stato, ri.NON_RICONOSCIUTO)  # titolo sopra l'intestazione: visibile
        self.assertEqual((rossi.titolo, rossi.nome, rossi.cognome, rossi.forma), ("Ing.", "Mario", "Rossi", ri.MASCHILE))
        self.assertEqual((rossi.data_nascita, rossi.codice_fiscale, rossi.email),
                         (date(1970, 3, 1), CF_ROSSI, "mario.rossi@esempio.it"))  # fmt: skip
        self.assertEqual(rossi.origine, "riga 4")
        self.assertEqual((bianchi.forma, bianchi.data_nascita, bianchi.articolo_uo, bianchi.unita_operativa, bianchi.email),
                         (ri.FEMMINILE, date(1980, 1, 1), "l’", "U.O. Progettazione", None))  # fmt: skip
        self.assertFalse([a for c in (rossi, bianchi) for a in c.avvisi if a.livello == ri.ERRORE])

    def test_csv_tre_separatori_e_due_codifiche(self):
        for sep, codifica, bom, attesa in ((";", "utf-8", True, "UTF-8 con BOM"), (",", "utf-8", False, "UTF-8"),
                                           ("\t", "cp1252", False, "Windows-1252")):  # fmt: skip
            with self.subTest(sep=sep, codifica=codifica):
                lettura = rf.leggi(csv_bytes(sep, codifica, bom), "rup.txt", oggi=OGGI)
                self._controlla(lettura, rf.CSV)
                self.assertIn(attesa, lettura.dettagli[0])

    def test_ods_costruito_a_mano(self):
        righe = [["Elenco aggiornato al 1/12/2026"], [], INTESTAZIONE, *RIGHE]
        righe[3] = [*righe[3][:5], date(1970, 3, 1), *righe[3][6:]]
        self._controlla(rf.leggi(ods(righe), "rup.ods", oggi=OGGI), rf.ODS)

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "openpyxl non installato")
    def test_xlsx_con_data_di_excel(self):
        from openpyxl import Workbook

        libro = Workbook()
        foglio = libro.active
        for r in [["Elenco aggiornato al 1/12/2026"], [], INTESTAZIONE, *RIGHE]:
            foglio.append(r)
        foglio["F4"] = date(1970, 3, 1)  # cella data
        foglio["F5"] = 29221  # 1/1/1980 come numero seriale di Excel
        buffer = io.BytesIO()
        libro.save(buffer)
        self._controlla(rf.leggi(buffer.getvalue(), "senza_estensione", oggi=OGGI), rf.XLSX)

    def test_nominativo_e_colonna_sconosciuta(self):
        testo = f"Nominativo;Codice fiscale;Telefono\nIng. ROSSI Mario;{CF_ROSSI};0543 000\n".encode()
        lettura = rf.leggi(testo, "x.csv", oggi=OGGI)
        (rossi,) = lettura.candidati
        self.assertEqual((rossi.titolo, rossi.nome, rossi.cognome), ("Ing.", "Mario", "Rossi"))
        self.assertIsNone(next(c for c in lettura.colonne if c["intestazione"] == "Telefono")["campo"])

    def test_cella_con_il_testo_discorsivo(self):
        testo = ("Dichiarazione;E-mail\n"
                 f"\"La sottoscritta Giulia Bianchi, nata a Ravenna il 1 gennaio 1980 codice fiscale {CF_BIANCHI}, "
                 "in servizio presso l’U.O. Progettazione individuata quale\";g.bianchi@esempio.it\n").encode()  # fmt: skip
        # «Dichiarazione» non è una colonna nota: intestazione non trovata, ma le celle hanno il testo
        lettura = rf.leggi(testo, "x.csv", oggi=OGGI)
        bianchi = next(c for c in lettura.candidati if c.stato == ri.RICONOSCIUTO)
        self.assertEqual((bianchi.cognome, bianchi.forma, bianchi.unita_operativa), ("Bianchi", ri.FEMMINILE, "U.O. Progettazione"))

    def test_senza_intestazione(self):
        lettura = rf.leggi(b"a;b;c\n1;2;3\n", "x.csv", oggi=OGGI)
        self.assertTrue(all(c.stato == ri.NON_RICONOSCIUTO for c in lettura.candidati))
        self.assertIn("intestazione non trovata", lettura.dettagli[-1])

    def test_dati_sbagliati_nelle_celle(self):
        testo = f"Nome;Cognome;Sesso;Data di nascita;CF\nMario;Rossi;X;31/02/1970;{CF_ROSSI[:15]}Z\n".encode()
        (c,) = rf.leggi(testo, "x.csv", oggi=OGGI).candidati
        errori = " ".join(a.testo for a in c.avvisi if a.livello == ri.ERRORE)
        for parola in ("sesso", "non esiste", "controllo"):
            self.assertIn(parola, errori)


if __name__ == "__main__":
    unittest.main()


class GuidaDellaFinestra(unittest.TestCase):
    """La guida «Come preparare il file» (frontend/src/lib/ui/contratti/rup_guida.dart) consiglia
    intestazioni e sinonimi che il lettore riconosce davvero."""

    def test_intestazioni_e_sinonimi_della_guida(self):
        import re
        from pathlib import Path

        dart = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "ui" / "contratti" /
                "rup_guida.dart").read_text(encoding="utf-8")  # fmt: skip
        blocco = dart[dart.index("const intestazioniRup"):dart.index("];")]
        consigliate = re.findall(r"'([^']+)'", blocco)
        self.assertEqual(len(consigliate), 9)
        campi = [rf.campo_colonna(x) for x in consigliate]
        self.assertNotIn(None, campi)
        self.assertEqual(len(set(campi)), len(campi))
        for sinonimo in ("Nome e cognome", "Cognome e nome", "Nominativo", "Genere", "Forma", "C.F.", "CF", "U.O.",
                         "Servizio", "Struttura", "Mail", "Posta", "Posta elettronica", "Nato a", "Nato il"):
            self.assertIn(f"«{sinonimo}»", dart, sinonimo)
            self.assertIsNotNone(rf.campo_colonna(sinonimo), sinonimo)
