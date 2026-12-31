"""Scadenze per lo scadenzario unico (common/scadenzario/base.py)."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from common.dati_ente.modelli import Contratto
from common.garanzie import modelli as M
from common.scadenzario.base import Scadenza

_ALTE = (M.DEFINITIVA, M.ANTICIPAZIONE, M.RATA_SALDO, M.CAR, M.BUON_ADEMPIMENTO, M.RISOLUZIONE)


async def scadenze(sessione, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    """Le garanzie attive che scadono entro [entro] giorni o già scadute e non svincolate."""
    G = M.Garanzia
    q = (select(G.id, G.tipo, G.garante, G.numero, G.scadenza, G.contratto_id, Contratto.codice, Contratto.titolo, Contratto.rup_email)
         .join(Contratto, Contratto.id == G.contratto_id)
         .where(G.stato == M.ATTIVA, G.scadenza <= date.today() + timedelta(days=entro), (G.valido_al.is_(None)) | (G.valido_al > date.today()))
         .order_by(G.scadenza, G.id))  # fmt: skip
    return [Scadenza("garanzie", f"garanzia:{r.id}:scadenza", r.scadenza, f"Scade la garanzia: {r.tipo.lower()}", "contratti.garanzie",
                     f"{r.codice or 'senza codice'} – {r.titolo or ''}"[:120].strip(" –"), ", ".join(x for x in (r.garante, f"n. {r.numero}" if r.numero else None) if x),
                     ("Garanzie e polizze",), r.id, r.contratto_id, responsabile=r.rup_email, peso="alto" if r.tipo in _ALTE else "normale")
            for r in (await dbd.execute(q)).all()]  # fmt: skip


