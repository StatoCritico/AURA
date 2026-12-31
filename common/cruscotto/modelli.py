"""Soglie dei semafori dell'ente (deploy/k8s/sql/0244_scadenzario.sql)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base
from common.scadenzario.modelli import adesso


class ImpostazioniCruscotto(Base):
    __tablename__ = "cruscotto_impostazioni"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    soglie: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    aggiornato_da: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)
