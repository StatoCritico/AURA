"""Assistente specialistico con il server MCP (common/specialistica/sorgente.py e contesto.py): con il server
«specialistica» attivo in Archivi → Server MCP le fonti ufficiali arrivano da `cerca_fonti` (e `bandi_aperti`
se la domanda parla di bandi), con lo stesso contesto e le stesse `fonti_usate` del recupero interno; con il
server disattivato, non raggiungibile, in errore o per un altro ente si usa il recupero interno con un avviso.
Il server è l'applicazione di mcp-specialistica chiamata in memoria (nessuna rete), o un trasporto finto.
    python -m pytest common/tests/test_specialistica_mcp.py
"""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx

RADICE = Path(__file__).resolve().parents[2]
if str(RADICE / "mcp-specialistica" / "src") not in sys.path:
    sys.path.append(str(RADICE / "mcp-specialistica" / "src"))
sys.path.append(str(RADICE / "mcp-specialistica" / "tests"))

import servizio as SV  # noqa: E402
from test_servizio import ENTE, OGGI, prepara_database  # noqa: E402

from common.archivi.modelli import ServerMcp  # noqa: E402
from common.cifratura import cifra  # noqa: E402
from common.specialistica import contesto as C  # noqa: E402
from common.specialistica import sorgente as S  # noqa: E402

URL = "http://mcp-specialistica:8000/mcp"
SETTINGS = SimpleNamespace(specialistica_quota_ufficiali=0.6, specialistica_passaggi=10, chiave_cifratura="chiave-di-prova",
                           specialistica_mcp_timeout=5)  # fmt: skip


class Registro(httpx.AsyncBaseTransport):
    """Passa le richieste all'applicazione e ricorda strumenti chiamati e intestazioni."""

    def __init__(self, app):
        self.interno = httpx.ASGITransport(app=app)
        self.strumenti: list[str] = []
        self.intestazioni: list[dict] = []

    async def handle_async_request(self, request):
        import json

        corpo = json.loads(request.content or b"{}")
        if isinstance(corpo, dict) and corpo.get("method") == "tools/call":
            self.strumenti.append(corpo["params"]["name"])
        self.intestazioni.append(dict(request.headers))
        return await self.interno.handle_async_request(request)


class ConServerMcp(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore, self.sessioni = await prepara_database()
        self.servizio = SV.Servizio(self.sessioni, ente="regioni", oggi=OGGI)
        self.trasporto = Registro(SV.App(self.servizio))
        self.http = httpx.AsyncClient(transport=self.trasporto)
        async with self.sessioni() as db:
            db.add(ServerMcp(codice="specialistica", nome="Assistente specialistico", url=URL, attivo=True,
                             predefinito=True, esterno=False))  # fmt: skip
            await db.commit()

    async def asyncTearDown(self):
        await self.http.aclose()
        await self.motore.dispose()

    async def contesto(self, domanda="contributi teleriscaldamento", http=None, **kw):
        async with self.sessioni() as db:
            c = await C.costruisci(db, ente_id=ENTE, argomento="energia", domanda=domanda, fonti=C.Fonti(), budget=20000,
                                   settings=SETTINGS, regione="emilia_romagna", oggi=OGGI,
                                   http_mcp=self.http if http is None else http, **kw)  # fmt: skip
            await db.commit()
            return c

    async def _server(self, **campi):
        async with self.sessioni() as db:
            from sqlalchemy import select

            s = await db.scalar(select(ServerMcp).where(ServerMcp.codice == "specialistica"))
            for k, v in campi.items():
                setattr(s, k, v)
            await db.commit()

    async def test_via_mcp_come_interno(self):
        c = await self.contesto()
        self.assertEqual(c.via, S.MCP)
        self.assertEqual(self.trasporto.strumenti, ["cerca_fonti", "bandi_aperti"])  # «contributi»: anche i bandi
        self.assertFalse(any("Server MCP" in a for a in c.avvisi))
        self.assertIn("norma regionale – Emilia-Romagna", c.testo)
        self.assertIn("scadenza 31/12/2099", c.testo)
        # stesso contesto con il recupero interno (server disattivato), a parte l'avviso
        await self._server(attivo=False)
        interno = await self.contesto()
        self.assertEqual(interno.via, S.LOCALE)
        self.assertEqual(c.testo, interno.testo)
        self.assertEqual(c.fonti_usate, interno.fonti_usate)
        self.assertTrue(any("disattivato" in a for a in interno.avvisi))

    async def test_bandi_aggiunti_e_senza_bandi(self):
        c = await self.contesto("teleriscaldamento edifici pubblici")
        self.assertEqual(self.trasporto.strumenti, ["cerca_fonti"])  # la domanda non parla di bandi
        self.assertEqual(c.via, S.MCP)
        # un bando aperto che cerca_fonti non trova entra dalla scheda di bandi_aperti
        self.trasporto.strumenti.clear()
        c = await self.contesto("finanziamenti per il fotovoltaico")
        self.assertEqual(self.trasporto.strumenti, ["cerca_fonti", "bandi_aperti"])
        self.assertEqual(c.testo.count("Bando finto aperto"), 1)
        bando = next(f for f in c.fonti_usate if f["estremi"] == "Bando finto aperto sul teleriscaldamento")
        self.assertEqual((bando["tipo"], bando["scadenza"], bando["regione"]), ("documento", "2099-12-31", "emilia_romagna"))
        self.assertIn("Programma: PR FESR finto", c.testo)

    async def test_chiave_dalla_configurazione(self):
        self.servizio.chiave = "segreta"
        c = await self.contesto()
        self.assertEqual(c.via, S.LOCALE)  # senza chiave: 401, ripiego
        self.assertTrue(any("non risponde" in a and "Accesso negato" in a for a in c.avvisi))
        await self._server(intestazione="Authorization", segreto_cifrato=cifra("segreta", "chiave-di-prova"))
        c = await self.contesto()
        self.assertEqual(c.via, S.MCP)
        self.assertEqual(self.trasporto.intestazioni[-1]["authorization"], "Bearer segreta")

    async def test_ripiego(self):
        def rifiuta(request):
            raise httpx.ConnectError("Connessione rifiutata", request=request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(rifiuta)) as muto:
            with self.assertLogs("common.specialistica", "WARNING") as log:
                c = await self.contesto(http=muto)
        self.assertEqual(c.via, S.LOCALE)
        self.assertTrue(any("non risponde" in a and "recupero interno" in a for a in c.avvisi))
        self.assertTrue(any("recupero interno" in r for r in log.output))
        self.assertIn("norma regionale – Emilia-Romagna", c.testo)  # le fonti ci sono comunque
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500, text="guasto"))) as rotto:
            c = await self.contesto(http=rotto)
        self.assertEqual(c.via, S.LOCALE)
        # il server risponde per un altro ente
        def altro_ente(request):
            import json

            m = json.loads(request.content)
            if m.get("method") == "tools/call":
                dati = {"ente": "altro", "passaggi": []}
                return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": {
                    "content": [{"type": "text", "text": json.dumps(dati)}], "structuredContent": dati, "isError": False}})
            if "id" not in m:
                return httpx.Response(202)
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": {"protocolVersion": "2025-06-18"}})

        async with httpx.AsyncClient(transport=httpx.MockTransport(altro_ente)) as altro:
            c = await self.contesto(http=altro)
        self.assertEqual(c.via, S.LOCALE)
        self.assertTrue(any("«altro»" in a for a in c.avvisi))

    async def test_server_non_configurato(self):
        async with self.sessioni() as db:
            from sqlalchemy import delete

            await db.execute(delete(ServerMcp))
            await db.commit()
        c = await self.contesto()
        self.assertEqual(c.via, S.LOCALE)
        self.assertTrue(any("0112" in a for a in c.avvisi))
        self.assertEqual(self.trasporto.strumenti, [])

    def test_parla_di_bandi(self):
        for s in ("Ci sono bandi?", "contributi per il fotovoltaico", "fondi PNRR", "finanziamento regionale"):
            self.assertTrue(S.parla_di_bandi(s), s)
        for s in ("requisiti minimi degli edifici", "abbandono di rifiuti"):
            self.assertFalse(S.parla_di_bandi(s), s)


if __name__ == "__main__":
    unittest.main()
