"""Fascicolo dell'opera (common/procedimento/fascicolo_opera.py): elenco dei documenti attesi, stati, nomi nello zip, pacchetto.
    python -m unittest common.tests.test_fascicolo_opera
"""

from __future__ import annotations

import hashlib
import io
import os
import tempfile
import unittest
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from openpyxl import load_workbook

from common.fasi_contratti import FASI_V06
from common.procedimento import fascicolo_opera as F
from common.procedimento import regole as R
from common.procedimento import stato as S
from common.tests.firme_finte import Persona

LAVORI = R.Affidamento(R.LAVORI, R.C36, R.DIRETTO, Decimal(90000), False, date(2026, 5, 1))


def scelta(**k):
    return SimpleNamespace(**{"non_necessario": False, "motivo": None, "abbinati": None, "versione": 1, "modificato_da": "x", **k})


def sezione(file=(), scelte=None, atti=None, a=LAVORI, cartella=None, fasi=None, attesi=None, **altro):
    f = [x if isinstance(x, F.File) else F.File(x[:2], x, 1_700_000_000, 10) for x in file]
    return F.sezione("1", "26L01 Lavori", cartella, S.costruisci(a, scelte=fasi or {}), f, attesi or F.attesi(), scelte or {}, atti or {}, a.natura, **altro)


def riga(s, codice):
    return next(r for r in s.righe if r.atteso.codice == codice)


class Seme(unittest.TestCase):
    def test_elenco_di_partenza(self):
        attesi, fasi = F.attesi(), {f.codice for f in FASI_V06}
        self.assertEqual(len({a.codice for a in attesi}), len(attesi))
        for a in attesi:
            self.assertIn(a.fase, fasi)
            self.assertTrue(a.codice.startswith(a.fase) and len(a.codice) <= 40 and a.parole, a.codice)
            self.assertTrue(a.natura in F.NATURE and a.obbligo in F.OBBLIGHI, a.codice)
        for d in F.destinatari().values():
            self.assertLessEqual(set(d["fasi"]), fasi)

    def test_modifiche_dell_ente(self):
        righe = [SimpleNamespace(codice="29-polizza", fase="29", nome="Polizza CAR", parole=None, natura="lavori", obbligo="sempre", attivo=True),
                 SimpleNamespace(codice="ente-1", fase="29", nome="Mio documento", parole="mio", natura="tutti", obbligo="regola", attivo=False)]  # fmt: skip
        per = {a.codice: a for a in F.attesi(righe)}
        self.assertEqual((per["29-polizza"].nome, per["29-polizza"].origine, per["ente-1"].origine, per["29-contratto"].origine), ("Polizza CAR", "modificato", "ente", "aura"))
        self.assertNotIn("ente-1", {r.atteso.codice for r in sezione(attesi=F.attesi(righe)).righe})

    def test_riconoscimento(self):
        for parole, nome, atteso in (("sal; stato avanzament", "SAL 02 firmato.pdf", True), ("sal", "Sala d'attesa.pdf", False), ("sal", "SAL2.pdf", True), ("conto final", "Conto_finale.pdf", True),
                                     ("conto final", "Conto corrente.pdf", False), ("regolarit contributiv", "Regolarità contributiva.pdf", True), ("", "x.pdf", False), ("cre", "CREDITI.pdf", False)):  # fmt: skip
            self.assertEqual(F.riconosce(parole, nome), atteso, (parole, nome))


class Stati(unittest.TestCase):
    def test_automatici(self):
        s = sezione(["29_Contratto/Contratto firmato.pdf.p7m", "54_Ultimazione/scansione001.pdf"], atti={"91": [{"id": "a", "nome": "Certificato di regolare esecuzione"}]})
        self.assertEqual(riga(s, "29-contratto").stato, F.PRESENTE)
        self.assertEqual(riga(s, "29-polizza").stato, F.DA_VERIFICARE)  # serve in alcuni casi
        self.assertEqual(riga(s, "54-ultimazione").stato, F.DA_VERIFICARE)
        self.assertIn("abbina quello giusto", riga(s, "54-ultimazione").perche)
        self.assertEqual(riga(s, "47-consegna").stato, F.MANCANTE)
        self.assertEqual(riga(s, "05-decisione").stato, F.NON_NECESSARIO)  # affidamento diretto
        self.assertEqual(riga(s, "52-proroga").stato, F.DA_VERIFICARE)
        self.assertEqual(riga(s, "91-cre").stato, F.DA_VERIFICARE)
        self.assertIn("scritto in AURA", riga(s, "91-cre").perche)
        self.assertNotIn("47-avvio", {r.atteso.codice for r in s.righe})  # solo per servizi e forniture
        self.assertEqual(sum(s.conti().values()), len(s.righe))
        self.assertEqual(sum(s.conti({"29"}).values()), 3)

    def test_scelte(self):
        s = sezione(["48_Esecuzione/scan.pdf"], {"47-consegna": scelta(abbinati=["48_Esecuzione/scan.pdf"]), "54-ultimazione": scelta(non_necessario=True, motivo="Lavori sospesi"),
                                                 "34-relazione": scelta(abbinati=["34_Esecutivo/sparito.pdf"]), "20-durc": scelta()})  # fmt: skip
        self.assertEqual((riga(s, "47-consegna").stato, riga(s, "47-consegna").a_mano), (F.PRESENTE, True))
        self.assertEqual((riga(s, "54-ultimazione").stato, riga(s, "54-ultimazione").perche), (F.NON_NECESSARIO, "Lavori sospesi"))
        self.assertEqual((riga(s, "34-relazione").stato, riga(s, "34-relazione").mancano), (F.DA_VERIFICARE, ["34_Esecutivo/sparito.pdf"]))
        self.assertEqual(riga(s, "20-durc").stato, F.MANCANTE)  # una scelta svuotata non conta

    def test_scelta_sulla_fase_e_obbligo(self):
        fasi = {"47": SimpleNamespace(necessaria=False, completata=None, motivo="Consegna unica")}
        self.assertEqual((riga(sezione(fasi=fasi), "47-consegna").stato, riga(sezione(fasi=fasi), "47-consegna").perche), (F.NON_NECESSARIO, "Consegna unica"))
        sempre = [F.Atteso("x", "52", "Sempre", "x", obbligo="sempre")]
        self.assertEqual(sezione(attesi=sempre).righe[0].stato, F.MANCANTE)
        ignota = sezione(a=R.Affidamento())  # codice e natura ignoti: niente «mancante» inventati
        self.assertEqual(ignota.conti()[F.MANCANTE], 0)
        self.assertLess({"47-avvio", "47-consegna"}, {r.atteso.codice for r in ignota.righe})


class DallaContabilita(unittest.TestCase):
    def test_sal_e_certificati(self):
        s = sezione(["45_Fatture/45_fattura 1.pdf"])
        F.dalla_contabilita(s.righe, {"49-sal": [("SAL n. 1", True), ("SAL n. 2", False)], "49-certificati": [("certificato n. 1", True)]})
        self.assertEqual(riga(s, "49-sal").stato, F.DA_VERIFICARE)
        self.assertIn("senza copia firmata: SAL n. 2; firmati: SAL n. 1", riga(s, "49-sal").perche)
        self.assertEqual(riga(s, "49-certificati").stato, F.PRESENTE)
        self.assertIn("non entra nel pacchetto", riga(s, "49-certificati").perche)
        self.assertNotIn("Contabilità", riga(s, "49-finale").perche)

    def test_la_scelta_a_mano_resta(self):
        s = sezione(scelte={"49-sal": scelta(non_necessario=True, motivo="unico pagamento")})
        F.dalla_contabilita(s.righe, {"49-sal": [("SAL n. 1", True)]})
        self.assertEqual(riga(s, "49-sal").stato, F.NON_NECESSARIO)


class Pacchetto(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.base = Path(self.t.name) / "contratto"
        for nome, dati in {"29_Contratto/Contratto.pdf": b"%PDF-1.4 uno", "29_Contratto/CONTRATTO.PDF": b"%PDF-1.4 due", "54_Ultimazione/sub/Fine lavori.txt": b"=fine",
                           "54_Ultimazione/busta.p7m": b"0rovinata"}.items():  # fmt: skip
            (self.base / nome).parent.mkdir(parents=True, exist_ok=True)
            (self.base / nome).write_bytes(dati)
        righe = [(p.relative_to(self.base).as_posix()[:2], p.relative_to(self.base).as_posix(), int(p.stat().st_mtime)) for p in sorted(self.base.rglob("*")) if p.is_file()]
        self.s = sezione(F.elenca(self.base, righe), cartella=self.base)

    def zip(self, voci, fasi=None):
        b = io.BytesIO()
        esito = F.scrivi_zip(b, "Fascicolo", [self.s], voci, fasi, [("Destinatario", "=Collaudatore")])
        self.assertEqual((esito["sha256"], esito["byte"]), (hashlib.sha256(b.getvalue()).hexdigest(), len(b.getvalue())))
        return zipfile.ZipFile(io.BytesIO(b.getvalue()))

    def test_scelta_e_nomi(self):
        voci = F.scegli([self.s], None, set())
        self.assertEqual(len({v.nome.lower() for v in voci}), 4)  # maiuscole e minuscole: su Windows sarebbero lo stesso file
        self.assertTrue(all(v.nome.startswith("26L01 Lavori/") for v in voci))
        self.assertEqual({v.file.fase for v in F.scegli([self.s], {"54"}, set())}, {"54"})
        self.assertEqual(len(F.scegli([self.s], {"54"}, {("1", "54_Ultimazione/busta.p7m")})), 1)
        self.assertEqual(len(F.scegli([self.s], {"54"}, {("2", "54_Ultimazione/busta.p7m")})), 2)  # di un altro contratto

    def test_contenuto_e_indice(self):
        (self.base / "29_Contratto/Contratto.pdf").unlink()  # sparito fra la lettura e la copia
        voci = F.scegli([self.s], None, set())
        z = self.zip(voci)
        self.assertIsNone(z.testzip())
        nomi = set(z.namelist())
        self.assertEqual(len(nomi), 5)
        self.assertLessEqual({"Indice.xlsx", "Indice.html"}, nomi)
        fine = next(v for v in voci if v.nome.endswith("Fine lavori.txt"))
        self.assertEqual((fine.sha256, z.read(fine.nome)), (hashlib.sha256(b"=fine").hexdigest(), b"=fine"))
        wb = load_workbook(io.BytesIO(z.read("Indice.xlsx")))
        self.assertEqual(wb.sheetnames, ["File", "Documenti attesi"])
        testi = [str(c.value) for w in wb for r in w.iter_rows() for c in r if c.value is not None]
        self.assertTrue(any("Non copiato" in x for x in testi) and any("Firma non leggibile" in x for x in testi) and any("Nessuna firma" in x for x in testi))
        self.assertTrue(all(c.data_type != "f" for w in wb for r in w.iter_rows() for c in r))
        pagina = z.read("Indice.html").decode()
        self.assertIn("Verbale di consegna", pagina)
        self.assertIn("Mancante", pagina)
        solo = self.zip(F.scegli([self.s], {"54"}, set()), {"54"}).read("Indice.html").decode()
        self.assertNotIn("Verbale di consegna", solo)

    def test_niente_fuori_dalla_cartella(self):
        fuori = Path(self.t.name) / "segreto.txt"
        fuori.write_text("segreto")
        (self.base / "54_Ultimazione/busta.p7m").unlink()
        os.symlink(fuori, self.base / "54_Ultimazione/busta.p7m")
        voci = F.scegli([self.s], {"54"}, set()) + [F.Voce(self.s, F.File("54", "../segreto.txt", 0, 1), "x/segreto.txt")]
        z = self.zip(voci)
        self.assertFalse(any(b"segreto" == z.read(n) for n in z.namelist()))
        self.assertEqual(sum(v.errore is not None for v in voci), 2)

    def test_limite(self):
        with mock.patch.object(F, "max_byte", lambda: 20), self.assertRaises(F.PacchettoTroppoGrande):
            self.zip(F.scegli([self.s], None, set()))

    def test_firma(self):
        self.assertEqual(F.firma(b"%PDF-1.4")["firme"], 0)
        busta = Persona("Mario", "Rossi", "RSSMRA70A01H501S").cades(b"%PDF-1.4 documento")
        r = F.firma(busta)
        self.assertEqual((r["firme"], r["firmatari"], r["integra"], r["testo"]), (1, ["MARIO ROSSI"], True, "Una firma nel file: MARIO ROSSI"))
        self.assertNotIn("valid", r["testo"].lower())
        self.assertIsNone(F.firma(b"0rovinata")["firme"])
        self.assertIn("solo i file", F.firma_di(self.base, "54_Ultimazione/sub/Fine lavori.txt")["testo"])
        with mock.patch.object(F, "MAX_FIRMA", 3):
            self.assertIn("troppo grande", F.firma_di(self.base, "29_Contratto/Contratto.pdf")["testo"])


if __name__ == "__main__":
    unittest.main()
