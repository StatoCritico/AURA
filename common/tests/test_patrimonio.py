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
from decimal import Decimal
from pathlib import Path
from unittest import mock

import httpx

from common.patrimonio import allinea, archivio_catasto, fogli, mappa, tabelle
from common.patrimonio.visura_client import ClientVisure, ErroreVisure, NonSupportato, unita_da_risposta


class Mappa(unittest.TestCase):
    def test_coordinate_tolleranti(self):
        c = mappa.coordinate
        self.assertEqual(c(Decimal("44.406700"), Decimal("12.186200")), (44.4067, 12.1862, "ok"))
        self.assertEqual(c("44,4067", " 12,1862 "), (44.4067, 12.1862, "ok"))  # testo con la virgola
        self.assertEqual(c(12.1862, 44.4067), (44.4067, 12.1862, "invertite"))
        self.assertEqual(c(None, None)[2], "vuote")
        self.assertEqual(c("", " ")[2], "vuote")
        self.assertEqual(c(44.4, None)[2], "parziali")
        self.assertEqual(c(0, 0)[2], "zero")
        self.assertEqual(c("44°24'", "12°11'")[2], "non_valide")
        self.assertEqual(c(4440670, 1218620)[2], "non_valide")  # fuori dall'Italia

    def test_tipo_e_diagnosi(self):
        self.assertEqual([mappa.tipo_sede(t) for t in ("Edificio", " TERRENO ", "Raggruppamento territoriale", "Fabbricato", None, "boh")],
                         ["edificio", "terreno", "raggruppamento", "edificio", "altro", "altro"])  # fmt: skip
        # i raggruppamenti territoriali (entità di area) non vanno sulla mappa né all'ANNCSU
        self.assertEqual([mappa.ha_posizione(t) for t in ("Edificio", "terreno", "Raggruppamento", "comprensorio", None)],
                         [True, True, False, False, True])  # fmt: skip
        d = mappa.diagnosi({"vuote": 265}, 265)
        self.assertEqual(d["con_coordinate"], 0)
        self.assertTrue(d["messaggio"].startswith("265 sedi, 0 con coordinate (265 con latitudine e longitudine vuote)"))
        self.assertIn("Archivi", d["messaggio"])
        d = mappa.diagnosi({"ok": 3, "invertite": 1, "zero": 2}, 6)
        self.assertIn("6 sedi, 4 con coordinate (2 con coordinate a zero)", d["messaggio"])
        self.assertIn("1 con latitudine e longitudine scambiate", d["messaggio"])

    def test_fonti_dal_browser_e_csp(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            for k in ("PATRIMONIO_TESSERE_DAL_BROWSER", "PATRIMONIO_ORTOFOTO_TESSERE", "PATRIMONIO_ORTOFOTO_ANNI",
                      "PATRIMONIO_EDIFICI3D"):  # fmt: skip
                os.environ.pop(k, None)
            f = {x.id: x.pubblica() for x in mappa.fonti().values()}
            self.assertIn("diretta", f["mappa"])
            # ortofoto AGEA 2022-2024 (tutta Italia): tessere già pronte, un anno per strato
            self.assertEqual(f["ortofoto"]["anni"], [2024, 2023, 2022])
            self.assertTrue(f["ortofoto"]["diretta"]["url"].startswith("https://geoportale.agea.gov.it/"))
            self.assertIn("{anno}", f["ortofoto"]["diretta"]["url"])
            self.assertEqual((f["ortofoto"]["zoom_min"], f["ortofoto"]["zoom_max"]), (6, 18))
            self.assertIn("CC BY 4.0", f["ortofoto"]["attribuzione"])
            self.assertNotIn("diretta", f["catasto"])
            self.assertEqual(f["fabbricati"]["zoom_min"], 16)
            fo = mappa.fonti()["ortofoto"]
            self.assertEqual(mappa.url_tessera(fo, 12, 2185, 1490, 2023),
                             "https://geoportale.agea.gov.it/image/rest/services/AgEA/Ortofoto_AgEA_2023/ImageServer/tile/12/1490/2185")
            self.assertIn("Ortofoto_AgEA_2024", mappa.url_tessera(fo, 12, 2185, 1490, 1999))  # anno sconosciuto: il più recente
            self.assertEqual(mappa.edifici3d(), "https://eugenio.statocritico.it")
            os.environ["PATRIMONIO_ORTOFOTO_ANNI"] = "2022, 2023"
            self.assertEqual(mappa.fonti()["ortofoto"].anni, (2023, 2022))
            os.environ["PATRIMONIO_EDIFICI3D"] = ""
            self.assertEqual(mappa.edifici3d(), "")
            os.environ["PATRIMONIO_TESSERE_DAL_BROWSER"] = "0"
            self.assertNotIn("diretta", mappa.fonti()["mappa"].pubblica())
        # i domini chiesti dal browser sono nella CSP della location /mappa3d/ di nginx (connect-src);
        # l'app non chiede più tessere fuori dalla stessa origine
        radice = Path(__file__).resolve().parents[2] / "frontend"
        for nome in ("nginx.conf", "nginx-locale.conf"):
            testo = (radice / nome).read_text()
            blocco = testo.split("location ^~ /mappa3d/", 1)[1].split("}", 1)[0]
            riga = next(r for r in blocco.splitlines() if "Content-Security-Policy" in r)
            valore = riga.split("connect-src", 1)[1].split(";", 1)[0]
            # il «Contesto» del visualizzatore BIM chiede le stesse fonti
            bim = next(r for r in testo.splitlines() if 'default "default-src' in r).split("connect-src", 1)[1].split(";", 1)[0]
            for dominio in mappa.DOMINI_BROWSER:
                self.assertIn(dominio, valore, nome)
                self.assertIn(dominio, bim, nome)
            self.assertIn("worker-src blob:", riga, nome)  # worker di MapLibre
            self.assertIn("frame-ancestors 'self'", riga, nome)
            app = next(r for r in testo.splitlines() if "Content-Security-Policy" in r and "frame-ancestors 'none'" in r)
            self.assertNotIn("https://", app, nome)
        # la pagina della mappa e le librerie sono nella build (web/), senza CDN
        web = radice / "src" / "web" / "mappa3d"
        for f in ("index.html", "aura_mappa.js", "confini_gl.js", "lib/maplibre-gl/maplibre-gl.js",
                  "lib/maplibre-gl/LICENSE.txt", "lib/pmtiles/pmtiles.js", "lib/pmtiles/LICENSE", "dati/mappa/08.json"):  # fmt: skip
            self.assertTrue((web / f).is_file(), f)
        # confini di EuGEnio (confini_gl.js): Italia e tutte le regioni, letti con percorsi relativi alla pagina
        for cod in ["italia"] + [f"{i:02d}" for i in range(1, 21)]:
            self.assertTrue((web / "dati" / "mappa" / f"{cod}.json").is_file(), cod)
        codice = (web / "aura_mappa.js").read_text()
        self.assertIn("scrollZoom: true, dragPan: true", codice)  # rotella e trascinamento
        # 21/12/2026: doppio clic a zoom sovracomunale verso l'ospedale più vicino
        self.assertIn("const ZOOM_SOVRACOMUNALE = 11;", codice)
        self.assertIn("m.getZoom() < ZOOM_SOVRACOMUNALE ? visibili().filter((s) => livelloCategoria(s) === 1)", codice)
        self.assertNotIn("pitchWithRotate: false", codice)  # in 3D Ctrl/tasto destro inclinano anche
        # nomi dei comuni, sedi ed etichette tornano sopra i confini (C.alza)
        self.assertIn('for (const id of ["comuni-nomi-grandi", "comuni-nomi-piccoli", "sedi", "sedi-bim", "sedi-etichette"]) m.moveLayer(id)', codice)
        # etichette con le glifi servite dalla pagina (CSP: nessun font esterno), nomi dei comuni e licenza dei caratteri
        self.assertIn("glyphs/{fontstack}/{range}.pbf", codice)
        for font in ("NotoSansRegular", "NotoSansMedium"):
            self.assertIn(f'"{font}"', codice)
            for intervallo in ("0-255", "256-511", "8192-8447"):
                self.assertTrue((web / "glyphs" / font / f"{intervallo}.pbf").is_file(), (font, intervallo))
        self.assertIn("SIL Open Font License", (web / "glyphs" / "OFL.txt").read_text())
        comuni = json.loads((web / "dati" / "comuni_nomi.json").read_text())["comuni"]
        self.assertGreater(len(comuni), 7800)
        rav = next(c for c in comuni if c[2] == "Ravenna")
        self.assertAlmostEqual(rav[0], 12.19, delta=0.05)
        self.assertAlmostEqual(rav[1], 44.41, delta=0.05)
        self.assertGreater(rav[3], 10000)
        indice = (web / "index.html").read_text()
        self.assertNotIn("<script>", indice)  # solo script in file (script-src 'self')
        self.assertNotIn("https://", indice.split("-->", 1)[1])


class Colonne(unittest.TestCase):
    def test_descrizione(self):
        sedi = {c["campo"]: c for c in tabelle.descrivi("sedi")}
        self.assertEqual(list(sedi)[0], "id")
        self.assertEqual(sedi["ambito_id"]["tipo"], "rif")
        self.assertEqual(sedi["ambito_id"]["rif"], "ambiti")
        self.assertEqual(sedi["tipo"]["opzioni"], ["edificio", "terreno", "raggruppamento"])
        self.assertTrue(sedi["id"]["sola_lettura"] and sedi["uuid"]["sola_lettura"] and sedi["bitrix_id"]["sistema"])
        self.assertTrue(sedi["denominazione"]["obbligatoria"] and sedi["codice"]["obbligatoria"])
        self.assertFalse(sedi["dismessa"]["obbligatoria"])  # valore predefinito
        self.assertIn("superficie_lorda_mq", sedi)  # usata da Energia dal 23/12/2026
        self.assertEqual(list(sedi)[-2:], ["modificato_il", "modificato_da"])
        # colonna facoltativa: solo se presente nello schema reale
        self.assertNotIn("superficie_scoperta_mq", {c["campo"] for c in tabelle.descrivi("sedi", {"id", "codice"})})
        self.assertIn("superficie_scoperta_mq", sedi)
        self.assertNotIn("utente_id", {c["campo"] for c in tabelle.descrivi("visure")})
        self.assertTrue(all(c["sola_lettura"] for c in tabelle.descrivi("catasto_visure")))

    def test_conversioni(self):
        c = tabelle.converti
        self.assertEqual(c("sedi", "superficie_interna_mq", "1.234,5"), Decimal("1234.50"))
        self.assertEqual(c("sedi", "latitudine", 44.4067123), Decimal("44.406712"))
        self.assertEqual(c("sedi", "anno_affidamento", "1.975"), 1975)
        self.assertEqual(c("sedi", "anno_affidamento", 1975.0), 1975)
        self.assertTrue(c("sedi", "dismessa", "Sì"))
        self.assertFalse(c("sedi", "dismessa", "no"))
        self.assertIsNone(c("sedi", "dismessa", ""))
        self.assertEqual(c("sedi", "tipo", "TERRENO"), "terreno")
        self.assertEqual(c("sedi", "possesso", "Proprieta"), "proprieta")
        self.assertEqual(c("sedi", "data_affidamento", "31/12/2024"), date(2024, 12, 31))
        self.assertEqual(c("catasto", "foglio", 12.0), "12")
        self.assertEqual(c("sedi", "codice", "1RAV"), "1RAV")
        self.assertEqual((c("ambiti", "numero", "6"), c("ambiti", "numero", 99), c("sedi", "codice", "12ABC")), (6, 99, "12ABC"))
        with self.assertRaises(tabelle.ValoreNonValido) as e:
            c("sedi", "tipo", "castello")
        self.assertIn("Tipo", str(e.exception))
        for campo, valore in (("anno_affidamento", "12,5"), ("codice", "RAV1"), ("codice", "1rav"),
                              ("comuni_istat", "x"), ("centro_costo", "x" * 21)):  # fmt: skip
            with self.assertRaises(tabelle.ValoreNonValido):
                c("sedi", campo, valore)
        with self.assertRaises(tabelle.ValoreNonValido):
            c("ambiti", "numero", 100)  # CHECK numero BETWEEN 1 AND 99
        with self.assertRaises(tabelle.ValoreNonValido):
            c("padiglioni", "codice", "1RAV01")  # NXXXZZZ

    def test_chiave_catasto(self):
        self.assertEqual(
            tabelle.chiave_catasto({"comune": "Forli' (D704)", "foglio": "0120", "particella": "01450", "subalterno": "02"}),
            ("FORLI", "", "120", "1450", "2"),
        )
        self.assertEqual(tabelle.norma_comune("FORLÌ"), tabelle.norma_comune("Forli'"))


class Fogli(unittest.TestCase):
    def test_andata_e_ritorno(self):
        titoli = ["ID", "Nome", "Superficie", "Dismesso", "Data", "Altro"]
        righe = [[1, "Ospedale  Bufalini", 1234.5, True, date(2024, 1, 2), {"a": 1}], [2, "Casa della salute", None, False, None, None]]
        for formato in fogli.FORMATI:
            t, r = fogli.leggi(fogli.scrivi(formato, titoli, righe), f"prova.{formato}")
            self.assertEqual(t, titoli, formato)
            self.assertEqual(len(r), 2, formato)
            self.assertEqual(tabelle.converti("sedi", "superficie_interna_mq", r[0][2]), Decimal("1234.5"), formato)
            self.assertTrue(tabelle.converti("sedi", "dismessa", r[0][3]), formato)
            self.assertEqual(tabelle.converti("sedi", "data_affidamento", r[0][4]), date(2024, 1, 2), formato)
            self.assertEqual(r[0][1], "Ospedale  Bufalini", formato)

    def test_csv_windows_e_virgole(self):
        # un testo che comincia come una formula non si esegue, e la reimportazione lo ritrova uguale
        pericolosi = ["=1+1", "+39 0541", "-SUM(A1)", "@x", "\tx", "'=già", "'normale", "a=b"]
        for formato in fogli.FORMATI:
            contenuto = fogli.scrivi(formato, ["nome", "importo"], [[v, -5.5] for v in pericolosi])
            _, r = fogli.leggi(contenuto, f"prova.{formato}")
            self.assertEqual([x[0] for x in r], pericolosi, formato)
            if formato == "csv":
                self.assertIn("'=1+1;-5,5\r\n", contenuto.decode("utf-8-sig"))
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
        k = "RAVENNA||120|1450|2"
        self.assertIn(k, scelte)
        # la visura PDF (04/11) e il JSON di visura-api (20/11): vince il più recente
        self.assertTrue(scelte[k][1].percorso.endswith(".json"))
        self.assertEqual(scelte[k][0]["rendita"], 98450.0)

        # unità della tabella catasto (con i dati di visura di catasto_visure)
        esistenti = [
            {"id": 1, "sede_id": 7, "comune": "Ravenna", "sezione": "", "foglio": "120", "particella": "1450",
             "subalterno": "2", "categoria": "B/2", "rendita": 90000.0, "fonte": "visura_pdf", "soppressa": False},
            {"id": 2, "sede_id": 7, "comune": "Ravenna", "sezione": "", "foglio": "120", "particella": "1450",
             "subalterno": "3", "fonte": "visura_pdf", "soppressa": False},
            {"id": 3, "sede_id": 7, "comune": "Ravenna", "sezione": "", "foglio": "999", "particella": "1",
             "subalterno": "", "fonte": None, "soppressa": False},
            {"id": 4, "sede_id": 8, "comune": "Rimini", "sezione": "", "foglio": "77", "particella": "210",
             "subalterno": "1", "fonte": None, "soppressa": False},
        ]  # fmt: skip
        sedi = allinea.indice_particelle(esistenti)
        self.assertEqual(sedi[("RIMINI", "77", "210")], 8)
        a = allinea.confronta(scelte, esistenti, sedi)
        modifica = next(m for m in a["modificate"] if m["id"] == 1)
        self.assertEqual(modifica["differenze"]["rendita"], [90000.0, 98450.0])
        self.assertEqual([d["id"] for d in a["da_sopprimere"]], [2])  # non la 3: inserita a mano
        nuova = next(n for n in a["nuove"] if n["chiave"] == "RIMINI||77|210|9")
        self.assertEqual(nuova["sede_id"], 8)


class CampioneDati(unittest.TestCase):
    """Le tabelle dei dati su SQLite (common/dati_ente/prova.py) con i trigger semplificati."""

    def test_trigger_e_colonne(self):
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

        from common.dati_ente import prova, scrittura
        from common.dati_ente.db import colonne_presenti, confronta_schema, messaggio_errore
        from common.dati_ente.modelli import MODELLI, Contratto, Ruolo

        async def esegui(versione):
            motore = create_async_engine("sqlite+aiosqlite://")
            await prova.prepara(motore, versione=versione)
            async with AsyncSession(motore, expire_on_commit=False) as s:
                nuovo = await scrittura.inserisci(s, Contratto, "mario", {"anno": 2026, "categoria": "F",
                                                                         "oggetto_breve": "Arredi", "titolo": "Arredi"})  # fmt: skip
                c = await scrittura.leggi(s, Contratto, nuovo)
                await scrittura.ricarica(s, c)
                codice, origine = c.codice, c.origine
                c.anno = 2025
                try:
                    await s.commit()
                    errore = None
                except Exception as e:  # noqa: BLE001
                    errore = messaggio_errore(e)
                    await s.rollback()
                colonne = await colonne_presenti(s, Ruolo)
                reali = {}
                for t in MODELLI:
                    from common.dati_ente.db import colonne_tabella

                    reali[t] = await colonne_tabella(s, t)
            await motore.dispose()
            return codice, origine, errore, colonne, confronta_schema(reali)

        codice, origine, errore, colonne, esito = asyncio.run(esegui("v8"))
        self.assertEqual((codice, origine), ("26F01", "aura"))
        self.assertIn("fissi dalla creazione", errore)
        self.assertIn("contratto_servito_id", colonne)
        self.assertTrue(esito["compatibile"])
        self.assertEqual(esito["facoltative_assenti"], {})
        *_, colonne, esito = asyncio.run(esegui("v7"))
        self.assertNotIn("contratto_servito_id", colonne)
        self.assertTrue(esito["compatibile"])
        self.assertEqual(esito["facoltative_assenti"]["ruoli"], {"contratto_servito_id": "v8", "collega_nome": "v8"})


if __name__ == "__main__":
    unittest.main()
