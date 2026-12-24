"""Importi della Contabilità: sempre Decimal, arrotondamento commerciale (0,005 → 0,01), testo in forma italiana."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

CENT = Decimal("0.01")
ZERO = Decimal(0)


def d(v: Any) -> Decimal | None:
    """Decimal da numero o testo («1.234,56», «1234.56», vuoto → None). Un testo con la sola virgola o il solo punto usa
    quel segno come decimale. ValueError se non è un numero."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        raise ValueError("non è un importo")
    if isinstance(v, Decimal):
        return v
    t = str(v).strip().replace("\u00a0", "").replace(" ", "").replace("€", "").replace("'", "")
    if not t:
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rindex(",") > t.rindex(".") else t.replace(",", "")
    else:
        t = t.replace(",", ".")
    try:
        n = Decimal(t)
    except InvalidOperation as e:
        raise ValueError(f"«{v}» non è un importo") from e
    if not n.is_finite():
        raise ValueError(f"«{v}» non è un importo")
    return n


def cent(v: Decimal | None) -> Decimal | None:
    return None if v is None else v.quantize(CENT, ROUND_HALF_UP)


def somma(valori) -> Decimal:
    return sum((v for v in valori if v is not None), ZERO)


def euro(v: Decimal | None, decimali: int = 2) -> str:
    """«1.234,56»; vuoto se manca."""
    if v is None:
        return ""
    t = f"{v.quantize(Decimal(1).scaleb(-decimali), ROUND_HALF_UP):,.{decimali}f}"
    return t.replace(",", "§").replace(".", ",").replace("§", ".")


def testo(v: Decimal | None) -> str | None:
    """Importo per il JSON: testo con il punto, così l'app non perde i centesimi."""
    return None if v is None else format(v, "f")
