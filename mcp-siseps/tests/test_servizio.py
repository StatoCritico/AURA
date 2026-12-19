"""mcp-siseps: protocollo (initialize, tools/list, notifiche, errori, chiave, Origin, salute) e strumenti
(elenca_strutture, posti_letto, giornate_degenza, stato_aggiornamento) su SQLite con la copia locale scritta
dal giro su ReportER finto (common/tests/siseps_finti.py: dati veri della Romagna, ridotti). Nessuna rete:
l'applicazione ASGI è chiamata in memoria da httpx. Anche il client di AURA (common/mcp_client: prova).
    cd mcp-siseps/tests && python test_servizio.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "mcp-siseps" / "src")]

import httpx  # noqa: E402

import servizio as SV  # noqa: E402
from common import mcp_client  # noqa: E402
from common.tests.siseps_finti import prepara_database  # noqa: E402

STRUMENTI = ["elenca_strutture", "posti_letto", "giornate_degenza", "stato_aggiornamento"]


def client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://mcp-siseps:8000")


class Servizio(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore, self.sessioni, self.ente_id = await prepara_database()
        self.app = SV.App(SV.Servizio(self.sessioni, ente="ausl"))
        self.http = client(self.app)
        self._id = 0

    async def asyncTearDown(self):
        await self.http.aclose()
        await self.motore.dispose()

    async def rpc(self, metodo, parametri=None, **intestazioni):
        self._id += 1
        return await self.http.post("/mcp", json={"jsonrpc": "2.0", "id": self._id, "method": metodo,
                                                  "params": parametri or {}}, headers=intestazioni)  # fmt: skip

    async def ok(self, nome, **argomenti):
        r = await self.rpc("tools/call", {"name": nome, "arguments": argomenti})
        self.assertEqual(r.status_code, 200, r.text)
        ris = r.json()["result"]
        self.assertFalse(ris["isError"], ris)
        self.assertEqual(ris["structuredContent"]["ente"], "ausl")
        return ris["structuredContent"]

    async def test_protocollo(self):
        r = (await self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                           "clientInfo": {"name": "prova"}})).json()["result"]  # fmt: skip
        self.assertEqual(r["serverInfo"]["name"], "aura-siseps")
        self.assertIn("elenca_strutture", r["instructions"])
        notifica = await self.http.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertEqual((notifica.status_code, notifica.content), (202, b""))
        strumenti = (await self.rpc("tools/list")).json()["result"]["tools"]
        self.assertEqual([s["name"] for s in strumenti], STRUMENTI)
        for s in strumenti:
            self.assertEqual(s["inputSchema"]["type"], "object")
            self.assertTrue(s["annotations"]["readOnlyHint"])
        self.assertEqual((await self.http.get("/mcp")).status_code, 405)
        self.assertEqual((await self.http.post("/altro", json={})).status_code, 404)
        self.assertEqual((await self.rpc("ping", **{"Origin": "https://sito.example.it"})).status_code, 403)
        self.assertEqual((await self.http.get("/healthz")).json(), {"status": "ok"})
        pronto = await self.http.get("/ready")
        self.assertEqual((pronto.status_code, pronto.json()["ente"]), (200, "ausl"))
        sbagliato = (await self.rpc("tools/call", {"name": "posti_letto", "arguments": {"regime": "notturno"}})).json()
        self.assertTrue(sbagliato["result"]["isError"])
        ignoto = (await self.rpc("tools/call", {"name": "posti_letto", "arguments": {"anno": 1990}})).json()
        self.assertIn("non disponibili", ignoto["result"]["structuredContent"]["errore"])

    async def test_chiave(self):
        app = SV.App(SV.Servizio(self.sessioni, ente="ausl", chiave="segreta"))
        async with client(app) as h:
            corpo = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
            self.assertEqual((await h.post("/mcp", json=corpo)).status_code, 401)
            self.assertEqual((await h.post("/mcp", json=corpo, headers={"Authorization": "Bearer segreta"})).status_code, 200)
            # il client di AURA (Archivi → Server MCP → Prova connessione)
            esito = await mcp_client.prova("http://mcp-siseps:8000/mcp", {"Authorization": "Bearer segreta"}, http=h)
            self.assertEqual([s["nome"] for s in esito.strumenti], STRUMENTI)

    async def test_ente_sconosciuto(self):
        app = SV.App(SV.Servizio(self.sessioni, ente="nessuno"))
        async with client(app) as h:
            self.assertEqual((await h.get("/ready")).status_code, 503)

    async def test_strutture(self):
        r = await self.ok("elenca_strutture")
        presidi = {p["presidio"]: p for p in r["presidi"]}
        rc = presidi["PRESIDIO OSPEDALIERO RICCIONE-CATTOLICA"]
        self.assertEqual(sorted(s["stabilimento"] for s in rc["stabilimenti"]), ["OSPEDALE CATTOLICA", "OSPEDALE RICCIONE"])
        catt = next(s for s in rc["stabilimenti"] if s["stabilimento"] == "OSPEDALE CATTOLICA")
        self.assertEqual((catt["comune"], catt["distretto"], catt["pubblico"]), ("CATTOLICA", "DISTR. RICCIONE", True))
        self.assertEqual([x["codice"] for x in catt["sedi"]], ["5CAT"])
        cerca = await self.ok("elenca_strutture", testo="cattolica")
        self.assertEqual(len(cerca["presidi"]), 1)
        private = await self.ok("elenca_strutture", tipo="private")
        self.assertTrue(all(s["pubblico"] is False for p in private["presidi"] for s in p["stabilimenti"]))

    async def test_posti_letto(self):
        r = await self.ok("posti_letto", stabilimento="CATTOLICA")  # anno più recente
        anno = r["anni"][0]
        self.assertGreaterEqual(anno, 2026)
        self.assertRegex(r["data_rilevazione"][str(anno)], r"^\d\d/\d\d/\d{4}$")
        self.assertEqual(len(r["righe"]), 1)
        riga = r["righe"][0]
        self.assertEqual(riga["stabilimento"], "OSPEDALE CATTOLICA")
        self.assertEqual(riga["totale"], riga["day_hospital"] + riga["ordinario"] + riga["day_surgery"])
        # per presidio: Riccione + Cattolica
        p = await self.ok("posti_letto", presidio="RICCIONE-CATTOLICA", raggruppa="presidio")
        st = await self.ok("posti_letto", presidio="RICCIONE-CATTOLICA")
        self.assertEqual(p["righe"][0]["totale"], sum(x["totale"] for x in st["righe"]))
        # per sede (abbinamenti): la sede 5RIC ha due sedi sullo stesso stabilimento → avviso
        s = await self.ok("posti_letto", sede="5RIC")
        self.assertEqual({x["stabilimento"] for x in s["righe"]}, {"OSPEDALE RICCIONE"})
        self.assertTrue(any("più sedi insieme" in a for a in s["avvisi"]), s["avvisi"])
        nessuna = await self.ok("posti_letto", sede="9ZZZ")
        self.assertEqual(nessuna["righe"], [])
        self.assertTrue(any("Nessuna struttura SISEPS" in a for a in nessuna["avvisi"]))
        per_sede = await self.ok("posti_letto", raggruppa="sede", tipo="pubbliche")
        self.assertIn("5RI2 Riccione padiglione nuovo + 5RIC Ospedale Ceccarini Riccione", [x["sedi"] for x in per_sede["righe"]])
        # disciplina e regime
        med = await self.ok("posti_letto", disciplina="026", raggruppa="azienda", regime="ordinario")
        self.assertEqual(list(med["righe"][0]), ["anno", "posti_letto"])
        self.assertGreater(med["righe"][0]["posti_letto"], 0)
        # distretto; tra gli anni chiesti solo quelli presenti
        dist = await self.ok("posti_letto", anni=[anno, 1999], distretto="RICCIONE", raggruppa="distretto")
        self.assertEqual([(x["anno"], x["distretto"]) for x in dist["righe"]], [(anno, "DISTR. RICCIONE")])

    async def test_giornate(self):
        r = await self.ok("giornate_degenza", stabilimento="CATTOLICA", raggruppa="stabilimento")
        riga = r["righe"][0]
        self.assertEqual(riga["stabilimento"], "OSPEDALE CATTOLICA")
        self.assertEqual(riga["degenza_media_ordinaria"], round(riga["giornate_ordinario"] / riga["dimessi_ordinario"], 2))
        dh = await self.ok("giornate_degenza", regime="day_hospital", raggruppa="azienda")
        self.assertEqual(sorted(dh["righe"][0]), ["accessi_dh", "anno", "dimessi_dh"])
        self.assertTrue(any("provvisori" in a for a in r["avvisi"]) or r["anni"] != [2026])

    async def test_stato(self):
        r = await self.ok("stato_aggiornamento")
        self.assertTrue(r["attivo"])
        self.assertEqual(r["azienda"], "ROMAGNA")
        self.assertEqual(set(r["fonti"]), {"posti_letto", "degenze", "ospedali"})
        self.assertTrue(r["fonti"]["posti_letto"]["data_aggiornamento"])
        self.assertTrue(r["posti_letto"] and r["degenze"])


if __name__ == "__main__":
    unittest.main()
