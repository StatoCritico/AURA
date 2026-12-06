"""Tabelle della riservatezza (0082_riservatezza.sql): modalità di ogni ente e registro delle
uscite verso destinazioni esterne. Stessa Base di common/models.py (stesso metadata)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base


class RiservatezzaEnte(Base):
    """Modalità del controllo delle uscite scelta dall'amministratore dell'ente (rigida,
    bilanciata, aperta) e pseudonimizzazione degli invii al modello esterno (C4, 0092). Senza
    riga, o con il campo vuoto, valgono RISERVATEZZA_MODALITA (predefinita: bilanciata) e
    RISERVATEZZA_PSEUDONIMI (predefinita: attiva)."""

    __tablename__ = "riservatezza_enti"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    modalita: Mapped[str | None] = mapped_column(String(20))  # None: quella predefinita (0092)
    pseudonimi: Mapped[bool | None] = mapped_column(Boolean)  # None: RISERVATEZZA_PSEUDONIMI (0092)
    modificata_da: Mapped[str | None] = mapped_column(String(255))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class UscitaRegistrata(Base):
    """Una uscita verso una destinazione esterna, o un blocco, o una richiesta di conferma (C8).
    MAI il contenuto: solo le categorie dei dati rilevati, l'esito e il motivo (scritto da AURA,
    senza i dati). Si cancella dopo RISERVATEZZA_CONSERVAZIONE_MESI."""

    __tablename__ = "riservatezza_uscite"
    __table_args__ = (Index("ix_riservatezza_uscite_ente_data", "ente_id", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    ente_id: Mapped[str | None] = mapped_column(String(36))  # None: lavoro senza ente
    utente: Mapped[str | None] = mapped_column(String(255))  # username, None nei lavori del worker
    tipo: Mapped[str] = mapped_column(String(20))  # LLM, MCP, HTTP
    destinazione: Mapped[str] = mapped_column(String(300))  # nome e host, mai il percorso con i parametri
    contesto: Mapped[str | None] = mapped_column(String(100))  # es. verifica, catasto, ricerca
    livello: Mapped[str | None] = mapped_column(String(20))  # PUBBLICO, INTERNO, RISERVATO
    modalita: Mapped[str] = mapped_column(String(20))
    categorie: Mapped[list[Any] | None] = mapped_column(JSON)  # es. ["CODICE_FISCALE", "EMAIL"]
    esito: Mapped[str] = mapped_column(String(20))  # consenti, chiedi, blocca, confermato
    motivo: Mapped[str | None] = mapped_column(String(500))
