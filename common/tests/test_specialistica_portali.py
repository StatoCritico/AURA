"""Assistente specialistico, raccolta dai portali e archivio in file (18/12/2026): riconoscimento degli
estremi, raccoglitore `portali` (pagine HTML e feed RSS con httpx finto), giro notturno con le novità
instradate per pagina e senza doppioni (stessa URN), archivio nella cartella «normativa» (nomi, livelli,
abrogate, storico delle versioni, indice). Su SQLite in memoria e in una cartella temporanea, senza rete.
    python -m pytest common/tests/test_specialistica_portali.py
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

import httpx
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common import rete
from common.config import Settings
from common.models import Base, Ente
from common.pacchetti import analizza, importa, leggi_pacchetto
from common.specialistica import archivio as A
from common.specialistica import formato, giro, indicizza, recupero
from common.specialistica import modelli as M
from common.specialistica import raccoglitori as R
from common.specialistica.estremi import estremi, riconosci
from common.specialistica.raccoglitori import portali as P
from common.tests.specialistica_finti import URN_192, NormattivaFinta, file_pacchetto

ENTE = "ente-di-prova"
PAGINA = "https://www.ministero-finto.example.it/normativa"
PAGINA_AMB = "https://www.ambiente-finto.example.it/circolari"
FEED = "https://www.gazzetta-finta.example.it/rss/SG"

HTML = """
<html><body>
<header><a href="/home">Home</a></header>
<nav><a href="/normativa/decreti">D.M. 1 gennaio 2001 nel menu</a></nav>
<main><ul>
  <li>Decreto legislativo 19 agosto 2005, n. 192 – prestazione energetica
      <a href="https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2005-08-19;192!vig=">Normattiva</a></li>
  <li><a href="/doc/dm-2026-10-07.pdf">D.M. 7 ottobre 2026 – Requisiti degli impianti termici</a></li>
  <li><a href="/doc/circ-12.pdf">Circolare n. 12 del 3 novembre 2026</a> – chiarimenti sul conto termico</li>
  <li><a href="/doc/lr.pdf">Legge regionale 2 dicembre 2026, n. 15</a></li>
  <li><a href="https://eur-lex.europa.eu/legal-content/IT/TXT/?uri=CELEX:32024L1275">Direttiva EPBD</a></li>
  <li><a href="/notizie/convegno">Convegno sull'energia del 5 dicembre 2026</a></li>
  <li><a href="/doc/uni.pdf">UNI 10339</a></li>
</ul></main>
<footer><a href="/privacy">Privacy</a></footer>
</body></html>
"""

HTML_AMB = """<main><p><a href="/c/rifiuti.pdf">Circolare 10 ottobre 2026, n. 3 – gestione dei rifiuti sanitari</a></p></main>"""

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Gazzetta finta</title>
<item><title>DECRETO 11 dicembre 2026 - Incentivi per l'efficienza energetica degli edifici pubblici</title>
<link>https://www.gazzetta-finta.example.it/eli/id/2026/12/18/26A00001/SG</link>
<description>MINISTERO DELL'AMBIENTE E DELLA SICUREZZA ENERGETICA</description></item>
<item><title>DECRETO 12 dicembre 2026 - Disciplina delle sagre e feste patronali</title>
<link>https://www.gazzetta-finta.example.it/eli/id/2026/12/18/26A00002/SG</link></item>
</channel></rss>"""


def risposte(pagine: dict[str, str]):
    def risposta(r: httpx.Request):
        url = str(r.url)
        if url in pagine:
            tipo = "application/rss+xml" if url.endswith("SG") else "text/html; charset=utf-8"
            return httpx.Response(200, text=pagine[url], headers={"Content-Type": tipo})
        if url.endswith(".pdf"):
            return httpx.Response(200, content=b"%PDF-1.4 finto", headers={"Content-Type": "application/pdf"})
        if "/eli/id/" in url:
            return httpx.Response(200, text="<main><p>Art. 1. Il decreto incentiva l'efficienza energetica.</p></main>",
                                  headers={"Content-Type": "text/html"})  # fmt: skip
        return httpx.Response(404, text="non trovato")

    return risposta


def ctx(http, pagine, stato=None, url_noti=None):
    return R.Contesto(http, [], stato if stato is not None else {}, url_noti or set(), None, pagine=pagine)


class Estremi(unittest.TestCase):
    def test_riconoscimento(self):
        casi = {
            "D.Lgs. 9 aprile 2008, n. 81": ("decreto_legislativo", "2008-04-09", "81",
                                            "urn:nir:stato:decreto.legislativo:2008-04-09;81"),
            "DPR_151_2011": ("dpr", None, "151", "urn:nir:stato:decreto.del.presidente.della.repubblica:2011;151"),
            "DM 37-08 impianti": ("dm", None, "37", "urn:nir:stato:decreto:2008;37"),
            "Decreto 3 agosto 2015 - Codice": ("dm", "2015-08-03", None, "urn:nir:stato:decreto:2015-08-03"),
            "Legge regionale 30 luglio 2015, n. 13": ("legge_regionale", "2015-07-30", "13", None),
            "Decreto legislativo 152 del 2006": ("decreto_legislativo", None, "152",
                                                 "urn:nir:stato:decreto.legislativo:2006;152"),
            "R.D. 1265/1934": ("regio_decreto", None, "1265", "urn:nir:stato:regio.decreto:1934;1265"),
            "2008-04-09 DLgs 81": ("decreto_legislativo", "2008-04-09", "81",
                                   "urn:nir:stato:decreto.legislativo:2008-04-09;81"),
        }  # fmt: skip
        for testo, atteso in casi.items():
            e = riconosci(testo)
            self.assertIsNotNone(e, testo)
            self.assertEqual((e.tipo.codice, e.data, e.numero, e.urn), atteso, testo)

    def test_citazioni_e_ue(self):
        self.assertEqual(riconosci("D.M. 22 gennaio 2008, n. 37").citazione(), "D.M. 22 gennaio 2008, n. 37")
        self.assertEqual(riconosci("legge 10/1991").citazione(), "L. n. 10/1991")
        d = riconosci("Direttiva (UE) 2024/1275")
        self.assertEqual((d.celex, d.citazione()), ("32024L1275", "Direttiva (UE) 2024/1275"))
        r = riconosci("Regolamento (CE) n. 1907/2006")
        self.assertEqual((r.celex, r.citazione()), ("32006R1907", "Regolamento (CE) n. 1907/2006"))

    def test_non_atti(self):
        for testo in ("Testo unico", "Notizie del 12 dicembre 2025", "Home", "Convegno del 5 dicembre 2026"):
            self.assertIsNone(riconosci(testo), testo)

    def test_collegamenti(self):
        e = estremi("qui", "https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2005-08-19;192!vig=")
        self.assertEqual((e.tipo.codice, e.urn, e.da_collegamento), ("decreto_legislativo", URN_192, True))
        e = estremi("link", "https://eur-lex.europa.eu/legal-content/IT/TXT/?uri=CELEX%3A32024L1275")
        self.assertEqual((e.tipo.codice, e.celex), ("direttiva_ue", "32024L1275"))


class Portali(unittest.IsolatedAsyncioTestCase):
    def test_voci(self):
        voci = P.voci_html(HTML, PAGINA)
        urls = [u for u, _, _ in voci]
        self.assertNotIn("https://www.ministero-finto.example.it/home", urls)  # intestazione, menu, piè di pagina
        self.assertNotIn("https://www.ministero-finto.example.it/normativa/decreti", urls)
        atti = {n.estremi: n for _, n in P.novita_da(voci, PAGINA, set())}
        self.assertEqual(set(atti), {"D.Lgs. 19 agosto 2005, n. 192", "D.M. 7 ottobre 2026", "Circolare 3 novembre 2026, n. 12",
                                     "L.R. 2 dicembre 2026, n. 15", "Direttiva (UE) 2024/1275"})  # fmt: skip
        dlgs = atti["D.Lgs. 19 agosto 2005, n. 192"]
        self.assertEqual((dlgs.urn, dlgs.fonte, dlgs.categoria, dlgs.confermata, dlgs.pagina), (URN_192, "normattiva", "norma", True, PAGINA))
        dm = atti["D.M. 7 ottobre 2026"]
        self.assertEqual((dm.urn, dm.url), ("urn:nir:stato:decreto:2026-10-07", "https://www.ministero-finto.example.it/doc/dm-2026-10-07.pdf"))
        circ = atti["Circolare 3 novembre 2026, n. 12"]
        self.assertEqual((circ.categoria, circ.tipo, circ.urn, circ.fonte), ("documento", "circolare", None, "altra"))
        ue = atti["Direttiva (UE) 2024/1275"]
        self.assertEqual((ue.celex, ue.fonte), ("32024L1275", "eurlex"))
        self.assertTrue(all(n.chiave.startswith("port-") for n in atti.values()))
        self.assertEqual(dlgs.chiave, "port-decreto-legislativo-2005-08-19-192")

    def test_feed(self):
        self.assertTrue(P.e_feed(RSS))
        voci = P.voci_feed(RSS, FEED)
        self.assertEqual(len(voci), 2)
        self.assertEqual(voci[0][0], "https://www.gazzetta-finta.example.it/eli/id/2026/12/18/26A00001/SG")
        self.assertIn("MINISTERO DELL'AMBIENTE", voci[0][2])
        n = P.novita_da(voci, FEED, set())
        self.assertEqual([x.estremi for _, x in n], ["D.M. 11 dicembre 2026", "D.M. 12 dicembre 2026"])

    async def test_raccogli_prima_lettura_e_limite(self):
        stato: dict = {}
        with mock.patch.object(rete, "verifica_url", lambda u: u), mock.patch.object(P, "MAX_PER_GIRO", 3):
            async with httpx.AsyncClient(transport=httpx.MockTransport(risposte({PAGINA: HTML}))) as http:
                prima = await P.raccogli(ctx(http, [PAGINA], stato))  # anche la prima lettura dà novità
                self.assertEqual(len(prima), 3)
                seconda = await P.raccogli(ctx(http, [PAGINA], stato))  # le altre la notte dopo
                self.assertEqual(len(seconda), 2)
                self.assertFalse({n.chiave for n in prima} & {n.chiave for n in seconda})
                self.assertEqual(await P.raccogli(ctx(http, [PAGINA], stato)), [])

    async def test_senza_pagine_e_pagine_guaste(self):
        with self.assertRaises(R.RaccoglitoreSaltato):
            await P.raccogli(ctx(None, []))
        stato: dict = {}
        with mock.patch.object(rete, "verifica_url", lambda u: u):
            async with httpx.AsyncClient(transport=httpx.MockTransport(risposte({PAGINA: HTML}))) as http:
                with self.assertRaises(ValueError):
                    await P.raccogli(ctx(http, ["https://www.guasto.example.it/x"]))
                novita = await P.raccogli(ctx(http, ["https://www.guasto.example.it/x", PAGINA], stato))
                self.assertTrue(novita)
                self.assertIn("HTTP 404", stato["ultimi_errori"][0])

    async def test_sito_volto(self):
        """Sito Plone 6 Volto: l'HTML non ha contenuto, la pagina è un indice; gli atti sono nelle sottopagine
        (API REST /++api++/)."""
        base = "https://ambiente.regione-finta.example.it"
        indice = {"items": [{"@id": f"{base}/it/aria/normativa/normativa-regionale", "title": "Normativa regionale"},
                            {"@id": f"{base}/altro", "title": "Fuori dalla sezione"}],
                  "blocks": {"a": {"value": [{"type": "link", "data": {"url": f"{base}/it/aria/normativa/normativa-europea"},
                                              "children": [{"text": "Normativa europea"}]}]}}}  # fmt: skip
        regionale = {"items": [], "blocks": {"b": {"value": [{"type": "p", "children": [
            {"type": "link", "data": {"url": f"{base}/it/dgr-2236.pdf"},
             "children": [{"text": "Delibera di Giunta regionale 28 dicembre 2009, n. 2236"}]}]}]}}}  # fmt: skip
        europea = {"items": [{"@id": f"{base}/it/aria/normativa/normativa-europea/direttiva-2008-50",
                              "title": "Direttiva 2008/50/CE qualità dell'aria"}]}  # fmt: skip
        json_per = {"/++api++/it/aria/normativa": indice, "/++api++/it/aria/normativa/normativa-regionale": regionale,
                    "/++api++/it/aria/normativa/normativa-europea": europea}  # fmt: skip

        def risposta(r: httpx.Request):
            if r.url.path in json_per:
                return httpx.Response(200, json=json_per[r.url.path])
            return httpx.Response(200, text="<html><body><div id='main'></div><script>window.__APIROOT__=1</script></body></html>",
                                  headers={"Content-Type": "text/html"})  # fmt: skip

        with mock.patch.object(rete, "verifica_url", lambda u: u):
            async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as http:
                novita = await P.raccogli(ctx(http, [f"{base}/it/aria/normativa"]))
        per = {n.estremi: n for n in novita}
        self.assertEqual(set(per), {"D.G.R. 28 dicembre 2009, n. 2236", "Direttiva 2008/50"})
        self.assertEqual(per["D.G.R. 28 dicembre 2009, n. 2236"].url, f"{base}/it/dgr-2236.pdf")
        self.assertEqual(per["Direttiva 2008/50"].celex, "32008L0050")

    def test_paragrafi_non_attribuiti(self):
        html = ("<main><p>La fatturazione elettronica è uno dei progetti strategici dell'agenda digitale; "
                + "si veda anche il provvedimento dell'Agenzia delle entrate " * 6
                + "e il decreto legislativo 27 dicembre 2018, n. 148. <a href='/provv.pdf'>provvedimento</a></p></main>")  # fmt: skip
        self.assertEqual(P.novita_da(P.voci_html(html, PAGINA), PAGINA, set()), [])

    def test_registrato(self):
        self.assertIs(R.registro()["portali"], P.raccogli)
        self.assertIn("portali", formato.RACCOGLITORI)


class Archivio(unittest.TestCase):
    def test_nomi(self):
        self.assertEqual(A.nome_sicuro('Ambiente\x07cque: "acque"/reflue?'), "Ambiente_cque_acque_reflue")
        a = M.SpecArgomento(codice="sicurezza", nome="Sicurezza sul lavoro", ordine=60)
        self.assertEqual(A.cartella_argomento(a), "06_Sicurezza_sul_lavoro")
        f = M.SpecFonte(tipo="decreto_legislativo", categoria="norma", estremi="D.Lgs. 9 aprile 2008, n. 81",
                        breve="Testo unico salute e sicurezza", urn="urn:nir:stato:decreto.legislativo:2008-04-09;81",
                        regione="", ambito="nazionale")  # fmt: skip
        self.assertEqual(A.nome_base(f), "2008-04-09_DLGS_81_Testo_unico_salute_e_sicurezza")
        self.assertEqual(A.livello(f), "2_Nazionale")
        self.assertEqual(A.livello(M.SpecFonte(tipo="legge_regionale", categoria="norma", regione="emilia_romagna",
                                               ambito="regionale"), "Emilia-Romagna"), "3_Regionale_Emilia-Romagna")  # fmt: skip
        self.assertEqual(A.livello(M.SpecFonte(tipo="direttiva_ue", categoria="norma", regione="", celex="32024L1275",
                                               ambito="ue")), "1_UE")  # fmt: skip
        self.assertEqual(A.livello(M.SpecFonte(tipo="circolare_vvf", categoria="documento", regione="", ambito="nazionale")),
                         "4_Prassi")  # fmt: skip
        self.assertEqual(A.livello(M.SpecFonte(tipo="parere_mit", categoria="documento", regione="", ambito="nazionale")),
                         "5_Giurisprudenza_e_pareri")  # fmt: skip


class GiroEArchivio(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.radice = Path(self.tmp.name)
        # SQLite su file: il battito del giro usa una connessione sua, in parallelo
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.radice / 'prova.db'}")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.sessioni = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.sessioni() as db:
            db.add(Ente(id=ENTE, codice="prova", nome="Ente di prova", moduli_json=[], dati_json={}))
            await db.commit()
            p = leggi_pacchetto(file_pacchetto())
            await analizza(db, ENTE, p)
            await importa(db, ENTE, p, None)
            await db.commit()
            argomenti = {a.codice: a for a in (await db.scalars(select(M.SpecArgomento))).all()}
            argomenti["energia"].sorveglianza = [
                {"raccoglitore": "portali", "parole_chiave": [], "pagine": [PAGINA]},
                {"raccoglitore": "portali", "parole_chiave": ["efficienza energetica"], "pagine": [FEED]},
            ]
            argomenti["ambiente"].sorveglianza = [{"raccoglitore": "portali", "pagine": [PAGINA_AMB, FEED],
                                                   "parole_chiave": ["rifiuti"]}]  # fmt: skip
            await db.commit()
        recupero.svuota_cache()
        self.env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(self.radice)})
        self.env.start()
        self.verifica = mock.patch.object(rete, "verifica_url", lambda u: u)
        self.verifica.start()

    async def asyncTearDown(self):
        self.verifica.stop()
        self.env.stop()
        await self.motore.dispose()
        self.tmp.cleanup()

    async def _giro(self, normattiva, adesso: datetime, pagine=None) -> dict:
        ids = await giro.dovuti(self.sessioni, 3, adesso)
        self.assertTrue(await giro.prendi(self.sessioni, ids[0]))
        trasporto = httpx.MockTransport(risposte(pagine or {PAGINA: HTML, PAGINA_AMB: HTML_AMB, FEED: RSS}))
        async with httpx.AsyncClient(transport=trasporto) as http:
            g = giro.Giro(self.sessioni, normattiva, Settings(_env_file=None), http=http,
                          raccoglitori={"portali": P.raccogli}, oggi=adesso.date())  # fmt: skip
            await g.esegui(ids[0])
        async with self.sessioni() as db:
            return (await db.get(M.SpecAggiornamento, ids[0])).dettagli

    async def _fonti(self, codice: str) -> dict[str, M.SpecFonte]:
        async with self.sessioni() as db:
            a = await db.scalar(select(M.SpecArgomento).where(M.SpecArgomento.codice == codice))
            q = select(M.SpecFonte).where(M.SpecFonte.argomento_id == a.id, M.SpecFonte.valido_al.is_(None))
            return {f.estremi: f for f in (await db.scalars(q)).all()}

    async def test_giro_portali_e_archivio(self):
        normattiva = NormattivaFinta()
        dettagli = await self._giro(normattiva, datetime(2026, 12, 18, 4, 0))
        self.assertEqual(dettagli["raccoglitori"]["portali"]["esito"], "OK")
        energia = await self._fonti("energia")
        # il D.Lgs. 192/2005 c'era già (stessa URN): nessun doppione; gli altri atti entrano confermati
        self.assertEqual(sum(1 for f in energia.values() if f.urn == URN_192), 1)
        for estremi_atto in ("D.M. 7 ottobre 2026", "Circolare 3 novembre 2026, n. 12", "Direttiva (UE) 2024/1275",
                             "D.M. 11 dicembre 2026"):  # fmt: skip
            f = energia[estremi_atto]
            self.assertEqual((f.origine, f.confermata, f.stato, f.raccoglitore), (M.NOTTURNO, True, M.VIGENTE, "portali"))
        self.assertEqual(energia["Direttiva (UE) 2024/1275"].celex, "32024L1275")
        self.assertNotIn("D.M. 12 dicembre 2026", energia)  # feed: senza le parole chiave dell'elenco
        self.assertNotIn("L.R. 2 dicembre 2026, n. 15", energia)  # legge regionale: solo negli elenchi regionali
        # il DM che Normattiva non ha: testo dal documento sul portale
        self.assertEqual((energia["D.M. 7 ottobre 2026"].dettagli or {}).get("normattiva"), "non trovato")
        ambiente = await self._fonti("ambiente")
        self.assertEqual(set(ambiente), {"Circolare 10 ottobre 2026, n. 3"})  # solo le pagine del suo elenco

        # archivio nella cartella «normativa»
        self.assertEqual(dettagli["archivio"]["errori"], 0, dettagli["errori"])
        radice = self.radice / "NORMATIVA"
        self.assertTrue((radice / A.LEGGIMI).is_file())
        cartella = radice / "05_Energia"
        nazionale = cartella / "2_Nazionale"
        md = nazionale / "2005-08-19_DLGS_192_Prestazione_energetica_degli_edifici.md"
        self.assertTrue(md.is_file(), sorted(p.name for p in nazionale.iterdir()))
        testo = md.read_text(encoding="utf-8")
        self.assertIn("# D.Lgs. 19 agosto 2005, n. 192", testo)
        self.assertIn("edifici a energia quasi zero", testo)
        self.assertIn("Normattiva: https://www.normattiva.it/uri-res/N2Ls?" + URN_192, testo)
        scheda = json.loads(md.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual((scheda["urn"], scheda["argomento"]), (URN_192, "Energia"))
        prassi = cartella / "4_Prassi"
        self.assertTrue(any(p.suffix == ".pdf" for p in prassi.iterdir()))  # originale della circolare
        with open(cartella / A.INDICE, encoding="utf-8-sig") as f:
            indice = list(csv.DictReader(f, delimiter=";"))
        uni = next(r for r in indice if r["estremi"].startswith("UNI/TS 11300-1"))
        self.assertEqual(uni["file"], "")  # norma tecnica: solo nell'indice
        legge = next(r for r in indice if r["estremi"] == "Legge 9 gennaio 1991, n. 10")
        self.assertEqual((legge["stato"], legge["file"]), ("abrogato", ""))  # nessun articolo vigente
        self.assertTrue((radice / "01_Ambiente" / "4_Prassi").is_dir())

        # notte dopo: niente di cambiato, niente riscritto
        dettagli = await self._giro(normattiva, datetime(2026, 12, 19, 4, 0))
        self.assertEqual(dettagli["archivio"]["scritti"], 0)
        self.assertGreater(dettagli["archivio"]["invariati"], 0)

        # il testo cambia su Normattiva: la versione di prima va nello storico
        rubrica, commi = normattiva.testi[(URN_192, "3")]
        normattiva.testi[(URN_192, "3")] = (rubrica, [*commi, "Comma aggiunto dalla modifica del 2026."])
        async with self.sessioni() as db:
            f = await db.scalar(select(M.SpecFonte).where(M.SpecFonte.urn == URN_192))
            f.dettagli = {**(f.dettagli or {}), "enumerati_il": None}  # si rilegge tutto
            await db.execute(M.SpecPassaggio.__table__.delete())
            f.impronta_testo = "cambiata"
            await db.commit()
        from common.models import NormaArticoloVersione

        async with self.sessioni() as db:
            await db.execute(NormaArticoloVersione.__table__.delete())
            await db.commit()
        dettagli = await self._giro(normattiva, datetime(2026, 12, 20, 4, 0))
        self.assertGreaterEqual(dettagli["archivio"]["storico"], 1)
        storico = nazionale / A.STORICO
        self.assertTrue((storico / "2005-08-19_DLGS_192_Prestazione_energetica_degli_edifici_fino_al_2026-12-20.md").is_file())
        self.assertIn("Comma aggiunto", md.read_text(encoding="utf-8"))

        # l'atto esce dagli elenchi: i suoi file vanno nello storico
        async with self.sessioni() as db:
            f = await db.scalar(select(M.SpecFonte).where(M.SpecFonte.estremi == "D.M. 7 ottobre 2026"))
            vecchi = list(f.dettagli["archivio"]["file"])
            f.valido_al = datetime(2026, 12, 20, 12, 0)
            await db.commit()
        async with self.sessioni() as db:
            esito = await A.Archivio(None, oggi=date(2026, 12, 21)).aggiorna(db, ENTE)
            await db.commit()
        self.assertGreaterEqual(esito["storico"], 1)
        cartella_dm = nazionale
        for nome in vecchi:
            self.assertFalse((cartella_dm / nome).exists(), nome)

        # il D.Lgs. 192/2005 viene abrogato (nessun articolo vigente): l'ultima versione va in _abrogate
        async with self.sessioni() as db:
            f = await db.scalar(select(M.SpecFonte).where(M.SpecFonte.urn == URN_192))
            await db.execute(M.SpecPassaggio.__table__.delete().where(M.SpecPassaggio.fonte_id == f.id,
                                                                       M.SpecPassaggio.riferimento != "scheda"))  # fmt: skip
            f.stato, f.impronta_testo = M.ABROGATO, "solo-scheda"
            await db.commit()
        async with self.sessioni() as db:
            await A.Archivio(None, oggi=date(2026, 12, 22)).aggiorna(db, ENTE)
            await db.commit()
        self.assertFalse(md.exists())
        self.assertTrue((nazionale / A.ABROGATE / md.name).is_file())
        with open(cartella / A.INDICE, encoding="utf-8-sig") as f:
            riga = next(r for r in csv.DictReader(f, delimiter=";") if r["urn"] == URN_192)
        self.assertEqual(riga["file"], f"05_Energia/2_Nazionale/{A.ABROGATE}/{md.name}")

    async def test_nessuna_transazione_durante_gli_scarichi(self):
        """Mentre si aspetta un sito, Normattiva o i vettori il database è libero (25/12/2026: restava occupato per ore)."""
        aperte: set[int] = set()
        attese: dict[str, int] = {}
        for evento in ("begin", "commit", "rollback"):
            event.listen(self.motore.sync_engine, evento,
                         lambda c, e=evento: aperte.add(id(c)) if e == "begin" else aperte.discard(id(c)))  # fmt: skip

        def controllata(nome, funzione):
            async def chiama(*a, **k):
                self.assertFalse(aperte, f"transazione aperta durante {nome}")
                attese[nome] = attese.get(nome, 0) + 1
                return await funzione(*a, **k)

            return chiama

        class Vettori:
            modello = "prova"

            async def vettori(self, testi):
                return [[1.0, 0.0] for _ in testi]

        class Normattiva(NormattivaFinta):
            pass

        nota = self.radice / "NORMATIVA" / "05_Energia" / "nota.md"
        nota.parent.mkdir(parents=True)
        nota.write_text("# Nota\n\nIl pozzetto va controllato ogni anno.", encoding="utf-8")
        normattiva, vettori = Normattiva(), Vettori()
        vettori.vettori = controllata("vettori", vettori.vettori)
        with (mock.patch.object(rete, "scarica", controllata("scarico", rete.scarica)),
              mock.patch.object(indicizza, "scarica_testo", controllata("normattiva", indicizza.scarica_testo)),
              mock.patch.object(giro.Giro, "_indicizzatore", lambda g, http: indicizza.Indicizzatore(
                  g.normattiva, http, vettori, oggi=g.oggi))):  # fmt: skip
            dettagli = await self._giro(normattiva, datetime(2026, 12, 18, 4, 0))
        self.assertEqual(set(attese), {"scarico", "normattiva", "vettori"})
        self.assertFalse(aperte)
        self.assertFalse([e for e in dettagli["errori"] if "transazione" in e], dettagli["errori"])
        self.assertEqual(dettagli["archivio"]["errori"], 0)
        self.assertGreater(dettagli["archivio"]["originali"], 0)
        self.assertEqual(dettagli["archivio"]["documenti_ente"]["letti"], 1)

    async def test_una_fonte_guasta_non_ferma_l_archivio(self):
        """Un errore del database su una fonte: le altre si archiviano lo stesso."""
        vera, volte = A.Archivio._fonte, []

        async def guasta(archivio, db, f, *a):
            volte.append(f.chiave)
            if len(volte) == 1:
                await db.execute(text("SELECT * FROM tabella_che_non_esiste"))
            return await vera(archivio, db, f, *a)

        with mock.patch.object(A.Archivio, "_fonte", guasta):
            dettagli = await self._giro(NormattivaFinta(), datetime(2026, 12, 18, 4, 0))
        self.assertEqual(dettagli["archivio"]["errori"], 1, dettagli["errori"])
        self.assertGreater(dettagli["archivio"]["scritti"], 1)

    async def test_senza_cartella_montata(self):
        with mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(self.radice / "non-montata")}):
            async with self.sessioni() as db:
                esito = await A.Archivio(None).aggiorna(db, ENTE)
        self.assertIn("saltato", esito)

    async def test_argomento_rinominato(self):
        (self.radice / "NORMATIVA" / "06_Sicurezza").mkdir(parents=True)
        async with self.sessioni() as db:
            a = await db.scalar(select(M.SpecArgomento).where(M.SpecArgomento.codice == "sicurezza"))
            a.nome = "Sicurezza sul lavoro"
            await db.commit()
            await A.Archivio(None).aggiorna(db, ENTE)
        self.assertTrue((self.radice / "NORMATIVA" / "06_Sicurezza_sul_lavoro").is_dir())
        self.assertFalse((self.radice / "NORMATIVA" / "06_Sicurezza").exists())


class DocumentiDellEnte(GiroEArchivio):
    """Documenti messi dall'utente nella cartella NORMATIVA dell'argomento: letti al giro, solo per il RAG."""

    async def _archivio(self, giorno: int) -> dict:
        from common.specialistica.indicizza import Indicizzatore

        async with self.sessioni() as db:
            esito = await A.Archivio(None, oggi=date(2026, 12, giorno), indicizzatore=Indicizzatore(NormattivaFinta(), None)
                                     ).aggiorna(db, ENTE)  # fmt: skip
            await db.commit()
        return esito

    async def _cartella(self) -> dict[str, M.SpecFonte]:
        async with self.sessioni() as db:
            q = select(M.SpecFonte).where(M.SpecFonte.origine == M.CARTELLA)
            return {f.dettagli["cartella"]["percorso"]: f for f in (await db.scalars(q)).all()}

    async def test_documenti_per_il_rag(self):
        energia = self.radice / "NORMATIVA" / "05_Energia"
        (energia / "Manuali").mkdir(parents=True)
        (energia / "Manuali" / "Guida caldaie.txt").write_text(
            "Le caldaie a condensazione richiedono la neutralizzazione della condensa acida prima dello scarico.",
            encoding="utf-8")  # fmt: skip
        (energia / "nota.md").write_text("# Nota\n\nIl pozzetto di neutralizzazione va controllato ogni anno.",
                                         encoding="utf-8")  # fmt: skip
        (energia / "immagine.png").write_bytes(b"\x89PNG")  # formato non letto
        (energia / "2_Nazionale" / A.STORICO).mkdir(parents=True)
        (energia / "2_Nazionale" / A.STORICO / "vecchio.txt").write_text("versione superata", encoding="utf-8")
        esito = await self._archivio(20)
        self.assertEqual(esito["documenti_ente"]["letti"], 2, esito)
        docs = await self._cartella()
        self.assertEqual(set(docs), {"05_Energia/Manuali/Guida caldaie.txt", "05_Energia/nota.md"})
        guida = docs["05_Energia/Manuali/Guida caldaie.txt"]
        self.assertEqual((guida.categoria, guida.confermata, guida.estremi), (M.DOCUMENTO, True, "Guida caldaie"))

        # non sono fonti ufficiali; con «Integra con il RAG» sì
        from common.specialistica import contesto, recupero

        recupero.svuota_cache()
        async with self.sessioni() as db:
            ufficiali = await recupero.cerca(db, ENTE, "energia", "neutralizzazione della condensa")
            self.assertFalse(any(t.fonte.origine == M.CARTELLA for t in ufficiali))
            rag = await contesto.passaggi_archivio(db, ENTE, "energia", "neutralizzazione della condensa")
        self.assertTrue(rag)
        self.assertEqual(rag[0]["file_name"], "archivio NORMATIVA: 05_Energia/Manuali/Guida caldaie.txt")
        self.assertIn("condensa acida", rag[0]["content"])

        # i file di AURA non si leggono come documenti; l'indice elenca i documenti dell'ente
        self.assertFalse(any("2_Nazionale" in k for k in docs))
        with open(energia / A.INDICE, encoding="utf-8-sig") as f:
            righe = [r for r in csv.DictReader(f, delimiter=";") if r["livello"] == "Documenti dell'ente"]
        self.assertEqual({r["file"] for r in righe}, set(docs))

        # notte dopo: invariati; poi un file cambia e uno sparisce
        esito = await self._archivio(21)
        self.assertEqual((esito["documenti_ente"]["letti"], esito["documenti_ente"]["invariati"]), (0, 2))
        (energia / "nota.md").write_text("# Nota\n\nTesto nuovo e più lungo della nota.", encoding="utf-8")
        os.utime(energia / "nota.md", (1_900_000_000, 1_900_000_000))
        (energia / "Manuali" / "Guida caldaie.txt").unlink()
        esito = await self._archivio(22)
        self.assertEqual((esito["documenti_ente"]["letti"], esito["documenti_ente"]["tolti"]), (1, 1))
        docs = await self._cartella()
        self.assertIsNotNone(docs["05_Energia/Manuali/Guida caldaie.txt"].valido_al)
        self.assertTrue((energia / "nota.md").is_file())  # AURA non tocca i file dell'utente


class BattitoDelGiro(GiroEArchivio):
    """Giro con il battito: un giro senza segni di vita si chiude e riparte una volta; all'arresto del
    worker torna in coda."""

    async def _in_corso(self, battito: datetime | None, dettagli: dict | None = None) -> str:
        async with self.sessioni() as db:
            g = M.SpecAggiornamento(ente_id=ENTE, origine=M.NOTTURNO, stato=M.IN_CORSO, inizio=datetime(2026, 12, 20, 1, 1),
                                    dettagli={**(dettagli or {}), **({"battito": battito.isoformat()} if battito else {})})  # fmt: skip
            db.add(g)
            await db.commit()
            return g.id

    async def _righe(self) -> list[M.SpecAggiornamento]:
        async with self.sessioni() as db:
            return list((await db.scalars(select(M.SpecAggiornamento).order_by(M.SpecAggiornamento.created_at))).all())

    async def test_senza_battito_si_chiude_e_riparte(self):
        adesso = datetime(2026, 12, 20, 2, 10)
        vivo = await self._in_corso(adesso - timedelta(minutes=2))
        self.assertEqual(await giro.chiudi_interrotti(self.sessioni, adesso), 0)  # battito recente: lavora
        async with self.sessioni() as db:
            await db.execute(M.SpecAggiornamento.__table__.delete())
            await db.commit()
        morto = await self._in_corso(adesso - timedelta(minutes=40))
        self.assertEqual(await giro.chiudi_interrotti(self.sessioni, adesso, in_corso_qui={morto}), 0)  # è di questo worker
        self.assertEqual(await giro.chiudi_interrotti(self.sessioni, adesso), 1)
        righe = {r.id: r for r in await self._righe()}
        self.assertEqual(righe.pop(morto).stato, M.ERRORE)
        (nuovo,) = righe.values()
        self.assertEqual((nuovo.stato, nuovo.richiesto_da, nuovo.dettagli),
                         (M.IN_CODA, "ripresa automatica", {"ripresa_di": morto}))  # fmt: skip
        self.assertTrue(vivo)

    async def test_ripresa_non_si_ripete(self):
        adesso = datetime(2026, 12, 20, 2, 10)
        await self._in_corso(None, {"ripresa_di": "un-altro"})  # senza battito: vale l'inizio (01:01)
        self.assertEqual(await giro.chiudi_interrotti(self.sessioni, adesso), 1)
        self.assertEqual([r.stato for r in await self._righe()], [M.ERRORE])

    async def test_battito_e_arresto_del_worker(self):
        import asyncio

        async def lento(ctx):
            await asyncio.sleep(30)
            return []

        async with self.sessioni() as db:
            a = await db.scalar(select(M.SpecArgomento).where(M.SpecArgomento.codice == "energia"))
            a.sorveglianza = [{"raccoglitore": "lento", "parole_chiave": []}]
            await db.commit()
        ids = await giro.dovuti(self.sessioni, 3, datetime(2026, 12, 20, 4, 0))
        self.assertTrue(await giro.prendi(self.sessioni, ids[0]))
        with mock.patch.object(giro, "BATTITO", timedelta(seconds=0.05)):
            g = giro.Giro(self.sessioni, NormattivaFinta(), Settings(_env_file=None, specialistica_archivio=False),
                          raccoglitori={"lento": lento}, oggi=date(2026, 12, 20))  # fmt: skip
            compito = asyncio.create_task(g.esegui(ids[0]))
            for _ in range(200):
                await asyncio.sleep(0.05)
                riga = (await self._righe())[0]
                if (riga.dettagli or {}).get("fase", "").startswith("novità"):
                    break
            self.assertEqual(riga.dettagli["fase"], "novità: raccoglitore lento")
            self.assertIn("battito", riga.dettagli)
            a = riga.dettagli["avanzamento"]  # 22/12/2026: contatore mostrato durante «Aggiorna ora»
            self.assertEqual((a["passo"], a["passi"], a["nome"], a["fatti"], a["totale"], a["dettaglio"]),
                             (3, 5, "Novità dai siti ufficiali", 0, 1, "lento"))  # fmt: skip
            compito.cancel()  # arresto del worker
            await asyncio.gather(compito, return_exceptions=True)
        riga = (await self._righe())[0]
        self.assertEqual((riga.stato, riga.inizio, riga.dettagli["ripreso"]), (M.IN_CODA, None, True))
        self.assertIn("interrotto durante: novità", riga.dettagli["fase"])


if __name__ == "__main__":
    unittest.main()
