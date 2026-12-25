"""Configurazione delle voci del menu via HTTP (api/src/routers/configurazione.py): utente normale
(solo le voci che vede, senza dettagli) e ADMIN (tutte, con cosa manca e dove); nessun valore di
impostazioni o segreti nella risposta; memoria di 60 secondi e «aggiorna».
    cd api/tests && python test_configurazione_voci_api.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.archivi.modelli import ServerMcp  # noqa: E402
from common.cifratura import cifra  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, GruppoVoce, Ruolo, User  # noqa: E402
from common.rag import cifra as cifra_rag  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://config.example.it"
P = "/api/v1/configurazione/voci"
SEGRETO = "chiave-di-prova-dei-segreti"
CHIAVE_RAG = "rag-segretissima"
CHIAVE_MCP = "mcp-segretissima"
AMBIENTE = ("VISURA_URL", "VISURA_API_URL", "PATRIMONIO_CATASTO_WFS", "AURA_ARCHIVIO_CONTRATTI")


class ConfigurazioneVociApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app
        from routers import configurazione as r

        cls.r = r
        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        cls.ambiente = {k: os.environ.get(k) for k in AMBIENTE}
        for k in AMBIENTE:
            os.environ.pop(k, None)
        # niente visure, cartella CONTRATTI assente
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(Path(cls.cartella.name) / "CONTRATTI")

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[],
                            rag_json={"url": "http://rag.prova", "chiave_cifrata": cifra_rag(CHIAVE_RAG, SEGRETO)})
                db.add(ente)
                await db.flush()
                ente_id = ente.id
                db.add(EnteDominio(dominio="config.example.it", ente_id=ente_id))
                for nome, ruoli in (("admin", [Ruolo.ADMIN]), ("utente", [Ruolo.REDATTORE])):
                    db.add(User(ente_id=ente_id, username=nome, origine="LOCALE",
                                password_hash=pw.calcola(PASSWORD), ruoli=ruoli))  # fmt: skip
                db.add(ServerMcp(codice="zornade", nome="Zornade", url="http://mcp.prova/mcp", intestazione="x-api-key",
                                 segreto_cifrato=cifra(CHIAVE_MCP, SEGRETO), attivo=False))
                await db.commit()
                # utente: Tecnici con Usa su Atti, Mostra su Archivi, il resto Inattivo
                u = await db.scalar(select(User).where(User.username == "utente"))
                tecnici = (await G.assicura_gruppi(db, ente_id))["TECNICI"]
                for voce in G.FOGLIE:
                    permesso = G.USA if voce.startswith("atti.") else G.MOSTRA if voce.startswith("archivi.") else G.INATTIVO
                    gv = await db.get(GruppoVoce, (tecnici.id, voce))
                    gv.permesso = permesso
                G.assegna(u, tecnici)
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False,
            llm_provider="openai_compatibile", llm_base_url="http://gateway.prova/v1", llm_model="modello-prova",
            llm_api_key="chiave-llm-segreta", archivio_dir=cls.cartella.name, chiave_cifratura=SEGRETO,
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        for k, v in cls.ambiente.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cls.cartella.cleanup()

    def setUp(self):
        self.r._CACHE.clear()

    def _client(self, username):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _voci(self, c, aggiorna=False):
        r = c.get(P + ("?aggiorna=1" if aggiorna else ""), base_url=ENTE)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def test_1_amministratore(self):
        dati = self._voci(self._client("admin"))
        self.assertTrue(dati["amministratore"])
        v = dati["voci"]
        self.assertEqual(set(v), set(G.VOCI))
        self.assertFalse(v["patrimonio.visure"]["configurata"])
        self.assertEqual(v["patrimonio.visure"]["mancanti"],
                         [{"cosa": "Servizio delle visure catastali",
                           "dove": "file .env del server: VISURA_URL (profilo «visure» di docker compose)"}])  # fmt: skip
        self.assertTrue(v["atti.miei_atti"]["configurata"])  # le bozze si scrivono anche senza CONTRATTI
        self.assertTrue(v["atti.miei_atti"]["limitata"])  # cartella CONTRATTI assente: solo segnalata
        self.assertIn("CONTRATTI", json.dumps(v["atti.miei_atti"]["limitazioni"]))
        self.assertFalse(v["archivi.server_mcp"]["configurata"])  # Zornade non attivo
        self.assertFalse(v["amministrazione.posta"]["configurata"])
        self.assertTrue(v["amministrazione.rag"]["configurata"])
        self.assertTrue(v["atti.assistente"]["configurata"])
        self.assertEqual(v["atti.assistente"]["limitazioni"], [])
        self.assertTrue(v["archivi.popola"]["configurata"])  # Zornade con indirizzo e chiave
        self.assertTrue(v["amministrazione.riservatezza"]["configurata"])
        testo = json.dumps(dati)
        for valore in (CHIAVE_RAG, CHIAVE_MCP, SEGRETO, "chiave-llm-segreta", "rag.prova", "mcp.prova", "gateway.prova",
                       self.cartella.name):
            self.assertNotIn(valore, testo)

    def test_2_utente_normale(self):
        dati = self._voci(self._client("utente"))
        self.assertFalse(dati["amministratore"])
        v = dati["voci"]
        # solo le voci che vede (Atti con Usa, Archivi con Mostra; AURA-Home è di tutti), principali comprese
        self.assertEqual({k.split(".")[0] for k in v}, {"atti", "archivi", "home"})
        self.assertIn("atti", v)
        self.assertNotIn("amministrazione.posta", v)
        # senza dettagli
        self.assertEqual(v["atti.miei_atti"], {"configurata": True, "limitata": True})
        self.assertNotIn("mancanti", json.dumps(dati))

    def test_3_memoria_e_aggiorna(self):
        c = self._client("admin")
        self.assertTrue(self._voci(c)["voci"]["atti.miei_atti"]["limitata"])
        cartella = Path(os.environ["AURA_ARCHIVIO_CONTRATTI"])
        cartella.mkdir()
        try:
            self.assertTrue(self._voci(c)["voci"]["atti.miei_atti"]["limitata"])  # dalla memoria
            self.assertFalse(self._voci(c, aggiorna=True)["voci"]["atti.miei_atti"]["limitata"])
        finally:
            cartella.rmdir()

    def test_3b_servizio_visure_con_visura_url(self):
        """20/12/2026: il servizio visure-sister si raggiunge con VISURA_URL (prima si cercava solo VISURA_API_URL)."""
        c = self._client("admin")
        os.environ["VISURA_URL"] = "http://visure:8000"
        try:
            self.assertTrue(self._voci(c, aggiorna=True)["voci"]["patrimonio.visure"]["configurata"])
        finally:
            os.environ.pop("VISURA_URL", None)
        self.assertFalse(self._voci(c, aggiorna=True)["voci"]["patrimonio.visure"]["configurata"])

    def test_4_senza_accesso(self):
        self.assertEqual(self.app.test_client().get(P, base_url=ENTE).status_code, 401)


if __name__ == "__main__":
    unittest.main()
