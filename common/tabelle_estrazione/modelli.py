"""Tabelle di estrazione (migrazione 0245): una riga per documento, una colonna per domanda, una cella per risposta."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, TestoLungo, nuovo_id

BOZZA, IN_CODA, COMPLETATA, ANNULLATA = "bozza", "in_coda", "completata", "annullata"
# celle
DA_FARE, IN_CORSO, FATTA, ERRORE = "da_fare", "in_corso", "fatta", "errore"
# esito di una cella fatta
VERIFICATA, DA_CONTROLLARE, VUOTA = "verificata", "da_controllare", "vuota"
# righe
DA_LEGGERE, LETTO, NON_LETTO = "da_leggere", "letto", "non_letto"


class Tabella(Base):
    """La tabella è di chi la crea: gli altri utenti non la vedono."""

    __tablename__ = "tabelle_estrazione"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    utente_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    titolo: Mapped[str] = mapped_column(String(200))
    colonne: Mapped[list[Any]] = mapped_column(JSON, default=list)  # [{id, titolo, domanda, tipo, opzioni, campo}]
    stato: Mapped[str] = mapped_column(String(20), default=BOZZA)
    toccata_il: Mapped[datetime | None] = mapped_column(DateTime)  # ultimo passo del worker
    creata_il: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    aggiornata_il: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class Riga(Base):
    __tablename__ = "tabelle_estrazione_righe"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    tabella_id: Mapped[str] = mapped_column(ForeignKey("tabelle_estrazione.id", ondelete="CASCADE"), index=True)
    posizione: Mapped[int] = mapped_column(Integer, default=0)
    nome: Mapped[str] = mapped_column(String(255))
    origine: Mapped[str] = mapped_column(String(20), default="file")  # file, contratti, atto
    documento_id: Mapped[str | None] = mapped_column(String(36))  # testi_documenti: può sparire, il testo resta qui
    contratto_id: Mapped[str | None] = mapped_column(String(36))
    bozza_id: Mapped[str | None] = mapped_column(String(36))
    fase: Mapped[str | None] = mapped_column(String(200))
    file_percorso: Mapped[str | None] = mapped_column(String(500))  # file caricato, nell'archivio
    stato: Mapped[str] = mapped_column(String(20), default=DA_LEGGERE)
    errore: Mapped[str | None] = mapped_column(String(1000))  # o avviso (letto solo in parte)
    tentativi: Mapped[int] = mapped_column(Integer, default=0)
    testo: Mapped[str | None] = mapped_column(TestoLungo, deferred=True)
    sezioni: Mapped[list[Any] | None] = mapped_column(JSON, deferred=True)


class Cella(Base):
    """`valore` è la proposta, `valore_corretto` quello scritto a mano: la proposta non si perde. Importi «1234.50», date ISO, «si»/«no»."""

    __tablename__ = "tabelle_estrazione_celle"
    __table_args__ = (UniqueConstraint("riga_id", "colonna_id", name="uq_tabelle_estrazione_celle"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    tabella_id: Mapped[str] = mapped_column(ForeignKey("tabelle_estrazione.id", ondelete="CASCADE"), index=True)
    riga_id: Mapped[str] = mapped_column(ForeignKey("tabelle_estrazione_righe.id", ondelete="CASCADE"))
    colonna_id: Mapped[str] = mapped_column(String(20))
    stato: Mapped[str] = mapped_column(String(20), default=DA_FARE)
    esito: Mapped[str | None] = mapped_column(String(20))
    valore: Mapped[str | None] = mapped_column(Text)
    frase: Mapped[str | None] = mapped_column(Text)
    pagina: Mapped[int | None] = mapped_column(Integer)
    inizio: Mapped[int | None] = mapped_column(Integer)
    fine: Mapped[int | None] = mapped_column(Integer)
    motivo: Mapped[str | None] = mapped_column(String(500))
    corretta: Mapped[bool] = mapped_column(Boolean, default=False)
    valore_corretto: Mapped[str | None] = mapped_column(Text)
    controllata: Mapped[bool] = mapped_column(Boolean, default=False)  # una persona ha confermato il valore proposto
    controllata_da: Mapped[str | None] = mapped_column(String(36))
    controllata_il: Mapped[datetime | None] = mapped_column(DateTime)
    tentativi: Mapped[int] = mapped_column(Integer, default=0)
    avviata_il: Mapped[datetime | None] = mapped_column(DateTime)
    modello_llm: Mapped[str | None] = mapped_column(String(100))


class ModelloColonne(Base):
    """Colonne salvate da un utente per le tabelle successive; `condiviso`: le vede tutto l'ente."""

    __tablename__ = "tabelle_estrazione_modelli"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), index=True)
    utente_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    titolo: Mapped[str] = mapped_column(String(200))
    colonne: Mapped[list[Any]] = mapped_column(JSON)
    condiviso: Mapped[bool] = mapped_column(Boolean, default=False)
    creato_il: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
