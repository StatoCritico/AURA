"""Tabelle dell'area contratti che NocoBase non ha, nel database di AURA
(deploy/k8s/sql/0050_aura_contratti_extra.sql). I contratti veri sono in NocoBase
(common/nocobase/modelli.py: contratti, operatori, tipi_contratto, classificazioni, ruoli): qui
li si collega per id e uuid, senza chiave esterna (altro database).

Nota: in NocoBase esiste anche una tabella `codici_appalti` creata dal servizio di documenti (D73,
con le API di NocoBase: 5 voci dal D.Lgs. 163/2006) e il campo contratti.codice_appalti_id. AURA
usa la propria tabella con i CCNN (CC01-CC06): la corrispondenza è una domanda aperta
(DOMANDE_contratti.md).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id

Importo = Numeric(14, 2)


class CodiceAppalti(Base):
    """Un'evoluzione del codice degli appalti, dal D.Lgs. 50/2016: `ccnn` progressivo (CC01,
    CC02...) assegnato al contratto quando nasce, così i modelli di atto seguono la disciplina
    vigente alla sua nascita."""

    __tablename__ = "codici_appalti"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ccnn: Mapped[str] = mapped_column(String(10), unique=True)
    denominazione: Mapped[str] = mapped_column(String(255))
    riferimento_normativo: Mapped[str | None] = mapped_column(String(500))
    urn_normattiva: Mapped[str | None] = mapped_column(String(255))
    vigenza_inizio: Mapped[date | None] = mapped_column(Date)
    vigenza_fine: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)


class ContrattoAura(Base):
    """Dati di AURA per un contratto di NocoBase: codice degli appalti (CCNN) assegnato alla
    nascita e data di nascita (avvio del procedimento) usata per sceglierlo."""

    __tablename__ = "contratti_aura"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", name="uq_contratti_aura_contratto"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[int] = mapped_column(Integer)  # contratti.id di NocoBase
    contratto_uuid: Mapped[str | None] = mapped_column(String(36))  # contratti.uuid di NocoBase
    codice_appalti_id: Mapped[int | None] = mapped_column(ForeignKey("codici_appalti.id"))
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
    oggetto: Mapped[str | None] = mapped_column(Text)
    progetto: Mapped[str | None] = mapped_column(String(255))
    cup: Mapped[str | None] = mapped_column(String(20))
    data_avvio: Mapped[date | None] = mapped_column(Date)
    data_fine: Mapped[date | None] = mapped_column(Date)
    importo: Mapped[Decimal | None] = mapped_column(Importo)
    capitolo: Mapped[str | None] = mapped_column(String(100))
    sede_id: Mapped[int | None] = mapped_column(Integer)  # sedi.id di NocoBase
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
