"""Assistente specialistico: formato degli elenchi, importazione con i pacchetti (nuovo, aggiornato,
fonte tolta, fonte manuale preservata), indicizzazione con Normattiva finta, recupero, ricerca web con
httpx finto e pseudonimizzazione, server di distribuzione, giro notturno con raccoglitori finti,
lettura delle pagine dei raccoglitori. Su SQLite in memoria, senza rete.
    python -m pytest common/tests/test_specialistica.py
"""

from __future__ import annotations

import hashlib
import io
import json
import unittest
import zipfile
from datetime import date, datetime

import httpx
import yaml
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from common import riservatezza
from common.models import Base, Ente, NormaArticoloVersione
from common.pacchetti import PacchettoNonValido, analizza, da_zip, importa, in_zip, leggi_pacchetto
from common.riservatezza.modelli import UscitaRegistrata
from common.riservatezza.uscite import reimposta_configurazione
from common.specialistica import formato, giro, recupero, server
from common.specialistica import modelli as M
from common.specialistica import raccoglitori as R
from common.specialistica import ricerca_web as W
from common.specialistica import testo as T
from common.specialistica.indicizza import Indicizzatore
from common.specialistica.raccoglitori import corte_conti, gse_regole_tecniche, mit_pareri
from common.tests.specialistica_finti import (
    ARGOMENTI,
    URN_192,
    NormattivaFinta,
    elenco_energia,
    file_pacchetto,
)

ENTE = "ente-di-prova"


class Formato(unittest.TestCase):
    def test_lettura(self):
        ps = formato.leggi(file_pacchetto())
        self.assertEqual(ps.versione, "2026.12.1")
        self.assertEqual([a.codice for a in ps.argomenti],
                         ["ambiente", "edilizia", "lavori_pubblici", "antincendio", "energia", "sicurezza", "impianti"])  # fmt: skip
        e = ps.elenchi["energia"]
        self.assertEqual(len(e.norme), 3)
        self.assertEqual(e.norme[0].urn, URN_192)
        self.assertEqual(e.documenti[0].data, "2025-12")
        self.assertEqual(ps.elenchi["ambiente"].norme, [])  # argomento senza file: elenco vuoto
        self.assertTrue(any("ambiente.yaml mancante" in a for a in ps.avvisi))
        self.assertIsNone(formato.leggi({"pacchetto.yaml": "nome: x"}))

    def test_errori(self):
        casi = {
            "chiave ripetuta": elenco_energia(documenti=[elenco_energia()["documenti"][0]] * 2),
            "URN non valida": elenco_energia(norme=[{**elenco_energia()["norme"][0], "urn": "urn:sbagliata"}]),
            "documento senza url": elenco_energia(documenti=[{**elenco_energia()["documenti"][0], "url": None}]),
            "tipo non previsto": elenco_energia(norme=[{**elenco_energia()["norme"][0], "tipo": "decreto_regio"}]),
            "argomento diverso": elenco_energia(argomento="ambiente"),
        }
        for nome, elenco in casi.items():
            with self.subTest(nome), self.assertRaises(formato.SpecialisticaNonValida):
                formato.leggi(file_pacchetto({"energia": elenco}))
        with self.assertRaises(formato.SpecialisticaNonValida):  # argomento non in argomenti.yaml
            formato.leggi(file_pacchetto({"urbanistica": {**elenco_energia(), "argomento": "urbanistica"}}))
        with self.assertRaises(formato.SpecialisticaNonValida):
            formato.leggi({"specialistica/energia.yaml": "argomento: energia"})

    def test_avvisi(self):
        norma = {**elenco_energia()["norme"][0], "urn": None, "nota_interna": "x"}
        ps = formato.leggi(file_pacchetto({"energia": elenco_energia(norme=[norma])}))
        self.assertTrue(any("non ha l'URN" in a for a in ps.avvisi))
        self.assertTrue(any("nota_interna" in a for a in ps.avvisi))

    def test_pacchetto_di_tipo_specialistica(self):
        p = leggi_pacchetto(da_zip(in_zip(file_pacchetto())))
        self.assertEqual(p.manifesto.tipo, "specialistica")
        self.assertIsNotNone(p.specialistica)
        con_modello = {**file_pacchetto(), "checklist/x.json": "{}"}
        with self.assertRaises(PacchettoNonValido):
            leggi_pacchetto(con_modello)

    def test_passaggi(self):
        p = T.passaggi_articolo("3", {"rubrica": "Ambito", "commi": [{"numero": "1", "testo": "Primo."},
                                                                     {"numero": "2", "testo": "Secondo."}]})  # fmt: skip
        self.assertEqual([x.riferimento for x in p], ["art. 3, comma 1", "art. 3, comma 2"])
        self.assertTrue(p[0].testo.startswith("(Ambito)"))
        lungo = T.passaggi_articolo("4", {"commi": [{"numero": "1", "testo": "Frase lunga. " * 400}]})
        self.assertGreater(len(lungo), 1)
        self.assertTrue(all(len(x.testo) <= T.MAX_PASSAGGIO for x in lungo))
        testo = T.passaggi_testo("Art. 1\nOggetto del regolamento.\n\nArt. 2\nDefinizioni varie.")
        self.assertEqual([x.riferimento for x in testo], ["art. 1", "art. 2"])
        self.assertIn("Contenuto", T.da_html("<html><body><nav>menu</nav><p>Contenuto</p></body></html>"))


class SuDatabase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore = create_async_engine("sqlite+aiosqlite://")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.sessioni = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.sessioni() as db:
            db.add(Ente(id=ENTE, codice="prova", nome="Ente di prova", moduli_json=[], dati_json={}))
            await db.commit()
        recupero.svuota_cache()

    async def asyncTearDown(self):
        await self.motore.dispose()
        reimposta_configurazione()

    async def _importa(self, file: dict[str, str], decisioni=None):
        async with self.sessioni() as db:
            p = leggi_pacchetto(file)
            voci = await analizza(db, ENTE, p)
            r = await importa(db, ENTE, p, decisioni)
            await db.commit()
            return voci, r

    async def _fonti(self, codice="energia", tutte=False) -> dict[str, M.SpecFonte]:
        async with self.sessioni() as db:
            a = await db.scalar(select(M.SpecArgomento).where(M.SpecArgomento.codice == codice))
            q = select(M.SpecFonte).where(M.SpecFonte.argomento_id == a.id)
            if not tutte:
                q = q.where(M.SpecFonte.valido_al.is_(None))
            return {f.chiave: f for f in (await db.scalars(q)).all()}

    async def _indicizza(self, normattiva=None, http=None, oggi=date(2026, 12, 10)):
        async with self.sessioni() as db:
            ind = Indicizzatore(normattiva or NormattivaFinta(), http, oggi=oggi)
            esiti = {}
            for f in (await db.scalars(select(M.SpecFonte).where(M.SpecFonte.valido_al.is_(None)))).all():
                esiti[f.chiave] = await ind.indicizza(db, f)
            await db.commit()
            return esiti

    # --- importazione ---------------------------------------------------------------------------

    async def test_importazione_nuova_e_aggiornata(self):
        voci, r = await self._importa(file_pacchetto())
        argomenti = [v for v in voci if v.tipo == "argomento"]
        self.assertEqual(len(argomenti), 7)
        self.assertTrue(all(v.stato == "NUOVO" for v in argomenti))
        energia = next(v for v in argomenti if v.codice == "energia")
        self.assertIn("4 fonti nuove", energia.nota)
        self.assertIn("argomento:energia", r.applicati)
        fonti = await self._fonti()
        self.assertEqual(set(fonti), {"dlgs-2005-192", "legge-1991-10", "uni-ts-11300-1", "gse-regole-ct3"})
        self.assertEqual(fonti["dlgs-2005-192"].urn_atto, URN_192)
        self.assertEqual(fonti["gse-regole-ct3"].categoria, M.DOCUMENTO)
        async with self.sessioni() as db:
            imp = await M.impostazioni(db, ENTE)
            self.assertEqual(imp.versione_installata, "2026.12.1")
            a = await db.scalar(select(M.SpecArgomento).where(M.SpecArgomento.codice == "energia"))
            self.assertEqual(a.sorveglianza, [{"raccoglitore": "gse_regole_tecniche", "parole_chiave": ["conto termico"]}])

        # stesso pacchetto: invariato
        voci, _ = await self._importa(file_pacchetto())
        self.assertEqual({v.stato for v in voci if v.tipo == "argomento"}, {"INVARIATO"})

        # aggiornato: titolo cambiato, norma tecnica tolta
        await self._indicizza()
        nuovo = elenco_energia(versione="2026.12.2")
        nuovo["norme"][0]["titolo"] = "Titolo aggiornato"
        nuovo["norme"] = nuovo["norme"][:2]
        voci, r = await self._importa(file_pacchetto({"energia": nuovo}, versione="2026.12.2"))
        energia = next(v for v in voci if v.codice == "energia")
        self.assertEqual(energia.stato, "AGGIORNABILE")
        self.assertIn("1 modificate", energia.nota)
        self.assertIn("1 tolte", energia.nota)
        fonti = await self._fonti()
        self.assertEqual(fonti["dlgs-2005-192"].titolo, "Titolo aggiornato")
        self.assertIsNotNone(fonti["dlgs-2005-192"].impronta_testo)  # URN uguale: l'indice resta
        tutte = await self._fonti(tutte=True)
        self.assertIsNotNone(tutte["uni-ts-11300-1"].valido_al)  # tolta: cancellazione logica
        self.assertNotIn("uni-ts-11300-1", fonti)

        # torna nel pacchetto: di nuovo valida
        await self._importa(file_pacchetto({"energia": elenco_energia(versione="2026.12.3")}, versione="2026.12.3"))
        self.assertIn("uni-ts-11300-1", await self._fonti())

    async def test_fonte_manuale_preservata(self):
        await self._importa(file_pacchetto())
        async with self.sessioni() as db:
            a = await db.scalar(select(M.SpecArgomento).where(M.SpecArgomento.codice == "energia"))
            db.add(M.SpecFonte(ente_id=ENTE, argomento_id=a.id, categoria=M.DOCUMENTO, chiave="mia-circolare",
                               tipo="prassi", estremi="Circolare interna 1/2026", origine=M.MANUALE))  # fmt: skip
            gse = await db.scalar(select(M.SpecFonte).where(M.SpecFonte.chiave == "gse-regole-ct3"))
            gse.origine, gse.titolo = M.MANUALE, "Modificato dall'amministratore"
            await db.commit()
        nuovo = elenco_energia(versione="2026.12.2")
        nuovo["documenti"][0]["titolo"] = "Titolo del pacchetto"
        voci, r = await self._importa(file_pacchetto({"energia": nuovo}, versione="2026.12.2"))
        energia = next(v for v in voci if v.codice == "energia")
        self.assertIn("aggiunte a mano, che restano", energia.nota)
        fonti = await self._fonti()
        self.assertIn("mia-circolare", fonti)
        self.assertEqual(fonti["gse-regole-ct3"].titolo, "Modificato dall'amministratore")
        self.assertTrue(any("gse-regole-ct3" in a for a in r.avvisi))

    async def test_soli_elenchi_senza_avvisi_sulle_checklist(self):
        """Un pacchetto di soli elenchi non ripete le checklist mancanti dei modelli già presenti (22/12/2026)."""
        from unittest.mock import AsyncMock, patch

        with patch("common.pacchetti.controlla_coerenza", AsyncMock(return_value=["modello X: manca la checklist"])) as c:
            _, r = await self._importa(file_pacchetto())
        c.assert_not_awaited()
        self.assertEqual(r.avvisi, [])

    async def test_argomento_tolto_e_mantieni(self):
        await self._importa(file_pacchetto())
        ridotti = {**ARGOMENTI, "argomenti": [a for a in ARGOMENTI["argomenti"] if a["codice"] != "impianti"]}
        voci, r = await self._importa(file_pacchetto(argomenti=ridotti), {"argomento:energia": "mantieni"})
        impianti = next(v for v in voci if v.codice == "impianti")
        self.assertEqual(impianti.stato, "RIMOSSO")
        self.assertIn("argomento:energia", r.mantenuti)
        _, r = await self._importa(file_pacchetto(argomenti=ridotti), {"argomento:impianti": "disattiva"})
        async with self.sessioni() as db:
            a = await db.scalar(select(M.SpecArgomento).where(M.SpecArgomento.codice == "impianti"))
            self.assertFalse(a.attivo)

    # --- indicizzazione e recupero ---------------------------------------------------------------

    async def test_indicizzazione_e_recupero(self):
        await self._importa(file_pacchetto())
        normattiva = NormattivaFinta()
        esiti = await self._indicizza(normattiva)
        self.assertEqual(esiti["dlgs-2005-192"].stato, "aggiornata")
        self.assertEqual(esiti["gse-regole-ct3"].stato, "errore")  # nessun client per scaricare
        fonti = await self._fonti()
        self.assertEqual(fonti["dlgs-2005-192"].dettagli["articoli"], ["1", "2", "2-bis", "3"])
        self.assertEqual(fonti["legge-1991-10"].stato, M.ABROGATO)
        self.assertEqual(fonti["legge-1991-10"].dettagli["normattiva"], "abrogato")
        async with self.sessioni() as db:
            rif = (await db.scalars(select(M.SpecPassaggio.riferimento).where(
                M.SpecPassaggio.fonte_id == fonti["dlgs-2005-192"].id).order_by(M.SpecPassaggio.ordine))).all()  # fmt: skip
            self.assertEqual(rif, ["scheda", "art. 1, comma 1", "art. 1, comma 2", "art. 2", "art. 2-bis", "art. 3"])
            n = await db.scalar(select(func.count()).select_from(NormaArticoloVersione).where(
                NormaArticoloVersione.urn_atto == URN_192))  # fmt: skip
            self.assertEqual(n, 4)  # articoli nella libreria normativa (normattiva-sync li aggiorna)
            # norma tecnica: solo la scheda
            n_uni = await db.scalar(select(func.count()).select_from(M.SpecPassaggio).where(
                M.SpecPassaggio.fonte_id == fonti["uni-ts-11300-1"].id))  # fmt: skip
            self.assertEqual(n_uni, 1)

        # seconda notte: articoli dalla libreria, nessuna chiamata, indice invariato
        prima = len(normattiva.chiamate)
        esiti = await self._indicizza(normattiva)
        self.assertEqual(esiti["dlgs-2005-192"].stato, "invariata")
        chiamate_192 = [c for c in normattiva.chiamate[prima:] if c.startswith(URN_192)]
        self.assertEqual(chiamate_192, [])

        async with self.sessioni() as db:
            trovati = await recupero.cerca(db, ENTE, "energia", "edifici a energia quasi zero di nuova costruzione")
            self.assertEqual(trovati[0].riferimento, "art. 2-bis")
            self.assertEqual(trovati[0].fonte.chiave, "dlgs-2005-192")
            self.assertLessEqual(sum(1 for t in trovati if t.fonte.chiave == "dlgs-2005-192"), recupero.MAX_PER_FONTE)
            # solo vigenti: la legge abrogata non c'è
            trovati = await recupero.cerca(db, ENTE, "energia", "risparmio energetico norme")
            self.assertNotIn("legge-1991-10", {t.fonte.chiave for t in trovati})
            trovati = await recupero.cerca(db, ENTE, "energia", "risparmio energetico norme", solo_vigenti=False)
            self.assertIn("legge-1991-10", {t.fonte.chiave for t in trovati})
            # etichette
            trovati = await recupero.cerca(db, ENTE, "energia", "conto termico regole", etichette=["conto_termico"])
            self.assertEqual({t.fonte.chiave for t in trovati}, {"gse-regole-ct3"})
            # argomento senza fonti / inesistente
            self.assertEqual(await recupero.cerca(db, ENTE, "ambiente", "rifiuti"), [])
            self.assertEqual(await recupero.cerca(db, ENTE, "urbanistica", "piano"), [])

    async def test_documento_da_indirizzo(self):
        await self._importa(file_pacchetto())

        def risposta(r: httpx.Request) -> httpx.Response:
            return httpx.Response(200, headers={"Content-Type": "text/html"},
                                  html="<html><body><p>Il Conto Termico incentiva le pompe di calore.</p></body></html>")  # fmt: skip

        from common import rete

        originale = rete.verifica_url
        rete.verifica_url = lambda url: url  # niente DNS nei test
        try:
            async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as http:
                esiti = await self._indicizza(http=http)
        finally:
            rete.verifica_url = originale
        self.assertEqual(esiti["gse-regole-ct3"].stato, "aggiornata")
        async with self.sessioni() as db:
            trovati = await recupero.cerca(db, ENTE, "energia", "pompe di calore")
            self.assertEqual(trovati[0].fonte.chiave, "gse-regole-ct3")
            self.assertEqual(trovati[0].riferimento, "paragrafo 1")

    async def test_novita_non_confermata_esclusa(self):
        await self._importa(file_pacchetto())
        async with self.sessioni() as db:
            a = await db.scalar(select(M.SpecArgomento).where(M.SpecArgomento.codice == "energia"))
            f = M.SpecFonte(ente_id=ENTE, argomento_id=a.id, categoria=M.DOCUMENTO, chiave="nott-x", tipo="parere_mit",
                            estremi="Parere MIT n. 9999", titolo="Caldaie a condensazione", origine=M.NOTTURNO,
                            confermata=False, stato=M.DA_VERIFICARE)  # fmt: skip
            db.add(f)
            await db.commit()
        await self._indicizza()
        async with self.sessioni() as db:
            self.assertEqual(await recupero.cerca(db, ENTE, "energia", "caldaie condensazione"), [])
            f = await db.scalar(select(M.SpecFonte).where(M.SpecFonte.chiave == "nott-x"))
            f.confermata, f.stato = True, M.VIGENTE
            await db.commit()
            trovati = await recupero.cerca(db, ENTE, "energia", "caldaie condensazione")
            self.assertEqual(trovati[0].fonte.chiave, "nott-x")

    # --- ricerca web --------------------------------------------------------------------------------

    async def test_ricerca_web_pseudonimizzata_e_registrata(self):
        riservatezza.configura(self.sessioni)
        ricevute: list[httpx.Request] = []

        def brave(r: httpx.Request) -> httpx.Response:
            ricevute.append(r)
            return httpx.Response(200, json={"web": {"results": [
                {"title": "Blog", "url": "https://blog.example.com/x", "description": "Opinioni"},
                {"title": "Normattiva", "url": "https://www.normattiva.it/uri-res/N2Ls?x", "description": "Testo vigente"},
            ]}})  # fmt: skip

        c = W.Configurazione(provider="brave", chiave="k", domini=["normattiva.it"], max_risultati=5)
        domanda = "Il sig. Mario Rossi, codice fiscale RSSMRA80A01H501U, chiede del Conto Termico"
        async with httpx.AsyncClient(transport=httpx.MockTransport(brave)) as http:
            esito = await W.cerca(http, c, domanda, ente_id=ENTE, utente="tecnico")
        self.assertNotIn("RSSMRA80A01H501U", esito.domanda_inviata)
        self.assertNotIn("Mario Rossi", esito.domanda_inviata)
        self.assertIn("[CODICE_FISCALE_01]", esito.domanda_inviata)
        q = ricevute[0].url.params["q"]
        self.assertNotIn("RSSMRA80A01H501U", q)
        self.assertEqual(ricevute[0].headers["X-Subscription-Token"], "k")
        self.assertEqual(esito.risultati[0].url, "https://www.normattiva.it/uri-res/N2Ls?x")  # dominio preferito in cima
        async with self.sessioni() as db:
            righe = (await db.scalars(select(UscitaRegistrata))).all()
            self.assertEqual(len(righe), 1)
            self.assertIn("Ricerca web brave", righe[0].destinazione)
            self.assertEqual(righe[0].esito, "consenti")

    async def test_ricerca_web_tavily_e_anthropic(self):
        def tavily(r: httpx.Request) -> httpx.Response:
            corpo = json.loads(r.content)
            if corpo.get("include_domains"):
                return httpx.Response(200, json={"results": [{"title": "GSE", "url": "https://www.gse.it/a", "content": "CT"}]})
            return httpx.Response(200, json={"results": [{"title": "Altro", "url": "https://altro.it/b", "content": "x"}]})

        c = W.Configurazione(provider="tavily", chiave="k", domini=["gse.it"], max_risultati=3)
        async with httpx.AsyncClient(transport=httpx.MockTransport(tavily)) as http:
            esito = await W.cerca(http, c, "conto termico")
        self.assertEqual([r.url for r in esito.risultati], ["https://www.gse.it/a", "https://altro.it/b"])

        def anthropic(r: httpx.Request) -> httpx.Response:
            corpo = json.loads(r.content)
            self.assertEqual(corpo["tools"][0]["type"], "web_search_20250305")
            return httpx.Response(200, json={"content": [
                {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "x"}},
                {"type": "web_search_tool_result", "tool_use_id": "s1", "content": [
                    {"type": "web_search_result", "url": "https://www.mase.gov.it/p", "title": "MASE", "encrypted_content": "e"}]},
                {"type": "text", "text": "Risposta", "citations": [
                    {"type": "web_search_result_location", "url": "https://www.mase.gov.it/p", "title": "MASE",
                     "cited_text": "Il decreto CER"}]},
            ]})  # fmt: skip

        c = W.Configurazione(provider="anthropic", chiave="k", llm_provider="anthropic")
        async with httpx.AsyncClient(transport=httpx.MockTransport(anthropic)) as http:
            esito = await W.cerca(http, c, "comunità energetiche")
        self.assertEqual(esito.risultati[0].estratto, "Il decreto CER")
        self.assertFalse(W.Configurazione(provider="anthropic", chiave="k", llm_provider="ollama").disponibile)

        def errore(r):
            return httpx.Response(401)

        async with httpx.AsyncClient(transport=httpx.MockTransport(errore)) as http:
            with self.assertRaises(W.RicercaWebErrore):
                await W.cerca(http, W.Configurazione(provider="brave", chiave="k"), "x")

    async def test_ricerca_web_searxng(self):
        """SearXNG sul server dell'ente: GET <indirizzo>/search in json, domini preferiti prima (site:),
        domanda pseudonimizzata e registrata come uscita esterna, nessuna chiave obbligatoria."""
        riservatezza.configura(self.sessioni)
        ricevute: list[httpx.Request] = []

        def searxng(r: httpx.Request) -> httpx.Response:
            ricevute.append(r)
            self.assertEqual((r.url.scheme, r.url.host, r.url.port, r.url.path), ("http", "searxng", 8080, "/search"))
            if "site:" in r.url.params["q"]:
                return httpx.Response(200, json={"query": "x", "results": [
                    {"title": "Conto Termico", "url": "https://www.gse.it/ct", "content": "Regole  applicative"}]})  # fmt: skip
            return httpx.Response(200, json={"results": [
                {"title": "Blog", "url": "https://blog.example.com/x", "content": "Opinioni"},
                {"title": "Doppio", "url": "https://www.gse.it/ct", "content": "di nuovo"},
                {"url": "https://altro.example.org/senza-titolo"},
                {"title": "Senza url"},
            ]})  # fmt: skip

        c = W.Configurazione(provider="searxng", indirizzo="http://searxng:8080/", domini=["gse.it"], max_risultati=3)
        self.assertTrue(c.disponibile)
        self.assertEqual(c.endpoint, "http://searxng:8080/search")
        domanda = "Il sig. Mario Rossi, codice fiscale RSSMRA80A01H501U, chiede del Conto Termico"
        async with httpx.AsyncClient(transport=httpx.MockTransport(searxng)) as http:
            esito = await W.cerca(http, c, domanda, ente_id=ENTE, utente="tecnico")
        self.assertEqual(len(ricevute), 2)  # prima i domini preferiti, poi ovunque
        primo = ricevute[0].url.params
        self.assertEqual((primo["format"], primo["language"], primo["safesearch"], primo["categories"]),
                         ("json", "it", "0", "general"))  # fmt: skip
        self.assertIn("site:gse.it", primo["q"])
        for r in ricevute:
            self.assertNotIn("RSSMRA80A01H501U", r.url.params["q"])
            self.assertNotIn("Mario Rossi", r.url.params["q"])
            self.assertNotIn("Authorization", r.headers)  # nessuna chiave
        self.assertEqual([r.url for r in esito.risultati],
                         ["https://www.gse.it/ct", "https://blog.example.com/x", "https://altro.example.org/senza-titolo"])  # fmt: skip
        self.assertEqual(esito.risultati[0].estratto, "Regole applicative")
        self.assertEqual(esito.risultati[2].titolo, "https://altro.example.org/senza-titolo")
        async with self.sessioni() as db:
            righe = (await db.scalars(select(UscitaRegistrata))).all()
            self.assertEqual(len(righe), 1)
            self.assertIn("Ricerca web searxng", righe[0].destinazione)

        # senza domini preferiti: una sola richiesta; chiave facoltativa nell'intestazione Authorization
        ricevute.clear()
        c = W.Configurazione(provider="searxng", indirizzo="http://searxng:8080", chiave_searxng="segreta", max_risultati=1)
        async with httpx.AsyncClient(transport=httpx.MockTransport(searxng)) as http:
            esito = await W.cerca(http, c, "conto termico")
        self.assertEqual(len(ricevute), 1)
        self.assertEqual(ricevute[0].headers["Authorization"], "Bearer segreta")
        self.assertEqual(len(esito.risultati), 1)

    async def test_ricerca_web_searxng_errori_e_disponibilita(self):
        # disponibile solo con un indirizzo valido; la chiave di Brave non basta
        self.assertFalse(W.Configurazione(provider="searxng").disponibile)
        self.assertFalse(W.Configurazione(provider="searxng", chiave="k").disponibile)
        for cattivo in ("searxng:8080", "ftp://searxng", "http://u:p@searxng:8080", "http://searxng:8080/?q=x"):
            self.assertFalse(W.Configurazione(provider="searxng", indirizzo=cattivo).disponibile, cattivo)
        with self.assertRaises(W.RicercaWebErrore):
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as http:
                await W.cerca(http, W.Configurazione(provider="searxng"), "x")
        c = W.Configurazione(provider="searxng", indirizzo="http://searxng:8080", timeout=2)

        async def prova(gestore) -> str:
            async with httpx.AsyncClient(transport=httpx.MockTransport(gestore)) as http:
                with self.assertRaises(W.RicercaWebErrore) as e:
                    await W.cerca(http, c, "conto termico")
            return str(e.exception)

        self.assertIn("HTTP 403", await prova(lambda r: httpx.Response(403)))  # format json non abilitato
        self.assertIn("HTTP 429", await prova(lambda r: httpx.Response(429)))  # limiter
        self.assertIn("HTTP 500", await prova(lambda r: httpx.Response(500)))
        self.assertIn("reindirizzamento", await prova(lambda r: httpx.Response(302, headers={"Location": "http://10.0.0.1/"})))
        self.assertIn("non leggibile", await prova(lambda r: httpx.Response(200, text="<html>pagina</html>")))

        def lento(r):
            raise httpx.ReadTimeout("lento", request=r)

        def spento(r):
            raise httpx.ConnectError("rifiutata", request=r)

        self.assertIn("entro 2 s", await prova(lento))
        self.assertIn("non raggiungibile", await prova(spento))

    def test_ricerca_web_configurazione_searxng(self):
        from types import SimpleNamespace

        from common import cifratura

        chiave_cif = "x" * 32
        imp = M.SpecImpostazioni(ente_id=ENTE, ricerca_provider="searxng", ricerca_max_risultati=4,
                                 ricerca_indirizzo="http://searxng:8080",
                                 ricerca_searxng_chiave_cifrata=cifratura.cifra("segreta", chiave_cif))  # fmt: skip
        settings = SimpleNamespace(chiave_cifratura=chiave_cif, llm_provider="ollama", llm_model=None, llm_base_url=None,
                                   llm_api_key=None, specialistica_ricerca_web_timeout=7)  # fmt: skip
        conf = W.configurazione(imp, settings)
        self.assertEqual((conf.provider, conf.indirizzo, conf.chiave_searxng, conf.chiave, conf.timeout),
                         ("searxng", "http://searxng:8080", "segreta", None, 7.0))  # fmt: skip
        self.assertTrue(conf.disponibile)
        self.assertIn("searxng", W.PROVIDER)

    # --- server di distribuzione -------------------------------------------------------------------

    async def test_server(self):
        zip_ = in_zip(file_pacchetto(versione="2026.12.2"))
        sha = hashlib.sha256(zip_).hexdigest()

        def srv(r: httpx.Request) -> httpx.Response:
            if r.url.path.endswith("indice.json"):
                return httpx.Response(200, json={"versione": "2026.12.10", "zip": "elenchi.zip", "sha256": sha, "note": "x"})
            return httpx.Response(200, content=zip_)

        self.assertTrue(server.piu_recente("2026.12.10", "2026.12.9"))
        self.assertFalse(server.piu_recente("2026.12.1", "2026.12.1"))
        imp = M.SpecImpostazioni(ente_id=ENTE, server_url="https://elenchi.example.it/aura", versione_installata="2026.12.9")
        async with httpx.AsyncClient(transport=httpx.MockTransport(srv)) as http:
            stato = await server.controlla(http, imp)
            self.assertTrue(stato["aggiornamento_disponibile"])
            self.assertEqual(imp.server_zip, "https://elenchi.example.it/aura/elenchi.zip")
            self.assertEqual(await server.scarica_zip(http, imp), zip_)
            imp.server_sha256 = "0" * 64
            with self.assertRaises(server.ServerErrore):
                await server.scarica_zip(http, imp)

        def rotto(r):
            return httpx.Response(200, json={"senza": "versione"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(rotto)) as http:
            stato = await server.controlla(http, imp)
        self.assertIn("non valido", stato["errore"])

    # --- giro notturno ------------------------------------------------------------------------------

    async def test_giro_con_raccoglitori(self):
        await self._importa(file_pacchetto())

        async def gse(ctx: R.Contesto):
            self.assertEqual(ctx.parole_chiave, ["conto termico"])
            ctx.stato["visto"] = True
            return [R.Novita("gse_regole_tecniche", "regola_tecnica_gse", "GSE – Nuove regole del conto termico",
                             "https://www.gse.it/nuove.pdf", "Conto termico: nuove regole", None, ["conto termico"])]  # fmt: skip

        async def rotto(ctx):
            raise ValueError("il sito non risponde")

        async with self.sessioni() as db:
            a = await db.scalar(select(M.SpecArgomento).where(M.SpecArgomento.codice == "energia"))
            a.sorveglianza = [*a.sorveglianza, {"raccoglitore": "mit_pareri", "parole_chiave": ["energia"]}]
            await db.commit()
        ids = await giro.dovuti(self.sessioni, 3, datetime(2026, 12, 10, 4, 0))
        self.assertEqual(len(ids), 1)
        self.assertEqual(await giro.dovuti(self.sessioni, 3, datetime(2026, 12, 10, 5, 0)), ids)  # già in coda
        self.assertTrue(await giro.prendi(self.sessioni, ids[0]))
        from common.config import Settings

        g = giro.Giro(self.sessioni, NormattivaFinta(), Settings(_env_file=None),
                      raccoglitori={"gse_regole_tecniche": gse, "mit_pareri": rotto}, oggi=date(2026, 12, 10))  # fmt: skip
        esito = await g.esegui(ids[0])
        self.assertEqual(esito, "PARZIALE")
        async with self.sessioni() as db:
            riga = await db.get(M.SpecAggiornamento, ids[0])
            self.assertEqual(riga.stato, M.COMPLETATO)
            self.assertEqual(riga.dettagli["raccoglitori"]["gse_regole_tecniche"]["novita"], 1)
            self.assertEqual(riga.dettagli["raccoglitori"]["mit_pareri"]["esito"], "ERRORE")
            self.assertGreaterEqual(riga.dettagli["argomenti"]["energia"]["aggiornate"], 1)
            nuova = await db.scalar(select(M.SpecFonte).where(M.SpecFonte.url == "https://www.gse.it/nuove.pdf"))
            self.assertEqual((nuova.origine, nuova.confermata, nuova.stato), (M.NOTTURNO, False, M.DA_VERIFICARE))
            imp = await M.impostazioni(db, ENTE)
            self.assertEqual(imp.raccoglitori["gse_regole_tecniche"], {"visto": True})
        # notte successiva dello stesso giorno: nessun nuovo giro notturno
        self.assertEqual(await giro.dovuti(self.sessioni, 3, datetime(2026, 12, 10, 23, 0)), [])
        self.assertEqual(len(await giro.dovuti(self.sessioni, 3, datetime(2026, 12, 11, 3, 1))), 1)


class Raccoglitori(unittest.IsolatedAsyncioTestCase):
    def test_pagine(self):
        html = ('<input type="hidden" id="dnn_ctr2497_View_HF_Settings" value="SET" />'
                '<input type="hidden" id="dnn_ctr2497_View_HF_IdModulo" value="MOD" />'
                '<select id="selArea"><option value="">annulla</option>'
                '<option value="da8efe60-c4b3-4487-a732-05e5ede4dbec" label="Sentenze">Sentenze</option></select>')  # fmt: skip
        self.assertEqual(corte_conti.leggi_pagina(html),
                         ("SET", "MOD", ("AreaTematica", "da8efe60-c4b3-4487-a732-05e5ede4dbec")))  # fmt: skip
        self.assertEqual(corte_conti._elementi({"Data": {"Items": [{"Titolo": "Sent. 1", "Id": "x"}]}}),
                         [{"Titolo": "Sent. 1", "Id": "x"}])  # fmt: skip
        link = gse_regole_tecniche.collegamenti(
            '<a href="/documenti_site/Documenti%20GSE/CT/Regole.pdf">Regole applicative</a><a href="/news">News</a>',
            "https://www.gse.it/servizi-per-te/x")  # fmt: skip
        self.assertEqual(link, [("https://www.gse.it/documenti_site/Documenti%20GSE/CT/Regole.pdf", "Regole applicative")])
        self.assertEqual(mit_pareri.numero_da_url(
            "https://www.serviziocontrattipubblici.com/Supportogiuridico/Home/QuestionDetail/3320"), 3320)  # fmt: skip
        self.assertEqual(R.prima_data("Parere del 3 aprile 2025, n. 3320"), "2025-04-03")
        self.assertEqual(R.prima_data("data 03/04/2025"), "2025-04-03")

    async def test_mit_pareri(self):
        pagine = {
            3321: "<h1>Quesito 3321</h1><p>" + "Incentivi tecnici e conto termico negli appalti. " * 10 + "parere 3321 del 05/01/2026</p>",
            3322: "<h1>Quesito 3322</h1><p>" + "Garanzia provvisoria negli affidamenti. " * 10 + "3322</p>",
        }

        async def scarica_finta(ctx, url):
            from common.rete import Scaricato

            n = int(url.rsplit("/", 1)[1])
            if n not in pagine:
                return Scaricato(url, 404, "text/html", b"")
            return Scaricato(url, 200, "text/html", pagine[n].encode())

        originale = mit_pareri.scarica
        mit_pareri.scarica = scarica_finta
        try:
            ctx = R.Contesto(None, ["conto termico"], {}, {f"{mit_pareri.BASE}3320"})
            novita = await mit_pareri.raccogli(ctx)
            self.assertEqual([n.url for n in novita], [f"{mit_pareri.BASE}3321"])
            self.assertEqual(novita[0].data, "2026-01-05")
            self.assertEqual(ctx.stato["ultimo"], 3322)
            with self.assertRaises(R.RaccoglitoreSaltato):
                await mit_pareri.raccogli(R.Contesto(None, ["x"], {}, set()))
        finally:
            mit_pareri.scarica = originale


class ZipDelServer(unittest.TestCase):
    def test_zip_con_cartella_iniziale(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as z:
            for nome, testo in file_pacchetto().items():
                z.writestr(f"elenchi-2026.12.1/{nome}", testo)
        p = leggi_pacchetto(da_zip(buffer.getvalue()))
        self.assertEqual(p.specialistica.versione, "2026.12.1")
        self.assertEqual(yaml.safe_load(file_pacchetto()["pacchetto.yaml"])["tipo"], "specialistica")


if __name__ == "__main__":
    unittest.main()
