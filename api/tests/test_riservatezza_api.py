"""Amministrazione → Riservatezza via HTTP (api/src/routers/riservatezza.py): stato della modalità
e dei modelli, modalità cambiata solo dall'amministratore (con l'audit), registro delle uscite
dell'ente con i filtri, prova del riconoscitore; Archivi → Server MCP con la scelta interno/esterno
e la prova di un server esterno scritta nel registro delle uscite (mai il contenuto).

    cd api/tests && python test_riservatezza_api.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

import httpx  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from aiuti_gruppi import abilita_tecnici  # noqa: E402
from auth import password as pw  # noqa: E402
from common.archivi.modelli import ServerMcp  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import AuditLog, Base, Ente, EnteDominio, Ruolo, User  # noqa: E402
from common.riservatezza import uscite  # noqa: E402
from common.riservatezza.modelli import UscitaRegistrata  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://riservatezza.example.it"
ALTRO = "http://altro.example.it"
P = "/api/v1/riservatezza"


class RiservatezzaApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                ente = Ente(codice="riservatezza", nome="Ente di prova", dati_json={}, moduli_json=[])
                altro = Ente(codice="altro", nome="Altro", dati_json={}, moduli_json=[])
                db.add_all([ente, altro])
                await db.flush()
                cls.ente_id, cls.altro_id = ente.id, altro.id
                db.add_all([EnteDominio(dominio="riservatezza.example.it", ente_id=ente.id),
                            EnteDominio(dominio="altro.example.it", ente_id=altro.id)])  # fmt: skip
                for username, ruoli, e in [("admin", [Ruolo.ADMIN], ente), ("tecnico", [], ente),
                                           ("ospite", [], ente)]:  # fmt: skip
                    db.add(User(ente_id=e.id, username=username, origine="LOCALE", nome_completo=username.title(),
                                password_hash=pw.calcola(PASSWORD), ruoli=ruoli))  # fmt: skip
                db.add(ServerMcp(codice="esterno", nome="Server esterno", url="https://mcp.esempio.com/mcp",
                                 attivo=True))  # fmt: skip
                await db.commit()
                # il tecnico ha la scheda Riservatezza (gruppo Tecnici); l'ospite resta nei Visitatori
                tecnico = await db.scalar(select(User).where(User.username == "tecnico"))
                from common import gruppi as G

                gruppi = await G.assicura_gruppi(db, cls.ente_id)
                await db.commit()
                await abilita_tecnici(db, ("amministrazione.riservatezza",))
                ospite = await db.scalar(select(User).where(User.username == "ospite"))
                G.assegna(ospite, gruppi["VISITATORI"])
                G.assegna(tecnico, gruppi["TECNICI"])
                amministratore = await db.scalar(select(User).where(User.username == "admin"))
                G.assegna(amministratore, gruppi["ADMIN"])  # abilita_tecnici mette tutti nei Tecnici
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False,
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
            chiave_cifratura="c" * 40,
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        uscite.reimposta_configurazione()
        cls.cartella.cleanup()

    def _client(self, username, base=ENTE):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=base, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _ok(self, r, codice=200):
        self.assertEqual(r.status_code, codice, r.get_data(as_text=True)[:500])
        return r.get_json()

    def _sql(self, funzione):
        async def esegui():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                risultato = await funzione(db)
                await db.commit()
            await motore.dispose()
            return risultato

        return asyncio.run(esegui())

    def test_stato_e_modalita_solo_admin(self):
        tecnico, admin = self._client("tecnico"), self._client("admin")
        s = self._ok(tecnico.get(P, base_url=ENTE))
        self.assertEqual((s["modalita"], s["scelta_dall_ente"], s["puo_modificare"]), ("bilanciata", False, False))
        self.assertEqual([m["codice"] for m in s["modalita_possibili"]], ["rigida", "bilanciata", "aperta"])
        self.assertEqual(s["modelli"]["interno"]["modello"], "prova")
        self.assertFalse(s["modelli"]["esterno"]["configurato"])
        self.assertNotIn("api_key", json.dumps(s))
        # la scheda non basta per cambiare la modalità: solo ADMIN
        self.assertEqual(tecnico.put(f"{P}/modalita", base_url=ENTE, json={"modalita": "aperta"}).status_code, 403)
        self.assertEqual(self._client("ospite").get(P, base_url=ENTE).status_code, 403)
        self.assertEqual(admin.put(f"{P}/modalita", base_url=ENTE, json={"modalita": "lasca"}).status_code, 422)
        s = self._ok(admin.put(f"{P}/modalita", base_url=ENTE, json={"modalita": "rigida"}))
        self.assertEqual((s["modalita"], s["scelta_dall_ente"], s["modificata_da"]), ("rigida", True, "admin"))
        audit = self._sql(lambda db: db.scalar(select(AuditLog).where(AuditLog.entita == "riservatezza",
                                                                 AuditLog.azione == "MODALITA")))
        self.assertEqual((audit.azione, audit.dettaglio), ("MODALITA", {"prima": None, "dopo": "rigida"}))
        self.assertEqual(self._ok(tecnico.get(P, base_url=ENTE))["modalita"], "rigida")
        self._ok(admin.put(f"{P}/modalita", base_url=ENTE, json={"modalita": "bilanciata"}))

    def test_registro_delle_uscite_dell_ente(self):
        async def righe(db):
            await db.execute(UscitaRegistrata.__table__.delete())
            for ente, esito, tipo in [(self.ente_id, "blocca", "LLM"), (self.ente_id, "consenti", "MCP"),
                                      (self.altro_id, "blocca", "LLM")]:  # fmt: skip
                db.add(UscitaRegistrata(ente_id=ente, tipo=tipo, destinazione="Servizio (esempio.com)", esito=esito,
                                        modalita="bilanciata", categorie=["EMAIL"], motivo="prova"))  # fmt: skip

        self._sql(righe)
        c = self._client("tecnico")
        tutte = self._ok(c.get(f"{P}/uscite", base_url=ENTE))["uscite"]
        self.assertEqual(len(tutte), 2)  # solo quelle dell'ente
        bloccate = self._ok(c.get(f"{P}/uscite?esito=blocca", base_url=ENTE))["uscite"]
        self.assertEqual([(u["tipo"], u["categorie"]) for u in bloccate], [("LLM", ["EMAIL"])])
        self.assertEqual(len(self._ok(c.get(f"{P}/uscite?tipo=MCP", base_url=ENTE))["uscite"]), 1)
        self.assertEqual(c.get(f"{P}/uscite?esito=altro", base_url=ENTE).status_code, 422)

    def test_prova_del_riconoscitore(self):
        r = self._ok(self._client("tecnico").post(f"{P}/prova", base_url=ENTE, json={
            "testo": "Documento strettamente riservato: scrivere a ufficio@esempio.it"}))
        self.assertEqual([x["categoria"] for x in r["rilevamenti"]], ["MARCATURA_RISERVATO", "EMAIL"])
        self.assertEqual(r["livello"], "RISERVATO")
        self.assertEqual(r["decisioni"]["aperta"]["esito"], "blocca")
        self.assertEqual(r["oscurato"], "[MARCATURA_RISERVATO]: scrivere a [EMAIL]")

    def test_pseudonimizzazione_interruttore_e_prova(self):
        tecnico, admin = self._client("tecnico"), self._client("admin")
        s = self._ok(tecnico.get(P, base_url=ENTE))["pseudonimi"]
        self.assertEqual((s["attiva"], s["scelta_dall_ente"], s["predefinita"], s["con_effetto"]), (True, False, True, False))
        self.assertEqual(tecnico.put(f"{P}/pseudonimi", base_url=ENTE, json={"attiva": False}).status_code, 403)
        self.assertEqual(admin.put(f"{P}/pseudonimi", base_url=ENTE, json={"attiva": "forse"}).status_code, 422)
        stato = self._ok(admin.put(f"{P}/pseudonimi", base_url=ENTE, json={"attiva": False}))
        self.assertEqual((stato["pseudonimi"]["attiva"], stato["pseudonimi"]["scelta_dall_ente"]), (False, True))
        # scegliere solo la pseudonimizzazione non fissa la modalità dell'ente
        self.assertEqual((stato["modalita"], stato["scelta_dall_ente"]), ("bilanciata", False))
        audit = self._sql(lambda db: db.scalar(select(AuditLog).where(AuditLog.azione == "PSEUDONIMI")))
        self.assertEqual(audit.dettaglio, {"prima": None, "dopo": False})
        stato = self._ok(admin.put(f"{P}/pseudonimi", base_url=ENTE, json={"attiva": None}))
        self.assertEqual((stato["pseudonimi"]["attiva"], stato["pseudonimi"]["scelta_dall_ente"]), (True, False))
        # prova: nulla si salva
        prima = self._sql(lambda db: db.scalar(select(func.count()).select_from(UscitaRegistrata)))
        r = self._ok(tecnico.post(f"{P}/prova-pseudonimi", base_url=ENTE, json={
            "testo": "Il sig. Mario Inventato e Anna Bianchi: scrivere a ufficio@esempio.it o a UFFICIO@esempio.it",
            "nomi": ["Anna Bianchi", " "]}))  # fmt: skip
        self.assertEqual(r["pseudonimizzato"], "Il sig. [PERSONA_01] e [PERSONA_02]: scrivere a [EMAIL_01] o a [EMAIL_01]")
        self.assertEqual(r["categorie"], {"PERSONA": 2, "EMAIL": 1})
        self.assertEqual(r["segnaposto"][0], {"segnaposto": "[PERSONA_01]", "valore": "Mario Inventato"})
        self.assertEqual(self._sql(lambda db: db.scalar(select(func.count()).select_from(UscitaRegistrata))), prima)
        self.assertEqual(self._client("ospite").post(f"{P}/prova-pseudonimi", base_url=ENTE,
                                                     json={"testo": "x"}).status_code, 403)  # fmt: skip

    def test_server_mcp_interno_esterno_e_registro(self):
        admin = self._client("admin")
        server = {s["codice"]: s for s in self._ok(admin.get("/api/v1/archivi/mcp", base_url=ENTE))["server"]}
        esterno = server["esterno"]
        self.assertTrue(esterno["esterno"])
        nuovo = self._ok(admin.post("/api/v1/archivi/mcp", base_url=ENTE, json={
            "codice": "locale", "nome": "Server locale", "url": "http://mcp-locale:8000/mcp"}), 201)
        self.assertTrue(nuovo["esterno"])  # predefinito: esterno
        self.assertFalse(self._ok(admin.put(f"/api/v1/archivi/mcp/{nuovo['id']}", base_url=ENTE,
                                            json={"esterno": False}))["esterno"])  # fmt: skip

        def finto(req: httpx.Request):
            m = json.loads(req.content) if req.content else {}
            if m.get("method") == "initialize":
                return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": {
                    "protocolVersion": "2025-06-18", "serverInfo": {"name": "prova"}}})  # fmt: skip
            if m.get("method") == "tools/list":
                return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": {"tools": []}})
            return httpx.Response(202)

        import routers.archivi as r_archivi

        self._sql(lambda db: db.execute(UscitaRegistrata.__table__.delete()))
        r_archivi._HTTP_MCP = httpx.AsyncClient(transport=httpx.MockTransport(finto))
        try:
            self.assertEqual(self._ok(admin.post(f"/api/v1/archivi/mcp/{esterno['id']}/prova", base_url=ENTE))
                             ["ultimo_esito"], "OK")  # fmt: skip
            self._ok(admin.post(f"/api/v1/archivi/mcp/{nuovo['id']}/prova", base_url=ENTE))
        finally:
            r_archivi._HTTP_MCP = None
        righe = self._sql(lambda db: db.scalars(select(UscitaRegistrata)))
        righe = list(righe)
        # solo il server esterno è un'uscita registrata
        self.assertEqual([(u.tipo, u.esito, u.utente, u.destinazione) for u in righe],
                         [("MCP", "consenti", "admin", "Server MCP Server esterno (mcp.esempio.com)")])  # fmt: skip


if __name__ == "__main__":
    unittest.main()
