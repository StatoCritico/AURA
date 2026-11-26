"""Lavori degli strumenti nel worker, su SQLite e con il converter simulato: PDF reso
modificabile e salvato nell'archivio, documento non convertibile senza nuovi tentativi,
converter occupato ritentato poi chiuso, lavoro eliminato durante la conversione, PDF sparito
dall'archivio, lavori fermi rimessi in coda, pulizia con i file. Pagine scansionate: lette dal
RAG dell'ente e rimandate al converter, ognuna al suo posto; senza RAG il lavoro si chiude.
    cd worker/tests && python test_strumenti_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import delete, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from common import archivio, scansioni  # noqa: E402
from common import strumenti as st  # noqa: E402
from common.config import Settings  # noqa: E402
from common.documenti import PAGINE_SCANSIONATE, DocumentiError  # noqa: E402
from common.models import Base, Ente, Modulo, StatoVerifica, StrumentoLavoro, User  # noqa: E402
from strumenti import LavoriStrumenti  # noqa: E402


class DocumentiFinti:
    def __init__(self):
        self.errori: list[DocumentiError] = []
        self.ricevuti: list[tuple[bytes, str, str, float]] = []
        self.durante = None  # azione da eseguire durante la conversione
        self.scansionate: list[int] = []  # pagine che il converter non legge da solo
        self.trascrizioni: list[dict | None] = []

    async def editabile(self, contenuto, nome_file, formato, timeout, trascrizioni=None):
        self.ricevuti.append((contenuto, nome_file, formato, timeout))
        self.trascrizioni.append(trascrizioni)
        if self.durante:
            await self.durante()
        if self.errori:
            raise self.errori.pop(0)
        if self.scansionate and not trascrizioni:
            raise DocumentiError("pagine scansionate", 422, PAGINE_SCANSIONATE, self.scansionate)
        return b"PK documento " + formato.encode(), {"pagine": 3, "pagine_ocr": 1, "immagini": 2}


class RagFinto:
    def __init__(self, stato: dict):
        self.stato = stato
        self.inviati: list[str] = []

    async def avvia_conversione(self, contenuto, nome, formato="markdown"):
        self.inviati.append(nome)
        return "a" * 32

    async def conversione(self, job_id):
        return self.stato


class LavoriWorker(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.archivio = Path(self.cartella.name) / "archivio"
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/prova.db", poolclass=NullPool)
        self.sessioni = async_sessionmaker(self.motore, expire_on_commit=False)
        self.settings = Settings(
            _env_file=None, database_url="sqlite+aiosqlite://", llm_provider="ollama", llm_model="finto",
            worker_max_tentativi=2, archivio_dir=str(self.archivio), strumenti_timeout=60,
        )  # fmt: skip
        self.documenti = DocumentiFinti()
        self.lavori = LavoriStrumenti(self.sessioni, self.documenti, self.settings)
        self.rag = None  # RAG dell'ente
        self._originali = scansioni.rag_dell_ente, scansioni.INTERVALLO
        scansioni.rag_dell_ente = lambda http, ente, segreto: self.rag
        scansioni.INTERVALLO = 0.0

        async def prepara():
            async with self.motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(self.motore, expire_on_commit=False) as db:
                ente = Ente(codice="provincia", nome="Provincia", dati_json={}, moduli_json=[Modulo.REDAZIONE])
                db.add(ente)
                await db.flush()
                utente = User(ente_id=ente.id, username="utente", origine="LOCALE", ruoli=["REDATTORE"])
                db.add(utente)
                await db.commit()
                self.ente_id, self.utente_id = ente.id, utente.id

        asyncio.run(prepara())

    def tearDown(self):
        scansioni.rag_dell_ente, scansioni.INTERVALLO = self._originali
        asyncio.run(self.motore.dispose())
        self.cartella.cleanup()

    def _lavoro(self, formato="docx", con_file=True) -> str:
        async def crea():
            async with self.sessioni() as db:
                lavoro = StrumentoLavoro(ente_id=self.ente_id, utente_id=self.utente_id, tipo=st.PDF_EDITABILE, richiesta={})
                db.add(lavoro)
                await db.flush()
                percorso = st.percorso_originale(lavoro.id)
                if con_file:
                    archivio.scrivi(str(self.archivio), percorso, b"%PDF-1.4 prova")
                lavoro.richiesta = {"nome": "Delibera 12.pdf", "percorso": percorso, "formato": formato}
                await db.commit()
                return lavoro.id

        return asyncio.run(crea())

    def _leggi(self, lavoro_id) -> StrumentoLavoro | None:
        async def leggi():
            async with self.sessioni() as db:
                return await db.get(StrumentoLavoro, lavoro_id)

        return asyncio.run(leggi())

    def _esegui(self, lavoro_id):
        async def esegui():
            if not await self.lavori.prendi_in_carico(lavoro_id):
                return "non preso"
            return await self.lavori.elabora(lavoro_id)

        return asyncio.run(esegui())

    def test_pdf_reso_modificabile(self):
        lavoro_id = self._lavoro("odt")
        self.assertIsNone(self._esegui(lavoro_id))
        self.assertEqual(self._esegui(lavoro_id), "non preso")  # messaggio duplicato
        self.assertEqual(self.documenti.ricevuti, [(b"%PDF-1.4 prova", "Delibera 12.pdf", "odt", 60)])
        lavoro = self._leggi(lavoro_id)
        self.assertEqual(lavoro.stato, StatoVerifica.COMPLETATA)
        self.assertEqual(lavoro.risultato["nome"], "Delibera 12.odt")
        self.assertEqual((lavoro.risultato["pagine"], lavoro.risultato["pagine_ocr"], lavoro.risultato["immagini"]), (3, 1, 2))
        self.assertEqual(archivio.leggi(str(self.archivio), lavoro.risultato["percorso"]), b"PK documento odt")
        self.assertTrue(lavoro.risultato["percorso"].startswith(f"strumenti/{lavoro_id}/"))
        self.assertIsNotNone(lavoro.completato_il)

    def test_pagine_scansionate_lette_dal_rag(self):
        self.documenti.scansionate = [2]
        self.rag = RagFinto({"status": "completed", "content": "...", "pages": ["uno", "Verbale di consegna", "tre"]})
        lavoro_id = self._lavoro()
        self.assertIsNone(self._esegui(lavoro_id))
        self.assertEqual(self._leggi(lavoro_id).stato, StatoVerifica.COMPLETATA)
        self.assertEqual(self.rag.inviati, ["Delibera 12.pdf"])
        self.assertEqual(self.documenti.trascrizioni, [None, {2: "Verbale di consegna"}])  # al suo posto

    def test_pagine_scansionate_senza_rag(self):
        self.documenti.scansionate = [2]
        lavoro_id = self._lavoro()
        self.assertIsNone(self._esegui(lavoro_id))
        lavoro = self._leggi(lavoro_id)
        self.assertEqual((lavoro.stato, lavoro.tentativi), (StatoVerifica.ERRORE, 1))
        self.assertIn("collegamento al RAG", lavoro.errore)
        # RAG che non legge il PDF: chiuso senza nuovi tentativi
        self.rag = RagFinto({"status": "failed", "error": "OCR non riuscito"})
        lavoro_id = self._lavoro()
        self.assertIsNone(self._esegui(lavoro_id))
        self.assertIn("OCR non riuscito", self._leggi(lavoro_id).errore)

    def test_documento_non_convertibile_senza_nuovi_tentativi(self):
        self.documenti.errori = [DocumentiError("Il PDF ha 400 pagine, oltre il limite di 300", 422)]
        lavoro_id = self._lavoro()
        self.assertIsNone(self._esegui(lavoro_id))
        lavoro = self._leggi(lavoro_id)
        self.assertEqual(lavoro.stato, StatoVerifica.ERRORE)
        self.assertIn("400 pagine", lavoro.errore)
        self.assertEqual(lavoro.tentativi, 1)

    def test_converter_occupato_ritentato_poi_chiuso(self):
        self.documenti.errori = [DocumentiError("Occupato", 503), DocumentiError("Servizio documenti non raggiungibile")]
        lavoro_id = self._lavoro()
        self.assertEqual(self._esegui(lavoro_id), 30)  # in coda per un nuovo tentativo
        lavoro = self._leggi(lavoro_id)
        self.assertEqual((lavoro.stato, lavoro.errore), (StatoVerifica.IN_CODA, "Occupato"))
        self.assertIsNone(self._esegui(lavoro_id))  # secondo e ultimo tentativo
        self.assertEqual(self._leggi(lavoro_id).stato, StatoVerifica.ERRORE)

    def test_pdf_non_piu_in_archivio(self):
        lavoro_id = self._lavoro(con_file=False)
        self.assertIsNone(self._esegui(lavoro_id))
        lavoro = self._leggi(lavoro_id)
        self.assertEqual(lavoro.stato, StatoVerifica.ERRORE)
        self.assertIn("non è più disponibile", lavoro.errore)
        self.assertEqual(self.documenti.ricevuti, [])

    def test_eliminato_durante_la_conversione(self):
        lavoro_id = self._lavoro()

        async def elimina():
            async with self.sessioni() as db:
                await db.execute(delete(StrumentoLavoro).where(StrumentoLavoro.id == lavoro_id))
                await db.commit()

        self.documenti.durante = elimina
        self.assertIsNone(self._esegui(lavoro_id))
        self.assertFalse(archivio.esiste(str(self.archivio), st.percorso_risultato(lavoro_id, "docx")))

    def test_fermi_bloccati_e_pulizia(self):
        fermo, vecchio, recente = self._lavoro(), self._lavoro(), self._lavoro()
        self.assertIsNone(self._esegui(vecchio))
        risultato = self._leggi(vecchio).risultato["percorso"]

        async def invecchia():
            async with self.sessioni() as db:
                await db.execute(update(StrumentoLavoro).where(StrumentoLavoro.id == fermo).values(
                    stato=StatoVerifica.IN_CORSO, avviato_il=datetime.now() - timedelta(hours=2)))  # fmt: skip
                await db.execute(update(StrumentoLavoro).where(StrumentoLavoro.id == vecchio).values(
                    created_at=datetime.now() - timedelta(days=2)))  # fmt: skip
                await db.commit()

        asyncio.run(invecchia())
        self.assertEqual(asyncio.run(self.lavori.recupera_bloccati()), 1)
        self.assertEqual(self._leggi(fermo).stato, StatoVerifica.IN_CODA)
        self.assertEqual(set(asyncio.run(self.lavori.fermi(timedelta(seconds=-60)))), {fermo, recente})
        self.assertEqual(asyncio.run(self.lavori.pulisci()), 1)
        self.assertIsNone(self._leggi(vecchio))
        self.assertFalse(archivio.esiste(str(self.archivio), risultato))
        self.assertFalse(archivio.esiste(str(self.archivio), st.percorso_originale(vecchio)))
        self.assertFalse((self.archivio / st.cartella_lavoro(vecchio)).exists())
        self.assertIsNotNone(self._leggi(recente))

    def test_nome_del_documento(self):
        self.assertEqual(st.nome_risultato("Delibera n° 4 «bis».pdf", "docx"), "Delibera n 4 bis.docx")
        self.assertEqual(st.nome_risultato("àèì.pdf", "odt"), "aei.odt")
        self.assertEqual(st.nome_risultato("«».pdf", "odt"), "documento.odt")


if __name__ == "__main__":
    unittest.main()
