"""Registro delle attività svolte con l'IA (S2, common/registro_ia.py): gancio centrale nel client
LLM (una riga per richiesta, con compito, funzione, modello, destinazione, livello, caratteri,
durata, esito), MAI il contenuto; client instradato con il modello esterno, pseudonimizzazione e
collegamento al registro delle uscite; eventi espliciti, segnalazioni; conservazione (184 giorni = sei mesi
predefiniti, 0 = mai) con la pulizia registrata.

Nessun dato vero: il codice fiscale è costruito con dati inventati.

    python -m unittest common.tests.test_registro_ia
"""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common import registro_ia as RI
from common import riservatezza as R
from common import llm as _llm
from common.llm import LlmClient, LlmError
from common.models import Base, Ente, RegistroIa, RegistroIaEnte
from common.riservatezza import rilevatore, uscite
from common.riservatezza.modelli import UscitaRegistrata

CF = "PRVNMA90C41H199" + rilevatore.carattere_controllo_cf("PRVNMA90C41H199")  # persona inventata
NOME = "Mario Inventato"
SEGRETO = "contenuto-che-non-deve-finire-nel-registro"


class ClientProva(LlmClient):
    """Client vero (passa da LlmClient._chiama) con un modello finto."""

    def __init__(self, provider="openai_compatibile", modello="interno-prova", risposte=None, errore=None):
        super().__init__(modello)
        self.provider = provider
        self.risposte = list(risposte or [])
        self.errore = errore
        self.ricevuti: list[str] = []

    async def _completa(self, sistema, messaggi, *, formato, redazione, assistente=False):
        self.ricevuti.append(messaggi[-1]["content"])
        if self.errore:
            raise self.errore
        return self.risposte.pop(0) if self.risposte else f"risposta di {self.modello}"


class _ConDatabase(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.loop = asyncio.new_event_loop()
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/prova.db")
        self.sessioni = async_sessionmaker(self.motore, expire_on_commit=False)

        async def prepara():
            async with self.motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with self.sessioni() as s:
                s.add_all([Ente(id="e1", codice="uno", nome="Ente uno"), Ente(id="e2", codice="due", nome="Ente due"),
                           Ente(id="e3", codice="tre", nome="Ente tre")])  # fmt: skip
                await s.commit()

        self.esegui(prepara())
        uscite.reimposta_configurazione()
        R.configura(self.sessioni)  # il registro dell'IA usa lo stesso database

    def tearDown(self):
        uscite.reimposta_configurazione()
        self.esegui(self.motore.dispose())
        self.loop.close()
        self.cartella.cleanup()

    def esegui(self, coro):
        return self.loop.run_until_complete(coro)

    def righe(self) -> list[RegistroIa]:
        async def leggi():
            async with self.sessioni() as s:
                return list((await s.scalars(select(RegistroIa).order_by(RegistroIa.id))).all())

        return self.esegui(leggi())

    def assertSenzaContenuto(self, righe):
        for r in righe:
            valori = json.dumps({c.name: getattr(r, c.name) for c in RegistroIa.__table__.columns}, default=str)
            for vietato in (CF, NOME, SEGRETO, "Inventato"):
                self.assertNotIn(vietato, valori)


class GancioCentrale(_ConDatabase):
    def test_richiesta_registrata_senza_contenuto(self):
        client = ClientProva()
        appunti = f"Lettera al sig. {NOME}, codice fiscale {CF}. {SEGRETO}"

        async def prova():
            with R.usa_contesto(ente_id="e1", utente="mario.rossi"), RI.contesto_ia(oggetto="bozza", oggetto_id="b-1"):
                testo = _llm.testo_prompt("redazione_utente", oggetto="Lavori", sezione="premesse", appunti=appunti)
                return await client.scrivi(_llm.testo_prompt("redazione_sistema"), testo)

        self.assertEqual(self.esegui(prova()), "risposta di interno-prova")
        (r,) = self.righe()
        self.assertEqual((r.ente_id, r.utente, r.funzione, r.compito, r.oggetto, r.oggetto_id),
                         ("e1", "mario.rossi", "redazione", "redazione_utente", "bozza", "b-1"))
        self.assertEqual((r.modello, r.provider, r.destinazione, r.esito, r.pseudonimizzato),
                         ("interno-prova", "openai_compatibile", "interno", "riuscito", False))
        self.assertEqual(r.livello, "RISERVATO")  # codice fiscale nel testo: solo il livello, mai il dato
        self.assertGreater(r.caratteri_inviati, len(appunti))
        self.assertEqual(r.caratteri_ricevuti, len("risposta di interno-prova"))
        self.assertIsNone(r.uscita_id)  # modello interno: nessuna uscita
        self.assertSenzaContenuto([r])

    def test_errore_senza_messaggio(self):
        client = ClientProva(errore=LlmError(f"Risposta del modello non valida: {SEGRETO} {CF}"))

        async def prova():
            with R.usa_contesto(ente_id="e1"):
                await client.scrivi(_llm.testo_prompt("relazione_sistema"), "dati")

        with self.assertRaises(LlmError):
            self.esegui(prova())
        (r,) = self.righe()
        self.assertEqual((r.funzione, r.compito, r.esito, r.segnalazioni), ("relazione", "relazione_sistema", "errore",
                                                                            {"errore": "LlmError"}))  # fmt: skip
        self.assertSenzaContenuto([r])

    def test_nuovo_tentativo_stesso_compito(self):
        client = ClientProva(risposte=["non è JSON", '{"esito": "CONFORME", "motivazione": "ok"}'])

        async def prova():
            with R.usa_contesto(ente_id="e1", contesto="verifica"):
                prompt = _llm.testo_prompt("verifica_utente", titolo="t", regola="r", data_riferimento="oggi", norme="",
                                      testo_atto=f"Atto per {NOME}")  # fmt: skip
                return await client.valuta(prompt)

        try:
            self.esegui(prova())
        except Exception:  # noqa: BLE001 - qui conta il registro, non la validazione dell'esito
            pass
        righe = self.righe()
        self.assertEqual([(r.funzione, r.compito) for r in righe], [("verifica", "verifica_utente")] * 2)
        self.assertEqual([bool((r.segnalazioni or {}).get("nuovo_tentativo")) for r in righe], [False, True])
        self.assertSenzaContenuto(righe)

    def test_compito_non_censito_e_funzione_dalla_rotta(self):
        client = ClientProva()

        async def prova():
            with R.usa_contesto(ente_id="e1", utente="admin"):
                RI.imposta_richiesta("stato_servizi.controlla", {"servizio": "llm"})
                await client.scrivi("Rispondi soltanto con la parola OK.", "Prova di funzionamento: rispondi OK.")
                RI.imposta_richiesta("bozze.espandi", {"bozza_id": "b-9"})

        self.esegui(prova())
        (r,) = self.righe()
        self.assertEqual((r.funzione, r.compito, r.oggetto), ("stato_servizi", "non_censito", None))
        # oggetto dalla rotta: il primo argomento che finisce con «id»
        async def oggetto():
            RI.imposta_richiesta("bozze.espandi", {"bozza_id": "b-9"})
            return RI.contesto_corrente()

        ctx = self.esegui(oggetto())
        self.assertEqual((ctx.rotta, ctx.oggetto, ctx.oggetto_id), ("bozze", "bozza", "b-9"))

    def test_prompt_della_trasparenza_scritto_nel_codice(self):
        from common.trasparenza.analisi import SISTEMA_ESTRAZIONE

        async def prova():
            with R.usa_contesto(ente_id="e1", contesto="trasparenza"):
                await ClientProva(risposte=["{}"]).dati_json(SISTEMA_ESTRAZIONE, "pagina", {"type": "object"})
                await ClientProva(risposte=["{}"]).dati_json("Prompt di analisi composto", "pagina", {"type": "object"})

        self.esegui(prova())
        self.assertEqual([(r.funzione, r.compito) for r in self.righe()],
                         [("trasparenza", "trasparenza_estrazione"), ("trasparenza", "trasparenza_analisi")])

    def test_utente_del_lavoro_risolto_dall_id(self):
        from common.models import User

        async def prepara():
            async with self.sessioni() as s:
                s.add(User(id="u1", ente_id="e1", username="tecnico.uno", origine="LOCALE"))
                await s.commit()
            with R.usa_contesto(ente_id="e1", contesto="assistente", lavoro=True), \
                    RI.contesto_ia(oggetto="lavoro_assistente", oggetto_id="l-1", utente_id="u1"):
                await ClientProva().elabora(_llm.testo_prompt("azioni_sistema"), "testo")

        self.esegui(prepara())
        (r,) = self.righe()
        self.assertEqual((r.utente, r.funzione, r.oggetto, r.oggetto_id), ("tecnico.uno", "azione", "lavoro_assistente", "l-1"))


class ModelloEsterno(_ConDatabase):
    def setUp(self):
        super().setUp()
        from common.riservatezza.instradamento import ClientInstradato

        self.interno = ClientProva("openai_compatibile", "interno")
        self.esterno = ClientProva("gemini", "esterno")
        self.due = ClientInstradato(self.interno, self.esterno, url_esterno="https://api.esempio.com/v1")
        self.solo = ClientInstradato(None, ClientProva("anthropic", "solo"), url_esterno="https://api.esempio.com")

    def test_esterno_pseudonimizzato_collegato_alle_uscite(self):
        async def prova():
            with R.usa_contesto(ente_id="e1", utente="mario.rossi"):
                await self.due.scrivi(_llm.testo_prompt("redazione_sistema"), "Riassumi il capitolato delle pulizie")
                await self.due.scrivi(_llm.testo_prompt("redazione_sistema"), f"Lettera al sig. {NOME}, cf {CF}")

        self.esegui(prova())
        righe = self.righe()
        self.assertEqual([(r.modello, r.provider, r.destinazione, r.livello) for r in righe],
                         [("esterno", "gemini", "esterno", "PUBBLICO"), ("interno", "openai_compatibile", "interno",
                                                                       "RISERVATO")])  # fmt: skip
        self.assertTrue(righe[0].pseudonimizzato)  # predefinita: pseudonimizzazione attiva
        (uscita,) = self.esegui(self._uscite())
        self.assertEqual((righe[0].uscita_id, uscita.esito), (uscita.id, "consenti"))
        self.assertIsNone(righe[1].uscita_id)
        self.assertSenzaContenuto(righe)

    def test_rifiutato_dal_controllo_delle_uscite(self):
        async def prova():
            with R.usa_contesto(ente_id="e1"):
                await self.solo.scrivi(_llm.testo_prompt("redazione_sistema"), f"Lettera, cf {CF}")

        with self.assertRaises(LlmError):
            self.esegui(prova())
        (r,) = self.righe()
        self.assertEqual((r.esito, r.segnalazioni), ("rifiutato", {"errore": "UscitaBloccata"}))
        (uscita,) = self.esegui(self._uscite())
        self.assertEqual((r.uscita_id, uscita.esito), (uscita.id, "blocca"))
        self.assertEqual(self.solo.esterno.ricevuti, [])
        self.assertSenzaContenuto([r])

    async def _uscite(self):
        async with self.sessioni() as s:
            return list((await s.scalars(select(UscitaRegistrata).order_by(UscitaRegistrata.id))).all())


class EventiESegnalazioni(_ConDatabase):
    def test_registra_ia_e_segnala(self):
        async def prova():
            with R.usa_contesto(ente_id="e2", utente="anna"):
                await ClientProva().conversa([{"role": "user", "content": "domanda"}])
                ok = await RI.segnala(citazioni=3, citazioni_non_verificate=1)
                rid = await RI.registra_ia("sicurezza", "istruzioni_ostili", esito=RI.SEGNALATO, oggetto="documento",
                                           segnalazioni={"istruzioni_ostili": {"punteggio": 7, "categorie": ["RUOLO"]},
                                                         "lungo": "x" * 1000})  # fmt: skip
                return ok, rid

        ok, rid = self.esegui(prova())
        self.assertTrue(ok)
        a, b = self.righe()
        self.assertEqual((a.funzione, a.segnalazioni), ("assistente", {"citazioni": 3, "citazioni_non_verificate": 1}))
        self.assertEqual((b.id, b.ente_id, b.utente, b.esito), (rid, "e2", "anna", "segnalato"))
        self.assertEqual(b.segnalazioni["istruzioni_ostili"], {"punteggio": 7, "categorie": ["RUOLO"]})
        self.assertEqual(len(b.segnalazioni["lungo"]), RI.MAX_TESTO_SEGNALAZIONE)

    def test_riepilogo_delle_citazioni(self):
        from common import citazioni as C

        cit = [{"esito": C.VERIFICATA, "frase": SEGRETO}, {"esito": C.TOLLERANZA}, {"esito": C.NON_VERIFICATA},
               {"esito": C.NON_LEGGIBILE}]  # fmt: skip
        r = RI.riepilogo_citazioni(cit)
        self.assertEqual((r["citazioni"], r["citazioni_non_verificate"]), (4, 2))
        self.assertNotIn(SEGRETO, json.dumps(r))
        self.assertEqual(RI.riepilogo_citazioni([]), {})

    def test_registro_non_configurato_non_blocca(self):
        uscite.reimposta_configurazione()

        async def prova():
            return await ClientProva().scrivi("sistema", "testo")

        self.assertEqual(self.esegui(prova()), "risposta di interno-prova")
        self.assertEqual(self.righe(), [])


class Conservazione(_ConDatabase):
    def _riga(self, ente_id, giorni_fa, adesso):
        return RegistroIa(ente_id=ente_id, funzione="assistente", compito="assistente_sistema", esito="riuscito",
                          creato_il=adesso - timedelta(days=giorni_fa))  # fmt: skip

    def test_pulizia_a_sei_mesi_e_zero_mai(self):
        adesso = datetime(2026, 12, 11, 3, 0, 0)

        async def prova():
            async with self.sessioni() as s:
                s.add(RegistroIaEnte(ente_id="e2", conservazione_giorni=0))  # mai
                s.add(RegistroIaEnte(ente_id="e3", conservazione_giorni=10))
                for ente in ("e1", "e2", "e3", None):
                    s.add_all([self._riga(ente, g, adesso) for g in (5, 30, 183, 185, 400)])
                await s.commit()
                return await RI.pulisci(s, adesso)

        esiti = self.esegui(prova())
        self.assertEqual(esiti, {"e1": 2, "e2": 0, "e3": 4, None: 2})
        rimaste = [r for r in self.righe() if r.funzione != "pulizia"]
        per_ente = {e: sorted((adesso - r.creato_il).days for r in rimaste if r.ente_id == e) for e in ("e1", "e2", "e3", None)}
        self.assertEqual(per_ente, {"e1": [5, 30, 183], "e2": [5, 30, 183, 185, 400], "e3": [5], None: [5, 30, 183]})
        pulizie = {r.ente_id: r.segnalazioni for r in self.righe() if r.funzione == "pulizia"}
        self.assertEqual(pulizie, {"e1": {"cancellate": 2, "conservazione_giorni": 184},
                                   "e2": {"cancellate": 0, "conservazione_giorni": 0},
                                   "e3": {"cancellate": 4, "conservazione_giorni": 10}})  # fmt: skip

    def test_giorni_predefiniti(self):
        async def prova():
            async with self.sessioni() as s:
                s.add(RegistroIaEnte(ente_id="e3", conservazione_giorni=None))
                await s.commit()
                return [await RI.giorni_conservazione(s, e) for e in ("e1", "e3", None)]

        self.assertEqual(self.esegui(prova()), [184, 184, 184])


if __name__ == "__main__":
    unittest.main()
