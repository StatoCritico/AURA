"""Scadenze dei documenti dell'esecuzione per il calendario: certificati dei materiali e documenti delle imprese. Solo lettura."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Any

from sqlalchemy import select

from common.contabilita.contratti_dati import blocchi
from common.esecuzione import documentazione as DOC
from common.esecuzione import materiali as M
from common.esecuzione import sicurezza as S
from common.esecuzione.modelli_materiali import Documento, Materiale


async def scadenze(db: Any, ente_id: str, contratti: Iterable[int | str], *, oggi: date | None = None) -> list[dict[str, Any]]:
    """[{contratto_id: int, data: date, tipo, titolo, dettaglio, scaduta: bool, scheda, documento_id}] in ordine di data.

    [contratti]: id dei contratti che l'utente può vedere (il controllo è di chi chiama). Fuori: materiali rifiutati o già posati, imprese che
    hanno finito, DURC sostituiti da uno più recente. `scheda` è la sottoscheda di Procedimento → Esecuzione da aprire."""
    oggi = oggi or date.today()
    out: list[dict[str, Any]] = []
    for ids in blocchi(int(c) for c in contratti):
        out += await _materiali(db, ente_id, ids, oggi) + await _imprese(db, ente_id, ids, oggi)
    return sorted(out, key=lambda r: (r["data"], r["contratto_id"], r["titolo"]))


async def _documenti(db: Any, ente_id: str, ids: list[int], ambito: str) -> dict[str, list[Documento]]:
    q = select(Documento).where(Documento.ente_id == ente_id, Documento.contratto_id.in_(ids), Documento.ambito == ambito, Documento.eliminato_il.is_(None))
    out: dict[str, list[Documento]] = {}
    for d in await db.scalars(q):
        out.setdefault(d.oggetto_id, []).append(d)
    return out


def _riga(d: Documento, tipo: str, titolo: str, dettaglio: str | None, scheda: str, oggi: date) -> dict[str, Any]:
    return {"contratto_id": d.contratto_id, "data": d.scadenza, "tipo": tipo, "titolo": titolo, "dettaglio": dettaglio, "scaduta": d.scadenza < oggi,
            "scheda": scheda, "documento_id": d.id}  # fmt: skip


async def _materiali(db: Any, ente_id: str, ids: list[int], oggi: date) -> list[dict[str, Any]]:
    documenti = await _documenti(db, ente_id, ids, "materiale")
    q = select(Materiale).where(Materiale.ente_id == ente_id, Materiale.contratto_id.in_(ids), Materiale.eliminato_il.is_(None), Materiale.esito != M.RIFIUTATO)
    return [_riga(d, "certificato_materiale", f"{M.DOCUMENTI.get(d.tipo, 'Documento')}: {m.nome}", d.nome, "Materiali e CAM", oggi)
            for m in await db.scalars(q) if m.posa_il is None or m.posa_il > oggi for d in documenti.get(m.id, []) if d.scadenza]  # fmt: skip


async def _imprese(db: Any, ente_id: str, ids: list[int], oggi: date) -> list[dict[str, Any]]:
    from common.dati_ente import scrittura
    from common.dati_ente.modelli import Operatore
    from common.esecuzione.modelli_sicurezza import Impresa

    q = select(Impresa).where(Impresa.ente_id == ente_id, Impresa.contratto_id.in_(ids), Impresa.eliminato_il.is_(None))
    imprese = [i for i in await db.scalars(q) if S.presente(i, oggi)]
    if not imprese:
        return []
    documenti = await _documenti(db, ente_id, ids, "impresa")
    nomi: dict[int, str] = {}
    for blocco in blocchi(i.operatore_id for i in imprese):
        nomi |= {o.id: o.denominazione for o in await db.scalars((await scrittura.seleziona(db, Operatore, anche_chiusi=True)).where(Operatore.id.in_(blocco)))}
    out = []
    for i in imprese:
        per_tipo: dict[str, list[Documento]] = {}
        for d in documenti.get(i.id, []):
            per_tipo.setdefault(d.tipo, []).append(d)
        for tipo, suoi in per_tipo.items():
            d = DOC.migliore(suoi, oggi)
            if d.scadenza:
                out.append(_riga(d, "durc" if tipo == "durc" else "documento_impresa", f"{S.DOCUMENTI_IMPRESA.get(tipo, 'Documento')}: {nomi.get(i.operatore_id, 'impresa')}",
                                 S.RUOLI.get(i.ruolo), "Sicurezza di cantiere", oggi))  # fmt: skip
    return out
