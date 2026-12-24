"""Affitti – impostazioni dell'ente (tabella `affitti_impostazioni`, nel database di AURA come strutture e server MCP):
intestazione dei documenti e stato dell'aggiornamento automatico dell'indice FOI."""

from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, Struttura


class AffittiImpostazioni(Base):
    __tablename__ = "affitti_impostazioni"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    struttura_id: Mapped[str | None] = mapped_column(ForeignKey("strutture.id", ondelete="SET NULL"))  # vuoto = predefinita
    foi_richiesto: Mapped[datetime | None] = mapped_column(DateTime)  # «Aggiorna da ISTAT», lo esegue il worker
    foi_ultimo: Mapped[datetime | None] = mapped_column(DateTime)  # ultimo tentativo
    foi_esito: Mapped[str | None] = mapped_column(String(12))  # OK, ERRORE, IN_CORSO
    foi_messaggio: Mapped[str | None] = mapped_column(Text)


async def impostazioni(db: AsyncSession, ente_id: str, crea: bool = False) -> AffittiImpostazioni | None:
    i = await db.get(AffittiImpostazioni, ente_id)
    if i is None and crea:
        i = AffittiImpostazioni(ente_id=ente_id)
        db.add(i)
        await db.flush()
    return i


def predefinita(strutture: list[Struttura]) -> Struttura | None:
    """La struttura amministrativa del patrimonio: l'unica attiva con «amministrativ…» e «patrimonio» nel nome."""
    trovate = [s for s in strutture if s.attiva and re.search(r"amministrativ", s.descrizione, re.I) and re.search(r"patrimoni", s.descrizione, re.I)]
    return trovate[0] if len(trovate) == 1 else None


async def intestazione(db: AsyncSession, ente_id: str) -> Struttura | None:
    """La struttura che intesta i documenti degli affitti: quella scelta, altrimenti la [predefinita]."""
    i = await impostazioni(db, ente_id)
    if i is not None and i.struttura_id and (s := await db.get(Struttura, i.struttura_id)) is not None:
        return s
    return predefinita(list((await db.scalars(select(Struttura).where(Struttura.ente_id == ente_id, Struttura.attiva.is_(True)))).all()))
