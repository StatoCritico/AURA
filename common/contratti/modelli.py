"""Tabelle dell'area contratti che NocoBase non ha, nel database di AURA
(deploy/k8s/sql/0050_aura_contratti_extra.sql). I contratti veri sono in NocoBase
(common/nocobase/modelli.py: contratti, operatori, tipi_contratto, classificazioni, ruoli): qui
li si collega per id e uuid, senza chiave esterna (altro database).

I codici degli appalti sono UNA sola tabella, `codici_appalti` di NocoBase (decisione dell'utente
del 29/11/2026; modello in common/nocobase/modelli.py, importato qui per compatibilità), e il
codice assegnato al contratto è contratti.codice_appalti_id di NocoBase: AURA non ne tiene copie.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id
from common.nocobase.modelli import CodiceAppalti  # noqa: F401  (compatibilità: tabella di NocoBase)

Importo = Numeric(14, 2)


class ContrattoAura(Base):
    """Dati di AURA per un contratto di NocoBase: data di nascita (avvio del procedimento) usata per
    scegliere il codice degli appalti, che si scrive in contratti.codice_appalti_id di NocoBase."""

    __tablename__ = "contratti_aura"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", name="uq_contratti_aura_contratto"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[int] = mapped_column(Integer)  # contratti.id di NocoBase
    contratto_uuid: Mapped[str | None] = mapped_column(String(36))  # contratti.uuid di NocoBase
    data_nascita: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class OrdineLavoro(Base):
    """Ordine di lavoro (OdL) dentro un affidamento o un contratto applicativo di NocoBase:
    incarico distinto per progetto e avvio, ma l'oggetto contrattuale resta il contratto (ruoli e
    contabilità sono del contratto; l'OdL porta il capitolo contabile). Gli interventi di Bitrix24
    (tabella interventi di NocoBase) hanno solo il numero dell'OdL come testo."""

    __tablename__ = "ordini_lavoro"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", "numero", name="uq_odl_contratto_numero"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[int] = mapped_column(Integer)  # contratti.id di NocoBase
    contratto_uuid: Mapped[str | None] = mapped_column(String(36))
    numero: Mapped[int] = mapped_column(Integer)
    # 0064: emesso, in corso, sospeso, concluso, annullato (gli annullati non contano nell'ordinato)
    stato: Mapped[str] = mapped_column(String(20), default="emesso", server_default="emesso")
    oggetto: Mapped[str | None] = mapped_column(Text)
    progetto: Mapped[str | None] = mapped_column(String(255))
    cup: Mapped[str | None] = mapped_column(String(20))
    data_emissione: Mapped[date | None] = mapped_column(Date)
    data_avvio: Mapped[date | None] = mapped_column(Date)
    data_fine: Mapped[date | None] = mapped_column(Date)
    importo: Mapped[Decimal | None] = mapped_column(Importo)
    capitolo: Mapped[str | None] = mapped_column(String(100))
    sede_id: Mapped[int | None] = mapped_column(Integer)  # sedi.id di NocoBase
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
