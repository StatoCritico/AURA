"""Tabelle della gestione informativa (deploy/k8s/sql/0248_bim_informativa.sql, progettazione/aura_bim_informativa.md).

contratto_id e modello_id sono senza chiave esterna, come nelle altre tabelle del BIM. `revisione` cresce a ogni salvataggio: chi parte
da una revisione vecchia riceve 409."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import INTERO, _creato, _ente, _id, adesso
from common.models import Base

ENTE = "ente"  # `ambito` degli adempimenti che valgono per tutta la stazione appaltante; per gli altri l'id della riga di bim_informative


class _Tracciata:
    revisione: Mapped[int] = mapped_column(Integer, default=1)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class BimInformativa(_Tracciata, Base):
    """La gestione informativa di un contratto o di un intervento senza contratto."""

    __tablename__ = "bim_informative"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int | None] = mapped_column(INTERO)
    oggetto: Mapped[str] = mapped_column(String(500))
    cup: Mapped[str | None] = mapped_column(String(15))
    # i dati della regola sull'obbligo; None: non si sa
    tipo_intervento: Mapped[str | None] = mapped_column(String(20))
    importo_lavori: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    data_avvio: Mapped[date | None] = mapped_column(Date)
    bene_culturale: Mapped[bool | None] = mapped_column(Boolean)
    gia_digitale: Mapped[bool | None] = mapped_column(Boolean)
    docfap_2024: Mapped[bool | None] = mapped_column(Boolean)
    volontaria: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str | None] = mapped_column(Text)


class BimAdempimento(Base):
    __tablename__ = "bim_inf_adempimenti"
    __table_args__ = (UniqueConstraint("ente_id", "ambito", "codice", name="uq_bim_inf_adempimenti"),)

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    ambito: Mapped[str] = mapped_column(String(36))
    codice: Mapped[str] = mapped_column(String(30))
    stato: Mapped[str] = mapped_column(String(15))
    data: Mapped[date | None] = mapped_column(Date)
    estremi: Mapped[str | None] = mapped_column(String(255))  # l'atto
    persona: Mapped[str | None] = mapped_column(String(500))
    nota: Mapped[str | None] = mapped_column(Text)
    documento_id: Mapped[str | None] = mapped_column(String(36))
    revisione: Mapped[int] = mapped_column(Integer, default=1)
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class BimCapitolato(_Tracciata, Base):
    __tablename__ = "bim_inf_capitolati"
    __table_args__ = (UniqueConstraint("informativa_id", "numero", name="uq_bim_inf_capitolati"),)

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    informativa_id: Mapped[str] = mapped_column(ForeignKey("bim_informative.id", ondelete="CASCADE"))
    numero: Mapped[int] = mapped_column(Integer)
    titolo: Mapped[str] = mapped_column(String(255))
    stato: Mapped[str] = mapped_column(String(15))
    sezioni: Mapped[list[Any]] = mapped_column(JSON)
    livelli: Mapped[list[Any]] = mapped_column(JSON)
    ids: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    nota: Mapped[str | None] = mapped_column(Text)
    approvato_da: Mapped[str | None] = mapped_column(String(255))
    approvato_il: Mapped[datetime | None] = mapped_column(DateTime)


class BimOfferta(_Tracciata, Base):
    __tablename__ = "bim_inf_offerte"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    informativa_id: Mapped[str] = mapped_column(ForeignKey("bim_informative.id", ondelete="CASCADE"))
    concorrente: Mapped[str] = mapped_column(String(255))
    risposte: Mapped[dict[str, Any]] = mapped_column(JSON)  # codice della sezione del capitolato -> testo
    affidatario: Mapped[bool] = mapped_column(Boolean, default=False)
    documento_id: Mapped[str | None] = mapped_column(String(36))


class BimOffertaNota(Base):
    """La nota di un commissario su una risposta: la cambia solo chi l'ha scritta."""

    __tablename__ = "bim_inf_offerte_note"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    offerta_id: Mapped[str] = mapped_column(ForeignKey("bim_inf_offerte.id", ondelete="CASCADE"))
    sezione: Mapped[str] = mapped_column(String(40))
    commissario: Mapped[str] = mapped_column(String(255))
    testo: Mapped[str] = mapped_column(Text)
    utente: Mapped[str] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class BimPiano(_Tracciata, Base):
    """Una versione del piano di gestione informativa. L'approvazione sta in bim_approvazioni (tipo «piano», common/bim/flussi.py)."""

    __tablename__ = "bim_inf_piani"
    __table_args__ = (UniqueConstraint("informativa_id", "numero", name="uq_bim_inf_piani"),)

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    informativa_id: Mapped[str] = mapped_column(ForeignKey("bim_informative.id", ondelete="CASCADE"))
    numero: Mapped[int] = mapped_column(Integer)
    data: Mapped[date | None] = mapped_column(Date)  # quando l'ha presentato l'affidatario
    nota: Mapped[str | None] = mapped_column(Text)
    differenze: Mapped[dict[str, Any]] = mapped_column(JSON)  # codice della sezione -> {capitolato, offerta, nota}
    documento_id: Mapped[str | None] = mapped_column(String(36))


class BimConsegna(_Tracciata, Base):
    """Una consegna di modelli prevista dal piano."""

    __tablename__ = "bim_inf_consegne"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    informativa_id: Mapped[str] = mapped_column(ForeignKey("bim_informative.id", ondelete="CASCADE"))
    titolo: Mapped[str] = mapped_column(String(255))
    scadenza: Mapped[date] = mapped_column(Date)
    modello_id: Mapped[str | None] = mapped_column(String(36))
    versione_id: Mapped[str | None] = mapped_column(String(36))  # la versione scelta a mano; senza, la trova AURA
    nota: Mapped[str | None] = mapped_column(Text)


class BimInformativaDocumento(Base):
    """Un file caricato in AURA (nella cartella «bim» dell'ente): atto, nomina, offerta, piano, IDS allegato al capitolato."""

    __tablename__ = "bim_inf_documenti"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    informativa_id: Mapped[str | None] = mapped_column(ForeignKey("bim_informative.id", ondelete="CASCADE"))
    di: Mapped[str] = mapped_column(String(15))  # adempimento, offerta, piano, ids
    nome: Mapped[str] = mapped_column(String(255))
    tipo: Mapped[str] = mapped_column(String(100))
    dimensione: Mapped[int] = mapped_column(INTERO)
    sha256: Mapped[str] = mapped_column(String(64))
    percorso: Mapped[str] = mapped_column(String(400))
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
