"""Base dei test di computi_pdf, computi_disciplinare e computi_offerta: un ente con quattro utenti e un secondo ente (dati inventati).

admin vede tutti i contratti; paolo è il RUP del contratto 1; tecnico ha «Usa» ma non segue contratti; lettore ha «Mostra»."""

from __future__ import annotations

import asyncio
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from sqlalchemy import text, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.models import Base, Ente, EnteDominio, GruppoVoce, User  # noqa: E402
from common.tests.test_ricerca_documenti import PAOLO  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE, ALTRO = "http://comp.example.it", "http://altro.example.it"
K = "/api/v1/contabilita"


class BaseComputi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with async_sessionmaker(motore, expire_on_commit=False)() as db:
                for codice, dominio, utenti in (("ausl", "comp.example.it", (("admin", "ADMIN", None), ("paolo", "RUP", PAOLO), ("tecnico", "TECNICI", None), ("lettore", "VISITATORI", None))),
                                                ("altro", "altro.example.it", (("admin", "ADMIN", None),))):  # fmt: skip
                    ente = Ente(codice=codice, nome="Azienda USL di Esempio", dati_json={}, moduli_json=[])
                    db.add(ente)
                    await db.flush()
                    db.add(EnteDominio(dominio=dominio, ente_id=ente.id))
                    gruppi = await G.assicura_gruppi(db, ente.id)
                    for nome, gruppo, email in utenti:
                        u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD), email=email)
                        G.assegna(u, gruppi[gruppo])
                        db.add(u)
                    await db.flush()
                    for g, permesso in (("RUP", G.USA), ("TECNICI", G.USA), ("VISITATORI", G.MOSTRA)):
                        await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi[g].id, GruppoVoce.voce.like("contabilita.%")).values(permesso=permesso))
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        cls.app = create_app(Settings(secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl",
                                      llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=20, rabbitmq_url="amqp://n:n@127.0.0.1:1/"))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    @classmethod
    def sql(cls, comando: str, **valori) -> list:
        async def esegui():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                r = await c.execute(text(comando), valori)
                righe = r.all() if r.returns_rows else []
            await motore.dispose()
            return righe

        return asyncio.run(esegui())

    def c(self, utente: str = "admin", ente: str = ENTE):
        """Il client dell'utente: chiama(metodo, percorso, stato atteso, ...) → JSON o byte."""
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ente, json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

        def chiama(metodo: str, percorso: str, atteso: int = 200, **k):
            r = getattr(c, metodo)(K + percorso, base_url=ente, **k)
            self.assertEqual(r.status_code, atteso, r.get_data()[:600].decode(errors="replace"))
            return r.get_json() if r.is_json else r.get_data()

        return chiama

    def prezzario(self, a, righe: list[list], nome: str) -> str:
        from common.tests.test_contabilita_prezzari import foglio

        f = foglio(["Codice", "Descrizione", "U.M.", "Prezzo", "Manodopera %", "Capitolo"], *righe)
        return a("post", "/prezzari/importa", data={"file": (io.BytesIO(f), "p.xlsx"), "conferma": "1", "opzioni": json.dumps({"dati": {"nome": nome, "anno": 2026}})})["prezzario"]["id"]
