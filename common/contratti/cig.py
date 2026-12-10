"""Controllo dei codici CIG (codice identificativo di gara dell'ANAC) e CUP.

Un CIG ha 10 caratteri e un controllo interno; l'algoritmo (verificato su 1.237 CIG reali dell'AUSL della
Romagna, 10/12/2026) dipende dal sistema che lo ha rilasciato:

- **SmartCIG** (prima lettera X, Y o Z): i caratteri 2-3 (esadecimali) sono il controllo dei caratteri
  4-10 (esadecimali): ``int(c[1:3], 16) == int(c[3:], 16) * 211 % 251``;
- **SIMOG** (prime 7 cifre decimali): gli ultimi 3 caratteri (esadecimali) sono il controllo delle prime 7
  cifre: ``int(c[7:], 16) == int(c[:7]) * 211 % 4091``;
- **PCP** (piattaforma dei contratti pubblici, serie A e B): ``int(c[7:], 16) == (int(c[1:7], 16) * 211 +
  (211 se A, 422 se B)) % 4091``.

`correzioni_possibili` propone i codici validi che differiscono per un carattere o per due caratteri
vicini scambiati (errori di battitura più frequenti), senza inventare: sono solo suggerimenti.
"""

from __future__ import annotations

import re

LUNGHEZZA = 10
SMARTCIG, SIMOG, PCP = "smartcig", "simog", "pcp"
SISTEMI = (SMARTCIG, SIMOG, PCP)
FORMATO_CUP = re.compile(r"^[A-Z][0-9]{2}[A-Z][0-9]{11}$")
_ESADECIMALI = "0123456789ABCDEF"
_PRIME = "0123456789ABXYZ"  # primo carattere: cifra (SIMOG), A/B (PCP), X/Y/Z (SmartCIG)


def normalizza(codice: str | None) -> str:
    """Il codice senza spazi, in maiuscolo."""
    return re.sub(r"\s+", "", codice or "").upper()


def sistema_cig(codice: str | None) -> str | None:
    """Il sistema che ha rilasciato il CIG, dal primo carattere (None se non si riconosce): smartcig,
    simog o pcp. Non controlla il codice di controllo (vedi cig_valido)."""
    c = normalizza(codice)
    if len(c) != LUNGHEZZA:
        return None
    if c[0] in "XYZ":
        return SMARTCIG
    if c[:7].isdigit():
        return SIMOG
    if c[0] in "AB":
        return PCP
    return None


def cig_valido(codice: str | None) -> bool:
    """Vero se il CIG ha 10 caratteri e il controllo interno torna."""
    c = normalizza(codice)
    sistema = sistema_cig(c)
    try:
        if sistema == SMARTCIG:
            return int(c[1:3], 16) == int(c[3:], 16) * 211 % 251
        if sistema == SIMOG:
            return int(c[7:], 16) == int(c[:7]) * 211 % 4091
        if sistema == PCP:
            return int(c[7:], 16) == (int(c[1:7], 16) * 211 + (211 if c[0] == "A" else 422)) % 4091
    except ValueError:  # caratteri non esadecimali dove servono
        return False
    return False


def correzioni_possibili(codice: str | None, massimo: int = 10) -> list[str]:
    """CIG validi che differiscono da [codice] per un solo carattere o per due caratteri vicini
    scambiati (al massimo [massimo], in ordine). Vuoto se il codice è già valido o non ha 10 caratteri."""
    c = normalizza(codice)
    if len(c) != LUNGHEZZA or cig_valido(c):
        return []
    trovati: list[str] = []

    def prova(x: str) -> None:
        if x != c and x not in trovati and cig_valido(x):
            trovati.append(x)

    for i in range(LUNGHEZZA - 1):  # due caratteri vicini scambiati
        prova(c[:i] + c[i + 1] + c[i] + c[i + 2:])
    for i in range(LUNGHEZZA):  # un carattere sbagliato
        for lettera in _PRIME if i == 0 else _ESADECIMALI:
            prova(c[:i] + lettera + c[i + 1:])
    return trovati[:massimo]


def messaggio_cig(codice: str | None) -> str | None:
    """None se il CIG è valido, altrimenti il motivo in italiano (con le correzioni possibili)."""
    c = normalizza(codice)
    if not c:
        return "CIG mancante"
    if len(c) != LUNGHEZZA:
        return f"Il CIG ha 10 caratteri (qui {len(c)})"
    if sistema_cig(c) is None:
        return "CIG non riconosciuto: inizia con una cifra (SIMOG), con A o B (PCP) o con X, Y, Z (SmartCIG)"
    if cig_valido(c):
        return None
    proposte = correzioni_possibili(c, 3)
    testo = "Il codice di controllo del CIG non torna: controlla di averlo copiato bene"
    return testo + (f" (forse {', '.join(proposte)}?)" if proposte else "")


def cup_valido(codice: str | None) -> bool:
    """Formato del CUP: una lettera, due cifre, una lettera, undici cifre (15 caratteri)."""
    return bool(FORMATO_CUP.match(normalizza(codice)))
