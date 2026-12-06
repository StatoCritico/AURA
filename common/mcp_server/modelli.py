"""Tabelle del server MCP di AURA (0087_mcp_chiavi.sql, 0088_mcp_chiamate.sql). Stessa Base (e stesso
metadata) di common/models.py."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id


class ChiaveMcp(Base):
    """Chiave personale con cui un client MCP esterno (LibreChat, Claude...) usa gli strumenti di AURA
    con i permessi del suo utente. La chiave si mostra una volta sola: qui c'è solo l'impronta SHA-256
    e l'inizio (`prefisso`, per riconoscerla negli elenchi). Revocata = `revocata_il` valorizzato."""

    __tablename__ = "mcp_chiavi"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    nome: Mapped[str] = mapped_column(String(100))
    prefisso: Mapped[str] = mapped_column(String(20))
    impronta: Mapped[str] = mapped_column(String(64), unique=True)
    creata_da: Mapped[str | None] = mapped_column(String(36))  # utente che l'ha creata (lui o un ADMIN)
    ultimo_uso: Mapped[datetime | None] = mapped_column(DateTime)
    revocata_il: Mapped[datetime | None] = mapped_column(DateTime)
    revocata_da: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ChiamataMcp(Base):
    """Una chiamata a uno strumento MCP: chi, quale strumento, esito e durata. Niente argomenti né
    risultati (possono contenere dati personali). Serve anche al limite di chiamate per chiave."""

    __tablename__ = "mcp_chiamate"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True,
                                    autoincrement=True)
    ente_id: Mapped[str | None] = mapped_column(String(36))
    user_id: Mapped[str | None] = mapped_column(String(36))
    chiave_id: Mapped[str | None] = mapped_column(String(36))
    strumento: Mapped[str] = mapped_column(String(60))
    esito: Mapped[str] = mapped_column(String(20))  # OK, ERRORE, NEGATO, NON_RAGGIUNTA, LIMITE
    durata_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
