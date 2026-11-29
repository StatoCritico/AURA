"""Patrimonio (AURA): descrizione e conversione delle colonne, fogli di calcolo (ods, xlsx, csv),
cartella del catasto, client di visura-api, lettura delle visure e anteprima dell'allineamento.
    python -m unittest common.tests.test_patrimonio
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import httpx

from common.patrimonio import allinea, archivio_catasto, fogli, tabelle
from common.patrimonio.visura_client import ClientVisure, ErroreVisure, NonSupportato, unita_da_risposta


class Colonne(unittest.TestCase):
    def test_descrizione(self):
        sedi = {c["campo"]: c for c in tabelle.descrivi("sedi")}
        self.assertEqual(list(sedi)[0], "id")
        self.assertNotIn("ente_id", sedi)
        self.assertEqual(sedi["ambito_id"]["tipo"], "rif")
        self.assertEqual(sedi["ambito_id"]["rif"], "ambiti")
        self.assertEqual(sedi["tipologia"]["opzioni"], ["immobile", "terreno", "reddito"])
        self.assertTrue(sedi["id"]["sola_lettura"] and sedi["extra"]["sola_lettura"])
        self.assertTrue(sedi["denominazione"]["obbligatoria"])
        self.assertEqual([c for c in sedi][-2:], ["created_at", "updated_at"])
        self.assertNotIn("utente_id", {c["campo"] for c in tabelle.descrivi("visure")})

    def test_conversioni(self):
        c = tabelle.converti
        self.assertEqual(c("sedi", "superficie_lorda", "1.234,5"), 1234.5)
        self.assertEqual(c("sedi", "superficie_lorda", 12), 12.0)
        self.assertEqual(c("sedi", "anno_costruzione", "1.975"), 1975)
        self.assertEqual(c("sedi", "anno_costruzione", 1975.0), 1975)
        self.assertTrue(c("sedi", "dismesso", "Sì"))
        self.assertFalse(c("sedi", "dismesso", ""  or "no"))
        self.assertIsNone(c("sedi", "dismesso", ""))
        self.assertEqual(c("sedi", "tipologia", "Immobile da reddito"), "reddito")
        self.assertEqual(c("sedi", "tipologia", "TERRENO"), "terreno")
        self.assertEqual(c("sedi", "data_dismissione", "31/12/2024"), date(2024, 12, 31))
        self.assertEqual(c("sedi", "foglio", 12.0), "12")
        with self.assertRaises(tabelle.ValoreNonValido) as e:
            c("sedi", "tipologia", "castello")
        self.assertIn("Tipologia", str(e.exception))
        with self.assertRaises(tabelle.ValoreNonValido):
            c("sedi", "anno_costruzione", "12,5")
        with self.assertRaises(tabelle.ValoreNonValido):
            c("sedi", "cap", "123456")
        with self.assertRaises(tabelle.ValoreNonValido):
            c("sedi", "inesistente", "x")

    def test_chiave_catasto(self):
        self.assertEqual(
            tabelle.chiave_catasto({"catasto": "f", "codice_comune": "h199", "foglio": "0120", "particella": "01450", "subalterno": "02"}),
            ("F", "H199", "", "120", "1450", "2"),
        )


class Fogli(unittest.TestCase):
    def test_andata_e_ritorno(self):
        titoli = ["ID", "Nome", "Superficie", "Dismesso", "Data", "Altro"]
        righe = [[1, "Ospedale  Bufalini", 1234.5, True, date(2024, 1, 2), {"a": 1}], [2, "Casa della salute", None, False, None, None]]
        for formato in fogli.FORMATI:
            t, r = fogli.leggi(fogli.scrivi(formato, titoli, righe), f"prova.{formato}")
            self.assertEqual(t, titoli, formato)
            self.assertEqual(len(r), 2, formato)
            self.assertEqual(tabelle.converti("sedi", "superficie_lorda", r[0][2]), 1234.5, formato)
            self.assertTrue(tabelle.converti("sedi", "dismesso", r[0][3]), formato)
            self.assertEqual(tabelle.converti("sedi", "data_dismissione", r[0][4]), date(2024, 1, 2), formato)
            self.assertEqual(r[0][1], "Ospedale  Bufalini", formato)

    def test_csv_windows_e_virgole(self):
        t, r = fogli.leggi("id,nome\n1,Città\n".encode("cp1252"), "x.csv")
        self.assertEqual((t, r), (["id", "nome"], [["1", "Città"]]))

    def test_formato_sconosciuto(self):
        with self.assertRaises(fogli.FoglioNonValido):
            fogli.leggi(b"x", "x.doc")


class Cartella(unittest.TestCase):
    def test_ripiego_e_salvataggio(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AURA_CATASTO_DIR": d}):
            cartella = asyncio.run(archivio_catasto.cartella_catasto())
            self.assertEqual(cartella, Path(d))
            nome = archivio_catasto.nome_file("Forlì", "12", "45", None, "F", "attuale", "json")
            self.assertTrue(nome.startswith("FORLI/FORLI_F12_P45_F_attuale_"))
            p1, h1 = archivio_catasto.salva(cartella, nome, b"{}")
            p2, _ = archivio_catasto.salva(cartella, nome, b"{}")
            self.assertNotEqual(p1, p2)
            self.assertEqual(len(h1), 64)
            self.assertEqual(len(archivio_catasto.elenca(cartella)), 2)
            with self.assertRaises(ValueError):
                archivio_catasto.salva(cartella, "../fuori.json", b"x")


def _transport(risposte: dict[tuple[str, str], tuple[int, dict]], richieste: list):
    def gestore(req: httpx.Request) -> httpx.Response:
        richieste.append((req.method, req.url.path, json.loads(req.content) if req.content else None))
        stato, corpo = risposte[(req.method, req.url.path)]
        return httpx.Response(stato, json=corpo)

    return httpx.MockTransport(gestore)


RISPOSTA_F = {
    "request_id": "req_F_1", "tipo_catasto": "F", "status": "completed",
    "data": {"immobili": [{"Foglio": "120", "Particella": "1450", "Sub": "2", "Categoria": "B/2", "Classe": "2",
                           "Consistenza": "42.300", "Rendita": "98.450,00", "Indirizzo": "VIALE DELL'ESEMPIO 5"}],
             "intestati": [{"Nominativo o denominazione": "ENTE", "Codice fiscale": "02483810392",
                            "Titolarità": "Proprieta' per 1/1"}]},
    "timestamp": "2026-11-20T10:30:00",
}  # fmt: skip


class Visure(unittest.TestCase):
    def test_client(self):
        richieste: list = []
        t = _transport({
            ("POST", "/visura"): (200, {"request_ids": ["req_F_1"], "status": "queued"}),
            ("GET", "/visura/req_F_1"): (200, RISPOSTA_F),
            ("GET", "/health"): (200, {"status": "healthy", "authenticated": True}),
        }, richieste)  # fmt: skip

        async def prova():
            async with ClientVisure("http://visure", transport=t) as c:
                self.assertTrue((await c.salute())["authenticated"])
                ids = await c.richiedi(provincia="Ravenna", comune="Ravenna", foglio="120", particella="1450", tipo_catasto="F")
                self.assertEqual(ids, ["req_F_1"])
                self.assertEqual((await c.esito("req_F_1"))["status"], "completed")
                with self.assertRaises(NonSupportato):
                    await c.richiedi(provincia="Ravenna", comune="Ravenna", foglio="1", particella="2", storica=True)

        asyncio.run(prova())
        self.assertEqual(richieste[1][2]["comune"], "RAVENNA")
        self.assertNotIn("tipo_visura", richieste[1][2])

    def test_errori_client(self):
        t = _transport({("GET", "/health"): (503, {"detail": "non autenticato"})}, [])

        async def prova():
            async with ClientVisure("http://visure", transport=t) as c:
                await c.salute()

        with self.assertRaises(ErroreVisure) as e:
            asyncio.run(prova())
        self.assertIn("503", str(e.exception))
        with mock.patch.dict(os.environ, {"VISURA_API_URL": ""}), self.assertRaises(ErroreVisure):
            ClientVisure()

    def test_unita_da_risposta(self):
        u = unita_da_risposta(RISPOSTA_F)[0]
        self.assertEqual((u["catasto"], u["foglio"], u["subalterno"], u["categoria"]), ("F", "120", "2", "B/2"))
        self.assertEqual((u["consistenza"], u["rendita_euro"]), (42300.0, 98450.0))


class Allineamento(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import reportlab  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("serve reportlab per le visure sintetiche") from None
        from common.tests.patrimonio_visure_sintetiche import genera

        cls.dir = tempfile.TemporaryDirectory()
        cls.cartella = Path(cls.dir.name)
        (cls.cartella / "pdf").mkdir()
        genera(cls.cartella / "pdf")
        (cls.cartella / "RAVENNA").mkdir()
        (cls.cartella / "RAVENNA" / "RAVENNA_F120_P1450_F_attuale_20261120-103000.json").write_text(json.dumps({
            "richiesta": {"provincia": "Ravenna", "comune": "RAVENNA", "codice_comune": "H199", "foglio": "120",
                          "particella": "1450", "storica": False},
            "risposta": RISPOSTA_F, "scaricata_il": "2026-11-20T10:30:00",
        }))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def test_lettura_e_anteprima(self):
        with mock.patch.dict(os.environ, {"PATRIMONIO_CF_ENTE": "00000000000"}):
            files = allinea.leggi_cartella(self.cartella)
        esiti = {Path(f.percorso).name: f for f in files}
        self.assertEqual(esiti["visura_scansione.pdf"].esito, "senza_testo")
        b2 = esiti["visura_immobile_B2_attuale.pdf"]
        self.assertEqual(b2.esito, "letta")
        u = b2.unita[0]
        self.assertEqual((u["codice_comune"], u["foglio"], u["particella"], u["subalterno"]), ("H199", "120", "1450", "2"))
        self.assertEqual(u["titolarita"], "Proprietà per 1/1")
        self.assertTrue(u["intestata_ente"])
        # nessun dato personale nelle unità
        testo = json.dumps([x.unita for x in files], default=str)
        for personale in ("PRVLCU75B41H294K", "SMPPRS80A01H199Z", "PROVA LUCIA", "ESEMPIO PERSONA"):
            self.assertNotIn(personale, testo)

        scelte = allinea.unifica(files)
        k = "F|H199||120|1450|2"
        self.assertIn(k, scelte)
        # la visura PDF (04/11) e il JSON di visura-api (20/11): vince il più recente
        self.assertTrue(scelte[k][1].percorso.endswith(".json"))
        self.assertEqual(scelte[k][0]["rendita"], 98450.0)

        sedi = allinea.indice_particelle([{"id": 7, "codice_comune": "H199", "foglio": "120", "particella": "1450"},
                                          {"id": 8, "codice_comune": "H294", "altre_particelle": "fg 77 part 210; 1/2"}])  # fmt: skip
        self.assertEqual(sedi[("H294", "77", "210")], 8)
        esistenti = [
            {"id": 1, "catasto": "F", "codice_comune": "H199", "sezione": "", "foglio": "120", "particella": "1450",
             "subalterno": "2", "categoria": "B/2", "rendita": 90000.0, "fonte": "visura_pdf", "soppressa": False},
            {"id": 2, "catasto": "F", "codice_comune": "H199", "sezione": "", "foglio": "120", "particella": "1450",
             "subalterno": "3", "fonte": "visura_pdf", "soppressa": False},
            {"id": 3, "catasto": "F", "codice_comune": "H199", "sezione": "", "foglio": "999", "particella": "1",
             "subalterno": "", "fonte": "manuale", "soppressa": False},
        ]  # fmt: skip
        a = allinea.confronta(scelte, esistenti, sedi)
        modifica = next(m for m in a["modificate"] if m["id"] == 1)
        self.assertEqual(modifica["differenze"]["rendita"], [90000.0, 98450.0])
        self.assertEqual([d["id"] for d in a["da_sopprimere"]], [2])
        nuova = next(n for n in a["nuove"] if n["chiave"] == "F|H294||77|210|9")
        self.assertEqual(nuova["sede_id"], 8)


class NocoBase(unittest.TestCase):
    def test_prepara(self):
        from common.patrimonio.importa_nocobase import prepara

        mappa = {"sedi": {"colonne": {"Nome sede": "denominazione", "Ambito": "ambito_id@nome"},
                          "valori": {"tipologia": {"Fabbricato": "immobile"}}}}  # fmt: skip
        r = prepara("sedi", ["Nome sede", "Tipologia", "Ambito", "Colore", "Superficie lorda m²"],
                    [["Ospedale", "Fabbricato", "Ravenna", "blu", "1.200"], ["X", "castello", None, None, None]], mappa)  # fmt: skip
        self.assertEqual(r[0].campi, {"denominazione": "Ospedale", "tipologia": "immobile", "superficie_lorda": 1200.0})
        self.assertEqual(r[0].riferimenti, {"ambito_id": ("ambiti", "nome", "Ravenna")})
        self.assertEqual(r[0].extra, {"Colore": "blu"})
        self.assertIn("riga 3", r[1].errori[0])
        with self.assertRaises(ValueError):
            prepara("sedi", ["A"], [["x"]], {"sedi": {"colonne": {"A": "inesistente"}}})


if __name__ == "__main__":
    unittest.main()
