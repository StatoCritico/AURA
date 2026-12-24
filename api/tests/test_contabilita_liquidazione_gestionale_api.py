"""Liquidazione con il gestionale contabile SIMULATO (common/tests/contabilita_gestionale_finto.py): prelievo dal web service, ripiego
sulla cartella. Si salta dove l'area del collegamento non è installata.

    cd api/tests && python test_contabilita_liquidazione_gestionale_api.py
"""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

import httpx  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

import test_contabilita_liquidazione_api as base  # noqa: E402
from common.tests import fatture_finte as FF  # noqa: E402

try:
    from common.contabilita.gestionale import soap as S
    from common.contabilita.gestionale import wsdl as W
    from common.contabilita.gestionale.modelli import CollegamentoContabile
    from common.tests import contabilita_gestionale_finto as G
except ImportError:
    G = None


@unittest.skipIf(G is None, "area del collegamento non installata")
class ConGestionale(base.LiquidazioneApi):
    def setUp(self):
        super().setUp()
        S._SESSIONI.clear()
        self.finto = G.Gestionale([("D1", "1", "05/11/2026", FF.CIG1, "1.220,00", "R"), ("D2", "2", "06/11/2026", FF.CIG2, "2.440,00", "R"),
                                   ("D3", "3", "07/11/2026", "Z000000000", "10,00", "R"), ("D4", "4", "07/11/2026", FF.CIG1, "122,00", "R")],
                                  {f"D{n}": G.fattura_xml(str(n), f"2026-11-0{4 + n}", imp, c) for n, imp, c in
                                   ((1, "1000.00", FF.CIG1), (2, "2000.00", FF.CIG2), (4, "100.00", FF.CIG1))})  # fmt: skip
        p = mock.patch.object(S, "crea_http_da", lambda _s: self.finto.http())
        p.start()
        self.addCleanup(p.stop)

        async def configura():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                db.add(CollegamentoContabile(ente_id=self.ente_id, tipo="soap", autenticazione="nessuna", endpoint=G.BASE + "/ws", attivo=True,
                                             mappatura=G.MAPPATURA, struttura=await W.leggi(file={"finto.wsdl": G.WSDL, "ws": G.XSD_TIPI})))  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(configura())

    def test_prelievo(self):
        r = self._x(self.rup, "post", "/preleva", {"dal": "2026-11-01", "al": "2026-11-30"})
        self.assertEqual((r["fonte"], r["nuove"]), ("soap", 3), r)
        self.assertTrue(any("non hanno un CIG" in a for a in r["avvisi"]), r["avvisi"])
        self.assertNotIn("numero", next(x for x in r["file"] if x["file"] == "D2"))
        self.assertEqual(self._x(self.rup, "post", "/preleva", {"dal": "2026-11-01", "al": "2026-11-30"})["nuove"], 0)
        self.assertEqual([c["disponibile"] for c in self._x(self.rup, "get", "/situazione")["canali"]], [True, True])

    def test_gestionale_fermo(self):
        self._deponi(a__xml=FF.semplice())
        self.finto.guasto = httpx.ConnectError("spento")
        r = self._x(self.rup, "post", "/preleva", {}, 502)
        self.assertEqual(r["detail"]["codice"], "gestionale")
        self.assertEqual(self._x(self.rup, "post", "/preleva", {"solo_cartella": True})["nuove"], 1)


for _nome in [n for n in vars(base.LiquidazioneApi) if n.startswith("test_")]:
    setattr(ConGestionale, _nome, None)  # eredita solo gli attrezzi: quelle prove girano nel loro file


if __name__ == "__main__":
    unittest.main()
