"""Manutenzione (23/12/2026): archivio dei documenti sul disco e regole degli adempimenti dei nuovi impianti.

    python -m unittest common.tests.test_manutenzione_fascicolo
"""

from __future__ import annotations

import shutil
import io
import os
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest import mock

from common.manutenzione import archivio as A
from common.manutenzione import fascicolo as F
from common.manutenzione import nuovi_impianti as N
from common.manutenzione import stato as S
from common.manutenzione.base import MATERIE


def docx() -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", "<x/>")
    return b.getvalue()


class Archivio(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.base = Path(self._t.name) / "archivio"
        self.rete = Path(self._t.name) / "rete"
        self.base.mkdir()
        self.rete.mkdir()
        p = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(self.base), A.AMBIENTE_RETE: rf"\\srv\dati={self.rete}"})
        p.start()
        self.addCleanup(p.stop)

    def test_radice(self):
        r = A.radice_ambito(r"MANUTENZIONE\Nord", "1 – Nord")
        self.assertEqual((r.cartella, r.salvato), (self.base / "MANUTENZIONE" / "Nord", "MANUTENZIONE/Nord"))
        r = A.radice_ambito(r"\\SRV\dati\Impianti\Nord", "1 – Nord")  # condivisione montata: anche con altre maiuscole
        self.assertEqual((r.cartella, r.salvato), (self.rete / "Impianti" / "Nord", "//srv/dati/Impianti/Nord"))
        self.assertEqual(A.radice_ambito(r"\\srv\dati", "1").salvato, "//srv/dati")
        for percorso, testo in ((None, "Patrimonio → Ambiti"), ("  ", "Nessun file"), (r"\\altro\dati\Nord", "percorso di rete"),
                                (r"\\srv\dati2\Nord", "percorso di rete"), (r"T:\Nord", "disco"), ("/etc", "barra iniziale"),
                                ("A/../../etc", "non valida"), ("A/.git", "non valida"), (".", "tutto l'archivio")):  # fmt: skip
            with self.subTest(percorso), self.assertRaises(A.ArchivioNonDisponibile) as e:
                A.radice_ambito(percorso, "1 – Nord")
            self.assertIn(testo, str(e.exception))
        self.assertEqual(list(self.base.iterdir()), [])  # guardare non crea niente
        with mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(self.base / "manca")}), self.assertRaises(A.ArchivioNonDisponibile):
            A.radice_ambito("X", "1")

    def test_suddivisione(self):
        r = A.radice_ambito("M", "1")
        c = {"sede": A.DatiSede("9XYZ", "Ospedale: «A/B»", "Città", "ospedale"), "padiglione": None, "materia": "fgas", "tipo": "ricevuta", "data": date(2024, 5, 1)}
        rel = lambda p: p.relative_to(r.cartella).as_posix()  # noqa: E731
        self.assertEqual(rel(A.cartella_documento(r, c)), "Frigo/9XYZ città")
        # la cartella della sede si riusa anche se la denominazione cambia; «9XY_» non è la stessa sede
        (r.cartella / "Frigo" / "9xyz - Vecchio nome" / "Libretti").mkdir(parents=True)
        (r.cartella / "Frigo" / "9XYZ2_Altra").mkdir()
        self.assertEqual(rel(A.cartella_documento(r, c)), "Frigo/9xyz - Vecchio nome")
        self.assertEqual(rel(A.cartella_documento(r, c, None, "9xyz - Vecchio nome/Libretti")), "Frigo/9xyz - Vecchio nome/Libretti")
        for sotto in ("Manca", "../Fuori"):
            with self.assertRaises(A.PercorsoNonAmmesso):
                A.cartella_documento(r, c, None, sotto)
        with self.assertRaises(A.ArchivioNonDisponibile):  # materia senza cartella indicata
            A.cartella_documento(r, {**c, "materia": "sanitaria"})
        # un'altra regola: si cambia solo il modello; i livelli vuoti si saltano
        self.assertEqual(rel(A.cartella_documento(r, c, "{materia}/{sede}/{padiglione}/{tipo}")), "F-gas/9xyz - Vecchio nome/ricevuta")
        self.assertEqual(rel(A.cartella_documento(r, {**c, "padiglione": ("9XYZ001", None)}, "{sede}/{padiglione}")), "Frigo/9XYZ001")
        with self.assertRaises(A.PercorsoNonAmmesso):
            A.cartella_documento(r, c, "{boh}")
        self.assertRegex(A.SUDDIVISIONE, r"^[^\\]+$")
        with self.assertRaises(A.PercorsoNonAmmesso):  # un codice che prova a uscire
            A.cartella_documento(r, {**c, "sede": A.DatiSede("..", "../../x")})
        # il codice si riconosce dovunque sia nel nome; UPS: cartella che contiene solo oggetti della sede
        codici = {"9XYZ", "9ABC"}
        for nome, atteso in (("d_9xyz città", "9XYZ"), ("9XYZ-UPS0001. Sala", "9XYZ"), ("9 ABC Ospedale", "9ABC"), ("9XYZ2_Altra", None), ("Varie", None),
                             ("d9XYZ città", "9XYZ"), ("t9abc", "9ABC"), ("x9XYZ", None), ("d9XYZ2", None), ("Varie d9XYZ", None)):
            self.assertEqual(A.codice_nel_nome(nome, codici), atteso, nome)
        (r.cartella / "UTA" / "Ospedale" / "9ABC-UTA1").mkdir(parents=True)
        (r.cartella / "UTA" / "Presidi" / "9ABC-1").mkdir(parents=True)
        (r.cartella / "UTA" / "Presidi" / "9XYZ-1").mkdir()
        i = A.indice(r, "uta", codici)
        self.assertEqual({k: v["cartelle"] for k, v in i["sedi"].items()}, {"9ABC": ["Ospedale", "Presidi/9ABC-1"], "9XYZ": ["Presidi/9XYZ-1"]})
        self.assertEqual(i["altre"], ["Presidi"])
        for d, atteso in ((A.DatiSede("9ABC", codici=frozenset(codici)), "Ospedale"), (A.DatiSede("9XYZ", codici=frozenset(codici)), "9xyz - Vecchio nome"),
                          (A.DatiSede("9NEW", "Via Roma", "Città", "distretto"), "d_9NEW Via Roma")):
            self.assertEqual(A.cartella_sede(r.cartella, r.cartella / "UTA", d), atteso)
        # prefisso attaccato, come nelle procedure: la cartella c'è già (nella materia o in un'altra) e non se ne crea una nuova
        nuova = A.DatiSede("9NEW", "Via Roma", "Città", "distretto")
        (r.cartella / "Quadri" / "d9NEW città").mkdir(parents=True)
        for materia in ("Quadri", "UTA"):
            self.assertEqual(A.cartella_sede(r.cartella, r.cartella / materia, nuova), "d9NEW città")
        self.assertEqual(A.indice(r, "quadri", {"9NEW"}), {"sedi": {"9NEW": {"cartelle": ["d9NEW città"], "file": []}}, "altre": []})
        shutil.rmtree(r.cartella / "Quadri")
        shutil.rmtree(r.cartella / "UTA")
        self.assertEqual(A.sottocartelle(r.cartella), ["Frigo", "Frigo/9xyz - Vecchio nome", "Frigo/9xyz - Vecchio nome/Libretti", "Frigo/9XYZ2_Altra"])

    def test_nomi_e_scrittura(self):
        d = date(2026, 1, 9)
        self.assertEqual(A.nome_file(r"C:\tmp\..\Verb. n.1?.PDF", "verbale di verifica", d), "20260109_verbale-di-verifica_Verb. n.1.pdf")
        self.assertEqual(A.nome_file("atto.pdf.p7m", "altro", d), "20260109_altro_atto.pdf.p7m")
        self.assertEqual(A.nome_file("../../.pdf", "altro", d), "20260109_altro_pdf")
        c = self.base / "x"
        a = A.scrivi(c, "a.pdf", b"%PDF 1")
        b = A.scrivi(c, "a.pdf", b"%PDF 2")
        uguale = A.scrivi(c, "a.pdf", b"%PDF 2")
        self.assertEqual((a.file.name, b.file.name, uguale.file.name, uguale.nuovo), ("a.pdf", "a_2.pdf", "a_2.pdf", False))
        self.assertEqual(a.file.read_bytes(), b"%PDF 1")
        for n in ("../b.pdf", ".b", "a:b.pdf", ""):
            with self.assertRaises(A.PercorsoNonAmmesso):
                A.scrivi(c, n, b"x")

    def test_contenuto(self):
        self.assertEqual(A.controlla_contenuto("a.PDF", b"%PDF-1.7"), ".pdf")
        A.controlla_contenuto("a.docx", docx())
        for nome, contenuto in (("a.exe", b"MZ"), ("a.pdf", b"<html>"), ("a.xlsx", docx()), ("a.pdf", b""), ("a", b"x"), ("a.html", b"<p>")):
            with self.subTest(nome), self.assertRaises(A.FileNonAmmesso):
                A.controlla_contenuto(nome, contenuto)

    def test_sfoglia_e_collega(self):
        r = A.radice_ambito("M", "1")
        self.assertEqual(A.sfoglia(r)["file"], [])  # la cartella non c'è ancora
        (r.cartella / "Sede").mkdir(parents=True)
        (r.cartella / "Sede" / "a.pdf").write_bytes(b"%PDF")
        (r.cartella / "script.sh").write_text("x")
        (r.cartella / ".nascosto.pdf").write_text("x")
        segreto = Path(self._t.name) / "segreto.pdf"
        segreto.write_text("x")
        (r.cartella / "furbo.pdf").symlink_to(segreto)
        s = A.sfoglia(r)
        self.assertEqual(([c["nome"] for c in s["cartelle"]], s["file"]), (["Sede"], []))
        self.assertEqual(A.sfoglia(r, "Sede")["file"][0]["percorso"], "Sede/a.pdf")
        f = A.file_da_collegare(r, "Sede/a.pdf")
        self.assertEqual(r.salva(f), "M/Sede/a.pdf")
        self.assertTrue(A.file_salvato("M/Sede/a.pdf").samefile(f))
        for p in ("../M/Sede/a.pdf", "furbo.pdf", "script.sh", "", "Sede", "manca.pdf"):
            with self.subTest(p), self.assertRaises((A.PercorsoNonAmmesso, A.FileNonAmmesso)):
                A.file_da_collegare(r, p)
        self.assertEqual(A.presente("M/Sede/a.pdf"), (True, 4, None))
        self.assertFalse(A.presente("M/manca.pdf")[0])
        self.assertIn("percorso di rete", A.presente("//altro/x/a.pdf")[2])


class Regole(unittest.TestCase):
    def codici(self, **d) -> dict[str, dict]:
        return {x["regola"]: x for x in N.proposta(d)}

    def test_tabella_coerente(self):
        self.assertEqual(len(N.PER_CODICE), len(N.REGOLE))
        colonne = N.NuovoImpianto.__table__.columns
        limiti = N.Adempimento.__table__.columns
        for r in N.REGOLE:
            with self.subTest(r.codice):
                self.assertTrue(set(r.tipi) <= set(N.TIPI) and set(r.operazioni) <= set(N.OPERAZIONI))
                self.assertIn(r.materia, MATERIE)
                self.assertTrue(r.norma)
                for campo, op, v in r.se:
                    self.assertTrue(campo in colonne and op in N._OP and v is not None)
                    if campo == "contenuto":
                        self.assertIn(v, N.CONTENUTI)
                for campo, testo in (("che_cosa", r.che_cosa), ("quando", r.quando), ("norma", r.norma), ("regola", r.codice)):
                    self.assertLessEqual(len(testo), limiti[campo].type.length)
        for t in set(N.TIPI) - {"altro"}:
            for o in N.OPERAZIONI:
                self.assertTrue(self.codici(tipo=t, operazione=o), (t, o))

    def test_soglie(self):
        c = {"tipo": "caldaia", "operazione": "installato", "data_esercizio": date(2026, 1, 31), "data_fine_lavori": date(2026, 1, 15)}
        self.assertEqual({"caldaia_inail", "caldaia_verifica", "caldaia_vvf"} & set(self.codici(**c, potenza_kw=35)), set())
        self.assertEqual({"caldaia_inail", "caldaia_verifica", "caldaia_vvf"} & set(self.codici(**c, potenza_kw=116)), {"caldaia_inail"})
        p = self.codici(**c, potenza_kw=116.01)
        self.assertTrue({"caldaia_verifica", "caldaia_vvf"} <= set(p))
        self.assertEqual(p["caldaia_criter"]["termine"], date(2026, 3, 2))  # 31/1 + 30 giorni
        self.assertNotIn("caldaia_emissioni", self.codici(**c, potenza_kw=999.99))
        self.assertIn("caldaia_emissioni", self.codici(**c, potenza_kw=1000))
        # senza la potenza niente si scarta: resta da valutare, e dice che cosa manca
        senza = self.codici(**c)
        self.assertIn("Potenza", senza["caldaia_vvf"]["valutare"])
        self.assertNotIn("frigo_criter", senza)

    def test_termini(self):
        a = self.codici(tipo="ascensore", operazione="installato", data_conformita="2026-01-01")
        self.assertEqual(a["ascensore_comune"]["termine"], date(2026, 3, 2))
        self.assertIn("manca la data di fine dei lavori", a["dico"]["valutare"])
        t = self.codici(tipo="terra", operazione="dismesso", data_esercizio=date(2026, 1, 1))
        self.assertEqual(set(t), {"terra_cessazione"})
        self.assertIsNone(t["terra_cessazione"]["termine"])  # «tempestivamente»: nessun numero inventato

    def test_contenuto_del_serbatoio(self):
        g = self.codici(tipo="serbatoio", operazione="installato", contenuto=N.CONTENUTI[0], capacita_mc=10)
        self.assertIn("serbatoio_vvf_liquidi", g)
        self.assertNotIn("serbatoio_accise", g)  # superiore a 10 m³
        o = self.codici(tipo="serbatoio", operazione="installato", contenuto=N.CONTENUTI[2], capacita_mc=3)
        self.assertEqual({x for x in o if "vvf" in x}, {"serbatoio_vvf_ossigeno"})
        self.assertNotIn("fgas_banca", self.codici(tipo="frigorifera", operazione="installato", co2eq_t=0))


class Colori(unittest.TestCase):
    def test_mai_verde_senza_date(self):
        def s(*a):
            x = S.Stato()
            x.aggiungi(*a)
            return x
        self.assertEqual([s(*a, None).colore for a in ((1, 1, 1, 1, 0), (0, 1, 1, 1, 0), (0, 0, 1, 0, 0), (0, 0, 1, 1, 0), (0, 0, 1, 0, 1), (0, 0, 0, 3, 0), (0, 0, 0, 0, 0))],
                         ["rosso", "giallo", "verde", "grigio", "grigio", "grigio", "grigio"])  # fmt: skip
        self.assertEqual(s(0, 0, 1, 2, 1, None).testo(), "nessuna scadenza vicina, 2 righe senza data, 1 da completare")
        self.assertEqual(s(0, 0, 0, 1, 0, None).testo(), "1 riga senza data")
        self.assertEqual(S.Stato().testo(), "nessun dato nei registri")

    def test_enti_e_limite(self):
        for _, materie in F.ENTI.values():
            self.assertTrue(set(materie) <= set(MATERIE))
        with mock.patch.dict(os.environ, {"AURA_FASCICOLO_MAX_MB": "boh"}):
            self.assertEqual(F.max_byte(), F.MAX_FILE_MB * 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
