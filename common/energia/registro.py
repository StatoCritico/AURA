"""Registro delle aree della voce Energia (23/12/2026).

Ogni area è un modulo di `common/energia/` che può esporre:

- `TABELLE: dict[str, Tabella]`      tabelle mostrate con la griglia di Patrimonio (nome nell'API = nome in MySQL);
- `async prepara(sessione, tabella, valori, attuale) -> dict`  regole prima di salvare una riga (RegolaViolata = 409);
- `async dopo(sessione, tabella, oggetto) -> None`             aggiornamenti dopo il salvataggio, stessa transazione;
- `async scheda_sede(sessione, sede) -> list[Sezione]`         sezioni della scheda energetica della sede;
- `IMPORTATORI: list[Importatore]`   fogli di calcolo riconosciuti (common/energia/importa.py).

Le tabelle stanno nel database dei dati dell'ufficio (`BaseNocobase`, colonne di sistema, `valido_al`: nessuna riga
si cancella). common/patrimonio/modelli.py e tabelle.py leggono questo registro: un'area nuova non li tocca.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

# modulo -> ordine delle sezioni nella scheda della sede
AREE = ("codici", "edifici", "interventi", "produzione", "forniture", "curve", "cer", "gse", "arera", "rendicontazioni", "collegamenti")


class RegolaViolata(ValueError):
    """Valore rifiutato da una regola dell'area (messaggio per l'utente)."""


@dataclass(frozen=True)
class Tabella:
    modello: type
    scheda: str  # scheda di Energia che la modifica, senza prefisso: "ape" = permesso energia.ape
    ordine: str = "id"
    etichetta: Callable[[Any], str] = lambda o: str(o.id)
    sola_lettura: bool = False


@dataclass
class Sezione:
    """Sezione della scheda della sede: `campi` (etichetta, valore) e/o una tabella con colonne e righe di testo.
    `stato`: ok | attenzione | manca | informazione; `scheda`: scheda di Energia da aprire e da cui dipende il
    permesso di vederla."""

    titolo: str
    scheda: str
    stato: str = "informazione"
    messaggio: str | None = None
    campi: list[tuple[str, Any]] = field(default_factory=list)
    colonne: list[str] = field(default_factory=list)
    righe: list[list[Any]] = field(default_factory=list)

    def come_dict(self) -> dict[str, Any]:
        return {"titolo": self.titolo, "scheda": self.scheda, "stato": self.stato, "messaggio": self.messaggio,
                "campi": [{"etichetta": e, "valore": testo(v)} for e, v in self.campi], "colonne": self.colonne,
                "righe": [[testo(v) for v in r] for r in self.righe]}  # fmt: skip


def testo(v: Any) -> str:
    """Valore per l'utente: date gg/mm/aaaa, numeri con la virgola, sì/no, «–» se manca."""
    if v is None or v == "":
        return "–"
    if isinstance(v, bool):
        return "sì" if v else "no"
    if hasattr(v, "strftime"):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float) or v.__class__.__name__ == "Decimal":
        return f"{float(v):,.2f}".replace(",", "§").replace(".", ",").replace("§", ".").removesuffix(",00")
    return str(v)


def aree() -> list:
    return [importlib.import_module(f"common.energia.{a}") for a in AREE]


def tabelle() -> dict[str, Tabella]:
    return {nome: t for a in aree() for nome, t in getattr(a, "TABELLE", {}).items()}


def _area_di(tabella: str):
    return next((a for a in aree() if tabella in getattr(a, "TABELLE", {})), None)


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    f = getattr(_area_di(tabella), "prepara", None)
    return await f(sessione, tabella, valori, attuale) if f else valori


async def dopo(sessione, tabella: str, oggetto) -> None:
    if f := getattr(_area_di(tabella), "dopo", None):
        await f(sessione, tabella, oggetto)


async def scheda_sede(sessione, sede) -> list[Sezione]:
    uscita: list[Sezione] = []
    for a in aree():
        if f := getattr(a, "scheda_sede", None):
            uscita += await f(sessione, sede)
    return uscita
