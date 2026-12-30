"""Codici delle sedi, dei padiglioni e degli asset (30/12/2026, migrazione 0233): l'unico punto che dice come sono fatti.

Codice della sede = numero dell'ambito (da 1 a 99, senza zeri davanti) + 3 caratteri: `1ABC`, `12ABC`. Quindi 4 caratteri per gli
ambiti da 1 a 9 e 5 da 10 a 99. L'ambito si ricava SEMPRE da ciò che resta tolti gli ultimi 3 caratteri, mai dal primo:
`12AB` è l'ambito 1 (sigla `2AB`), `12ABC` l'ambito 12 (sigla `ABC`). Il padiglione aggiunge 3 caratteri al codice della sede.
"""

from __future__ import annotations

import re
from typing import Any

MASSIMO_AMBITO = 99
_SEDE = r"[1-9][0-9]?[A-Z0-9]{3}"
FORMATO_SEDE = rf"^{_SEDE}$"
FORMATO_PADIGLIONE = rf"^{_SEDE}[A-Z0-9]{{3}}$"
AIUTO_SEDE = "Il numero dell'ambito e 3 lettere maiuscole o cifre: 1ABC, 12ABC"
AIUTO_PADIGLIONE = "Il codice della sede e 3 lettere maiuscole o cifre: 1ABC001, 12ABC001"
_RE_SEDE = re.compile(_SEDE)
# scritto a mano in un file: «1 abc», «01ABC», «12 ABC»; «1 2ABC» resta «2ABC» con un numero davanti e non è l'ambito 12
_RE_SCRITTO = re.compile(r"[^A-Z0-9]*0*([1-9][0-9]?)[^A-Z0-9]*([A-Z0-9]{3})[^A-Z0-9]*")


def valido(codice: Any) -> bool:
    return bool(_RE_SEDE.fullmatch(str(codice or "")))


def ambito(codice: Any) -> int | None:
    """Numero dell'ambito di un codice di sede; None se il codice non è di una sede."""
    c = str(codice or "").upper()
    return int(c[:-3]) if valido(c) else None


def sigla(codice: str) -> str:
    """Gli ultimi 3 caratteri: la parte propria della sede nel suo codice, o del padiglione nel suo."""
    return codice[-3:]


def scritto(testo: Any) -> str | None:
    """Il codice di sede scritto da solo in [testo], anche con spazi o zeri davanti; None se non lo è."""
    m = _RE_SCRITTO.fullmatch(str(testo or "").upper())
    return m[1] + m[2] if m else None
