"""Tabelle dei CCNL (migrazione deploy/k8s/sql/0130_ccnl.sql), comuni a tutti gli enti."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, SmallInteger, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base

FONTI = ("cnel", "file")
STATI = ("in_coda", "in_corso", "fatto", "errore")


class ContrattoCollettivo(Base):
    __tablename__ = "ccnl_contratti"

    codice: Mapped[str] = mapped_column(String(8), primary_key=True)
    titolo: Mapped[str] = mapped_column(String(500))
    macrosettore: Mapped[str] = mapped_column(String(1))
    sottosezione: Mapped[str | None] = mapped_column(String(80))
    tipo: Mapped[str | None] = mapped_column(String(40))
    stato: Mapped[str] = mapped_column(String(20), default="vigente")
    di_settore: Mapped[bool] = mapped_column(Boolean, default=False)
    dirigenti: Mapped[bool] = mapped_column(Boolean, default=False)
    firmatari_datoriali: Mapped[str | None] = mapped_column(Text)
    firmatari_sindacali: Mapped[str | None] = mapped_column(Text)
    firmatari_altri: Mapped[str | None] = mapped_column(Text)
    confederazioni: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    principale: Mapped[bool] = mapped_column(Boolean, default=False)
    inizio: Mapped[date | None] = mapped_column(Date)
    scadenza: Mapped[date | None] = mapped_column(Date)
    datori: Mapped[int | None] = mapped_column(Integer)
    dipendenti: Mapped[int | None] = mapped_column(Integer)
    anno_dati: Mapped[int | None] = mapped_column(SmallInteger)
    divisioni_ateco: Mapped[str | None] = mapped_column(String(400))
    valido: Mapped[bool] = mapped_column(Boolean, default=True)
    versione: Mapped[str | None] = mapped_column(String(40))
    aggiunto_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())
    modificato_il: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.now, server_default=func.now(),
                                                           onupdate=datetime.now)  # fmt: skip
    ritirato_il: Mapped[datetime | None] = mapped_column(DateTime)


class CcnlAteco(Base):
    __tablename__ = "ccnl_ateco"

    ccnl: Mapped[str] = mapped_column(String(8), primary_key=True)
    ateco: Mapped[str] = mapped_column(String(10), primary_key=True, index=True)
    livello: Mapped[int] = mapped_column(SmallInteger)
    descrizione: Mapped[str | None] = mapped_column(String(500))


class AggiornamentoCcnl(Base):
    __tablename__ = "ccnl_aggiornamenti"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fonte: Mapped[str] = mapped_column(String(10))
    stato: Mapped[str] = mapped_column(String(10), default="in_coda")
    richiesto_da: Mapped[str | None] = mapped_column(String(100))
    file_nome: Mapped[str | None] = mapped_column(String(255))
    versione: Mapped[str | None] = mapped_column(String(40))
    data_fonte: Mapped[date | None] = mapped_column(Date)
    contratti: Mapped[int | None] = mapped_column(Integer)
    aggiunti: Mapped[int | None] = mapped_column(Integer)
    modificati: Mapped[int | None] = mapped_column(Integer)
    ritirati: Mapped[int | None] = mapped_column(Integer)
    ripristinati: Mapped[int | None] = mapped_column(Integer)
    collegamenti: Mapped[int | None] = mapped_column(Integer)
    messaggio: Mapped[str | None] = mapped_column(String(1000))
    creato_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())
    iniziato_il: Mapped[datetime | None] = mapped_column(DateTime)
    concluso_il: Mapped[datetime | None] = mapped_column(DateTime)
