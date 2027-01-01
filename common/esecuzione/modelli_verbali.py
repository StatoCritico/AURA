"""Tabelle di Verbali e ordini (deploy/k8s/sql/0240_verbali_esecuzione.sql; progettazione/aura_esecuzione.md)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id

BOZZA, REGISTRATO, ANNULLATO = "bozza", "registrato", "annullato"
STATI = {BOZZA: "Bozza", REGISTRATO: "Registrato", ANNULLATO: "Annullato"}


def adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


class Verbale(Base):
    """Un verbale o un ordine di servizio. Conta nei termini solo se è registrato e non riguarda un ordine di lavoro."""

    __tablename__ = "esec_verbali"
    __table_args__ = (UniqueConstraint("ente_id", "chiave_numero", name="uq_esec_verbali_numero"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"))
    ordine_id: Mapped[str | None] = mapped_column(String(36))
    tipo: Mapped[str] = mapped_column(String(20))
    modalita: Mapped[str | None] = mapped_column(String(20))
    numero: Mapped[int] = mapped_column(Integer)
    chiave_numero: Mapped[str | None] = mapped_column(String(60))  # contratto:tipo:numero; vuota se la bozza è eliminata
    data: Mapped[date] = mapped_column(Date)
    oggetto: Mapped[str] = mapped_column(String(500))
    testo: Mapped[str | None] = mapped_column(Text)
    motivo: Mapped[str | None] = mapped_column(Text)
    riferimento: Mapped[str | None] = mapped_column(String(300))
    giorni: Mapped[int | None] = mapped_column(Integer)
    nuovo_termine: Mapped[date | None] = mapped_column(Date)
    sospensione_id: Mapped[str | None] = mapped_column(String(36))
    firmatari: Mapped[list[Any] | None] = mapped_column(JSON)
    fase: Mapped[str] = mapped_column(String(2))
    stato: Mapped[str] = mapped_column(String(12), default=BOZZA)
    registrato_da: Mapped[str | None] = mapped_column(String(100))
    registrato_il: Mapped[datetime | None] = mapped_column(DateTime)
    motivo_annullamento: Mapped[str | None] = mapped_column(String(1000))
    annullato_da: Mapped[str | None] = mapped_column(String(100))
    annullato_il: Mapped[datetime | None] = mapped_column(DateTime)
    firmato_percorso: Mapped[str | None] = mapped_column(String(500))  # relativo alla cartella del contratto
    firmato_sha256: Mapped[str | None] = mapped_column(String(64))
    firme: Mapped[list[Any] | None] = mapped_column(JSON)
    documento_percorso: Mapped[str | None] = mapped_column(String(500))
    giornale_id: Mapped[str | None] = mapped_column(String(36))
    versione: Mapped[int] = mapped_column(Integer, default=1)
    creato_da: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=adesso)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)


class TestoVerbale(Base):
    """Il testo di partenza scelto dall'ente per un tipo di verbale, al posto di quello di AURA."""

    __tablename__ = "esec_verbali_testi"
    __table_args__ = (UniqueConstraint("ente_id", "chiave", name="uq_esec_verbali_testi"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    chiave: Mapped[str] = mapped_column(String(41))  # tipo o tipo.modalita
    testo: Mapped[str] = mapped_column(Text)
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)
