"""Calcoli della prevenzione incendi, deterministici (nessuna IA):

- squadra antincendio delle strutture sanitarie: D.M. 19/3/2015, Allegato III, Titolo V — numero dei
  componenti della squadra aggiuntivi rispetto agli addetti di compartimento = (A + B + C) × D, arrotondato
  all'unità superiore;
- classi della RTV V.11 (D.M. 29/3/2021, par. V.11.2): quota dei piani HA-HE e posti letto PA-PE;
- prossimo rinnovo periodico di conformità antincendio (D.P.R. 151/2011, art. 5): 5 anni, 10 per le attività
  6, 7, 8, 64, 71, 72 e 77.

Tabella 3 (B) per le scale almeno protette: la Gazzetta riporta tre valori (0, 0,3, 1,0) su celle unite;
lettura confermata dall'ufficio il 21/12/2026: 0 fino a 24 m, 0,3 oltre 24 e fino a 32 m, 1,0 oltre 32 m. C con
la correzione del Ministero (oltre 1.000 fino a 1.500 posti letto: 8; oltre 1.500: 10).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

DIECI_ANNI = frozenset({6, 7, 8, 64, 71, 72, 77})

# Tabella 2 – superficie del compartimento più grande (m²): (limite superiore incluso, A)
TABELLA_A = ((2000, 0.0), (4000, 1.0), (8000, 2.0), (15000, 3.0), (None, 4.0))
# Tabella 3 – altezza antincendio (m): (limite superiore incluso, B scale non protette)
TABELLA_B_NON_PROTETTE = ((8, 0.5), (24, 1.0), (32, 2.0), (None, 3.0))
# scale almeno protette: celle unite nella G.U.; lettura dell'ufficio (21/12/2026): 0 / 0,3 / 1,0
B_SCALE_PROTETTE = ((24, 0.0), (32, 0.3), (None, 1.0))
# Tabella 4 – posti letto complessivi, anche se divisi in padiglioni: (limite superiore incluso, C)
TABELLA_C = ((25, 0.0), (100, 1.0), (200, 2.0), (500, 4.0), (1000, 6.0), (1500, 8.0), (None, 10.0))


def _fascia(tabella, valore: float) -> float:
    for limite, v in tabella:
        if limite is None or valore <= limite:
            return v
    raise AssertionError("tabella senza ultima fascia")


@dataclass
class Squadra:
    """Esito del calcolo della squadra (D.M. 19/3/2015, Titolo V)."""

    a: float | None = None
    b: float | None = None
    c: float | None = None
    d: float | None = None
    componenti: int | None = None
    mancanti: list[str] = field(default_factory=list)
    note: list[str] = field(default_factory=list)

    def come_dict(self) -> dict:
        return {"a": self.a, "b": self.b, "c": self.c, "d": self.d, "componenti": self.componenti,
                "mancanti": self.mancanti, "note": self.note, "formula": "(A + B + C) × D"}  # fmt: skip


def _num(v) -> float | None:
    if v is None or v == "":
        return None
    return float(v) if not isinstance(v, Decimal) else float(v)


def squadra(*, altezza_ai=None, scale_protette=None, max_comparto=None, posti_letto=None, irai_full=None) -> Squadra:
    """Componenti della squadra antincendio aggiuntivi rispetto agli addetti di compartimento."""
    s = Squadra()
    h, area, pl = _num(altezza_ai), _num(max_comparto), _num(posti_letto)
    if area is None:
        s.mancanti.append("max_comparto")
    else:
        s.a = _fascia(TABELLA_A, area)
    if h is None:
        s.mancanti.append("altezza_ai")
    elif h <= 0:
        s.b = 0.0
        s.note.append("Altezza antincendio 0: edificio monopiano (B = 0)")
    elif scale_protette is None:
        s.mancanti.append("scale_protette")
    elif scale_protette:
        s.b = _fascia(B_SCALE_PROTETTE, h)
        s.note.append("Scale almeno protette: B = 0 fino a 24 m, 0,3 fino a 32 m, 1,0 oltre 32 m")
    else:
        s.b = _fascia(TABELLA_B_NON_PROTETTE, h)
    if pl is None:
        s.mancanti.append("posti_letto")
    else:
        s.c = _fascia(TABELLA_C, pl)
        if pl <= 25:
            s.note.append("Fino a 25 posti letto la struttura non è un'attività 68 per i posti letto (C = 0)")
    if irai_full is None:
        s.mancanti.append("irai_full")
    else:
        s.d = 0.5 if irai_full else 1.0
    if not s.mancanti:
        s.componenti = math.ceil(round((s.a + s.b + s.c) * s.d, 6))
    return s


def classe_quota(altezza_ai=None, quota_min=None) -> str | None:
    """Classe H della RTV V.11 dalla quota di tutti i piani: HA -1 < h ≤ 12; HB -5 < h ≤ 24; HC -10 < h ≤ 32;
    HD -15 < h ≤ 54; HE le altre. Senza la quota del piano più basso si considera -1 < h (nessun interrato
    più profondo di 1 m)."""
    hmax = _num(altezza_ai)
    if hmax is None:
        return None
    hmin = _num(quota_min)
    hmin = 0.0 if hmin is None else hmin
    for classe, sotto, sopra in (("HA", -1, 12), ("HB", -5, 24), ("HC", -10, 32), ("HD", -15, 54)):
        if hmin > sotto and hmax <= sopra:
            return classe
    return "HE"


def classe_posti_letto(posti_letto=None) -> str | None:
    """Classe P della RTV V.11: PA 25 < n ≤ 50; PB ≤ 100; PC ≤ 500; PD ≤ 1000; PE oltre (fino a 25: nessuna)."""
    n = _num(posti_letto)
    if n is None or n <= 25:
        return None
    for classe, sopra in (("PA", 50), ("PB", 100), ("PC", 500), ("PD", 1000)):
        if n <= sopra:
            return classe
    return "PE"


def anni_rinnovo(numero_attivita: int | None) -> int:
    return 10 if numero_attivita in DIECI_ANNI else 5


def aggiungi_anni(d: date, anni: int) -> date:
    try:
        return d.replace(year=d.year + anni)
    except ValueError:  # 29 febbraio
        return d.replace(year=d.year + anni, day=28)


def prossimo_rinnovo(*, data_scia: date | None, data_rinnovo: date | None, anni: int, altri: Iterable[date] = ()) -> date | None:
    """Scadenza del rinnovo periodico. Regola dell'ufficio (24/12/2026): una SCIA (o un CPI) nuova fa ripartire il termine;
    un rinnovo in anticipo conta dalla presentazione, uno in ritardo dalla scadenza che aveva.

    [altri]: le date degli altri rinnovi conosciuti (pratiche). Se fra due date ne manca qualcuno, il rinnovo si
    riferisce alla scadenza periodica più vicina."""
    rinnovi = sorted({d for d in (data_rinnovo, *altri) if d and (data_scia is None or d > data_scia)})
    if data_scia is None:
        if not rinnovi:
            return None
        scadenza, rinnovi = aggiungi_anni(rinnovi[0], anni), rinnovi[1:]
    else:
        scadenza = aggiungi_anni(data_scia, anni)
    for r in rinnovi:
        periodi = [aggiungi_anni(scadenza, anni * k) for k in range(max(0, (r.year - scadenza.year) // anni) + 2)]
        sua = min(periodi, key=lambda s: abs((s - r).days))
        scadenza = aggiungi_anni(min(r, sua), anni)
    return scadenza


def comando_vvf(provincia: str | None) -> str | None:
    """Il Comando dei Vigili del fuoco competente: quello della provincia del comune della sede."""
    return f"Comando provinciale VVF ({provincia.upper()})" if provincia else None
