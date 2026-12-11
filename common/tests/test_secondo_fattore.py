"""AURA S1 – secondo fattore TOTP (common/secondo_fattore.py): codici RFC 6238, finestra di
±1 passo, codice già usato, codici di recupero monouso, codice QR, chi è amministratore.
    python -m unittest common.tests.test_secondo_fattore
"""

from __future__ import annotations

import base64
import unittest
from urllib.parse import parse_qs, unquote, urlparse

from common import secondo_fattore as SF
from common.cifratura import cifra, decifra
from common.models import Ruolo, User

# vettore di prova dell'RFC 6238 (SHA-1): segreto "12345678901234567890", T = 59 s -> 94287082 (8 cifre)
SEGRETO_RFC = base64.b32encode(b"12345678901234567890").decode()


class Codici(unittest.TestCase):
    def test_vettore_rfc_6238(self):
        # le ultime 6 cifre del codice a 8 cifre dell'RFC
        self.assertEqual(SF.codice(SEGRETO_RFC, SF.passo(59)), "287082")
        self.assertEqual(SF.codice(SEGRETO_RFC, SF.passo(1111111109)), "081804")

    def test_finestra_di_un_passo(self):
        segreto = SF.nuovo_segreto()
        adesso = 1_800_000_000.0
        p = SF.passo(adesso)
        for scarto in (-1, 0, 1):
            self.assertEqual(SF.verifica(segreto, SF.codice(segreto, p + scarto), None, adesso), p + scarto)
        for scarto in (-2, 2):
            self.assertIsNone(SF.verifica(segreto, SF.codice(segreto, p + scarto), None, adesso))

    def test_codice_gia_usato_o_piu_vecchio(self):
        segreto = SF.nuovo_segreto()
        adesso = 1_800_000_000.0
        p = SF.passo(adesso)
        c = SF.codice(segreto, p)
        self.assertEqual(SF.verifica(segreto, c, p - 1, adesso), p)
        self.assertIsNone(SF.verifica(segreto, c, p, adesso))  # stesso codice: no
        self.assertIsNone(SF.verifica(segreto, SF.codice(segreto, p - 1), p, adesso))  # più vecchio: no
        self.assertEqual(SF.verifica(segreto, SF.codice(segreto, p + 1), p, adesso), p + 1)

    def test_formato(self):
        segreto = SF.nuovo_segreto()
        adesso = 1_800_000_000.0
        c = SF.codice(segreto, SF.passo(adesso))
        self.assertEqual(SF.verifica(segreto, f" {c[:3]} {c[3:]} ", None, adesso), SF.passo(adesso))
        self.assertIsNone(SF.verifica(segreto, c[:5], None, adesso))
        self.assertIsNone(SF.verifica(segreto, "abcdef", None, adesso))
        self.assertIsNone(SF.verifica(segreto, "", None, adesso))
        self.assertTrue(SF.sembra_totp("123 456") and not SF.sembra_totp("ABCD-EFGH-JKMN-PQRS"))

    def test_segreto_cifrato(self):
        segreto = SF.nuovo_segreto()
        self.assertEqual(len(base64.b32decode(segreto)), 20)  # 160 bit
        cifrato = cifra(segreto, "c" * 32)
        self.assertNotIn(segreto, cifrato)
        self.assertEqual(decifra(cifrato, "c" * 32), segreto)
        self.assertEqual(SF.segreto_leggibile("ABCDEFGHIJ"), "ABCD EFGH IJ")


class Recupero(unittest.TestCase):
    def test_dieci_codici_diversi_e_monouso(self):
        codici = SF.nuovi_codici_recupero()
        self.assertEqual(len(codici), 10)
        self.assertEqual(len(set(codici)), 10)
        for c in codici:
            self.assertRegex(c, r"^[A-Z2-9]{4}(-[A-Z2-9]{4}){3}$")
            self.assertFalse(set(c) & set("01ILO"))
        impronte = [SF.impronta(c) for c in codici]
        self.assertTrue(all(len(h) == 64 and h not in codici for h in impronte))
        # minuscole, senza trattini o con spazi: vale lo stesso, una volta sola
        rimaste = SF.usa_codice_recupero(impronte, codici[3].lower().replace("-", " "))
        self.assertEqual(len(rimaste), 9)
        self.assertNotIn(SF.impronta(codici[3]), rimaste)
        self.assertIsNone(SF.usa_codice_recupero(rimaste, codici[3]))
        self.assertIsNone(SF.usa_codice_recupero(rimaste, "AAAA-BBBB-CCCC-DDDD"))
        self.assertIsNone(SF.usa_codice_recupero(rimaste, "123456"))
        self.assertIsNone(SF.usa_codice_recupero(None, codici[0]))
        self.assertEqual(SF.usa_codice_recupero(rimaste, codici[0]), [h for h in rimaste if h != SF.impronta(codici[0])])

    def test_testo_da_scaricare(self):
        codici = SF.nuovi_codici_recupero()
        testo = SF.testo_codici(codici, "AURA – AUSL della Romagna", "admin")
        self.assertIn("AURA – AUSL della Romagna", testo)
        self.assertIn("admin", testo)
        self.assertTrue(all(c in testo for c in codici))


class Qr(unittest.TestCase):
    def test_uri_ed_emittente(self):
        self.assertEqual(SF.emittente("AUSL della Romagna"), "AURA – AUSL della Romagna")
        self.assertEqual(SF.emittente(""), "AURA")
        segreto = SF.nuovo_segreto()
        uri = SF.uri(segreto, "admin", SF.emittente("AUSL della Romagna"))
        u = urlparse(uri)
        self.assertEqual((u.scheme, u.netloc), ("otpauth", "totp"))
        self.assertEqual(unquote(u.path), "/AURA – AUSL della Romagna:admin")
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        self.assertEqual(q["secret"], segreto)
        self.assertEqual(q["issuer"], "AURA – AUSL della Romagna")

    def test_png(self):
        png = base64.b64decode(SF.qr_png("otpauth://totp/AURA:admin?secret=ABC"))
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")


class Amministratore(unittest.TestCase):
    def test_solo_il_ruolo_admin(self):
        self.assertTrue(SF.amministratore(User(username="a", ruoli=[Ruolo.ADMIN])))
        self.assertTrue(SF.amministratore(User(username="a", ruoli=list(Ruolo.TUTTI))))
        self.assertFalse(SF.amministratore(User(username="b", ruoli=[Ruolo.REDATTORE])))
        self.assertFalse(SF.amministratore(User(username="c", ruoli=[])))
        self.assertFalse(SF.amministratore(User(username="d", ruoli=None)))


if __name__ == "__main__":
    unittest.main()
