"""mcp-rag: protocollo, chiave, strumenti del contratto con l'adattatore «memoria» e con l'adattatore
«francesco74» verso un RAG finto (v4.1 senza ricerca negli archivi e con la ricerca proposta), configurazione
dal Collegamento al RAG dell'ente (chiave cifrata nel database), archivi ammessi, e il lato di AURA
(common/rag_archivi/sorgente.py: server in Archivi → Server MCP, ente, avvisi). Nessuna rete: l'applicazione
ASGI e il RAG finto sono chiamati in memoria da httpx.
    cd mcp-rag/tests && python test_servizio.py
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "mcp-rag" / "src")]

import httpx  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import servizio as SV  # noqa: E402
from common import rag  # noqa: E402
from common.archivi.modelli import ServerMcp  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente  # noqa: E402
from common.rag_archivi import adattatori as AD  # noqa: E402
from common.rag_archivi import contratto as C  # noqa: E402
from common.rag_archivi import sorgente  # noqa: E402

SEGRETO = "segreto-di-prova-della-cifratura-0123456789"
CHIAVE_RAG = "chiave-del-rag-di-prova"
URL_RAG = "https://rag.ente.example/api"

DOCUMENTI = [
    {"archivio": "atti", "id": "d1", "nome": "Delibera_45.pdf", "sottoarchivio": "delibere",
     "metadati": {"data": "2025-03-01", "numero": "45"},
     "sezioni": ["Premesse generali sull'ente.", "La manutenzione degli impianti termici dell'ospedale è affidata "
                 "con contratto triennale; il canone annuo è di 120.000 euro."]},
    {"archivio": "atti", "id": "d2", "nome": "Determina_7.pdf", "sottoarchivio": "determine",
     "metadati": {"data": "2026-01-10"}, "sezioni": ["Acquisto di arredi per gli uffici amministrativi."]},
    {"archivio": "riservato", "id": "r1", "nome": "Nota_riservata.pdf",
     "sezioni": ["Manutenzione impianti termici: nota interna riservata."]},
]  # fmt: skip


def client(app, base="http://mcp-rag:8000") -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base)


class RagFinto:
    """Il RAG di francesco74 (API /external/v1) in memoria: v4.1 (senza /info e senza ricerca negli
    archivi) o con le rotte proposte (`proposte=True`)."""

    def __init__(self, proposte: bool = False):
        self.proposte = proposte
        self.richieste: list[tuple[str, str]] = []
        self.memoria = AD.crea("memoria", documenti=DOCUMENTI)

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.richieste.append((request.method, request.url.path))
        if request.headers.get("authorization") != f"Bearer {CHIAVE_RAG}":
            return httpx.Response(401, json={"error": "Credenziale non valida"})
        p = request.url.path.removeprefix("/api/external/v1")
        if p == "/info":
            if not self.proposte:
                return httpx.Response(404, json={"error": "Not found"})
            return httpx.Response(200, json={"version": "4.2", "capabilities": {"topic_search": True}})
        if p == "/topics":
            return httpx.Response(200, json={"topics": [
                {"id": "atti", "description": "Atti dell'ente", "sub_topics": [{"id": "delibere", "description": "Delibere"}]},
                {"id": "riservato", "description": "Riservato", "sub_topics": []}]})  # fmt: skip
        parti = p.strip("/").split("/")
        if len(parti) == 3 and parti[2] == "search" and request.method == "POST":
            if not self.proposte:
                return httpx.Response(404, json={"error": "Not found"})
            corpo = json.loads(request.content)
            trovati = await self.memoria.cerca(corpo["query"], archivi=[parti[1]], quanti=corpo.get("top_k", 8),
                                               sottoarchivi=corpo.get("sub_topic_ids"))  # fmt: skip
            return httpx.Response(200, json={"passages": [
                {"document_id": t["documento_id"], "sub_topic_id": t["sottoarchivio"], "file_name": t["documento"],
                 "parent_index": t["sezione"] - 1, "content": t["testo"], "headings": {"Header 1": "Titolo"},
                 "metadata": t["metadati"], "score": t["punteggio"]} for t in trovati], "reranker": "lexical"})  # fmt: skip
        if len(parti) == 3 and parti[2] == "documents":
            d = await self.memoria.documenti(parti[1])
            return httpx.Response(200, json={"total": d["totale"], "page": 1, "page_size": 50, "items": [
                {"id": x["id"], "sub_topic_id": x["sottoarchivio"], "file_name": x["nome"], "metadata": x["metadati"]}
                for x in d["documenti"]]})  # fmt: skip
        if len(parti) == 4 and parti[2] == "documents":
            try:
                d = await self.memoria.testo(parti[1], parti[3])
            except AD.ErroreRag:
                return httpx.Response(404, json={"error": "Documento non trovato"})
            return httpx.Response(200, json={"id": d["id"], "topic_id": parti[1], "sub_topic_id": d["sottoarchivio"],
                                             "file_name": d["nome"], "metadata": d["metadati"], "content": d["testo"]})  # fmt: skip
        return httpx.Response(404, json={"error": "Not found"})


async def database(con_rag: bool = True):
    motore = create_async_engine("sqlite+aiosqlite://")
    async with motore.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sessioni = async_sessionmaker(motore, expire_on_commit=False)
    async with sessioni() as db:
        rag_json = {"url": URL_RAG, "chiave_cifrata": rag.cifra(CHIAVE_RAG, SEGRETO)} if con_rag else None
        db.add(Ente(id="e1", codice="ausl", nome="Ente di prova", moduli_json=[], dati_json={}, rag_json=rag_json))
        await db.commit()
    return motore, sessioni


class Base_(unittest.IsolatedAsyncioTestCase):
    async def rpc(self, http, metodo, parametri=None, **intestazioni):
        return await http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": metodo, "params": parametri or {}},
                               headers=intestazioni)  # fmt: skip

    async def strumento(self, http, nome, **argomenti):
        r = await self.rpc(http, "tools/call", {"name": nome, "arguments": argomenti})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["result"]

    async def ok(self, http, nome, **argomenti):
        ris = await self.strumento(http, nome, **argomenti)
        self.assertFalse(ris["isError"], ris)
        self.assertEqual(ris["structuredContent"]["contratto"], C.VERSIONE)
        return ris["structuredContent"]


class Memoria(Base_):
    def servizio(self, **opzioni):
        conf = SV.Configurazione(adattatore="memoria", ente="ausl")
        conf._adattatore, conf._chiave_adattatore = AD.crea("memoria", documenti=DOCUMENTI), ("memoria", "")
        return SV.Servizio(conf, **opzioni)

    async def test_protocollo_e_strumenti(self):
        async with client(SV.App(self.servizio())) as http:
            init = (await self.rpc(http, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                        "clientInfo": {"name": "prova"}})).json()["result"]  # fmt: skip
            self.assertEqual(init["serverInfo"]["name"], "aura-rag")
            self.assertIn("cerca_passaggi", init["instructions"])
            strumenti = (await self.rpc(http, "tools/list")).json()["result"]["tools"]
            self.assertEqual([s["name"] for s in strumenti], list(C.NOMI))
            for s in strumenti:
                self.assertTrue(s["annotations"]["readOnlyHint"])
                self.assertFalse(s["annotations"]["openWorldHint"])
            d = await self.ok(http, "descrivi")
            self.assertEqual((d["ente"], d["adattatore"], d["capacita"]["ricerca_archivi"]), ("ausl", "memoria", True))
            a = await self.ok(http, "elenca_archivi")
            self.assertEqual([x["codice"] for x in a["archivi"]], ["atti", "riservato"])
            r = await self.ok(http, "cerca_passaggi", domanda="manutenzione impianti termici", quanti=5)
            self.assertEqual(r["passaggi"][0]["documento"], "Delibera_45.pdf")
            self.assertEqual(r["passaggi"][0]["sezione"], 2)
            self.assertEqual(r["ente"], "ausl")
            solo = await self.ok(http, "cerca_passaggi", domanda="manutenzione impianti termici", archivi=["atti"])
            self.assertEqual({p["archivio"] for p in solo["passaggi"]}, {"atti"})
            date = await self.ok(http, "cerca_passaggi", domanda="manutenzione arredi", data_da="2026-01-01")
            self.assertEqual({p["documento"] for p in date["passaggi"] if p["archivio"] == "atti"}, {"Determina_7.pdf"})
            el = await self.ok(http, "elenca_documenti", archivio="atti", per_pagina=1)
            self.assertEqual((el["totale"], len(el["documenti"])), (2, 1))
            t = await self.ok(http, "testo_documento", archivio="atti", documento_id="d1", max_caratteri=1000)
            self.assertIn("canone annuo", t["testo"])
            self.assertIsNone(t["continua_da"])
            # errori dello strumento: argomenti, archivio fuori elenco, documento inesistente
            self.assertTrue((await self.strumento(http, "cerca_passaggi"))["isError"])
            fuori = await self.strumento(http, "cerca_passaggi", domanda="x", archivi=["inesistente"])
            self.assertIn("non consultabili", fuori["structuredContent"]["errore"])
            assente = await self.strumento(http, "testo_documento", archivio="atti", documento_id="zz")
            self.assertTrue(assente["isError"])
            pronto = await http.get("/ready")
            self.assertEqual(pronto.status_code, 200)
            self.assertIn("2 archivi", pronto.json()["ente"])

    async def test_archivi_ammessi_e_chiave(self):
        app = SV.App(self.servizio(archivi="atti", chiave="accesso-di-prova", intestazione="X-Api-Key"))
        async with client(app) as http:
            self.assertEqual((await self.rpc(http, "tools/list")).status_code, 401)
            h = {"X-Api-Key": "Bearer accesso-di-prova"}
            r = (await self.rpc(http, "tools/call", {"name": "elenca_archivi", "arguments": {}}, **h)).json()["result"]
            self.assertEqual([a["codice"] for a in r["structuredContent"]["archivi"]], ["atti"])
            r = (await self.rpc(http, "tools/call", {"name": "cerca_passaggi", "arguments": {
                "domanda": "manutenzione impianti termici riservata"}}, **h)).json()["result"]  # fmt: skip
            self.assertEqual({p["archivio"] for p in r["structuredContent"]["passaggi"]}, {"atti"})
            r = (await self.rpc(http, "tools/call", {"name": "testo_documento", "arguments": {
                "archivio": "riservato", "documento_id": "r1"}}, **h)).json()["result"]  # fmt: skip
            self.assertTrue(r["isError"])
            self.assertEqual((await self.rpc(http, "ping", Origin="https://x.example")).status_code, 403)


class Francesco74(Base_):
    async def asyncSetUp(self):
        self.motore, self.sessioni = await database()

    async def asyncTearDown(self):
        await self.motore.dispose()

    def app(self, rag_finto, **opzioni):
        http = httpx.AsyncClient(transport=httpx.MockTransport(rag_finto))
        conf = SV.Configurazione(adattatore="francesco74", sessioni=self.sessioni, chiave_cifratura=SEGRETO, http=http,
                                 **opzioni)  # fmt: skip
        return SV.App(SV.Servizio(conf)), conf

    async def test_rag_senza_ricerca_negli_archivi(self):
        finto = RagFinto(proposte=False)
        app, _conf = self.app(finto)
        async with client(app) as http:
            d = await self.ok(http, "descrivi")
            self.assertEqual((d["ente"], d["adattatore"]), ("ausl", "francesco74"))
            self.assertIsNone(d["capacita"]["ricerca_archivi"])  # non ancora provata
            self.assertEqual(len((await self.ok(http, "elenca_archivi"))["archivi"]), 2)
            r = await self.strumento(http, "cerca_passaggi", domanda="manutenzione impianti termici")
            self.assertTrue(r["isError"])
            self.assertIn("non offre ancora la ricerca negli archivi", r["structuredContent"]["errore"])
            self.assertFalse((await self.ok(http, "descrivi"))["capacita"]["ricerca_archivi"])
            t = await self.ok(http, "testo_documento", archivio="atti", documento_id="d1")
            self.assertIn("canone annuo", t["testo"])
            self.assertEqual((await http.get("/ready")).status_code, 200)
        self.assertIn(("POST", "/api/external/v1/topics/atti/search"), finto.richieste)

    async def test_rag_con_ricerca(self):
        app, _conf = self.app(RagFinto(proposte=True))
        async with client(app) as http:
            self.assertTrue((await self.ok(http, "descrivi"))["capacita"]["ricerca_archivi"])
            r = await self.ok(http, "cerca_passaggi", domanda="manutenzione impianti termici", quanti=3)
            primo = r["passaggi"][0]
            self.assertEqual((primo["documento"], primo["sezione"], primo["archivio"], primo["titoli"]),
                             ("Delibera_45.pdf", 2, "atti", ["Titolo"]))  # fmt: skip
            self.assertEqual(primo["metadati"]["numero"], "45")
            self.assertLessEqual(len(r["passaggi"]), 3)
            sotto = await self.ok(http, "cerca_passaggi", domanda="manutenzione arredi", archivi=["atti"],
                                  sottoarchivi=["determine"])  # fmt: skip
            self.assertEqual({p["documento"] for p in sotto["passaggi"]}, {"Determina_7.pdf"})

    async def test_configurazione_dal_database(self):
        async with self.sessioni() as db:  # senza Collegamento al RAG
            ente = await db.get(Ente, "e1")
            ente.rag_json = None
            await db.commit()
        app, conf = self.app(RagFinto())
        async with client(app) as http:
            r = await self.strumento(http, "elenca_archivi")
            self.assertIn("Collegamento al RAG", r["structuredContent"]["errore"])
            self.assertEqual((await http.get("/ready")).status_code, 503)
        # chiave cifrata con un altro segreto
        async with self.sessioni() as db:
            ente = await db.get(Ente, "e1")
            ente.rag_json = {"url": URL_RAG, "chiave_cifrata": rag.cifra(CHIAVE_RAG, "altro-segreto-0123456789-abcdef")}
            await db.commit()
        app, conf = self.app(RagFinto())
        async with client(app) as http:
            r = await self.strumento(http, "elenca_archivi")
            self.assertIn("non decifrabile", r["structuredContent"]["errore"])
        # indirizzo e chiave dalle variabili: il database non serve per il RAG
        http_rag = httpx.AsyncClient(transport=httpx.MockTransport(RagFinto()))
        conf = SV.Configurazione(adattatore="francesco74", url=URL_RAG, chiave_rag=CHIAVE_RAG, http=http_rag)
        async with client(SV.App(SV.Servizio(conf))) as http:
            d = await self.ok(http, "elenca_archivi")
            self.assertIsNone(d["ente"])  # nessun ente indicato
        self.assertFalse(conf.usa_database)

    async def test_rilettura_del_collegamento(self):
        adesso = [0.0]
        http_rag = httpx.AsyncClient(transport=httpx.MockTransport(RagFinto()))
        conf = SV.Configurazione(adattatore="francesco74", sessioni=self.sessioni, chiave_cifratura=SEGRETO,
                                 http=http_rag, orologio=lambda: adesso[0])  # fmt: skip
        primo = await conf.adattatore()
        self.assertIs(await conf.adattatore(), primo)
        async with self.sessioni() as db:
            ente = await db.get(Ente, "e1")
            ente.rag_json = {"url": "https://altro.example/api", "chiave_cifrata": rag.cifra(CHIAVE_RAG, SEGRETO)}
            await db.commit()
        self.assertIs(await conf.adattatore(), primo)  # entro il minuto
        adesso[0] = 120.0
        secondo = await conf.adattatore()
        self.assertIsNot(secondo, primo)
        self.assertEqual(secondo.url, "https://altro.example/api")


class LatoAura(Base_):
    """common/rag_archivi/sorgente.py contro il servizio in memoria."""

    async def asyncSetUp(self):
        self.motore, self.sessioni = await database()
        self.settings = Settings(chiave_cifratura=SEGRETO, rag_mcp_timeout=5)

    async def asyncTearDown(self):
        await self.motore.dispose()

    async def server(self, codice="rag", url="http://mcp-rag:8000/mcp", attivo=True, esterno=False):
        async with self.sessioni() as db:
            db.add(ServerMcp(codice=codice, nome=f"RAG {codice}", url=url, attivo=attivo, esterno=esterno,
                             intestazione="Authorization"))  # fmt: skip
            await db.commit()

    def http_servizio(self, ente="ausl"):
        conf = SV.Configurazione(adattatore="memoria", ente=ente)
        conf._adattatore, conf._chiave_adattatore = AD.crea("memoria", documenti=DOCUMENTI), ("memoria", "")
        return client(SV.App(SV.Servizio(conf)))

    async def test_nessun_server(self):
        async with self.sessioni() as db:
            self.assertFalse(await sorgente.disponibile(db))
            e = await sorgente.cerca(db, ente_id="e1", domanda="x", quanti=5, settings=self.settings)
        self.assertEqual((e.passaggi, e.avvisi), ([], []))
        await self.server(attivo=False)
        await self.server(codice="normattiva")  # non è un RAG
        async with self.sessioni() as db:
            self.assertFalse(await sorgente.disponibile(db))

    async def test_passaggi_e_forma(self):
        await self.server()
        async with self.http_servizio() as http, self.sessioni() as db:
            self.assertTrue(await sorgente.disponibile(db))
            e = await sorgente.cerca(db, ente_id="e1", domanda="manutenzione impianti termici", quanti=2,
                                     settings=self.settings, http=http)  # fmt: skip
        self.assertEqual(e.avvisi, [])
        self.assertEqual(e.server, ["aura-rag 1.0"])
        self.assertEqual(len(e.passaggi), 2)
        p = e.passaggi[0]
        self.assertEqual((p["documento"], p["server"]), ("Delibera_45.pdf", "RAG rag"))
        s = sorgente.forma_sessione(p)
        self.assertEqual((s["file_name"], s["parent_index"], s["origine"], s["doc_id"]),
                         ("Delibera_45.pdf", 1, "archivio", "archivio:atti:d1"))  # fmt: skip

    async def test_ente_diverso_e_server_spento(self):
        await self.server()
        async with self.http_servizio(ente="altro") as http, self.sessioni() as db:
            e = await sorgente.cerca(db, ente_id="e1", domanda="manutenzione", quanti=5, settings=self.settings, http=http)
        self.assertEqual(e.passaggi, [])
        self.assertIn("risponde per l'ente «altro»", e.avvisi[0])
        await self.server(codice="rag-secondo", url="http://spento.invalid:8000/mcp")
        rotto = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(502)))
        async with self.sessioni() as db:
            e = await sorgente.cerca(db, ente_id="e1", domanda="manutenzione", quanti=5, settings=self.settings, http=rotto)
        self.assertEqual(len(e.avvisi), 2)
        self.assertTrue(all("non ha dato passaggi" in a for a in e.avvisi))
        await rotto.aclose()

    def test_normalizza(self):
        self.assertIsNone(C.normalizza_passaggio({"content": "testo"}))  # senza documento
        n = C.normalizza_passaggio({"file_name": "a.pdf", "content": "t", "parent_index": 4, "score": "0.5",
                                    "headings": {"Header 1": "Capo I"}})  # fmt: skip
        self.assertEqual((n["sezione"], n["punteggio"], n["titoli"]), (5, 0.5, ["Capo I"]))
        self.assertTrue(C.codice_rag("rag") and C.codice_rag("RAG-normativa"))
        self.assertFalse(C.codice_rag("ragioneria") or C.codice_rag("normattiva"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
