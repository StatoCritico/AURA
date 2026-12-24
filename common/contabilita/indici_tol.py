"""Indici di costo ISTAT delle 20 tipologie omogenee di lavorazioni (TOL): tabella A.1 dell'allegato II.2-bis del D.Lgs. 36/2023,
adottati con il D.D. MIT 743 del 30/3/2026 (efficace dal 27/4/2026), base 2022 = 100.

AURA porta i mesi da aprile a settembre 2026 (`NOTI`), presi dalla tabella pubblicata da BibLus il 17/12/2026: sono una comodità,
la fonte che vale è IstatData. Gli altri mesi si importano da un file (xlsx, ods, csv) o si scrivono a mano, e un valore salvato
dall'ente prevale su quello di AURA. Nessun mese mancante si stima."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from common.contabilita import prezzari_lettura as L
from common.contabilita.numeri import d

TOL = {
    1: "Opere edili, edifici non tutelati", 2: "Opere edili, beni tutelati", 3: "Scavi archeologici e restauri specialistici",
    4: "Movimento terra, demolizioni, opere a verde", 5: "Pavimentazioni bituminose", 6: "Strutture in acciaio",
    7: "Strutture in calcestruzzo armato", 8: "Strutture in legno", 9: "Gallerie, metodo tradizionale", 10: "Gallerie, metodo meccanizzato",
    11: "Acquedotti, gasdotti, irrigazione, fognature", 12: "Opere marittime, dragaggi, opere fluviali",
    13: "Energia elettrica AT/MT, trazione, illuminazione pubblica", 14: "Impianti elettrici, tecnologici, antintrusione",
    15: "Impianti meccanici, termici, idrico-sanitari", 16: "Potabilizzazione e depurazione",
    17: "Segnalamento, sicurezza del traffico, telecomunicazioni", 18: "Armamento ferroviario",
    19: "Fondazioni speciali, indagini geologiche e geotecniche", 20: "Conferimento dei rifiuti a smaltimento o recupero",
}  # fmt: skip
FONTE = "ISTAT, tabella pubblicata da BibLus (17/12/2026)"
_MESI = ("2026-04", "2026-05", "2026-06", "2026-07", "2026-08", "2026-09")
_VALORI = """105.1 105.3 105.7 106.6 107.9 109.0
108.0 108.2 108.0 108.5 109.8 110.2
108.1 108.3 108.8 109.2 109.7 110.6
112.3 110.4 108.0 108.7 112.0 114.4
110.0 109.3 109.3 109.8 111.6 114.2
92.5 92.2 92.9 94.6 95.7 98.1
104.0 104.2 103.6 104.2 105.7 107.3
110.0 110.1 109.8 110.2 111.0 112.0
99.3 99.4 99.1 99.7 101.3 103.0
98.6 99.0 99.5 100.4 102.3 104.3
108.2 108.2 107.6 108.5 110.3 112.0
102.0 100.2 98.4 98.6 101.0 103.2
110.4 110.3 110.8 111.5 112.9 113.9
106.7 107.1 108.2 109.0 109.9 110.7
105.5 106.7 108.8 109.3 109.5 110.4
106.7 107.6 108.4 109.5 111.0 112.6
108.4 109.6 112.5 112.0 112.6 113.4
112.0 109.7 107.1 108.1 111.8 114.5
106.0 105.4 104.3 105.5 108.2 110.6
109.5 109.5 110.3 111.0 111.0 111.3"""
NOTI: dict[tuple[int, str], Decimal] = {
    (n, mese): Decimal(v) for n, riga in enumerate(_VALORI.splitlines(), 1) for mese, v in zip(_MESI, riga.split(), strict=True)
}


class IndiciNonValidi(ValueError):
    """Messaggio per l'utente."""


_NOMI_MESI = {m: i for i, m in enumerate("gen feb mar apr mag giu lug ago set ott nov dic".split(), 1)}


def mese(v: Any) -> str | None:
    """«2026-09», «09/2026», «set-26», «settembre 2026», una data → «2026-09». None se non è un mese."""
    if isinstance(v, datetime | date):
        return f"{v.year}-{v.month:02d}"
    t = str(v or "").strip().lower()
    if m := re.fullmatch(r"(20\d\d)[-/. ]?m?(0?[1-9]|1[0-2])(?:[-/.]01)?(?:[ t]00:00:00)?", t):
        return f"{m[1]}-{int(m[2]):02d}"
    if m := re.fullmatch(r"(?:01[-/.])?(0?[1-9]|1[0-2])[-/.](20\d\d)", t):
        return f"{m[2]}-{int(m[1]):02d}"
    if m := re.fullmatch(r"([a-z]{3})[a-z]*[-/. ']*(20)?(\d\d)", t):
        if m[1] in _NOMI_MESI:
            return f"20{m[3]}-{_NOMI_MESI[m[1]]:02d}"
    return None


def tol(v: Any) -> int | None:
    """«TOL.14», «TOL 14 - Impianti…», «TOL_14» → 14."""
    m = re.match(r"\s*tol[\s._-]*0?(\d{1,2})(?!\d)", str(v or ""), re.I)
    return int(m[1]) if m and int(m[1]) in TOL else None


def _valore(v: Any) -> Decimal | None:
    try:
        n = d(repr(v) if isinstance(v, float) else v)
    except ValueError:
        return None
    return n.quantize(Decimal("0.001")) if n is not None and 0 < n < 1000 else None


def leggi(contenuto: bytes, nome: str) -> dict[tuple[int, str], Decimal]:
    """Indici da un foglio o CSV: tabella con le TOL sulle righe e i mesi sulle colonne, il contrario, o l'elenco di IstatData (una riga
    per valore). IndiciNonValidi se non si riconosce nulla o se lo stesso indice compare con due valori."""
    try:
        griglia = L.griglia(contenuto, nome)
    except L.PrezzarioNonValido as e:
        raise IndiciNonValidi(str(e)) from e
    out: dict[tuple[int, str], Decimal] = {}

    def metti(n: int, m: str, v: Any) -> None:
        x = _valore(v)
        if x is None:
            return
        if out.setdefault((n, m), x) != x:
            raise IndiciNonValidi(f"TOL.{n}, {m[5:]}/{m[:4]}: il file ha due valori diversi ({out[n, m]} e {x}). Togli dal file le variazioni percentuali e lascia i soli indici")

    for righe in griglia.values():
        mesi: dict[int, str] = {}
        colonne_tol: dict[int, int] = {}
        colonna_valore: int | None = None
        for r in righe:
            tm = {i: m for i, v in enumerate(r) if (m := mese(v))}
            tt = {i: n for i, v in enumerate(r) if (n := tol(v))}
            titoli = {L.norma(v): i for i, v in enumerate(r) if isinstance(v, str)}
            if len(tm) > 1 and not tt:
                mesi, colonne_tol = tm, {}
                continue
            if len(tt) > 1 and not tm:
                colonne_tol, mesi = tt, {}
                continue
            if (c := next((titoli[t] for t in ("osservazione", "obs value", "valore", "value") if t in titoli), None)) is not None:
                colonna_valore = c
                continue
            if tt and mesi:
                n = next(iter(tt.values()))
                for i, m in mesi.items():
                    if i < len(r):
                        metti(n, m, r[i])
            elif tm and colonne_tol:
                m = next(iter(tm.values()))
                for i, n in colonne_tol.items():
                    if i < len(r):
                        metti(n, m, r[i])
            elif tt and tm and colonna_valore is not None and colonna_valore < len(r):
                metti(next(iter(tt.values())), next(iter(tm.values())), r[colonna_valore])
    if not out:
        raise IndiciNonValidi("Nel file non trovo indici TOL: servono i codici «TOL.1 … TOL.20» e i mesi («2026-09» o «settembre 2026»)")
    return out
