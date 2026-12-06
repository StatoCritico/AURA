"""Pseudonimizzazione reversibile (common/riservatezza/pseudonimi.py, C4) e suo uso negli invii al
modello esterno (ClientInstradato).

Nessun dato vero: persone inventate, codici fiscali costruiti con il carattere di controllo
calcolato, IBAN d'esempio delle guide bancarie.

    python -m unittest common.tests.test_pseudonimi
"""

from __future__ import annotations

import json
import pickle
import unittest

from common import riservatezza as R
from common.llm import DatiTrovati, DatoTrovato, LlmError
from common.riservatezza import uscite
from common.riservatezza.modelli import RiservatezzaEnte
from common.riservatezza.pseudonimi import (
    Tabella,
    pseudonimizza,
    ripristina,
    ripristina_risposta,
    ripristina_valori,
    segnaposto_sconosciuti,
)
from common.tests.test_riservatezza import CF, _ConDatabase, cf

IBAN = "IT60X0542811101000000123456"
CF2 = cf("BNCNNA85T50H294")


class Pseudonimizza(unittest.TestCase):
    def test_segnaposto_coerenti_e_stabili(self):
        testo = (f"Il sig. Mario Inventato (cf {CF}) scrive da mario@esempio.it, tel. 0541 123456. "
                 f"Ripetiamo: {CF.lower()}, MARIO@esempio.it, +39 0541 123456, mario  inventato. "
                 f"Altra persona: dott.ssa Anna Bianchi, cf {CF2}. IBAN {IBAN}.")  # fmt: skip
        p, t = pseudonimizza(testo)
        self.assertEqual(p, "Il sig. [PERSONA_01] (cf [CODICE_FISCALE_01]) scrive da [EMAIL_01], tel. [TELEFONO_01]. "
                            "Ripetiamo: [CODICE_FISCALE_01], [EMAIL_01], [TELEFONO_01], [PERSONA_01]. "
                            "Altra persona: dott.ssa [PERSONA_02], cf [CODICE_FISCALE_02]. IBAN [IBAN_01].")  # fmt: skip
        for valore in (CF, CF2, IBAN, "Mario", "Bianchi", "mario@", "123456"):
            self.assertNotIn(valore.lower(), p.lower())
        self.assertEqual(t.categorie(), {"PERSONA": 2, "CODICE_FISCALE": 2, "EMAIL": 1, "TELEFONO": 1, "IBAN": 1})
        # ripristino: vale la prima forma incontrata di ogni valore
        self.assertEqual(ripristina("[PERSONA_02] e [CODICE_FISCALE_01]", t), f"Anna Bianchi e {CF}")
        # la stessa tabella dà gli stessi segnaposto a un secondo testo (messaggi di una conversazione)
        p2, _ = pseudonimizza(f"Risposta per Mario Inventato, cf {CF}", tabella=t, rilevamenti_extra=["Mario Inventato"])
        self.assertEqual(p2, "Risposta per [PERSONA_01], cf [CODICE_FISCALE_01]")

    def test_non_tocca_marcature_termini_sanitari_e_testi_puliti(self):
        testo = "Documento riservato: il sig. Mario Inventato è ricoverato per una patologia."
        p, t = pseudonimizza(testo)
        self.assertEqual(p, "Documento riservato: il sig. [PERSONA_01] è ricoverato per una patologia.")
        pulito = "Capitolato delle pulizie, lotto 3, importo 120.000 euro."
        self.assertEqual(pseudonimizza(pulito)[0], pulito)
        self.assertEqual(pseudonimizza("")[0], "")
        self.assertEqual(pseudonimizza(None)[0], "")

    def test_sovrapposizioni(self):
        # il nome dentro l'email: vince l'email (più lunga); il nome altrove resta un nome
        testo = "Scrivere a anna.bianchi@esempio.it oppure chiedere di Anna Bianchi."
        p, _ = pseudonimizza(testo, rilevamenti_extra=["Anna Bianchi", "Bianchi"])
        self.assertEqual(p, "Scrivere a [EMAIL_01] oppure chiedere di [PERSONA_01].")
        # dato in più che copre un rilevamento: resta un solo segnaposto, nessun pezzo spezzato
        p, t = pseudonimizza(f"Il richiedente {CF} abita qui", rilevamenti_extra=[("DOCUMENTO", f"richiedente {CF}")])
        self.assertEqual(p, "Il [DOCUMENTO_01] abita qui")
        self.assertEqual(ripristina(p, t), f"Il richiedente {CF} abita qui")
        # parole che contengono il nome non si toccano
        p, _ = pseudonimizza("Rossini e Rossi", rilevamenti_extra=["Rossi"])
        self.assertEqual(p, "Rossini e [PERSONA_01]")

    def test_segnaposto_gia_presenti_nel_testo(self):
        testo = "Modello: gentile [PERSONA_01], il sig. Mario Inventato ha scritto."
        p, t = pseudonimizza(testo)
        self.assertEqual(p, "Modello: gentile [PERSONA_01], il sig. [PERSONA_02] ha scritto.")
        self.assertEqual(ripristina(p, t), testo)  # il segnaposto originale resta com'era
        self.assertEqual(segnaposto_sconosciuti(p, t), [])  # e non è «inventato»

    def test_dati_in_piu(self):
        class Dato:  # come common.dati_personali.DatoPersonale
            def __init__(self, categoria, testo):
                self.categoria, self.testo = categoria, testo

        testo = "Anna Bianchi, residente in via Roma 1, affetta da patologia cardiaca, ha chiesto il rimborso."
        extra = [Dato("NOME", "Anna Bianchi"), Dato("INDIRIZZO", "via Roma 1"),
                 Dato("SALUTE", "affetta da patologia cardiaca"), "", "AB", ("SCONOSCIUTA", "rimborso")]  # fmt: skip
        p, t = pseudonimizza(testo, rilevamenti_extra=extra)
        self.assertEqual(p, "[PERSONA_01], residente in [INDIRIZZO_01], affetta da patologia cardiaca, ha chiesto il rimborso.")
        self.assertEqual(ripristina(p, t), testo)

    def test_ripristino_tollerante_e_segnaposto_inventati(self):
        _, t = pseudonimizza(f"sig. Mario Inventato, cf {CF}")
        risposta = "Per [ PERSONA_1 ] (PERSONA_01) e [CODICE_FISCALE_01]; vedi anche [PERSONA_07] e [ALTRO_01]."
        self.assertEqual(ripristina(risposta, t), f"Per Mario Inventato (Mario Inventato) e {CF}; vedi anche "
                                                  "[PERSONA_07] e [ALTRO_01].")  # fmt: skip
        self.assertEqual(segnaposto_sconosciuti(risposta, t), ["[PERSONA_07]", "[ALTRO_01]"])
        self.assertEqual(ripristina(risposta, Tabella()), risposta)

    def test_json(self):
        p, t = pseudonimizza('Il sig. Mario "Mimmo" Inventato', rilevamenti_extra=['Mario "Mimmo" Inventato'])
        self.assertEqual(p, "Il sig. [PERSONA_01]")
        risposta = '```json\n{"destinatario": "[PERSONA_01]", "righe": ["Gentile [PERSONA_01]", 3], "x": "[PERSONA_05]"}\n```'
        testo, sconosciuti = ripristina_risposta(risposta, t, json_atteso=True)
        dati = json.loads(testo)  # JSON valido anche con le virgolette nel valore
        self.assertEqual(dati, {"destinatario": 'Mario "Mimmo" Inventato', "righe": ['Gentile Mario "Mimmo" Inventato', 3],
                                "x": "[PERSONA_05]"})  # fmt: skip
        self.assertEqual(sconosciuti, ["[PERSONA_05]"])
        # JSON non leggibile: sostituzione nel testo con i valori in forma JSON
        testo, _ = ripristina_risposta('{"a": "[PERSONA_01]", rotto', t, json_atteso=True)
        self.assertEqual(testo, '{"a": "Mario \\"Mimmo\\" Inventato", rotto')
        self.assertEqual(ripristina_valori({"[PERSONA_01]": ["[PERSONA_01]"]}, t),
                         {'Mario "Mimmo" Inventato': ['Mario "Mimmo" Inventato']})

    def test_la_tabella_non_mostra_e_non_esce(self):
        _, t = pseudonimizza(f"sig. Mario Inventato, cf {CF}")
        self.assertNotIn("Mario", repr(t))
        self.assertNotIn(CF, str(t))
        self.assertNotIn("Mario", f"{t}")
        with self.assertRaises(TypeError):
            pickle.dumps(t)


class ClientEco:
    """Modello finto: registra ciò che riceve e risponde con [rispondi](messaggio)."""

    def __init__(self, provider, modello, rispondi=None):
        self.provider, self.modello = provider, modello
        self.timeout, self.timeout_redazione, self.max_caratteri_atto = 1, 1, 10_000
        self.rispondi = rispondi or (lambda testo: f"risposta di {modello}")
        self.sistemi: list[str] = []
        self.ricevuti: list[str] = []

    async def _chiama(self, sistema, messaggi, *, formato, redazione, assistente=False):
        self.sistemi.append(sistema)
        self.ricevuti.append(" | ".join(m["content"] for m in messaggi))
        return self.rispondi(messaggi[-1]["content"])

    async def close(self):
        pass


class InternoNomi(ClientEco):
    """Modello interno finto che trova i nomi (come common.dati_personali si aspetta)."""

    def __init__(self, nomi, errore=False):
        super().__init__("openai_compatibile", "interno")
        self.nomi, self.errore, self.richieste = nomi, errore, 0

    async def trova_dati_personali(self, prompt, *, interattiva=False):
        self.richieste += 1
        if self.errore:
            raise LlmError("il modello interno non risponde")
        return DatiTrovati(dati=[DatoTrovato(categoria="NOME", testo=n) for n in self.nomi if n in prompt])


class InvioAlModelloEsterno(_ConDatabase):
    """Ente e2 in modalità aperta: i contenuti INTERNI possono andare al modello esterno."""

    def client(self, rispondi=None, interno=None):
        from common.riservatezza.instradamento import ClientInstradato

        self.interno = interno or ClientEco("openai_compatibile", "interno")
        self.esterno = ClientEco("gemini", "esterno", rispondi)
        return ClientInstradato(self.interno, self.esterno, url_esterno="https://api.esempio.com/v1")

    def test_il_modello_esterno_riceve_solo_segnaposto(self):
        c = self.client(lambda t: "Bozza: gentile [PERSONA_01], scriviamo a [EMAIL_01] (tel. [TELEFONO_01]).")
        testo = "Rispondere al sig. Mario Inventato, ufficio@esempio.it, tel. 0541 123456"

        async def prova():
            with R.usa_contesto(ente_id="e2"):
                return await c.scrivi("Sei un assistente.", testo), c.modello

        risposta, modello = self.esegui(prova())
        self.assertEqual(risposta, "Bozza: gentile Mario Inventato, scriviamo a ufficio@esempio.it (tel. 0541 123456).")
        inviato = self.esterno.ricevuti[0]
        self.assertEqual(inviato, "Rispondere al sig. [PERSONA_01], [EMAIL_01], tel. [TELEFONO_01]")
        self.assertIn("segnaposto", self.esterno.sistemi[0])  # la nota per il modello
        self.assertEqual(modello, "esterno")
        riga = self.registro()[-1]
        self.assertEqual((riga.esito, riga.livello), ("consenti", "INTERNO"))
        self.assertIn("pseudonimizzato", riga.motivo)
        self.assertNotIn("Mario", riga.motivo)

    def test_conversazione_e_risposta_json(self):
        c = self.client(lambda t: '{"esito": "CONFORME", "motivazione": "Il RUP [PERSONA_01] e \\"[PERSONA_02]\\" ok"}')
        messaggi = [{"role": "user", "content": "Atto del dott. Luca Inventato"},
                    {"role": "assistant", "content": "Va bene"},
                    {"role": "user", "content": "E la sig.ra Anna Bianchi? Scrive da anna@esempio.it"}]  # fmt: skip

        async def prova():
            with R.usa_contesto(ente_id="e2"), R.raccogli_avvisi() as avvisi:
                testo = await c.conversa(messaggi)
                dati = await c.dati_json("sistema", "Valuta l'atto del dott. Luca Inventato", {"type": "object"})
                return testo, dati, list(avvisi)

        testo, dati, avvisi = self.esegui(prova())
        self.assertNotIn("Inventato", self.esterno.ricevuti[0])
        self.assertIn("[PERSONA_01] | Va bene | E la sig.ra [PERSONA_02]? Scrive da [EMAIL_01]", self.esterno.ricevuti[0])
        self.assertEqual(json.loads(testo)["motivazione"], 'Il RUP Luca Inventato e "Anna Bianchi" ok')
        # nella seconda richiesta [PERSONA_02] non esiste: resta e si segnala, il JSON resta valido
        self.assertEqual(dati["motivazione"], 'Il RUP Luca Inventato e "[PERSONA_02]" ok')
        self.assertEqual(len(avvisi), 1)
        self.assertIn("[PERSONA_02]", avvisi[0])
        self.assertNotIn("Nota di AURA", dati["motivazione"])

    def test_segnaposto_inventato_nel_testo_libero(self):
        c = self.client(lambda t: "Gentile [PERSONA_01], saluti a [PERSONA_04].")

        async def prova():
            with R.usa_contesto(ente_id="e2"):
                return await c.scrivi("s", "Lettera all'ing. Carlo Inventato, carlo@esempio.it")

        risposta = self.esegui(prova())
        self.assertTrue(risposta.startswith("Gentile Carlo Inventato, saluti a [PERSONA_04]."))
        self.assertIn("Nota di AURA", risposta)
        self.assertIn("[PERSONA_04]", risposta.split("\n\n")[-1])

    def test_riservato_e_pubblico_come_prima(self):
        c = self.client()

        async def prova():
            with R.usa_contesto(ente_id="e2"):
                a = await c.scrivi("s", f"Lettera al sig. Mario Inventato, cf {CF}")  # RISERVATO: interno
                b = await c.scrivi("s", "Riassumi il capitolato delle pulizie")  # PUBBLICO: esterno, invariato
            return a, b

        self.assertEqual(self.esegui(prova()), ("risposta di interno", "risposta di esterno"))
        self.assertIn(CF, self.interno.ricevuti[0])  # al modello interno il testo vero
        self.assertEqual(self.esterno.ricevuti, ["Riassumi il capitolato delle pulizie"])
        self.assertEqual(self.esterno.sistemi, ["s"])  # nessun segnaposto, nessuna nota

    def test_disattivata_per_ente_o_in_generale(self):
        async def imposta(valore):
            async with self.sessioni() as s:
                riga = await s.get(RiservatezzaEnte, "e2")
                riga.pseudonimi = valore
                await s.commit()

        testo = "Rispondere a ufficio@esempio.it"

        async def invia():
            with R.usa_contesto(ente_id="e2"):
                return await c.scrivi("s", testo)

        c = self.client()
        self.esegui(imposta(False))
        self.esegui(invia())
        self.assertEqual(self.esterno.ricevuti, [testo])
        self.assertNotIn("pseudonimizzato", self.registro()[-1].motivo or "")
        # vuoto = predefinita (attiva); la predefinita si spegne con RISERVATEZZA_PSEUDONIMI=false
        self.esegui(imposta(None))
        self.esegui(invia())
        self.assertEqual(self.esterno.ricevuti[-1], "Rispondere a [EMAIL_01]")
        uscite._CONFIGURAZIONE.pseudonimi = False
        self.esegui(invia())
        self.assertEqual(self.esterno.ricevuti[-1], testo)
        self.esegui(imposta(True))  # la scelta dell'ente prevale
        self.esegui(invia())
        self.assertEqual(self.esterno.ricevuti[-1], "Rispondere a [EMAIL_01]")

    def test_nomi_dal_modello_interno_e_nomi_noti(self):
        uscite._CONFIGURAZIONE.pseudonimi_modello = True
        interno = InternoNomi(["Anna Bianchi"])
        c = self.client(lambda t: "Risposta per [PERSONA_01] e [PERSONA_02]", interno=interno)
        testo = "Anna Bianchi e Carlo Verdi chiedono a ufficio@esempio.it"

        async def prova():
            with R.usa_contesto(ente_id="e2"), R.con_nomi_noti(["Carlo Verdi"]):
                return await c.scrivi("s", testo)

        risposta = self.esegui(prova())
        self.assertEqual(self.esterno.ricevuti[0], "[PERSONA_01] e [PERSONA_02] chiedono a [EMAIL_01]")
        self.assertEqual(risposta, "Risposta per Anna Bianchi e Carlo Verdi")
        self.assertEqual(interno.richieste, 1)

    def test_modello_interno_non_disponibile(self):
        uscite._CONFIGURAZIONE.pseudonimi_modello = True
        c = self.client(interno=InternoNomi(["Anna Bianchi"], errore=True))

        async def prova():
            with R.usa_contesto(ente_id="e2"), self.assertLogs("common.riservatezza", "WARNING") as log:
                await c.scrivi("s", "Anna Bianchi chiede a ufficio@esempio.it")
            return log.output

        output = self.esegui(prova())
        self.assertIn("solo con il riconoscitore", " ".join(output))
        self.assertNotIn("Anna", " ".join(output))
        self.assertEqual(self.esterno.ricevuti[0], "Anna Bianchi chiede a [EMAIL_01]")  # limite annotato

    def test_solo_modello_esterno(self):
        from common.riservatezza.instradamento import ClientInstradato

        esterno = ClientEco("anthropic", "solo", lambda t: "Ok [EMAIL_01]")
        c = ClientInstradato(None, esterno, url_esterno="https://api.esempio.com")

        async def prova():
            with R.usa_contesto(ente_id="e2"):
                return await c.scrivi("s", "Scrivere a ufficio@esempio.it")

        self.assertEqual(self.esegui(prova()), "Ok ufficio@esempio.it")
        self.assertEqual(esterno.ricevuti, ["Scrivere a [EMAIL_01]"])

    def test_configurazione_dalle_impostazioni(self):
        from common.config import Settings

        s = Settings(_env_file=None, jwt_secret="x" * 40, riservatezza_pseudonimi=False,
                     riservatezza_pseudonimi_modello=True)  # fmt: skip
        R.configura(settings=s)
        self.assertEqual((uscite._CONFIGURAZIONE.pseudonimi, uscite._CONFIGURAZIONE.pseudonimi_modello), (False, True))
        predefinite = Settings(_env_file=None, jwt_secret="x" * 40)
        self.assertEqual((predefinite.riservatezza_pseudonimi, predefinite.riservatezza_pseudonimi_modello), (True, False))


if __name__ == "__main__":
    unittest.main()
