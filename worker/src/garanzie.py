"""Esame di polizze e fideiussioni (31/12/2026, common/garanzie/lavoro.py): lavori della tabella garanzie_esami, dalla coda «strumenti» con il messaggio
{"esame_garanzia_id"}. Presa in carico, tentativi e ripresa dei lavori fermi come gli altri (strumenti.py)."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import DateTime, func, select, update

from common import archivio, registro_ia, riservatezza, scansioni
from common.garanzie.esame import PdfNonLeggibile
from common.garanzie.lavoro import esegui
from common.garanzie.modelli import EsameGaranzia
from common.models import Ente, StatoVerifica
from pa_common.errori import FileNonValido

log = logging.getLogger("worker.garanzie")
MINUTI_FERMO = 60  # OCR e domande al modello: di solito pochi minuti


def _ora() -> datetime:
    return datetime.now().replace(microsecond=0)


class LavoriGaranzie:
    def __init__(self, sessionmaker, llm, settings, rag_http=None, sessionmaker_dati=None):
        self.sessionmaker, self.sessionmaker_dati = sessionmaker, sessionmaker_dati or sessionmaker
        self.llm, self.settings, self.rag_http = llm, settings, rag_http

    async def elabora(self, esame_id: str) -> None:
        async with self.sessionmaker() as db:
            q = select(EsameGaranzia).where(EsameGaranzia.id == esame_id, EsameGaranzia.stato == StatoVerifica.IN_CODA, EsameGaranzia.eliminato_il.is_(None))
            if db.bind.dialect.name != "sqlite":
                q = q.with_for_update(skip_locked=True)
            e = await db.scalar(q)
            if e is None:
                return
            e.stato, e.avviato_il, e.tentativi, e.errore = StatoVerifica.IN_CORSO, _ora(), e.tentativi + 1, None
            await db.commit()
            await db.refresh(e)
            ente = await db.get(Ente, e.ente_id)
            db.expunge_all()
        esito, errore, definitivo = None, None, False
        try:
            contenuto = await asyncio.to_thread(archivio.leggi, self.settings.archivio_dir, e.percorso)
            rag = scansioni.rag_dell_ente(self.rag_http, ente, self.settings.chiave_cifratura) if self.rag_http is not None else None

            async def pagine() -> list[str]:
                return await scansioni.pagine_dal_rag(rag, contenuto, e.nome, timeout=self.settings.rag_conversione_timeout)

            with riservatezza.usa_contesto(ente_id=e.ente_id, contesto="garanzie", lavoro=True), \
                    registro_ia.contesto_ia(oggetto="garanzie_esami", oggetto_id=e.id, utente_id=e.utente_id):
                esito = await esegui(self.sessionmaker, self.sessionmaker_dati, e, contenuto, self.llm, ente.nome, pagine if rag is not None else None)
        except archivio.FileNonInArchivio:
            errore, definitivo = "Il file non è più nell'archivio: caricalo di nuovo", True
        except (PdfNonLeggibile, FileNonValido, ValueError) as x:
            errore, definitivo = str(x), True
        except Exception as x:  # noqa: BLE001 - imprevisto: si ritenta
            log.exception("Esame %s non riuscito", esame_id)
            errore = str(x) or type(x).__name__
        async with self.sessionmaker() as db:
            e = await db.get(EsameGaranzia, esame_id)
            if e is None:
                return
            if errore is None:
                e.stato, e.esito, e.errore = StatoVerifica.COMPLETATA, esito, None
            elif definitivo or e.tentativi >= self.settings.worker_max_tentativi:
                e.stato, e.errore = StatoVerifica.ERRORE, errore[:2000]
            else:
                e.stato, e.errore = StatoVerifica.IN_CODA, errore[:2000]  # lo riprende la manutenzione
            if e.stato != StatoVerifica.IN_CODA:
                e.completato_il = _ora()
            await db.commit()
        log.info("Esame %s: %s", esame_id, errore or "completato")

    async def fermi(self, attesa: timedelta) -> list[str]:
        """Rimette in coda gli esami abbandonati e dà quelli in coda da più di [attesa]."""
        async with self.sessionmaker() as db:
            await db.execute(update(EsameGaranzia).where(EsameGaranzia.stato == StatoVerifica.IN_CORSO, EsameGaranzia.avviato_il < _ora() - timedelta(minutes=MINUTI_FERMO))
                             .values(stato=StatoVerifica.IN_CODA))  # fmt: skip
            await db.commit()
            limite = await db.scalar(select(func.now(type_=DateTime))) - attesa
            return list((await db.scalars(select(EsameGaranzia.id).where(
                EsameGaranzia.stato == StatoVerifica.IN_CODA, EsameGaranzia.created_at < limite, EsameGaranzia.eliminato_il.is_(None)))).all())  # fmt: skip
