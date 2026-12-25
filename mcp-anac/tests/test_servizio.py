"""mcp-anac: protocollo, chiave, ente e strumenti su SQLite, con la copia scritta dal giro sul portale ANAC finto
(common/tests/anac_finti.py) e i contratti del campione. Nessuna rete.
    cd mcp-anac/tests && python test_servizio.py
"""

from __future__ import annotations

import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "mcp-anac" / "src")]

import httpx  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import servizio as SV  # noqa: E402
from common import mcp_client, rete  # noqa: E402
from common.anac import aggiorna, in_linea  # noqa: E402
from common.anac import modelli as M  # noqa: E402
from common.models import Base, Ente  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.tests import anac_finti as F  # noqa: E402

STRUMENTI = ["cerca_contratti", "scheda_cig", "verifica_cig", "confronta_registro", "contratti_operatore", "schede_mancanti",
             "stato_aggiornamento"]  # fmt: skip


def client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://mcp-anac:8000")


class Servizio(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore = create_async_engine("sqlite+aiosqlite://")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(self.motore)
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.S() as db:
            ente = Ente(codice="ausl", nome="Azienda di prova", dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            db.add(M.AnacImpostazioni(ente_id=ente.id, codice_fiscale=F.CF, dal_anno=2023, richiesto_il=M.adesso()))
            await db.commit()
        with mock.patch.object(rete, "verifica_url", lambda u: u):
            await aggiorna.giro(self.S, http=F.client(), pausa=0, adesso=lambda: M.datetime(2026, 12, 22, 10))
        self.in_linea = {}
        self.app = SV.App(SV.Servizio(self.S, ente="ausl", ente_archivio="ausl", cerca_in_linea=self._in_linea))
        self.http = client(self.app)

    async def asyncTearDown(self):
        await self.http.aclose()
        await self.motore.dispose()

    async def _in_linea(self, cig):
        r = self.in_linea.get(cig)
        if isinstance(r, Exception):
            raise r
        return r

    async def rpc(self, metodo, parametri=None, http=None):
        return await (http or self.http).post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": metodo, "params": parametri or {}})

    async def ok(self, nome, **argomenti):
        ris = (await self.rpc("tools/call", {"name": nome, "arguments": argomenti})).json()["result"]
        self.assertFalse(ris["isError"], ris)
        return ris["structuredContent"]

    async def errore(self, nome, http=None, **argomenti):
        ris = (await self.rpc("tools/call", {"name": nome, "arguments": argomenti}, http)).json()["result"]
        self.assertTrue(ris["isError"], ris)
        return ris["structuredContent"]["errore"]

    async def test_protocollo_e_chiave(self):
        strumenti = (await self.rpc("tools/list")).json()["result"]["tools"]
        self.assertEqual([s["name"] for s in strumenti], STRUMENTI)
        self.assertTrue(all(s["annotations"]["readOnlyHint"] for s in strumenti))
        self.assertEqual((await self.http.get("/ready")).json()["ente"], "ausl")
        async with client(SV.App(SV.Servizio(self.S, ente="ausl", chiave="segreta"))) as h:
            self.assertEqual((await self.rpc("ping", http=h)).status_code, 401)
            esito = await mcp_client.prova("http://mcp-anac:8000/mcp", {"Authorization": "Bearer segreta"}, http=h)
            self.assertEqual([s["nome"] for s in esito.strumenti], STRUMENTI)

    async def test_ricerca_e_scheda(self):
        r = await self.ok("cerca_contratti", testo="caldaia distretto")
        self.assertEqual([(c["cig"], c["importo_lotto"]) for c in r["contratti"]], [("B123456789", 40000.0)])
        self.assertIn("CC BY-SA", r["fonte"])
        self.assertTrue(r["contratti"][0]["contratto_aura"])
        self.assertEqual((await self.ok("cerca_contratti", cup="J91B25000010005"))["trovati"], 1)
        self.assertEqual((await self.ok("cerca_contratti", cpv="4422"))["trovati"], 1)
        self.assertEqual((await self.ok("cerca_contratti", solo_in_aura=True))["trovati"], 1)
        s = await self.ok("scheda_cig", cig="b123456789")
        self.assertEqual(s["schede"]["aggiudicazioni"][0]["importo_aggiudicazione"], "39000.0")
        self.assertEqual(s["schede_assenti"], ["fine-contratto"])
        self.assertIn("verifica_cig", await self.errore("scheda_cig", cig="B0CFCD3CF6"))

    async def test_verifica(self):
        r = await self.ok("verifica_cig", cig="B0CFCD3CF7")  # controllo sbagliato
        self.assertFalse(r["trovato"])
        self.assertIn("B0CFCD3CF6", r["altre_correzioni_possibili"])
        self.in_linea["B0CFCD3CF6"] = {"cig": "B0CFCD3CF6", "importo": 965.88, "cf_stazione_appaltante": "09999999999"}
        r = await self.ok("verifica_cig", cig="B0CFCD3CF6")
        self.assertEqual((r["trovato"], r["origine"]), (True, "ANAC in linea"))
        self.assertIn("altra stazione appaltante", r["avviso"])
        self.in_linea["B0CFCD3CF6"] = in_linea.NonRaggiungibile("tempo scaduto")
        r = await self.ok("verifica_cig", cig="B0CFCD3CF6")
        self.assertNotIn("trovato", r)  # non si sa: mai «non esiste»
        self.assertIn("non raggiungibile", r["avviso"])

    async def test_confronto_operatore_schede(self):
        r = await self.ok("confronta_registro")
        diff = {x["cig"]: x["differenze"] for x in r["righe"]}
        self.assertEqual(diff["B123456789"]["importo contrattuale €"], {"aura": 38500.0, "anac": 39000.0})
        self.assertIn("AD5", (await self.ok("confronta_registro", tipo="assenti"))["avviso"])
        for cercato in ("impianti nuovi", "09876543210"):
            o = await self.ok("contratti_operatore", operatore=cercato)
            self.assertEqual((o["trovati"], o["somma_aggiudicata"]), (1, 39000.0))
        self.assertIn("tre lettere", await self.errore("contratti_operatore", operatore=" a "))
        m = await self.ok("schede_mancanti")
        self.assertEqual(m["conteggi"], {"senza_aggiudicazione": 0, "senza_avvio": 0, "termine_passato_senza_fine": 0})
        self.assertEqual((await self.ok("stato_aggiornamento"))["cig_per_anno"], {"2023": 1, "2025": 1, "2026": 1})

    async def test_persone_fisiche(self):
        async with self.S() as db:
            ente = await db.scalar(SV.select(Ente.id))
            db.add(M.AnacScheda(ente_id=ente, cig="B000000002", tipo="aggiudicatari", chiave="x", data_fonte=date(2026, 1, 1),
                                dati={"codice_fiscale": "BNCMRA80A41H294X", "denominazione": "ING. BIANCHI MARIA"}))
            await db.commit()
        for r in (await self.ok("scheda_cig", cig="B000000002"), await self.ok("contratti_operatore", operatore="bianchi")):
            self.assertNotIn("BNCMRA80A41H294X", json.dumps(r))
            self.assertIn("BIANCHI", json.dumps(r))

    async def test_contratti_di_un_altro_ente(self):
        async with client(SV.App(SV.Servizio(self.S, ente="ausl", ente_archivio="altro"))) as h:
            self.assertIn("non sono disponibili", await self.errore("confronta_registro", http=h))


if __name__ == "__main__":
    unittest.main()
