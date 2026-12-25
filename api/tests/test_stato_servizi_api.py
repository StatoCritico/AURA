"""Amministrazione → Configurazione → Stato dei servizi via HTTP (api/src/routers/stato_servizi.py), con servizi
finti: converter, RAG, server MCP e WFS che rispondono (ok), Normattiva che risponde 500 e
RabbitMQ irraggiungibile (errore), servizio visure che non risponde in tempo (tempo scaduto),
NocoBase, posta, modello esterno ed embedding non configurati; nessun segreto nella risposta;
risultato in memoria 30 secondi e «forza»; accesso solo ADMIN o permesso sulla scheda.
    cd api/tests && python test_stato_servizi_api.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

import httpx  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.archivi.modelli import ServerMcp  # noqa: E402
from common.cifratura import cifra  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, GruppoVoce, NormattivaSync, Ruolo, User  # noqa: E402
from common.rag import cifra as cifra_rag  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://stato.example.it"
P = "/api/v1/stato-servizi"
SEGRETO = "chiave-di-prova-dei-segreti"
CHIAVE_RAG = "rag-segretissima"
CHIAVE_MCP = "mcp-segretissima"
PASSWORD_CODA = "coda-segretissima"
AMBIENTE = ("VISURA_URL", "VISURA_API_URL", "PATRIMONIO_CATASTO_WFS", "AURA_ARCHIVIO_CONTRATTI", "LLM_ESTERNO_PROVIDER",
            "LLM_ESTERNO_MODEL", "LLM_ESTERNO_API_KEY", "BIM_URL", "BIM_API_KEY")  # fmt: skip


class LlmFinto:
    provider, modello = "openai_compatibile", "modello-di-prova"

    def __init__(self):
        self.chiamate = 0

    async def scrivi(self, sistema: str, testo: str) -> str:
        self.chiamate += 1
        return "OK"

    async def close(self):
        pass


async def servizi_finti(req: httpx.Request) -> httpx.Response:
    host, percorso = req.url.host, req.url.path
    if host == "converter.prova" and percorso == "/health":
        return httpx.Response(200, json={"status": "ok", "libreoffice": True})
    if host == "rag.prova" and percorso.endswith("/topics"):
        if req.headers.get("authorization") != f"Bearer {CHIAVE_RAG}":
            return httpx.Response(401)
        return httpx.Response(200, json={"topics": [{"id": "atti"}, {"id": "contratti"}]})
    if host == "normattiva.prova":
        return httpx.Response(500, text="servizio fermo")
    if host == "visure.prova":
        await asyncio.sleep(3)  # oltre il tempo massimo del test
        return httpx.Response(200, json={"status": "ok", "authenticated": True})
    if host == "bim.prova":
        if percorso == "/api/confronta":
            return httpx.Response(400 if req.headers.get("x-api-key") == "chiave-bim" else 401, json={"errore": "x"})
        return httpx.Response(200, json={"servizio": "0.1.0", "componenti": {"@thatopen/fragments": "3.6.2"}})
    if host == "wfs.prova":
        return httpx.Response(200, text="<wfs:WFS_Capabilities/>")
    if host == "mcp.prova":
        if req.headers.get("x-api-key") != CHIAVE_MCP:
            return httpx.Response(401)
        m = json.loads(req.content) if req.content else {}
        if m.get("method") == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": {
                "protocolVersion": "2025-06-18", "serverInfo": {"name": "finto", "version": "1"}}})
        if m.get("method") == "tools/list":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": {"tools": [
                {"name": "uno"}, {"name": "due"}, {"name": "tre"}]}})
        return httpx.Response(202)
    return httpx.Response(404)


class StatoServiziApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app
        from routers import stato_servizi as r

        cls.r = r
        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        contratti = Path(cls.cartella.name) / "CONTRATTI"
        (contratti / "26").mkdir(parents=True)
        cls.ambiente = {k: os.environ.get(k) for k in AMBIENTE}
        for k in AMBIENTE:
            os.environ.pop(k, None)
        os.environ.update({"VISURA_API_URL": "http://visure.prova", "PATRIMONIO_CATASTO_WFS": "http://wfs.prova/wfs",
                           "AURA_ARCHIVIO_CONTRATTI": str(contratti)})  # fmt: skip

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[],
                            rag_json={"url": "http://rag.prova", "chiave_cifrata": cifra_rag(CHIAVE_RAG, SEGRETO)})
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio="stato.example.it", ente_id=ente.id))
                for nome, ruoli in (("admin", [Ruolo.ADMIN]), ("utente", [Ruolo.REDATTORE])):
                    db.add(User(ente_id=ente.id, username=nome, origine="LOCALE",
                                password_hash=pw.calcola(PASSWORD), ruoli=ruoli))  # fmt: skip
                db.add(ServerMcp(codice="finto", nome="MCP finto", url="http://mcp.prova/mcp", intestazione="x-api-key",
                                 segreto_cifrato=cifra(CHIAVE_MCP, SEGRETO), attivo=True))
                db.add(ServerMcp(codice="spento", nome="MCP spento", attivo=False))
                db.add(NormattivaSync(intervallo_da=datetime.now() - timedelta(days=2),
                                      intervallo_a=datetime.now() - timedelta(days=1), atti_modificati=4,
                                      articoli_aggiornati=2, esito="OK", eseguito_il=datetime.now() - timedelta(hours=6)))
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False,
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, chiave_cifratura=SEGRETO,
            rabbitmq_url=f"amqp://aura:{PASSWORD_CODA}@127.0.0.1:1/", documenti_url="http://converter.prova",
            normattiva_base_url="http://normattiva.prova",
        )  # fmt: skip
        cls.app = create_app(settings)
        cls.llm = LlmFinto()
        cls.app.state.llm = cls.llm
        r._TRASPORTO = httpx.MockTransport(servizi_finti)
        cls.tempo = r.TEMPO_MASSIMO
        r.TEMPO_MASSIMO = 1.0

    @classmethod
    def tearDownClass(cls):
        cls.r._TRASPORTO = None
        cls.r.TEMPO_MASSIMO = cls.tempo
        for k, v in cls.ambiente.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cls.cartella.cleanup()

    def setUp(self):
        self.r._CACHE.clear()

    def _client(self, username="admin"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _stato(self, c, forza=False):
        r = c.get(P + ("?forza=1" if forza else ""), base_url=ENTE)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def test_servizio_bim(self):
        async def prova(url, chiave):
            os.environ.update({"BIM_URL": url, "BIM_API_KEY": chiave})
            return await self.r._bim()

        prima = self.r._TRASPORTO
        self.r._TRASPORTO = httpx.MockTransport(servizi_finti)
        try:
            e = asyncio.run(prova("http://bim.prova:8090", "chiave-bim"))
            self.assertEqual(e.stato, "ok")
            self.assertIn("su un altro server, Fragments 3.6.2", e.dettaglio)
            e = asyncio.run(prova("http://bim.prova:8090", "sbagliata"))
            self.assertEqual((e.stato, "rifiuta la chiave" in e.dettaglio), ("errore", True))
            self.assertNotIn("sbagliata", e.dettaglio)
            self.assertEqual(asyncio.run(prova("http://bim.prova:8090", "")).stato, "avviso")
            with self.assertRaises(self.r.NonConfigurato):
                asyncio.run(prova("", ""))
        finally:
            self.r._TRASPORTO = prima
            for k in ("BIM_URL", "BIM_API_KEY"):
                os.environ.pop(k, None)

    def test_1_esiti_dei_servizi_finti(self):
        dati = self._stato(self._client())
        s = {x["codice"]: x for x in dati["servizi"]}
        atteso = {
            "database": "ok", "coda": "errore", "llm": "ok",
            "embedding": "non_configurato", "llm_esterno": "non_configurato", "converter": "ok", "rag": "ok",
            "normattiva_sync": "ok", "normattiva_api": "errore", "visure": "errore", "wfs": "ok",
            "cartella_contratti": "ok", "posta": "non_configurato", "mcp_finto": "ok", "mcp_spento": "non_configurato",
        }  # fmt: skip
        self.assertEqual({k: s[k]["stato"] for k in atteso}, atteso, json.dumps(dati, indent=1, ensure_ascii=False))
        self.assertNotIn("nocobase", s)  # sedi e contratti nel database di AURA: niente avviso su un database che non serve
        self.assertIn(s["archivio"]["stato"], ("ok", "avviso", "errore"))
        # dettagli in chiaro
        self.assertIn("2 topic", s["rag"]["dettaglio"])
        self.assertIn("3 strumenti", s["mcp_finto"]["dettaglio"])
        self.assertIn("Nessuna risposta entro 1 secondi", s["visure"]["dettaglio"])
        self.assertIn("esito OK", s["normattiva_sync"]["dettaglio"])
        self.assertEqual(self.llm.chiamate, 1)
        # ogni riga ha impatto; «cosa fare» solo se non è a posto
        for x in dati["servizi"]:
            self.assertTrue(x["impatto"], x["codice"])
            self.assertIsInstance(x["durata_ms"], int)
            self.assertEqual(x["rimedio"] is None, x["stato"] == "ok", x["codice"])
        self.assertIn("Posta in uscita", s["posta"]["rimedio"])
        self.assertEqual(sum(dati["riepilogo"].values()), len(dati["servizi"]))
        # i controlli non si bloccano a vicenda: il servizio lento non allunga il totale oltre il suo limite
        self.assertLess(dati["durata_ms"], 8000)
        # nessun segreto
        testo = json.dumps(dati)
        for segreto in (CHIAVE_RAG, CHIAVE_MCP, PASSWORD_CODA, SEGRETO):
            self.assertNotIn(segreto, testo)

    def test_2_memoria_e_forza(self):
        c = self._client()
        primo = self._stato(c)
        self.assertFalse(primo["dalla_cache"])
        chiamate = self.llm.chiamate
        secondo = self._stato(c)
        self.assertTrue(secondo["dalla_cache"])
        self.assertEqual(secondo["controllato_il"], primo["controllato_il"])
        self.assertEqual(self.llm.chiamate, chiamate)  # nessuna nuova chiamata ai servizi
        terzo = self._stato(c, forza=True)
        self.assertFalse(terzo["dalla_cache"])
        self.assertEqual(self.llm.chiamate, chiamate + 1)

    def test_3_modello_esterno_configurato_senza_chiamarlo(self):
        os.environ.update({"LLM_ESTERNO_PROVIDER": "anthropic", "LLM_ESTERNO_MODEL": "modello-esterno",
                           "LLM_ESTERNO_API_KEY": "chiave-esterna-segreta"})  # fmt: skip
        try:
            dati = self._stato(self._client(), forza=True)
        finally:
            for k in ("LLM_ESTERNO_PROVIDER", "LLM_ESTERNO_MODEL", "LLM_ESTERNO_API_KEY"):
                os.environ.pop(k, None)
        s = {x["codice"]: x for x in dati["servizi"]}["llm_esterno"]
        self.assertEqual(s["stato"], "ok")
        self.assertIn("anthropic", s["dettaglio"])
        self.assertIn("non viene chiamato", s["dettaglio"])
        self.assertNotIn("chiave-esterna-segreta", json.dumps(dati))

    def test_4_avvisi(self):
        """Normattiva-sync in errore e servizio visure non autenticato: avviso."""
        r = self.r
        vecchio = r._TRASPORTO

        async def visure_non_autenticato(req):
            if req.url.host == "visure.prova":
                return httpx.Response(200, json={"status": "ok", "authenticated": False, "queue_size": 0})
            return await servizi_finti(req)

        async def aggiungi(db):
            db.add(NormattivaSync(intervallo_da=datetime.now(), intervallo_a=datetime.now(), atti_modificati=0,
                                  articoli_aggiornati=0, esito="ERRORE", dettaglio="Normattiva non raggiungibile",
                                  eseguito_il=datetime.now()))

        self._db(aggiungi)
        r._TRASPORTO = httpx.MockTransport(visure_non_autenticato)
        try:
            s = {x["codice"]: x for x in self._stato(self._client(), forza=True)["servizi"]}
        finally:
            r._TRASPORTO = vecchio
        self.assertEqual(s["visure"]["stato"], "avviso")
        self.assertIn("SISTER", s["visure"]["rimedio"])
        self.assertEqual(s["normattiva_sync"]["stato"], "avviso")
        self.assertIn("ERRORE", s["normattiva_sync"]["dettaglio"])

    def test_5_permessi(self):
        c = self._client("utente")
        self.assertEqual(c.get(P, base_url=ENTE).status_code, 403)

        async def mostra(db):
            from sqlalchemy import select

            u = await db.scalar(select(User).where(User.username == "utente"))
            gruppi = await G.assicura_gruppi(db, u.ente_id)
            tecnici = gruppi["TECNICI"]
            gv = await db.get(GruppoVoce, (tecnici.id, "amministrazione.stato_servizi"))
            if gv is None:
                db.add(GruppoVoce(gruppo_id=tecnici.id, voce="amministrazione.stato_servizi", permesso=G.MOSTRA))
            else:
                gv.permesso = G.MOSTRA
            G.assegna(u, tecnici)

        self._db(mostra)
        self.assertEqual(c.get(P, base_url=ENTE).status_code, 200)

    def test_6_pulisci(self):
        p = self.r.pulisci
        self.assertEqual(p("amqp://utente:segreta@coda:5672/"), "amqp://***@coda:5672/")
        self.assertEqual(p("http://x/y?api_key=abc&a=1"), "http://x/y?api_key=***&a=1")
        self.assertEqual(len(p("a" * 1000)), 300)

    def _db(self, funzione):
        async def esegui():
            motore = create_async_engine(self.url)
            try:
                async with AsyncSession(motore, expire_on_commit=False) as db:
                    await funzione(db)
                    await db.commit()
            finally:
                await motore.dispose()

        asyncio.run(esegui())


if __name__ == "__main__":
    unittest.main()
