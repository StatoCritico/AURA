"""RAG degli archivi come server MCP nell'assistente via HTTP (progettazione/aura_rag_mcp.md): informazioni
(`rag_archivi`), domanda con «Integra con il RAG» senza documenti caricati (passaggi degli archivi nel prompt,
fonti con `origine: archivio`, citazioni verificate sui passaggi), server spento o che non risponde (avviso,
risposta senza archivi). Il server è mcp-rag con l'adattatore «memoria», chiamato in memoria.
    cd api/tests && python test_rag_archivi_api.py
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

import httpx  # noqa: E402
from sqlalchemy import update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from aiuti_gruppi import usa_ovunque  # noqa: E402
from common.archivi.modelli import ServerMcp  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Modulo, Ruolo, User  # noqa: E402
from common.rag_archivi import adattatori as AD  # noqa: E402
from common.rag_archivi import sorgente as RA  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://assistente.example.it"
DOCUMENTI = [{"archivio": "atti", "id": "d1", "nome": "Delibera_45.pdf", "sezioni": [
    "Premesse.", "La manutenzione degli impianti termici è affidata con canone annuo di 120.000 euro."]}]  # fmt: skip


def _servizio_rag():
    spec = importlib.util.spec_from_file_location("servizio_mcp_rag", RADICE / "mcp-rag" / "src" / "servizio.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class LlmFinto:
    provider = "ollama"

    def __init__(self):
        self.ricevuti: list[list[dict]] = []
        self.risposta = "Il canone è di 120.000 euro [Delibera_45.pdf, parte 2: «canone annuo di 120.000 euro»]."

    async def conversa(self, messaggi: list[dict], sistema=None) -> str:
        self.ricevuti.append(messaggi)
        return self.risposta

    async def close(self) -> None:
        pass


class ServerRagFinto:
    """Trasporto httpx che passa i messaggi JSON-RPC al servizio mcp-rag (nessun socket, nessun ciclo)."""

    def __init__(self, ente="provincia", guasto=False):
        SV = _servizio_rag()
        conf = SV.Configurazione(adattatore="memoria", ente=ente)
        conf._adattatore, conf._chiave_adattatore = AD.crea("memoria", documenti=DOCUMENTI), ("memoria", "")
        self.servizio = SV.Servizio(conf)
        self.guasto = guasto
        self.chiamate: list[str] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.guasto:
            return httpx.Response(502)
        messaggio = json.loads(request.content)
        if messaggio.get("method") == "tools/call":
            self.chiamate.append(messaggio["params"]["name"])
        risposta = await self.servizio.gestisci(messaggio)
        return httpx.Response(202) if risposta is None else httpx.Response(200, json=risposta)


class RagArchiviApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="provincia", nome="Provincia", dati_json={}, moduli_json=[Modulo.ASSISTENTE])
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio="assistente.example.it", ente_id=ente.id))
                db.add(User(ente_id=ente.id, username="utente", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                            ruoli=[Ruolo.REDATTORE]))  # fmt: skip
                db.add(ServerMcp(codice="rag", nome="RAG degli archivi", url="http://mcp-rag:8000/mcp", attivo=True,
                                 predefinito=True, esterno=False))  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        asyncio.run(usa_ovunque(url))
        settings = Settings(
            secondo_fattore_amministratori=False, _env_file=None, database_url=url, jwt_secret="x" * 40,
            cookie_secure=False, llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
            chiave_cifratura="segreto-di-prova", rag_mcp_timeout=5,
        )  # fmt: skip
        cls.app = create_app(settings)
        cls.url = url

    @classmethod
    def tearDownClass(cls):
        RA._HTTP = None
        cls.cartella.cleanup()

    def setUp(self):
        self.llm = LlmFinto()
        self.app.state.llm = self.llm
        self.server = ServerRagFinto()
        RA._HTTP = httpx.AsyncClient(transport=httpx.MockTransport(self.server))
        self._attivo(True)

    def _attivo(self, valore: bool):
        async def cambia():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                await c.execute(update(ServerMcp).where(ServerMcp.codice == "rag").values(attivo=valore))
            await motore.dispose()

        asyncio.run(cambia())

    def _client(self):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "utente", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _domanda(self, c, rag=True):
        return c.post("/api/v1/assistente/messaggi", base_url=ENTE, json={
            "messaggi": [{"role": "user", "content": "Quanto costa la manutenzione degli impianti termici?"}],
            "fonti": {"rag": rag}})  # fmt: skip

    def test_informazioni(self):
        c = self._client()
        info = c.get("/api/v1/assistente", base_url=ENTE).get_json()
        self.assertTrue(info["rag_archivi"])
        self.assertEqual(info["formati_documenti"], [])  # nessun Collegamento al RAG: niente documenti caricati
        self._attivo(False)
        self.assertFalse(c.get("/api/v1/assistente", base_url=ENTE).get_json()["rag_archivi"])

    def test_domanda_con_gli_archivi(self):
        c = self._client()
        r = self._domanda(c)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        dati = r.get_json()
        prompt = self.llm.ricevuti[-1][-1]["content"]
        self.assertIn("<<< Delibera_45.pdf, parte 2 >>>", prompt)
        self.assertIn("canone annuo", prompt)
        self.assertEqual(self.server.chiamate, ["cerca_passaggi"])
        self.assertEqual(dati["fonti"], [{"documento": "Delibera_45.pdf", "parte": 2, "id": "archivio:atti:d1",
                                          "origine": "archivio", "archivio": "atti"}])  # fmt: skip
        self.assertEqual(dati["citazioni"][0]["esito"], "verificata")
        self.assertNotIn("avvisi", dati)

    def test_senza_integra_rag_o_server(self):
        c = self._client()
        dati = self._domanda(c, rag=False).get_json()
        self.assertEqual(dati, {"testo": self.llm.risposta})
        self.assertEqual(self.server.chiamate, [])
        self._attivo(False)
        dati = self._domanda(c).get_json()
        self.assertEqual(dati, {"testo": self.llm.risposta})

    def test_server_che_non_risponde(self):
        RA._HTTP = httpx.AsyncClient(transport=httpx.MockTransport(ServerRagFinto(guasto=True)))
        dati = self._domanda(self._client()).get_json()
        self.assertEqual(dati["testo"], self.llm.risposta)
        self.assertIn("non ha dato passaggi", dati["avvisi"][0])
        prompt = self.llm.ricevuti[-1][-1]["content"]
        self.assertNotIn("Delibera_45.pdf", prompt)

    def test_server_di_un_altro_ente(self):
        RA._HTTP = httpx.AsyncClient(transport=httpx.MockTransport(ServerRagFinto(ente="altro")))
        dati = self._domanda(self._client()).get_json()
        self.assertIn("risponde per l'ente «altro»", dati["avvisi"][0])


if __name__ == "__main__":
    unittest.main()
