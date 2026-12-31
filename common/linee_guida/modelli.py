"""Linee guida di revisione (migrazione 0246). La linea guida è dell'ufficio, la revisione di un documento è di chi la chiede."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, TestoLungo, nuovo_id

IN_LETTURA, BOZZA, APPROVATA, ERRORE = "in_lettura", "bozza", "approvata", "errore"
IN_CODA, COMPLETATA, ANNULLATA = "in_coda", "completata", "annullata"

CONFORME, ACCETTABILE, NON_CONFORME, ASSENTE, DA_CONTROLLARE = "conforme", "accettabile", "non_conforme", "assente", "da_controllare"
ESITI = {CONFORME: "Conforme", ACCETTABILE: "Accettabile", NON_CONFORME: "Non conforme", ASSENTE: "Assente", DA_CONTROLLARE: "Da controllare"}


class LineaGuida(Base):
    __tablename__ = "linee_guida"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), index=True)
    creata_da: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    titolo: Mapped[str] = mapped_column(String(200))
    descrizione: Mapped[str | None] = mapped_column(String(1000))
    stato: Mapped[str] = mapped_column(String(20), default=BOZZA)
    # [{id, tema, posizione, accettabile, inaccettabile, perche, frase, pagina, trovata}]
    regole: Mapped[list[Any]] = mapped_column(JSON, default=list)
    versione: Mapped[int] = mapped_column(Integer, default=0)  # l'ultima approvata (linee_guida_versioni.numero)
    file_nome: Mapped[str | None] = mapped_column(String(255))
    file_percorso: Mapped[str | None] = mapped_column(String(500))
    testo: Mapped[str | None] = mapped_column(TestoLungo, deferred=True)
    sezioni: Mapped[list[Any] | None] = mapped_column(JSON, deferred=True)
    pezzi_fatti: Mapped[int] = mapped_column(Integer, default=0)
    pezzi_totali: Mapped[int] = mapped_column(Integer, default=0)
    errore: Mapped[str | None] = mapped_column(String(1000))
    tentativi: Mapped[int] = mapped_column(Integer, default=0)
    toccata_il: Mapped[datetime | None] = mapped_column(DateTime)
    approvata_da: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approvata_il: Mapped[datetime | None] = mapped_column(DateTime)
    creata_il: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    aggiornata_il: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class VersioneLinea(Base):
    """Le regole com'erano quando una persona le ha approvate: non cambiano più."""

    __tablename__ = "linee_guida_versioni"
    __table_args__ = (UniqueConstraint("linea_guida_id", "numero", name="uq_linee_guida_versioni"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    linea_guida_id: Mapped[str] = mapped_column(ForeignKey("linee_guida.id", ondelete="CASCADE"))
    numero: Mapped[int] = mapped_column(Integer)
    regole: Mapped[list[Any]] = mapped_column(JSON)
    approvata_da: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approvata_il: Mapped[datetime] = mapped_column(DateTime)


class Revisione(Base):
    """Un documento controllato con una versione approvata. Gli esiti sono nell'ordine delle regole."""

    __tablename__ = "linee_guida_revisioni"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    utente_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    linea_guida_id: Mapped[str | None] = mapped_column(ForeignKey("linee_guida.id", ondelete="SET NULL"))
    titolo_linea: Mapped[str] = mapped_column(String(200))
    versione: Mapped[int] = mapped_column(Integer)
    file_nome: Mapped[str] = mapped_column(String(255))
    file_percorso: Mapped[str | None] = mapped_column(String(500))
    testo: Mapped[str | None] = mapped_column(TestoLungo, deferred=True)
    sezioni: Mapped[list[Any] | None] = mapped_column(JSON, deferred=True)
    stato: Mapped[str] = mapped_column(String(20), default=IN_CODA)
    # [{regola: {...}, stato: da_fare|fatta|errore, esito, frase, pagina, inizio, fine, motivo, testo_proposto, scartata, nel_word}]
    esiti: Mapped[list[Any]] = mapped_column(JSON, default=list)
    errore: Mapped[str | None] = mapped_column(String(1000))
    tentativi: Mapped[int] = mapped_column(Integer, default=0)
    toccata_il: Mapped[datetime | None] = mapped_column(DateTime)
    modello_llm: Mapped[str | None] = mapped_column(String(100))
    creata_il: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    completata_il: Mapped[datetime | None] = mapped_column(DateTime)
