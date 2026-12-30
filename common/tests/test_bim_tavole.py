"""Serie di tavole: validazione del foglio, indici, nomi dei file, unione dei PDF, riduzione, confronto.
    cd common/tests && python test_bim_tavole.py"""

from __future__ import annotations

import base64
import copy
import sys
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE)]

from common.bim import archivio as A
from common.bim import tavole as T
from common.bim import tavole_pdf as P

PT = 72 / 25.4
PNG = "data:image/png;base64," + base64.b64encode(P._png(b"\xff" * 12, 2, 2, 3)).decode()


def finestra(**altro):
    return {"id": "f1", "soggetto": {"tipo": "pianta", "piano": "Terra", "quota": 0, "taglio": 1.2, "profondita": 1.25},
            "versioni": [str(uuid.uuid4())], "x": 25, "y": 10, "larga": 200, "alta": 150, "scala": 100, "ruota": 0, "centro": None, "titolo": "",
            "mostra_titolo": True, "cornice": False, "bloccata": False, "nascoste": False, "classi_spente": [], "lente": None, "quote": [], **altro}  # fmt: skip


def foglio(**altro):
    return {**T.foglio_vuoto("A3"), "finestre": [finestra()], **altro}


def pdf(percorso: Path, larga: float, alta: float, disegno: str) -> Path:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject

    w = PdfWriter()
    p = w.add_blank_page(larga * PT, alta * PT)
    f = DecodedStreamObject()
    f.set_data(disegno.encode())
    p[NameObject("/Contents")] = w._add_object(f.flate_encode())
    w.write(percorso)
    return percorso


def linea(x1, y1, x2, y2, penna=0.4, colore="1 0 0"):
    return f"{penna * PT:.2f} w {colore} RG {colore} rg [] 0 d\n{x1 * PT:.2f} {y1 * PT:.2f} m {x2 * PT:.2f} {y2 * PT:.2f} l\nS"


class Fogli(unittest.TestCase):
    def test_foglio_buono(self):
        f = T.controlla_foglio(foglio(annotazioni=[
            {"id": "a", "tipo": "testo", "x": 1, "y": 2, "testo": "Altezza < 2,50 m & così è", "alto": 3},
            {"id": "b", "tipo": "immagine", "x": 1, "y": 2, "larga": 10, "alta": 10, "dati": PNG}]))  # fmt: skip
        self.assertEqual(T.controlla_foglio(copy.deepcopy(f)), f)  # ricontrollato non cambia
        self.assertNotIn("larga", f["annotazioni"][0])
        self.assertEqual(T.scale_foglio(f), "1:100")
        self.assertEqual(T.controlla_foglio(foglio(finestre=[finestra(classi_accese=["IFCSPACE"])]))["finestre"][0]["classi_accese"], ["IFCSPACE"])

    def test_fogli_rifiutati(self):
        casi = {
            "numero infinito": foglio(finestre=[finestra(x=float("inf"))]),
            "nan": foglio(finestre=[finestra(scala=float("nan"))]),
            "scala zero": foglio(finestre=[finestra(scala=0)]),
            "html": foglio(annotazioni=[{"id": "a", "tipo": "testo", "x": 1, "y": 2, "testo": "<img src=x onerror=1>", "alto": 3}]),
            "html nel titolo": foglio(finestre=[finestra(titolo="<b>a</b>")]),
            "html in un campo": foglio(campi={"titolo": "<script>"}),
            "svg": foglio(annotazioni=[{"id": "b", "tipo": "immagine", "x": 1, "y": 2, "larga": 1, "alta": 1, "dati": "data:image/svg+xml;base64,PHN2Zz4="}]),
            "png finto": foglio(annotazioni=[{"id": "b", "tipo": "immagine", "x": 1, "y": 2, "larga": 1, "alta": 1, "dati": "data:image/png;base64,AAAA"}]),
            "id doppi": foglio(finestre=[finestra(), finestra()]),
            "troppe finestre": foglio(finestre=[finestra(id=str(i)) for i in range(T.MAX_FINESTRE + 1)]),
            "versione strana": foglio(finestre=[finestra(versioni=["../../etc"])]),
            "oggetto non previsto": foglio(finestre=[finestra(extra={"a": 1})]),
            "margini": foglio(carta={**T.carta("A4"), "margini": {"sinistra": 200, "destra": 200, "alto": 1, "basso": 1}}),
            "carta enorme": foglio(carta={**T.carta("A4"), "larga": 1e9}),
            "formato": foglio(formato=2),
            "elenco": [],
        }  # fmt: skip
        for nome, f in casi.items():
            with self.subTest(nome), self.assertRaises(T.TavolaNonValida):
                T.controlla_foglio(f)

    def test_immagini_pesanti(self):
        grossa = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * T.MAX_IMMAGINE).decode()
        with self.assertRaisesRegex(T.TavolaNonValida, "troppo grande"):
            T.controlla_foglio(foglio(annotazioni=[{"id": "b", "tipo": "immagine", "x": 1, "y": 2, "larga": 1, "alta": 1, "dati": grossa}]))

    def test_cartiglio_di_aura(self):
        c = T.cartiglio_aura()
        self.assertEqual(c["id"], "aura")
        T.controlla_cartiglio({k: v for k, v in c.items() if k not in ("id", "nome")})
        for f in c["campi"]:  # ogni campo sta nel riquadro
            self.assertLessEqual(f["x"], c["larga"])
            self.assertGreaterEqual(f["x"] - f["larga"], 0)
            self.assertLessEqual(f["y"], c["alta"])

    def test_numeri_e_indici(self):
        self.assertEqual([T.numero_dopo(x) for x in ("A-101", "T09", "Pianta", "12bis", "A99")], ["A-102", "T10", "Pianta 2", "13bis", "A100"])
        self.assertEqual(T.numero_libero("A-101", ["a-101", "A-102"]), "A-103")
        self.assertEqual([T.indice_dopo(x) for x in (None, "00", "09", "99")], ["00", "01", "10", "100"])
        self.assertEqual([T.indice_dopo(x, "lettere") for x in (None, "A", "Z", "AZ")], ["A", "B", "AA", "BA"])

    def test_nomi(self):
        v = {"numero": "A/101", "titolo": "Pianta: piano «Terra» è così?", "revisione": "01"}
        self.assertEqual(T.nomi_file("{numero}_{titolo}_rev{revisione}", [v, v, {**v, "revisione": ""}]),
                         ["A-101_Pianta-piano «Terra» è così_rev01.pdf", "A-101_Pianta-piano «Terra» è così_rev01_2.pdf",
                          "A-101_Pianta-piano «Terra» è così.pdf"])  # fmt: skip
        self.assertEqual(T.nomi_file("{numero}", [{"numero": "../../con"}, {"numero": "CON"}, {"numero": ""}]), ["_con.pdf", "_CON_2.pdf", "tavola.pdf"])
        for m in ("{pippo}", "fisso"):
            with self.assertRaises(T.TavolaNonValida):
                T.controlla_modello_nome(m)


class Pdf(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.d = Path(self.t.name)

    def tearDown(self):
        self.t.cleanup()

    def voci(self):
        a = pdf(self.d / "a.pdf", 420, 297, linea(50, 100, 150, 100))
        b = pdf(self.d / "b.pdf", 841, 594, linea(50, 100, 250, 100))
        return [P.Voce(a, "A-101", "Pianta città", "S1 – Sede", "Architettonico", "s1", "A3", "1:100", "00", "25/12/2026", "Approvata", valori={"numero": "A-101"}),
                P.Voce(b, "A-102", "Prospetto", "S1 – Sede", "Architettonico", "s1", "A1", "1:50", valori={"numero": "A-102"}),
                P.Voce(None, "M-1", "Impianti", "S2 – Altra", "Meccanico", "s2", "A3", errore="Modello non trovato", valori={"numero": "M-1"})]  # fmt: skip

    def test_controllo(self):
        self.assertEqual([round(x) for x in P.controlla(pdf(self.d / "x.pdf", 420, 297, ""))], [420, 297])
        (self.d / "y.pdf").write_bytes(b"<html>")
        with self.assertRaises(P.PdfNonValido):
            P.controlla(self.d / "y.pdf")
        from pypdf import PdfWriter

        w = PdfWriter()
        w.add_blank_page(100, 100)
        w.add_js("app.alert(1)")
        w.write(self.d / "js.pdf")
        with self.assertRaisesRegex(P.PdfNonValido, "azioni"):
            P.controlla(self.d / "js.pdf")

    def test_unico_incompleto(self):
        from pypdf import PdfReader

        f = P.componi(self.voci(), P.Opzioni(titolo="Serie di prova"), self.d / "file")[0]
        self.assertEqual(f["nome"], "Serie di prova_INCOMPLETO.pdf")
        r = PdfReader(self.d / "file" / f["file"])
        self.assertEqual(len(r.pages), 3)
        testo = r.pages[0].extract_text()
        for x in ("ELENCO DEGLI ELABORATI – FILE INCOMPLETO", "Pianta città", "NON SONO IN QUESTO FILE: 1 tavole su 3", "Modello non trovato"):
            self.assertIn(x, testo)
        self.assertEqual([round(float(p.mediabox.width) / PT) for p in r.pages], [297, 420, 841])  # formati misti
        titoli = [x.title for x in r.outline if not isinstance(x, list)]
        self.assertEqual(titoli, ["Elenco degli elaborati", "A-101 – Pianta città (rev. 00)", "A-102 – Prospetto"])
        self.assertIn("INCOMPLETO", r.metadata.title)

    def test_una_per_serie_e_zip(self):
        voci = self.voci()
        voci[2] = P.Voce(voci[0].percorso, "A-101", "Impianti", "S2", "Meccanico", "s2", valori={"numero": "A-101"})
        f = P.componi(voci, P.Opzioni(uscita="serie", elenco=False), self.d / "file")
        self.assertEqual([(x["nome"], x["pagine"]) for x in f], [("S1 – Sede - Architettonico.pdf", 2), ("S2 - Meccanico.pdf", 1)])
        f = P.componi(voci, P.Opzioni(uscita="zip", nome="{numero}"), self.d / "zip")[0]
        with zipfile.ZipFile(self.d / "zip" / f["file"]) as z:
            self.assertEqual(z.namelist(), ["A-101.pdf", "A-102.pdf", "A-101_2.pdf", "_Elenco degli elaborati.xlsx"])
            self.assertIsNone(z.testzip())

    def test_riduzione_grigi_e_filigrana(self):
        from pypdf import PdfReader

        v = self.voci()[1]
        v.filigrana = "NON APPROVATA"
        f = P.componi([v], P.Opzioni(elenco=False, lavora=True, formato="A3", colori="grigi", spessori=2), self.d / "file")[0]
        p = PdfReader(self.d / "file" / f["file"]).pages[0]
        self.assertEqual([round(float(p.mediabox.width) / PT), round(float(p.mediabox.height) / PT)], [420, 297])
        testo = p.extract_text()
        self.assertIn("RIDOTTA in A3 da A1", testo)
        self.assertIn("1:50 = 1:100", testo)
        self.assertIn("NON APPROVATA", testo)
        dati = p.get_contents().get_data()
        self.assertIn(b"0.299 0.299 0.299 RG", dati)
        self.assertIn(b"%.3f w" % (round(0.4 * PT, 2) * 2), dati)

    def test_scala_tonda(self):
        self.assertEqual([P.tonda(x) for x in (200.24, 99.9, 141.4, 70.7)], [200, 100, 141, 71])

    def test_confronto(self):
        a = pdf(self.d / "a.pdf", 100, 100, linea(10, 20, 90, 20, 2, "0 0 0") + "\n" + linea(10, 50, 90, 50, 2, "0 0 0"))
        b = pdf(self.d / "b.pdf", 100, 100, linea(10, 20, 90, 20, 2, "0 0 0") + "\n" + linea(10, 80, 90, 80, 2, "0 0 0"))
        png, diversi = P.confronto(a, b, 400)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertAlmostEqual(diversi, 2 * 82 * 2 / 10000, delta=0.01)
        import struct
        import zlib

        i = png.index(b"IDAT")
        punti = zlib.decompress(png[i + 4 : i + 4 + struct.unpack(">I", png[i - 4 : i])[0]])
        passo = 400 * 3 + 1
        colore = lambda x, y: tuple(punti[(400 - y * 4) * passo + 1 + x * 12 :][:3])
        self.assertEqual([colore(50, y) for y in (20, 50, 80, 65)], [(0, 0, 0), (255, 0, 0), (0, 0, 255), (255, 255, 255)])
        self.assertEqual(P.confronto(a, a, 400)[1], 0)

    def test_archivio(self):
        stampa, tavola = str(uuid.uuid4()), str(uuid.uuid4())
        dati = pdf(self.d / "x.pdf", 420, 297, linea(1, 1, 2, 2)).read_bytes()
        import hashlib
        import io

        base = self.d / "BIM"
        base.mkdir()
        sha = hashlib.sha256(dati).hexdigest()
        self.assertEqual(T.scrivi_pezzo(base, stampa, tavola, 0, io.BytesIO(dati[:100]), len(dati)), 100)
        with self.assertRaisesRegex(A.ErroreArchivio, "non è uguale"):
            T.chiudi_pdf(base, stampa, tavola, len(dati), sha)
        with self.assertRaisesRegex(A.ErroreArchivio, "ricominciare"):
            T.scrivi_pezzo(base, stampa, tavola, 500, io.BytesIO(b""), len(dati))
        T.scrivi_pezzo(base, stampa, tavola, 100, io.BytesIO(dati[100:]), len(dati))
        T.chiudi_pdf(base, stampa, tavola, len(dati), sha)
        rel, n, s = T.archivia_revisione(base, stampa, tavola, 1, sha)
        self.assertEqual((n, s), (len(dati), sha))
        p = T.pdf_revisione(base, rel, sha)
        p.chmod(0o644)
        p.write_bytes(dati + b" ")
        with self.assertRaisesRegex(A.ErroreArchivio, "cambiato fuori"):
            T.pdf_revisione(base, rel, sha)
        for cattivo in ("..", "../x", "a" * 36):
            with self.assertRaises(A.ErroreArchivio):
                T.pdf_stampa(base, cattivo, tavola)


if __name__ == "__main__":
    unittest.main()
