"""Dati della stampa di una fattura elettronica fatta dal gestionale («Rappresentazione UBL PEPPOL BIS 3», 24/12/2026).

La stampa ha una tabella d'intestazione: il valore sta SOTTO l'etichetta, quindi servono le posizioni delle parole
(common/contabilita/ocr). Vale per la scansione e per il PDF con il testo. Un valore che non supera il suo controllo manca:
partita IVA e CIG hanno un codice di controllo, imponibile e IVA devono dare il totale.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from itertools import product
from typing import Any

from common.contabilita.numeri import CENT, d
from common.contabilita.ocr import Parola, testo
from common.contratti.cig import cig_valido, cup_valido
from common.riservatezza.rilevatore import piva_valida

RICONOSCE = re.compile(r"Rappresentazione\s+UBL|UBL\s+PEPPOL", re.IGNORECASE)
_DATA = re.compile(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})")
_IMPORTO = re.compile(r"(?<![\d.,])\d{1,3}(?:\.\d{3})*,\d{2}(?!\d)")
_TOTALE = re.compile(r"Totale\s+Documento\s*:?\s*(\d{1,3}(?:\.\d{3})*,\d{2})", re.IGNORECASE)
_ALIQUOTE = tuple(Decimal(x) / 100 for x in ("22", "10", "5", "4"))
_SCAMBI = {"0": "OD", "O": "0", "D": "0", "8": "B", "B": "8", "1": "I", "I": "1", "5": "S", "S": "5", "6": "G", "G": "6", "2": "Z", "Z": "2"}


def _data(t: str) -> date | None:
    m = _DATA.search(t)
    try:
        return date(int(m[3]), int(m[2]), int(m[1])) if m else None
    except ValueError:
        return None


def _etichetta(parole: list[Parola], *nomi: str) -> Parola | None:
    """La prima parola di un'etichetta di più parole vicine sulla stessa riga."""
    for i, p in enumerate(parole):
        dopo = parole[i : i + len(nomi)]
        if len(dopo) == len(nomi) and all(x.testo.strip("|[]_").lower() == n for x, n in zip(dopo, nomi, strict=True)) and abs(dopo[-1].centro - p.centro) < p.h:
            return p
    return None


def _pulito(t: str) -> str:
    return t.strip(" |[]{}()_—‘'`\"")


def _intestazione(prima: list[Parola]) -> dict[str, Any]:
    v: dict[str, Any] = {}
    n, f, s, u = (_etichetta(prima, *x) for x in (("numero", "fattura"), ("data", "fattura"), ("data", "scadenza"), ("valuta",)))
    if n is None or f is None:
        return v
    destra = s.x if s else f.x + 250
    sotto = [p for p in prima if f.y + f.h < p.y < f.y + 130]
    quando = next((p for p in sorted(sotto, key=lambda p: p.y) if f.x - 20 <= p.x < destra - 8 and _data(p.testo)), None)
    if quando is None:
        return v
    v["data"] = _data(quando.testo)
    riga = sorted((p for p in sotto if n.x - 12 <= p.x < f.x - 5 and abs(p.centro - quando.centro) < 14), key=lambda p: p.x)
    numero = _pulito(" ".join(p.testo for p in riga))
    if any(c.isdigit() for c in numero) and len(numero) <= 40:
        v["numero"] = numero
        v["certezza_numero"] = min(p.certezza for p in riga)
    if s is not None:
        fine = u.x if u else s.x + 260
        v["scadenza_indicata"] = next((g for p in sorted(sotto, key=lambda p: p.y) if s.x - 20 <= p.x < fine and (g := _data(p.testo)) and g >= v["data"]), None)
    inizio = next((p for p in prima if p.testo.lower().startswith("denominazione:")), None)
    if inizio is not None:
        for salto in (0, 1):  # una denominazione lunga va a capo
            y = inizio.centro + salto * inizio.h * 1.7
            pezzi = sorted((p for p in prima if inizio.x - 5 <= p.x < n.x - 10 and abs(p.centro - y) < inizio.h * 0.7), key=lambda p: p.x)
            t = _pulito(" ".join(p.testo for p in pezzi).split(":", 1)[-1] if salto == 0 else " ".join(p.testo for p in pezzi))
            if t and (salto == 0 or ":" not in t):
                v["fornitore"] = f"{v.get('fornitore', '')} {t}".strip()[:255]
    return v


def _partita_iva(t: str, piva_ente: str | None) -> str | None:
    for m in re.finditer(r"P\.?\s?IVA\s*:\s*([^\n]{8,24})", t, re.IGNORECASE):
        c = re.sub(r"\s", "", m[1]).upper()
        c = re.sub(r"^[I1T7|l\[]{2}(?=.{11})", "", c)[:11]  # «IT» letto 1T, 17, I7
        if piva_valida(c):
            return c if c != piva_ente else None  # la prima è del fornitore
    return None


def _cig(t: str) -> list[str]:
    pezzi = [re.sub(r"\W", "", x).upper() for x in t.split()]
    for scelti in (pezzi, [m[1].upper() for m in re.finditer(r"\bCIG\W{0,3}([A-Z0-9]{10})\b", t, re.IGNORECASE)] + [p for p in pezzi if p[:3] == "CIG" and p[3:]]):
        if trovati := list(dict.fromkeys(x for x in scelti if len(x) == 10 and cig_valido(x))):
            return trovati
    corretti = set()
    for x in pezzi:  # al più due caratteri letti per altri simili
        if len(x) == 10 and sum(c.isdigit() for c in x) >= 5:
            for scambio in product(*[(c, *_SCAMBI.get(c, "")) for c in x]):
                if sum(a != b for a, b in zip(x, scambio, strict=True)) <= 2 and cig_valido(y := "".join(scambio)):
                    corretti.add(y)
    return list(corretti) if len(corretti) == 1 else []


def _importi(t: str) -> dict[str, Any]:
    trovati = list(_TOTALE.finditer(t))
    if len({m[1] for m in trovati}) != 1:
        return {}
    totale, v = d(trovati[0][1]), {"totale": d(trovati[0][1])}
    tutti = {d(m.group()) for m in _IMPORTO.finditer(t)} - {None, totale}
    coppie = {(totale - i, i) for i in tutti if 0 < i < totale and any(abs((totale - i) * a - i) <= CENT for a in _ALIQUOTE)}
    if len(coppie) == 1:  # anche se l'imponibile è letto male: lo dà il totale meno un'IVA che torna con l'aliquota
        v["imponibile"], v["iva"] = coppie.pop()
        return v
    if m := re.search(r"Riepilogo\s+per\s+imposta(.{0,900})", t, re.IGNORECASE | re.DOTALL):  # più aliquote
        righe = [(d(a), d(b)) for a, b in re.findall(rf"({_IMPORTO.pattern})\s+\d{{1,2}},\d{{2}}\s?%\s+({_IMPORTO.pattern})", m[1])]
        i, iva = sum((x for x, _ in righe), Decimal(0)), sum((x for _, x in righe), Decimal(0))
        if righe and abs(i + iva - totale) <= CENT:
            v["imponibile"], v["iva"] = i, iva
    return v


def leggi(parole: list[Parola], piva_ente: str | None = None) -> dict[str, Any]:
    """{campo: valore} dei dati che superano i controlli; `scadenza_indicata` e `split_payment` in più."""
    t = testo(parole)
    v = _intestazione([p for p in parole if p.pagina == 1])
    v["fornitore_piva"] = _partita_iva(t, piva_ente)
    v["cig"], v["cup"] = _cig(t), list(dict.fromkeys(x for p in t.split() if cup_valido(x := re.sub(r"\W", "", p).upper())))
    if re.search(r"split\s+payment", t, re.IGNORECASE):
        v["split_payment"] = True
    if m := re.search(r"\bTD\s?([0O]\d|[12]\d)\b", t.replace("TDO", "TD0")):
        v["tipo_documento"] = f"TD{m[1].replace('O', '0')}"
    v.update(_importi(t))
    return {k: x for k, x in v.items() if x not in (None, [], "")}
