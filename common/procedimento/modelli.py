"""Tabelle del procedimento (deploy/k8s/sql/0153_procedimento.sql): solo ciò che l'utente scrive a mano. Lo stato
delle fasi e la sequenza delle attività si calcolano ogni volta da cartelle, documenti, atti e corrispondenza."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base

ID = BigInteger().with_variant(Integer, "sqlite")

TIPI_VOCE = {"variante": "Variante", "modifica": "Modifica contrattuale", "opzione": "Opzione attivata", "sal": "Stato di avanzamento (importo progressivo)",
             "pagamento": "Certificato di pagamento o fattura", "anticipazione": "Anticipazione", "revisione_prezzi": "Revisione prezzi", "penale": "Penale", "altro": "Altra spesa"}  # fmt: skip


def adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


class ProcedimentoFase(Base):
    """Scelte dell'utente su una fase di un contratto; una riga solo dove c'è una scelta."""

    __tablename__ = "procedimento_fasi"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", "fase", name="uq_procedimento_fasi"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[str] = mapped_column(String(36))
    fase: Mapped[str] = mapped_column(String(2))
    necessaria: Mapped[bool | None] = mapped_column(Boolean)  # NULL = vale la regola
    completata: Mapped[bool | None] = mapped_column(Boolean)  # NULL = si guarda se ci sono documenti
    motivo: Mapped[str | None] = mapped_column(String(1000))
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class ProcedimentoDati(Base):
    """Date e scelte per il certificato finale."""

    __tablename__ = "procedimento_dati"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", name="uq_procedimento_dati"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[str] = mapped_column(String(36))
    data_consegna: Mapped[date | None] = mapped_column(Date)
    data_ultimazione: Mapped[date | None] = mapped_column(Date)
    giorni_sospensione: Mapped[int | None] = mapped_column(SmallInteger)
    giorni_proroga: Mapped[int | None] = mapped_column(SmallInteger)
    tipo_certificato: Mapped[str | None] = mapped_column(String(20))  # scelta dell'ente: cre, collaudo, verifica_conformita
    esclusioni: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # casi che escludono il CRE sopra 1 milione
    importo_finale: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))  # dal conto finale
    data_certificato: Mapped[date | None] = mapped_column(Date)
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class ProcedimentoVoce(Base):
    """Voce economica scritta a mano (importi al netto dell'IVA): varianti, SAL e pagamenti che non sono atti di AURA."""

    __tablename__ = "procedimento_voci"

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[str] = mapped_column(String(36))
    tipo: Mapped[str] = mapped_column(String(20))
    data: Mapped[date | None] = mapped_column(Date)
    numero: Mapped[str | None] = mapped_column(String(40))
    descrizione: Mapped[str | None] = mapped_column(String(300))
    importo: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=adesso)
