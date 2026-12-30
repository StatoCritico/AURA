"""Tabelle delle macro (deploy/k8s/sql/0230_macro.sql). Stessa Base di common/models.py.

`vista` e `interno` sono JSON in un testo lungo: il tipo JSON di MySQL riordina le chiavi degli oggetti, e l'ordine delle colonne di una
tabella o delle chiavi di una variabile cambierebbe a ogni ripresa."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from common import archivio
from common.models import Base, TestoLungo, nuovo_id

log = logging.getLogger("macro")

GIORNI_ESECUZIONI = 90
GIORNI_FILE = 7


def adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


def _id() -> Mapped[str]:
    return mapped_column(String(36), primary_key=True, default=nuovo_id)


class MacroProcedura(Base):
    """Una macro scritta da un utente. Le predefinite sono nei file di common/macro/procedure."""

    __tablename__ = "macro_procedure"
    __table_args__ = (UniqueConstraint("user_id", "codice", name="uq_macro_procedure_codice"),)

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    codice: Mapped[str] = mapped_column(String(120))
    titolo: Mapped[str] = mapped_column(String(200))
    sorgente: Mapped[str] = mapped_column(TestoLungo)
    condivisa: Mapped[bool] = mapped_column(Boolean, default=False)  # visibile a tutto l'ente: solo l'amministratore
    creata_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, server_default=func.now())
    aggiornata_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, server_default=func.now())


class MacroEsecuzione(Base):
    __tablename__ = "macro_esecuzioni"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    codice: Mapped[str] = mapped_column(String(120))
    titolo: Mapped[str] = mapped_column(String(200))
    stato: Mapped[str] = mapped_column(String(20))
    istruzione: Mapped[int] = mapped_column(Integer, default=0)
    istruzioni: Mapped[int] = mapped_column(Integer, default=0)
    vista: Mapped[str] = mapped_column(TestoLungo)  # ciò che vede l'utente: eventi, richiesta, errore
    interno: Mapped[str] = mapped_column(TestoLungo)  # contatore, variabili, pila, sorgenti; cifrati con CHIAVE_CIFRATURA (routers/macro.py)
    blocco: Mapped[str | None] = mapped_column(String(36))  # chi la sta facendo avanzare
    blocco_fino: Mapped[datetime | None] = mapped_column(DateTime)  # rinnovato ogni pochi secondi: passato = processo caduto
    da_annullare: Mapped[bool] = mapped_column(Boolean, default=False)  # «Annulla» mentre stava lavorando
    creata_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, server_default=func.now())
    aggiornata_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, server_default=func.now())


class MacroFile(Base):
    """File caricati dall'utente o prodotti da un'operazione; il contenuto è nell'archivio."""

    __tablename__ = "macro_file"

    id: Mapped[str] = _id()
    esecuzione_id: Mapped[str] = mapped_column(ForeignKey("macro_esecuzioni.id", ondelete="CASCADE"))
    nome: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(150))
    dimensione: Mapped[int] = mapped_column(Integer)
    percorso: Mapped[str] = mapped_column(String(255))
    caricato: Mapped[bool] = mapped_column(Boolean, default=False)
    creato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, server_default=func.now())


async def elimina_file(db: AsyncSession, cartella: str, *condizioni: Any) -> int:
    """Toglie i file che rispettano le [condizioni]: prima dal database, poi dall'archivio (un file orfano pesa, una riga orfana è un errore)."""
    file = (await db.scalars(select(MacroFile).where(*condizioni).limit(5000))).all()
    if not file:
        return 0
    percorsi = [f.percorso for f in file]
    await db.execute(delete(MacroFile).where(MacroFile.id.in_([f.id for f in file])).execution_options(synchronize_session=False))
    await db.commit()
    for p in percorsi:
        try:
            archivio.elimina(cartella, p)
        except OSError as e:
            log.warning("File di una macro non eliminato dall'archivio: %s", e)
    return len(percorsi)


async def pulisci(db: AsyncSession, cartella: str, ora: datetime | None = None) -> tuple[int, int]:
    """(file, esecuzioni) eliminati: i file dopo 7 giorni, le esecuzioni ferme da 90 (finite o lasciate a metà)."""
    ora = ora or datetime.now()
    file = await elimina_file(db, cartella, MacroFile.creato_il < ora - timedelta(days=GIORNI_FILE))
    vecchie = MacroEsecuzione.aggiornata_il < ora - timedelta(days=GIORNI_ESECUZIONI)
    file += await elimina_file(db, cartella, MacroFile.esecuzione_id.in_(select(MacroEsecuzione.id).where(vecchie)))
    esito = await db.execute(delete(MacroEsecuzione).where(vecchie).execution_options(synchronize_session=False))
    await db.commit()
    return file, esito.rowcount or 0
