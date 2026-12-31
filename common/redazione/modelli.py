"""Tabelle delle relazioni guidate (deploy/k8s/sql/0248_redazione.sql)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id

ID = BigInteger().with_variant(Integer, "sqlite")

DOMANDE, RACCOLTA, SCRITTURA, PRONTA, ARCHIVIATA = "domande", "raccolta", "scrittura", "pronta", "archiviata"
STATI = {DOMANDE: "Domande da completare", RACCOLTA: "Dati da raccogliere", SCRITTURA: "Testo da scrivere", PRONTA: "Da rivedere",
         ARCHIVIATA: "Archiviata"}  # fmt: skip


def adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


class RelazioneGuidata(Base):
    """Una relazione in lavorazione. `domande`: quelle fatte; `risposte`: come arrivano; `sezioni`: dati, testo, fonti e avvisi di ogni
    sezione (motore.py); `voci`: schede lette per raccogliere i dati, che servono anche a chi apre la bozza di un altro."""

    __tablename__ = "relazioni_guidate"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(30))
    titolo: Mapped[str] = mapped_column(String(300))
    sottotitolo: Mapped[str | None] = mapped_column(String(500))
    stato: Mapped[str] = mapped_column(String(15), default=DOMANDE)
    contratto_id: Mapped[int | None] = mapped_column(ID, index=True)
    sede_id: Mapped[int | None] = mapped_column(ID, index=True)
    fase: Mapped[str | None] = mapped_column(String(2))
    riservata: Mapped[bool] = mapped_column(Boolean, default=False)
    domande: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    risposte: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    sezioni: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    mancanti: Mapped[list[str]] = mapped_column(JSON, default=list)
    ipotesi: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list)  # usate al posto delle risposte: [{domanda, valore}]
    voci: Mapped[list[str]] = mapped_column(JSON, default=list)
    versione: Mapped[int] = mapped_column(Integer, default=1)  # cresce quando si riscrive ciò che c'era già
    file: Mapped[str | None] = mapped_column(String(1024))  # ultimo file archiviato, relativo alla cartella del contratto
    atto_id: Mapped[str | None] = mapped_column(String(36))  # bozze.id
    creato_da: Mapped[str] = mapped_column(String(36))  # users.id
    autore: Mapped[str | None] = mapped_column(String(150))  # username
    created_at: Mapped[datetime] = mapped_column(DateTime, default=adesso)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)


class VersioneRelazione(Base):
    """Com'era la relazione prima di una riscrittura."""

    __tablename__ = "relazioni_versioni"
    __table_args__ = (UniqueConstraint("relazione_id", "versione", name="uq_relazioni_versioni"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    relazione_id: Mapped[str] = mapped_column(ForeignKey("relazioni_guidate.id", ondelete="CASCADE"))
    versione: Mapped[int] = mapped_column(Integer)
    motivo: Mapped[str | None] = mapped_column(String(200))
    dati: Mapped[dict[str, Any]] = mapped_column(JSON)  # titolo, sottotitolo, risposte, sezioni, mancanti
    utente: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=adesso)
