"""Collegamenti con gli ACDat nel worker (worker/src/acdat.py), con gli ACDat finti: verifica all'avvio che non blocca, uno spento
che non ferma gli altri, verifiche dovute, allineamento periodico, coda dei documenti, invii, ripresa dopo un arresto.
    cd worker/tests && python test_acdat_worker.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src"), str(RADICE / "common" / "tests")]

import httpx  # noqa: E402
from acdat_finto import AcdatFinto  # noqa: E402
from bim_finto import IFC  # noqa: E402
from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import acdat as W  # noqa: E402
from common.acdat import modelli as M  # noqa: E402
from common.bim import modelli as BM  # noqa: E402
from common.cifratura import cifra  # noqa: E402
from common.models import Base, Ente  # noqa: E402

CHIAVE = "chiave-di-prova"
SETTINGS = types.SimpleNamespace(worker_max_tentativi=2, chiave_cifratura=CHIAVE, tz=ZoneInfo("Europe/Rome"), acdat_ca_file="")


class AcdatWorker(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        (Path(self.t.name) / "archivio" / "BIM").mkdir(parents=True)
        env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": f"{self.t.name}/archivio", "AURA_SOTTOCARTELLA_BIM": "BIM"})
        env.start()
        self.addCleanup(env.stop)
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.t.name}/x.db")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        self.finti: dict[str, AcdatFinto] = {}

        async def smista(r: httpx.Request) -> httpx.Response:
            return await self.finti[r.url.host](r)

        self.http = httpx.AsyncClient(transport=httpx.MockTransport(smista))
        self.w = W.LavoriAcdat(self.S, SETTINGS, http=self.http)
        async with self.S() as db:
            e = Ente(codice="e", nome="Ente", dati_json={}, moduli_json=[])
            db.add(e)
            await db.commit()
            self.ente = e.id

    async def asyncTearDown(self):
        await self.w.ferma()
        await self.http.aclose()
        await self.motore.dispose()

    async def collega(self, host: str, f: AcdatFinto | None = None) -> str:
        self.finti[host] = f or AcdatFinto(base=f"https://{host}")
        async with self.S() as db:
            c = M.AcdatCollegamento(ente_id=self.ente, nome=host, url_base=f"https://{host}", tipo_accesso="bearer", segreto_cifrato=cifra("fisso", CHIAVE))
            db.add(c)
            await db.commit()
            return c.id

    async def uno(self, classe, *dove):
        async with self.S() as db:
            return await db.scalar(select(classe).where(*dove))

    async def salva(self, classe, **valori):
        async with self.S() as db:
            await db.execute(update(classe).values(**valori))
            await db.commit()

    async def giro(self):
        await self.w.giro()
        await self.w.attendi()

    async def test_avvio_non_blocca_e_uno_spento_non_ferma_gli_altri(self):
        ids = [await self.collega(f"a{i}.example.org") for i in range(4)]
        self.finti["a0.example.org"].guasti["versions"] = httpx.ConnectError("spento")
        self.finti["a1.example.org"].guasti["versions"] = 1.0  # lento
        self.finti["a2.example.org"].guasti["versions"] = httpx.Response(200, content=b"{rotto")
        inizio = time.perf_counter()
        await self.w.giro()
        self.assertLess(time.perf_counter() - inizio, 0.9)  # il giro non aspetta le verifiche
        await self.w.attendi()
        stati = [(await self.uno(M.AcdatCollegamento, M.AcdatCollegamento.id == i)).stato for i in ids]
        self.assertEqual(stati, ["non_raggiungibile", "ok", "non_valido", "ok"])

    async def test_verifiche_dovute(self):
        await self.collega("a.example.org")
        await self.giro()
        prossima = (await self.uno(M.AcdatCollegamento)).prossima_verifica
        self.assertGreater(prossima, BM.adesso() + timedelta(hours=23))
        n = len(self.finti["a.example.org"].richieste)
        await self.giro()
        self.assertEqual(len(self.finti["a.example.org"].richieste), n)  # non è ora
        await self.salva(M.AcdatCollegamento, prossima_verifica=BM.adesso() - timedelta(minutes=1))
        await self.giro()
        self.assertGreater(len(self.finti["a.example.org"].richieste), n)
        await self.salva(M.AcdatCollegamento, prossima_verifica=BM.adesso() - timedelta(minutes=1), attivo=False)
        n = len(self.finti["a.example.org"].richieste)
        await self.giro()
        self.assertEqual(len(self.finti["a.example.org"].richieste), n)

    async def test_allineamento_periodico(self):
        c = await self.collega("a.example.org")
        self.finti["a.example.org"].nuovo_topic()
        await self.giro()
        async with self.S() as db:
            db.add(M.AcdatProgetto(ente_id=self.ente, collegamento_id=c, esterno_id="P1", nome="P", ogni_minuti=30))
            await db.commit()
        await self.giro()
        self.assertEqual((await self.uno(BM.BimSegnalazione)).titolo, "Tubo contro trave")
        p = await self.uno(M.AcdatProgetto)
        self.assertIsNotNone(p.allineato_il)
        self.assertGreater(p.prossimo_il, BM.adesso() + timedelta(minutes=28))
        self.assertEqual(self.finti["a.example.org"].scritture, [])  # il worker non scrive nell'ACDat

    async def _documento(self, c: str, **campi) -> str:
        f = self.finti["a.example.org"]
        i = f.nuovo_documento(IFC)
        async with self.S() as db:
            d = M.AcdatDocumento(**({"ente_id": self.ente, "collegamento_id": c, "esterno_id": i, "versione_esterna": "v1", "indice_esterno": 1, "titolo": "M",
                                     "nome_file": "m.ifc", "dimensione": len(IFC), "stato": "in_coda", "segue": True,
                                     "link": {k: v["url"] for k, v in f.versione(i, 1)["links"].items()}} | campi))  # fmt: skip
            db.add(d)
            await db.commit()
            return d.id

    async def test_documenti_in_coda(self):
        c = await self.collega("a.example.org")
        await self.giro()
        await self._documento(c)
        f = self.finti["a.example.org"]
        f.guasti["/download"] = 503
        await self.giro()
        d = await self.uno(M.AcdatDocumento)
        self.assertEqual((d.stato, d.tentativi, "503" in d.errore, d.prossimo_il > BM.adesso()), ("in_coda", 1, True, True))
        f.guasti.clear()
        await self.salva(M.AcdatDocumento, prossimo_il=None)
        await self.giro()
        d = await self.uno(M.AcdatDocumento)
        self.assertEqual((d.stato, d.errore), ("importato", None))
        self.assertEqual((await self.uno(BM.BimVersione)).stato, "in_coda")  # la converte il worker del BIM

    async def test_documento_rifiutato(self):
        c = await self.collega("a.example.org")
        await self.giro()
        await self._documento(c, nome_file="x.exe")
        await self.giro()
        d = await self.uno(M.AcdatDocumento)
        self.assertEqual((d.stato, d.tentativi), ("errore", 1))

    async def test_ripresa(self):
        c = await self.collega("a.example.org")
        await self._documento(c, stato="in_corso", worker="altro:1", battito_il=BM.adesso() - timedelta(minutes=10))
        async with self.S() as db:
            db.add(M.AcdatOperazione(ente_id=self.ente, collegamento_id=c, user_id="u", username="u", tipo="invio_documenti", stato="in_corso", worker="altro:1",
                                     battito_il=BM.adesso() - timedelta(minutes=10), scade_il=BM.adesso()))  # fmt: skip
            await db.commit()
        await self.giro()
        await self.giro()
        self.assertEqual((await self.uno(M.AcdatDocumento)).stato, "importato")
        o = await self.uno(M.AcdatOperazione)
        self.assertEqual((o.stato, "Interrotto a metà" in o.errore), ("errore", True))  # un invio non si ripete da solo

    async def test_senza_migrazione(self):
        async with self.motore.begin() as db:
            await db.run_sync(lambda s: Base.metadata.drop_all(s, tables=[t for n, t in Base.metadata.tables.items() if n.startswith("acdat_")]))
        with self.assertLogs("worker.acdat", "WARNING") as r:
            self.w.controlla()
            await asyncio.sleep(0.3)
        self.assertIn("0213", r.output[0])
        await self.w.ferma()

    async def test_scadenze(self):
        c = await self.collega("a.example.org")
        async with self.S() as db:
            db.add(M.AcdatOperazione(ente_id=self.ente, collegamento_id=c, user_id="u", username="u", tipo="selezione", stato="attesa", segreti_cifrati="x",
                                     scade_il=BM.adesso() - timedelta(minutes=1)))  # fmt: skip
            await db.commit()
        await self.giro()
        o = await self.uno(M.AcdatOperazione)
        self.assertEqual((o.stato, o.segreti_cifrati), ("annullata", None))


if __name__ == "__main__":
    unittest.main()
