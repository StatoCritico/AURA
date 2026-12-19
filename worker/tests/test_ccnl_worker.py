"""CCNL nel worker (worker/src/ccnl.py): con la tabella vuota scarica i tre file del CNEL (finti, con un
trasporto HTTP finto) in un task, uno alla volta; poi niente fino al prossimo intervallo; «Aggiorna ora»
in coda parte al giro successivo; con le tabelle mancanti non si ferma.
    cd worker/tests && python test_ccnl_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

import httpx  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from ccnl import LavoriCcnl  # noqa: E402
from common.ccnl import aggiornamento as A  # noqa: E402
from common.ccnl import elenco as E  # noqa: E402
from common.ccnl.modelli import AggiornamentoCcnl, CcnlAteco, ContrattoCollettivo  # noqa: E402
from common.models import Base  # noqa: E402
from common.tests import ccnl_finti as F  # noqa: E402


@mock.patch.multiple(A, MINIMO_RIEPILOGO=3, MINIMO_SETTORE=2)
class LavoriCcnlProva(unittest.TestCase):
    def test_giro(self):
        async def prova():
            with tempfile.TemporaryDirectory() as cartella:
                motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/w.db")
                sm = async_sessionmaker(motore, expire_on_commit=False)
                lavori = LavoriCcnl(sm)
                # tabelle mancanti: nessun errore, nessun avvio
                self.assertFalse(await lavori.manutenzione())
                async with motore.begin() as c:
                    await c.run_sync(Base.metadata.create_all, tables=[
                        ContrattoCollettivo.__table__, CcnlAteco.__table__, AggiornamentoCcnl.__table__])  # fmt: skip
                file = {A.BASE_URL + n: getattr(F, t)() for t, n in A.FILE_CNEL.items()}
                richieste = []

                def risposta(req):
                    richieste.append(str(req.url))
                    return httpx.Response(200, content=file[str(req.url)])

                async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as client:
                    lavori.client = client
                    self.assertTrue(await lavori.manutenzione())
                    self.assertFalse(await lavori.manutenzione())  # uno alla volta
                    await lavori._task
                    self.assertEqual(len(richieste), 3)
                    self.assertFalse(await lavori.manutenzione())  # aggiornato: niente fino all'intervallo
                    async with sm() as s:
                        await A.richiedi(s, "cnel", "admin")  # «Aggiorna ora»
                        await s.commit()
                    self.assertTrue(await lavori.manutenzione())
                    await lavori._task
                    self.assertEqual(len(richieste), 6)
                async with sm() as s:
                    stati = (await s.scalars(select(AggiornamentoCcnl.stato))).all()
                    n = len((await s.scalars(select(ContrattoCollettivo))).all())
                self.assertEqual((stati, n), (["fatto", "fatto"], 8))
                await lavori.ferma()
                await motore.dispose()
            E.imposta(None)

        asyncio.run(prova())


if __name__ == "__main__":
    unittest.main()
