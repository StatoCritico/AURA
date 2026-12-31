"""Controllo di un atto prima della firma (migrazione 0249): il testo com'era, i controlli fatti e i rilievi con la decisione della persona."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, TestoLungo, nuovo_id

IN_CODA, COMPLETATO, ERRORE = "in_coda", "completato", "errore"


class ControlloFirma(Base):
    __tablename__ = "controlli_firma"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    utente_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    bozza_id: Mapped[str | None] = mapped_column(ForeignKey("bozze.id", ondelete="CASCADE"), index=True)
    contratto_id: Mapped[str | None] = mapped_column(String(36))
    titolo: Mapped[str] = mapped_column(String(300))
    file_nome: Mapped[str | None] = mapped_column(String(255))
    file_percorso: Mapped[str | None] = mapped_column(String(500))
    data_riferimento: Mapped[date] = mapped_column(Date)
    # schede di controllo da applicare, allegati dichiarati da chi chiede e mancanze già note della bozza (campi vuoti, blocchi)
    richiesta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    testo: Mapped[str | None] = mapped_column(TestoLungo, deferred=True)
    sezioni: Mapped[list[Any] | None] = mapped_column(JSON, deferred=True)
    stato: Mapped[str] = mapped_column(String(20), default=IN_CODA)
    passo: Mapped[int] = mapped_column(Integer, default=0)  # 0 lettura, 1 dati e conti, 2 norme e checklist, 3 premesse e dispositivo
    controlli: Mapped[list[Any]] = mapped_column(JSON, default=list)  # [{codice, titolo, stato, nota}]
    rilievi: Mapped[list[Any]] = mapped_column(JSON, default=list)
    superato: Mapped[bool] = mapped_column(default=False)  # l'atto è cambiato dopo il controllo: va rifatto
    errore: Mapped[str | None] = mapped_column(String(1000))
    tentativi: Mapped[int] = mapped_column(Integer, default=0)
    toccato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_il: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    completato_il: Mapped[datetime | None] = mapped_column(DateTime)
