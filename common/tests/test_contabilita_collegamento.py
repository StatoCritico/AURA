"""Contabilità → Gestionale contabile: WSDL, client SOAP, sessione, mappatura, cartella, configurazione, contro un servizio SIMULATO.
    python -m unittest common.tests.test_contabilita_collegamento
"""

from __future__ import annotations

import base64
import hashlib
import os
import tempfile
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import httpx

from common.contabilita.gestionale import adattatore as A
from common.contabilita.gestionale import collegamento as CO
from common.contabilita.gestionale import mappatura as MA
from common.contabilita.gestionale import soap as S
from common.contabilita.gestionale import wsdl as W
from common.contabilita.gestionale.modelli import CollegamentoContabile
from common.tests import contabilita_gestionale_finto as F

CIFRA = "chiave-di-prova"
IMP = SimpleNamespace(chiave_cifratura=CIFRA, upload_max_mb=5)


async def struttura():
    return await W.leggi(file={"finto.wsdl": F.WSDL, "ws": F.XSD_TIPI})


class Wsdl(unittest.IsolatedAsyncioTestCase):
    async def test_dal_sito_con_import(self):
        g = F.Gestionale()

        async def scarica(url):
            return (await S.scarica(g.http(), "GET", url, W.MAX_BYTE))[2]

        s = await W.leggi(F.WSDL_URL, scarica)
        self.assertEqual(s["avvisi"], [])
        self.assertEqual([o["nome"] for o in s["operazioni"]], ["ListaFatture", "FileFattura", "InserisciFattura", "RegistraLiquidazione", "StatoFattura", "ENTRA",
                                                                "LEGGIMANDATI", "LEGGIBUDGET"])  # fmt: skip
        o = W.operazione(s, f"{F.DOC}/ListaFatture")
        self.assertEqual((o["soap"], o["stile"], o["uso"], o["azione"], o["testo"]), ("1.1", "document", "literal", "urn:lista", "Elenco delle fatture"))
        self.assertEqual(o["ingresso"]["involucro"], ["urn:finto:ws", "ListaFatture"])
        campi = {c["percorso"]: c for c in W.piatti(o["uscita"]["campi"])}
        self.assertIn("Fatture/Fattura/IdDocumento", campi)  # dal tipo base (extension)
        self.assertEqual(campi["Fatture/Fattura/StatoFattura"]["valori"], ["R", "L", "P"])
        self.assertTrue(campi["Fatture/Fattura"]["ripetuto"])
        self.assertIn("Fatture/Fattura/@anno", campi)
        self.assertEqual(campi["Fatture/Fattura/Collegata"]["tipo"], "any")  # tipo che contiene se stesso: ci si ferma
        self.assertEqual(W.operazione(s, f"{F.MAN}/StatoFattura")["soap"], "1.2")
        e = W.operazione(s, f"{F.STO}/LEGGIMANDATI")
        self.assertEqual((e["uso"], e["ingresso"]["involucro"]), ("encoded", ["urn:finto:sto", "LEGGIMANDATI"]))
        self.assertIn("Mandati/*/NumMandato", [c["percorso"] for c in W.piatti(e["uscita"]["campi"])])

    async def test_file_mancante_altro_sito_e_zip(self):
        s = await W.leggi(file={"finto.wsdl": F.WSDL})
        self.assertTrue(any("caricalo insieme" in a for a in s["avvisi"]))
        esterno = F.WSDL.replace(b'schemaLocation="/ws?xsd=1"', b'schemaLocation="http://altro-sito/x.xsd"')
        chiesti = []

        async def scarica(url):
            chiesti.append(url)
            return esterno

        s = await W.leggi(F.WSDL_URL, scarica)
        self.assertEqual(chiesti, [F.WSDL_URL])  # mai verso un altro sito
        self.assertTrue(any("altro sito" in a for a in s["avvisi"]))
        import io
        import zipfile

        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("cartella/finto.wsdl", F.WSDL.replace(b'"/ws?xsd=1"', b'"tipi.xsd"'))
            z.writestr("cartella/tipi.xsd", F.XSD_TIPI)
        s = await W.leggi(file=W.file_caricati([("servizio.zip", b.getvalue())]))
        self.assertEqual(s["avvisi"], [])

    async def test_non_validi(self):
        bomba = b'<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><definitions xmlns="http://schemas.xmlsoap.org/wsdl/">&b;</definitions>'
        for dati, atteso in ((bomba, "DOCTYPE"), (b"<html/>", "non c'è un WSDL"), (b"non xml", "non è XML"),
                             (b'<description xmlns="http://www.w3.org/ns/wsdl"/>', "2.0"),
                             (b'<definitions xmlns="http://schemas.xmlsoap.org/wsdl/"/>', "nessuna operazione")):  # fmt: skip
            with self.subTest(atteso=atteso), self.assertRaisesRegex(S.ErroreSoap, atteso):
                await W.leggi(file={"a.wsdl": dati})

        async def infinito(url):
            n = int(url.rsplit("=", 1)[-1]) if "n=" in url else 0
            return f'<definitions xmlns="http://schemas.xmlsoap.org/wsdl/"><import namespace="x" location="/ws?n={n + 1}"/></definitions>'.encode()

        with self.assertRaisesRegex(S.ErroreSoap, "più di"):
            await W.leggi(F.WSDL_URL, infinito)


class Soap(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        S._SESSIONI.clear()
        self.s = await struttura()

    def test_username_token(self):
        adesso, nonce = datetime(2026, 12, 23, 10, 0, tzinfo=UTC), b"0123456789abcdef"
        t = S.Albero(S.username_token("utente", "pw", True, adesso, nonce))
        atteso = base64.b64encode(hashlib.sha1(nonce + b"2026-12-23T10:00:00Z" + b"pw").digest()).decode()
        self.assertEqual(t.testo("UsernameToken/Password"), atteso)
        self.assertEqual(S.Albero(S.username_token("utente", "pw", False)).testo("UsernameToken/Password"), "pw")

    def test_busta(self):
        o = W.operazione(self.s, f"{F.DOC}/ListaFatture")
        t = S.costruisci(o, {"Filtro/CodiceCIG": 'A<&"', "NumPagina": "1"}).decode()
        self.assertIn("A&lt;&amp;", t)
        self.assertIn("Lingua", t)  # obbligatorio senza valore: elemento vuoto
        self.assertNotIn("RighePerPagina", t)  # numero vuoto non valido: si omette
        self.assertNotIn("DataDa", t)
        with self.assertRaisesRegex(S.ErroreSoap, "non previsto dal WSDL"):
            S.costruisci(o, {"Filtro/Altro": "1"})
        with self.assertRaisesRegex(S.ErroreSoap, "non ammessi"):
            S.costruisci(o, {"Filtro/CodiceCIG": "a\x00b"})

    def test_percorsi(self):
        for p in ("a/b", "/a/@x", "a/xml()/b", "*", "."):
            self.assertEqual(S.valida_percorso(p), p)
        for p in ("", "a//b", "../a", "a/b[1]", "a b", "/"):
            with self.subTest(p=p), self.assertRaises(ValueError):
                S.valida_percorso(p)
        with self.assertRaisesRegex(S.ErroreSoap, "circolari"):
            S.Albero(S.leggi_xml('<a><b id="1" href="#2"/><c id="2" href="#1"/></a>')).testo("b/x")

    async def test_accessi(self):
        o = W.operazione(self.s, f"{F.MAN}/StatoFattura")
        for tipo in ("basic", "chiave", "wsse_testo", "wsse_digest"):
            with self.subTest(tipo=tipo):
                g = F.Gestionale([("1", "1", "", "", "", "P")])
                c = S.ClienteSoap(g.http(), F.BASE + "/ws", S.Accesso(tipo, F.UTENTE, F.PASSWORD, "X-Chiave"))
                with self.assertLogs("contabilita.gestionale") as registro:
                    r = await c.chiama(o, {"IdDocumento": "1"})
                self.assertEqual(r.corpo.testo("StatoFattura"), "P")
                q = g.richieste[-1]
                self.assertIn('action="urn:stato"', q.headers["content-type"])
                self.assertEqual({"basic": "authorization" in q.headers, "chiave": q.headers.get("x-chiave") == F.PASSWORD}.get(tipo, b"UsernameToken" in q.content), True)
                pulita = S.ripulisci(q.content, c.segreti())
                for t in (*registro.output, pulita, repr(c.accesso)):
                    self.assertNotIn(F.PASSWORD, t)
                    self.assertNotIn("S3greta", t)

    async def test_errori(self):
        g = F.Gestionale()
        c = S.ClienteSoap(g.http(), F.BASE + "/ws")
        with self.assertRaises(S.FaultSoap) as e:
            await c.chiama(W.operazione(self.s, f"{F.DOC}/FileFattura"), {"IdDocumento": "9"})
        self.assertIn("Documento inesistente", str(e.exception))
        self.assertIn("D404", str(e.exception))
        with self.assertRaisesRegex(S.FaultSoap, "Fattura sconosciuta"):
            await c.chiama(W.operazione(self.s, f"{F.MAN}/StatoFattura"), {"IdDocumento": "9"})
        o = W.operazione(self.s, f"{F.DOC}/FileFattura")
        for guasto, atteso in ((httpx.Response(401, text="no"), "Credenziali rifiutate"), (httpx.Response(200, text="<html/>"), "non è un messaggio SOAP"),
                               (httpx.Response(302, headers={"location": "http://10.0.0.1"}), "rimanda a un altro"),
                               (httpx.Response(502, text="x"), "HTTP 502"), (httpx.Response(200, content=b"x" * 2000), "oltre il limite")):  # fmt: skip
            g.guasto = guasto
            c.max_risposta = 1000
            with self.subTest(atteso=atteso), self.assertRaisesRegex(S.ErroreSoap, atteso):
                await c.chiama(o, {"IdDocumento": "9"})

    def test_ripulisci(self):
        t = S.ripulisci("<IBAN>IT60X0542811101000000123456</IBAN><n:Password a='1'>pippo</n:Password><X>&lt;TOKEN&gt;abc&lt;/TOKEN&gt;</X>" + "A" * 900 + "<IdSessione>Q1</IdSessione>")
        for x in ("IT60X", "pippo", "abc", "AAAA", "Q1"):
            self.assertNotIn(x, t)

    def test_indirizzi(self):
        self.assertIsNone(S.motivo_rifiuto(F.WSDL_URL, F.HOST))
        self.assertIn("CONTABILITA_HOST_INTERNI", S.motivo_rifiuto("http://10.0.0.1/ws?wsdl"))
        self.assertIn("CONTABILITA_HOST_INTERNI", S.motivo_rifiuto("https://127.0.0.1/ws"))
        self.assertIn("credenziali", S.motivo_rifiuto(F.WSDL_URL + "&password=x", F.HOST))
        self.assertIsNotNone(S.motivo_rifiuto("file:///etc/passwd"))


class Mappatura(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        S._SESSIONI.clear()
        self.s = await struttura()
        self.g = F.Gestionale([(f"D{i}", f"{i}/2026", f"{i:02d}/11/2026", "A00000000A" if i < 4 else "B00000000B", "1.220,00", "P" if i == 1 else "R") for i in range(1, 6)],
                              {"D1": F.fattura_xml("1/2026", "2026-11-01", "1000.00")})  # fmt: skip

    def ad(self, mappa=F.MAPPATURA, sessione=False, password=F.PASSWORD):
        m = MA.leggi(mappa)
        a = S.Accesso("sessione" if sessione else "nessuna", F.UTENTE, password)
        return A.AdattatoreSoap(m, self.s, S.ClienteSoap(self.g.http(), F.BASE + "/ws", a, MA.sessione(m, self.s, F.UTENTE, password) if sessione else None))

    async def test_elenco_con_pagine(self):
        r = await self.ad().esegui("elenco_fatture", cig="A00000000A", dal=date(2026, 11, 1), partita_iva="1")
        self.assertEqual([x["numero"] for x in r.righe], ["1/2026", "2/2026", "3/2026"])
        self.assertEqual(r.righe[0], {"id": "D1", "numero": "1/2026", "data": date(2026, 11, 1), "fornitore": "Impresa & figli", "partita_iva": "01234567897",
                                      "cig": "A00000000A", "totale": Decimal("1220.00"), "stato": "pagata"})  # fmt: skip
        self.assertEqual(len(self.g.richieste), 2)  # due righe per pagina
        self.assertIn(b"2026-11-01", self.g.richieste[0].content)
        self.assertTrue(any("non filtra" in a for a in r.avvisi))
        with self.assertRaisesRegex(S.ErroreSoap, "CIG non trovato"):
            await self.ad().esegui("elenco_fatture", cig="ERRORE0000")

    async def test_file_base64_e_mtom(self):
        for mtom in (False, True):
            self.g.mtom = mtom
            contenuto, nome = await self.ad().leggi("D1")
            self.assertEqual((contenuto, nome), (self.g.file["D1"], "IT01234567897_D1.xml"))

    async def test_interfaccia_comune(self):
        doc, avvisi = await self.ad().elenca(cig="A00000000A", dal=date(2026, 11, 1))
        self.assertEqual([(d.id, d.numero, d.cig, d.stato) for d in doc][:2], [("D1", "1/2026", ["A00000000A"], "pagata"), ("D2", "2/2026", ["A00000000A"], "ricevuta")])
        self.assertEqual(avvisi, [])
        self.assertEqual((await self.ad().stato("D1"))["mandato_numero"], "M-77")

    async def test_stato_centesimi_e_vuoti(self):
        r = await self.ad().esegui("stato_fattura", id="D1")
        self.assertEqual(r.righe, [{"stato": "pagata", "liquidazione_data": date(2026, 11, 5), "mandato_numero": "M-77", "importo_pagato": Decimal("1000")}])
        self.assertEqual((await self.ad().esegui("stato_fattura", id="D2")).righe, [{"stato": "ricevuta"}])  # vuoti: mai zero

    async def test_sessione(self):
        ad = self.ad(F.MAPPATURA_SESSIONE, True)
        r = await ad.esegui("pagamenti", id="D1")
        self.assertEqual([(x["mandato_numero"], x["data"], x["importo"]) for x in r.righe],
                         [("10", date(2026, 11, 5), Decimal("600.00")), ("11", date(2026, 11, 20), Decimal("400.00"))])  # fmt: skip
        await ad.esegui("pagamenti", id="D1")
        self.assertEqual(len(self.g.sessioni), 1)  # la sessione si riusa
        self.g.valida = "altra"  # scaduta dal servizio (Fault): si rientra una volta
        self.assertEqual(len((await ad.esegui("pagamenti", id="D1")).righe), 2)
        self.assertEqual(len(self.g.sessioni), 2)
        self.g.valida = "altra"  # scaduta detta nello stato di ritorno, non con un Fault
        r = await ad.esegui("autorizzazioni_spesa", codice="2026-12-1")
        self.assertEqual(r.righe, [{"codice": "2026-12-1", "descrizione": "Manutenzioni", "importo": Decimal("10000.00"), "residuo": Decimal("2500.50")}])
        self.assertEqual(len(self.g.sessioni), 3)
        S._SESSIONI.clear()
        with self.assertRaisesRegex(S.FaultSoap, "password errati"):
            await self.ad(F.MAPPATURA_SESSIONE, True, "sbagliata").esegui("pagamenti", id="D1")

    async def test_sessione_in_intestazione(self):
        for posizione in ("intestazione_soap", "intestazione_http"):
            S._SESSIONI.clear()
            m = MA.leggi(F.MAPPATURA | {"sessione": {**F.MAPPATURA["sessione"], "posizione": posizione, "nome": "SessId", "ns": "urn:s"}})
            c = S.ClienteSoap(self.g.http(), F.BASE, S.Accesso("sessione", F.UTENTE, F.PASSWORD), MA.sessione(m, self.s, F.UTENTE, F.PASSWORD))
            await A.AdattatoreSoap(m, self.s, c).esegui("stato_fattura", id="D1")
            q = self.g.richieste[-1]
            self.assertTrue(b"SessId" in q.content if posizione == "intestazione_soap" else q.headers["sessid"].startswith("SESS"))

    async def test_problemi_e_sola_lettura(self):
        m = MA.leggi(F.MAPPATURA)
        self.assertEqual(MA.problemi(m, self.s, True), {})
        m.funzioni["fattura_xml"].operazione = f"{F.DOC}/InserisciFattura"
        self.assertTrue(any("scrivere" in x for x in MA.problemi(m, self.s)["fattura_xml"]))
        with self.assertRaisesRegex(S.ErroreSoap, "scrivere"):
            await A.AdattatoreSoap(m, self.s, S.ClienteSoap(self.g.http(), F.BASE)).esegui("fattura_xml", id="1")
        self.assertEqual(self.g.richieste, [])
        for nome, atteso in (("CREARIGABOLLA", True), ("InsertInvoice", True), ("wsSalvaFattura", True), ("GetFatture", False), ("ListaFatture", False),
                             ("GETUTENTE", False), ("RegistroFatture", False), ("CREATESTATABOLLA", True)):  # fmt: skip
            self.assertEqual(MA.sembra_scrittura(nome), atteso, nome)
        with self.assertRaisesRegex(A.NonConfigurato, "non ancora disponibili"):
            await self.ad().esegui("ordini", cig="A00000000A")
        for brutta in ({"funzioni": {"inventata": {"operazione": "x"}}}, {"funzioni": {"ordini": {"operazione": "x", "campi": {"boh": {"percorso": "a"}}}}},
                       {"funzioni": {"ordini": {"operazione": "x", "elenco": "a//b"}}}, {"altro": 1}, {"data": "mm/gg/aa"}):  # fmt: skip
            with self.subTest(brutta=brutta), self.assertRaisesRegex(ValueError, "Mappatura non valida"):
                MA.leggi(brutta)

    async def test_proposte(self):
        self.assertEqual(MA.operazioni_probabili("elenco_fatture", self.s)[0]["chiave"], f"{F.DOC}/ListaFatture")
        self.assertNotIn(f"{F.DOC}/InserisciFattura", [o["chiave"] for o in MA.operazioni_probabili("elenco_fatture", self.s)])
        p = MA.proponi("elenco_fatture", W.operazione(self.s, f"{F.DOC}/ListaFatture"))["funzione"]
        self.assertEqual(p["elenco"], "Fatture/Fattura")
        self.assertEqual({k: v["percorso"] for k, v in p["campi"].items()}, {k: v["percorso"] for k, v in F.MAPPATURA["funzioni"]["elenco_fatture"]["campi"].items()})
        self.assertEqual({k: v["percorso"] for k, v in p["parametri"].items()}, {k: v["percorso"] for k, v in F.MAPPATURA["funzioni"]["elenco_fatture"]["parametri"].items()})
        p = MA.proponi("fattura_xml", W.operazione(self.s, f"{F.DOC}/FileFattura"))["funzione"]
        self.assertEqual({k: v["percorso"] for k, v in p["campi"].items()}, {"contenuto": "ContenutoFile", "nome_file": "NomeFile"})
        # XML dentro una stringa: nessun campo inventato, si indica dove guardare
        self.assertEqual(MA.proponi("autorizzazioni_spesa", W.operazione(self.s, f"{F.STO}/LEGGIBUDGET"))["testo_xml"], ["XmlOut"])

    def test_preset_solo_sessione(self):
        m = MA.leggi(MA.PRESET["nfs"]["mappatura"])
        self.assertEqual(m.funzioni, {})
        self.assertFalse(m.verificata)
        self.assertIn("Non verificato", m.avvertenza)

    def test_conversioni(self):
        for t, atteso in (("2026-11-05", (2026, 11, 5)), ("05/11/2026", (2026, 11, 5)), ("5.11.2026", (2026, 11, 5)), ("20261105", (2026, 11, 5)),
                          ("05112026", (2026, 11, 5)), ("2026-11-05T10:00:00+01:00", (2026, 11, 5)), ("05/11/2026 00:00:00", (2026, 11, 5))):  # fmt: skip
            self.assertEqual(MA.leggi_data(t), date(*atteso), t)
        for t in ("31/02/2026", "ieri", ""):
            with self.assertRaises(ValueError):
                MA.leggi_data(t)
        self.assertEqual(MA.leggi_numero("1.234", "virgola"), Decimal("1234"))
        self.assertEqual(MA.leggi_numero("1.234,50"), Decimal("1234.50"))
        self.assertEqual(MA.leggi_numero("-12.5", "punto"), Decimal("-12.5"))
        self.assertEqual(MA.leggi_file("<a/>"), b"<a/>")
        with self.assertRaises(ValueError):
            MA.leggi_file("non base64!")


class Cartella(unittest.IsolatedAsyncioTestCase):
    async def test_cartella(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": d}):
            base = Path(d) / "FATTURE"
            (base / "2026").mkdir(parents=True)
            (base / "2026" / "a.xml").write_bytes(b"<x/>")
            (base / "b.XML.p7m").write_bytes(b"x")
            (base / "leggimi.txt").write_bytes(b"x")
            (base / "~tmp.xml").write_bytes(b"x")
            (Path(d) / "fuori.xml").write_bytes(b"segreto")
            ad = A.AdattatoreCartella(A.cartella("FATTURE"), 100)
            self.assertEqual([r["id"] for r in (await ad.esegui("elenco_fatture")).righe], ["b.XML.p7m", "2026/a.xml"])
            self.assertEqual(await ad.leggi("2026/a.xml"), (b"<x/>", "a.xml"))
            for id_ in ("../fuori.xml", "/etc/passwd", "nulla.xml"):
                with self.assertRaises(S.ErroreSoap):
                    await ad.leggi(id_)
            os.symlink(Path(d) / "fuori.xml", base / "link.xml")
            with self.assertRaises(S.ErroreSoap):
                await ad.leggi("link.xml")
            self.assertEqual([(d.id, d.nome_file, d.numero) for d in (await ad.elenca())[0]][0], ("b.XML.p7m", "b.XML.p7m", None))
            with self.assertRaises(A.NonConfigurato):
                await ad.stato("2026/a.xml")
            with self.assertRaises(ValueError):
                A.cartella(".")


class Configurazione(unittest.IsolatedAsyncioTestCase):
    def cambia(self, c, **dati):
        return CO.cambia(c, dati, chiave_cifratura=CIFRA, host_interni=f"{F.HOST},altro-finto")

    async def test_ciclo(self):
        c = CollegamentoContabile(ente_id="e", tipo="soap", autenticazione="nessuna", attivo=False)
        v = CO.vista(c)
        self.assertFalse(v["pronto"])
        self.assertIn("non ancora disponibili", v["mancanze"][0])
        self.assertEqual((await CO.prova_generale(c, IMP, None))[0], "ERRORE")
        self.cambia(c, url_wsdl=F.WSDL_URL, autenticazione="sessione", utente=F.UTENTE, segreto=F.PASSWORD)
        self.assertNotIn(F.PASSWORD, str(CO.vista(c)))
        self.assertNotIn(c.segreto_cifrato, str(CO.vista(c)))
        with self.assertRaisesRegex(CO.ConfigurazioneNonValida, "manca"):
            self.cambia(c, attivo=True)
        c.attivo = False
        g = F.Gestionale()
        await CO.leggi_wsdl(c, g.http(), chiave_cifratura=CIFRA, host_interni=F.HOST)
        self.assertEqual(CO.indirizzo(c), F.BASE + "/ws")
        self.assertIsNotNone(c.segreto_cifrato)
        # preset: solo la sessione, che nel servizio finto non c'è
        CO.imposta_mappatura(c, MA.PRESET["nfs"]["mappatura"])
        self.assertIn("sessione", CO.vista(c)["problemi"])
        # i nomi brevi si completano con il WSDL
        breve = {**F.MAPPATURA, "sessione": {**F.MAPPATURA["sessione"], "operazione": "ENTRA"}}
        self.assertEqual(CO.imposta_mappatura(c, breve).sessione.operazione, f"{F.STO}/ENTRA")
        self.assertTrue(CO.pronto(c), CO.mancanze(c))
        self.cambia(c, attivo=True)
        S._SESSIONI.clear()
        esito, messaggio = await CO.prova_generale(c, IMP, g.http())
        self.assertEqual(esito, "OK", messaggio)
        # altro sito: via segreto e WSDL; il collegamento attivo non può restare senza
        with self.assertRaises(CO.ConfigurazioneNonValida):
            self.cambia(c, url_wsdl="http://altro-finto:8080/ws?wsdl")
        self.assertIsNone(c.segreto_cifrato)
        self.assertIsNone(c.struttura)

    async def test_indirizzo_del_wsdl_su_altro_sito(self):
        c = CollegamentoContabile(ente_id="e", tipo="soap", autenticazione="nessuna", attivo=False)
        await CO.leggi_wsdl(c, None, [("finto.wsdl", F.WSDL), ("ws", F.XSD_TIPI)])
        self.assertIsNone(CO.indirizzo(c))  # da file: l'indirizzo va confermato
        self.assertTrue(any("scrivilo per confermarlo" in x for x in CO.mancanze(c)))
        self.cambia(c, segreto="x")
        self.assertIn("segreto tolto (indirizzo cambiato)", self.cambia(c, endpoint=F.BASE + "/ws"))
        with self.assertRaises(CO.ConfigurazioneNonValida):
            self.cambia(c, endpoint="http://169.254.169.254/latest")

    async def test_trasporto_protetto(self):
        async with S.crea_http("") as http:
            with self.assertRaisesRegex(S.ErroreSoap, "non raggiungibile"):
                await S.scarica(http, "GET", "https://127.0.0.1/ws?wsdl", 100)
        with self.assertRaisesRegex(S.ErroreSoap, "Certificato"):
            S.contesto_tls(certificato="/non/esiste.pem")


if __name__ == "__main__":
    unittest.main()
