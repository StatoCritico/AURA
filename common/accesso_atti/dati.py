"""Accesso agli atti – letture dai dati dell'ente: contratto della richiesta e imprese da proporre come controinteressati."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import select

from common.dati_ente import scrittura
from common.dati_ente.modelli import Contratto, Operatore
from common.subappalti.analisi import dato as _dato
from common.subappalti.analisi import vecchio_codice


async def contratti(dbd, ids: Iterable[int]) -> dict[int, Any]:
    if dbd is None or not (ids := set(ids)):
        return {}
    q = await scrittura.seleziona(dbd, Contratto, anche_chiusi=True)
    return {c.id: c for c in (await dbd.scalars(q.where(Contratto.id.in_(ids)))).all()}


async def imprese(dbd, contratto: Any) -> list[dict[str, str | None]]:
    """Affidatario, consorziata esecutrice e subappaltatori del contratto. Gli altri concorrenti della gara non sono in AURA."""
    from common.subappalti import norme as S
    from common.subappalti.modelli import Subappalto

    uscita, visti = [], set()

    def aggiungi(nome: str | None, contatti: str | None, perche: str) -> None:
        if nome and nome.strip().lower() not in visti:
            visti.add(nome.strip().lower())
            uscita.append({"nome": nome.strip(), "contatti": contatti, "perche": perche})

    for id_, perche in ((contratto.operatore_id, "affidatario"), (_dato(contratto, "esecutrice_id"), "consorziata esecutrice")):
        if id_ and (o := (await dbd.execute(select(Operatore.denominazione, Operatore.pec).where(Operatore.id == id_))).first()):
            aggiungi(o.denominazione, o.pec, perche)
    q = select(Subappalto.impresa).where(Subappalto.valido_al.is_(None), Subappalto.contratto_id == contratto.id, Subappalto.stato.in_(S.VALIDI))
    for nome in (await dbd.scalars(q.order_by(Subappalto.id))).all():
        pec = (await dbd.scalars(select(Operatore.pec).where(Operatore.denominazione == nome).limit(1))).first()
        aggiungi(nome, pec, "subappaltatore")
    return uscita


__all__ = ["contratti", "imprese", "vecchio_codice"]
