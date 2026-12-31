"""Tabelle dello scadenzario unico (deploy/k8s/sql/0244_scadenzario.sql): solo ciò che aggiungono le persone. Le scadenze dei moduli si leggono
ogni volta dai moduli e si chiudono da sole quando il dato cambia."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id

LIBERE = "libere"  # fonte delle scadenze scritte a mano
PESI = ("normale", "alto")


def adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


def _persona() -> Mapped[str | None]:
    return mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Seguito(Base):
    """Responsabile, sostituto e rinvio di una scadenza (fonte + chiave)."""

    __tablename__ = "scadenzario_seguiti"
    __table_args__ = (UniqueConstraint("ente_id", "fonte", "chiave", name="uq_scadenzario_seguiti"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    fonte: Mapped[str] = mapped_column(String(40))
    chiave: Mapped[str] = mapped_column(String(190))
    responsabile_id: Mapped[str | None] = _persona()
    sostituto_id: Mapped[str | None] = _persona()
    rinviata_al: Mapped[date | None] = mapped_column(Date)
    rinvio_motivo: Mapped[str | None] = mapped_column(String(1000))
    rinvio_data: Mapped[date | None] = mapped_column(Date)  # la data di allora: se nel modulo cambia, il rinvio non vale più
    rinvio_da: Mapped[str | None] = mapped_column(String(100))
    rinvio_il: Mapped[datetime | None] = mapped_column(DateTime)
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class Libera(Base):
    """Scadenza scritta a mano. Senza [voce] la vedono solo autore, responsabile e sostituto (e l'amministratore)."""

    __tablename__ = "scadenzario_libere"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    data: Mapped[date] = mapped_column(Date)
    titolo: Mapped[str] = mapped_column(String(200))
    oggetto: Mapped[str | None] = mapped_column(String(255))
    dettaglio: Mapped[str | None] = mapped_column(String(2000))
    voce: Mapped[str | None] = mapped_column(String(60))
    peso: Mapped[str] = mapped_column(String(10), default="normale")
    chiusa_il: Mapped[datetime | None] = mapped_column(DateTime)
    chiusa_da: Mapped[str | None] = mapped_column(String(100))
    chiusura_nota: Mapped[str | None] = mapped_column(String(1000))
    creata_da_id: Mapped[str | None] = _persona()
    creata_il: Mapped[datetime] = mapped_column(DateTime, default=adesso)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class Impostazioni(Base):
    __tablename__ = "scadenzario_impostazioni"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    email_unica: Mapped[bool] = mapped_column(Boolean, default=False)
    solleciti: Mapped[bool] = mapped_column(Boolean, default=False)
    aggiornato_da: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


async def email_unica(sessione, ente_id: str) -> bool:
    """L'e-mail unica del lunedì sostituisce quelle dei moduli? Prima della migrazione 0244: no, restano quelle di sempre."""
    from sqlalchemy.exc import DBAPIError

    try:
        async with sessione.begin_nested():
            i = await sessione.get(Impostazioni, ente_id)
    except DBAPIError:
        return False
    return bool(i and i.email_unica)
