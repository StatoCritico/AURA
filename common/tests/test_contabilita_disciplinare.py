"""Disciplinare tecnico (common/contabilita/disciplinare.py, disciplinare_word.py). Testi e codici inventati.

    python -m unittest common.tests.test_contabilita_disciplinare
"""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common.contabilita import disciplinare as D
from common.contabilita import disciplinare_word as W
from common.contabilita.xpwe import DocumentoXpwe, VoceComputo, VoceElenco
from common.models import Base, Ente, NormaArticoloVersione, NormaAtto
from common.odt import estrai_testo, nuovo_odt

_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def docx(corpo: str, stili: str = "", numeri: str = "") -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", f"<w:document {_NS}><w:body>{corpo}</w:body></w:document>")
        z.writestr("word/styles.xml", f"<w:styles {_NS}>{stili}</w:styles>")
        if numeri:
            z.writestr("word/numbering.xml", f"<w:numbering {_NS}>{numeri}</w:numbering>")
    return b.getvalue()


def cap(testo: str, stile: str = "", altro: str = "", aspetto: str = "") -> str:
    ppr = f'<w:pPr>{f"""<w:pStyle w:val="{stile}"/>""" if stile else ""}{altro}</w:pPr>'
    return f"<w:p>{ppr}<w:r><w:rPr>{aspetto}</w:rPr><w:t>{testo}</w:t></w:r></w:p>"


STILI = ('<w:style w:styleId="Titolo1"><w:name w:val="heading 1"/></w:style><w:style w:styleId="Titolo2"><w:name w:val="heading 2"/></w:style>'
         '<w:style w:styleId="Nostro"><w:name w:val="Capo ufficio"/><w:basedOn w:val="Titolo2"/></w:style>')  # fmt: skip
NUMERI = ('<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/></w:lvl></w:abstractNum><w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0">'
          '<w:numFmt w:val="decimal"/></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num><w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>')  # fmt: skip


def elenco(n: int) -> str:
    return f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{n}"/></w:numPr>'


def paragrafo(id_, **k):
    return SimpleNamespace(**{"id": id_, "titolo": id_, "codici": [], "capitoli": [], "parole": [], "ordine": 0, **k})


def computo() -> DocumentoXpwe:
    def e(n, codice, testo, capitolo=""):
        return VoceElenco(n, codice, descrizione=testo, prezzi=[Decimal(1), None, None, None, None], capitolo=(capitolo, "", ""))

    return DocumentoXpwe(elenco=[e(1, "Y01.002.a", "Demolizione di tramezzi in laterizio", "Demolizioni"), e(2, "Y010.5", "Intonaco civile per interni", "Finiture"),
                                 e(3, "Y02.001", "Tinteggiatura di pareti con idropittura", "Finiture"), e(4, "NP.1", "Pezzo speciale")],
                         voci=[VoceComputo(1, 1, numero=1), VoceComputo(2, 2, numero=2), VoceComputo(3, 3, numero=3), VoceComputo(4, 4, numero=4, categorie=("Varie", "", "")),
                               VoceComputo(5, 1, numero=5)])  # fmt: skip


class Testi(unittest.TestCase):
    def test_segni(self):
        b = D.blocchi("Primo **forte** e *lieve*\ncontinua\n\n- uno\n- due\n1. passo\n### Sotto\n2*3 = 6 e 4*5")
        self.assertEqual([x.tipo for x in b], ["testo", "punto", "punto", "numero", "sottotitolo", "testo"])
        self.assertEqual(b[0].pezzi, [("Primo ", False, False), ("forte", True, False), (" e ", False, False), ("lieve", False, True), (" ", False, False), ("continua", False, False)])
        self.assertEqual(b[-1].piano, "2*3 = 6 e 4*5")
        self.assertEqual(D.pezzi("***tutti***"), [("tutti", True, True)])

    def test_norme(self):
        t = "Vale l'art. 5 del D.Lgs. 36/2023, il D.M. 17 gennaio 2018 e il D.M. 17/01/2018; UNI EN 13501-1:2019, CEI 64-8, regolamento (UE) n. 305/2011. Ancora CEI 64-8."
        n = D.norme_citate(t)
        self.assertEqual(n, ["art. 5 del D.Lgs. 36/2023", "D.M. 17 gennaio 2018", "D.M. 17/01/2018", "UNI EN 13501-1:2019", "CEI 64-8", "regolamento (UE) n. 305/2011"])
        self.assertEqual(D.norme_citate("Nessuna norma, 3 mani di idropittura"), [])

    def test_esempi_in_bozza_e_senza_norme(self):
        self.assertEqual(len(D.ESEMPI), 4)
        for e in D.ESEMPI:
            self.assertIn("da verificare", e["titolo"])
            self.assertIn("Da verificare", e["testo"])
            self.assertEqual(D.norme_citate(e["testo"]), [])


class Abbinamento(unittest.TestCase):
    def test_codice_capitolo_parole(self):
        a = D.articoli(computo())
        self.assertEqual([(x.codice, x.capitolo, x.voci) for x in a], [("Y01.002.a", "Demolizioni", [1, 5]), ("Y010.5", "Finiture", [2]), ("Y02.001", "Finiture", [3]), ("NP.1", "Varie", [4])])
        paragrafi = [paragrafo("tinte", parole=["tinteggiature"], ordine=5), paragrafo("finiture", capitoli=["finiture"], ordine=1), paragrafo("scavi", parole=["scavo"]),
                     paragrafo("demo", codici=["Y01"], parole=["intonaco"], ordine=9)]  # fmt: skip
        r = D.abbina(a, paragrafi)
        # ordine dei capitoli del computo, poi dell'archivio
        self.assertEqual([(x.paragrafo_id, x.capitolo, x.articoli) for x in r], [("demo", "Demolizioni", [0, 1]), ("finiture", "Finiture", [1, 2]), ("tinte", "Finiture", [2])])
        self.assertEqual(r[0].motivo, "codice «Y01»; parole «intonaco»")
        self.assertEqual([x.codice for x in D.senza_testo(a, r, {"finiture"})], ["Y01.002.a", "NP.1"])

    def test_inizio_del_codice(self):
        for codice, inizio, atteso in (("Y01.002.a", "Y01", True), ("Y010.5", "Y01", False), ("Y01.002.a", "Y01.002.a", True), ("Y01.002.a", "y01.", True), ("Y01", "", False), ("RER26-Y01.002", "Y01", True)):
            self.assertEqual(D._codice_dentro(codice, inizio), atteso, (codice, inizio))


class Word(unittest.TestCase):
    def test_sezioni_dai_titoli(self):
        corpo = (cap("Premessa senza titolo") + cap("Opere edili", "Titolo1") + cap("Intonaci", "Titolo2") + cap("Si usa il ", "", "", "") + cap("importante", "", "", "<w:b/>")
                 + cap("uno", "", elenco(1)) + cap("primo", "", elenco(2)) + cap("Vale il D.Lgs. 36/2023.") + "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>B</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
                 + cap("Pitture", "Nostro") + cap("Testo &lt;libero&gt;"))  # fmt: skip
        s = W.leggi_word(docx(corpo, STILI, NUMERI))
        self.assertEqual([(x.titolo, x.livello, x.capitolo) for x in s], [("Opere edili", 1, ""), ("Intonaci", 2, "Opere edili"), ("Pitture", 2, "Opere edili")])
        self.assertEqual(s[1].testo, "Si usa il\n\n**importante**\n\n- uno\n1. primo\nVale il D.Lgs. 36/2023.\n\n- A – B")
        self.assertEqual((s[1].norme, s[2].testo), (["D.Lgs. 36/2023"], "Testo <libero>"))

    def test_file_sbagliati(self):
        for contenuto, parola in ((b"x", "non è un documento"), (docx(cap("solo testo")), "non ci sono titoli")):
            with self.assertRaisesRegex(W.WordNonValido, parola):
                W.leggi_word(contenuto)


class Documento(unittest.TestCase):
    CAPITOLI = [{"titolo": "Finiture", "paragrafi": [{"titolo": "Intonaci", "testo": "Il **supporto** <pulito> & asciutto.\n\n- uno\n1. primo\n2. secondo", "voci": ["Y010.5"]}]}]
    NORME = [{"norma": "L. 1/2000", "stato": "non_in_vigore", "messaggio": "Abrogata dal 01/01/2020"}, {"norma": "UNI 1", "stato": "non_verificata", "messaggio": "x"}]

    def componi(self, carta):
        return W.componi(carta, "Disciplinare di prova", [("Oggetto", "Ambulatori")], self.CAPITOLI, self.NORME)

    def test_sulla_carta_intestata(self):
        for carta in (nuovo_odt(["Azienda di Esempio", "{{intestazione}}", "{{preambolo}}", "{{dispositivo}}", "{{chiusura}}", "Piede"]), nuovo_odt(["Solo logo"])):
            t = estrai_testo(self.componi(carta))
            self.assertTrue(t.startswith(("Azienda di Esempio", "Solo logo")))
            for x in ("Disciplinare di prova", "Finiture", "1. Intonaci", "Voci del computo: Y010.5", "Il supporto <pulito> & asciutto.", "• uno", "1. primo", "2. secondo", "Norme citate",
                      "• L. 1/2000 (Abrogata dal 01/01/2020)", "• UNI 1"):  # fmt: skip
                self.assertIn(x, t)
            self.assertNotIn("AURA-DISCIPLINARE", t)
            self.assertNotIn("[[", t)

    @unittest.skipUnless(shutil.which("soffice"), "LibreOffice non c'è")
    def test_si_apre_in_word_e_si_rilegge(self):
        with tempfile.TemporaryDirectory() as c:
            (Path(c) / "d.odt").write_bytes(self.componi(nuovo_odt(["{{dispositivo}}"])))
            subprocess.run(["soffice", f"-env:UserInstallation=file://{c}/p", "--headless", "--convert-to", "docx", "--outdir", c, f"{c}/d.odt"], check=True, capture_output=True, timeout=180)
            s = W.leggi_word((Path(c) / "d.docx").read_bytes())
        self.assertEqual([x.titolo for x in s], ["Disciplinare di prova", "Finiture", "1. Intonaci", "Norme citate"])
        self.assertIn("**supporto**", s[2].testo)


class Norme(unittest.IsolatedAsyncioTestCase):
    async def test_stato(self):
        motore = create_async_engine("sqlite+aiosqlite://")
        async with motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(motore, expire_on_commit=False)() as s:
            a, b = Ente(codice="a", nome="A", dati_json={}, moduli_json=[]), Ente(codice="b", nome="B", dati_json={}, moduli_json=[])
            s.add_all([a, b])
            await s.flush()

            def atto(urn, den, giorno, numero, **k):
                s.add(NormaAtto(urn=urn, denominazione=den, data_provvedimento=giorno, numero=numero, citazione=k.pop("citazione", urn), **k))

            def art(urn, n, fine):
                s.add(NormaArticoloVersione(urn_atto=urn, articolo=n, vigenza_inizio=date(2001, 1, 1), vigenza_fine=fine, struttura_json={}, testo_html="", hash_testo="x"))

            codice, vecchia = "urn:nir:stato:decreto.legislativo:2023-03-31;36", "urn:nir:stato:legge:1990-01-02;7"
            atto(codice, "decreto legislativo", date(2023, 3, 31), "36")
            art(codice, "5", None)
            art(codice, "6", date(2024, 12, 31))
            atto(vecchia, "legge", date(1990, 1, 2), "7")
            art(vecchia, "1", date(2010, 5, 1))
            atto("urn:nir:stato:decreto:2018-01-17", "decreto", date(2018, 1, 17), "")
            for ente, nome in ((a, "Regolamento cantieri"), (b, "Regolamento altrui")):
                atto(f"urn:nir:locale.{ente.codice}:regolamento:2015-01-01;1", "regolamento", date(2015, 1, 1), "1", citazione=nome, fonte="MANUALE", ente_id=ente.id, abrogata_dal=date(2020, 1, 1))
            await s.commit()
            citate = ["D.Lgs. 36/2023", "art. 5 del D.Lgs. 31 marzo 2023, n. 36", "art. 6 del D.Lgs. 36/2023", "L. 7/1990", "D.M. 17 gennaio 2018", "UNI EN 206", "Regolamento cantieri", "Regolamento altrui",
                      "D.Lgs. 36/2022"]  # fmt: skip
            r = await D.stato_norme(s, a.id, citate, date(2026, 12, 31))
        await motore.dispose()
        self.assertEqual([x["stato"] for x in r], ["in_vigore", "in_vigore", "non_in_vigore", "non_in_vigore", "non_verificata", "non_verificata", "non_in_vigore", "non_verificata", "non_verificata"])
        self.assertIn("31/12/2024", r[2]["messaggio"])
        self.assertIn("cessati gli articoli 6", r[0]["messaggio"])


if __name__ == "__main__":
    unittest.main()
