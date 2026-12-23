"""Mappa da Manutenzione ed Energia (11/12/2026, api/src/routers/patrimonio.py): rotte della mappa aperte anche
con le sole voci Manutenzione o Energia (non le tabelle del Patrimonio); sedi anche senza coordinate per l'elenco
degli edifici. (La vista «3D Tiles» con Cesium ion è stata tolta il 17/12/2026: decisione dell'utente.)
    cd api/tests && python test_mappa_edifici_api.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(Path(__file__).resolve().parent)]

from sqlalchemy import select, text, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Ente, GruppoVoce, Ruolo, User  # noqa: E402
from common.nocobase.modelli import Sede  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, P, prepara_db  # noqa: E402

class MappaEdificiApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url)

        async def utenti():
            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                ente = await db.scalar(select(Ente).where(Ente.codice == "ausl"))
                gruppi = await G.assicura_gruppi(db, ente.id)
                # amministratore; tecnico dell'energia senza il Patrimonio
                db.add(User(ente_id=ente.id, username="capo", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                            ruoli=[Ruolo.ADMIN]))  # fmt: skip
                energia = User(ente_id=ente.id, username="energia", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                               ruoli=[Ruolo.REDATTORE])  # fmt: skip
                db.add(energia)
                await db.flush()
                gruppo = gruppi["ENERGIA"]
                for voce in G.FOGLIE:
                    permesso = G.MOSTRA if voce.startswith("energia.") else G.INATTIVO
                    gv = await db.get(GruppoVoce, (gruppo.id, voce))
                    if gv is None:
                        db.add(GruppoVoce(gruppo_id=gruppo.id, voce=voce, permesso=permesso))
                    else:
                        gv.permesso = permesso
                G.assegna(energia, gruppo)
                await db.commit()
            # una sede edificio senza coordinate (resta nell'elenco degli edifici, non sulla mappa)
            async with AsyncSession(motore) as db:
                await db.execute(update(Sede).where(Sede.codice == "1RAV").values(latitudine=None, longitudine=None))
                await db.commit()
            await motore.dispose()

        asyncio.run(utenti())
        cls.env = mock.patch.dict(os.environ, {"AURA_CATASTO_DIR": str(Path(cls.cartella.name) / "catasto")})
        cls.env.start()
        settings = Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5,
            chiave_cifratura="chiave-di-prova-dei-segreti",
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.cartella.cleanup()

    def _client(self, utente="tecnico"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _r(self, c, metodo, percorso, stato=200, **kw):
        r = getattr(c, metodo)(P + percorso, base_url=ENTE, **kw)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _sql(self, sql: str):
        async def leggi():
            motore = create_async_engine(self.url)
            async with motore.connect() as c:
                righe = (await c.execute(text(sql))).all()
            await motore.dispose()
            return righe

        return asyncio.run(leggi())

    def test_02_mappa_da_energia_e_sedi_senza_coordinate(self):
        e = self._client("energia")
        # la mappa sì (config, sedi, contorni), le tabelle del Patrimonio no
        self._r(e, "get", "/mappa/config")
        tutte = self._r(e, "get", "/mappa/sedi", query_string={"anche_senza_posizione": "1"})["sedi"]
        sulla_mappa = self._r(e, "get", "/mappa/sedi")["sedi"]
        rav = next(s for s in tutte if s["codice"] == "1RAV")
        self.assertIsNone(rav["lat"])
        self.assertIsNone(rav["lon"])
        self.assertNotIn("1RAV", [s["codice"] for s in sulla_mappa])
        self.assertGreater(len(tutte), len(sulla_mappa))
        self.assertTrue(all(s["lat"] is not None for s in sulla_mappa))
        self._r(e, "get", "/mappa/contorni", query_string={"ids": ""})
        self._r(e, "get", "/mappa/3dtiles", 404)  # vista 3D Tiles tolta
        self._r(e, "get", "/sedi")  # 23/12/2026: i selettori di Energia leggono le sedi, come Prev. incendi
        self._r(e, "get", "/catasto", 403)
        # chi non ha nessuna delle tre voci non apre la mappa
        async def spegni():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                for gv in (await db.scalars(select(GruppoVoce).where(GruppoVoce.voce.like("energia.%")))).all():
                    gv.permesso = G.INATTIVO
                await db.commit()
            await motore.dispose()

        asyncio.run(spegni())
        self._r(self._client("energia"), "get", "/mappa/sedi", 403)


if __name__ == "__main__":
    unittest.main()
