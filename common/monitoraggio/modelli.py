"""Modelli ORM del monitoraggio normativo, allineati a deploy/k8s/sql/0089_avvisi_normativi.sql e
0090_temi_sorvegliati.sql. Usano la stessa Base di common/models.py (stesso metadata)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id

TestoMedio = Text().with_variant(MEDIUMTEXT(), "mysql").with_variant(MEDIUMTEXT(), "mariadb")


# --- 0089: avvisi a chi usa la norma -----------------------------------------------------------


class NormaModifica(Base):
    """Nuovo testo di un articolo trovato da normattiva-sync (scritta nella stessa transazione
    della nuova versione). `avvisata_il` vuota: gli avvisi non sono ancora partiti (il giro
    successivo li manda)."""

    __tablename__ = "norme_modifiche"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    urn_atto: Mapped[str] = mapped_column(String(255))
    articolo: Mapped[str] = mapped_column(String(30))
    rubrica: Mapped[str | None] = mapped_column(Text)
    vigenza_inizio: Mapped[date | None] = mapped_column(Date)  # da quando vale il nuovo testo
    vigenza_precedente: Mapped[date | None] = mapped_column(Date)  # inizio del testo sostituito
    testo_prima: Mapped[str | None] = mapped_column(TestoMedio)
    testo_dopo: Mapped[str | None] = mapped_column(TestoMedio)
    rilevata_il: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    avvisata_il: Mapped[datetime | None] = mapped_column(DateTime)


class AvvisoNormativo(Base):
    """Avviso a una persona (utente di AURA o solo indirizzo, es. il RUP di un contratto che non
    usa AURA): lo stesso testo dell'email, letto nella Home e in Archivi → Aggiornamenti."""

    __tablename__ = "avvisi_normativi"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    email: Mapped[str | None] = mapped_column(String(255))
    tipo: Mapped[str] = mapped_column(String(20), default="NORMA")  # NORMA | TEMI
    oggetto: Mapped[str] = mapped_column(String(255))
    testo: Mapped[str] = mapped_column(TestoMedio)
    # articoli e atti: [{urn_atto, articolo, citazione, vigenza_inizio, atti: [{id, oggetto, ...}]}]
    dati_json: Mapped[Any | None] = mapped_column(JSON)
    letto_il: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PreferenzaMonitoraggio(Base):
    """Preferenze di un utente; senza riga valgono i predefiniti (avvisi normativi: sì)."""

    __tablename__ = "monitoraggio_preferenze"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    avvisi_normativi: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


# --- 0090: temi sorvegliati --------------------------------------------------------------------


class EsitoGiro:
    OK = "OK"
    FONTE_NON_RAGGIUNTA = "FONTE_NON_RAGGIUNTA"  # Normattiva non ha risposto: nessuna verifica fatta
    ERRORE = "ERRORE"


class TipoNovita:
    ARTICOLO_MODIFICATO = "ARTICOLO_MODIFICATO"  # nuovo testo di un articolo collegato
    ATTO_AGGIORNATO = "ATTO_AGGIORNATO"  # atto collegato aggiornato su Normattiva
    ATTO_NUOVO = "ATTO_NUOVO"  # atto trovato con le parole chiave


class TemaSorvegliato(Base):
    __tablename__ = "temi_sorvegliati"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    nome: Mapped[str] = mapped_column(String(200))
    descrizione: Mapped[str | None] = mapped_column(Text)
    parole_chiave: Mapped[str | None] = mapped_column(Text)  # una ricerca per riga
    frequenza_giorni: Mapped[int] = mapped_column(Integer, default=7)
    attivo: Mapped[bool] = mapped_column(Boolean, default=True)
    da_controllare: Mapped[bool] = mapped_column(Boolean, default=False)  # «Controlla ora»
    ultimo_giro: Mapped[datetime | None] = mapped_column(DateTime)
    # fine del periodo davvero controllato: se Normattiva non risponde non avanza e il giro
    # successivo ricontrolla dallo stesso punto
    verificato_al: Mapped[datetime | None] = mapped_column(DateTime)
    ultimo_esito: Mapped[str | None] = mapped_column(String(30))  # EsitoGiro
    ultimo_messaggio: Mapped[str | None] = mapped_column(Text)
    creato_da: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class TemaNorma(Base):
    """Articolo (con `articolo`) o atto intero (senza) collegato a un tema, per URN."""

    __tablename__ = "temi_norme"
    __table_args__ = (UniqueConstraint("tema_id", "urn_atto", "articolo", name="uq_tema_norma"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    tema_id: Mapped[str] = mapped_column(ForeignKey("temi_sorvegliati.id", ondelete="CASCADE"))
    urn_atto: Mapped[str] = mapped_column(String(255))
    articolo: Mapped[str | None] = mapped_column(String(30))
    citazione: Mapped[str | None] = mapped_column(String(500))


class TemaIscritto(Base):
    __tablename__ = "temi_iscritti"

    tema_id: Mapped[str] = mapped_column(ForeignKey("temi_sorvegliati.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class NovitaTema(Base):
    """Novità raccolta dal giro per un tema, con la classificazione del modello linguistico
    interno (`materiale` vuota: non classificata) e l'eventuale correzione dell'utente."""

    __tablename__ = "temi_novita"
    __table_args__ = (UniqueConstraint("tema_id", "chiave", name="uq_tema_novita"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    tema_id: Mapped[str] = mapped_column(ForeignKey("temi_sorvegliati.id", ondelete="CASCADE"))
    tipo: Mapped[str] = mapped_column(String(30))  # TipoNovita
    chiave: Mapped[str] = mapped_column(String(255))  # per non registrare due volte la stessa novità
    urn: Mapped[str | None] = mapped_column(String(300))
    titolo: Mapped[str] = mapped_column(String(500))
    data: Mapped[date | None] = mapped_column(Date)  # vigenza del nuovo testo o pubblicazione
    dettaglio: Mapped[str | None] = mapped_column(Text)  # differenze o descrizione
    materiale: Mapped[bool | None] = mapped_column(Boolean)
    motivazione: Mapped[str | None] = mapped_column(Text)
    classificata_da: Mapped[str | None] = mapped_column(String(20))  # LLM | UTENTE
    modello_llm: Mapped[str | None] = mapped_column(String(100))
    corretta_da: Mapped[str | None] = mapped_column(String(36))
    corretta_il: Mapped[datetime | None] = mapped_column(DateTime)
    giro_il: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
