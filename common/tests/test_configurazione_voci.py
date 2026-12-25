"""AURA – registro della configurazione delle voci del menu (common/configurazione_voci.py), con
impostazioni finte: voci configurate e non, requisiti essenziali e limitazioni, nessun valore.
    python -m unittest common.tests.test_configurazione_voci
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

from common import configurazione_voci as CV  # noqa: E402
from common import gruppi as G  # noqa: E402

SMTP = {"host": "smtp.prova", "porta": 587, "mittente": "aura@prova.it"}


def impostazioni(**k):
    base = {"llm_provider": "openai_compatibile", "llm_base_url": "http://gateway.prova/v1", "llm_model": "modello"}
    return SimpleNamespace(**(base | k))


def tutto_configurato() -> CV.Contesto:
    return CV.Contesto(
        impostazioni=impostazioni(),
        ambiente={"VISURA_API_URL": "http://visure.prova:8000", "BIM_URL": "http://bim.prova:8080", "BIM_API_KEY": "chiave"},
        rag={"url": "http://rag.prova", "chiave_cifrata": "xxx"},
        smtp=SMTP,
        server_mcp=[{"codice": "zornade", "attivo": True, "url": True, "chiave": True}],
        cartella_contratti=True,
        webhook_bitrix=True,
        ricerca_web=True,
        protocollo=True,
    )


class Registro(unittest.TestCase):
    def test_dati_per_gli_atti(self):
        """Arancio finché manca un dato dell'ente chiesto dai modelli attivi; non letti o completi: come prima."""
        c = tutto_configurato()
        for mancanti, configurata in ((None, True), ([], True), (["Sede", "PEC"], False)):
            c.dati_atti_mancanti = mancanti
            self.assertEqual(CV.valuta(c)["amministrazione.dati_atti"].configurata, configurata)
        c.dati_atti_mancanti = [f"D{i}" for i in range(7)]
        r = CV.valuta(c)["amministrazione.dati_atti"].mancanti[0]
        self.assertTrue(r.cosa.endswith("D4 e altri 2"))
        self.assertEqual(r.dove, "Amministrazione → Organizzazione → Dati per gli atti")

    def test_chiavi_del_registro_sono_voci_del_menu(self):
        for chiave in CV.REGISTRO:
            self.assertIn(chiave, G.VOCI, chiave)

    def test_tutto_configurato(self):
        stati = CV.valuta(tutto_configurato())
        self.assertEqual(set(stati), set(G.VOCI))
        self.assertTrue(all(s.configurata for s in stati.values()))
        self.assertFalse(any(s.limitazioni for s in stati.values()))

    def test_niente_configurato(self):
        c = CV.Contesto(impostazioni=SimpleNamespace(llm_provider="ollama", llm_base_url=None, llm_model=None),
                        ambiente={"PATRIMONIO_CATASTO_WFS": ""})
        stati = CV.valuta(c)
        non_configurate = {k for k, s in stati.items() if not s.configurata}
        self.assertEqual(non_configurate, {
            "patrimonio.visure", "atti.controllo", "atti.assistente", "archivi.monitor_convenzioni",
            "bim.modelli", "bim.visualizzatore", "bim.esplora", "bim.verifica",
            "archivi.server_mcp", "archivi.webhook", "archivi.ricerca_web", "trasparenza.verifiche_anac", "amministrazione.rag", "amministrazione.posta",
            "procedimento.corrispondenza", "procedimento.protocollo",
        })  # fmt: skip
        # facoltativi per scelta: mai arancio
        for chiave in ("amministrazione.riservatezza", "amministrazione.accesso", "home", "atti", "patrimonio.mappa",
                       "archivi.popola", "strumenti.da_pdf"):
            self.assertTrue(stati[chiave].configurata, chiave)
        # limitazioni: la funzione va, una parte no
        self.assertEqual([r.dove for r in stati["patrimonio.mappa"].limitazioni], ["file .env del server: PATRIMONIO_CATASTO_WFS"])
        self.assertIn("Archivi → Server MCP: Zornade", [r.dove for r in stati["archivi.popola"].limitazioni])
        self.assertIn("Amministrazione → Configurazione → Collegamento al RAG", [r.dove for r in stati["atti.assistente"].limitazioni])
        # cosa e dove, per l'assistente: il modello sul server
        self.assertEqual(stati["atti.assistente"].mancanti[0].dove, "file .env del server: LLM_PROVIDER, LLM_BASE_URL, LLM_MODEL")
        self.assertEqual(stati["archivi.server_mcp"].mancanti[0].dove, "Archivi → Server MCP: aggiungi e attiva un server")

    def test_casi_singoli(self):
        c = tutto_configurato()
        c.server_mcp = [{"codice": "zornade", "attivo": False, "url": True, "chiave": False}]
        stati = CV.valuta(c)
        self.assertFalse(stati["archivi.server_mcp"].configurata)  # nessun server attivo
        self.assertTrue(stati["archivi.popola"].configurata)
        self.assertTrue(stati["archivi.popola"].limitazioni)  # Zornade senza chiave
        c = tutto_configurato()
        c.smtp = {"host": "solo-host"}  # configurazione non valida = non configurata
        self.assertFalse(CV.valuta(c)["archivi.monitor_convenzioni"].configurata)
        c = tutto_configurato()
        c.rag = {"url": "http://rag.prova"}  # senza chiave
        self.assertFalse(CV.valuta(c)["amministrazione.rag"].configurata)
        # Ollama con un modello indicato (sviluppo): configurato
        c = tutto_configurato()
        c.impostazioni = impostazioni(llm_provider="ollama", llm_base_url=None, llm_model="mistral-small")
        self.assertTrue(CV.valuta(c)["atti.assistente"].configurata)
        # PATRIMONIO_CATASTO_WFS non impostata: vale il WFS dell'Agenzia, nessuna limitazione
        c = tutto_configurato()
        self.assertFalse(CV.valuta(c)["patrimonio.mappa"].limitazioni)

    def test_registro_estendibile_e_controllo_rotto(self):
        def rotto(_c):
            raise RuntimeError("guasto")

        def manca(_c):
            return CV.Requisito("Webhook attivo", "Archivi → Webhook")

        registro = dict(CV.REGISTRO) | {"archivi.percorsi": CV.Voce(essenziali=(rotto, manca))}
        s = CV.valuta(tutto_configurato(), registro)["archivi.percorsi"]
        self.assertFalse(s.configurata)
        self.assertEqual([r.cosa for r in s.mancanti], ["Webhook attivo"])

    def test_json_senza_valori(self):
        c = CV.Contesto(impostazioni=impostazioni(llm_api_key="segreto-llm"), ambiente={"VISURA_API_URL": ""},
                        rag={"url": "http://rag.prova"}, smtp=None)  # fmt: skip
        stati = CV.valuta(c)
        testo = json.dumps({k: s.json(dettagli=True) for k, s in stati.items()}, ensure_ascii=False)
        for valore in ("segreto-llm", "http://rag.prova", "gateway.prova"):
            self.assertNotIn(valore, testo)
        self.assertEqual(set(stati["atti.assistente"].json(dettagli=False)), {"configurata", "limitata"})

    def test_cartella_montata(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": d}):
                self.assertTrue(asyncio.run(CV.cartella_montata()))
            with mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(Path(d) / "manca")}):
                self.assertFalse(asyncio.run(CV.cartella_montata()))


    def test_ricerca_web_con_searxng(self):
        """La scheda Ricerca web è configurata quando il motore è disponibile, anche SearXNG con il
        solo indirizzo (nessuna chiave); senza indirizzo resta in arancio."""
        from common.specialistica import ricerca_web as W

        c = tutto_configurato()
        c.ricerca_web = W.Configurazione(provider="searxng", indirizzo="http://searxng:8080").disponibile
        self.assertTrue(CV.valuta(c)["archivi.ricerca_web"].configurata)
        c.ricerca_web = W.Configurazione(provider="searxng").disponibile
        stato = CV.valuta(c)["archivi.ricerca_web"]
        self.assertFalse(stato.configurata)
        self.assertIn("Archivi → Ricerca web", stato.mancanti[0].dove)


class TestWebhookBitrix(unittest.TestCase):
    def test_webhook_non_configurato_arancio(self):
        c = tutto_configurato()
        c.webhook_bitrix = False
        req = CV.webhook_bitrix(c)
        self.assertIsNotNone(req)
        self.assertIn("Archivi → Webhook", req.dove)
        self.assertIn("archivi.webhook", CV.REGISTRO)

    def test_webhook_configurato(self):
        self.assertIsNone(CV.webhook_bitrix(tutto_configurato()))

if __name__ == "__main__":
    unittest.main()
