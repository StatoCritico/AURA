"""Tabelle delle classi openBIM e dell'ontologia dell'ente (deploy/k8s/sql/0211_bim_ontologia.sql).
Stessa Base di common/models.py."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id


def adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


class BimClasse(Base):
    """Classe importata da uno standard: IFC, un dizionario di bSDD, un file."""

    __tablename__ = "bim_classi"
    __table_args__ = (UniqueConstraint("ente_id", "sistema", "versione", "codice", name="uq_bim_classi"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    sistema: Mapped[str] = mapped_column(String(10))  # ifc, bsdd, altro
    versione: Mapped[str] = mapped_column(String(120))
    codice: Mapped[str] = mapped_column(String(150))
    nome: Mapped[str] = mapped_column(String(400))
    nome_it: Mapped[str | None] = mapped_column(String(400))
    padre: Mapped[str | None] = mapped_column(String(150))  # codice, stesso sistema e versione
    uri: Mapped[str | None] = mapped_column(String(500))
    dati: Mapped[Any] = mapped_column(JSON, nullable=True)
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class BimOntologiaClasse(Base):
    __tablename__ = "bim_ontologia_classi"
    __table_args__ = (UniqueConstraint("ente_id", "codice", name="uq_bim_ontologia_classi"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    codice: Mapped[str] = mapped_column(String(60))
    nome: Mapped[str] = mapped_column(String(255))
    descrizione: Mapped[str | None] = mapped_column(Text)
    padre_id: Mapped[str | None] = mapped_column(ForeignKey("bim_ontologia_classi.id", ondelete="SET NULL"))
    classe_ifc: Mapped[str | None] = mapped_column(String(100))
    tipo_predefinito: Mapped[str | None] = mapped_column(String(100))
    codice_categoria: Mapped[str | None] = mapped_column(String(20))
    colore: Mapped[str | None] = mapped_column(String(9))
    creato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso)
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class BimOntologiaProprieta(Base):
    __tablename__ = "bim_ontologia_proprieta"
    __table_args__ = (UniqueConstraint("classe_id", "pset", "nome", name="uq_bim_ontologia_proprieta"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    classe_id: Mapped[str] = mapped_column(ForeignKey("bim_ontologia_classi.id", ondelete="CASCADE"))
    pset: Mapped[str] = mapped_column(String(150))
    nome: Mapped[str] = mapped_column(String(150))
    tipo: Mapped[str] = mapped_column(String(60), default="testo")
    unita: Mapped[str | None] = mapped_column(String(30))
    obbligatoria: Mapped[bool] = mapped_column(Boolean, default=False)
    valori: Mapped[Any] = mapped_column(JSON, nullable=True)
    uri: Mapped[str | None] = mapped_column(String(500))


class BimOntologiaRelazione(Base):
    __tablename__ = "bim_ontologia_relazioni"
    __table_args__ = (UniqueConstraint("da_id", "tipo", "a_id", name="uq_bim_ontologia_relazioni"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    da_id: Mapped[str] = mapped_column(ForeignKey("bim_ontologia_classi.id", ondelete="CASCADE"))
    tipo: Mapped[str] = mapped_column(String(60))
    a_id: Mapped[str] = mapped_column(ForeignKey("bim_ontologia_classi.id", ondelete="CASCADE"))
