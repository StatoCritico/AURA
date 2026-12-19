"""AURA come server MCP (api/src/routers/mcp.py, api/src/strumenti_mcp.py): chiavi personali (mostrate una
volta, impronta, revoca, ADMIN per gli altri), protocollo (initialize, notifiche, tools/list, tools/call),
permessi dei gruppi sugli strumenti, ambito di «I miei atti», registro e limite delle chiamate, fonti
esterne con risposte registrate (fixture) e «fonte non raggiunta», prova con common/mcp_client.prova.
    cd api/tests && python test_mcp_api.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

import httpx  # noqa: E402
from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common import mcp_client  # noqa: E402
from common.config import Settings  # noqa: E402
from common.fonti_esterne import rete as rete_fonti  # noqa: E402
from common.mcp_server.modelli import ChiamataMcp, ChiaveMcp  # noqa: E402
from common.models import (  # noqa: E402
    Base, Bozza, Ente, EnteDominio, GruppoVoce, ModelloAtto, NormaArticoloVersione, NormaAtto, Ruolo, User,
)
from common.normattiva import NormattivaError  # noqa: E402
from common.nocobase import prova  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://mcp.example.it"
ALTRO = "http://altro.example.it"
P = "/api/v1/mcp"
FIXTURE = RADICE / "common" / "tests" / "fixture_fonti"
URN = "urn:nir:stato:decreto.legislativo:2023-03-31;36"


class NormattivaFinta:
    """Nessuna rete: ciò che non è nella libreria non si trova."""

    async def articolo(self, *a, **k):
        raise NormattivaError("Normattiva non raggiungibile nei test")

    async def close(self):
        pass


def fixture(nome: str) -> bytes:
    return (FIXTURE / nome).read_bytes()


class McpApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=["redazione"])
                altro = Ente(codice="altro", nome="Altro ente", dati_json={}, moduli_json=["redazione"])
                db.add_all([ente, altro])
                await db.flush()
                cls.ente_id = ente.id
                db.add(EnteDominio(dominio="mcp.example.it", ente_id=ente.id))
                db.add(EnteDominio(dominio="altro.example.it", ente_id=altro.id))
                gruppi = await G.assicura_gruppi(db, ente.id)
                await db.flush()
                utenti = {}
                for nome, gruppo, email in (("admin", "ADMIN", None), ("rup", "RUP", "paolo.bianco@ausl.example.it"),
                                            ("tecnico", "TECNICI", None), ("ospite", "VISITATORI", None)):
                    u = User(ente_id=ente.id, username=nome, origine="LOCALE", email=email,
                             password_hash=pw.calcola(PASSWORD), ruoli=[])
                    G.assegna(u, gruppi[gruppo])
                    db.add(u)
                    utenti[nome] = u
                await db.flush()
                cls.utenti = {k: u.id for k, u in utenti.items()}
                # Visitatori: tutto inattivo tranne Strumenti (calcoli)
                await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi["VISITATORI"].id,
                                                          ~GruppoVoce.voce.like("strumenti%"))
                                 .values(permesso="inattivo"))
                # libreria: art. 50 del d.lgs. 36/2023 (comma 1, lettere a e b)
                db.add(NormaAtto(urn=URN, denominazione="DECRETO LEGISLATIVO", data_provvedimento=date(2023, 3, 31),
                                 numero="36", titolo="Codice dei contratti pubblici",
                                 citazione="D.Lgs. 31 marzo 2023, n. 36"))
                db.add(NormaArticoloVersione(
                    urn_atto=URN, articolo="50", rubrica="Procedure per l'affidamento",
                    vigenza_inizio=date(2025, 1, 1), vigenza_fine=None, testo_html="<p>art. 50</p>", hash_testo="x",
                    struttura_json={"commi": [{"numero": "1", "testo": "Le stazioni appaltanti procedono: a) affidamento "
                                                                       "diretto lavori; b) affidamento diretto servizi",
                                               "alinea": "Le stazioni appaltanti procedono:",
                                               "lettere": [{"lettera": "a", "testo": "affidamento diretto lavori"},
                                                           {"lettera": "b", "testo": "affidamento diretto servizi"}]}]}))
                db.add(ModelloAtto(id="m1", ente_id=ente.id, codice="det", titolo="Determina", provvedimento="det",
                                   tipologia_atto="DET", definizione_json={}, sorgente=""))
                # atti del contratto 25L07 (id 1, RUP Paolo Bianco)
                for i, autore in enumerate(("tecnico", "admin", "rup")):
                    db.add(Bozza(ente_id=ente.id, owner_id=utenti[autore].id, modello_id="m1", contratto_id="1",
                                 oggetto=f"Atto {i} di {autore}", tipologia_atto="DET"))
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=2,
            rabbitmq_url="amqp://nessuno:nessuno@127.0.0.1:1/", chiave_cifratura="chiave-di-prova-dei-segreti",
            mcp_limite_chiamate=20, mcp_finestra_minuti=15,
        )  # fmt: skip
        cls.app = create_app(settings, normattiva=NormattivaFinta())
        cls.chiavi: dict[str, str] = {}

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    # --- aiuti -------------------------------------------------------------------------------------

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

    def _chiave(self, username: str) -> str:
        if username not in self.chiavi:
            r = self._client(username).post(f"{P}/chiavi", base_url=ENTE, json={"nome": "prova"})
            self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
            self.chiavi[username] = r.get_json()["chiave"]
        return self.chiavi[username]

    def _rpc(self, chiave: str | None, metodo: str, parametri: dict | None = None, id_=1, base_url=ENTE):
        corpo = {"jsonrpc": "2.0", "method": metodo, "params": parametri or {}}
        if id_ is not None:
            corpo["id"] = id_
        intestazioni = {"Authorization": f"Bearer {chiave}"} if chiave else {}
        return self.app.test_client().post(P, base_url=base_url, json=corpo, headers=intestazioni)

    def _strumento(self, chiave: str, nome: str, argomenti: dict) -> dict:
        r = self._rpc(chiave, "tools/call", {"name": nome, "arguments": argomenti})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        risultato = r.get_json()["result"]
        self.assertEqual(json.loads(risultato["content"][0]["text"]), risultato["structuredContent"])
        return risultato

    # --- chiavi ------------------------------------------------------------------------------------

    def test_1_chiavi(self):
        c = self._client("tecnico")
        r = c.post(f"{P}/chiavi", base_url=ENTE, json={"nome": "LibreChat"})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        nuova = r.get_json()
        valore = nuova["chiave"]
        self.assertTrue(valore.startswith("aura_mcp_") and len(valore) > 40)
        self.assertTrue(nuova["indirizzo"].endswith("/api/v1/mcp"))
        elenco = c.get(f"{P}/chiavi", base_url=ENTE).get_json()["chiavi"]
        self.assertEqual([k["nome"] for k in elenco], ["LibreChat"])
        self.assertNotIn("chiave", elenco[0])
        self.assertNotIn(valore, json.dumps(elenco))
        # nel database c'è solo l'impronta
        riga = self._db(lambda db: db.scalar(select(ChiaveMcp).where(ChiaveMcp.id == nuova["id"])))
        self.assertNotEqual(riga.impronta, valore)
        self.assertEqual(len(riga.impronta), 64)
        # chiavi di altri: solo l'ADMIN
        self.assertEqual(c.post(f"{P}/chiavi", base_url=ENTE, json={"nome": "x", "utente_id": self.utenti["rup"]})
                         .status_code, 403)
        admin = self._client("admin")
        r = admin.post(f"{P}/chiavi", base_url=ENTE, json={"nome": "per il RUP", "utente_id": self.utenti["rup"]})
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.get_json()["creata_da_admin"])
        self.assertEqual(len(admin.get(f"{P}/chiavi?utente_id={self.utenti['rup']}", base_url=ENTE)
                             .get_json()["chiavi"]), 1)
        # funziona, poi si revoca e non funziona più
        self.assertEqual(self._rpc(valore, "ping").status_code, 200)
        self.assertEqual(c.delete(f"{P}/chiavi/{nuova['id']}", base_url=ENTE).status_code, 204)
        r = self._rpc(valore, "ping")
        self.assertEqual(r.status_code, 401)
        self.assertIn("Bearer", r.headers["WWW-Authenticate"])
        self.assertFalse(c.get(f"{P}/chiavi", base_url=ENTE).get_json()["chiavi"][0]["attiva"])

    def test_2_protocollo(self):
        k = self._chiave("admin")
        self.assertEqual(self._rpc(None, "ping").status_code, 401)
        self.assertEqual(self._rpc("aura_mcp_" + "x" * 43, "ping").status_code, 401)
        # il token di sessione dell'app non vale
        c = self._client("admin")
        self.assertEqual(c.post(P, base_url=ENTE, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code, 401)
        r = self._rpc(k, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                        "clientInfo": {"name": "prova", "version": "1"}})
        self.assertEqual(r.status_code, 200)
        init = r.get_json()["result"]
        self.assertEqual(init["protocolVersion"], "2025-06-18")
        self.assertIn("tools", init["capabilities"])
        self.assertEqual(init["serverInfo"]["name"], "aura")
        self.assertNotIn("Mcp-Session-Id", r.headers)
        # versione sconosciuta: la nostra
        r = self._rpc(k, "initialize", {"protocolVersion": "1999-01-01"})
        self.assertEqual(r.get_json()["result"]["protocolVersion"], "2025-06-18")
        # notifica: 202 senza corpo
        r = self._rpc(k, "notifications/initialized", id_=None)
        self.assertEqual((r.status_code, r.data), (202, b""))
        self.assertEqual(self._rpc(k, "metodo/inesistente").get_json()["error"]["code"], -32601)
        r = self.app.test_client().post(P, base_url=ENTE, data="{non json", content_type="application/json",
                                        headers={"Authorization": f"Bearer {k}"})
        self.assertEqual(r.get_json()["error"]["code"], -32700)
        self.assertEqual(self.app.test_client().get(P, base_url=ENTE).status_code, 405)
        # intestazione di versione non supportata
        r = self.app.test_client().post(P, base_url=ENTE, json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
                                        headers={"Authorization": f"Bearer {k}", "MCP-Protocol-Version": "2000-01-01"})
        self.assertEqual(r.status_code, 400)
        # Origin di un altro sito: rifiutata (DNS rebinding)
        r = self.app.test_client().post(P, base_url=ENTE, json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
                                        headers={"Authorization": f"Bearer {k}", "Origin": "https://cattivo.example"})
        self.assertEqual(r.status_code, 403)
        # più messaggi insieme
        r = self.app.test_client().post(P, base_url=ENTE, headers={"Authorization": f"Bearer {k}"}, json=[
            {"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"}])
        self.assertEqual([x["id"] for x in r.get_json()], [1, 2])
        # dal nome interno (es. http://api:8000) la chiave vale; dal dominio di un altro ente no
        self.assertEqual(self._rpc(k, "ping", base_url="http://api:8000").status_code, 200)
        self.assertEqual(self._rpc(k, "ping", base_url=ALTRO).status_code, 401)

    def test_3_strumenti_per_gruppo(self):
        nomi = lambda u: {t["name"] for t in self._rpc(self._chiave(u), "tools/list").get_json()["result"]["tools"]}  # noqa: E731
        tutti = nomi("admin")
        self.assertEqual(tutti, {"articolo_vigente", "verifica_riferimento", "cerca_sedi", "sede", "contratto",
                                 "atti_del_contratto", "calcola_termine", "revisione_prezzi", "energia_fasce",
                                 "converti_gas", "converti", "eurlex_atto", "eurlex_cerca",
                                 "giustizia_amministrativa_cerca"})
        self.assertEqual(nomi("rup"), tutti)
        # Visitatori: solo Strumenti → solo i calcoli
        self.assertEqual(nomi("ospite"), {"calcola_termine", "revisione_prezzi", "energia_fasce", "converti_gas",
                                          "converti"})
        strumento = self._rpc(self._chiave("admin"), "tools/list").get_json()["result"]["tools"][0]
        self.assertTrue(strumento["annotations"]["readOnlyHint"])
        self.assertEqual(strumento["inputSchema"]["type"], "object")
        # chi non vede la voce non usa lo strumento (e la chiamata si registra come NEGATO)
        r = self._strumento(self._chiave("ospite"), "sede", {"codice": "1RAV"})
        self.assertTrue(r["isError"])
        esiti = self._db(lambda db: db.scalars(select(ChiamataMcp.esito).where(
            ChiamataMcp.user_id == self.utenti["ospite"], ChiamataMcp.strumento == "sede")))
        self.assertEqual(list(esiti), ["NEGATO"])
        # strumento sconosciuto: errore di protocollo
        r = self._rpc(self._chiave("admin"), "tools/call", {"name": "cancella_tutto", "arguments": {}})
        self.assertEqual(r.get_json()["error"]["code"], -32602)
        # parametri sbagliati: risultato con isError
        r = self._strumento(self._chiave("admin"), "sede", {"codice": 12})
        self.assertTrue(r["isError"])
        self.assertIn("codice", r["structuredContent"]["errore"])
        # info per l'interfaccia: gli strumenti dell'utente collegato
        info = self._client("ospite").get(f"{P}/info", base_url=ENTE).get_json()
        self.assertEqual(len(info["strumenti"]), 5)
        self.assertEqual(info["limite"], {"chiamate": 20, "minuti": 15})

    def test_4_libreria(self):
        k = self._chiave("rup")
        r = self._strumento(k, "articolo_vigente", {"urn": f"{URN}~art50", "data": "2026-12-06"})
        self.assertFalse(r["isError"], r)
        d = r["structuredContent"]
        self.assertEqual((d["articolo"], d["vigenza_inizio"], d["abrogato"]), ("50", "2025-01-01", False))
        self.assertIn("affidamento diretto lavori", d["testo"])
        self.assertEqual(d["fonte"]["licenza"], "CC BY 4.0")
        self.assertIn("data_ora", d)
        self.assertTrue(d["link"].startswith("https://www.normattiva.it/uri-res/N2Ls?"))
        # dagli estremi, con comma e lettera
        d = self._strumento(k, "articolo_vigente", {"estremi": "art. 50, comma 1, lett. b) del d.lgs. 31 marzo 2023, "
                                                               "n. 36"})["structuredContent"]
        self.assertEqual((d["comma"], d["lettera"]), ("1", "b"))
        self.assertIn("affidamento diretto servizi", d["testo"])
        # comma inesistente; norma assente e Normattiva non raggiunta: esito dichiarato
        self.assertTrue(self._strumento(k, "articolo_vigente", {"urn": f"{URN}~art50", "comma": "9"})["isError"])
        r = self._strumento(k, "articolo_vigente", {"urn": f"{URN}~art51"})
        self.assertTrue(r["isError"])
        self.assertIn("Normattiva non raggiunta", r["structuredContent"]["errore"])
        # verifica formale
        d = self._strumento(k, "verifica_riferimento", {
            "testo": "visto l'art. 50, comma 1, lett. b), del d.lgs. 31 marzo 2023, n. 36 e l'art. 50, comma 4, "
                     "del medesimo decreto", "data": "2026-12-06"})["structuredContent"]
        esiti = [x["esito"] for x in d["riferimenti"]]
        self.assertIn("VIGENTE", esiti)
        self.assertEqual(d["fonte"]["nome"], "Normattiva (libreria normativa di AURA)")

    def test_5_patrimonio_contratti_atti(self):
        k = self._chiave("rup")
        d = self._strumento(k, "cerca_sedi", {"testo": "ospedale"})["structuredContent"]
        self.assertIn("1RAV", [s["codice"] for s in d["sedi"]])
        self.assertIn("data_ora", d)
        d = self._strumento(k, "cerca_sedi", {"testo": "", "comune": "Cesena"})["structuredContent"]
        self.assertEqual([s["codice"] for s in d["sedi"]], ["4CCE"])
        d = self._strumento(k, "sede", {"codice": "1rav"})["structuredContent"]
        self.assertEqual(d["sede"]["codice"], "1RAV")
        self.assertEqual(sorted(p["codice"] for p in d["padiglioni"]), ["1RAV001", "1RAV002"])
        self.assertTrue(self._strumento(k, "sede", {"codice": "9ZZZ"})["isError"])
        d = self._strumento(k, "contratto", {"codice": "25L07"})["structuredContent"]["contratto"]
        self.assertEqual((d["codice"], d["rup"]), ("25L07", "Paolo Bianco"))
        self.assertNotIn("uuid", d)
        # atti: il RUP vede gli atti dei suoi contratti, il tecnico solo i propri, l'admin tutti
        atti = lambda u: [a["oggetto"] for a in self._strumento(  # noqa: E731
            self._chiave(u), "atti_del_contratto", {"codice": "25L07"})["structuredContent"]["atti"]]
        self.assertEqual(len(atti("rup")), 3)
        self.assertEqual(atti("tecnico"), ["Atto 0 di tecnico"])
        self.assertEqual(len(atti("admin")), 3)

    def test_6_calcoli(self):
        k = self._chiave("ospite")
        d = self._strumento(k, "calcola_termine", {"data_inizio": "2026-09-24", "giorni": 10})["structuredContent"]
        self.assertEqual(d["valore"], "2026-10-05")  # 4/10 domenica e San Francesco
        self.assertIn("calcolo di supporto", d["avvertenza"].lower())
        d = self._strumento(k, "revisione_prezzi", {"importo": 100000, "indice_base": 100,
                                                    "indice_corrente": 110})["structuredContent"]
        self.assertEqual(d["valore"], "6300.00")
        d = self._strumento(k, "energia_fasce", {"serie": [{"data_ora": "2026-12-07T08:00", "valore": 1}]})
        self.assertEqual(d["structuredContent"]["valore"]["F1"], "1")
        d = self._strumento(k, "converti_gas", {"pcs_kwh_per_smc": 10.5, "smc": 100})["structuredContent"]
        self.assertEqual(d["valore"], "1050")
        self.assertTrue(self._strumento(k, "converti_gas", {"pcs_kwh_per_smc": 10.5})["isError"])

    def test_7_fonti_esterne(self):
        import strumenti_mcp

        chiamate = []

        def risposte(richiesta: httpx.Request) -> httpx.Response:
            chiamate.append(str(richiesta.url))
            if richiesta.url.host == "publications.europa.eu":
                q = richiesta.url.params["query"]
                nome = "eurlex_atto_32016R0679.json" if "32016R0679" in q else "eurlex_cerca_appalti_dir.json"
                if "32099R9999" in q:
                    return httpx.Response(200, json={"head": {"vars": []}, "results": {"bindings": []}})
                return httpx.Response(200, content=fixture(nome), headers={"Content-Type": "application/json"})
            if richiesta.url.path.endswith("package_show"):
                return httpx.Response(200, content=fixture("openga_package_tar_er_bo.json"))
            if richiesta.url.path.endswith("datastore_search"):
                return httpx.Response(200, content=fixture("openga_datastore_2023.json"))
            return httpx.Response(404)

        k = self._chiave("rup")
        with mock.patch("common.trasparenza.rete._host_pubblico", return_value=True), \
                mock.patch.object(rete_fonti, "PAUSA", 0):
            strumenti_mcp.HTTP_FONTI = httpx.AsyncClient(transport=httpx.MockTransport(risposte))
            try:
                d = self._strumento(k, "eurlex_atto", {"celex": "32016R0679"})["structuredContent"]
                self.assertTrue(d["trovato"])
                self.assertEqual(d["atto"]["eli"], "http://data.europa.eu/eli/reg/2016/679/oj")
                self.assertTrue(d["atto"]["in_vigore"])
                self.assertIn("Regolamento (UE) 2016/679", d["atto"]["titolo"])
                self.assertIn("EUR-Lex", d["fonte"]["nome"])
                self.assertFalse(self._strumento(k, "eurlex_atto", {"celex": "32099R9999"})["structuredContent"]
                                 ["trovato"])
                self.assertTrue(self._strumento(k, "eurlex_atto", {"celex": "x' } DROP"})["isError"])
                d = self._strumento(k, "eurlex_cerca", {"testo": "appalti pubblici", "tipo": "direttiva"})
                self.assertEqual(len(d["structuredContent"]["atti"]), 3)
                d = self._strumento(k, "giustizia_amministrativa_cerca", {"testo": "appalto manutenzione",
                                                                          "anno": 2023, "sede": "bologna"})
                p = d["structuredContent"]["provvedimenti"]
                self.assertEqual((p[0]["numero"], p[0]["sede"]), ("432/2023", "TAR EMILIA-ROMAGNA - BOLOGNA"))
                self.assertEqual(d["structuredContent"]["fonte"]["licenza"], "CC BY 4.0")

                # fonte che non risponde: due tentativi, poi «fonte non raggiunta», nessun risultato
                def muta(richiesta):
                    chiamate.append("muta")
                    raise httpx.ConnectTimeout("nessuna risposta", request=richiesta)

                strumenti_mcp.HTTP_FONTI = httpx.AsyncClient(transport=httpx.MockTransport(muta))
                chiamate.clear()
                r = self._strumento(k, "eurlex_atto", {"celex": "32016R0679"})
                self.assertTrue(r["isError"])
                self.assertIn("non raggiunta", r["structuredContent"]["errore"])
                self.assertEqual(chiamate, ["muta", "muta"])
                esito = self._db(lambda db: db.scalar(select(ChiamataMcp.esito).where(
                    ChiamataMcp.strumento == "eurlex_atto").order_by(ChiamataMcp.id.desc())))
                self.assertEqual(esito, "NON_RAGGIUNTA")
            finally:
                strumenti_mcp.HTTP_FONTI = None

    def test_8_registro_e_limite(self):
        admin = self._client("admin")
        k = admin.post(f"{P}/chiavi", base_url=ENTE, json={"nome": "limite"}).get_json()["chiave"]
        for _ in range(20):
            self._strumento(k, "converti", {"valore": 1, "coefficiente": 2, "unita_da": "a", "unita_a": "b"})
        r = self._rpc(k, "tools/call", {"name": "converti", "arguments": {}})
        self.assertEqual(r.status_code, 429)
        self.assertIn("Retry-After", r.headers)
        # handshake e tools/list non contano
        self.assertEqual(self._rpc(k, "tools/list").status_code, 200)
        registro = admin.get(f"{P}/chiamate", base_url=ENTE).get_json()["chiamate"]
        self.assertTrue(any(c["esito"] == "LIMITE" for c in registro))
        self.assertTrue(all(set(c) == {"quando", "utente", "strumento", "esito", "durata_ms"} for c in registro))
        self.assertEqual(self._client("tecnico").get(f"{P}/chiamate", base_url=ENTE).status_code, 403)
        # ultimo uso aggiornato
        ultimo = self._db(lambda db: db.scalar(select(ChiaveMcp.ultimo_uso).where(ChiaveMcp.nome == "limite")))
        self.assertIsNotNone(ultimo)

    def test_9_mcp_client_prova(self):
        """Il client minimo di Archivi → Server MCP si collega al server di AURA."""
        app_client = self.app.test_client()

        class TrasportoFlask(httpx.AsyncBaseTransport):
            async def handle_async_request(self, richiesta: httpx.Request) -> httpx.Response:
                r = app_client.open(richiesta.url.raw_path.decode(), method=richiesta.method, base_url=ENTE,
                                    headers=dict(richiesta.headers), data=richiesta.content)
                return httpx.Response(r.status_code, headers=dict(r.headers), content=r.data)

        async def prova_client():
            async with httpx.AsyncClient(transport=TrasportoFlask()) as http:
                return await mcp_client.prova(f"{ENTE}{P}", {"Authorization": f"Bearer {self._chiave('admin')}"},
                                              http=http)

        esito = asyncio.run(prova_client())
        self.assertEqual(esito.server["name"], "aura")
        self.assertFalse(esito.senza_sessione)
        self.assertEqual(len(esito.strumenti), 14)


if __name__ == "__main__":
    unittest.main(verbosity=2)
