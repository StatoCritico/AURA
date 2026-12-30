"""Tabella delle lenti della voce BIM (deploy/k8s/sql/0217_bim_lenti.sql). Stessa Base di common/models.py."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import INTERO, _creato, _ente, _id
from common.models import Base


class BimLente(Base):
    __tablename__ = "bim_lenti"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    sede_id: Mapped[int | None] = mapped_column(INTERO)  # NULL = vale per tutto l'ente
    titolo: Mapped[str] = mapped_column(String(255))
    descrizione: Mapped[str | None] = mapped_column(String(2000))
    dati: Mapped[dict[str, Any]] = mapped_column(JSON)
    condivisa: Mapped[bool] = mapped_column(Boolean, default=False)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime | None] = mapped_column(DateTime)
