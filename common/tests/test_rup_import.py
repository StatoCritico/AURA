"""Importazione dei RUP da Word (common/contratti/rup_import.py): lettura del .docx, blocchi
«Il sottoscritto / La sottoscritta», titoli, date con il mese in lettere, codice fiscale (forma,
carattere di controllo, coerenza con data e forma), blocchi malformati «non riconosciuti»,
apostrofi tipografici, e-mail dal modello con accenti e doppi cognomi, testi composti.
I nomi e i codici fiscali sono inventati (il carattere di controllo è calcolato).

    python -m unittest common.tests.test_rup_import
"""

from __future__ import annotations

import io
import unittest
import zipfile
from datetime import date
from xml.sax.saxutils import escape

from common.contratti import rup_import as ri
from common.riservatezza.rilevatore import carattere_controllo_cf


def cf(primi15: str) -> str:
    return primi15 + carattere_controllo_cf(primi15)


# persone inventate: Mario Rossi (1/3/1970), Giulia Bianchi (F, 1/1/1980), Maria Grazia De Luca (F, 10/8/1975)
CF_ROSSI = cf("RSSMRA70C01D704")
CF_BIANCHI = cf("BNCGLI80A41H199")
CF_DE_LUCA = cf("DLCMGR75M50C573")
CF_VERDI = cf("VRDPLA65D03H294")
CF_SBAGLIATO = CF_VERDI[:15] + ("A" if CF_VERDI[15] != "A" else "B")


def docx(paragrafi: list[str | list[str]]) -> bytes:
    """Un .docx minimo valido; un paragrafo può essere un elenco di parti (run diversi, come
    quando Word spezza il testo), con «\\n» come a capo manuale (w:br)."""
    corpo = []
    for p in paragrafi:
        parti = p if isinstance(p, list) else [p]
        runs = []
        for parte in parti:
            pezzi = parte.split("\n")
            xml = '<w:br/>'.join(f'<w:t xml:space="preserve">{escape(x)}</w:t>' for x in pezzi)
            runs.append(f"<w:r>{xml}</w:r>")
        corpo.append(f"<w:p>{''.join(runs)}</w:p>")
    documento = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                 f"<w:body>{''.join(corpo)}</w:body></w:document>")  # fmt: skip
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')  # fmt: skip
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')  # fmt: skip
        z.writestr("word/document.xml", documento)
    return buffer.getvalue()


PARAGRAFI = [
    "ELENCO DEI RUP DELL'UFFICIO TECNICO",
    # 1: normale, titolo, spazi doppi, apostrofo tipografico
    "Il sottoscritto Ing.  Mario Rossi,",
    f"nato a Forlì (FC) il 01/03/1970 codice fiscale {CF_ROSSI},",
    "in servizio presso l’U.O. Attività tecniche Forlì-Cesena individuato quale",
    # 2: al femminile, data con il mese in lettere, «1°», spazio non separabile, testo dopo «quale»
    ["La sottoscritta ", "Dott.ssa Giulia Bianchi, nata a Ravenna il 1° gennaio 1980 C.F. ", CF_BIANCHI,
     ", in servizio presso l'U.O. Progettazione individuata quale RUP"],
    # 3: doppio nome e cognome con particella, distinti con il codice fiscale; a capo manuali
    (f"La sottoscritta Arch. Maria Grazia De Luca,\nnata a Cesena il 10 agosto 1975 codice fiscale {CF_DE_LUCA},\n"
     "in servizio presso l’U.O. Tecnica Ravenna individuata quale"),
    # 4: codice fiscale con il carattere di controllo sbagliato, «Per. Ind.»
    (f"Il sottoscritto Per. Ind. Paolo Verdi nato a Rimini il 3/4/1965 codice fiscale {CF_SBAGLIATO} "
     "in servizio presso l'U.O. Impianti individuato quale"),
    # 5: malformato
    "Il sottoscritto, vedi elenco allegato",
]


class LetturaDocx(unittest.TestCase):
    def test_paragrafi_e_run(self):
        testo = ri.paragrafi_docx(docx(["uno", ["d", "ue"], "a\ncapo"]))
        self.assertEqual(testo, ["uno", "due", "a\ncapo"])

    def test_file_non_word(self):
        with self.assertRaises(ri.ErroreDocumento):
            ri.paragrafi_docx(b"non sono uno zip")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as z:
            z.writestr("altro.txt", "x")
        with self.assertRaises(ri.ErroreDocumento):
            ri.paragrafi_docx(buffer.getvalue())

    @unittest.skipUnless(__import__("importlib").util.find_spec("docx"), "python-docx non installato")
    def test_documento_di_python_docx(self):
        import docx as python_docx

        d = python_docx.Document()
        d.add_heading("RUP", level=1)
        d.add_paragraph("Il sottoscritto Ing. Mario Rossi,")
        d.add_paragraph(f"nato a Forlì il 01/03/1970 codice fiscale {CF_ROSSI},")
        d.add_paragraph("in servizio presso l’U.O. Attività tecniche Forlì-Cesena individuato quale")
        tabella = d.add_table(rows=1, cols=1)
        tabella.cell(0, 0).text = (f"La sottoscritta Giulia Bianchi, nata a Ravenna il 1 gennaio 1980 codice fiscale "
                                   f"{CF_BIANCHI}, in servizio presso l’U.O. Progettazione individuata quale")  # fmt: skip
        buffer = io.BytesIO()
        d.save(buffer)
        candidati = ri.analizza_docx(buffer.getvalue())
        riconosciuti = [c for c in candidati if c.stato == ri.RICONOSCIUTO]
        self.assertEqual([c.cognome for c in riconosciuti], ["Rossi", "Bianchi"])
        self.assertEqual(candidati[0].stato, ri.NON_RICONOSCIUTO)  # il titolo «RUP» resta visibile


class Analisi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = ri.analizza_docx(docx(PARAGRAFI), oggi=date(2026, 12, 8))

    def _avvisi(self, c, livello=None):
        return [a.testo for a in c.avvisi if livello is None or a.livello == livello]

    def test_quanti_e_testo_fuori_dai_blocchi(self):
        self.assertEqual(len(self.c), 6)
        titolo = self.c[0]
        self.assertEqual(titolo.stato, ri.NON_RICONOSCIUTO)
        self.assertEqual(titolo.testo, "ELENCO DEI RUP DELL'UFFICIO TECNICO")

    def test_rup_normale(self):
        r = self.c[1]
        self.assertEqual(r.stato, ri.RICONOSCIUTO)
        self.assertEqual((r.titolo, r.nome, r.cognome, r.forma), ("Ing.", "Mario", "Rossi", ri.MASCHILE))
        self.assertEqual((r.luogo_nascita, r.data_nascita, r.data_nascita_formato), ("Forlì (FC)", date(1970, 3, 1), "gg/mm/aaaa"))
        self.assertEqual(r.codice_fiscale, CF_ROSSI)
        self.assertEqual((r.articolo_uo, r.unita_operativa), ("l’", "U.O. Attività tecniche Forlì-Cesena"))
        self.assertEqual(self._avvisi(r, ri.ERRORE), [])
        self.assertIn("Il sottoscritto Ing.  Mario Rossi", r.testo)  # testo originale conservato

    def test_rup_al_femminile_con_mese_in_lettere(self):
        r = self.c[2]
        self.assertEqual((r.titolo, r.nome, r.cognome, r.forma), ("Dott.ssa", "Giulia", "Bianchi", ri.FEMMINILE))
        self.assertEqual((r.data_nascita, r.data_nascita_formato), (date(1980, 1, 1), ri.ESTESO_ORDINALE))
        self.assertEqual(r.codice_fiscale, CF_BIANCHI)
        self.assertEqual((r.articolo_uo, r.unita_operativa, r.testo_seguente), ("l'", "U.O. Progettazione", "RUP"))
        self.assertEqual(self._avvisi(r, ri.ERRORE), [])
        self.assertTrue(any("altro testo" in a for a in self._avvisi(r, ri.INFORMAZIONE)))

    def test_doppio_nome_e_cognome_col_codice_fiscale(self):
        r = self.c[3]
        self.assertEqual((r.titolo, r.nome, r.cognome, r.forma), ("Arch.", "Maria Grazia", "De Luca", ri.FEMMINILE))
        self.assertEqual(r.data_nascita, date(1975, 8, 10))
        self.assertEqual(r.unita_operativa, "U.O. Tecnica Ravenna")
        self.assertEqual(self._avvisi(r, ri.ERRORE), [])

    def test_codice_fiscale_non_valido(self):
        r = self.c[4]
        self.assertEqual(r.stato, ri.RICONOSCIUTO)
        self.assertEqual((r.titolo, r.nome, r.cognome), ("Per. Ind.", "Paolo", "Verdi"))
        self.assertEqual(r.data_nascita_formato, "g/m/aaaa")
        self.assertTrue(any("carattere di controllo" in a for a in self._avvisi(r, ri.ERRORE)))

    def test_blocco_malformato_non_riconosciuto(self):
        r = self.c[5]
        self.assertEqual(r.stato, ri.NON_RICONOSCIUTO)
        self.assertEqual(r.testo, "Il sottoscritto, vedi elenco allegato")
        self.assertIsNone(r.nome)


class CasiParticolari(unittest.TestCase):
    def test_coerenza_cf_data_e_forma(self):
        c = ri.analizza_blocco(1, f"Il sottoscritto Mario Rossi, nato a Forlì il 02/03/1970 codice fiscale {CF_ROSSI}, "
                                  "in servizio presso l’U.O. X individuato quale")  # fmt: skip
        self.assertTrue(any("data di nascita non corrisponde" in a.testo for a in c.avvisi))
        c = ri.analizza_blocco(1, f"Il sottoscritto Giulia Bianchi, nato a Ravenna il 01/01/1980 codice fiscale "
                                  f"{CF_BIANCHI}, in servizio presso l’U.O. X individuato quale")  # fmt: skip
        self.assertEqual(c.forma, ri.MASCHILE)  # la forma è quella del testo, non dedotta
        self.assertTrue(any("sesso F" in a.testo for a in c.avvisi))

    def test_forme_mescolate(self):
        c = ri.analizza_blocco(1, f"La sottoscritta Giulia Bianchi, nato a Ravenna il 01/01/1980 codice fiscale "
                                  f"{CF_BIANCHI}, in servizio presso l’U.O. X individuata quale")  # fmt: skip
        self.assertIsNone(c.forma)
        self.assertTrue(any(a.livello == ri.ERRORE and "mescolate" in a.testo for a in c.avvisi))

    def test_cognome_in_maiuscolo_e_tutto_maiuscolo(self):
        c = ri.analizza_blocco(1, "Il sottoscritto ROSSI Mario, nato a Forlì il 01/03/1970 codice fiscale "
                                  f"{CF_ROSSI}, in servizio presso l’U.O. X individuato quale")  # fmt: skip
        self.assertEqual((c.nome, c.cognome), ("Mario", "Rossi"))
        c = ri.analizza_blocco(1, "IL SOTTOSCRITTO MARIO ROSSI, NATO A FORLÌ IL 01/03/1970 CODICE FISCALE "
                                  f"{CF_ROSSI}, IN SERVIZIO PRESSO L’U.O. X INDIVIDUATO QUALE")  # fmt: skip
        self.assertEqual((c.nome, c.cognome, c.forma), ("Mario", "Rossi", ri.MASCHILE))

    def test_tre_parole_senza_codice_fiscale(self):
        nome, cognome, avvisi, _ = ri.separa_nome("Gian Luca Rossi", None)
        self.assertEqual((nome, cognome), ("Gian Luca", "Rossi"))
        self.assertTrue(avvisi)
        nome, cognome, _, _ = ri.separa_nome("Mario Rossi Bianchi", None, ri.COGNOME_DOPPIO)
        self.assertEqual((nome, cognome), ("Mario", "Rossi Bianchi"))
        nome, cognome, _, _ = ri.separa_nome("Anna Dalla Valle", None)
        self.assertEqual((nome, cognome), ("Anna", "Dalla Valle"))

    def test_titolo_sconosciuto_e_data_impossibile(self):
        c = ri.analizza_blocco(1, "Il sottoscritto Ingg. Mario Rossi, nato a Forlì il 31/02/1970 codice fiscale "
                                  f"{CF_ROSSI}, in servizio presso l’U.O. X individuato quale")  # fmt: skip
        self.assertEqual(c.titolo, "Ingg.")
        self.assertTrue(any("non è tra quelli noti" in a.testo for a in c.avvisi))
        self.assertIsNone(c.data_nascita)
        self.assertTrue(any(a.livello == ri.ERRORE and "non esiste" in a.testo for a in c.avvisi))

    def test_controlli_cf(self):
        self.assertIsNone(ri.problema_cf(CF_ROSSI.lower()))
        self.assertIn("16", ri.problema_cf("RSSMRA70C01"))
        self.assertIn("controllo", ri.problema_cf(CF_SBAGLIATO))
        self.assertEqual(ri.dati_cf(CF_BIANCHI), (80, 1, 1, "F"))
        self.assertEqual((ri.codice_cognome("De Luca"), ri.codice_nome("Maria Grazia")), ("DLC", "MGR"))


class Email(unittest.TestCase):
    def test_modello_con_accenti_e_doppi_cognomi(self):
        r = ri.RegoleEmail(modello="{nome}.{cognome}@esempio.it")
        self.assertEqual(ri.email_da_modello("Niccolò", "D’Àmico", r), "niccolo.damico@esempio.it")
        self.assertEqual(ri.email_da_modello("Maria Grazia", "De Luca Rossi", r), "mariagrazia.delucarossi@esempio.it")
        r = ri.RegoleEmail(modello="{nome}.{cognome}@esempio.it", nomi=ri.PRIMO, cognomi=ri.PRIMO)
        self.assertEqual(ri.email_da_modello("Maria Grazia", "De Luca Rossi", r), "maria.deluca@esempio.it")
        r = ri.RegoleEmail(modello="{iniziale_nome}{cognome}@esempio.it", separatore="-")
        self.assertEqual(ri.email_da_modello("Anna", "Rossi Bianchi", r), "arossi-bianchi@esempio.it")

    def test_senza_modello_nessuna_proposta(self):
        self.assertIsNone(ri.email_da_modello("Mario", "Rossi", ri.RegoleEmail()))

    def test_modello_non_valido(self):
        self.assertIsNone(ri.problema_modello(""))
        self.assertIsNotNone(ri.problema_modello("{nome}.{cognome}"))
        self.assertIsNotNone(ri.problema_modello("{nome}@{cognome}.it"))
        self.assertIn("sconosciuti", ri.problema_modello("{nom}.{cognome}@esempio.it"))
        self.assertIsNotNone(ri.problema_modello("ufficio@esempio.it"))


class TestiAtto(unittest.TestCase):
    def test_maschile_femminile_e_sconosciuta(self):
        d = {"titolo": "Ing.", "nome": "Mario", "cognome": "Rossi", "forma": ri.MASCHILE, "luogo_nascita": "Forlì",
             "data_nascita": date(1970, 3, 1), "data_nascita_formato": "gg/mm/aaaa", "codice_fiscale": CF_ROSSI,
             "unita_operativa": "U.O. Attività tecniche Forlì-Cesena", "articolo_uo": "l’"}  # fmt: skip
        t = ri.testi_atto(d)
        self.assertEqual(t["dichiarazione"], f"Il sottoscritto Ing. Mario Rossi, nato a Forlì il 01/03/1970 codice fiscale {CF_ROSSI},")
        self.assertEqual(t["servizio"], "in servizio presso l’U.O. Attività tecniche Forlì-Cesena individuato quale")
        t = ri.testi_atto({**d, "forma": ri.FEMMINILE, "data_nascita_formato": ri.ESTESO_ORDINALE})
        self.assertTrue(t["dichiarazione"].startswith("La sottoscritta Ing. Mario Rossi, nata a Forlì il 1° marzo 1970"))
        self.assertTrue(t["servizio"].endswith("individuata quale"))
        t = ri.testi_atto({**d, "forma": None})
        self.assertTrue(t["dichiarazione"].startswith("Il/La sottoscritto/a"))

    def test_date(self):
        self.assertEqual(ri.scrivi_data(date(1970, 3, 1), "g.m.aa"), "1.3.70")
        self.assertEqual(ri.scrivi_data(date(1970, 3, 5), ri.ESTESO_ORDINALE), "5 marzo 1970")
        _m, d, formato, avvisi = ri.cerca_data("il 5 sett. 1970", date(2026, 1, 1))
        self.assertEqual((d, formato), (date(1970, 9, 5), ri.ESTESO))
        self.assertTrue(avvisi)



class CodiceFiscaleConCaratteriInMezzo(unittest.TestCase):
    """18/12/2026: «VRDLRA61P57C574V» giusto ma con un carattere invisibile o spazi in mezzo."""

    def test_pulisci_cf(self):
        for x in ("VRDLRA61P57C574V", "VRD LRA 61P57 C574V", "vrdlra61p57\u200bc574v", "VRDLRA61P57\u00adC574V",
                  "VRDLRA61P57\u2011C574V", "VRDLRA61P57\u00a0C574V"):
            self.assertEqual(ri.pulisci_cf(x), "VRDLRA61P57C574V", repr(x))
            self.assertIsNone(ri.problema_cf(x), repr(x))

    def test_blocco(self):
        for cf in ("VRDLRA61P57\u200bC574V", "VRD LRA 61 P57 C574 V"):
            t = (f"La sottoscritta Alessandra Mantani, nata a Cesena il 17/09/1961 codice fiscale {cf}, "
                 "in servizio presso l\u2019U.O. Prova individuata quale")
            c = ri.analizza_blocco(1, t)
            self.assertEqual(c.codice_fiscale, "VRDLRA61P57C574V")
            self.assertFalse([a for a in c.avvisi if a.livello == ri.ERRORE], c.avvisi)

if __name__ == "__main__":
    unittest.main()
