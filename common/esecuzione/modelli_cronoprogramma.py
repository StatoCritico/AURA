"""Tabelle del cronoprogramma dei lavori (migrazione 0262, 31/12/2026; progettazione/aura_esecuzione_cronoprogramma.md).

Una riga di `esec_cronoprogrammi` è una versione: una sola è vigente, quelle superate non si modificano più. Le attività tengono sia ciò che
scrive l'utente (durata, `vincolo` = «non prima del», legami) sia le date calcolate, rifatte tutte insieme a ogni modifica."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from common.contabilita.modelli import IdLungo, Importo
from common.models import Base, nuovo_id

PREPARAZIONE, VIGENTE, SUPERATO = "preparazione", "vigente", "superato"
STATI = {PREPARAZIONE: "In preparazione", VIGENTE: "Vigente", SUPERATO: "Superato"}
PROGETTO, CONTRATTUALE, AGGIORNATO = "progetto", "contrattuale", "aggiornato"
TIPI = {PROGETTO: "Di progetto", CONTRATTUALE: "Contrattuale", AGGIORNATO: "Aggiornato"}


class Cronoprogramma(Base):
    __tablename__ = "esec_cronoprogrammi"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[int] = mapped_column(IdLungo, index=True)
    numero: Mapped[int] = mapped_column(SmallInteger)  # progressivo nel contratto
    nome: Mapped[str] = mapped_column(String(150))
    tipo: Mapped[str] = mapped_column(String(12), default=CONTRATTUALE)
    stato: Mapped[str] = mapped_column(String(12), default=PREPARAZIONE)
    inizio: Mapped[date] = mapped_column(Date)  # da qui partono le attività senza legami e senza una data propria
    data: Mapped[date | None] = mapped_column(Date)  # del documento
    atto: Mapped[str | None] = mapped_column(String(255))  # numero o atto che lo approva
    giorni_termini: Mapped[int] = mapped_column(Integer, default=0)  # sospensioni e proroghe già comprese nelle date
    documento: Mapped[str | None] = mapped_column(String(500))  # file caricato, relativo alla cartella del contratto
    versione: Mapped[int] = mapped_column(Integer, default=1)  # cresce a ogni modifica: due persone non si sovrascrivono
    note: Mapped[str | None] = mapped_column(Text)
    vigente_dal: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)


class AttivitaCronoprogramma(Base):
    __tablename__ = "esec_attivita"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    cronoprogramma_id: Mapped[str] = mapped_column(ForeignKey("esec_cronoprogrammi.id", ondelete="CASCADE"), index=True)
    padre_id: Mapped[str | None] = mapped_column(String(36))  # il gruppo di cui fa parte
    ordine: Mapped[int] = mapped_column(Integer, default=0)
    codice: Mapped[str] = mapped_column(String(40))
    nome: Mapped[str] = mapped_column(String(500))
    durata: Mapped[int | None] = mapped_column(Integer)  # giorni naturali; vuota: ancora da indicare
    vincolo: Mapped[date | None] = mapped_column(Date)  # non prima del; con `fissa` la data di inizio
    fissa: Mapped[bool] = mapped_column(Boolean, default=False)
    cardine: Mapped[bool] = mapped_column(Boolean, default=False)
    predecessori: Mapped[list | None] = mapped_column(JSON)  # [{"da": id, "tipo": "FI"|"II", "ritardo": giorni}]
    importo: Mapped[Decimal | None] = mapped_column(Importo)
    avanzamento: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal(0))
    inizio: Mapped[date | None] = mapped_column(Date)  # calcolate
    fine: Mapped[date | None] = mapped_column(Date)
    margine: Mapped[int | None] = mapped_column(Integer)
    critica: Mapped[bool] = mapped_column(Boolean, default=False)
