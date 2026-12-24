"""Importi in lettere: 1.234,56 → «milleduecentotrentaquattro/56»."""

from __future__ import annotations

from decimal import Decimal

from common.contabilita.numeri import cent

_UNITA = ("", "uno", "due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove", "dieci", "undici", "dodici", "tredici",
          "quattordici", "quindici", "sedici", "diciassette", "diciotto", "diciannove")  # fmt: skip
_DECINE = ("", "", "venti", "trenta", "quaranta", "cinquanta", "sessanta", "settanta", "ottanta", "novanta")
_GRUPPI = ((10**9, "unmiliardo", "miliardi"), (10**6, "unmilione", "milioni"), (10**3, "mille", "mila"))


def _sotto_mille(n: int) -> str:
    centinaia, resto = divmod(n, 100)
    t = ("" if centinaia == 1 else _UNITA[centinaia]) + "cento" if centinaia else ""
    if resto < 20:
        return t + _UNITA[resto]
    decina, unita = _DECINE[resto // 10], resto % 10
    if decina == "ottanta" and t:
        t = t[:-1]  # centottanta
    return t + (decina[:-1] if unita in (1, 8) else decina) + _UNITA[unita]


def intero(n: int) -> str:
    if n == 0:
        return "zero"
    t = ""
    for valore, singolare, plurale in _GRUPPI:
        q, n = divmod(n, valore)
        if q:
            t += singolare if q == 1 else (intero(q) if q >= 1000 else _sotto_mille(q)) + plurale
    t += _sotto_mille(n)
    return t[:-3] + "tré" if t.endswith("tre") and t != "tre" else t


def in_lettere(v: Decimal) -> str:
    v = cent(v)
    n = abs(v)
    return f"{'meno ' if v < 0 else ''}{intero(int(n))}/{int(n % 1 * 100):02d}"
