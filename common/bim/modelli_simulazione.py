"""Tabelle della simulazione 4D e 5D (migrazione 0280, progettazione/aura_bim_simulazione.md).

`bim_simulazioni` è una per contratto: la sua `versione` cresce a ogni modifica, così due persone non si sovrascrivono. Ogni attività collegata tiene id,
codice e nome del cronoprogramma: in una versione nuova gli id cambiano e l'attività si ritrova dagli altri due. Gli elementi si tengono per modello, non
per versione del modello: con una versione nuova si ritrovano dal GUID."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import INTERO, _creato, _ente, _id, adesso
from common.models import Base


class BimSimulazione(Base):
    __tablename__ = "bim_simulazioni"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", name="uq_bim_simulazioni"),)

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int] = mapped_column(INTERO)
    versione: Mapped[int] = mapped_column(Integer, default=1)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso)


class BimSimulazioneAttivita(Base):
    __tablename__ = "bim_simulazioni_attivita"

    id: Mapped[str] = _id()
    simulazione_id: Mapped[str] = mapped_column(ForeignKey("bim_simulazioni.id", ondelete="CASCADE"), index=True)
    attivita_id: Mapped[str] = mapped_column(String(36))  # esec_attivita.id, senza chiave esterna: l'attività può sparire
    codice: Mapped[str] = mapped_column(String(40))
    nome: Mapped[str] = mapped_column(String(500))
    tipo: Mapped[str] = mapped_column(String(12), default="costruzione")
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)


class BimSimulazioneElementi(Base):
    __tablename__ = "bim_simulazioni_elementi"

    id: Mapped[str] = _id()
    collegamento_id: Mapped[str] = mapped_column(ForeignKey("bim_simulazioni_attivita.id", ondelete="CASCADE"), index=True)
    modello_id: Mapped[str] = mapped_column(ForeignKey("bim_modelli.id", ondelete="CASCADE"), index=True)
    versione_id: Mapped[str | None] = mapped_column(String(36))  # bim_versioni.id dell'ultima modifica: da lì si leggono i nomi degli elementi persi
    filtri: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)  # la regola: quelli di BIM -> Esplora
    modo: Mapped[str] = mapped_column(String(10), default="tutti")
    guid: Mapped[list[str]] = mapped_column(JSON, default=list)  # scelti a mano o presi dal computo
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
