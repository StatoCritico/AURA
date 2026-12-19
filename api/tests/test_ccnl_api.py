"""CCNL via HTTP (api/src/routers/ccnl.py): settori, elenco, ricerca, dettaglio (anche «NA»), proposte sul
seme e dopo l'importazione dei file del CNEL (finti), stato, «Aggiorna ora» in coda per il worker,
permessi (letture con la voce Contratti, importazione con Archivi → Aggiornamenti).

    cd api/tests && python test_ccnl_api.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from aiuti_gruppi import abilita_tecnici  # noqa: E402
from auth import password as pw  # noqa: E402
from common.ccnl import aggiornamento as A  # noqa: E402
from common.ccnl import elenco as E  # noqa: E402
from common.ccnl.modelli import AggiornamentoCcnl  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Ruolo, User  # noqa: E402
from common.tests import ccnl_finti as F  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://ccnl.example.it"
P = "/api/v1/ccnl"


class CcnlApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                ente = Ente(codice="ccnl", nome="Ente di prova", dati_json={}, moduli_json=[])
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio="ccnl.example.it", ente_id=ente.id))
                for username, ruoli in [("admin", [Ruolo.ADMIN]), ("tecnico", []), ("ospite", [])]:
                    db.add(User(ente_id=ente.id, username=username, origine="LOCALE", nome_completo=username.title(),
                                password_hash=pw.calcola(PASSWORD), ruoli=ruoli))  # fmt: skip
                await db.commit()
                from common import gruppi as G

                gruppi = await G.assicura_gruppi(db, ente.id)
                await db.commit()
                await abilita_tecnici(db, ("contratti",))
                utenti = {u.username: u for u in (await db.scalars(select(User))).all()}
                G.assegna(utenti["ospite"], gruppi["VISITATORI"])
                G.assegna(utenti["admin"], gruppi["ADMIN"])
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40,
            cookie_secure=False, llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
            chiave_cifratura="c" * 40, mcp_limite_chiamate=0,
        )  # fmt: skip
        cls.app = create_app(settings)
        E.imposta(None)

    @classmethod
    def tearDownClass(cls):
        E.imposta(None)
        cls.cartella.cleanup()

    def _client(self, username):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _ok(self, r, codice=200):
        self.assertEqual(r.status_code, codice, r.get_data(as_text=True)[:500])
        return r.get_json()

    def test_1_letture_sul_seme(self):
        c = self._client("tecnico")
        s = self._ok(c.get(f"{P}/settori", base_url=ENTE))
        self.assertEqual(s["fonte"], "seme")
        self.assertIn("F", [x["lettera"] for x in s["settori"]])
        el = self._ok(c.get(f"{P}/elenco?settore=F", base_url=ENTE))
        self.assertEqual(el["contratti"][0]["codice"], "F012")  # il più diffuso
        r = self._ok(c.get(f"{P}/cerca?q=vigilanza", base_url=ENTE))
        self.assertEqual(r["contratti"][0]["codice"], "HV17")
        self.assertEqual(self._ok(c.get(f"{P}/cerca?q=k511", base_url=ENTE))["contratti"][0]["codice"], "K511")
        d = self._ok(c.get(f"{P}/F012", base_url=ENTE))
        self.assertEqual((d["codice"], d["macrosettore"], d["principale"]), ("F012", "F", True))
        self.assertIn("firmatari_datoriali", d)
        self.assertTrue(self._ok(c.get(f"{P}/na", base_url=ENTE))["non_applicabile"])
        self.assertEqual(c.get(f"{P}/ZZZZ", base_url=ENTE).status_code, 404)
        self.assertEqual(c.get(f"{P}/cerca?natura=boh", base_url=ENTE).status_code, 422)

    def test_2_proposte(self):
        c = self._client("tecnico")
        r = self._ok(c.post(f"{P}/suggerisci", base_url=ENTE, json={
            "testo": "Manutenzione straordinaria impianto elettrico", "natura": "lavori", "cpv": ["45311000-0"],
            "contesto": "Il personale applica il CCNL metalmeccanico artigiano."}))  # fmt: skip
        codici = [p["codice"] for p in r["proposte"]]
        self.assertEqual(codici[0], "C030")  # indicato nel preventivo
        self.assertIn("C011", codici)
        self.assertEqual(r["proposte"][0]["fonte"], "preventivo")
        self.assertEqual(c.post(f"{P}/suggerisci", base_url=ENTE, json={"testo": " "}).status_code, 422)
        self.assertEqual(c.post(f"{P}/suggerisci", base_url=ENTE, json={"testo": "x", "natura": "boh"}).status_code, 422)

    def test_3_permessi(self):
        self.assertEqual(self.app.test_client().get(f"{P}/settori", base_url=ENTE).status_code, 401)
        tecnico = self._client("tecnico")
        self.assertEqual(tecnico.post(f"{P}/aggiorna", base_url=ENTE).status_code, 403)
        self.assertEqual(tecnico.post(f"{P}/importa", base_url=ENTE, data={},
                                      content_type="multipart/form-data").status_code, 403)  # fmt: skip

    def test_4_aggiorna_ora_in_coda(self):
        admin = self._client("admin")
        r = self._ok(admin.post(f"{P}/aggiorna", base_url=ENTE), 202)
        self.assertEqual(r["stato"], "in_coda")
        self.assertEqual(self._ok(admin.post(f"{P}/aggiorna", base_url=ENTE), 202)["id"], r["id"])  # la stessa
        st = self._ok(admin.get(f"{P}/stato", base_url=ENTE))
        self.assertEqual(st["in_corso"]["id"], r["id"])
        self.assertIn("cnel.it", st["pagina_cnel"])

        async def chiudi():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                (await db.get(AggiornamentoCcnl, r["id"])).stato = "errore"
                await db.commit()
            await motore.dispose()

        asyncio.run(chiudi())

    @mock.patch.multiple(A, MINIMO_RIEPILOGO=3, MINIMO_SETTORE=2)
    def test_5_importa_file_del_cnel(self):
        admin = self._client("admin")
        r = admin.post(f"{P}/importa", base_url=ENTE, content_type="multipart/form-data", data={"file": [
            (BytesIO(F.riepilogo()), "documento-riepilogativo.xlsx"),
            (BytesIO(F.stazioni_appaltanti()), "info-stazioni-appaltanti.xlsx")]})  # fmt: skip
        st = self._ok(r, 201)
        self.assertEqual((st["contratti"], st["versione"]), (8, "CNEL 2026-11-30"))
        self.assertIn("settore", st["ultimo"]["messaggio"])  # file dei CCNL di settore non caricato
        # file sbagliato: 422 con il motivo
        r = admin.post(f"{P}/importa", base_url=ENTE, content_type="multipart/form-data",
                       data={"file": (BytesIO(b"non excel"), "x.xlsx")})  # fmt: skip
        self.assertEqual(r.status_code, 422)
        # le letture ora usano il database
        tecnico = self._client("tecnico")
        E.imposta(None)
        s = self._ok(tecnico.get(f"{P}/settori", base_url=ENTE))
        self.assertEqual(s["fonte"], "database")
        d = self._ok(tecnico.get(f"{P}/C011", base_url=ENTE))
        self.assertIn("43.21.01", [a["codice"] for a in d["attivita"]])
        el = self._ok(tecnico.get(f"{P}/elenco?settore=C&tutti=1", base_url=ENTE))
        self.assertIn("C0D1", [x["codice"] for x in el["contratti"]])
        el = self._ok(tecnico.get(f"{P}/elenco?settore=C", base_url=ENTE))
        self.assertNotIn("C0D1", [x["codice"] for x in el["contratti"]])  # dirigenti


if __name__ == "__main__":
    unittest.main()
