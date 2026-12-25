"""Energia → Collegamenti (Elyx, Ento): indirizzi ammessi, segreti, prova, piano di sincronizzazione e conferma con un
cliente finto. Nessuna rete: DNS e HTTP finti.
    python -m unittest common.tests.test_energia_collegamenti
"""

from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest import mock

import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common import rete
from common.energia import cliente as C
from common.energia import collegamenti as E
from common.energia import curve as CU
from common.energia import curve_dati as CD
from common.energia import fonti as FO
from common.energia import letture as L
from common.energia import registro
from common.energia.codici import CodiceSede, Sedi
from common.dati_ente import prova
from common.dati_ente.db import azzera_cache
from common.dati_ente.modelli import Sede
from common.tests import energia_collegamenti_finti as F

CIFRA = "chiave-di-prova"


def _dns(**host: str):
    """DNS finto: {host con _ al posto del punto: IP}."""
    tabella = {k.replace("_", "."): v for k, v in host.items()}

    def risolvi(h, p, **_):
        if h not in tabella:
            raise rete.socket.gaierror("non trovato")
        return [(2, 1, 6, "", (tabella[h], p))]

    rete._host_pubblico.cache_clear()
    return mock.patch.object(rete.socket, "getaddrinfo", side_effect=risolvi)


class Indirizzi(unittest.TestCase):
    def test_motivo_rifiuto(self):
        with _dns(api_example_org="93.184.216.34", interno_example_org="10.0.0.5"):
            self.assertIsNone(C.motivo_rifiuto("https://api.example.org/v1"))
            for url in ("http://api.example.org", "https://interno.example.org", "https://utente:pw@api.example.org",
                        "https://api.example.org/?chiave=1", "file:///etc/passwd", "", "https://api.example.org:porta/"):
                with self.subTest(url=url):
                    self.assertIsNotNone(C.motivo_rifiuto(url))
            # host interno ammesso dall'amministratore dell'installazione: nome esatto
            self.assertIsNone(C.motivo_rifiuto("http://interno.example.org:8080", "altro, interno.example.org"))
            self.assertIsNotNone(C.motivo_rifiuto("http://x.interno.example.org", "interno.example.org"))

    def test_segreti_e_cambio_di_indirizzo(self):
        c = E.Collegamento(fonte="ento", autenticazione="nessuna", attivo=False)
        with _dns(api_example_org="93.184.216.34", altro_example_org="93.184.216.35"):
            campi = E.cambia(c, {"url": "https://api.example.org/v1", "autenticazione": "bearer", "segreto": "abc123"}, chiave_cifratura=CIFRA)
            self.assertIn("segreto", campi)
            self.assertNotIn("abc123", c.segreto_cifrato)
            self.assertNotIn("abc123", str(E.vista(c)))
            self.assertNotIn(c.segreto_cifrato, str(E.vista(c)))
            self.assertTrue(E.vista(c)["segreto_impostato"])
            # stesso sito, altro percorso: il segreto resta; altro sito: si toglie
            E.cambia(c, {"url": "https://api.example.org/v2"}, chiave_cifratura=CIFRA)
            self.assertTrue(c.segreto_cifrato)
            E.cambia(c, {"url": "https://altro.example.org/v2"}, chiave_cifratura=CIFRA)
            self.assertIsNone(c.segreto_cifrato)
            # il server MCP ha la sua chiave: cambiarlo non tocca quella delle API e viceversa
            E.cambia(c, {"segreto": "k1", "url_mcp": "https://api.example.org/mcp", "segreto_mcp": "k2"}, chiave_cifratura=CIFRA)
            E.cambia(c, {"url_mcp": "https://altro.example.org/mcp"}, chiave_cifratura=CIFRA)
            self.assertTrue(c.segreto_cifrato)
            self.assertIsNone(c.segreto_mcp_cifrato)
        with self.assertRaises(registro.RegolaViolata):
            E.cambia(E.Collegamento(fonte="elyx"), {"attivo": True}, chiave_cifratura=CIFRA)

    def test_la_tabella_non_e_nella_griglia_generica(self):
        self.assertNotIn("energia_collegamenti", registro.tabelle())


class Prova(unittest.IsolatedAsyncioTestCase):
    def _http(self, gestore, **dns):
        self.dns = _dns(**dns)
        self.dns.start()
        self.addCleanup(self.dns.stop)
        return httpx.AsyncClient(transport=C.TrasportoProtetto("", httpx.MockTransport(gestore)), follow_redirects=False)

    async def test_api_senza_documentazione(self):
        viste = []

        def gestore(r):
            viste.append(r)
            return httpx.Response(302, headers={"Location": "https://interno.example.org/"})

        c = E.Collegamento(fonte="elyx", url="https://api.example.org/", autenticazione="bearer")
        c.segreto_cifrato = E.cifra("abc123", CIFRA)
        async with self._http(gestore, api_example_org="93.184.216.34") as http:
            esito, messaggio = await E.prova_api(c, chiave_cifratura=CIFRA, http=http)
        self.assertEqual(esito, "PARZIALE")
        self.assertIn("credenziali non verificate", messaggio)
        # una sola richiesta (reindirizzamento non seguito) e nessuna credenziale spedita
        self.assertEqual(len(viste), 1)
        self.assertNotIn("abc123", str(viste[0].headers))
        self.assertNotIn("authorization", viste[0].headers)

    async def test_rete_interna_e_nome_ignoto(self):
        def gestore(r):
            self.fail("richiesta partita")

        async with self._http(gestore, interno_example_org="10.0.0.5") as http:
            for host in ("interno", "ignoto"):
                c = E.Collegamento(fonte="elyx", url=f"https://{host}.example.org/", autenticazione="nessuna")
                self.assertEqual((await E.prova_api(c, chiave_cifratura=CIFRA, http=http))[0], "ERRORE")

    async def test_oauth(self):
        def gestore(r):
            if r.method == "POST":
                self.assertEqual(r.content, b"grant_type=client_credentials")
                self.assertTrue(r.headers["authorization"].startswith("Basic "))
                return httpx.Response(200, json={"access_token": "t"}) if buone else httpx.Response(401, json={"error": "invalid_client"})
            return httpx.Response(200)

        c = E.Collegamento(fonte="elyx", url="https://api.example.org/", autenticazione="oauth", utente="aura",
                           url_token="https://api.example.org/token", segreto_cifrato=E.cifra("s", CIFRA))  # fmt: skip
        async with self._http(gestore, api_example_org="93.184.216.34") as http:
            buone = True
            self.assertIn("token OAuth ottenuto", (await E.prova_api(c, chiave_cifratura=CIFRA, http=http))[1])
            buone = False
            esito, messaggio = await E.prova_api(c, chiave_cifratura=CIFRA, http=http)
            self.assertEqual(esito, "ERRORE")
            self.assertIn("401", messaggio)

    async def test_mcp_di_ento(self):
        def gestore(r):
            self.assertEqual(r.headers["authorization"], "Bearer k")
            m = __import__("json").loads(r.content)
            if "id" not in m:
                return httpx.Response(202)
            ris = {"protocolVersion": "2025-06-18", "serverInfo": {"name": "finto"}} if m["method"] == "initialize" else {
                "tools": [{"name": "strumento_finto"}]}  # fmt: skip
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": ris})

        c = E.Collegamento(fonte="ento", url_mcp="https://mcp.example.org/mcp", segreto_mcp_cifrato=E.cifra("k", CIFRA))
        async with self._http(gestore, mcp_example_org="93.184.216.34") as http:
            self.assertEqual(await E.prova_mcp(c, chiave_cifratura=CIFRA, http=http), ("OK", "Server MCP: 1 strumenti (strumento_finto)"))

    async def test_clienti_veri_in_attesa(self):
        for fonte, classe in C.CLIENTI.items():
            cliente = classe()
            self.assertFalse(cliente.DOCUMENTATO)
            for lettura in (cliente.siti(), cliente.punti(), cliente.consumi_mensili(2025), cliente.curve("x", "attiva", date.today(), date.today()),
                            cliente.impianti(), cliente.produzione("x", date.today(), date.today())):  # fmt: skip
                with self.assertRaisesRegex(C.ApiNonDisponibile, E.NOMI[fonte]):
                    await lettura


class Sincronizzazione(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore = create_async_engine("sqlite+aiosqlite://")
        await prova.prepara(self.motore)
        self.s = AsyncSession(self.motore, expire_on_commit=False)
        self.sedi = await F.sedi_di_prova(self.s, 3)

    async def asyncTearDown(self):
        await self.s.close()
        await self.motore.dispose()

    async def _piano(self, siti, punti, scelti=None):
        return {r.chiave: r for r in await E.prepara_piano(self.s, "elyx", siti, punti, scelti)}

    async def _applica(self, piano, *chiavi):
        return await E.applica(self.s, "elyx", list(piano.values()), {k: piano[k].impronta for k in chiavi}, "prova")

    async def test_giro_completo(self):
        a, b, _ = self.sedi
        siti = [C.Sito("S1", "Edificio", codice_ente=a.codice), C.Sito("S2", "Edificio senza codice")]
        punti = [C.Punto("P1", "Energia elettrica", "IT001E00000001", "S1", {"matricola": "M1", "colonna_ignota": "x", "note": "no"}),
                 C.Punto("P2", "Gas", "00000000000001", "S2")]  # fmt: skip
        piano = await self._piano(siti, punti)
        self.assertEqual({k: r.esito for k, r in piano.items()},
                         {"sito:S1": "nuovo", "sito:S2": "senza_sede", "punto:P1": "nuovo", "punto:P2": "senza_sede"})  # fmt: skip
        self.assertEqual(set(piano["punto:P1"].valori), {"vettore", "codice", "id_elyx", "matricola", "sede_id"})
        # l'anteprima non scrive
        self.assertEqual((await self.s.scalars(select(CodiceSede))).all(), [])
        # l'utente sceglie la sede di S2: ora si salva tutto
        piano = await self._piano(siti, punti, {"S2": b.id})
        esito = await self._applica(piano, *piano)
        self.assertEqual((esito["salvate"], esito["non_salvate"]), (4, []))
        await self.s.commit()
        c = await self.s.scalar(select(F.Contatore).where(F.Contatore.codice == "IT001E00000001"))
        self.assertEqual((c.sede_id, c.matricola, c.id_elyx, c.fonte_sincronizzazione), (a.id, "M1", "P1", "elyx"))
        self.assertIsNotNone(c.ultimo_aggiornamento)
        # rilancio: tutto invariato, senza riscegliere la sede
        self.assertEqual({r.esito for r in (await self._piano(siti, punti)).values()}, {"invariato"})
        # la fonte cambia la matricola e non dà più P2; un valore vuoto non cancella quello di AURA
        nuovi = [C.Punto("P1", "Energia elettrica", "IT001E00000001", "S1", {"matricola": "M2", "potenza_impegnata_kw": None})]
        piano = await self._piano(siti, nuovi)
        self.assertEqual(piano["punto:P1"].campi, [{"etichetta": "Matricola del contatore", "prima": "M1", "dopo": "M2"}])
        self.assertEqual(piano["punto:P2"].esito, "segnalato")
        # elenco vuoto dalla fonte: nessun contatore segnalato come sparito
        self.assertNotIn("punto:P1", await self._piano(siti, []))

    async def test_contatore_gia_in_aura_e_conflitti(self):
        a = self.sedi[0]
        siti = [C.Sito("S1", codice_ente=a.codice)]
        self.s.add_all([F.Contatore(vettore="Gas", codice="00000000000001", sede_id=a.id, matricola="A"),
                        F.Contatore(vettore="Gas", codice="00000000000002", sede_id=a.id, id_elyx="P9"),
                        F.Contatore(vettore="Gas", codice="00000000000003", sede_id=a.id, valido_al=date(2026, 1, 1))])  # fmt: skip
        await self.s.commit()
        piano = await self._piano(siti, [
            C.Punto("P1", "Gas", "00000000000001", "S1"), C.Punto("P2", "Gas", "00000000000002", "S1"),
            C.Punto("P3", "Gas", "00000000000003", "S1"), C.Punto("P4", "Benzina", "1", "S1"),
            C.Punto("P5", "Gas", "00000000000005", "S1"), C.Punto("P5", "Gas", "00000000000006", "S1")])  # fmt: skip
        self.assertEqual({k: r.esito for k, r in piano.items() if k.startswith("punto")},
                         {"punto:P1": "aggiorna", "punto:P2": "errore", "punto:P3": "segnalato", "punto:P4": "errore", "punto:P5": "errore"})  # fmt: skip
        self.assertEqual(set(piano["punto:P1"].valori), {"id_elyx"})  # trovato dal codice: si aggiunge solo il legame
        self.assertIn("già collegato", piano["punto:P2"].messaggio)

    async def test_conferma_solo_cio_che_si_e_visto(self):
        a = self.sedi[0]
        siti = [C.Sito("S1", codice_ente=a.codice)]
        vecchio = await self._piano(siti, [C.Punto("P1", "Gas", "00000000000001", "S1", {"matricola": "A"})])
        nuovo = await self._piano(siti, [C.Punto("P1", "Gas", "00000000000001", "S1", {"matricola": "B"})])
        esito = await E.applica(self.s, "elyx", list(nuovo.values()), {"punto:P1": vecchio["punto:P1"].impronta, "punto:P7": "x"}, "prova")
        self.assertEqual(esito["salvate"], 1)  # solo il sito, abbinato dal codice della sede
        self.assertEqual(len(esito["non_salvate"]), 2)
        self.assertEqual((await self.s.scalars(select(F.Contatore).where(F.Contatore.codice == "00000000000001"))).all(), [])

    def test_codice_della_sede_scritto_in_altri_modi(self):
        def sede(i, codice):
            return Sede(id=i, codice=codice, denominazione="x")

        sedi = Sedi([sede(1, "1ABC"), sede(2, "1ABD"), sede(3, "2A0")], {})
        for codice in ("1ABC", " 1abc ", "1 ABC", "01ABC", "1ABC - Edificio di prova", "1abc – Edificio", "1 ABC - Edificio", "1ABC_Edificio",
                       "1ABC Edificio 1ABD"):  # fmt: skip
            self.assertEqual(sedi.id_da_codice(codice), 1, codice)
        for codice in ("", None, "1AB", "1ABCD", "Edificio 1ABC", "Edificio", "ABC"):
            self.assertIsNone(sedi.id_da_codice(codice), codice)
        self.assertEqual(sedi.id_da_codice(None, "1ABC - Edificio"), 1)
        self.assertIsNone(sedi.id_da_codice("9ZZZ", "1ABC - Edificio"))  # il codice c'è ed è un altro: sceglie l'utente
        self.assertIsNone(Sedi([sede(1, "1ABC"), sede(2, "01ABC")], {}).id_da_codice("1ABC"))  # due sedi possibili

    async def test_siti_abbinati_dal_codice_senza_conferma(self):
        a, b, _ = self.sedi
        siti = [C.Sito("S1", codice_ente=f" {a.codice.lower()} - Edificio"), C.Sito("S2", codice_ente="Altro"), C.Sito("S3", codice_ente=b.codice)]
        self.s.add(CodiceSede(fonte="elyx", riferimento="S3", sede_id=a.id))  # abbinamento scritto dall'utente: vale quello
        await self.s.flush()
        piano = await self._piano(siti, [])
        self.assertEqual([(r.esito, r.automatico) for r in piano.values()], [("nuovo", True), ("senza_sede", False), ("segnalato", False)])
        self.assertEqual((await self._applica(piano))["salvate"], 1)  # nessuna riga confermata
        self.assertEqual((await self._piano(siti, []))["sito:S1"].esito, "invariato")
        # un abbinamento tolto a mano non torna da solo
        r = await self.s.scalar(select(CodiceSede).where(CodiceSede.riferimento == "S1"))
        r.valido_al = date.today()
        await self.s.flush()
        self.assertFalse((await self._piano(siti, []))["sito:S1"].automatico)

    async def test_contatore_di_una_fonte_che_prevale(self):
        a = self.sedi[0]
        c = F.Contatore(vettore="Gas", codice="00000000000001", sede_id=a.id, matricola="A", id_elyx="P1", fonte_sincronizzazione="elyx")
        self.s.add(c)
        await self.s.commit()
        siti, punti = [C.Sito("E1", codice_ente=a.codice)], [C.Punto("Q1", "Gas", "00000000000001", "E1", {"matricola": "B", "potenza_impegnata_kw": 5})]

        async def riga():
            return next(r for r in await E.prepara_piano(self.s, "ento", siti, punti) if r.chiave == "punto:Q1")

        r = await riga()
        self.assertEqual((r.esito, set(r.valori)), ("aggiorna", {"id_ento", "potenza_impegnata_kw"}))  # completa soltanto
        self.assertIn("Prevale Elyx, non si cambia: Matricola del contatore A (Ento: B)", r.messaggio)
        await E.applica(self.s, "ento", [r], {r.chiave: r.impronta}, "prova")
        self.assertEqual((c.matricola, c.id_ento, c.potenza_impegnata_kw, c.fonte_sincronizzazione), ("A", "Q1", 5, "elyx"))
        self.assertEqual((await riga()).esito, "segnalato")
        # se l'amministratore fa prevalere Ento, la differenza diventa una proposta
        await FO.imposta(self.s, FO.CONSUMI, ["ento", "elyx", "distributore", "foglio"], "prova")
        r = await riga()
        self.assertEqual((r.esito, set(r.valori)), ("aggiorna", {"matricola"}))
        await E.applica(self.s, "ento", [r], {r.chiave: r.impronta}, "prova")
        self.assertEqual((c.matricola, c.fonte_sincronizzazione), ("B", "ento"))

    async def test_archivio_contatori_assente(self):
        with mock.patch.object(E, "modello_contatori", return_value=None):
            piano = await self._piano([], [C.Punto("P1", "Gas", "1")])
        self.assertIn("non ancora disponibile", piano["punto:P1"].messaggio)

    async def test_scheda_sede(self):
        a = await self.s.get(Sede, self.sedi[0].id)
        self.assertEqual(await E.scheda_sede(self.s, a), [])
        self.s.add_all([CodiceSede(fonte="ento", riferimento="E1", sede_id=a.id), CodiceSede(fonte="file", riferimento="vecchio", sede_id=a.id)])
        await self.s.flush()
        [z] = await E.scheda_sede(self.s, a)
        self.assertEqual((z.scheda, z.righe), ("collegamenti", [["Ento", "E1"]]))


class Fonti(unittest.IsolatedAsyncioTestCase):
    """Ordine delle fonti, volumi dei consumi e letture da un cliente finto."""

    async def asyncSetUp(self):
        self.motore = create_async_engine("sqlite+aiosqlite://")
        await prova.prepara(self.motore)
        self.s = AsyncSession(self.motore, expire_on_commit=False)
        self.sede = (await F.sedi_di_prova(self.s, 1))[0]
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        self.radice = Path(cartella.name)
        self.luce = F.Contatore(vettore="Energia elettrica", codice="IT001E00000001", sede_id=self.sede.id, id_ento="Q1")
        self.gas = F.Contatore(vettore="Gas", codice="00000000000001", sede_id=self.sede.id, id_ento="Q2")
        self.s.add_all([self.luce, self.gas])
        await self.s.commit()

    async def asyncTearDown(self):
        await self.s.close()
        await self.motore.dispose()

    async def test_ordine(self):
        self.assertEqual((await FO.ordine(self.s, FO.CURVE))[0], "ento")
        self.assertEqual((await FO.ordine(self.s, FO.CONSUMI))[0], "elyx")
        for scelte in (["elyx"], ["elyx", "elyx", "ento", "distributore"], ["elyx", "ento", "distributore", "altra"]):
            with self.assertRaises(registro.RegolaViolata):
                await FO.imposta(self.s, FO.CONSUMI, scelte, "prova")
        nuovo = ["foglio", "ento", "elyx", "distributore"]
        self.assertTrue(await FO.imposta(self.s, FO.CONSUMI, nuovo, "prova"))
        self.assertFalse(await FO.imposta(self.s, FO.CONSUMI, nuovo, "prova"))
        self.assertEqual(await FO.ordine(self.s, FO.CONSUMI), nuovo)
        self.assertNotIn("energia_fonti_ordine", registro.tabelle())  # si cambia solo dalle impostazioni
        await self.s.execute(text("DROP TABLE energia_fonti_ordine"))
        azzera_cache()
        self.assertEqual((await FO.ordine(self.s, FO.CONSUMI))[0], "elyx")  # migrazione non applicata: predefinito

    async def test_volumi_dalla_fonte_che_prevale(self):
        from common.energia.consumi import volumi

        for fonte, v in (("foglio", 1), ("distributore", 2), ("elyx", 3), ("ento", 4)):
            self.s.add_all([F.Consumo(contatore_id=self.luce.id, anno=2025, mese=m, consumo=v, unita="kWh", fonte=fonte) for m in range(1, 13)])
        self.s.add(F.Consumo(contatore_id=self.luce.id, anno=2026, mese=0, consumo=7, unita="kWh", fonte="foglio"))
        await self.s.flush()
        v = (await volumi(self.s, [self.luce.id]))[self.luce.id]
        self.assertEqual((v.anno_mensili, v.mensili[0], v.anno_totale, v.totale), (2025, 3, 2025, 36))  # il totale dell'anno in corso non conta
        await FO.imposta(self.s, FO.CONSUMI, ["ento", "elyx", "distributore", "foglio"], "prova")
        self.assertEqual((await volumi(self.s, [self.luce.id]))[self.luce.id].mensili[0], 4)

    async def test_lettura_dei_consumi(self):
        D = Decimal

        class Finto(F.ClienteFinto):
            CONSUMI = [C.ConsumoMensile("Q1", 2025, 1, D("1.5"), "MWh", D("300.10"), f1=D("0.5"), reattiva=D(7)),
                       C.ConsumoMensile("Q2", 2025, 1, D(10), "Smc"), C.ConsumoMensile("Q2", 2025, 2, D(10), "GJ"),
                       C.ConsumoMensile("Q2", 2025, 1, D(11), "Smc"), C.ConsumoMensile("Q9", 2025, 1, D(1), "kWh")]  # fmt: skip

        r = await L.consumi(self.s, "ento", Finto(), [2025], "prova", False)
        self.assertEqual((r["conteggi"]["nuove"], r["applicata"]), (2, False))
        self.assertEqual((await self.s.scalars(select(F.Consumo))).all(), [])
        r = await L.consumi(self.s, "ento", Finto(), [2025], "prova", True)
        self.assertIn("1 punti della fonte", r["avvisi"][0])
        self.assertIn("unità «GJ»", r["avvisi"][1])
        self.assertIn("riga ripetuta", r["avvisi"][1])
        c = await self.s.scalar(select(F.Consumo).where(F.Consumo.contatore_id == self.luce.id))
        self.assertEqual((c.consumo, c.f1, c.reattiva, c.costo, c.fonte, c.unita), (1500, 500, 7, D("300.10"), "ento", "kWh"))
        r = await L.consumi(self.s, "ento", Finto(), [2025], "prova", True)
        self.assertEqual((r["conteggi"]["nuove"], r["conteggi"]["invariate"]), (0, 2))

    async def test_lettura_di_curve_e_produzione(self):
        ottobre = [C.ValoreCurva(t, Decimal("0.5")) for t in CD.istanti_mese("2026-10")]
        dal, al = date(2026, 10, 1), date(2026, 10, 31)

        def impianto(nome, **campi):
            return F.Impianto(sede_id=self.sede.id, denominazione=nome, tipo="Fotovoltaico", stato="esercizio", **campi)

        fv, chp, altro = impianto("FV", gaudi_impianto="IM_1"), impianto("CHP", pod="IT001E00000001"), impianto("Altro")
        self.s.add_all([fv, chp, altro])
        await self.s.commit()

        class Finto(F.ClienteFinto):
            IMPIANTI = [C.Impianto("X1", "Tetto", gaudi="im_1"), C.Impianto("X2", "Centrale", pod="IT001E00000001"),
                        C.Impianto("X3", "Ignoto"), C.Impianto("X4", "Doppione", gaudi="IM_1")]  # fmt: skip
            CURVE = {("Q1", "attiva_prelevata"): ottobre, ("X1", "produzione"): ottobre, ("X2", "produzione"): ottobre[:4],
                     ("Q1", "attiva_immessa"): [C.ValoreCurva(datetime(2026, 10, 1, 0, 0), Decimal(1))]}  # fmt: skip

        r = await L.curve(self.s, "ento", Finto(), self.radice, ["attiva_prelevata", "attiva_immessa", "reattiva_prelevata"], dal, al, "prova", True)
        self.assertEqual([(p["grandezza"], p["errore"]) for p in r["punti"]],
                         [("attiva_prelevata", None), ("attiva_immessa", "misure senza fuso orario")])  # fmt: skip
        self.assertEqual(r["punti"][0]["mesi"][0]["presenti"], 2980)  # 25 ore il giorno del cambio
        self.assertEqual(r["senza_dati"], ["IT001E00000001 (reattiva prelevata)"])
        r = await L.produzione(self.s, "ento", Finto(), self.radice, dal, al, "prova", False)
        self.assertEqual([p["codice"] for p in r["punti"]], [CU.codice_impianto(fv.id), CU.codice_impianto(chp.id)])
        self.assertEqual([x["riferimento"] for x in r["da_abbinare"]], ["X3", "X4"])
        self.assertEqual((await self.s.scalars(select(L.CodiceImpianto))).all(), [])  # l'anteprima non scrive
        r = await L.produzione(self.s, "ento", Finto(), self.radice, dal, al, "prova", True, {"X3": altro.id})
        self.assertEqual((r["senza_dati"], [x["riferimento"] for x in r["da_abbinare"]]), (["Altro"], ["X4"]))
        self.assertEqual({x.riferimento: x.impianto_id for x in (await self.s.scalars(select(L.CodiceImpianto))).all()},
                         {"X1": fv.id, "X2": chp.id, "X3": altro.id})  # fmt: skip
        self.assertEqual({(c.codice, c.fonte, c.impianto_id) for c in (await self.s.scalars(select(CU.Curva).where(CU.Curva.grandezza == "produzione"))).all()},
                         {(CU.codice_impianto(fv.id), "ento", fv.id), (CU.codice_impianto(chp.id), "ento", chp.id)})  # fmt: skip
        with self.assertRaises(registro.RegolaViolata):
            await L.produzione(self.s, "ento", Finto(), self.radice, date(2020, 1, 1), al, "prova", False)

    async def test_due_impianti_sullo_stesso_pod_si_scelgono(self):
        """La fonte ha due impianti su un POD dove AURA ne conosce uno: il POD non basta."""
        self.s.add(F.Impianto(sede_id=self.sede.id, denominazione="CHP", tipo="Cogenerazione", stato="esercizio", pod="IT001E00000001"))
        await self.s.commit()

        class Finto(F.ClienteFinto):
            IMPIANTI = [C.Impianto("X1", pod="IT001E00000001"), C.Impianto("X2", pod="IT001E00000001")]

        r = await L.produzione(self.s, "ento", Finto(), self.radice, date(2026, 10, 1), date(2026, 10, 2), "prova", True)
        self.assertEqual([[p["etichetta"] for p in x["proposte"]] for x in r["da_abbinare"]], [["CHP"], ["CHP"]])


if __name__ == "__main__":
    unittest.main()
