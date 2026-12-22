"""Trasparenza → Obblighi e Contratti pubblicati via HTTP (22/12/2026), sul campione di NocoBase in SQLite.
    cd api/tests && python test_trasparenza_sito_api.py
"""

from __future__ import annotations

import asyncio
import io
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common import gruppi as G  # noqa: E402
from common import rete  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Ente, GruppoVoce, User  # noqa: E402
from common.nocobase.modelli import Contratto  # noqa: E402
from common.trasparenza_sito.modelli import Obbligo, Pubblicato  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

T = "/api/v1/trasparenza-sito"


def cig(n: int) -> str:
    corpo = f"{n:06X}"
    return f"B{corpo}{(int(corpo, 16) * 211 + 422) % 4091:03X}"


class TrasparenzaSitoApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url)

        async def dati():
            from aiuti_gruppi import abilita_tecnici

            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, ("trasparenza",))
                for e in (await db.scalars(select(Ente))).all():
                    e.moduli_json = ["redazione", "trasparenza"]
                for i, c in enumerate((await db.scalars(select(Contratto).where(Contratto.anno >= 2024).order_by(Contratto.id))).all()):
                    c.cig = cig(i + 1)
                    cls.contratti = i + 1
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        cls.app = create_app(Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def _client(self, ente=ENTE):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ente, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json() if r.status_code != 204 else None

    def _db(self, funzione):
        async def esegui():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                esito = await funzione(db)
                await db.commit()
            await motore.dispose()
            return esito

        return asyncio.run(esegui())

    def test_1_obblighi(self):
        c = self._client()
        elenco = self._ok(c.get(T + "/obblighi", base_url=ENTE))["obblighi"]
        self.assertEqual(len(elenco), 9)
        self.assertEqual({o["stato"] for o in elenco}, {"da_configurare"})
        self.assertEqual(c.post(T + "/controlla", base_url=ENTE, json={}).status_code, 409)  # nessun indirizzo
        o = next(o for o in elenco if o["codice"] == "affidamenti_diretti")
        r = c.put(f"{T}/obblighi/{o['id']}", base_url=ENTE, json={"url": "http://127.0.0.1/x"})
        self.assertEqual(r.status_code, 422)
        for corpo in ({"frequenza": "ogni tanto"}, {"titolo": " "}, {"responsabile_email": "x"}, {"ultima_manuale": "2999-01-01"}):
            self.assertEqual(c.put(f"{T}/obblighi/{o['id']}", base_url=ENTE, json=corpo).status_code, 422, corpo)
        with mock.patch.object(rete, "motivo_rifiuto", lambda u: None):
            n = self._ok(c.put(f"{T}/obblighi/{o['id']}", base_url=ENTE, json={"url": "https://sito.example.it/a", "responsabile": "Rossi"}))
        self.assertTrue(n["in_attesa"])
        self.assertEqual(n["stato"], "da_controllare")
        self.assertEqual(self._ok(c.post(T + "/controlla", base_url=ENTE, json={}))["richiesti"], 1)
        nuovo = self._ok(c.post(T + "/obblighi", base_url=ENTE, json={"titolo": "Affidamenti diretti", "ultima_manuale": "2026-01-05"}), 201)
        self.assertEqual((nuovo["codice"], nuovo["stato"]), ("affidamenti_diretti_2", "ok"))
        # un altro ente non vede né modifica gli obblighi di questo
        a = self._client("http://altro.example.it")
        self.assertEqual(a.put(f"{T}/obblighi/{o['id']}", base_url="http://altro.example.it", json={"note": "x"}).status_code, 404)

    def test_2_contratti(self):
        c = self._client()
        self.assertGreaterEqual(self.contratti, 2)

        async def pubblica(db):
            o = await db.scalar(select(Obbligo).join(Ente, Ente.id == Obbligo.ente_id).where(
                Obbligo.codice == "affidamenti_diretti", Ente.codice == "ausl"))  # fmt: skip
            db.add(Pubblicato(ente_id=o.ente_id, obbligo_id=o.id, riga="1", cig=cig(1), data=date(2026, 1, 1), oggetto="Affidamento 100% prova",
                              link_bdncp=f"https://dati.anticorruzione.it/?cig={cig(1)}"))  # fmt: skip
            o.controllo = {"esito": "ok", "elementi": 1}

        self._ok(c.get(T + "/obblighi", base_url=ENTE))
        self._db(pubblica)
        d = self._ok(c.get(T + "/contratti", base_url=ENTE))
        self.assertEqual((d["conteggi"]["contratti"], len(d["pubblicati"]) + len(d["con_segnalazioni"])), (self.contratti, 1))
        primo = d["da_verificare"][0]
        self.assertEqual(c.put(f"{T}/contratti/{primo['contratto_id']}/esclusione", base_url=ENTE, json={}).status_code, 422)
        self.assertEqual(c.put(f"{T}/contratti/999999/esclusione", base_url=ENTE, json={"motivo": "x"}).status_code, 404)
        self._ok(c.put(f"{T}/contratti/{primo['contratto_id']}/esclusione", base_url=ENTE, json={"motivo": "Utenza"}))
        e = self._ok(c.get(T + "/contratti", base_url=ENTE))
        self.assertEqual([x["motivo"] for x in e["esclusi"]], ["Utenza"])
        self.assertEqual(e["conteggi"]["da_verificare"], d["conteggi"]["da_verificare"] - 1)
        self._ok(c.delete(f"{T}/contratti/{primo['contratto_id']}/esclusione", base_url=ENTE), 204)
        r = c.get(T + "/contratti/da-pubblicare.xlsx", base_url=ENTE)
        self.assertEqual(r.status_code, 200)
        import openpyxl

        righe = list(openpyxl.load_workbook(io.BytesIO(r.data)).active.values)
        self.assertEqual(righe[0][2], "Cig")
        self.assertEqual(len(righe) - 1, d["conteggi"]["da_verificare"])
        self.assertEqual(self._ok(c.get(T + "/contratti/sito", base_url=ENTE, query_string={"q": "100% prova"}))["totale"], 1)
        self.assertEqual(self._ok(c.get(T + "/contratti/sito", base_url=ENTE, query_string={"q": "%%%"}))["totale"], 0)
        self.assertEqual(c.get(T + "/contratti", base_url=ENTE, query_string={"anno_dal": "x"}).status_code, 422)

    def test_3_permessi_e_modulo(self):
        c = self._client()

        def permesso(p):
            async def f(db):
                u = await db.scalar(select(User).join(Ente, Ente.id == User.ente_id).where(Ente.codice == "ausl", User.username == "tecnico"))
                for v in ("trasparenza.obblighi", "trasparenza.contratti"):
                    (await db.get(GruppoVoce, (u.gruppo_id, v))).permesso = p

            return f

        self._db(permesso(G.MOSTRA))
        self.assertEqual(c.get(T + "/contratti", base_url=ENTE).status_code, 200)
        self.assertEqual(c.get(T + "/contratti/da-pubblicare.xlsx", base_url=ENTE).status_code, 403)
        self.assertEqual(c.post(T + "/controlla", base_url=ENTE, json={}).status_code, 403)
        self._db(permesso(G.INATTIVO))
        self.assertEqual(c.get(T + "/obblighi", base_url=ENTE).status_code, 403)
        self._db(permesso(G.USA))
        self.assertEqual(self.app.test_client().get(T + "/obblighi", base_url=ENTE).status_code, 401)


if __name__ == "__main__":
    unittest.main()
