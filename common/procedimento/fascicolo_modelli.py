"""Tabelle del fascicolo dell'opera (deploy/k8s/sql/0245_fascicolo_opera.sql). Lo stato dei documenti si calcola ogni volta."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id

ID = BigInteger().with_variant(Integer, "sqlite")


class DocumentoAtteso(Base):
    """Un documento atteso cambiato o aggiunto dall'ente: prevale sulla riga con lo stesso codice in fascicolo_opera.yaml."""

    __tablename__ = "fascicolo_attesi"
    __table_args__ = (UniqueConstraint("ente_id", "codice", name="uq_fascicolo_attesi"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    codice: Mapped[str] = mapped_column(String(40))
    fase: Mapped[str] = mapped_column(String(2))
    nome: Mapped[str] = mapped_column(String(200))
    parole: Mapped[str | None] = mapped_column(String(500))
    natura: Mapped[str] = mapped_column(String(10), default="tutti")
    obbligo: Mapped[str] = mapped_column(String(12), default="regola")
    attivo: Mapped[bool] = mapped_column(Boolean, default=True)
    modificato_da: Mapped[str | None] = mapped_column(String(150))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class SceltaFascicolo(Base):
    """Su un documento atteso di un contratto: file abbinati a mano, oppure «non necessario» con il motivo."""

    __tablename__ = "fascicolo_scelte"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", "atteso", name="uq_fascicolo_scelte"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[int] = mapped_column(ID)
    atteso: Mapped[str] = mapped_column(String(40))
    non_necessario: Mapped[bool] = mapped_column(Boolean, default=False)
    motivo: Mapped[str | None] = mapped_column(String(1000))
    abbinati: Mapped[list | None] = mapped_column(JSON)
    versione: Mapped[int] = mapped_column(Integer, default=1)
    modificato_da: Mapped[str | None] = mapped_column(String(150))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class PacchettoFascicolo(Base):
    """Un pacchetto zip preparato: chi, quando, che cosa, impronta. Il file non si conserva."""

    __tablename__ = "fascicolo_pacchetti"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[int] = mapped_column(ID, index=True)
    destinatario: Mapped[str] = mapped_column(String(20))
    descrizione: Mapped[str | None] = mapped_column(String(255))
    nome_file: Mapped[str] = mapped_column(String(255))
    fasi: Mapped[list | None] = mapped_column(JSON)
    contenuto: Mapped[list | None] = mapped_column(JSON)
    documenti: Mapped[int] = mapped_column(Integer, default=0)
    mancanti: Mapped[int] = mapped_column(Integer, default=0)
    dimensione: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    creato_da: Mapped[str | None] = mapped_column(String(150))
    creato_il: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
