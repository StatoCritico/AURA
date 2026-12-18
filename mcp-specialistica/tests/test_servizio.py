"""mcp-specialistica: protocollo (initialize, tools/list, notifiche, errori, chiave, Origin, salute) e
strumenti (elenca_argomenti, elenca_regioni, cerca_fonti, fonti_argomento, testo_fonte, bandi_aperti) su
SQLite con il pacchetto finto dei test dell'assistente specialistico (nessuna rete: l'applicazione ASGI è
chiamata in memoria da httpx). Anche il client di AURA (common/mcp_client: prova e Connessione).
    cd mcp-specialistica/tests && python test_servizio.py
"""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "mcp-specialistica" / "src")]

import httpx  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import servizio as SV  # noqa: E402
from common import mcp_client  # noqa: E402
from common.models import Base, Ente  # noqa: E402
from common.pacchetti import importa, leggi_pacchetto  # noqa: E402
from common.specialistica import modelli as M  # noqa: E402
from common.specialistica import recupero  # noqa: E402
from common.specialistica.indicizza import Indicizzatore  # noqa: E402
from common.tests.specialistica_finti import NormattivaFinta, file_pacchetto_regioni  # noqa: E402

ENTE = "ente-mcp"
OGGI = date(2026, 12, 11)
URL = "http://mcp-specialistica:8000/mcp"
STRUMENTI = ["elenca_argomenti", "elenca_regioni", "cerca_fonti", "fonti_argomento", "testo_fonte", "bandi_aperti"]


async def prepara_database():
    """Database SQLite con l'ente «regioni», il pacchetto finto (energia nazionale ed Emilia-Romagna) indicizzato."""
    motore = create_async_engine("sqlite+aiosqlite://")
    async with motore.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sessioni = async_sessionmaker(motore, expire_on_commit=False)
    async with sessioni() as db:
        db.add(Ente(id=ENTE, codice="regioni", nome="Ente di prova", moduli_json=[], dati_json={}))
        await db.commit()
        await importa(db, ENTE, leggi_pacchetto(file_pacchetto_regioni()))
        await db.commit()
        ind = Indicizzatore(NormattivaFinta(), None, oggi=OGGI)
        for f in (await db.scalars(select(M.SpecFonte).where(M.SpecFonte.valido_al.is_(None)))).all():
            await ind.indicizza(db, f)
        await db.commit()
    recupero.svuota_cache()
    return motore, sessioni


def client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://mcp-specialistica:8000")


class Servizio(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore, self.sessioni = await prepara_database()
        self.app = SV.App(SV.Servizio(self.sessioni, ente="regioni", oggi=OGGI))
        self.http = client(self.app)
        self._id = 0

    async def asyncTearDown(self):
        await self.http.aclose()
        await self.motore.dispose()

    async def rpc(self, metodo, parametri=None, **intestazioni):
        self._id += 1
        return await self.http.post("/mcp", json={"jsonrpc": "2.0", "id": self._id, "method": metodo,
                                                  "params": parametri or {}}, headers=intestazioni)  # fmt: skip

    async def strumento(self, nome, **argomenti):
        r = await self.rpc("tools/call", {"name": nome, "arguments": argomenti})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["result"]

    async def ok(self, nome, **argomenti):
        ris = await self.strumento(nome, **argomenti)
        self.assertFalse(ris["isError"], ris)
        self.assertEqual(ris["structuredContent"]["ente"], "regioni")
        return ris["structuredContent"]

    async def test_protocollo(self):
        r = (await self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                           "clientInfo": {"name": "prova"}})).json()["result"]  # fmt: skip
        self.assertEqual(r["serverInfo"]["name"], "aura-specialistica")
        self.assertEqual(r["protocolVersion"], "2025-06-18")
        self.assertIn("cerca_fonti", r["instructions"])
        notifica = await self.http.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertEqual((notifica.status_code, notifica.content), (202, b""))
        strumenti = (await self.rpc("tools/list")).json()["result"]["tools"]
        self.assertEqual([s["name"] for s in strumenti], STRUMENTI)
        for s in strumenti:
            self.assertEqual(s["inputSchema"]["type"], "object")
            self.assertTrue(s["annotations"]["readOnlyHint"])
            self.assertTrue(s["description"])
        cerca = next(s for s in strumenti if s["name"] == "cerca_fonti")
        self.assertEqual(cerca["inputSchema"]["required"], ["domanda", "argomento"])
        self.assertEqual((await self.rpc("ping")).json()["result"], {})
        self.assertEqual((await self.rpc("metodo/inesistente")).json()["error"]["code"], -32601)
        # più messaggi in un array
        lotto = await self.http.post("/mcp", json=[{"jsonrpc": "2.0", "id": 1, "method": "ping"},
                                                   {"jsonrpc": "2.0", "method": "notifications/cancelled"}])  # fmt: skip
        self.assertEqual([m["id"] for m in lotto.json()], [1])
        # errori di trasporto
        self.assertEqual((await self.http.get("/mcp")).status_code, 405)
        self.assertEqual((await self.http.delete("/mcp")).status_code, 405)
        self.assertEqual((await self.http.post("/altro", json={})).status_code, 404)
        self.assertEqual((await self.http.post("/mcp", content=b"{non json")).json()["error"]["code"], -32700)
        self.assertEqual((await self.rpc("ping", **{"Origin": "https://sito.example.it"})).status_code, 403)
        self.assertEqual((await self.rpc("ping", **{"MCP-Protocol-Version": "1999-01-01"})).status_code, 400)
        self.assertEqual((await self.http.get("/healthz")).json(), {"status": "ok"})
        pronto = await self.http.get("/ready")
        self.assertEqual((pronto.status_code, pronto.json()["ente"]), (200, "regioni"))
        # strumento sconosciuto: errore di protocollo; argomenti sbagliati: risultato con isError
        self.assertEqual((await self.rpc("tools/call", {"name": "nessuno"})).json()["error"]["code"], -32602)
        sbagliato = await self.strumento("cerca_fonti", domanda="x")
        self.assertTrue(sbagliato["isError"])
        self.assertIn("argomento", sbagliato["structuredContent"]["errore"])
        extra = await self.strumento("elenca_regioni", altro=1)
        self.assertIn("parametro sconosciuto", extra["structuredContent"]["errore"])

    async def test_chiave(self):
        app = SV.App(SV.Servizio(self.sessioni, ente="regioni", chiave="segreta-di-prova", intestazione="X-Api-Key"))
        async with client(app) as http:
            corpo = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
            self.assertEqual((await http.post("/mcp", json=corpo)).status_code, 401)
            self.assertEqual((await http.post("/mcp", json=corpo, headers={"X-Api-Key": "sbagliata"})).status_code, 401)
            self.assertEqual((await http.post("/mcp", json=corpo, headers={"X-Api-Key": "segreta-di-prova"})).status_code, 200)
            self.assertEqual((await http.post("/mcp", json=corpo,
                                              headers={"X-Api-Key": "Bearer segreta-di-prova"})).status_code, 200)  # fmt: skip
            self.assertEqual((await http.get("/healthz")).status_code, 200)  # la salute non chiede la chiave

    async def test_ente(self):
        async with self.sessioni() as db:
            db.add(Ente(id="altro", codice="altro", nome="Altro ente", moduli_json=[], dati_json={}))
            await db.commit()
        async with client(SV.App(SV.Servizio(self.sessioni))) as http:  # due enti, nessun codice
            r = (await http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                               "params": {"name": "elenca_regioni"}})).json()["result"]  # fmt: skip
            self.assertTrue(r["isError"])
            self.assertIn("SPECIALISTICA_MCP_ENTE", r["structuredContent"]["errore"])
            self.assertEqual((await http.get("/ready")).status_code, 503)
        async with client(SV.App(SV.Servizio(self.sessioni, ente="sconosciuto"))) as http:
            r = (await http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                               "params": {"name": "elenca_regioni"}})).json()["result"]  # fmt: skip
            self.assertIn("sconosciuto", r["structuredContent"]["errore"])

    async def test_argomenti_e_regioni(self):
        r = await self.ok("elenca_argomenti")
        self.assertEqual(r["regione"], "emilia_romagna")
        energia = next(a for a in r["argomenti"] if a["codice"] == "energia")
        self.assertEqual(energia["fonti"]["bandi_aperti"], 1)  # scaduto e per le imprese esclusi
        self.assertGreaterEqual(energia["fonti"]["regionali"], 3)
        self.assertTrue(energia["regione_con_elenchi"])
        self.assertIn("data_ora", r)
        self.assertIn("fonte", r)
        nazionali = await self.ok("elenca_argomenti", regione="nessuna")
        self.assertEqual(next(a for a in nazionali["argomenti"] if a["codice"] == "energia")["fonti"]["regionali"], 0)
        reg = await self.ok("elenca_regioni")
        self.assertEqual(reg["regione_ente"], "emilia_romagna")
        self.assertEqual([x["codice"] for x in reg["regioni"]], ["emilia_romagna", "lombardia"])
        errata = await self.strumento("elenca_argomenti", regione="atlantide")
        self.assertTrue(errata["isError"])

    async def test_cerca_fonti(self):
        r = await self.ok("cerca_fonti", domanda="contributi teleriscaldamento", argomento="energia", quanti=20)
        self.assertEqual((r["regione"], r["regione_nome"], r["regione_con_elenchi"]), ("emilia_romagna", "Emilia-Romagna", True))
        chiavi = {p["chiave"] for p in r["passaggi"]}
        self.assertIn("lr-finta-2099-1", chiavi)
        self.assertIn("bando-aperto", chiavi)
        self.assertNotIn("bando-scaduto", chiavi)
        self.assertNotIn("bando-imprese", chiavi)
        p = next(p for p in r["passaggi"] if p["chiave"] == "bando-aperto")
        for campo in ("estremi", "riferimento", "testo", "url", "ambito", "regione", "scadenza", "stato_bando"):
            self.assertIn(campo, p)
        self.assertEqual((p["ambito"], p["regione"], p["scadenza"]), ("regionale", "emilia_romagna", "2099-12-31"))
        # stesso risultato del recupero interno
        async with self.sessioni() as db:
            interni = await recupero.cerca(db, ENTE, "energia", "contributi teleriscaldamento", quanti=20,
                                           regione="emilia_romagna", oggi=OGGI)  # fmt: skip
        self.assertEqual([p["chiave"] for p in r["passaggi"]], [t.fonte.chiave for t in interni])
        # solo nazionali, tipi, regione senza elenchi
        naz = await self.ok("cerca_fonti", domanda="teleriscaldamento prestazione energetica edifici", argomento="energia",
                            regione="nessuna")  # fmt: skip
        self.assertTrue(naz["passaggi"])
        self.assertEqual({p["regione"] for p in naz["passaggi"]}, {None})
        leggi = await self.ok("cerca_fonti", domanda="teleriscaldamento", argomento="energia", tipi=["legge_regionale"])
        self.assertEqual({p["tipo"] for p in leggi["passaggi"]}, {"legge_regionale"})
        lomb = await self.ok("cerca_fonti", domanda="edifici", argomento="energia", regione="lombardia")
        self.assertFalse(lomb["regione_con_elenchi"])
        self.assertTrue(lomb["avvisi"])
        abrogate = await self.ok("cerca_fonti", domanda="risparmio energetico norme", argomento="energia",
                                 solo_vigenti=False, regione="nessuna")  # fmt: skip
        self.assertIn("legge-1991-10", {p["chiave"] for p in abrogate["passaggi"]})
        vigenti = await self.ok("cerca_fonti", domanda="risparmio energetico norme", argomento="energia", regione="nessuna")
        self.assertNotIn("legge-1991-10", {p["chiave"] for p in vigenti["passaggi"]})
        ignoto = await self.strumento("cerca_fonti", domanda="x", argomento="astrologia")
        self.assertTrue(ignoto["isError"])
        self.assertIn("elenca_argomenti", ignoto["structuredContent"]["errore"])

    async def test_fonti_e_testo(self):
        r = await self.ok("fonti_argomento", argomento="energia")
        chiavi = [f["chiave"] for f in r["fonti"]]
        self.assertIn("lr-finta-2099-1", chiavi)
        self.assertIn("legge-1991-10", chiavi)  # senza solo_vigenti anche le abrogate
        self.assertEqual(r["totale"], len(chiavi))
        reg = await self.ok("fonti_argomento", argomento="energia", ambito="regionale")
        self.assertTrue(reg["fonti"])
        self.assertEqual({f["ambito"] for f in reg["fonti"]}, {"regionale"})
        bando = next(f for f in reg["fonti"] if f["chiave"] == "bando-aperto")
        self.assertEqual((bando["stato_bando"], bando["programma"]), ("aperto", "PR FESR finto"))
        cercate = await self.ok("fonti_argomento", argomento="energia", testo="192", regione="nessuna")
        self.assertEqual([f["chiave"] for f in cercate["fonti"]], ["dlgs-2005-192"])
        vigenti = await self.ok("fonti_argomento", argomento="energia", solo_vigenti=True, limite=2)
        self.assertEqual(len(vigenti["fonti"]), 2)
        self.assertNotIn("legge-1991-10", [f["chiave"] for f in vigenti["fonti"]])
        # testo: la fonte nazionale prima della regionale con la stessa chiave; un solo articolo
        t = await self.ok("testo_fonte", argomento="energia", fonte="dlgs-2005-192")
        self.assertEqual(t["fonte_scheda"]["ambito"], "nazionale")
        self.assertGreater(len(t["passaggi"]), 3)
        art = await self.ok("testo_fonte", argomento="energia", fonte="dlgs-2005-192", articolo="art. 2-bis")
        self.assertTrue(art["passaggi"])
        self.assertTrue(all(p["riferimento"].startswith("art. 2-bis") for p in art["passaggi"]))
        per_estremi = await self.ok("testo_fonte", argomento="energia", fonte="D.Lgs. 19 agosto 2005, n. 192", articolo="1")
        self.assertTrue(all(p["riferimento"].startswith("art. 1") for p in per_estremi["passaggi"]))
        mancante = await self.ok("testo_fonte", argomento="energia", fonte="dlgs-2005-192", articolo="99")
        self.assertEqual(mancante["passaggi"], [])
        self.assertTrue(mancante["avvisi"])
        abrogata = await self.ok("testo_fonte", argomento="energia", fonte="legge-1991-10")
        self.assertTrue(any("ABROGATA" in a for a in abrogata["avvisi"]))
        assente = await self.strumento("testo_fonte", argomento="energia", fonte="non-esiste")
        self.assertTrue(assente["isError"])

    async def test_bandi(self):
        r = await self.ok("bandi_aperti")
        self.assertEqual([b["chiave"] for b in r["bandi"]], ["bando-aperto"])
        b = r["bandi"][0]
        self.assertEqual((b["scadenza"], b["argomenti"], b["destinatari"]), ("2099-12-31", ["energia"], ["enti_pubblici", "imprese"]))
        imprese = await self.ok("bandi_aperti", argomento="energia", destinatari="imprese")
        self.assertEqual(sorted(b["chiave"] for b in imprese["bandi"]), ["bando-aperto", "bando-imprese"])
        self.assertEqual((await self.ok("bandi_aperti", regione="nessuna"))["bandi"], [])
        self.assertTrue((await self.strumento("bandi_aperti", destinatari="marziani"))["isError"])

    async def test_client_di_aura(self):
        esito = await mcp_client.prova(URL, http=self.http)
        self.assertEqual(esito.server["name"], "aura-specialistica")
        self.assertEqual([s["nome"] for s in esito.strumenti], STRUMENTI)
        async with mcp_client.Connessione(URL, http=self.http) as c:
            dati = await c.chiama("cerca_fonti", {"domanda": "teleriscaldamento", "argomento": "energia"})
            self.assertTrue(dati["passaggi"])
            with self.assertRaises(mcp_client.ErroreMcp) as e:
                await c.chiama("cerca_fonti", {"domanda": "x", "argomento": "astrologia"})
            self.assertIn("astrologia", str(e.exception))


if __name__ == "__main__":
    unittest.main()
