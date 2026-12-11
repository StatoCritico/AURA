"""A2 - giro periodico dei testi dei documenti nel worker (worker/src/ricerca_documenti.py): primo giro
dopo l'avvio, uno alla volta, intervallo, giro disattivato, arresto che interrompe il giro; il giro
indicizza la cartella CONTRATTI con il converter finto di common/tests/test_ricerca_documenti.py.
    cd worker/tests && python test_ricerca_documenti_worker.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from common import testi_documenti as td  # noqa: E402
from common.models import Base, Ente, TestoDocumento  # noqa: E402
from common.nocobase import prova  # noqa: E402
from common.tests.test_ricerca_documenti import ConverterFinto, crea_archivio  # noqa: E402
from ricerca_documenti import PRIMO_GIRO, LavoriRicercaDocumenti  # noqa: E402

IMPOSTAZIONI = SimpleNamespace(chiave_cifratura="x", nocobase_ente="ausl", nocobase_database_url="")


class GiroLento:
    """Indicizzatore che resta nel giro finché non lo si libera (o lo si annulla)."""

    def __init__(self):
        self.giri = 0
        self.libera = asyncio.Event()

    async def giro(self):
        self.giri += 1
        await self.libera.wait()
        return {"nuovi": 0}


class RicercaDocumentiWorker(unittest.IsolatedAsyncioTestCase):
    async def test_intervallo_e_un_giro_alla_volta(self):
        lavori = LavoriRicercaDocumenti(None, IMPOSTAZIONI, None, sessionmaker_nocobase=object(),
                                        impostazioni=td.Impostazioni(intervallo_minuti=10))  # fmt: skip
        lento = lavori.indicizzatore = GiroLento()
        self.assertFalse(lavori.dovuto())  # appena avviato
        lavori._ultimo = time.monotonic() - 10 * 60 - 1 + 0  # come se il primo minuto fosse passato
        self.assertTrue(lavori.dovuto())
        await lavori.manutenzione()
        await asyncio.sleep(0)
        await lavori.manutenzione()  # in corso: nessun secondo giro
        self.assertEqual(lento.giri, 1)
        lento.libera.set()
        await lavori._giro
        self.assertFalse(lavori.dovuto())  # il prossimo tra dieci minuti
        lavori._ultimo -= 10 * 60
        self.assertTrue(lavori.dovuto())
        self.assertGreater(PRIMO_GIRO, 0)

    async def test_disattivato_e_arresto(self):
        spento = LavoriRicercaDocumenti(None, IMPOSTAZIONI, None, sessionmaker_nocobase=object(),
                                        impostazioni=td.Impostazioni(attiva=False))  # fmt: skip
        spento._ultimo = -1e9  # molto tempo fa, qualunque sia l'orologio monotono
        self.assertFalse(spento.dovuto())
        lavori = LavoriRicercaDocumenti(None, IMPOSTAZIONI, None, sessionmaker_nocobase=object(),
                                        impostazioni=td.Impostazioni())  # fmt: skip
        lavori.indicizzatore = GiroLento()
        lavori._ultimo = -1e9  # molto tempo fa, qualunque sia l'orologio monotono
        await lavori.manutenzione()
        await asyncio.sleep(0)
        await lavori.ferma()  # interrompe il giro in corso
        self.assertTrue(lavori._giro.cancelled())

    async def test_giro_indicizza_la_cartella(self):
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        radice = Path(cartella.name) / "CONTRATTI"
        radice.mkdir()
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(radice)
        self.addCleanup(os.environ.pop, "AURA_ARCHIVIO_CONTRATTI", None)
        crea_archivio(radice)
        motore = create_async_engine(f"sqlite+aiosqlite:///{cartella.name}/w.db")
        self.addAsyncCleanup(motore.dispose)
        async with motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(motore)
        fabbrica = async_sessionmaker(motore, expire_on_commit=False)
        async with fabbrica() as db:
            db.add(Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[]))
            await db.commit()
        lavori = LavoriRicercaDocumenti(fabbrica, IMPOSTAZIONI, ConverterFinto(), sessionmaker_nocobase=fabbrica,
                                        impostazioni=td.Impostazioni(max_file=3))  # fmt: skip
        esiti = await lavori.giro()
        self.assertEqual((esiti["nuovi"], esiti["estratti"]), (10, 3))  # al più 3 estrazioni per giro
        await lavori.giro()
        await lavori.giro()
        async with fabbrica() as db:
            stati = [s for s in (await db.scalars(select(TestoDocumento.stato))).all()]
        self.assertNotIn(td.IN_ATTESA, stati)
        self.assertEqual(stati.count(td.INDICIZZATO), 6)


if __name__ == "__main__":
    unittest.main()
