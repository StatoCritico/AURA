"""Linee guida di revisione: regole ed esiti con la frase ritrovata, revisioni di Word (accettando e rifiutando si hanno i due testi).
    python -m unittest common.tests.test_linee_guida
"""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from docx import Document
from lxml import etree

from common.linee_guida import word
from common.linee_guida.regole import Controllo, RegolaProposta, RegoleNonValide, controlla, da_proposte, esito
from common.versioni import testo_docx

W = word.W
FRASE = "Il pagamento avviene entro 60 giorni dalla data della fattura."
NUOVA = "Il pagamento avviene entro 30 giorni dalla data della fattura."


def _docx(costruisci=None) -> bytes:
    d = Document()
    d.add_heading("Contratto di prova", 1)
    p = d.add_paragraph("Art. 5. ")
    p.add_run("Il pagamento avviene entro ").bold = True
    p.add_run("60")
    p.add_run(" giorni dalla data della fattura.").italic = True
    p.add_run(" Le parti concordano.")
    d.add_paragraph("Il foro è quello di Esempio.")
    d.add_paragraph("Il foro è quello di Esempio.")
    t = d.add_table(1, 2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Penale", "Nessuna penale è dovuta."
    if costruisci:
        costruisci(d)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _p(ident, frase, nuovo, nota="Pagamenti: troppo tardi"):
    return word.Proposta(ident, frase, nuovo, nota)


class Word(unittest.TestCase):
    def test_accettare_e_rifiutare(self):
        originale = _docx()
        copia, dove = word.con_proposte(originale, [_p("a", FRASE, NUOVA), _p("b", "Nessuna penale è dovuta.", "La penale è di 200 euro al giorno.")])
        self.assertEqual(dove, {"a": word.REVISIONE, "b": word.REVISIONE})
        prima = testo_docx(originale)
        self.assertEqual(word.dopo(copia, accetta=False), prima)
        self.assertEqual(word.dopo(copia, accetta=True), prima.replace(FRASE, NUOVA).replace("Nessuna penale è dovuta.", "La penale è di 200 euro al giorno."))
        radice = etree.fromstring(zipfile.ZipFile(io.BytesIO(copia)).read("word/document.xml"))
        cancellati = ["".join(t.text for t in x.iter(W + "delText")) for x in radice.iter(W + "del")]
        self.assertEqual(cancellati[0], "60")  # solo la parola che cambia
        self.assertEqual({x.get(W + "author") for x in radice.iter(W + "ins", W + "del")}, {word.AUTORE})
        ids = [x.get(W + "id") for x in radice.iter(W + "ins", W + "del", W + "commentRangeStart")]
        self.assertEqual(len(ids), len(set(ids)))
        # il formato dei pezzi intorno resta
        grassetto = next(r for r in Document(io.BytesIO(copia)).paragraphs[1].runs if r.text.startswith("Il pagamento"))
        self.assertTrue(grassetto.bold)

    def test_frase_su_piu_pezzi_e_aggiunta(self):
        originale = _docx()
        nuovo = "Il pagamento si esegue in 30 giorni dal collaudo."
        copia, _ = word.con_proposte(originale, [_p("a", FRASE, nuovo)])
        self.assertEqual(word.dopo(copia, accetta=False), testo_docx(originale))
        self.assertIn(f"Art. 5. {nuovo} Le parti concordano.", word.dopo(copia, accetta=True))
        copia, dove = word.con_proposte(originale, [_p("a", "Le parti concordano.", "Le parti concordano. Il RUP controlla.")])
        self.assertEqual((dove["a"], word.dopo(copia, accetta=False)), (word.REVISIONE, testo_docx(originale)))
        self.assertIn("fattura. Le parti concordano. Il RUP controlla.", word.dopo(copia, accetta=True))

    def test_punto_non_certo_commento_o_elenco(self):
        originale = _docx()
        copia, dove = word.con_proposte(originale, [
            _p("doppia", "Il foro è quello di Esempio.", "Il foro è quello di Altrove."), _p("manca", "Questa frase non c'è.", "x y"),
            _p("clausola", "", "La garanzia dura fino al collaudo.")])  # fmt: skip
        self.assertEqual(dove, {"doppia": word.COMMENTO, "manca": word.ELENCO, "clausola": word.ELENCO})
        self.assertEqual(word.dopo(copia, accetta=True), testo_docx(originale))  # niente testo cambiato senza certezza
        commenti = zipfile.ZipFile(io.BytesIO(copia)).read("word/comments.xml").decode()
        self.assertIn("Il foro è quello di Altrove.", commenti)
        self.assertIn("La garanzia dura fino al collaudo.", commenti)

    def test_commenti_gia_presenti(self):
        prima, _ = word.con_proposte(_docx(), [_p("a", FRASE, NUOVA)])
        copia, dove = word.con_proposte(prima, [_p("b", "Nessuna penale è dovuta.", "Penale di 100 euro."), _p("c", NUOVA, "Altro testo qui.")])
        self.assertEqual(dove["b"], word.REVISIONE)
        self.assertNotEqual(dove["c"], word.REVISIONE)  # sopra una revisione che c'è già non si scrive
        commenti = etree.fromstring(zipfile.ZipFile(io.BytesIO(copia)).read("word/comments.xml"))
        ids = [c.get(W + "id") for c in commenti]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 2)

    def test_file_non_word(self):
        with self.assertRaises(word.WordNonValido):
            word.con_proposte(b"non un docx", [])

    @unittest.skipUnless(shutil.which("soffice"), "serve LibreOffice")
    def test_libreoffice_apre_la_copia(self):
        copia, _ = word.con_proposte(_docx(), [_p("a", FRASE, NUOVA), _p("b", "", "Clausola in più.")])
        with tempfile.TemporaryDirectory() as c:
            (Path(c) / "copia.docx").write_bytes(copia)
            subprocess.run(["soffice", f"-env:UserInstallation=file://{c}/profilo", "--headless", "--convert-to", "odt", "--outdir", c, f"{c}/copia.docx"],
                           check=True, capture_output=True, timeout=180)  # fmt: skip
            contenuto = zipfile.ZipFile(Path(c) / "copia.odt").read("content.xml").decode()
        # LibreOffice riconosce le revisioni e i commenti, con il loro autore
        self.assertIn("<text:tracked-changes", contenuto)
        self.assertIn("text:deletion", contenuto)
        self.assertIn("text:insertion", contenuto)
        self.assertIn(word.AUTORE, contenuto)
        self.assertIn("Clausola in più.", contenuto)


class Regole(unittest.TestCase):
    REGOLA = {"id": "r1", "tema": "Pagamento", "posizione": "30 giorni", "accettabile": "", "inaccettabile": "oltre 30 giorni", "perche": ""}  # noqa: RUF012

    def test_proposte_senza_doppioni_con_riferimento(self):
        testo = "Procedura.\nI pagamenti si fanno in 30 giorni dalla fattura."
        p = RegolaProposta(tema="Pagamento", posizione="30 giorni", frase="i pagamenti si fanno in 30 giorni")
        nuove = da_proposte([p, p, RegolaProposta(tema="Foro", posizione="Esempio", frase="frase inventata")], testo, None, [])
        self.assertEqual([(r["tema"], r["trovata"]) for r in nuove], [("Pagamento", True), ("Foro", False)])
        self.assertEqual(da_proposte([p], testo, None, nuove), [])

    def test_regole_di_una_persona(self):
        prima = [self.REGOLA | {"frase": "f", "pagina": 3, "trovata": True}]
        nuove = controlla([{**prima[0], "posizione": "  45   giorni ", "pagina": 99}, {"tema": "Foro", "posizione": "Esempio"}], prima)
        self.assertEqual((nuove[0]["posizione"], nuove[0]["pagina"], nuove[1]["trovata"]), ("45 giorni", 3, False))
        with self.assertRaises(RegoleNonValide):
            controlla([{"tema": "Foro"}])

    def test_esito(self):
        testo = f"Art. 1\n{FRASE}\n"
        x = esito(self.REGOLA, Controllo(esito="non_conforme", frase=FRASE, motivo="60 giorni", testo_proposto=NUOVA), testo, None, True)
        self.assertEqual((x["esito"], x["testo_proposto"]), ("non_conforme", NUOVA))
        x = esito(self.REGOLA, Controllo(esito="conforme", frase="Il pagamento avviene entro 30 giorni."), testo, None, True)
        self.assertEqual((x["esito"], x["frase"]), ("da_controllare", None))  # un «conforme» senza frase non vale
        self.assertEqual(esito(self.REGOLA, Controllo(esito="assente"), testo, None, True)["esito"], "assente")
        self.assertEqual(esito(self.REGOLA, Controllo(esito="assente"), testo, None, False)["esito"], "da_controllare")


if __name__ == "__main__":
    unittest.main()
