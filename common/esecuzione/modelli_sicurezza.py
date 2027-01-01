"""Tabelle di Sicurezza di cantiere (deploy/k8s/sql/0247_esecuzione_sicurezza.sql). Solo imprese: nessun dato dei singoli lavoratori."""

from __future__ import annotations

from datetime import date

from sqlalchemy import JSON, Boolean, Date, Integer, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.esecuzione.modelli_materiali import Comune, IdLungo, _ente
from common.models import Base


class Cantiere(Comune, Base):
    """Dati del cantiere di un contratto per le regole e per la notifica preliminare. Vuoto = vale il dato del contratto."""

    __tablename__ = "esec_cantieri"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", name="uq_esec_cantieri"),)

    ente_id: Mapped[str] = _ente()
    imprese_previste: Mapped[int | None] = mapped_column(SmallInteger)
    autonomi_previsti: Mapped[int | None] = mapped_column(SmallInteger)
    uomini_giorno: Mapped[int | None] = mapped_column(Integer)
    lavoratori_max: Mapped[int | None] = mapped_column(SmallInteger)
    indirizzo: Mapped[str | None] = mapped_column(String(300))
    natura_opera: Mapped[str | None] = mapped_column(String(500))
    inizio: Mapped[date | None] = mapped_column(Date)
    durata_giorni: Mapped[int | None] = mapped_column(Integer)
    soggetti: Mapped[dict | None] = mapped_column(JSON)  # committente, responsabile, csp, cse: {nome, indirizzo}
    notifica_inviata_il: Mapped[date | None] = mapped_column(Date)  # l'ultima, aggiornamenti compresi
    notifica_imprese: Mapped[list | None] = mapped_column(JSON)  # operatori.id scritti in quella notifica


class Impresa(Comune, Base):
    """Impresa o lavoratore autonomo del cantiere."""

    __tablename__ = "esec_imprese"

    ente_id: Mapped[str] = _ente()
    operatore_id: Mapped[int] = mapped_column(IdLungo, index=True)  # operatori.id
    ruolo: Mapped[str] = mapped_column(String(20))
    in_cantiere: Mapped[bool] = mapped_column(Boolean, default=True)  # falso: affidataria che affida tutto ad altri
    lavorazioni: Mapped[str | None] = mapped_column(String(500))
    inizio: Mapped[date | None] = mapped_column(Date)
    fine: Mapped[date | None] = mapped_column(Date)
    patente_numero: Mapped[str | None] = mapped_column(String(60))
    patente_punteggio: Mapped[int | None] = mapped_column(SmallInteger)
    patente_stato: Mapped[str | None] = mapped_column(String(10))
    patente_controllo_il: Mapped[date | None] = mapped_column(Date)
    patente_esenzione: Mapped[str | None] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(Text)
