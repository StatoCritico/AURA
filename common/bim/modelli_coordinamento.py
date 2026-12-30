"""Tabelle del coordinamento (deploy/k8s/sql/0214_bim_coordinamento.sql): gruppi di elementi, matrici, controlli fatti con
una matrice, ricontrolli delle interferenze."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import INTERO, _creato, _ente, _id, adesso
from common.models import Base

# tipo delle righe di bim_verifiche che riprovano poche interferenze: non compaiono fra le verifiche
RICONTROLLO = "ricontrollo"


class _Salvato:
    titolo: Mapped[str] = mapped_column(String(255))
    dati: Mapped[dict[str, Any]] = mapped_column(JSON)
    condivisa: Mapped[bool] = mapped_column(Boolean, default=False)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class BimGruppo(_Salvato, Base):
    """dati = {modelli:[id del modello, non della versione], filtri:[{campo, op, valore}], modo:"tutti|uno"}"""

    __tablename__ = "bim_gruppi"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    sede_id: Mapped[int | None] = mapped_column(INTERO)


class BimMatrice(_Salvato, Base):
    """dati = {tipo, tolleranza_mm, distanza_mm, coppie:[{id, a, b, tipo?, tolleranza_mm?, distanza_mm?}]}; a e b: bim_gruppi"""

    __tablename__ = "bim_matrici"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    sede_id: Mapped[int | None] = mapped_column(INTERO)


class BimMatriceProva(Base):
    """Una verifica fatta per una coppia di una matrice."""

    __tablename__ = "bim_matrici_prove"

    verifica_id: Mapped[str] = mapped_column(ForeignKey("bim_verifiche.id", ondelete="CASCADE"), primary_key=True)
    matrice_id: Mapped[str] = mapped_column(ForeignKey("bim_matrici.id", ondelete="CASCADE"))
    coppia: Mapped[str] = mapped_column(String(36))
    origine: Mapped[str] = mapped_column(String(20), default="utente")
    creato_il: Mapped[datetime] = _creato()


class BimRicontrollo(Base):
    """La verifica di tipo «ricontrollo» fatta per una segnalazione o per gli esiti di una verifica."""

    __tablename__ = "bim_ricontrolli"

    verifica_id: Mapped[str] = mapped_column(ForeignKey("bim_verifiche.id", ondelete="CASCADE"), primary_key=True)
    segnalazione_id: Mapped[str | None] = mapped_column(ForeignKey("bim_segnalazioni.id", ondelete="CASCADE"))
    da_verifica_id: Mapped[str | None] = mapped_column(String(36))
    creato_il: Mapped[datetime] = _creato()
