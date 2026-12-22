"""Tabelle del registro degli obblighi di pubblicazione (migrazione 0134).

- tr_obblighi: un obbligo di pubblicazione dell'ente, con la pagina dove si trovano oggi i dati (`url`), quella del
  portale di pubblicazione se è diversa (`url_portale`) e l'esito dell'ultimo controllo di ciascuna;
- tr_pubblicati: le righe delle tabelle dei contratti lette dal sito (CIG, data, oggetto, link);
- tr_esclusioni: contratti di AURA che non vanno pubblicati, con il motivo (non tornano fra i mancanti).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base

FREQUENZE = ("tempestivo", "trimestrale", "semestrale", "annuale")
# tabelle dei contratti che entrano nel confronto dei CIG
TABELLE_CONTRATTI = ("affidamenti", "lavori", "servizi_forniture", "somma_urgenza")


class Obbligo(Base):
    __tablename__ = "tr_obblighi"
    __table_args__ = (UniqueConstraint("ente_id", "codice", name="uq_tr_obblighi_codice"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    codice: Mapped[str] = mapped_column(String(40))
    titolo: Mapped[str] = mapped_column(String(200))
    norma: Mapped[str | None] = mapped_column(String(255))
    frequenza: Mapped[str] = mapped_column(String(12), default="tempestivo")
    responsabile: Mapped[str | None] = mapped_column(String(150))
    responsabile_email: Mapped[str | None] = mapped_column(String(255))
    url: Mapped[str | None] = mapped_column(String(1000))  # pagina dove si leggono i dati
    url_portale: Mapped[str | None] = mapped_column(String(1000))  # portale di pubblicazione, se è un altro sito
    filtro: Mapped[str | None] = mapped_column(String(200))  # contano solo le righe con queste parole («a|b» = a o b)
    tabella: Mapped[str | None] = mapped_column(String(20))  # TABELLE_CONTRATTI: entra nel confronto dei CIG
    ultima_manuale: Mapped[date | None] = mapped_column(Date)  # ultima pubblicazione scritta a mano
    note: Mapped[str | None] = mapped_column(Text)
    attivo: Mapped[bool] = mapped_column(Boolean, default=True)
    ordine: Mapped[int] = mapped_column(Integer, default=100)
    controllo: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # {esito, elementi, ultima, messaggio, titolo_ultima}
    controllo_portale: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    controllato_il: Mapped[datetime | None] = mapped_column(DateTime)
    richiesto_il: Mapped[datetime | None] = mapped_column(DateTime)  # «Controlla ora»: lo legge il worker
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)


class Pubblicato(Base):
    __tablename__ = "tr_pubblicati"
    __table_args__ = (UniqueConstraint("obbligo_id", "riga", name="uq_tr_pubblicati_riga"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    obbligo_id: Mapped[int] = mapped_column(ForeignKey("tr_obblighi.id", ondelete="CASCADE"))
    riga: Mapped[str] = mapped_column(String(80))  # identificativo della riga nella tabella del sito
    cig: Mapped[str | None] = mapped_column(String(40))  # come scritto sul sito (anche sbagliato)
    data: Mapped[date | None] = mapped_column(Date)
    tipo: Mapped[str | None] = mapped_column(String(255))
    oggetto: Mapped[str | None] = mapped_column(Text)
    link_bdncp: Mapped[str | None] = mapped_column(String(1000))
    link_documento: Mapped[str | None] = mapped_column(String(1000))
    link_dettaglio: Mapped[str | None] = mapped_column(String(1000))


class Esclusione(Base):
    __tablename__ = "tr_esclusioni"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", name="uq_tr_esclusioni"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[int] = mapped_column(BigInteger)  # contratti.id: senza chiave esterna (può stare in un altro database)
    motivo: Mapped[str] = mapped_column(String(255))
    utente: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())
