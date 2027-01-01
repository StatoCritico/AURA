"""La lettura di un PDF come lavoro (31/12/2026): la fa l'API se è breve, altrimenti il worker. Nessuna transazione resta aperta mentre si legge."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common import archivio
from common.contabilita import computo_pdf as C
from common.contabilita.modelli_documenti import ERRORE, IN_CODA, IN_CORSO, PRONTO, ComputoPdf

log = logging.getLogger("common.contabilita.computo_pdf")
SUBITO = 40  # pagine con il testo che l'API legge durante la richiesta; di più, o una scansione, va nel worker
ABBANDONATO = timedelta(minutes=30)  # senza progressi: il worker si è fermato


def _in_attesa(adesso: datetime):
    return or_(ComputoPdf.stato == IN_CODA, (ComputoPdf.stato == IN_CORSO) & (ComputoPdf.avviato_il < adesso - ABBANDONATO))


async def in_attesa(sessionmaker: async_sessionmaker[AsyncSession]) -> list[str]:
    async with sessionmaker() as s:
        return list(await s.scalars(select(ComputoPdf.id).where(_in_attesa(datetime.now()), ComputoPdf.eliminato_il.is_(None)).order_by(ComputoPdf.created_at)))


async def esegui(sessionmaker: async_sessionmaker[AsyncSession], cartella: str, id_: str, passo: float = 3.0) -> bool:
    """Prende il lavoro (uno solo ci riesce), legge e salva. L'avanzamento si scrive ogni [passo] secondi."""
    async with sessionmaker() as s:
        adesso = datetime.now()
        r = await s.execute(update(ComputoPdf).where(ComputoPdf.id == id_, _in_attesa(adesso), ComputoPdf.eliminato_il.is_(None))
                            .values(stato=IN_CORSO, avviato_il=adesso, lette=0, messaggio=None).execution_options(synchronize_session=False))  # fmt: skip
        percorso = await s.scalar(select(ComputoPdf.percorso).where(ComputoPdf.id == id_))
        await s.commit()
    if not r.rowcount:
        return False
    fatto = [0, 0]

    def avanza(lette: int, tutte: int) -> None:
        fatto[:] = [lette, tutte]

    def lavora() -> dict[str, Any]:
        return C.leggi(archivio.leggi(cartella, percorso), avanza)

    lavoro = asyncio.create_task(asyncio.to_thread(lavora))
    while not (await asyncio.wait({lavoro}, timeout=passo))[0]:
        async with sessionmaker() as s:
            await s.execute(update(ComputoPdf).where(ComputoPdf.id == id_).values(lette=fatto[0], pagine=fatto[1], avviato_il=datetime.now()))
            await s.commit()
    try:
        dati, valori = lavoro.result(), {}
        valori = {"stato": PRONTO, "dati": dati, "pagine": dati["pagine"], "lette": dati["pagine"], "messaggio": None}
    except C.PdfNonValido as e:
        valori = {"stato": ERRORE, "messaggio": str(e)[:1000]}
    except archivio.FileNonInArchivio:
        valori = {"stato": ERRORE, "messaggio": "Il file non è più nell'archivio di AURA"}
    except Exception:
        log.exception("Lettura del PDF non riuscita")
        valori = {"stato": ERRORE, "messaggio": "Lettura non riuscita: il PDF ha qualcosa che AURA non sa leggere. Prova con il PDF esportato dal programma dei computi"}
    async with sessionmaker() as s:
        await s.execute(update(ComputoPdf).where(ComputoPdf.id == id_, ComputoPdf.stato == IN_CORSO).values(**valori))
        await s.commit()
    return valori["stato"] == PRONTO
