"""Strumenti MCP e richieste di scrittura via HTTP (api/src/routers/strumenti_mcp.py, proposte A5 e A6):
«Aggiorna elenco» con un server MCP finto, classificazione e attiva/disattiva solo per l'amministratore,
richieste visibili e decidibili solo dall'utente che le ha generate, esecuzione unica, rifiuto, scadenza,
registro attività.
    cd api/tests && python test_strumenti_mcp_api.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

import httpx  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import strumenti_mcp as S  # noqa: E402
from common.archivi.modelli import ServerMcp  # noqa: E402
from common.cifratura import cifra  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import AuditLog, Base, Ente, EnteDominio, RichiestaScritturaMcp, Ruolo, User  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://strumenti.example.it"
P = "/api/v1/strumenti-mcp"
CHIAVE = "chiave-di-prova-dei-segreti"


class ServerFinto:
    def __init__(self):
        self.chiamate: list[tuple[str, dict]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.headers.get("x-api-key") != "k1":
            return httpx.Response(401)
        m = json.loads(req.content) if req.content else {}
        if m.get("method") == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": {
                "protocolVersion": "2025-06-18", "serverInfo": {"name": "finto"}}})  # fmt: skip
        if m.get("method") == "tools/list":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": {"tools": [
                {"name": "cerca", "description": "Cerca", "annotations": {"readOnlyHint": True}},
                {"name": "crea_ticket", "description": "Apre un ticket",
                 "inputSchema": {"type": "object", "properties": {"titolo": {"type": "string"}}}},
            ]}})  # fmt: skip
        if m.get("method") == "tools/call":
            self.chiamate.append((m["params"]["name"], m["params"]["arguments"]))
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": {
                "content": [{"type": "text", "text": "ticket 17 creato"}]}})  # fmt: skip
        return httpx.Response(202)


class StrumentiMcpApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[])
                db.add(ente)
                await db.flush()
                cls.ente_id = ente.id
                db.add(EnteDominio(dominio="strumenti.example.it", ente_id=ente.id))
                cls.utenti = {}
                for nome, ruoli in (("admin", [Ruolo.ADMIN]), ("utente", [Ruolo.REDATTORE]), ("altro", [Ruolo.REDATTORE])):
                    u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                             ruoli=ruoli)  # fmt: skip
                    db.add(u)
                    await db.flush()
                    cls.utenti[nome] = u.id
                srv = ServerMcp(codice="ticket", nome="Ticket", url="http://mcp.interno:8000/mcp", intestazione="x-api-key",
                                segreto_cifrato=cifra("k1", CHIAVE), attivo=True, esterno=False)  # fmt: skip
                db.add(srv)
                await db.flush()
                cls.server_id = srv.id
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, llm_provider="ollama",
            llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=2,
            rabbitmq_url="amqp://nessuno:nessuno@127.0.0.1:1/", chiave_cifratura=CHIAVE,
        )  # fmt: skip
        cls.app = create_app(settings)
        cls.finto = ServerFinto()

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def setUp(self):
        from routers import strumenti_mcp as r

        r._HTTP = httpx.AsyncClient(transport=httpx.MockTransport(self.finto))
        self.addCleanup(setattr, r, "_HTTP", None)

    def _client(self, username="admin"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _db(self, funzione):
        async def esegui():
            motore = create_async_engine(self.url)
            try:
                async with AsyncSession(motore, expire_on_commit=False) as db:
                    risultato = await funzione(db)
                    await db.commit()
                    return risultato
            finally:
                await motore.dispose()

        return asyncio.run(esegui())

    def _richiesta(self, utente="utente", titolo="Guasto UTA"):
        """Come farà l'assistente nella fase 3: chiama_strumento crea la richiesta in attesa."""

        async def f(db):
            return await S.chiama_strumento(db, ente_id=self.ente_id, utente_id=self.utenti[utente], server="ticket",
                                            nome="crea_ticket", argomenti={"titolo": titolo}, chiave_cifratura=CHIAVE,
                                            motivo="L'utente ha chiesto di aprire un ticket")  # fmt: skip

        e = self._db(f)
        self.assertEqual(e.stato, "in_attesa", e.messaggio)
        return e.richiesta["id"]

    def test_1_strumenti_e_classificazione(self):
        c = self._client()
        base = f"{P}/server/{self.server_id}/strumenti"
        v = c.get(base, base_url=ENTE).get_json()
        self.assertEqual((v["strumenti"], v["validazione"], v["scadenza_minuti"]), ([], "registra", 30))
        r = c.post(f"{base}/aggiorna", base_url=ENTE)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        st = {s["nome"]: s for s in r.get_json()["strumenti"]}
        self.assertEqual(st["cerca"]["classificazione"], "lettura")
        self.assertEqual(st["crea_ticket"]["classificazione"], "scrittura")  # nessuna annotazione: prudenza
        # correzione e ritorno all'automatica, disattivazione
        v = c.patch(f"{P}/strumenti/{st['cerca']['id']}", base_url=ENTE, json={"classificazione": "scrittura"}).get_json()
        self.assertEqual((v["classificazione"], v["classificazione_manuale"]), ("scrittura", "scrittura"))
        v = c.patch(f"{P}/strumenti/{st['cerca']['id']}", base_url=ENTE, json={"classificazione": None}).get_json()
        self.assertEqual((v["classificazione"], v["classificazione_manuale"]), ("lettura", None))
        v = c.patch(f"{P}/strumenti/{st['cerca']['id']}", base_url=ENTE, json={"attivo": False}).get_json()
        self.assertEqual((v["attivo"], v["classificazione"]), (False, "lettura"))  # classificazione invariata
        self.assertEqual(c.patch(f"{P}/strumenti/{st['cerca']['id']}", base_url=ENTE,
                                 json={"classificazione": "boh"}).status_code, 422)  # fmt: skip
        c.patch(f"{P}/strumenti/{st['cerca']['id']}", base_url=ENTE, json={"attivo": True})
        # il redattore non modifica né aggiorna
        u = self._client("utente")
        self.assertEqual(u.patch(f"{P}/strumenti/{st['cerca']['id']}", base_url=ENTE, json={"attivo": False}).status_code, 403)
        self.assertEqual(u.post(f"{base}/aggiorna", base_url=ENTE).status_code, 403)
        self.assertEqual(c.get(f"{P}/server/nessuno/strumenti", base_url=ENTE).status_code, 404)

    def test_2_approvazione_solo_dell_utente_una_volta(self):
        self._client().post(f"{P}/server/{self.server_id}/strumenti/aggiorna", base_url=ENTE)
        prima = len(self.finto.chiamate)
        rid = self._richiesta()
        self.assertEqual(len(self.finto.chiamate), prima)  # nessuna chiamata alla creazione
        u, a, altro = self._client("utente"), self._client("admin"), self._client("altro")
        el = u.get(f"{P}/richieste", base_url=ENTE).get_json()["richieste"]
        self.assertEqual([(x["id"], x["strumento"], x["argomenti"], x["stato"]) for x in el],
                         [(rid, "crea_ticket", {"titolo": "Guasto UTA"}, "in_attesa")])
        self.assertEqual(u.get(f"{P}/richieste/{rid}", base_url=ENTE).get_json()["server"], "Ticket")
        # gli altri (anche l'amministratore) non la vedono e non la decidono
        self.assertEqual(a.get(f"{P}/richieste", base_url=ENTE).get_json()["richieste"], [])
        self.assertEqual(a.get(f"{P}/richieste/{rid}", base_url=ENTE).status_code, 404)
        self.assertEqual(a.post(f"{P}/richieste/{rid}/approva", base_url=ENTE).status_code, 404)
        self.assertEqual(altro.post(f"{P}/richieste/{rid}/rifiuta", base_url=ENTE).status_code, 404)
        # gli argomenti mandati dal browser si ignorano: si esegue la richiesta salvata
        r = u.post(f"{P}/richieste/{rid}/approva", base_url=ENTE, json={"argomenti": {"titolo": "altro"}})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        v = r.get_json()
        self.assertEqual((v["stato"], v["esito"]["testo"]), ("eseguita", "ticket 17 creato"))
        self.assertEqual(self.finto.chiamate[prima:], [("crea_ticket", {"titolo": "Guasto UTA"})])
        self.assertEqual(u.post(f"{P}/richieste/{rid}/approva", base_url=ENTE).status_code, 409)
        self.assertEqual(len(self.finto.chiamate), prima + 1)
        self.assertEqual(u.get(f"{P}/richieste", base_url=ENTE).get_json()["richieste"], [])
        self.assertEqual([x["stato"] for x in u.get(f"{P}/richieste?tutte=1", base_url=ENTE).get_json()["richieste"]],
                         ["eseguita"])  # fmt: skip
        registro = self._db(lambda db: db.scalars(select(AuditLog).where(AuditLog.entita_id == rid)))
        self.assertEqual([x.azione for x in registro], ["IN_ATTESA", "APPROVATA", "ESEGUITA"])
        self.assertNotIn("Guasto UTA", json.dumps([x.dettaglio for x in registro]))

    def test_3_rifiuto_e_scadenza(self):
        self._client().post(f"{P}/server/{self.server_id}/strumenti/aggiorna", base_url=ENTE)
        prima = len(self.finto.chiamate)
        u = self._client("utente")
        rid = self._richiesta(titolo="da rifiutare")
        self.assertEqual(u.post(f"{P}/richieste/{rid}/rifiuta", base_url=ENTE).get_json()["stato"], "rifiutata")
        self.assertEqual(u.post(f"{P}/richieste/{rid}/approva", base_url=ENTE).status_code, 409)
        rid = self._richiesta(titolo="scade")

        async def invecchia(db):
            (await db.get(RichiestaScritturaMcp, rid)).scade_il = datetime.now() - timedelta(seconds=5)

        self._db(invecchia)
        r = u.post(f"{P}/richieste/{rid}/approva", base_url=ENTE)
        self.assertEqual(r.status_code, 409)
        self.assertIn("scaduta", r.get_json()["detail"])
        rid2 = self._richiesta(titolo="scade anche questa")

        async def invecchia2(db):
            (await db.get(RichiestaScritturaMcp, rid2)).scade_il = datetime.now() - timedelta(seconds=5)

        self._db(invecchia2)
        self.assertEqual(u.get(f"{P}/richieste", base_url=ENTE).get_json()["richieste"], [])  # scade all'elenco
        self.assertEqual(u.get(f"{P}/richieste/{rid2}", base_url=ENTE).get_json()["stato"], "scaduta")
        self.assertEqual(len(self.finto.chiamate), prima)


if __name__ == "__main__":
    unittest.main()
