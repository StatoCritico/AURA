"""mcp-protocollo: protocollo MCP, chiave e strumenti su SQLite, con la corrispondenza ricostruita da cartelle temporanee e il web
service finto (common/tests/protocollo_finto.py). Nessuna rete.
    cd mcp-protocollo/tests && python test_servizio.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "mcp-protocollo" / "src")]

import httpx  # noqa: E402
from sqlalchemy import text  # noqa: E402

import servizio as SV  # noqa: E402
from common.corrispondenza import modelli as M  # noqa: E402
from common.tests import protocollo_finto as PF  # noqa: E402
from common.tests import test_corrispondenza as TC  # noqa: E402

STRUMENTI = ["cerca_corrispondenza", "cronologia_contratto", "scheda_protocollo", "verifica_protocollo", "lettere_senza_risposta", "stato_protocollo"]


class Servizio(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.archivio = TC.Archivio("giro")
        await self.archivio.asyncSetUp()
        self.addAsyncCleanup(self._chiudi)
        await self.archivio.giro()
        S = self.archivio.fabbrica
        async with S() as db:
            self.codice = await db.scalar(text("SELECT codice FROM contratti WHERE id=1"))
            db.add(M.ProtocolloImpostazioni(ente_id=self.archivio.ente_id, attivo=True, url=PF.URL))
            await db.commit()
        self.finto = PF.Finto([PF.documento(2026, 77, "2026-01-02T09:00:00", "A", "Certificato medico", ["ROSSI MARIO"])])
        self.S = S
        self.http = self._client()

    async def _chiudi(self):
        await self.http.aclose()
        await self.archivio.asyncTearDown()
        self.archivio.doCleanups()

    def _client(self, **k):
        app = SV.App(SV.Servizio(self.S, ente="ausl", ente_archivio="ausl", crea_protocollo=self.finto.crea, **k))
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://mcp-protocollo:8000")

    async def rpc(self, metodo, parametri=None, http=None):
        return await (http or self.http).post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": metodo, "params": parametri or {}})

    async def chiama(self, nome, errore=False, **a):
        r = (await self.rpc("tools/call", {"name": nome, "arguments": a})).json()["result"]
        self.assertEqual(r["isError"], errore, r)
        return r["structuredContent"]

    async def test_protocollo_e_chiave(self):
        t = (await self.rpc("tools/list")).json()["result"]["tools"]
        self.assertEqual([x["name"] for x in t], STRUMENTI)
        self.assertTrue(all(x["annotations"]["readOnlyHint"] for x in t))
        self.assertEqual((await self.http.get("/ready")).json()["ente"], "ausl")
        async with self._client(chiave="segreta") as h:
            self.assertEqual((await self.rpc("ping", http=h)).status_code, 401)

    async def test_strumenti(self):
        r = await self.chiama("cronologia_contratto", contratto=self.codice)
        self.assertEqual((r["ingresso"], r["uscita"], r["corrispondenza"][1]["in_risposta_a"]), (2, 1, "1000/2026"))
        self.assertEqual((await self.chiama("cerca_corrispondenza", testo="richiesta", verso="uscita"))["trovate"], 1)
        self.assertEqual((await self.chiama("cerca_corrispondenza", contratto=self.codice, dal="2026-03-05"))["trovate"], 3)
        r = await self.chiama("lettere_senza_risposta", contratto=self.codice)
        self.assertNotIn("1000/2026", str(r["lettere"]))
        self.assertEqual((await self.chiama("scheda_protocollo", anno=2026, numero=1000))["in_contratti"][0]["oggetto"], "Richiesta di documenti")
        self.assertEqual((await self.chiama("stato_protocollo"))["scambi"], 5)
        await self.chiama("cronologia_contratto", errore=True, contratto="99Z99")

    async def test_niente_dati_di_estranei(self):
        r = await self.chiama("verifica_protocollo", anno=2026, numero=77, data="2026-01-02")
        self.assertEqual((r["esiste"], r["data_concorda"], r["collegato_a_un_contratto"]), (True, True, False))
        self.assertNotIn("medico", str(r))
        self.assertNotIn("ROSSI", str(r))
        self.assertIn("non è collegato", (await self.chiama("scheda_protocollo", errore=True, anno=2026, numero=77))["errore"])
        self.assertFalse((await self.chiama("verifica_protocollo", anno=2026, numero=78))["esiste"])
        self.finto.guasto = httpx.ConnectError("giù")
        self.assertNotIn("esiste", await self.chiama("verifica_protocollo", anno=2026, numero=78))


if __name__ == "__main__":
    unittest.main()
