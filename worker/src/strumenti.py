"""Lavori degli strumenti (coda "strumenti", tabella strumenti_lavori,
progettazione/strumenti.md): oggi la conversione di un PDF in documento modificabile (DOCX o
ODT). Il worker legge il PDF dall'archivio, lo manda al converter (/editabile: il converter
monta l'archivio in sola lettura) e salva il documento prodotto accanto al PDF. Se il PDF ha
pagine scansionate il converter ne dà l'elenco (non ha un OCR): il worker fa leggere il PDF
alla conversione del RAG dell'ente (common/scansioni.py) e rimanda al converter il testo di
quelle pagine, che va al suo posto.

Come per la trasparenza, la presa in carico usa SELECT ... FOR UPDATE SKIP LOCKED; gli errori
temporanei (converter occupato o non raggiungibile, RAG non raggiungibile) si ritentano fino a
WORKER_MAX_TENTATIVI, quelli del documento (PDF non leggibile, troppe pagine) chiudono subito
il lavoro. Lavori e file si cancellano dopo un giorno: sono documenti degli uffici.
"""

from __future__ import annotations

import asyncio
import logging
import socket
from datetime import datetime, timedelta

from sqlalchemy import DateTime, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common import archivio, scansioni
from common.config import Settings
from common.documenti import DocumentiError
from common.models import Ente, StatoVerifica, StrumentoLavoro
from common.strumenti import elimina_file, nome_risultato, percorso_risultato

log = logging.getLogger("worker.strumenti")

CONSERVAZIONE = timedelta(days=1)


def _ora() -> datetime:
    return datetime.now().replace(microsecond=0)


class LavoriStrumenti:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], documenti, settings: Settings, rag_http=None):
        self.sessionmaker = sessionmaker
        self.documenti = documenti
        self.settings = settings
        self.rag_http = rag_http  # pagine scansionate lette dal RAG dell'ente
        self.nome = socket.gethostname()

    async def prendi_in_carico(self, lavoro_id: str) -> bool:
        async with self.sessionmaker() as db:
            query = select(StrumentoLavoro).where(
                StrumentoLavoro.id == lavoro_id, StrumentoLavoro.stato == StatoVerifica.IN_CODA
            )
            if db.bind.dialect.name != "sqlite":
                query = query.with_for_update(skip_locked=True)
            lavoro = await db.scalar(query)
            if lavoro is None:
                log.debug("Lavoro %s non in coda (già preso, concluso o eliminato): ignorato", lavoro_id)
                return False
            lavoro.stato = StatoVerifica.IN_CORSO
            lavoro.worker = self.nome
            lavoro.avviato_il = _ora()
            lavoro.tentativi += 1
            await db.commit()
            log.info("Lavoro %s (%s) preso in carico, tentativo %d", lavoro.id, lavoro.tipo, lavoro.tentativi)
            return True

    async def elabora(self, lavoro_id: str) -> int | None:
        """Esegue il lavoro; se va ritentato restituisce i secondi di attesa."""
        async with self.sessionmaker() as db:
            lavoro = await db.get(StrumentoLavoro, lavoro_id)
            if lavoro is None:
                return None
            richiesta = dict(lavoro.richiesta)
            ente = await db.get(Ente, lavoro.ente_id)
        cartella = self.settings.archivio_dir
        risultato, errore, temporaneo = None, None, False
        try:
            contenuto = await asyncio.to_thread(archivio.leggi, cartella, richiesta["percorso"])
            formato = richiesta["formato"]
            documento, statistiche = await self._converti(contenuto, richiesta["nome"], formato, ente)
            nome = nome_risultato(richiesta["nome"], formato)
            percorso = percorso_risultato(lavoro_id, formato)
            await asyncio.to_thread(archivio.scrivi, cartella, percorso, documento)
            risultato = {"nome": nome, "percorso": percorso, "dimensione": len(documento), **statistiche}
            log.info("Lavoro %s completato: %s (%d byte, %s)", lavoro_id, nome, len(documento), statistiche)
        except archivio.FileNonInArchivio:
            errore = "Il PDF caricato non è più disponibile: caricalo di nuovo"
        except DocumentiError as e:
            errore, temporaneo = str(e), not e.definitivo
            log.warning("Lavoro %s non riuscito (%s): %s", lavoro_id, e.stato or "rete", e)
        except scansioni.ScansioneNonLetta as e:
            errore, temporaneo = str(e), e.temporaneo
            log.warning("Lavoro %s: pagine scansionate non lette: %s", lavoro_id, e)
        except Exception as e:  # noqa: BLE001 - imprevisto: si ritenta
            log.exception("Lavoro %s fallito", lavoro_id)
            errore, temporaneo = str(e) or type(e).__name__, True
        attesa = None
        async with self.sessionmaker() as db:
            lavoro = await db.get(StrumentoLavoro, lavoro_id)
            if lavoro is None:  # eliminato dall'utente durante la conversione
                if risultato:
                    await asyncio.to_thread(archivio.elimina, cartella, risultato["percorso"])
                return None
            if errore is None:
                lavoro.stato, lavoro.errore, lavoro.risultato = StatoVerifica.COMPLETATA, None, risultato
            elif temporaneo and lavoro.tentativi < self.settings.worker_max_tentativi:
                lavoro.stato, lavoro.errore = StatoVerifica.IN_CODA, errore[:2000]
                attesa = 30 * lavoro.tentativi
            else:
                lavoro.stato, lavoro.errore = StatoVerifica.ERRORE, errore[:2000]
            if lavoro.stato != StatoVerifica.IN_CODA:
                lavoro.completato_il = _ora()
            await db.commit()
        return attesa

    async def _converti(self, contenuto: bytes, nome: str, formato: str, ente) -> tuple[bytes, dict]:
        """Il documento dal converter; se ha pagine scansionate, il loro testo dal RAG."""
        timeout = self.settings.strumenti_timeout
        try:
            return await self.documenti.editabile(contenuto, nome, formato, timeout=timeout)
        except DocumentiError as e:
            if not e.scansionato:
                raise
            pagine = e.pagine
        rag = scansioni.rag_dell_ente(self.rag_http, ente, self.settings.chiave_cifratura)
        testi = await scansioni.pagine_dal_rag(rag, contenuto, nome, timeout=self.settings.rag_conversione_timeout)
        if not pagine or max(pagine) > len(testi):  # RAG che restituisce il testo intero, non pagina per pagina
            raise scansioni.ScansioneNonLetta(
                "Il RAG non restituisce il testo pagina per pagina: va aggiornato per leggere le pagine scansionate"
            )
        trascrizioni = {n: testi[n - 1] for n in pagine}
        return await self.documenti.editabile(contenuto, nome, formato, timeout=timeout, trascrizioni=trascrizioni)

    # --- manutenzione ---------------------------------------------------------------------

    async def recupera_bloccati(self) -> int:
        """Rimette in coda i lavori in corso da troppo tempo (worker terminato); oltre i
        tentativi li chiude in errore. Il limite supera l'attesa massima del lavoro: converter,
        RAG per le pagine scansionate, di nuovo converter."""
        attesa = 2 * self.settings.strumenti_timeout + self.settings.rag_conversione_timeout
        minuti = max(self.settings.worker_timeout_minuti, attesa / 60 + 5)
        limite = _ora() - timedelta(minutes=minuti)
        fermo = (StrumentoLavoro.stato == StatoVerifica.IN_CORSO, StrumentoLavoro.avviato_il < limite)
        async with self.sessionmaker() as db:
            in_errore = await db.execute(
                update(StrumentoLavoro)
                .where(*fermo, StrumentoLavoro.tentativi >= self.settings.worker_max_tentativi)
                .values(stato=StatoVerifica.ERRORE, errore="La conversione si è interrotta: riprova", completato_il=_ora())
            )
            in_coda = await db.execute(update(StrumentoLavoro).where(*fermo).values(stato=StatoVerifica.IN_CODA, worker=None))
            await db.commit()
            return in_errore.rowcount + in_coda.rowcount

    async def pulisci(self) -> int:
        """Cancella i lavori più vecchi di un giorno, con i loro file."""
        async with self.sessionmaker() as db:
            limite = await db.scalar(select(func.now(type_=DateTime))) - CONSERVAZIONE
            vecchi = (await db.scalars(select(StrumentoLavoro).where(StrumentoLavoro.created_at < limite))).all()
            for lavoro in vecchi:
                await asyncio.to_thread(elimina_file, self.settings.archivio_dir, lavoro)
            if vecchi:
                await db.execute(delete(StrumentoLavoro).where(StrumentoLavoro.id.in_([v.id for v in vecchi])))
                await db.commit()
            return len(vecchi)

    async def fermi(self, attesa: timedelta) -> list[str]:
        """Lavori in coda da più di `attesa` (messaggio perso o RabbitMQ non raggiungibile)."""
        async with self.sessionmaker() as db:
            # created_at lo scrive il database: si confronta con la sua ora
            limite = await db.scalar(select(func.now(type_=DateTime))) - attesa
            return list((await db.scalars(select(StrumentoLavoro.id).where(
                StrumentoLavoro.stato == StatoVerifica.IN_CODA, StrumentoLavoro.created_at < limite))).all())  # fmt: skip
