"""Tabelle dell'archivio degli IDS e dei controlli automatici (deploy/k8s/sql/0215_bim_automazioni.sql)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import LONGBLOB
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import INTERO, _creato, _ente, _id, adesso
from common.models import Base

ESEC_IN_CODA, ESEC_IN_CORSO, ESEC_FINITA, ESEC_ERRORE = "in_coda", "in_corso", "finita", "errore"
QUANDO = ("tutte", "problemi")


class BimIds(Base):
    __tablename__ = "bim_ids"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    titolo: Mapped[str] = mapped_column(String(255))
    note: Mapped[str | None] = mapped_column(Text)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    aggiornato_il: Mapped[datetime | None] = mapped_column(DateTime, onupdate=adesso)


class BimIdsVersione(Base):
    __tablename__ = "bim_ids_versioni"
    __table_args__ = (UniqueConstraint("ids_id", "numero", name="uq_bim_ids_versioni"),)

    id: Mapped[str] = _id()
    ids_id: Mapped[str] = mapped_column(ForeignKey("bim_ids.id", ondelete="CASCADE"))
    numero: Mapped[int] = mapped_column(Integer)
    nome_file: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    dimensione: Mapped[int] = mapped_column(Integer)
    contenuto: Mapped[bytes] = mapped_column(LargeBinary().with_variant(LONGBLOB(), "mysql"))  # il file com'è arrivato, gzip
    riassunto: Mapped[dict[str, Any]] = mapped_column(JSON)
    nota: Mapped[str | None] = mapped_column(Text)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()


class BimAutomazione(Base):
    __tablename__ = "bim_automazioni"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    titolo: Mapped[str] = mapped_column(String(255))
    # un solo modello, tutti i modelli di una sede, oppure (tutti e due vuoti) tutti i modelli dell'ente
    sede_id: Mapped[int | None] = mapped_column(INTERO)
    modello_id: Mapped[str | None] = mapped_column(String(36))
    passi: Mapped[dict[str, Any]] = mapped_column(JSON)  # common/bim/automazioni.py: norma_passi
    segnalazioni: Mapped[bool] = mapped_column(Boolean, default=False)
    attiva: Mapped[bool] = mapped_column(Boolean, default=True)
    attiva_dal: Mapped[datetime | None] = mapped_column(DateTime)  # vale per le versioni caricate da qui in poi
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime | None] = mapped_column(DateTime)


class BimAutomazioneSeguace(Base):
    __tablename__ = "bim_automazioni_seguaci"

    automazione_id: Mapped[str] = mapped_column(ForeignKey("bim_automazioni.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)  # users.id: chi non c'è più non riceve niente (avvisi.accoda)
    quando: Mapped[str] = mapped_column(String(20), default="problemi")


class BimAutomazioneEsecuzione(Base):
    __tablename__ = "bim_automazioni_esecuzioni"
    __table_args__ = (UniqueConstraint("automazione_id", "chiave", name="uq_bim_automazioni_esecuzioni"),)

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    automazione_id: Mapped[str] = mapped_column(ForeignKey("bim_automazioni.id", ondelete="CASCADE"))
    versione_id: Mapped[str] = mapped_column(String(36))
    chiave: Mapped[str] = mapped_column(String(80))  # l'id della versione: una sola esecuzione automatica; «utente:…» se a mano
    origine: Mapped[str] = mapped_column(String(20), default="versione")
    stato: Mapped[str] = mapped_column(String(20), default=ESEC_IN_CODA)
    passi: Mapped[list[Any] | None] = mapped_column(JSON)
    problemi: Mapped[int | None] = mapped_column(Integer)
    nuovi: Mapped[int | None] = mapped_column(Integer)
    segnalazioni: Mapped[list[Any] | None] = mapped_column(JSON)
    errore: Mapped[str | None] = mapped_column(Text)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    finita_il: Mapped[datetime | None] = mapped_column(DateTime)
