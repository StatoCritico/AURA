"""Tabelle dei codici di locali e asset (deploy/k8s/sql/0219_bim_codici.sql). Stessa Base di common/models.py.

AURA non è l'anagrafica dei locali e degli asset: qui stanno i formati dei codici dell'ente e l'ultimo elenco esportato
dal gestionale tecnico, con la data, per il confronto con i modelli."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import adesso
from common.models import Base, TestoLungo, nuovo_id


class BimCodici(Base):
    """Formati, regole per classe e nomi dei piani dell'ente (common/bim/codici.py: norma)."""

    __tablename__ = "bim_codici"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    dati: Mapped[dict[str, Any]] = mapped_column(JSON)
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso, server_default=func.now())


class BimCodiciElenco(Base):
    """Un elenco esportato dal gestionale. Vale l'ultimo non eliminato di ogni tipo; di quelli superati restano nome, data e
    colonne associate, non le righe."""

    __tablename__ = "bim_codici_elenchi"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    tipo: Mapped[str] = mapped_column(String(10))  # locali, asset
    nome_file: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    estratto_il: Mapped[date | None] = mapped_column(Date)
    associazione: Mapped[dict[str, Any]] = mapped_column(JSON)
    numero_righe: Mapped[int] = mapped_column(Integer)
    righe: Mapped[str | None] = mapped_column(TestoLungo, deferred=True)  # JSON, compresso se grande (verifiche.comprimi)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, server_default=func.now())
