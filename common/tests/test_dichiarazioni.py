"""Dichiarazioni di conflitto di interessi dal modello unico AURA_DICH_CONFLITTO (21/12/2026): chi dichiara, ruoli
uniti per la stessa persona, dipendente o esterno, documento composto. Persone inventate.
    python -m unittest common.tests.test_dichiarazioni
"""

from __future__ import annotations

import unittest
from pathlib import Path

from common import odt
from common.contratti import dichiarazioni as D
from common.pacchetti import da_cartella, leggi_pacchetto

RADICE = Path(__file__).resolve().parents[2]
MODELLO = RADICE / "pacchetto" / "aura_dichiarazioni" / "modelli" / "aura_dich_conflitto.yaml"


class Dichiaranti(unittest.TestCase):
    def test_servizi_rup_e_dec_diversi(self):
        p = D.dichiaranti({"rup_nome": "Ing. Anna Prova", "rup_email": "anna.prova@ente.example.it", "natura": "servizi",
                           "dec_nome": "Geom. Ugo Esempio", "dec_esterno": False})  # fmt: skip
        self.assertEqual([(x.sigla(), x.esterno) for x in p], [("RUP", False), ("DEC", False)])
        self.assertEqual(p[1].nome_file("27S01"), "01_DichiarazioneConflittoDEC_27S01.odt")

    def test_rup_anche_dec_una_dichiarazione_da_dipendente(self):
        # stesso nome con un altro titolo e maiuscole diverse: stessa persona; il RUP resta dipendente
        p = D.dichiaranti({"rup_nome": "Ing. Anna Prova", "natura": "forniture", "dec_nome": "anna PROVA",
                           "dec_esterno": True})  # fmt: skip
        self.assertEqual([(x.sigla(), x.esterno) for x in p], [("RUP-DEC", False)])

    def test_lavori_dl_e_cse_esterni_stessa_persona(self):
        p = D.dichiaranti({"rup_nome": "Ing. Anna Prova", "rup_email": "anna.prova@ente.example.it", "natura": "lavori",
                           "dec_nome": "Studio Tecnico Esempio", "dec_email": "studio@esempio.it", "dec_esterno": True,
                           "cse_nome": "Altro nome", "cse_email": "STUDIO@esempio.it", "cse_esterno": True})  # fmt: skip
        self.assertEqual([(x.sigla(), x.esterno) for x in p], [("RUP", False), ("DL-CSE", True)])

    def test_cse_solo_nei_lavori_e_vuoti_ignorati(self):
        p = D.dichiaranti({"rup_nome": "A B", "natura": "servizi", "dec_nome": "", "cse_nome": "C D"})
        self.assertEqual([x.sigla() for x in p], ["RUP"])


class Documento(unittest.TestCase):
    def test_pacchetto_con_il_solo_modello(self):
        p = leggi_pacchetto(da_cartella(RADICE / "pacchetto" / "aura_dichiarazioni"))
        self.assertEqual([(o.tipo, o.codice) for o in p.oggetti], [("modello", D.CODICE_MODELLO)])
        # nel modello nessun dato personale: solo segnaposto
        testo = MODELLO.read_text(encoding="utf-8")
        self.assertNotRegex(testo, r"[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]")

    def test_esterno_con_i_dati_dell_operatore(self):
        persona = D.Dichiarante("Ugo Esempio", None, True, ["dl", "cse"])
        o = type("O", (), {"denominazione": "Ugo Esempio", "codice_fiscale": "smpugo70a01h501z",
                           "ordine_professionale": "degli Ingegneri", "numero_iscrizione": "A12"})()  # fmt: skip
        risposte, valori = D.risposte_e_valori(persona, {"oggetto_esteso": "Lavori di prova", "cig": ["B1", "B2"]},
                                               D.dati_da_operatore(o))  # fmt: skip
        self.assertEqual(risposte, {"ruoli": ["dl", "cse"], "genere": "n", "esterno": True})
        carta = odt.nuovo_odt(["{{intestazione}}", "{{preambolo}}", "{{dispositivo}}", "{{chiusura}}"])
        testo = odt.estrai_testo(D.componi(MODELLO.read_text(encoding="utf-8"), risposte, valori,
                                           {"informativa_privacy": "https://ente.example.it/privacy"}, carta))  # fmt: skip
        for atteso in ("DL (Direttore dei Lavori) e CSE (Coordinatore della Sicurezza in fase di Esecuzione)",
                       "Codice Fiscale SMPUGO70A01H501Z", "all'Albo degli Ingegneri", "al numero A12",
                       "https://ente.example.it/privacy", "Art. 314-bis", "Art. 2. Ambito di applicazione"):  # fmt: skip
            self.assertIn(atteso, testo)
        self.assertNotIn("Art. 323. Abuso", testo)
        self.assertNotIn("CIG oppure CIG derivato", testo)  # solo nella dichiarazione dei dipendenti


if __name__ == "__main__":
    unittest.main()
