"""Rapporti calcolati di Finanziamenti e Incentivi: messaggio, colonne e righe, come quelli di Affitti; con `formato` si scaricano (serve «Usa»)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from flask import request

from auth.gruppi import verifica_voce
from common import gruppi as G
from common.patrimonio.tabelle import serializza
from web import allegato_foglio, formato_foglio

Colonne = list[tuple[str, str, str]]  # campo, etichetta, tipo (testo, euro, numero, data, percento)


def n(quanti: int, uno: str, tanti: str) -> str:
    return f"{quanti} {uno if quanti == 1 else tanti}"


def _cella(v: Any) -> Any:
    return float(v) if isinstance(v, Decimal) else v


def semplice(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: semplice(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [semplice(x) for x in v]
    return v.isoformat() if isinstance(v, date) else serializza(v)


async def rapporto(nome: str, voce: str, colonne: Colonne, righe: list[dict[str, Any]], messaggio: str, **altro: Any):
    if request.args.get("formato"):
        formato = formato_foglio("xlsx")
        await verifica_voce(voce, G.USA)
        return allegato_foglio([e for _, e, _ in colonne], [[_cella(r.get(c)) for c, _, _ in colonne] for r in righe], nome, formato, nome[:31])
    return {"messaggio": messaggio, "colonne": [{"campo": c, "etichetta": e, "tipo": t} for c, e, t in colonne], "righe": semplice(righe), **semplice(altro)}
