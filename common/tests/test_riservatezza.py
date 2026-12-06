"""Riservatezza (common/riservatezza): riconoscitore deterministico (C2), livelli e scelta del
modello (C3), controllo delle uscite (C1) e registro delle uscite (C8).

Nessun dato vero: i codici fiscali sono costruiti qui con dati inventati e il carattere di
controllo calcolato; l'IBAN è quello d'esempio delle guide bancarie; le partite IVA sono
generate con la cifra di controllo.

    python -m unittest common.tests.test_riservatezza
"""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from common import riservatezza as R
from common.models import Base, Ente
from common.riservatezza import rilevatore, uscite
from common.riservatezza.modelli import RiservatezzaEnte, UscitaRegistrata


def cf(primi15: str) -> str:
    return primi15 + rilevatore.carattere_controllo_cf(primi15)


def piva(prime10: str) -> str:
    for c in "0123456789":
        if rilevatore.piva_valida(prime10 + c):
            return prime10 + c
    raise AssertionError


CF = cf("PRVNMA90C41H199")  # persona inventata
CF_OMOCODICO = cf("PRVNMA9LC41H1VV")
CF_SBAGLIATO = CF[:15] + ("A" if CF[15] != "A" else "B")
IBAN = "IT60X0542811101000000123456"  # esempio delle guide bancarie
PIVA = piva("0123456789")


def categorie(testo: str, forza: str | None = None) -> list[str]:
    return [r.categoria for r in R.rileva(testo) if forza is None or r.forza == forza]


class Riconoscitore(unittest.TestCase):
    def test_codice_fiscale_con_controllo_e_omocodia(self):
        self.assertTrue(R.cf_valido(CF) and R.cf_valido(CF_OMOCODICO))
        (r,) = R.rileva(f"Richiedente con codice {CF}.")
        self.assertEqual((r.categoria, r.forza, r.testo), ("CODICE_FISCALE", "forte", CF))
        self.assertEqual(categorie(f"cf {CF_OMOCODICO.lower()}", "forte"), ["CODICE_FISCALE"])
        # carattere di controllo sbagliato: forse un errore di battitura, debole
        self.assertEqual(categorie(f"cf {CF_SBAGLIATO}", "debole"), ["CODICE_FISCALE"])
        # parole di 16 lettere o sigle simili non sono codici fiscali
        self.assertEqual(R.rileva("PRECISAMENTEOGGI e ABCDEF12G34H567"), [])

    def test_iban(self):
        self.assertEqual(categorie(f"accredito su {IBAN}", "forte"), ["IBAN"])
        self.assertEqual(categorie("IBAN IT60 X054 2811 1010 0000 0123 456 intestato", "forte"), ["IBAN"])
        self.assertEqual(categorie("IBAN IT61X0542811101000000123456"), ["IBAN"])  # controllo sbagliato: debole
        self.assertEqual(R.rileva("codice AB12CDEFGHIJKLMNO senza la parola"), [])

    def test_pod_pdr_e_partita_iva_solo_con_il_contesto(self):
        self.assertEqual(categorie("fornitura POD IT001E12345678 sede"), ["POD"])
        self.assertEqual(categorie("gas PDR 12345678901234"), ["PDR"])
        self.assertEqual(R.rileva("protocollo 12345678901234 del 2026"), [])  # 14 cifre senza PDR
        self.assertEqual(categorie(f"Ditta Prova srl, P.IVA {PIVA}"), ["PARTITA_IVA"])
        self.assertEqual(categorie(f"C.F. e partita IVA IT{PIVA}"), ["PARTITA_IVA"])
        self.assertEqual(R.rileva(f"importo {PIVA} euro"), [])  # 11 cifre senza P.IVA vicino
        self.assertEqual(R.rileva("P.IVA 01234567890"), [])  # cifra di controllo sbagliata

    def test_email_e_telefoni(self):
        self.assertEqual(categorie("scrivere a nome.cognome@esempio.it entro"), ["EMAIL"])
        self.assertEqual(categorie("chiamare il +39 0541 123456"), ["TELEFONO"])
        self.assertEqual(categorie("tel. 0541 123456"), ["TELEFONO"])
        self.assertEqual(categorie("cellulare: 333 1234567"), ["TELEFONO"])
        # importi, date e numeri di protocollo non sono telefoni
        self.assertEqual(R.rileva("importo 3.331.234,00 euro, determina 0541/2026 del 01.02.2026"), [])

    def test_marcature(self):
        for t in ("STRETTAMENTE RISERVATO", "documento riservato", "Non divulgare", "ad uso interno",
                  "riservatissima", "segreto d'ufficio"):  # fmt: skip
            self.assertEqual(categorie(t, "forte"), ["MARCATURA_RISERVATO"], t)
        # «riservato» da solo è un testo normale; con un discriminante è debole
        self.assertEqual(R.rileva("Il parcheggio è riservato ai disabili."), [])
        self.assertEqual(R.rileva("Questa area è ad accesso riservato."), [])
        self.assertEqual(categorie("Trasmissione riservata ai destinatari", "debole"), ["MARCATURA_RISERVATO"])

    def test_dati_sanitari_solo_vicino_a_una_persona(self):
        self.assertEqual(R.rileva("La diagnosi energetica dell'edificio e il ricovero dei mezzi."), [])
        self.assertEqual(R.rileva("Il reparto di diagnosi per immagini è al piano terra."), [])
        testo = "Il sig. Paolo Inventato è stato ricoverato per una patologia cardiaca. Il ricovero dei mezzi è altrove."
        trovati = R.rileva(testo)
        self.assertEqual({(r.categoria, r.forza) for r in trovati}, {("SALUTE", "debole")})
        self.assertTrue(all(r.fine < testo.index("Il ricovero") for r in trovati))  # solo la prima frase
        self.assertIn("SALUTE", categorie(f"Referto del paziente {CF}"))
        self.assertIn("SALUTE", categorie("Maria Inventata, nata a Cesena, in malattia dal 3 marzo"))

    def test_oscura_e_posizioni(self):
        testo = f"Il dott. Mario Inventato ({CF}) scrive da mario@esempio.it"
        self.assertEqual(R.oscura(testo), "Il dott. Mario Inventato ([CODICE_FISCALE]) scrive da [EMAIL]")
        self.assertEqual(R.oscura(testo, solo_forti=True), "Il dott. Mario Inventato ([CODICE_FISCALE]) scrive da mario@esempio.it")
        for r in R.rileva(testo):
            self.assertEqual(testo[r.inizio : r.fine], r.testo)
        self.assertEqual(R.oscura(""), "")

    def test_registro_ricerche_invariato(self):
        from common.registro_ricerche import oscura

        self.assertEqual(oscura(f"CF {CF_SBAGLIATO} e 0583 123456"), "CF [omissis] e [omissis]")


class Livelli(unittest.TestCase):
    def test_livello_del_testo(self):
        self.assertEqual(R.livello("Capitolato dei lavori di manutenzione"), R.PUBBLICO)
        self.assertEqual(R.livello("scrivere a ufficio@esempio.it"), R.INTERNO)
        self.assertEqual(R.livello(f"codice fiscale {CF}"), R.RISERVATO)
        # il livello dichiarato prevale
        self.assertEqual(R.livello("testo qualsiasi", R.RISERVATO), R.RISERVATO)
        self.assertEqual(R.livello(f"codice fiscale {CF}", R.PUBBLICO), R.PUBBLICO)

    def test_modalita_solo_piu_rigida(self):
        self.assertEqual(R.piu_rigida(R.APERTA, R.BILANCIATA), R.BILANCIATA)
        self.assertEqual(R.piu_rigida(R.RIGIDA, R.APERTA), R.RIGIDA)
        self.assertEqual(R.piu_rigida(None, "sconosciuta"), R.BILANCIATA)
        with R.usa_contesto(modalita=R.RIGIDA):
            with R.usa_contesto(modalita=R.APERTA):  # un contesto interno non abbassa
                self.assertEqual(R.contesto_corrente().modalita, R.RIGIDA)
        self.assertIsNone(R.contesto_corrente().modalita)

    def test_decisioni_per_modalita(self):
        forte, debole = R.rileva(f"cf {CF}"), R.rileva("tel. 0541 123456")
        email_forte = R.rileva("strettamente riservato")
        self.assertEqual(R.valuta([], R.RIGIDA)[0], R.CONSENTI)
        self.assertEqual(R.valuta(debole, R.RIGIDA)[0], R.BLOCCA)
        self.assertEqual(R.valuta(forte, R.BILANCIATA)[0], R.BLOCCA)
        self.assertEqual(R.valuta(debole, R.BILANCIATA)[0], R.CHIEDI)
        self.assertEqual(R.valuta(debole, R.BILANCIATA, lavoro=True)[0], R.BLOCCA)  # nel worker
        self.assertEqual(R.valuta(debole, R.APERTA)[0], R.CONSENTI)
        self.assertEqual(R.valuta(forte, R.APERTA)[0], R.BLOCCA)
        self.assertEqual(R.valuta(email_forte, R.APERTA)[0], R.BLOCCA)
        self.assertEqual(R.valuta([], R.APERTA, livello_dichiarato=R.RISERVATO)[0], R.BLOCCA)
        # il motivo dice le categorie, mai il dato
        esito, motivo = R.valuta(forte, R.BILANCIATA)
        self.assertIn("codice fiscale", motivo)
        self.assertNotIn(CF, motivo)

    def test_destinazioni_interne(self):
        uscite.reimposta_configurazione()
        for url in ("http://converter:8000", "http://localhost:11434/v1", "http://10.1.2.3/v1", "http://192.168.1.5"):
            self.assertTrue(R.destinazione_interna(url), url)
        self.assertFalse(R.destinazione_interna("https://api.esempio.com/v1"))

        class S:
            llm_provider, llm_base_url = "openai_compatibile", "https://gateway.esempio.it/v1"
            riservatezza_modalita, riservatezza_host_interni = "bilanciata", ".interno.esempio.it, altro.esempio.org"

        R.configura(settings=S())
        try:
            self.assertTrue(R.destinazione_interna("https://gateway.esempio.it/v1/embeddings"))  # gateway interno
            self.assertTrue(R.destinazione_interna("https://rag.interno.esempio.it/api"))
            self.assertTrue(R.destinazione_interna("https://altro.esempio.org"))
            self.assertFalse(R.destinazione_interna("https://esempio.it"))
            self.assertFalse(R.destinazione_interna(R.Destinazione("x", url="http://converter:8000", interna=False)))
        finally:
            uscite.reimposta_configurazione()


class _ConDatabase(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.loop = asyncio.new_event_loop()
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/prova.db")
        from sqlalchemy.ext.asyncio import async_sessionmaker

        self.sessioni = async_sessionmaker(self.motore, expire_on_commit=False)

        async def prepara():
            async with self.motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with self.sessioni() as s:
                s.add_all([Ente(id="e1", codice="uno", nome="Ente uno"), Ente(id="e2", codice="due", nome="Ente due")])
                s.add(RiservatezzaEnte(ente_id="e2", modalita=R.APERTA))
                await s.commit()

        self.esegui(prepara())
        uscite.reimposta_configurazione()
        R.configura(self.sessioni)

    def tearDown(self):
        uscite.reimposta_configurazione()
        self.esegui(self.motore.dispose())
        self.loop.close()
        self.cartella.cleanup()

    def esegui(self, coro):
        return self.loop.run_until_complete(coro)

    def registro(self) -> list[UscitaRegistrata]:
        async def leggi():
            async with self.sessioni() as s:
                return (await s.scalars(select(UscitaRegistrata).order_by(UscitaRegistrata.id))).all()

        return self.esegui(leggi())


ESTERNA = R.Destinazione("Servizio di prova", tipo=R.MCP, url="https://servizio.esempio.com/mcp?q=segreto")


class Uscite(_ConDatabase):
    def test_consenti_chiedi_blocca_e_registro_senza_contenuto(self):
        async def prova():
            with R.usa_contesto(ente_id="e1", utente="mario", contesto="prova"):
                a = await R.consenti_uscita(ESTERNA, {"testo": "elenco dei comuni della provincia"})
                b = await R.consenti_uscita(ESTERNA, "tel. 0541 123456")
                c = await R.consenti_uscita(ESTERNA, f"codice fiscale {CF}")
                d = await R.consenti_uscita(ESTERNA, "tel. 0541 123456", confermato=True)
                e = await R.consenti_uscita("http://converter:8000/markdown", f"codice fiscale {CF}")
            return a, b, c, d, e

        a, b, c, d, e = self.esegui(prova())
        self.assertEqual([x.esito for x in (a, b, c, d, e)], [R.CONSENTI, R.CHIEDI, R.BLOCCA, R.CONSENTI, R.CONSENTI])
        self.assertTrue(e.interna)
        righe = self.registro()  # la destinazione interna non si registra
        self.assertEqual([r.esito for r in righe], ["consenti", "chiedi", "blocca", "confermato"])
        self.assertEqual({(r.ente_id, r.utente, r.contesto, r.tipo) for r in righe}, {("e1", "mario", "prova", "MCP")})
        self.assertEqual(righe[2].categorie, ["CODICE_FISCALE"])
        self.assertEqual(righe[2].livello, R.RISERVATO)
        for r in righe:  # mai il contenuto, mai i parametri dell'indirizzo
            self.assertNotIn(CF, f"{r.motivo} {r.destinazione} {r.categorie}")
            self.assertNotIn("0541", f"{r.motivo} {r.destinazione}")
            self.assertNotIn("segreto", r.destinazione)
        self.assertEqual(righe[0].destinazione, "Servizio di prova (servizio.esempio.com)")

    def test_modalita_dell_ente_e_lavori(self):
        async def prova():
            aperta = await R.consenti_uscita(ESTERNA, "tel. 0541 123456", ente="e2")
            # un contesto può solo rendere più rigida la modalità dell'ente
            rigida = await R.consenti_uscita(ESTERNA, "tel. 0541 123456", ente="e2",
                                             contesto=R.ContestoUscita(modalita=R.RIGIDA))  # fmt: skip
            lavoro = await R.consenti_uscita(ESTERNA, "tel. 0541 123456", ente="e1",
                                             contesto=R.ContestoUscita(lavoro=True))  # fmt: skip
            return aperta, rigida, lavoro

        aperta, rigida, lavoro = self.esegui(prova())
        self.assertEqual((aperta.esito, rigida.esito, lavoro.esito), (R.CONSENTI, R.BLOCCA, R.BLOCCA))
        self.assertIn("conferma di una persona", lavoro.motivo)
        self.assertEqual([r.modalita for r in self.registro()], ["aperta", "rigida", "bilanciata"])

    def test_errore_del_controllo_blocca(self):
        async def prova():
            originale = uscite.modalita_ente

            async def rotta(*_a, **_k):
                raise RuntimeError("database non raggiungibile")

            uscite.modalita_ente = rotta
            try:
                return await R.consenti_uscita(ESTERNA, "testo innocuo", ente="e1")
            finally:
                uscite.modalita_ente = originale

        with self.assertLogs("common.riservatezza", "ERROR"):
            d = self.esegui(prova())
        self.assertEqual(d.esito, R.BLOCCA)
        self.assertIn("prudenza", d.motivo)

    def test_richiedi_uscita_e_pulizia(self):
        async def prova():
            with self.assertRaises(R.UscitaNegata) as e:
                await R.richiedi_uscita(ESTERNA, f"{CF}", ente="e1")
            self.assertIn("codice fiscale", str(e.exception))
            async with self.sessioni() as s:
                s.add(UscitaRegistrata(ente_id="e1", tipo="HTTP", destinazione="vecchia", modalita="bilanciata",
                                       esito="consenti", created_at=datetime.now() - timedelta(days=400)))  # fmt: skip
                await s.commit()
                return await R.pulisci(s, 12)

        self.assertEqual(self.esegui(prova()), 1)
        self.assertEqual([r.destinazione for r in self.registro()], ["Servizio di prova (servizio.esempio.com)"])


class ClientFinto:
    """Client LLM in memoria: registra i messaggi ricevuti."""

    def __init__(self, provider: str, modello: str):
        self.provider, self.modello = provider, modello
        self.timeout, self.timeout_redazione, self.max_caratteri_atto = 1, 1, 1000
        self.ricevuti: list[str] = []

    async def _chiama(self, sistema, messaggi, *, formato, redazione, assistente=False):
        self.ricevuti.append(messaggi[-1]["content"])
        return f"risposta di {self.modello}"

    async def close(self):
        pass


class SceltaDelModello(_ConDatabase):
    def setUp(self):
        super().setUp()
        from common.riservatezza.instradamento import ClientInstradato

        self.interno, self.esterno = ClientFinto("openai_compatibile", "interno"), ClientFinto("gemini", "esterno")
        self.due = ClientInstradato(self.interno, self.esterno, url_esterno="https://api.esempio.com/v1")
        self.solo_esterno = ClientInstradato(None, ClientFinto("anthropic", "solo"), url_esterno="https://api.esempio.com")

    def test_riservato_solo_al_modello_interno(self):
        async def prova():
            with R.usa_contesto(ente_id="e1"):
                r1 = await self.due.scrivi("sistema", "Riassumi il capitolato delle pulizie")
                m1 = self.due.modello
                r2 = await self.due.scrivi("sistema", f"Lettera al sig. Mario Inventato, cf {CF}")
                m2 = self.due.modello
                r3 = await self.due.scrivi("sistema", "Rispondere a ufficio@esempio.it")  # INTERNO, bilanciata: chiedi
            return r1, m1, r2, m2, r3

        r1, m1, r2, m2, r3 = self.esegui(prova())
        self.assertEqual((r1, m1, r2, m2, r3), ("risposta di esterno", "esterno", "risposta di interno", "interno",
                                                 "risposta di interno"))  # fmt: skip
        self.assertEqual(len(self.esterno.ricevuti), 1)
        self.assertNotIn(CF, " ".join(self.esterno.ricevuti))
        # registrate solo le uscite: i contenuti tenuti all'interno non sono uscite
        self.assertEqual([(r.tipo, r.esito, r.livello) for r in self.registro()], [("LLM", "consenti", "PUBBLICO")])

    def test_livello_dichiarato_e_modalita_aperta(self):
        from common.riservatezza.instradamento import con_livello

        async def prova():
            with R.usa_contesto(ente_id="e1"), con_livello(R.RISERVATO):
                a = await self.due.scrivi("s", "testo pubblico qualsiasi")
            with R.usa_contesto(ente_id="e2"):  # aperta: l'INTERNO può uscire
                b = await self.due.scrivi("s", "Rispondere a ufficio@esempio.it")
            return a, b

        self.assertEqual(self.esegui(prova()), ("risposta di interno", "risposta di esterno"))

    def test_solo_modello_esterno_errore_chiaro(self):
        from common.riservatezza.instradamento import UscitaBloccata

        async def prova():
            with R.usa_contesto(ente_id="e1"):
                ok = await self.solo_esterno.scrivi("s", "Capitolato delle pulizie")
                with self.assertRaises(UscitaBloccata) as e:
                    await self.solo_esterno.scrivi("s", f"cf {CF}")
            return ok, str(e.exception)

        ok, errore = self.esegui(prova())
        self.assertEqual(ok, "risposta di solo")
        self.assertIn("unico modello configurato è esterno", errore)
        self.assertEqual(self.solo_esterno.esterno.ricevuti, ["Capitolato delle pulizie"])
        self.assertEqual([r.esito for r in self.registro()], ["consenti", "blocca"])

    def test_crea_llm_senza_modello_esterno_come_prima(self):
        from common.config import Settings
        from common.llm import ClientCompatibileOpenAI, crea_llm
        from common.riservatezza.instradamento import ClientInstradato

        base = dict(_env_file=None, jwt_secret="x" * 40, llm_provider="openai_compatibile",
                    llm_base_url="http://gateway:4000/v1", llm_model="interno")  # fmt: skip
        c = crea_llm(Settings(**base))
        self.assertIs(type(c), ClientCompatibileOpenAI)
        c2 = crea_llm(Settings(**base, llm_esterno_provider="gemini", llm_esterno_model="g", llm_esterno_api_key="k"))
        self.assertIsInstance(c2, ClientInstradato)
        self.assertEqual((c2.interno.modello, c2.esterno.modello, c2.provider), ("interno", "g", "openai_compatibile"))
        c3 = crea_llm(Settings(_env_file=None, jwt_secret="x" * 40, llm_provider="anthropic", llm_model="claude"))
        self.assertIsInstance(c3, ClientInstradato)
        self.assertIsNone(c3.interno)
        self.assertEqual(Settings(_env_file=None, jwt_secret="x" * 40, llm_esterno_provider="").llm_esterno_provider, None)
        with self.assertRaises(ValueError):
            crea_llm(Settings(_env_file=None, jwt_secret="x" * 40, llm_provider="gemini", llm_api_key="k",
                              llm_esterno_provider="openai", llm_esterno_api_key="k"))  # fmt: skip
        for x in (c, c2, c3):
            self.esegui(x.close())


if __name__ == "__main__":
    unittest.main()
