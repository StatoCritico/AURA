"""File di atti e norme con pagine scansionate (coda "convertiti", worker.py), su SQLite: il
converter non li legge (non ha un OCR), il worker li fa leggere al RAG dell'ente e prosegue
come per un file convertito; senza RAG il file va in errore con il motivo. L'ente di una
norma è quello di chi l'ha caricata.
    cd worker/tests && python test_convertiti_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.orm import undefer  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from common import archivio, scansioni  # noqa: E402
from common.config import Settings  # noqa: E402
from common.documenti import PAGINE_SCANSIONATE  # noqa: E402
from common.models import AttoControllato, Base, Ente, Modulo, NormaTestoCaricato, StatoTestoNorma, User  # noqa: E402
from worker import Worker  # noqa: E402

PDF = b"%PDF-1.4\n%prova\n"


class RagFinto:
    def __init__(self):
        self.inviati: list[str] = []

    async def avvia_conversione(self, contenuto, nome, formato="markdown"):
        self.inviati.append(nome)
        return "a" * 32

    async def conversione(self, job_id):
        return {"status": "completed", "content": "...", "pages": ["# Determinazione", "Allegato scansionato"]}


class Convertiti(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.archivio = str(Path(self.cartella.name) / "archivio")
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/prova.db", poolclass=NullPool)
        self.sessioni = async_sessionmaker(self.motore, expire_on_commit=False)
        settings = Settings(_env_file=None, database_url="sqlite+aiosqlite://", llm_provider="ollama",
                            llm_model="finto", archivio_dir=self.archivio)  # fmt: skip
        self.worker = Worker(self.sessioni, None, None, settings, None)
        self.rag, self.enti_rag = RagFinto(), []
        self._originali = scansioni.rag_dell_ente, scansioni.INTERVALLO

        def rag_dell_ente(http, ente, segreto):
            self.enti_rag.append(ente.id if ente else None)
            return self.rag if ente and ente.codice == "con-rag" else None

        scansioni.rag_dell_ente, scansioni.INTERVALLO = rag_dell_ente, 0.0
        archivio.scrivi(self.archivio, "atti/a.pdf", PDF)

        async def prepara():
            async with self.motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(self.motore, expire_on_commit=False) as db:
                for codice in ("con-rag", "senza-rag"):
                    ente = Ente(codice=codice, nome=codice, dati_json={}, moduli_json=[Modulo.REDAZIONE])
                    db.add(ente)
                    await db.flush()
                    utente = User(ente_id=ente.id, username="utente", origine="LOCALE", ruoli=["REDATTORE"])
                    atto = AttoControllato(ente_id=ente.id, sessione_id="s", data_adozione=date(2026, 3, 1),
                                           file_nome="a.pdf", file_mime="application/pdf", file_percorso="atti/a.pdf")  # fmt: skip
                    db.add_all([utente, atto])
                    await db.flush()
                    setattr(self, codice.replace("-", "_"), (ente.id, utente.id, atto.id))
                await db.commit()

        asyncio.run(prepara())

    def tearDown(self):
        scansioni.rag_dell_ente, scansioni.INTERVALLO = self._originali
        asyncio.run(self.motore.dispose())
        self.cartella.cleanup()

    def _ricevi(self, **dati):
        async def ricevi():
            messaggio = {"percorso": "atti/a.pdf", "nome_file": "a.pdf", "markdown": None,
                         "errore": "1 pagine su 2 sono scansionate", "codice": PAGINE_SCANSIONATE, **dati}  # fmt: skip
            await self.worker.gestisci_convertito(messaggio)
            await self.worker.gestisci_convertito(messaggio)  # duplicato mentre il RAG legge: ignorato
            await asyncio.gather(*self.worker._ritardati)

        asyncio.run(ricevi())

    def _leggi(self, modello, chiave):
        async def leggi():
            async with self.sessioni() as db:
                return await db.get(modello, chiave, options=[undefer("*")])

        return asyncio.run(leggi())

    def test_atto_letto_dal_rag(self):
        ente_id, _, atto_id = self.con_rag
        self._ricevi(atto_id=atto_id)
        atto = self._leggi(AttoControllato, atto_id)
        self.assertEqual((atto.stato, atto.contenuto_testo), ("IN_ANALISI", "# Determinazione\n\nAllegato scansionato\n"))
        self.assertEqual((self.rag.inviati, self.enti_rag), (["a.pdf"], [ente_id]))
        self.assertEqual(self.worker._in_scansione, set())

    def test_atto_senza_rag_in_errore(self):
        self._ricevi(atto_id=self.senza_rag[2])
        self.assertEqual(self._leggi(AttoControllato, self.senza_rag[2]).stato, "ERRORE_CONVERSIONE")
        self.assertEqual(self.rag.inviati, [])

    def test_norma_con_il_rag_di_chi_l_ha_caricata(self):
        ente_id, utente_id, _ = self.con_rag

        async def crea():
            async with self.sessioni() as db:
                testo = NormaTestoCaricato(urn_atto="urn:nir:stato:legge:2026;1", vigenza_inizio=date(2026, 1, 1),
                                           file_nome="a.pdf", file_mime="application/pdf", file_percorso="atti/a.pdf",
                                           file_sha256="x", file_dimensione=len(PDF), caricato_da=utente_id)  # fmt: skip
                db.add(testo)
                await db.commit()
                return testo.id

        testo_id = asyncio.run(crea())
        self._ricevi(testo_norma_id=testo_id)
        testo = self._leggi(NormaTestoCaricato, testo_id)
        self.assertEqual((testo.stato, testo.testo), (StatoTestoNorma.DA_CONFERMARE, "# Determinazione\n\nAllegato scansionato\n"))
        self.assertEqual(self.enti_rag, [ente_id])


if __name__ == "__main__":
    unittest.main()
