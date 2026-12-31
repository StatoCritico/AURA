"""Accesso agli atti – tabelle (migrazione 0247). I dati del richiedente stanno solo qui: fuori dal catalogo della Chat AI e dalle griglie di Patrimonio."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, SmallInteger, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.dati_ente.modelli import ID
from common.models import Base

SCHEDA = "atti.accesso"


class Richiesta(Base):
    __tablename__ = "accesso_richieste"
    __table_args__ = (UniqueConstraint("ente_id", "anno", "numero", name="uq_accesso_richieste_numero"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    anno: Mapped[int] = mapped_column(SmallInteger)
    numero: Mapped[int] = mapped_column(Integer)
    tipo: Mapped[str] = mapped_column(String(24))
    richiedente: Mapped[str] = mapped_column(String(255))
    contatti: Mapped[str | None] = mapped_column(String(255))
    protocollo: Mapped[str | None] = mapped_column(String(60))
    data: Mapped[date] = mapped_column(Date)  # presentazione all'ufficio competente
    contratto_id: Mapped[int | None] = mapped_column(ID, index=True)
    oggetto: Mapped[str] = mapped_column(Text)
    motivazione: Mapped[str | None] = mapped_column(Text)
    correzione_chiesta: Mapped[date | None] = mapped_column(Date)
    correzione_ricevuta: Mapped[date | None] = mapped_column(Date)
    aggiudicazione: Mapped[date | None] = mapped_column(Date)  # atti di gara: comunicazione digitale dell'aggiudicazione
    oscuramento_negato: Mapped[bool] = mapped_column(Boolean, default=False)  # atti di gara: segreti dichiarati nell'offerta e non riconosciuti
    stato: Mapped[str] = mapped_column(String(20), default="Ricevuta")
    esito: Mapped[str | None] = mapped_column(String(24))
    esito_motivo: Mapped[str | None] = mapped_column(Text)
    esito_data: Mapped[date | None] = mapped_column(Date)
    differita_al: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    creata_da: Mapped[str | None] = mapped_column(String(100))
    creata_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())
    aggiornata_il: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.now, server_default=func.now(), onupdate=datetime.now)


class _Figlia:
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    richiesta_id: Mapped[int] = mapped_column(ForeignKey("accesso_richieste.id", ondelete="CASCADE"), index=True)


class Controinteressato(_Figlia, Base):
    __tablename__ = "accesso_controinteressati"

    nome: Mapped[str] = mapped_column(String(255))
    contatti: Mapped[str | None] = mapped_column(String(255))
    comunicazione: Mapped[date | None] = mapped_column(Date)
    ricevuta: Mapped[date | None] = mapped_column(Date)
    opposizione: Mapped[date | None] = mapped_column(Date)
    opposizione_testo: Mapped[str | None] = mapped_column(Text)
    avviso_ricevuto: Mapped[date | None] = mapped_column(Date)  # accolta nonostante l'opposizione: ricezione dell'avviso


class DocumentoAccesso(_Figlia, Base):
    __tablename__ = "accesso_documenti"

    documento_id: Mapped[str] = mapped_column(String(36))  # testi_documenti.id
    nome: Mapped[str] = mapped_column(String(255))
    percorso: Mapped[str] = mapped_column(String(1024))  # relativo alla cartella dei contratti
    formato: Mapped[str | None] = mapped_column(String(20))
    decisione: Mapped[str] = mapped_column(String(12), default="integrale")  # integrale, oscurato, escluso
    motivo: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(String(64))  # dell'originale analizzato
    lavoro: Mapped[str | None] = mapped_column(String(255))  # PDF ricavato da un Word, nell'archivio di AURA
    analisi: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))  # {pagine, dati, intere, escluse, viste}
    copia: Mapped[str | None] = mapped_column(String(255))
    copia_sha256: Mapped[str | None] = mapped_column(String(64))
    copia_il: Mapped[datetime | None] = mapped_column(DateTime)
    copia_da: Mapped[str | None] = mapped_column(String(100))


class Lettera(_Figlia, Base):
    __tablename__ = "accesso_lettere"

    tipo: Mapped[str] = mapped_column(String(24))
    titolo: Mapped[str] = mapped_column(String(255))
    testo: Mapped[str] = mapped_column(Text)
    creata_da: Mapped[str | None] = mapped_column(String(100))
    aggiornata_il: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.now, server_default=func.now(), onupdate=datetime.now)
