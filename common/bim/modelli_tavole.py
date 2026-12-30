"""Tabelle delle serie di tavole (deploy/k8s/sql/0218_bim_tavole.sql, common/bim/tavole.py)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, event, func
from sqlalchemy.dialects.mysql import DATETIME as DATETIME_MYSQL
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import INTERO, _creato, _ente, _id, adesso
from common.models import Base, TestoLungo

DA_FARE, FATTA, IN_ERRORE = "da_fare", "fatta", "errore"
APERTA, IN_CORSO, PRONTA, ERRORE, EMESSA, ANNULLATA = "aperta", "in_corso", "pronta", "errore", "emessa", "annullata"
IN_LAVORAZIONE = "in_lavorazione"
STATI_SERIE = {IN_LAVORAZIONE: "In lavorazione", "condivisa": "Condivisa", "in_verifica": "In verifica", "approvata": "Approvata",
               "respinta": "Respinta", "superata": "Superata"}  # fmt: skip

# con i microsecondi: due modifiche nello stesso secondo si devono distinguere
PRECISO = DateTime().with_variant(DATETIME_MYSQL(fsp=6), "mysql").with_variant(DATETIME_MYSQL(fsp=6), "mariadb")


def istante() -> datetime:
    return datetime.now()


class BimCartiglio(Base):
    __tablename__ = "bim_cartigli"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    nome: Mapped[str] = mapped_column(String(255))
    dati: Mapped[dict[str, Any]] = mapped_column(JSON)
    predefinito: Mapped[bool] = mapped_column(Boolean, default=False)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    aggiornato_il: Mapped[datetime] = mapped_column(PRECISO, default=istante)


class BimSerie(Base):
    __tablename__ = "bim_tavole_serie"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    sede_id: Mapped[int] = mapped_column(INTERO)
    contratto_id: Mapped[int | None] = mapped_column(INTERO)
    codice: Mapped[str | None] = mapped_column(String(40))
    titolo: Mapped[str] = mapped_column(String(255))
    disciplina: Mapped[str] = mapped_column(String(20), default="altro")
    cartiglio_id: Mapped[str | None] = mapped_column(String(36))
    indici: Mapped[str] = mapped_column(String(10), default="numeri")
    campi: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    note: Mapped[str | None] = mapped_column(Text)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso, server_default=func.now())


class BimTavola(Base):
    __tablename__ = "bim_tavole"
    __table_args__ = (UniqueConstraint("serie_id", "numero_vivo", name="uq_bim_tavole_numero"),)

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    serie_id: Mapped[str] = mapped_column(ForeignKey("bim_tavole_serie.id", ondelete="CASCADE"))
    numero: Mapped[str] = mapped_column(String(40))
    numero_vivo: Mapped[str | None] = mapped_column(String(40))
    titolo: Mapped[str] = mapped_column(String(255))
    ordine: Mapped[int] = mapped_column(Integer)
    formato: Mapped[str] = mapped_column(String(40), default="")
    scale: Mapped[str] = mapped_column(String(120), default="")
    foglio: Mapped[dict[str, Any]] = mapped_column(JSON, deferred=True)  # anche qualche MB con le immagini: non negli elenchi
    miniatura: Mapped[str | None] = mapped_column(TestoLungo, deferred=True)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime] = mapped_column(PRECISO, default=istante)


class BimTavolaRevisione(Base):
    __tablename__ = "bim_tavole_revisioni"
    __table_args__ = (UniqueConstraint("tavola_id", "indice", name="uq_bim_tavole_revisioni"),)

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    tavola_id: Mapped[str] = mapped_column(ForeignKey("bim_tavole.id", ondelete="CASCADE"))
    indice: Mapped[str] = mapped_column(String(10))
    ordine: Mapped[int] = mapped_column(Integer)
    descrizione: Mapped[str] = mapped_column(String(500))
    data: Mapped[date] = mapped_column(Date)
    autore: Mapped[str] = mapped_column(String(255))
    numero: Mapped[str] = mapped_column(String(40))
    titolo: Mapped[str] = mapped_column(String(255))
    formato: Mapped[str] = mapped_column(String(40), default="")
    scale: Mapped[str] = mapped_column(String(120), default="")
    stato_serie: Mapped[str] = mapped_column(String(20), default=IN_LAVORAZIONE)
    foglio: Mapped[dict[str, Any]] = mapped_column(JSON, deferred=True)
    contorno: Mapped[dict[str, Any]] = mapped_column(JSON, deferred=True)
    percorso: Mapped[str] = mapped_column(String(400))
    dimensione: Mapped[int] = mapped_column(INTERO)
    sha256: Mapped[str] = mapped_column(String(64))
    stampa_id: Mapped[str | None] = mapped_column(String(36))
    emessa_da: Mapped[str | None] = mapped_column(String(255))
    emessa_il: Mapped[datetime] = _creato()


@event.listens_for(BimTavolaRevisione, "before_update")
@event.listens_for(BimTavolaRevisione, "before_delete")
def _immutabile(_mapper, _connessione, _riga) -> None:
    raise RuntimeError("Le revisioni emesse non si modificano e non si eliminano")


class BimStampa(Base):
    __tablename__ = "bim_stampe"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    scopo: Mapped[str] = mapped_column(String(20), default="stampa")
    sorgente: Mapped[str] = mapped_column(String(20), default="attuale")
    opzioni: Mapped[dict[str, Any]] = mapped_column(JSON)
    stato: Mapped[str] = mapped_column(String(20), default=APERTA)
    totale: Mapped[int] = mapped_column(Integer, default=0)
    riuscite: Mapped[int] = mapped_column(Integer, default=0)
    file: Mapped[list[Any] | None] = mapped_column(JSON)
    errore: Mapped[str | None] = mapped_column(Text)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    battito_il: Mapped[datetime | None] = mapped_column(DateTime)
    finita_il: Mapped[datetime | None] = mapped_column(DateTime)
    file_tolti_il: Mapped[datetime | None] = mapped_column(DateTime)


class BimStampaTavola(Base):
    __tablename__ = "bim_stampe_tavole"

    stampa_id: Mapped[str] = mapped_column(ForeignKey("bim_stampe.id", ondelete="CASCADE"), primary_key=True)
    tavola_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    posizione: Mapped[int] = mapped_column(Integer)
    numero: Mapped[str] = mapped_column(String(40))
    titolo: Mapped[str] = mapped_column(String(255))
    indice: Mapped[str | None] = mapped_column(String(10))
    revisione_id: Mapped[str | None] = mapped_column(String(36))
    stato: Mapped[str] = mapped_column(String(20), default=DA_FARE)
    errore: Mapped[str | None] = mapped_column(Text)
    dimensione: Mapped[int | None] = mapped_column(INTERO)
    sha256: Mapped[str | None] = mapped_column(String(64))
    foglio_del: Mapped[datetime | None] = mapped_column(PRECISO)
