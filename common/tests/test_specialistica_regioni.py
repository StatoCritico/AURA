"""Assistente specialistico, normativa regionale: formato di regioni.yaml e degli elenchi regionali,
bandi, importazione con i pacchetti (anche zip), unicità della chiave per regione, recupero filtrato
per regione (bandi scaduti o non per gli enti pubblici esclusi), contesto con la regione (e regione
senza elenchi dichiarata), giro notturno (bandi chiusi, novità regionali, vigenza da Demetra) e
raccoglitori burert, demetra, fesr_er_bandi, arpae_normativa con httpx finto. Dati finti, senza rete.
    python -m pytest common/tests/test_specialistica_regioni.py
"""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common.models import Base, Ente
from common.pacchetti import analizza, da_zip, importa, in_zip, leggi_pacchetto
from common.specialistica import contesto as C
from common.specialistica import formato, giro, recupero
from common.specialistica import modelli as M
from common.specialistica import raccoglitori as R
from common.specialistica import regioni as RG
from common.specialistica.indicizza import Indicizzatore
from common.specialistica.raccoglitori import arpae_normativa, burert, demetra, fesr_er_bandi
from common.tests.specialistica_finti import (
    REGIONI,
    URL_LR_FINTA,
    NormattivaFinta,
    elenco_energia,
    elenco_regionale_energia,
    file_pacchetto,
    file_pacchetto_regioni,
)

ENTE = "ente-regioni"
OGGI = date(2026, 12, 11)


class Formato(unittest.TestCase):
    def test_lettura(self):
        ps = formato.leggi(file_pacchetto_regioni())
        self.assertEqual([r.codice for r in ps.regioni.regioni], ["emilia_romagna", "lombardia"])
        e = ps.regionali[("emilia_romagna", "energia")]
        self.assertEqual(e.regione, "emilia_romagna")
        bando = e.documenti[0]
        self.assertEqual((bando.scadenza, bando.apertura, bando.stato_bando), ("2099-12-31", "2026-01-01", "aperto"))
        self.assertEqual(bando.destinatari, ["enti_pubblici", "imprese"])
        self.assertEqual(ps.conteggi_regionali(), {"emilia_romagna/energia": {"norme": 2, "documenti": 3}})
        self.assertEqual(e.fonti_aggiornamento[0].pagine, ["https://fesr.example.it/bandi"])
        self.assertTrue(formato.file_specialistica("specialistica/regioni/emilia_romagna/energia.yaml"))
        self.assertFalse(formato.file_specialistica("specialistica/regioni/energia.yaml/x.txt"))

    def test_errori(self):
        casi = {
            "regione non in regioni.yaml": {("veneto", "energia"): elenco_regionale_energia(regione="veneto")},
            "regione diversa dalla cartella": {("emilia_romagna", "energia"): elenco_regionale_energia(regione="lombardia")},
            "scadenza non valida": {("emilia_romagna", "energia"): elenco_regionale_energia(documenti=[
                {**elenco_regionale_energia()["documenti"][0], "scadenza": "31/12/2099"}])},
            "stato del bando non previsto": {("emilia_romagna", "energia"): elenco_regionale_energia(documenti=[
                {**elenco_regionale_energia()["documenti"][0], "stato_bando": "sospeso"}])},
            "campi del bando su un altro documento": {("emilia_romagna", "energia"): elenco_regionale_energia(documenti=[
                {**elenco_regionale_energia()["documenti"][0], "tipo": "prassi"}])},
        }  # fmt: skip
        for nome, regionali in casi.items():
            with self.subTest(nome), self.assertRaises(formato.SpecialisticaNonValida):
                formato.leggi(file_pacchetto_regioni(regionali))
        senza_regioni = file_pacchetto_regioni()
        del senza_regioni["specialistica/regioni.yaml"]
        with self.assertRaises(formato.SpecialisticaNonValida):
            formato.leggi(senza_regioni)
        doppie = {**REGIONI, "regioni": REGIONI["regioni"] * 2}
        with self.assertRaises(formato.SpecialisticaNonValida):
            formato.leggi(file_pacchetto_regioni(regioni=doppie))

    def test_avvisi(self):
        regionale = {**elenco_regionale_energia()["norme"][0], "chiave": "lr-nel-nazionale"}
        nazionale = elenco_energia(norme=[*elenco_energia()["norme"], regionale])
        senza_dest = {**elenco_regionale_energia()["documenti"][0], "destinatari": []}
        ps = formato.leggi(file_pacchetto_regioni(
            {("emilia_romagna", "energia"): elenco_regionale_energia(documenti=[senza_dest]),
             ("lombardia", "energia"): elenco_regionale_energia(regione="lombardia")},
            elenchi={"energia": nazionale}))  # fmt: skip
        self.assertTrue(any("lr-nel-nazionale" in a and "va spostata" in a for a in ps.avvisi))
        self.assertTrue(any("non indica i destinatari" in a for a in ps.avvisi))
        self.assertTrue(any("Lombardia" in a and "elenchi: false" in a for a in ps.avvisi))

    def test_zip_e_pacchetto_di_soli_elenchi(self):
        p = leggi_pacchetto(da_zip(in_zip(file_pacchetto_regioni())))
        self.assertIn(("emilia_romagna", "energia"), p.specialistica.regionali)
        self.assertIsNotNone(p.specialistica.regioni)


class SuDatabase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore = create_async_engine("sqlite+aiosqlite://")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.sessioni = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.sessioni() as db:
            db.add(Ente(id=ENTE, codice="regioni", nome="Ente di prova", moduli_json=[], dati_json={}))
            await db.commit()
        recupero.svuota_cache()

    async def asyncTearDown(self):
        await self.motore.dispose()

    async def _importa(self, file, decisioni=None):
        async with self.sessioni() as db:
            p = leggi_pacchetto(file)
            voci = await analizza(db, ENTE, p)
            r = await importa(db, ENTE, p, decisioni)
            await db.commit()
            return {v.chiave: v for v in voci}, r

    async def _indicizza(self):
        async with self.sessioni() as db:
            ind = Indicizzatore(NormattivaFinta(), None, oggi=OGGI)
            for f in (await db.scalars(select(M.SpecFonte).where(M.SpecFonte.valido_al.is_(None)))).all():
                await ind.indicizza(db, f)
            await db.commit()

    async def _fonti(self, regione=None) -> dict[str, M.SpecFonte]:
        async with self.sessioni() as db:
            q = select(M.SpecFonte).where(M.SpecFonte.valido_al.is_(None))
            if regione is not None:
                q = q.where(M.SpecFonte.regione == regione)
            return {f.chiave: f for f in (await db.scalars(q)).all()}

    async def test_importazione_e_unicita(self):
        voci, r = await self._importa(file_pacchetto_regioni())
        self.assertEqual(voci["regioni:elenco"].stato, "NUOVO")
        self.assertEqual(voci["elenco_regionale:emilia_romagna/energia"].stato, "NUOVO")
        self.assertIn("elenco_regionale:emilia_romagna/energia", r.applicati)
        # stessa chiave nell'elenco nazionale e in quello regionale: due fonti distinte
        nazionali, regionali = await self._fonti(""), await self._fonti("emilia_romagna")
        self.assertEqual(nazionali["dlgs-2005-192"].tipo, "decreto_legislativo")
        self.assertEqual(nazionali["dlgs-2005-192"].ambito, "nazionale")
        self.assertEqual((regionali["dlgs-2005-192"].tipo, regionali["dlgs-2005-192"].ambito), ("dgr", "regionale"))
        bando = regionali["bando-aperto"]
        self.assertEqual((bando.scadenza, bando.stato_bando, bando.programma), (date(2099, 12, 31), "aperto", "PR FESR finto"))
        async with self.sessioni() as db:
            elenco = await RG.elenco(db, ENTE)
            self.assertEqual([(x["codice"], x["elenchi"]) for x in elenco], [("emilia_romagna", True), ("lombardia", False)])
            self.assertEqual(await RG.domini(db, ENTE, "emilia_romagna"), ["bur.regione-finta.example.it"])
            self.assertEqual(await RG.regione_ente(db, ENTE), "emilia_romagna")
        # di nuovo: invariato
        voci, _ = await self._importa(file_pacchetto_regioni())
        self.assertEqual(voci["regioni:elenco"].stato, "INVARIATO")
        self.assertEqual(voci["elenco_regionale:emilia_romagna/energia"].stato, "INVARIATO")
        # una fonte tolta dall'elenco regionale: valido_al, la nazionale con la stessa chiave resta
        ridotto = elenco_regionale_energia(norme=elenco_regionale_energia()["norme"][:1])
        voci, _ = await self._importa(file_pacchetto_regioni({("emilia_romagna", "energia"): ridotto}))
        self.assertEqual(voci["elenco_regionale:emilia_romagna/energia"].stato, "AGGIORNABILE")
        self.assertNotIn("dlgs-2005-192", await self._fonti("emilia_romagna"))
        self.assertIn("dlgs-2005-192", await self._fonti(""))
        # elenco regionale tolto dal pacchetto: RIMOSSO, disattivato su richiesta
        voci, _ = await self._importa(file_pacchetto_regioni({}), {"elenco_regionale:emilia_romagna/energia": "disattiva"})
        self.assertEqual(voci["elenco_regionale:emilia_romagna/energia"].stato, "RIMOSSO")
        self.assertEqual(await self._fonti("emilia_romagna"), {})

    async def test_elenco_regionale_senza_argomento_importato(self):
        # l'argomento si mantiene (non importato) ma l'elenco regionale si applica: l'argomento nasce
        _, r = await self._importa(file_pacchetto_regioni(), {"argomento:energia": "mantieni"})
        self.assertFalse(r.errori)
        fonti = await self._fonti()
        self.assertIn("lr-finta-2099-1", fonti)
        self.assertNotIn("legge-1991-10", fonti)

    async def test_recupero_per_regione_e_bandi(self):
        await self._importa(file_pacchetto_regioni())
        await self._indicizza()
        async with self.sessioni() as db:
            con = await recupero.cerca(db, ENTE, "energia", "contributi teleriscaldamento", regione="emilia_romagna",
                                       oggi=OGGI, quanti=20)  # fmt: skip
            senza = await recupero.cerca(db, ENTE, "energia", "teleriscaldamento e prestazione energetica degli edifici",
                                         oggi=OGGI, quanti=20)  # fmt: skip
            lombardia = await recupero.cerca(db, ENTE, "energia", "teleriscaldamento", regione="lombardia", oggi=OGGI)
        chiavi = {t.fonte.chiave for t in con}
        self.assertIn("lr-finta-2099-1", chiavi)
        self.assertIn("bando-aperto", chiavi)
        self.assertNotIn("bando-scaduto", chiavi)  # scaduto
        self.assertNotIn("bando-imprese", chiavi)  # non per gli enti pubblici
        self.assertEqual({t.fonte.regione for t in senza}, {""})  # senza regione solo nazionali
        self.assertEqual(lombardia, [])
        d = next(t for t in con if t.fonte.chiave == "bando-aperto").come_dict()
        self.assertEqual((d["ambito"], d["regione"], d["scadenza"]), ("regionale", "emilia_romagna", "2099-12-31"))

    async def test_contesto_con_regione(self):
        await self._importa(file_pacchetto_regioni())
        await self._indicizza()
        settings = SimpleNamespace(specialistica_quota_ufficiali=0.6, specialistica_passaggi=10)
        async with self.sessioni() as db:
            c = await C.costruisci(db, ente_id=ENTE, argomento="energia", domanda="contributi teleriscaldamento",
                                   fonti=C.Fonti(), budget=20000, settings=settings, regione="emilia_romagna", oggi=OGGI)  # fmt: skip
            self.assertTrue(c.regione_con_elenchi)
            self.assertIn("norma regionale – Emilia-Romagna", c.testo)
            self.assertIn("scadenza 31/12/2099", c.testo)
            self.assertIn("Emilia-Romagna", c.nota_regione())
            bando = next(f for f in c.fonti_usate if f["estremi"].startswith("Bando finto aperto"))
            self.assertEqual((bando["tipo"], bando["ambito"], bando["regione"], bando["scadenza"]),
                             ("documento", "regionale", "emilia_romagna", "2099-12-31"))  # fmt: skip
            # regione senza elenchi: lo dichiarano gli avvisi e il prompt, si usano solo le nazionali
            c = await C.costruisci(db, ente_id=ENTE, argomento="energia", domanda="teleriscaldamento edifici",
                                   fonti=C.Fonti(), budget=20000, settings=settings, regione="lombardia", oggi=OGGI)  # fmt: skip
            self.assertFalse(c.regione_con_elenchi)
            self.assertTrue(any("Lombardia" in a for a in c.avvisi))
            self.assertIn("non sono ancora disponibili le fonti della regione Lombardia", c.nota_regione())
            self.assertTrue(all(f.get("regione") is None for f in c.fonti_usate))

    async def test_giro_bandi_e_novita_regionali(self):
        await self._importa(file_pacchetto_regioni())
        regionali = await self._fonti("emilia_romagna")
        lr = regionali["lr-finta-2099-1"]
        nuovo = R.Novita("fesr_er_bandi", "bando", "Bando finto nuovo sul teleriscaldamento", "https://fesr.example.it/nuovo",
                         "Teleriscaldamento", "2026-12-01", ["teleriscaldamento"], regione="emilia_romagna",
                         fonte="fesr_er", confermata=True, scadenza="2099-06-30", destinatari=["enti_pubblici"],
                         stato_bando="aperto", programma="PR FESR finto")  # fmt: skip
        altra_regione = R.Novita("fesr_er_bandi", "bando", "Bando finto lombardo sul teleriscaldamento",
                                 "https://fesr.example.it/lombardo", None, None, ["teleriscaldamento"], regione="lombardia",
                                 confermata=True, destinatari=["enti_pubblici"], stato_bando="aperto")  # fmt: skip

        async def finto(ctx):
            self.assertEqual(ctx.parole_chiave, ["teleriscaldamento"])
            self.assertIn(URL_LR_FINTA, ctx.url_regionali)
            self.assertEqual(ctx.pagine, ["https://fesr.example.it/bandi"])  # dalle fonti_aggiornamento
            ctx.vigenza[URL_LR_FINTA] = {"stato": "abrogato", "sostituito_da": "L.R. finta 2100, n. 3"}
            return [nuovo, altra_regione]

        async with self.sessioni() as db:
            g = await giro.accoda(db, ENTE, M.MANUALE)
            await db.commit()
        await giro.prendi(self.sessioni, g.id)
        trasporto = httpx.MockTransport(lambda r: httpx.Response(404))
        async with httpx.AsyncClient(transport=trasporto) as http:
            esito = await giro.Giro(self.sessioni, NormattivaFinta(), SimpleNamespace(specialistica_raccoglitori=""),
                                    http=http, raccoglitori={"fesr_er_bandi": finto}, oggi=OGGI).esegui(g.id)  # fmt: skip
        self.assertIn(esito, ("OK", "PARZIALE"))
        regionali = await self._fonti("emilia_romagna")
        # il bando scaduto si chiude, quello nuovo entra confermato nell'elenco della regione
        self.assertEqual(regionali["bando-scaduto"].stato_bando, "chiuso")
        self.assertEqual(regionali["bando-aperto"].stato_bando, "aperto")
        nuovo_db = next(f for f in regionali.values() if f.url == "https://fesr.example.it/nuovo")
        self.assertEqual((nuovo_db.origine, nuovo_db.confermata, nuovo_db.stato, nuovo_db.ambito),
                         ("notturno", True, "vigente", "regionale"))  # fmt: skip
        self.assertEqual(nuovo_db.scadenza, date(2099, 6, 30))
        self.assertFalse(any(f.url == "https://fesr.example.it/lombardo" for f in (await self._fonti()).values()))
        # vigenza da Demetra
        self.assertEqual((regionali["lr-finta-2099-1"].stato, regionali["lr-finta-2099-1"].sostituito_da),
                         ("abrogato", "L.R. finta 2100, n. 3"))  # fmt: skip
        async with self.sessioni() as db:
            riga = await db.get(M.SpecAggiornamento, g.id)
            self.assertEqual(riga.dettagli["bandi"], {"chiusi": 1, "aperti": 0})
            self.assertEqual(riga.dettagli["raccoglitori"]["fesr_er_bandi"]["novita"], 1)
            self.assertEqual(riga.dettagli["raccoglitori"]["fesr_er_bandi"]["abrogate"], 1)
        self.assertIsNotNone(lr)


# --- raccoglitori ---------------------------------------------------------------------------------


def _ctx(http, parole=None, stato=None, url_noti=None, url_regionali=None):
    return R.Contesto(http, parole or [], stato if stato is not None else {}, url_noti or set(), None,
                      url_regionali=url_regionali or set())  # fmt: skip


def _bando(titolo, stato, destinatari, scadenza, **altro):
    return {"@id": f"https://fesr.regione.emilia-romagna.it/bandi/{titolo.lower().replace(' ', '-')}",
            "getURL": f"https://fesr.regione.emilia-romagna.it/bandi/{titolo.lower().replace(' ', '-')}",
            "title": titolo, "description": "Pr Fesr 2021-2027, descrizione finta", "bando_state": [stato, "x"],
            "destinatari_bando": destinatari, "scadenza_bando": scadenza, "apertura_bando": None,
            "Subject": ["Pr Fesr 2021-2027", "energia", "Bando"], **altro}  # fmt: skip


class Raccoglitori(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from common import rete

        self._verifica = rete.verifica_url
        rete.verifica_url = lambda url: url  # niente DNS nei test

    def tearDown(self):
        from common import rete

        rete.verifica_url = self._verifica

    async def test_fesr_er_bandi(self):
        elementi = [
            _bando("Energia aperto enti", "open", ["Enti pubblici"], "2099-02-16T12:00:00+00:00"),
            _bando("Energia programmato enti", "scheduled", ["Enti pubblici", "Piccole imprese"], "2099-05-01T10:00:00+00:00",
                   apertura_bando="2099-01-10T09:00:00"),
            _bando("Energia imprese", "open", ["Piccole imprese"], "2099-02-16T12:00:00+00:00"),
            _bando("Energia chiuso enti", "closed", ["Enti pubblici"], "2024-02-16T12:00:00+00:00"),
            _bando("Energia aperto ma scaduto", "open", ["Enti pubblici"], "2020-02-16T12:00:00+00:00"),
        ]  # fmt: skip
        chiamate = []

        def risposta(r: httpx.Request):
            chiamate.append(r)
            return httpx.Response(200, json={"items": elementi, "items_total": len(elementi)})

        async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as http:
            noto = elementi[3]["getURL"]
            novita = await fesr_er_bandi.raccogli(_ctx(http, ["energia"], url_noti={noto}))
        self.assertEqual((chiamate[0].method, chiamate[0].url.path), ("GET", "/++api++/@search"))
        self.assertEqual(chiamate[0].url.params["portal_type"], "Bando")
        per = {n.url.rsplit("/", 1)[1]: n for n in novita}
        self.assertEqual(set(per), {"energia-aperto-enti", "energia-programmato-enti", "energia-chiuso-enti"})
        aperto = per["energia-aperto-enti"]
        self.assertEqual((aperto.stato_bando, aperto.scadenza, aperto.regione, aperto.confermata, aperto.programma),
                         ("aperto", "2099-02-16", "emilia_romagna", True, "PR FESR 2021-2027"))  # fmt: skip
        self.assertEqual(per["energia-programmato-enti"].destinatari, ["enti_pubblici", "imprese"])
        self.assertEqual(per["energia-programmato-enti"].apertura, "2099-01-10")
        self.assertEqual(per["energia-chiuso-enti"].stato_bando, "chiuso")  # noto: si aggiorna
        self.assertEqual(fesr_er_bandi.giorno("2024-03-18T22:55:00+00:00"), "2024-03-18")

    async def test_demetra(self):
        home = ('<a href="articolo?urn=er:assemblealegislativa:legge:2099;5">Legge regionale 1 dicembre 2099, n.5</a>'
                '<a href="articolo?urn=er:assemblealegislativa:regolamento:2099;2">Regolamento</a>')  # fmt: skip
        nuova = ('<html><body><p>Documento vigente:</p><p>LEGGE REGIONALE   01 dicembre 2099 , n. 6</p>'
                 '<p>NORME FINTE SUL TELERISCALDAMENTO</p><p>BOLLETTINO UFFICIALE</p></body></html>')  # fmt: skip
        abrogata = ('<html><body><p>Documento abrogato</p><p>LEGGE REGIONALE 1 gennaio 2099, n. 1</p><p>TITOLO</p>'
                    '<p>Legge abrogata da:</p><p>art. 9 L.R. finta 2100, n. 3</p></body></html>')  # fmt: skip
        pagine = {"/al/": home, "/al/articolo": nuova}

        def risposta(r: httpx.Request):
            if r.url.host == "demetra.example.it":
                return httpx.Response(200, text=abrogata, headers={"Content-Type": "text/html"})
            return httpx.Response(200, text=pagine.get(r.url.path, ""), headers={"Content-Type": "text/html"})

        stato: dict = {}
        async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as http:
            ctx = _ctx(http, ["teleriscaldamento"], stato, url_regionali={URL_LR_FINTA})
            self.assertEqual(await demetra.raccogli(ctx), [])  # prima lettura: riferimento
            self.assertEqual(ctx.vigenza, {})  # la fonte non è su Demetra (host finto)
            demetra.HOST, host = "demetra.example.it", demetra.HOST
            pagine["/al/"] = home + '<a href="articolo?urn=er:assemblealegislativa:legge:2099;6">nuova</a>'
            try:
                ctx = _ctx(http, ["teleriscaldamento"], stato, url_regionali={URL_LR_FINTA})
                novita = await demetra.raccogli(ctx)
            finally:
                demetra.HOST = host
        self.assertEqual(len(novita), 1)
        n = novita[0]
        self.assertEqual((n.categoria, n.tipo, n.regione, n.fonte), ("norma", "legge_regionale", "emilia_romagna", "demetra"))
        self.assertEqual(n.estremi, "L.R. 1 dicembre 2099, n. 6 (Emilia-Romagna)")
        self.assertEqual(n.data, "2099-12-01")
        self.assertEqual(ctx.vigenza[URL_LR_FINTA], {"stato": "abrogato", "sostituito_da": "art. 9 L.R. finta 2100, n. 3"})

    async def test_burert(self):
        risultati = ('<div class="risultati"><h3><a href="https://bur.regione.emilia-romagna.it/dettaglio-inserzione?i=a1">'
                     'n.300 del 01.12.2099 (Parte Seconda)</a></h3><p>Teleriscaldamento finto: indirizzi</p>'
                     '<p><strong>Pubblicato il</strong> 01/12/2099</p></div>'
                     '<div class="risultati"><h3><a href="https://bur.regione.emilia-romagna.it/dettaglio-inserzione?i=a2">'
                     'n.301 del 02.12.2099 (Parte Seconda)</a></h3><p>Avviso finto di deposito teleriscaldamento</p></div>'
                     '<div class="risultati"><h3><a href="https://bur.regione.emilia-romagna.it/dettaglio-inserzione?i=a3">'
                     'n.302 del 03.12.2099 (Parte Terza)</a></h3><p>Comune finto teleriscaldamento</p></div>')  # fmt: skip
        dgr = ('<div id="content-core">Regione Emilia-Romagna DELIBERAZIONE DELLA GIUNTA REGIONALE 23 NOVEMBRE 2099, '
               'N. 2050 Teleriscaldamento finto. Vista la legge regionale 1 gennaio 2098, n. 1</div>')  # fmt: skip
        avviso = '<div id="content-core">COMUNE FINTO Avviso di deposito</div>'
        richieste = []

        def risposta(r: httpx.Request):
            if r.method == "POST":
                richieste.append(dict(x.split("=", 1) for x in r.content.decode().split("&")))
                return httpx.Response(200, text=risultati)
            return httpx.Response(200, text=dgr if r.url.params.get("i") == "a1" else avviso,
                                  headers={"Content-Type": "text/html"})  # fmt: skip

        async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as http:
            novita = await burert.raccogli(_ctx(http, ["teleriscaldamento"]))
        self.assertEqual(richieste[0]["key"], "teleriscaldamento")
        self.assertEqual(richieste[0]["titolo"], "Cerca+nel+Titolo")
        self.assertEqual(len(novita), 1)  # l'avviso e la Parte terza no
        n = novita[0]
        self.assertEqual((n.tipo, n.estremi, n.data), ("dgr", "D.G.R. 23 novembre 2099, n. 2050 (Emilia-Romagna)",
                                                       "2099-11-23"))  # fmt: skip
        self.assertEqual(n.etichette, ["teleriscaldamento"])

    async def test_arpae_normativa(self):
        recente = (date.today() + timedelta(days=1)).isoformat()
        temi = {"items": [
            {"@id": "https://www.arpae.it/it/temi-ambientali/aria/normativa/linee-guida-teleriscaldamento.pdf",
             "title": "Linee guida finte teleriscaldamento", "portal_type": "File", "modified": recente},
            {"@id": "https://www.arpae.it/it/temi-ambientali/aria/normativa", "title": "Normativa",
             "portal_type": "Folder", "modified": recente},
            {"@id": "https://www.arpae.it/it/temi-ambientali/acqua/report", "title": "Report teleriscaldamento",
             "portal_type": "File", "modified": recente},
        ]}  # fmt: skip
        eco = {"items": [{"@id": "https://www.arpae.it/it/ecoscienza/numeri-ecoscienza/anno-2099/numero-4-anno-2099/"
                                 "rubriche/legislazione_news_es2099_4.pdf", "title": "Legislazione news",
                          "effective": "2099-09-25T00:00:00"}]}  # fmt: skip

        pagina = "https://www.arpae.it/it/temi-ambientali/energia/scopri-di-piu/normativa"
        html = {"n": ('<nav><a href="/it/temi-ambientali/energia/report">menu</a></nav><div>'
                      '<a href="https://energia.example.it/norme">Norme regionali</a></div>')}  # fmt: skip

        def risposta(r: httpx.Request):
            if r.url.path.endswith("/scopri-di-piu/normativa"):
                return httpx.Response(200, text=html["n"], headers={"Content-Type": "text/html"})
            corpo = temi if "temi-ambientali" in r.url.path else eco
            return httpx.Response(200, json=corpo)

        stato: dict = {}
        async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as http:
            ctx = _ctx(http, ["teleriscaldamento"], stato)
            ctx.pagine = [pagina]
            novita = await arpae_normativa.raccogli(ctx)
            self.assertEqual([n.url.rsplit("/", 1)[1] for n in novita], ["linee-guida-teleriscaldamento.pdf"])
            self.assertEqual((novita[0].regione, novita[0].fonte, novita[0].tipo), ("emilia_romagna", "arpae", "prassi"))
            self.assertEqual(len(stato["legislazione_news"]), 1)  # prima lettura della rubrica: riferimento
            self.assertEqual(stato["pagine"][pagina], ["https://energia.example.it/norme"])  # riferimento, menu escluso
            # secondo giro: un collegamento nuovo nella pagina è una novità
            html["n"] += '<a href="https://energia.example.it/dgr-teleriscaldamento.pdf">DGR finta teleriscaldamento</a>'
            ctx = _ctx(http, ["teleriscaldamento"], stato, url_noti={temi["items"][0]["@id"]})
            ctx.pagine = [pagina]
            novita = await arpae_normativa.raccogli(ctx)
        self.assertEqual([n.url for n in novita], ["https://energia.example.it/dgr-teleriscaldamento.pdf"])


if __name__ == "__main__":
    unittest.main()
