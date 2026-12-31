"""Una correzione accettata portata nella bozza: dove sta il testo da cambiare (un dato compilato o un capoverso) e che cosa diventa."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from common.letture import date_nel_testo, numero
from common.modelli import Valutazione


@dataclass(frozen=True)
class Cambio:
    tipo: str  # "campo" o "capoverso"
    chiave: str
    prima: Any
    dopo: Any
    etichetta: str


def _uguale(valore: Any, testo: str) -> bool:
    """Il valore del campo scritto nell'atto è [testo] (importi e date hanno un'altra forma)."""
    v = str(valore).strip()
    if v == testo.strip():
        return True
    if (d := date_nel_testo(testo)) and d[0].valore:
        return v[:10] == d[0].valore.isoformat()
    n, m = numero(testo), numero(v)
    return n is not None and n == m and any(c in testo for c in ".,")


def _nella_forma(valore: Any, testo: str) -> Any:
    """[testo] nella forma del valore di prima: data ISO, numero, testo."""
    if (d := date_nel_testo(testo)) and d[0].valore and _iso(valore):
        return d[0].valore.isoformat()
    if (n := numero(testo)) is not None and any(c in testo for c in ".,"):
        if isinstance(valore, int | float):
            return float(n)
        if "," not in str(valore):
            return str(Decimal(n))
    return testo


def _iso(v: Any) -> bool:
    try:
        date.fromisoformat(str(v)[:10])
    except ValueError:
        return False
    return True


def trova(v: Valutazione, da: str, a: str) -> list[Cambio]:
    """I cambi per sostituire [da] con [a] in tutto l'atto: prima i dati compilati, poi i capoversi che si possono modificare."""
    cambi = []
    for nome, campo in v.m.d.campi.items():
        valore = v.dati.valori.get(nome)
        if valore not in (None, "") and not isinstance(valore, list | dict | bool) and _uguale(valore, da):
            cambi.append(Cambio("campo", nome, valore, _nella_forma(valore, a), campo.etichetta))
    for fase in v.m.d.fasi:
        for sezione, attivi in v._capoversi_attivi(fase):
            for c in attivi:
                base = (v.dati.testi.get(c.id) if c.modificabile else None) or c.testo
                if c.modificabile and da in base and not v.escluso(c):
                    cambi.append(Cambio("capoverso", c.id, base, base.replace(da, a), sezione.titolo or fase.titolo))
    return cambi
