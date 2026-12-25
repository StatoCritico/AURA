"""Energia – letture comuni fra le aree: impianti e contatori sono tabelle di altre aree (produzione.py, forniture.py).

Si cercano per nome nel registro, così un'area non importa l'altra; se la tabella non c'è il risultato è vuoto.
Per lo stesso motivo le colonne `impianto_id` e `contatore_id` di queste aree dichiarano il riferimento solo per la
griglia (`info`): la chiave esterna vera è nelle migrazioni.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import mapped_column

from common.energia import registro as R
from common.dati_ente.modelli import ID, Sede, _i


def rif(tabella: str, etichetta: str, nullable: bool = True, **altro: Any) -> Any:
    """Colonna di riferimento a una tabella di un'altra area di Energia."""
    return mapped_column(ID, nullable=nullable, info=_i(etichetta, tipo="rif", rif=tabella, **altro))


def modello(nome: str):
    t = R.tabelle().get(nome)
    return t.modello if t else None


async def attivi(sessione, nome: str, *condizioni) -> list:
    """Righe valide di una tabella di Energia; `condizioni` = funzioni modello -> clausola."""
    m = modello(nome)
    if m is None:
        return []
    q = select(m).where(m.valido_al.is_(None), *[c(m) for c in condizioni]).order_by(m.id)
    return list((await sessione.scalars(q)).all())


async def impianti(sessione, *condizioni) -> dict[int, Any]:
    return {o.id: o for o in await attivi(sessione, "energia_impianti", *condizioni)}


def nome_impianto(o) -> str:
    return R.tabelle()["energia_impianti"].etichetta(o) if o is not None else "–"


async def nomi_sedi(sessione, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    q = select(Sede.id, Sede.codice, Sede.denominazione).where(Sede.id.in_(ids))
    return {i: f"{c} – {d}" for i, c, d in (await sessione.execute(q)).all()}


def finale(valori: dict[str, Any], attuale, campo: str) -> Any:
    """Valore che la colonna avrà dopo il salvataggio."""
    return valori[campo] if campo in valori else getattr(attuale, campo, None) if attuale is not None else None


def in_ordine(prima: date | None, dopo: date | None, messaggio: str) -> None:
    if prima and dopo and dopo < prima:
        raise R.RegolaViolata(messaggio)


def sovrapposti(dal1: date | None, al1: date | None, dal2: date | None, al2: date | None) -> bool:
    """Periodi con almeno un giorno in comune (vuoto = senza limite)."""
    return (dal1 or date.min) <= (al2 or date.max) and (dal2 or date.min) <= (al1 or date.max)
