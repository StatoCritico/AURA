"""Proposte di contratto dei RUP (10/12/2026): controllo dei CIG e dei CUP, campi obbligatori, oggetto
compatto, cartella secondo le regole v04 (anche AQ e contratti applicativi) su una radice temporanea,
codice di riserva, dichiarazioni di conflitto di interessi di RUP e DEC/DL in ODT (senza codice fiscale
né data di nascita, anche da un modello dell'ufficio).
    python -m pytest common/tests/test_proposte_contratti.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

from common import odt  # noqa: E402
from common.contratti import cig as C  # noqa: E402
from common.contratti import moduli_avvio as M  # noqa: E402
from common.contratti import proposte as P  # noqa: E402

# CIG reali (pubblici, dall'ANAC) dei tre sistemi
VALIDI = ("7873253DE6", "Z43256D3A4", "B16115C15A", "A0097FEE5B")
NON_VALIDI = ("945275977F", "Z286855492")

COMPLETA = {
    "categoria": "L", "oggetto_rup": "Rifacimento della copertura del padiglione principale",
    "oggetto_esteso": "Lavori di rifacimento della copertura del padiglione principale dell'Ospedale di Lugo",
    "motivazione": "Infiltrazioni d'acqua nei reparti", "importo_stimato": "120000", "procedura": "negoziata",
    "finanziamento": "aziendale", "ambito": "RA", "dec_nome": "Ing. Carla Esempio",
}  # fmt: skip


class Cig(unittest.TestCase):
    def test_validi_e_sistemi(self):
        for c in VALIDI:
            self.assertTrue(C.cig_valido(c), c)
            self.assertIsNone(C.messaggio_cig(c))
        self.assertTrue(C.cig_valido(" 7873253de6 "))  # spazi e minuscole
        self.assertEqual([C.sistema_cig(c) for c in VALIDI], ["simog", "smartcig", "pcp", "pcp"])

    def test_non_validi(self):
        for c in NON_VALIDI:
            self.assertFalse(C.cig_valido(c), c)
            self.assertIn("controllo", C.messaggio_cig(c))
        for c in ("", "123", "ZZZZZZZZZZ", "Q123456789", "B12345678G"):
            self.assertFalse(C.cig_valido(c), c)
        self.assertIn("10 caratteri", C.messaggio_cig("123"))

    def test_correzioni(self):
        # un carattere sbagliato e due vicini scambiati: la correzione giusta è fra le proposte
        self.assertIn("7873253DE6", C.correzioni_possibili("7873253DE7"))
        self.assertIn("Z43256D3A4", C.correzioni_possibili("Z43265D3A4"))
        self.assertEqual(C.correzioni_possibili("7873253DE6"), [])
        self.assertTrue(all(C.cig_valido(x) for x in C.correzioni_possibili("945275977F")))

    def test_cup(self):
        self.assertTrue(C.cup_valido("J91B25000010005"))
        self.assertTrue(C.cup_valido("j91b25000010005"))
        self.assertFalse(C.cup_valido("J91B2500001000"))
        self.assertFalse(C.cup_valido("191B25000010005"))


class Controllo(unittest.TestCase):
    def test_vuota_e_completa(self):
        errori = P.controlla({})
        self.assertEqual(set(errori), set(P.OBBLIGATORI))
        self.assertEqual(P.controlla(COMPLETA), {})

    def test_regole(self):
        e = P.controlla({**COMPLETA, "oggetto_rup": "corto", "importo_stimato": 0, "dec_email": "non-email",
                         "oggetto_compatto": "Con spazi", "categoria": "U"})  # fmt: skip
        # gli oggetti esteso e compatto non sono del RUP (decisione dell'11/12): non si controllano qui
        self.assertEqual(set(e), {"oggetto_rup", "importo_stimato", "dec_email", "categoria"})
        self.assertNotIn("oggetto_esteso", P.OBBLIGATORI)
        self.assertEqual(P.controlla({k: v for k, v in COMPLETA.items() if k != "oggetto_esteso"}), {})
        self.assertIn("padre_id", P.controlla({**COMPLETA, "procedura": "contratto_applicativo"}))
        # CUP: obbligatorio con il PNRR, ognuno valido, elenco (anche un solo codice come testo)
        self.assertIn("almeno un CUP", P.controlla({**COMPLETA, "finanziamento": "pnrr"})["cup"])
        self.assertIn("X1", P.controlla({**COMPLETA, "finanziamento": "pnrr", "cup": ["J91B25000010005", "x1"]})["cup"])
        self.assertEqual(P.controlla({**COMPLETA, "finanziamento": "pnrr", "cup": ["J91B25000010005"]}), {})
        self.assertEqual(P.codici_cup("j91b25000010005"), ["J91B25000010005"])
        self.assertEqual(P.codici_cup(["A", " a", "B"]), ["A", "B"])
        self.assertIn("procedura", P.controlla({**COMPLETA, "procedura": "inventata"}))

    def test_accordi_quadro_solo_l_o_s(self):
        self.assertEqual(P.controlla({**COMPLETA, "categoria": "S"}, tipo_sigla="AQ"), {})
        self.assertIn("L (lavori) o S", P.controlla({**COMPLETA, "categoria": "F"}, tipo_sigla="AQ")["categoria"])
        e = P.controlla({**COMPLETA, "categoria": "F", "procedura": "contratto_applicativo", "padre_id": 2})
        self.assertIn("categoria", e)

    def test_oggetto_esteso_dell_amministrativo(self):
        self.assertEqual(P.controlla_oggetto_esteso("  "), {"oggetto_esteso": P.CONFERMA_OGGETTO})
        self.assertIn("oggetto compatto", P.controlla_oggetto_esteso("di del della")["oggetto_esteso"])
        self.assertEqual(P.controlla_oggetto_esteso(COMPLETA["oggetto_esteso"]), {})
        # il compatto nasce dall'esteso
        self.assertEqual(P.proponi_oggetto_compatto(COMPLETA["oggetto_esteso"]), "LavoriRifacimento")

    def test_oggetto_compatto(self):
        self.assertEqual(P.proponi_oggetto_compatto("Manutenzione del verde delle sedi di Ravenna"), "ManutenzioneVerdeSedi")
        self.assertEqual(P.proponi_oggetto_compatto("Lavori PNRR all'Ospedale di Faenza"), "LavoriPNRROspedaleFaenza")
        self.assertEqual(P.proponi_oggetto_compatto("Città più già"), "CittaPiuGia")
        lungo = P.proponi_oggetto_compatto("Elettrocardiografopolifunzionale portatile")
        self.assertLessEqual(len(lungo), 25)
        self.assertEqual(P.proponi_oggetto_compatto(None), "")


class Cartella(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.radice = Path(self.tmp.name) / "CONTRATTI"
        self.radice.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_regole_v04(self):
        self.assertEqual(P.cartella_relativa("26L20", "AS", "TettoLugo"), "26/L/26L20_AS_TettoLugo")
        self.assertEqual(P.cartella_relativa("AQ03", "AS", "ManutVerde"), "AQ03_ManutVerde")
        self.assertEqual(P.cartella_relativa("AQ03CA02", "AS", "VerdeLugo", "AQ03_ManutVerde"),
                         "AQ03_ManutVerde/AQ03CA02_VerdeLugo")  # fmt: skip
        self.assertEqual(P.percorso_cartella_db("26/L/26L20_AS_TettoLugo"), "CONTRATTI\\26\\L\\26L20_AS_TettoLugo")

    def test_crea_senza_sovrascrivere(self):
        cartella, avvisi = P.crea_cartella(self.radice, "26/L/26L20_AS_TettoLugo")
        self.assertEqual(avvisi, [])
        self.assertTrue((cartella / "01_Istruttoria").is_dir() and (cartella / "03_Invito").is_dir())
        (cartella / "01_Istruttoria" / "esistente.txt").write_text("non toccare")
        di_nuovo, avvisi = P.crea_cartella(self.radice, "26/L/26L20_AS_TettoLugo")
        self.assertEqual(di_nuovo, cartella)
        self.assertIn("esisteva già", avvisi[0])
        self.assertEqual((cartella / "01_Istruttoria" / "esistente.txt").read_text(), "non toccare")
        aq, _ = P.crea_cartella(self.radice, "AQ03_ManutVerde/AQ03CA02_VerdeLugo")
        self.assertTrue((self.radice / "AQ03_ManutVerde" / "AQ03CA02_VerdeLugo" / "03_Invito").is_dir())
        self.assertIsNotNone(aq)

    def test_fuori_radice_e_senza_radice(self):
        self.assertIsNone(P.crea_cartella(self.radice, "../fuori")[0])
        self.assertFalse((Path(self.tmp.name) / "fuori").exists())
        cartella, avvisi = P.crea_cartella(Path(self.tmp.name) / "non_montata", "26/L/X")
        self.assertIsNone(cartella)
        self.assertIn("Cartella non creata", avvisi[0])

    def test_radice_da_ambiente(self):
        from common import percorsi

        vecchia = os.environ.get(percorsi.AMBIENTE_RADICE)
        os.environ[percorsi.AMBIENTE_RADICE] = str(self.radice)
        try:
            self.assertEqual(percorsi.percorso("contratti"), self.radice)
        finally:
            if vecchia is None:
                os.environ.pop(percorsi.AMBIENTE_RADICE)
            else:
                os.environ[percorsi.AMBIENTE_RADICE] = vecchia

    def test_codice_di_riserva(self):
        self.assertEqual(P.codice_di_riserva(2026, "L", progressivi=[3, 19]), ("26L20", 20))
        self.assertEqual(P.codice_di_riserva(2026, "S", progressivi=[99]), ("26S100", 100))
        self.assertEqual(P.codice_di_riserva(2026, "S", progressivi=[], tipo="AQ", codici_aq=["AQ01", "AQ07"]), ("AQ08", None))
        self.assertEqual(P.codice_di_riserva(2026, "S", progressivi=[], tipo="CA", codice_padre="AQ03",
                                             codici_figli=["AQ03CA01", "AQ03CA04"]), ("AQ03CA05", None))  # fmt: skip


class Dichiarazioni(unittest.TestCase):
    DATI = {"codice": "26L20", "oggetto_esteso": "Rifacimento della copertura", "cig": "7873253DE6",
            "cup": "J91B25000010005", "rup_nome": "Ing. Mario Esempio", "dec_nome": "Carla Esempio",
            "dec_ruolo": "DL", "data": None,
            # dati che NON devono finire nei file (decisione dell'11/12)
            "rup_codice_fiscale": "XXXYYY70A01Z000X", "rup_data_nascita": "01/01/1970"}  # fmt: skip

    def test_segnaposto_rup_e_dl(self):
        with tempfile.TemporaryDirectory() as t:
            cartella = Path(t)
            file, avvisi = M.scrivi_dichiarazioni(cartella, self.DATI, modelli=Path(t) / "nessun_modello")
            self.assertEqual([f.name for f in file],
                             ["01_DichiarazioneConflittoRUP_26L20.odt", "01_DichiarazioneConflittoDL_26L20.odt"])  # fmt: skip
            self.assertEqual(avvisi, [])
            rup = odt.estrai_testo(file[0].read_bytes())
            self.assertTrue(rup.startswith(M.BOZZA))
            for atteso in ("26L20", "Rifacimento della copertura", "7873253DE6", "J91B25000010005",
                           "Ing. Mario Esempio", "art. 16", "Responsabile Unico del Progetto", "Luogo e data", "Firma"):
                self.assertIn(atteso, rup)
            dl = odt.estrai_testo(file[1].read_bytes())
            self.assertIn("Direttore dei lavori (DL)", dl)
            self.assertIn("Carla Esempio", dl)
            for testo in (rup, dl):  # niente codice fiscale né data di nascita
                self.assertNotIn("XXXYYY70A01Z000X", testo)
                self.assertNotIn("01/01/1970", testo)
                self.assertNotIn("codice fiscale", testo.lower())
                self.assertNotIn("nato/a", testo)
            file[0].write_bytes(b"modificato a mano")
            _, avvisi = M.scrivi_dichiarazioni(cartella, self.DATI)
            self.assertEqual(len(avvisi), 2)
            self.assertEqual(file[0].read_bytes(), b"modificato a mano")  # mai sovrascritto

    def test_dec_per_le_altre_categorie(self):
        self.assertEqual((M.ruolo_dec("L"), M.ruolo_dec("S"), M.ruolo_dec(None)), ("DL", "DEC", "DEC"))
        with tempfile.TemporaryDirectory() as t:
            file, _ = M.scrivi_dichiarazioni(Path(t), {**self.DATI, "dec_ruolo": "DEC"}, modelli=Path(t) / "no")
            self.assertEqual(file[1].name, "01_DichiarazioneConflittoDEC_26L20.odt")

    def test_modello_dell_ufficio(self):
        with tempfile.TemporaryDirectory() as t:
            modelli = Path(t) / "modelli"
            modelli.mkdir()
            (modelli / "DichiarazioneConflittoRUP.odt").write_bytes(
                odt.nuovo_odt(["Modello RUP {{ codice }}", "Io {{ nome }}, {{ ruolo_esteso }}: {{ oggetto_esteso }}"]))
            (modelli / "DichiarazioneConflittoDEC.odt").write_bytes(odt.nuovo_odt(["Modello DEC {{ nome }} ({{ ruolo }})"]))
            uscita = Path(t) / "01_Istruttoria"
            uscita.mkdir()
            vecchia = os.environ.get(M.AMBIENTE_MODELLI)
            os.environ[M.AMBIENTE_MODELLI] = str(modelli)
            try:
                file, avvisi = M.scrivi_dichiarazioni(uscita, self.DATI)
            finally:
                if vecchia is None:
                    os.environ.pop(M.AMBIENTE_MODELLI)
                else:
                    os.environ[M.AMBIENTE_MODELLI] = vecchia
            self.assertEqual(avvisi, [])
            rup = odt.estrai_testo(file[0].read_bytes())
            self.assertIn("Modello RUP 26L20", rup)
            self.assertIn("Io Ing. Mario Esempio, Responsabile Unico del Progetto (RUP): Rifacimento", rup)
            self.assertNotIn(M.BOZZA, rup)
            # manca il modello del DL: vale quello del DEC
            self.assertEqual(odt.estrai_testo(file[1].read_bytes()), "Modello DEC Carla Esempio (DL)")


if __name__ == "__main__":
    unittest.main()
