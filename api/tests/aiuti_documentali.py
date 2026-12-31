"""Base dei test di Tabelle, Linee guida e Controllo prima della firma: API vera, passi del worker veri (worker/src/documentali.py), modello finto.
Cartella CONTRATTI temporanea, campione dei dati (contratto 1 di Paolo Bianco, 5 di Luca Verdi)."""

from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "worker" / "src")]

from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from aiuti_gruppi import usa_ovunque  # noqa: E402
from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common import testi_documenti as td  # noqa: E402
from common.config import Settings  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.llm import LlmClient, testo_prompt  # noqa: E402
from common.models import Base, Ente, EnteDominio, GruppoVoce, Modulo, Ruolo, User  # noqa: E402
from common.pacchetti import da_cartella, importa, leggi_pacchetto  # noqa: E402
from common.testing import FakeNormattiva  # noqa: E402
from common.tests.test_ricerca_documenti import ConverterFinto, crea_archivio  # noqa: E402

PASSWORD = "Password-di-prova-1"
PAOLO, LUCA = "paolo.bianco@ausl.example.it", "luca.verdi@ausl.example.it"


class LlmFinto(LlmClient):
    """Il client vero (prompt, JSON, nuovo tentativo) con una risposta scelta dal test; per la verifica degli atti risponde «niente da segnalare»."""

    provider = "ollama"

    def __init__(self, risposta=lambda sistema, testo: {}):
        super().__init__("prova")
        self.risposta, self.richieste = risposta, []

    async def _completa(self, sistema, messaggi, **_):
        for nome, vuota in (("dati_personali", {"dati": []}), ("coerenza", {"esiti": []}), ("riconoscimento", {"citazioni": []}),
                            ("verifica", {"esito": "CONFORME", "motivazione": "a posto"})):  # fmt: skip
            if sistema == testo_prompt(f"{nome}_sistema"):
                return json.dumps(vuota)
        self.richieste.append(messaggi[0]["content"])
        r = self.risposta(sistema, messaggi[0]["content"])
        if isinstance(r, Exception):
            raise r
        return json.dumps(r)


class CodaFinta:
    def __init__(self):
        self.messaggi: list[dict] = []

    async def pubblica(self, coda, dati):
        self.messaggi.append(dati)

    async def close(self):
        pass


class Documentali(unittest.TestCase):
    PACCHETTI = False

    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        radice = Path(cls.cartella.name) / "CONTRATTI"
        radice.mkdir()
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(radice)
        crea_archivio(radice)
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def prepara():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="ausl", nome="AUSL", moduli_json=list(Modulo.TUTTI), dati_json={})
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio="localhost", ente_id=ente.id))
                gruppi = await G.assicura_gruppi(db, ente.id)
                for nome, gruppo, email in (("amministrativo", "AMMINISTRATIVI", None), ("paolo", "RUP", PAOLO), ("luca", "RUP", LUCA),
                                            ("tecnico", "TECNICI", None), ("lettore", "ENERGIA", None)):  # fmt: skip
                    u = User(ente_id=ente.id, username=nome, origine="LOCALE", email=email, password_hash=pw.calcola(PASSWORD))
                    G.assegna(u, gruppi[gruppo])
                    u.ruoli = list({*(u.ruoli or []), Ruolo.REDATTORE})
                    db.add(u)
                if cls.PACCHETTI:
                    await importa(db, ente.id, leggi_pacchetto(da_cartella(RADICE / "pacchetto")))
                    await importa(db, ente.id, leggi_pacchetto(da_cartella(RADICE / "pacchetto" / "aura")))
                await db.commit()
            await motore.dispose()
            await usa_ovunque(cls.url)
            motore = create_async_engine(cls.url)
            fabbrica = async_sessionmaker(motore, expire_on_commit=False)
            await td.Indicizzatore(fabbrica, fabbrica, ConverterFinto(), td.Impostazioni(), ente_dati="ausl").giro()
            async with fabbrica() as db:  # «lettore»: solo «Mostra» sugli Atti
                u = await db.scalar(select(User).where(User.username == "lettore"))
                await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == u.gruppo_id, GruppoVoce.voce.like("atti%")).values(permesso=G.MOSTRA))
                await db.commit()
            await motore.dispose()

        asyncio.run(prepara())
        cls.settings = Settings(
            secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=1,
        )  # fmt: skip
        cls.app = create_app(cls.settings)

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        cls.cartella.cleanup()

    def setUp(self):
        self.coda = self.app.state.coda = CodaFinta()
        self.llm = LlmFinto()

    def client(self, utente="paolo"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def ok(self, r, codice=200):
        self.assertEqual(r.status_code, codice, r.get_data(as_text=True)[:800])
        return r.get_json()

    def file(self, c, percorso, *file, codice=202, **campi):
        dati = {"file": [(io.BytesIO(x), n) for n, x in file], **campi}
        return self.ok(c.post(percorso, data=dati, content_type="multipart/form-data"), codice)

    def worker(self, passi: int = 200) -> int:
        """Porta avanti i lavori in coda come farebbe il worker; restituisce i passi fatti."""
        from documentali import LavoriDocumentali

        async def esegui():
            motore = create_async_engine(self.url)
            lavori = LavoriDocumentali(async_sessionmaker(motore, expire_on_commit=False), self.settings, self.llm, ConverterFinto(), None, FakeNormattiva())
            fatti = 0
            try:
                while self.coda.messaggi and fatti < passi:
                    dati = self.coda.messaggi.pop(0)
                    fatti += 1
                    if await lavori.gestisci(dati) is not None:  # un'attesa vale come «subito»
                        self.coda.messaggi.append(dati)
            finally:
                await motore.dispose()
            return fatti

        return asyncio.run(esegui())

    def sql(self, funzione):
        async def esegui():
            motore = create_async_engine(self.url)
            try:
                async with AsyncSession(motore, expire_on_commit=False) as db:
                    r = await funzione(db)
                    await db.commit()
                    return r
            finally:
                await motore.dispose()

        return asyncio.run(esegui())
