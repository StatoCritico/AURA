"""Registro delle tabelle di Finanziamenti, Garanzie, Subappalti e Incentivi (31/12/2026): si leggono, scrivono, importano ed esportano con la
griglia di Patrimonio (/api/v1/patrimonio/<tabella>), con il permesso della loro scheda. Ogni modulo ha `modelli.TABELLE` e
`registro.prepara` / `registro.dopo`."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from typing import Any

MODULI = ("finanziamenti", "garanzie", "subappalti", "incentivi")


@dataclass(frozen=True)
class Tabella:
    modello: type
    scheda: str  # chiave intera della scheda che la modifica: "contratti.garanzie"
    ordine: str = "id"
    etichetta: Callable[[Any], str] = lambda o: str(o.id)
    voci_da: tuple[str, ...] = ()  # altre schede (chiavi intere) che la usano nei selettori
    sola_lettura: bool = False


def _modulo(nome: str, parte: str):
    return import_module(f"common.{nome}.{parte}")


def tabelle() -> dict[str, Tabella]:
    return {n: t for m in MODULI for n, t in _modulo(m, "modelli").TABELLE.items()}


def registro(tabella: str):
    """Il modulo con le regole (prepara, dopo) della tabella."""
    for m in MODULI:
        if tabella in _modulo(m, "modelli").TABELLE:
            return _modulo(m, "registro")
    raise KeyError(tabella)
