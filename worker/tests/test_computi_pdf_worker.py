"""Lettura dei computi in PDF nel worker (worker/src/computi_pdf.py).

    cd worker/tests && python test_computi_pdf_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from computi_pdf import LavoriComputiPdf  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from common import archivio  # noqa: E402
from common.contabilita.modelli_documenti import ComputoPdf  # noqa: E402
from common.models import Base, Ente  # noqa: E402
from common.tests import computi_pdf_prova as T  # noqa: E402


class Giro(unittest.IsolatedAsyncioTestCase):
    async def test_legge_in_ordine_e_non_si_ferma_agli_errori(self):
        with tempfile.TemporaryDirectory() as cartella:
            motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/w.db")
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            S = async_sessionmaker(motore, expire_on_commit=False)
            ids = {}
            async with S() as s:
                ente = Ente(codice="ausl", nome="Esempio", dati_json={}, moduli_json=[])
                s.add(ente)
                await s.flush()
                fermo, attivo = datetime.now() - timedelta(hours=1), datetime.now()
                for nome, contenuto, stato, avvio in (("rotto", b"%PDF-1.4 rotto", "in_coda", None), ("buono", T.a_righe(), "in_coda", None), ("fermo", T.elenco(), "in_corso", fermo),
                                                      ("in lettura", T.elenco(), "in_corso", attivo), ("sparito", None, "in_coda", None)):  # fmt: skip
                    a = archivio.salva(cartella, contenuto or b"x", f"{nome}.pdf")
                    if contenuto is None:
                        archivio.elimina(cartella, a.percorso)
                    r = ComputoPdf(ente_id=ente.id, nome_file=nome, percorso=a.percorso, sha256=a.sha256, dimensione=a.dimensione, stato=stato, avviato_il=avvio)
                    s.add(r)
                    await s.flush()
                    ids[nome] = r.id
                await s.commit()
            w = LavoriComputiPdf(S, SimpleNamespace(archivio_dir=cartella))
            self.assertTrue(w.controlla())
            self.assertFalse(w.controlla())  # uno alla volta
            await asyncio.wait_for(w._task, 60)
            async with S() as s:
                r = {k: await s.get(ComputoPdf, i) for k, i in ids.items()}
            self.assertEqual({k: x.stato for k, x in r.items()}, {"rotto": "errore", "buono": "pronto", "fermo": "pronto", "in lettura": "in_corso", "sparito": "errore"})
            self.assertEqual((len(r["buono"].dati["voci"]), r["buono"].lette), (5, 1))
            self.assertIn("danneggiato", r["rotto"].messaggio)
            await motore.dispose()


if __name__ == "__main__":
    unittest.main()
