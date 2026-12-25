"""Coda del BIM nel worker (worker/src/bim.py) con il servizio finto: conversione, 429 e servizio spento senza consumare
tentativi, errori definitivi e ritentati, archivio non montato, ripresa dopo un riavvio, limite per ente, modello eliminato.
    cd worker/tests && python test_bim_worker.py
"""

from __future__ import annotations

import asyncio
import gzip
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src"), str(RADICE / "common" / "tests")]

import httpx  # noqa: E402
from bim_finto import IFC, ServizioFinto  # noqa: E402
from sqlalchemy import update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import bim as W  # noqa: E402
from common.bim import modelli as M  # noqa: E402
from common.bim import verifiche as V  # noqa: E402
from common.models import Base, Ente  # noqa: E402

SETTINGS = types.SimpleNamespace(worker_max_tentativi=3)


class BimWorker(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.radice = Path(self.t.name) / "archivio"
        (self.radice / "BIM").mkdir(parents=True)
        env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(self.radice), "AURA_SOTTOCARTELLA_BIM": "BIM"})
        env.start()
        self.addCleanup(env.stop)
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.t.name}/x.db")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        self.servizio = ServizioFinto()
        self.w = self._worker()
        async with self.S() as db:
            ente = Ente(codice="e", nome="Ente", dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            self.ente = ente.id
            m = M.BimModello(ente_id=ente.id, titolo="M")
            db.add(m)
            await db.commit()
            self.modello = m.id

    async def asyncTearDown(self):
        await self.w.ferma()
        await self.motore.dispose()

    def _worker(self):
        return W.LavoriBim(self.S, SETTINGS, self.servizio.cliente())

    async def _versione(self, numero=1, file=True, **k) -> str:
        cartella = f"_senza_sede/{self.modello}/v{numero:02d}"
        if file:
            (self.radice / "BIM" / cartella).mkdir(parents=True)
            (self.radice / "BIM" / cartella / "originale.ifc").write_bytes(IFC)
        async with self.S() as db:
            v = M.BimVersione(ente_id=self.ente, modello_id=self.modello, numero=numero, nome_file="a.ifc", sha256="0" * 64, dimensione=len(IFC), cartella=cartella, **k)
            db.add(v)
            await db.commit()
            return v.id

    async def _giro(self, w=None) -> int:
        w = w or self.w
        n = await w.giro()
        await w.attendi()
        return n

    async def _leggi(self, id_, classe=M.BimVersione):
        async with self.S() as db:
            o = await db.get(classe, id_)
            return o

    async def _anticipa(self, classe=M.BimVersione):
        async with self.S() as db:
            await db.execute(update(classe).values(prossimo_il=None))
            await db.commit()

    async def test_conversione(self):
        id_ = await self._versione()
        self.assertEqual(await self._giro(), 1)
        v = await self._leggi(id_)
        self.assertEqual((v.stato, v.errore, v.schema_ifc, v.statistiche["elementi"], v.tentativi, v.worker), ("pronto", None, "IFC4", 3, 1, None))
        cartella = self.radice / "BIM" / v.cartella
        self.assertEqual(sorted(p.name for p in cartella.iterdir()), ["indice.json.gz", "modello.frag", "originale.ifc"])
        self.assertEqual(len(json.loads(gzip.decompress((cartella / "indice.json.gz").read_bytes()))["elementi"]), 3)
        self.assertEqual(await self._giro(), 0)

    async def test_servizio_spento_e_occupato_restano_in_coda(self):
        id_ = await self._versione()
        for guasto, parola in ((httpx.ConnectError("x"), "non è raggiungibile"), ((429, "pieno", {"Retry-After": "7"}), "altre lavorazioni"),
                               ((503, "riavvio"), "non è disponibile")) * 2:  # fmt: skip
            self.servizio.guasti = [guasto]
            self.assertEqual(await self._giro(), 1)
            v = await self._leggi(id_)
            self.assertEqual((v.stato, v.tentativi), ("in_coda", 0))
            self.assertIn(parola, v.errore)
            self.assertGreater(v.prossimo_il, M.adesso())
            self.assertEqual(await self._giro(), 0)  # non insiste
            await self._anticipa()
        senza = W.LavoriBim(self.S, types.SimpleNamespace())  # BIM_URL vuota
        await self._giro(senza)
        self.assertIn("BIM_URL", (await self._leggi(id_)).errore)
        await self._anticipa()
        await self._giro()
        self.assertEqual((await self._leggi(id_)).stato, "pronto")

    async def test_errori(self):
        id_ = await self._versione()
        self.servizio.guasti = [(422, "Il file non è un IFC valido")]
        await self._giro()
        v = await self._leggi(id_)
        self.assertEqual((v.stato, v.errore), ("errore", "Il file non è un IFC valido"))
        due = await self._versione(2)
        self.servizio.guasti = [(500, "memoria"), httpx.ReadTimeout("x"), httpx.RemoteProtocolError("x")]
        for n in (1, 2, 3):
            await self._giro()
            v = await self._leggi(due)
            self.assertEqual((v.tentativi, v.stato), (n, "errore" if n == 3 else "in_coda"))
            await self._anticipa()
        self.assertIn("Tentativi: 3", v.errore)
        tre = await self._versione(3, file=False)
        await self._giro()
        self.assertIn("originale.ifc", (await self._leggi(tre)).errore)

    async def test_archivio_non_montato(self):
        id_ = await self._versione()
        self.radice.rename(self.radice.with_name("altrove"))
        await self._giro()
        v = await self._leggi(id_)
        self.assertEqual((v.stato, v.tentativi), ("in_coda", 0))
        self.assertIn("montata", v.errore)
        self.assertFalse(self.radice.exists())
        self.assertEqual(self.servizio.richieste, [])

    async def test_ripresa_dopo_un_riavvio(self):
        vecchio = M.adesso() - timedelta(minutes=10)
        mio = await self._versione(1, stato="in_corso", worker=self.w.nome, battito_il=M.adesso(), tentativi=1)
        fermo = await self._versione(2, stato="in_corso", worker="altro:1", battito_il=vecchio, tentativi=1)
        vivo = await self._versione(3, stato="in_corso", worker="altro:2", battito_il=M.adesso(), tentativi=1)
        cattivo = await self._versione(4, stato="in_corso", worker="altro:3", battito_il=vecchio, tentativi=3)
        async with self.S() as db:
            db.add(M.BimImpostazioni(ente_id=self.ente, dati={"conversioni_parallele": 4}))
            await db.commit()
        await self._giro()
        self.assertEqual([(await self._leggi(i)).stato for i in (mio, fermo, vivo, cattivo)], ["pronto", "pronto", "in_corso", "errore"])

    async def test_fermo_durante_la_conversione_e_limite_per_ente(self):
        ids = [await self._versione(n) for n in (1, 2)]
        inizio = asyncio.Event()

        class Lento:
            async def converti(self, *_):
                inizio.set()
                await asyncio.sleep(60)

            async def close(self):
                pass

        w = W.LavoriBim(self.S, SETTINGS, Lento())
        self.assertEqual(await w.giro(), 1)  # una alla volta, come da impostazione predefinita
        await inizio.wait()
        self.assertEqual(sorted([(await self._leggi(i)).stato for i in ids]), ["in_coda", "in_corso"])
        await w.ferma()
        v = [await self._leggi(i) for i in ids]
        self.assertEqual([(x.stato, x.tentativi) for x in v], [("in_coda", 0)] * 2)

    async def test_modello_eliminato(self):
        id_ = await self._versione()

        async def elimina():
            async with self.S() as db:
                await db.execute(update(M.BimModello).values(eliminato_il=M.adesso()))
                await db.commit()

        vero = self.w.cliente.converti

        async def converti(*a):
            esito = await vero(*a)
            await elimina()
            return esito

        self.w.cliente.converti = converti
        await self._giro()
        v = await self._leggi(id_)
        self.assertEqual(v.stato, "in_coda")
        self.assertFalse((self.radice / "BIM" / v.cartella / "modello.frag").exists())
        self.assertEqual(await self._giro(), 0)  # nessuno la riprende

    async def test_verifiche(self):
        a, b = await self._versione(1), await self._versione(2)
        await self._giro()
        await self._giro()
        async with self.S() as db:
            clash = M.BimVerifica(ente_id=self.ente, tipo="clash", titolo="C", versioni=[a, b], parametri=V.parametri_clash({}, [a, b]))
            conf = M.BimVerifica(ente_id=self.ente, tipo="confronto", titolo="D", versioni=[a, b])
            persa = M.BimVerifica(ente_id=self.ente, tipo="confronto", titolo="E", versioni=[a, "assente"])
            db.add_all([clash, conf, persa])
            await db.commit()
        self.servizio.richieste.clear()
        await self._giro()
        self.assertEqual([(await self._leggi(x.id, M.BimVerifica)).stato for x in (clash, conf, persa)], ["pronto", "pronto", "errore"])
        corpi = dict(self.servizio.richieste)
        self.assertIn(b'name="m1"; filename="modello.frag"', corpi["/api/clash"])
        self.assertIn(b'name="dopo"', corpi["/api/confronta"])
        self.assertIn(b'"elementi"', corpi["/api/confronta"])  # indici decompressi

    async def test_ciclo(self):
        id_ = await self._versione()
        with mock.patch.object(W, "INTERVALLO", 0.01):
            self.assertTrue(self.w.controlla())
            self.assertFalse(self.w.controlla())
            for _ in range(500):
                if (await self._leggi(id_)).stato == "pronto":
                    break
                await asyncio.sleep(0.01)
        self.assertEqual((await self._leggi(id_)).stato, "pronto")


if __name__ == "__main__":
    unittest.main()
