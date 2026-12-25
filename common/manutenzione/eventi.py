"""Righe figlie dei registri (controlli, campioni, letture): lettura delle righe valide e ricalcolo della riga padre.

Il padre si ricalcola sempre DA CAPO dalle righe valide, così correzioni ed eliminazioni tornano giuste. Se una riga
figlia passa a un altro padre, `controlla_padre` ricorda il vecchio nella sessione e `da_ricalcolare` li dà tutti e due."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import or_, select

from common.manutenzione.base import RegolaViolata, data


def valida(modello) -> Any:
    """Condizione SQL: riga ancora valida."""
    return or_(modello.valido_al.is_(None), modello.valido_al > date.today())


def chiusa(riga) -> bool:
    return riga.valido_al is not None and riga.valido_al <= date.today()


async def figlie(sessione, modello, campo: str, padre_id: int, *ordine) -> list:
    q = select(modello).where(getattr(modello, campo) == padre_id, valida(modello)).order_by(*ordine, modello.id)
    return list((await sessione.scalars(q)).all())


async def controlla_padre(sessione, valori: dict[str, Any], attuale, campo: str, modello, nome: str):
    """Il padre della riga (None se il campo non cambia): deve esistere ed essere valido."""
    nuovo = valori.get(campo)
    vecchio = getattr(attuale, campo, None)
    if nuovo is None or nuovo == vecchio:
        return None
    padre = await sessione.get(modello, int(nuovo))
    if padre is None or chiusa(padre):
        raise RegolaViolata(f"{nome} {nuovo}: riga chiusa o inesistente")
    if vecchio is not None:
        sessione.info.setdefault(f"mt_{modello.__tablename__}", set()).add(vecchio)
    return padre


def da_ricalcolare(sessione, modello, padre_id: int | None) -> set[int]:
    ids = sessione.info.pop(f"mt_{modello.__tablename__}", set())
    return ids | ({padre_id} if padre_id else set())


def non_futura(valori: dict[str, Any], campo: str, che_cosa: str) -> None:
    d = data(valori.get(campo))
    if d is not None and d > date.today():
        raise RegolaViolata(f"{che_cosa}: {d:%d/%m/%Y} è una data futura, si registra solo ciò che è già avvenuto")


def non_negativo(valori: dict[str, Any], **campi: str) -> None:
    for campo, nome in campi.items():
        v = valori.get(campo)
        if v is not None and v < 0:
            raise RegolaViolata(f"{nome}: il valore non può essere negativo")


def mesi_positivi(valori: dict[str, Any], *campi: str) -> None:
    for campo in campi:
        v = valori.get(campo)
        if v is not None and not 1 <= v <= 600:
            raise RegolaViolata("La periodicità è in mesi e va da 1 a 600 (vuota se non prevista)")


def prima_scadenza(termini: list[tuple[date | None, str]]) -> tuple[date | None, str | None]:
    """Il termine più vicino, con che cosa scade."""
    con_data = [t for t in termini if t[0] is not None]
    return min(con_data, key=lambda t: t[0]) if con_data else (None, None)


__all__ = ["chiusa", "controlla_padre", "da_ricalcolare", "figlie", "mesi_positivi", "non_futura", "non_negativo",
           "prima_scadenza", "valida"]  # fmt: skip
