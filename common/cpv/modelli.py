"""Tabelle del vocabolario CPV (migrazione deploy/k8s/sql/0125_cpv.sql), comuni a tutti gli enti."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, SmallInteger, String, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base

FONTI = ("seme", "repository", "file")
STATI = ("in_coda", "in_corso", "fatto", "errore")


class CodiceCpv(Base):
    __tablename__ = "cpv_codici"

    codice: Mapped[str] = mapped_column(String(8), primary_key=True)
    controllo: Mapped[str] = mapped_column(String(1))
    controllo_calcolato: Mapped[bool] = mapped_column(Boolean, default=False)
    livello: Mapped[int] = mapped_column(SmallInteger)
    padre: Mapped[str | None] = mapped_column(String(8), index=True)
    divisione: Mapped[str] = mapped_column(String(2))
    natura: Mapped[str] = mapped_column(String(10))
    proponibile: Mapped[bool] = mapped_column(Boolean, default=False)
    descrizione_it: Mapped[str] = mapped_column(String(500))
    descrizioni: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    valido: Mapped[bool] = mapped_column(Boolean, default=True)
    versione: Mapped[str | None] = mapped_column(String(40))
    aggiunto_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())
    modificato_il: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.now, server_default=func.now(),
                                                           onupdate=datetime.now)  # fmt: skip
    ritirato_il: Mapped[datetime | None] = mapped_column(DateTime)


class AggiornamentoCpv(Base):
    __tablename__ = "cpv_aggiornamenti"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fonte: Mapped[str] = mapped_column(String(10))
    stato: Mapped[str] = mapped_column(String(10), default="in_coda")
    richiesto_da: Mapped[str | None] = mapped_column(String(100))
    file_nome: Mapped[str | None] = mapped_column(String(255))
    versione: Mapped[str | None] = mapped_column(String(40))
    data_fonte: Mapped[date | None] = mapped_column(Date)
    sha256: Mapped[str | None] = mapped_column(String(64))  # del seme caricato (seme incluso o repository)
    lingue: Mapped[str | None] = mapped_column(String(120))
    codici: Mapped[int | None] = mapped_column(Integer)
    aggiunti: Mapped[int | None] = mapped_column(Integer)
    modificati: Mapped[int | None] = mapped_column(Integer)
    ritirati: Mapped[int | None] = mapped_column(Integer)
    ripristinati: Mapped[int | None] = mapped_column(Integer)
    messaggio: Mapped[str | None] = mapped_column(String(1000))
    creato_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())
    iniziato_il: Mapped[datetime | None] = mapped_column(DateTime)
    concluso_il: Mapped[datetime | None] = mapped_column(DateTime)
