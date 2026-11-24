"""Strumenti via HTTP: da PDF a documento modificabile. PDF salvato nell'archivio e lavoro in
coda, formati e file rifiutati, limite delle conversioni in attesa, elenco e stato del solo
utente, scaricamento a lavoro concluso, eliminazione con i file; aperto a tutti gli utenti,
anche degli enti senza moduli.
    cd api/tests && python test_strumenti_api.py
"""

from __future__ import annotations

import asyncio
import io
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import archivio  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Ruolo, StatoVerifica, StrumentoLavoro, User  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://strumenti.example.it"
PERCORSO = "/api/v1/strumenti/conversioni"
PDF = b"%PDF-1.4\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"


class StrumentiApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="comune", nome="Comune", dati_json={}, moduli_json=[])  # nessun modulo
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio="strumenti.example.it", ente_id=ente.id))
                for nome in ("utente", "altro"):
                    db.add(User(ente_id=ente.id, username=nome, origine="LOCALE",
                                password_hash=pw.calcola(PASSWORD), ruoli=[Ruolo.REDATTORE]))  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False,
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=1,
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def _client(self, username="utente"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _carica(self, c, contenuto=PDF, nome="Delibera n° 4.pdf", formato="docx"):
        return c.post(PERCORSO, base_url=ENTE, data={"file": (io.BytesIO(contenuto), nome), "formato": formato},
                      content_type="multipart/form-data")  # fmt: skip

    def _db(self, funzione):
        async def esegui():
            motore = create_async_engine(self.url)
            try:
                async with AsyncSession(motore, expire_on_commit=False) as db:
                    risultato = await funzione(db)
                    await db.commit()
                    return risultato
            finally:
                await motore.dispose()

        return asyncio.run(esegui())

    def _svuota(self):
        async def svuota(db):
            for lavoro in (await db.scalars(select(StrumentoLavoro))).all():
                await db.delete(lavoro)

        self._db(svuota)

    def setUp(self):
        self._svuota()

    def test_conversione_accodata_seguita_e_scaricata(self):
        c = self._client()
        r = self._carica(c, formato="odt")
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))
        lavoro = r.get_json()
        self.assertEqual((lavoro["stato"], lavoro["formato"], lavoro["nome_file"]), ("in_coda", "odt", "Delibera n° 4.pdf"))

        # il PDF è nell'archivio, nella cartella del lavoro
        riga = self._db(lambda db: db.get(StrumentoLavoro, lavoro["id"]))
        self.assertEqual(riga.richiesta["percorso"], f"strumenti/{lavoro['id']}/originale.pdf")
        self.assertEqual(archivio.leggi(self.cartella.name, riga.richiesta["percorso"]), PDF)

        elenco = c.get(PERCORSO, base_url=ENTE).get_json()
        self.assertEqual([x["id"] for x in elenco["conversioni"]], [lavoro["id"]])
        self.assertEqual(elenco["max_mb"], 1)
        self.assertEqual(c.get(f"{PERCORSO}/{lavoro['id']}/file", base_url=ENTE).status_code, 409)

        # il worker conclude il lavoro
        percorso = f"strumenti/{lavoro['id']}/risultato.odt"
        archivio.scrivi(self.cartella.name, percorso, b"PK odt")

        async def concludi(db):
            await db.execute(update(StrumentoLavoro).where(StrumentoLavoro.id == lavoro["id"]).values(
                stato=StatoVerifica.COMPLETATA, risultato={"nome": "Delibera n 4.odt", "percorso": percorso,
                                                           "dimensione": 6, "pagine": 2, "pagine_ocr": 0, "immagini": 1}))  # fmt: skip

        self._db(concludi)
        stato = c.get(f"{PERCORSO}/{lavoro['id']}", base_url=ENTE).get_json()
        self.assertEqual(stato["stato"], "completata")
        self.assertEqual(stato["risultato"]["immagini"], 1)
        self.assertNotIn("percorso", stato["risultato"])
        r = c.get(f"{PERCORSO}/{lavoro['id']}/file", base_url=ENTE)
        self.assertEqual((r.status_code, r.data), (200, b"PK odt"))
        self.assertIn('filename="Delibera n 4.odt"', r.headers["Content-Disposition"])
        self.assertEqual(r.mimetype, "application/vnd.oasis.opendocument.text")

        # un altro utente non la vede
        altro = self._client("altro")
        self.assertEqual(altro.get(f"{PERCORSO}/{lavoro['id']}", base_url=ENTE).status_code, 404)
        self.assertEqual(altro.get(f"{PERCORSO}/{lavoro['id']}/file", base_url=ENTE).status_code, 404)
        self.assertEqual(altro.delete(f"{PERCORSO}/{lavoro['id']}", base_url=ENTE).status_code, 404)
        self.assertEqual(altro.get(PERCORSO, base_url=ENTE).get_json()["conversioni"], [])

        # eliminazione con i file
        self.assertEqual(c.delete(f"{PERCORSO}/{lavoro['id']}", base_url=ENTE).status_code, 204)
        self.assertEqual(c.get(f"{PERCORSO}/{lavoro['id']}", base_url=ENTE).status_code, 404)
        self.assertFalse((Path(self.cartella.name) / "strumenti" / lavoro["id"]).exists())

    def test_richieste_rifiutate(self):
        c = self._client()
        self.assertEqual(self._carica(c, formato="pdf").status_code, 422)
        self.assertEqual(self._carica(c, nome="atto.docx").status_code, 415)
        self.assertEqual(self._carica(c, contenuto=b"non sono un pdf").status_code, 422)
        self.assertEqual(self._carica(c, contenuto=PDF + b"x" * 1024 * 1024).status_code, 413)
        self.assertEqual(c.post(PERCORSO, base_url=ENTE, data={}, content_type="multipart/form-data").status_code, 422)
        self.assertEqual(self.app.test_client().get(PERCORSO, base_url=ENTE).status_code, 401)
        self.assertEqual(c.get(PERCORSO, base_url=ENTE).get_json()["conversioni"], [])

    def test_limite_delle_conversioni_in_attesa(self):
        c = self._client()
        for _ in range(5):
            self.assertEqual(self._carica(c).status_code, 202)
        r = self._carica(c)
        self.assertEqual(r.status_code, 429)
        self.assertIn("5 conversioni in attesa", r.get_json()["detail"])
        self.assertEqual(self._carica(self._client("altro")).status_code, 202)  # il limite è per utente


if __name__ == "__main__":
    unittest.main()
