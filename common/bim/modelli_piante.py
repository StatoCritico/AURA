"""BIM: piante DXF da vedere sotto il modello (deploy/k8s/sql/0253_bim_piante.sql). Stessa Base di common/models.py."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Double, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import INTERO, _Coda, _creato, _ente, _id, adesso
from common.models import Base


class BimPianta(_Coda, Base):
    """Una pianta DXF da vedere sotto il modello; è anche la coda della lettura (worker/src/bim_piante.py)."""

    __tablename__ = "bim_piante"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    sede_id: Mapped[int] = mapped_column(INTERO)
    padiglione_id: Mapped[int | None] = mapped_column(INTERO)
    titolo: Mapped[str] = mapped_column(String(255))
    piano: Mapped[str | None] = mapped_column(String(255))  # il nome nell'IFC, se scelto da un modello
    quota: Mapped[float] = mapped_column(Double, default=0.0)  # metri, coordinate dell'IFC
    note: Mapped[str | None] = mapped_column(Text)
    nome_file: Mapped[str] = mapped_column(String(255))
    dimensione: Mapped[int] = mapped_column(INTERO)
    sha256: Mapped[str] = mapped_column(String(64))
    origine_percorso: Mapped[str | None] = mapped_column(String(1000))  # da dove si è copiata, nell'archivio
    cartella: Mapped[str] = mapped_column(String(400))
    unita_file: Mapped[str | None] = mapped_column(String(5))  # scritta nel file; NULL = il file non la dice
    unita: Mapped[str | None] = mapped_column(String(5))  # quella usata
    layer: Mapped[list[Any] | None] = mapped_column(JSON)
    aspetto: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    posizione: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # NULL = coordinate del file
    statistiche: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    impronta: Mapped[str | None] = mapped_column(String(36))  # del disegno preparato: cambia a ogni lettura
    revisione: Mapped[int] = mapped_column(Integer, default=1)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
