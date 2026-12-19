"""RAG degli archivi nell'assistente specialistico (common/specialistica/contesto.py con common/rag_archivi):
con «Integra con il RAG» e un server «rag» attivo in Archivi → Server MCP, i passaggi degli archivi entrano nel
contesto con l'etichetta [R], dopo i documenti della sessione e nella stessa quota; un server per un altro ente
o che non risponde dà un avviso. Il server è l'applicazione di mcp-rag (adattatore «memoria») in memoria.
    python -m pytest common/tests/test_rag_archivi.py
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import httpx

RADICE = Path(__file__).resolve().parents[2]
sys.path.append(str(RADICE / "mcp-specialistica" / "tests"))
if str(RADICE / "mcp-specialistica" / "src") not in sys.path:
    sys.path.append(str(RADICE / "mcp-specialistica" / "src"))

from test_servizio import ENTE, OGGI, prepara_database  # noqa: E402  (mcp-specialistica: ente «regioni»)

from common.archivi.modelli import ServerMcp  # noqa: E402
from common.rag_archivi import adattatori as AD  # noqa: E402
from common.rag_archivi import sorgente as RA  # noqa: E402
from common.specialistica import contesto as C  # noqa: E402


def _servizio_rag():
    """mcp-rag/src/servizio.py con un nome proprio (anche mcp-specialistica ha un modulo «servizio»)."""
    spec = importlib.util.spec_from_file_location("servizio_mcp_rag", RADICE / "mcp-rag" / "src" / "servizio.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


SV = _servizio_rag()
SETTINGS = SimpleNamespace(specialistica_quota_ufficiali=0.6, specialistica_passaggi=10, chiave_cifratura="chiave-di-prova",
                           specialistica_mcp_timeout=5, rag_mcp_timeout=5, rag_mcp_passaggi=4)  # fmt: skip
DOCUMENTI = [{"archivio": "atti", "id": "d1", "nome": "Delibera_teleriscaldamento.pdf",
              "sezioni": ["Premesse.", "Allacciamento degli edifici dell'ente alla rete di teleriscaldamento."]}]  # fmt: skip
SESSIONE = [{"doc_id": "s1", "file_name": "Caricato.pdf", "parent_index": 0, "content": "Teleriscaldamento: nota caricata."}]


def app_rag(ente: str):
    conf = SV.Configurazione(adattatore="memoria", ente=ente)
    conf._adattatore, conf._chiave_adattatore = AD.crea("memoria", documenti=DOCUMENTI), ("memoria", "")
    return SV.App(SV.Servizio(conf))


class ContestoConArchivi(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore, self.sessioni = await prepara_database()
        async with self.sessioni() as db:
            db.add(ServerMcp(codice="rag", nome="RAG degli archivi", url="http://mcp-rag:8000/mcp", attivo=True,
                             predefinito=True, esterno=False))  # fmt: skip
            await db.commit()

    async def asyncTearDown(self):
        RA._HTTP = None
        await self.motore.dispose()

    async def contesto(self, ente="regioni", rag=True, passaggi_rag=None):
        RA._HTTP = httpx.AsyncClient(transport=httpx.ASGITransport(app=app_rag(ente)))
        try:
            async with self.sessioni() as db:
                c = await C.costruisci(db, ente_id=ENTE, argomento="energia", domanda="allacciamento teleriscaldamento",
                                       fonti=C.Fonti(rag=rag), budget=20000, settings=SETTINGS, regione="emilia_romagna",
                                       oggi=OGGI, passaggi_rag=passaggi_rag)  # fmt: skip
                await db.commit()
                return c
        finally:
            await RA._HTTP.aclose()

    async def test_passaggi_degli_archivi(self):
        c = await self.contesto(passaggi_rag=SESSIONE)
        rag = [b for b in c.blocchi if b.startswith("<<< [R")]
        self.assertEqual(len(rag), 2)
        self.assertIn("[R1] Caricato.pdf, parte 1 (RAG dell'ente)", rag[0])
        self.assertIn("[R2] Delibera_teleriscaldamento.pdf, parte 2 (archivio «atti» del RAG dell'ente)", rag[1])
        fonte = next(f for f in c.fonti_usate if f["estremi"] == "Delibera_teleriscaldamento.pdf")
        self.assertEqual((fonte["tipo"], fonte["ambito"], fonte["riferimento"]), ("rag", "atti", "parte 2"))
        self.assertTrue(any(b.startswith("<<< [N") for b in c.blocchi))  # le fonti ufficiali restano

    async def test_senza_integra_rag(self):
        c = await self.contesto(rag=False)
        self.assertFalse([b for b in c.blocchi if b.startswith("<<< [R")])

    async def test_server_di_un_altro_ente(self):
        c = await self.contesto(ente="altro")
        self.assertFalse([b for b in c.blocchi if b.startswith("<<< [R")])
        self.assertTrue(any("risponde per l'ente «altro»" in a for a in c.avvisi))


if __name__ == "__main__":
    unittest.main()
