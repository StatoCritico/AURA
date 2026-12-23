"""Patrimonio – falde dei tetti disegnate a mano nella vista «Modello» della mappa (23/12/2026,
progettazione/aura_tetti_falde.md): controlli e quote dei vertici.

Una falda: {"anello": [[lon, lat, z], …], "lato": k, "pendenza": gradi, "gronda": metri dal suolo}. L'anello è aperto; il
lato di gronda va dal vertice k al successivo; la quota di un punto è gronda + distanza dalla retta di quel lato (positiva
dalla parte della falda) × tan(pendenza). Le quote dei vertici le ricalcola sempre il server.
Le stesse formule sono in frontend/src/web/mappa3d/aura_tetti.js.
"""

from __future__ import annotations

import math
from typing import Any

from common.energia.geometria import ITALIA, area, distanza, in_metri, semplice

MAX_FALDE, MAX_VERTICI = 40, 60
PENDENZA = (0.0, 60.0)
GRONDA = (0.5, 200.0)
AREA_MINIMA_M2 = 0.5
MAX_ESTENSIONE_M = 1000.0  # le falde di un tetto stanno vicine
STESSO_PUNTO_M = 0.02


def numero(v: Any, nome: str, minimo: float, massimo: float) -> float:
    try:
        x = math.nan if isinstance(v, bool) else float(v)
    except (TypeError, ValueError) as e:
        raise ValueError(f"{nome} non valida: {v}") from e
    if not math.isfinite(x) or not minimo <= x <= massimo:
        raise ValueError(f"{nome}: ammessa da {minimo:g} a {massimo:g}".replace(".", ","))
    return round(x, 2)


def giro_valido(v: Any) -> int:
    if v is None or v == "":
        return 0
    if isinstance(v, bool) or v not in (0, 1, 2, 3):
        raise ValueError("giro della forma: ammesso da 0 a 3 (quarti di giro)")
    return int(v)


def gronda_valida(v: Any) -> float | None:
    return None if v is None or v == "" else numero(v, "quota di gronda", *GRONDA)


def quote(anello: list, lato: int, pendenza: float, gronda: float) -> list[float]:
    """Quota (metri dal suolo) di ogni vertice sul piano della falda."""
    p = in_metri(anello)
    a, b = p[lato], p[(lato + 1) % len(p)]
    verso = 1 if sum(u[0] * v[1] - v[0] * u[1] for u, v in zip(p, p[1:] + p[:1], strict=True)) > 0 else -1
    lungo, tan = math.hypot(b[0] - a[0], b[1] - a[1]), math.tan(math.radians(pendenza))
    return [round(gronda + verso * ((b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0])) / lungo * tan, 3) for q in p]


def _falda(f: Any) -> dict:
    grezzo = f.get("anello") if isinstance(f, dict) else None
    if not isinstance(grezzo, list) or not all(isinstance(p, list | tuple) and len(p) >= 2 for p in grezzo):
        raise ValueError("vertici non validi")
    if len(grezzo) > MAX_VERTICI + 1:
        raise ValueError(f"al più {MAX_VERTICI} vertici")
    lato = f.get("lato")
    if isinstance(lato, bool) or not isinstance(lato, int) or not 0 <= lato < len(grezzo):
        raise ValueError("lato di gronda non valido")
    anello: list[list[float]] = []
    for k, p in enumerate(grezzo):
        try:
            x, y = float(p[0]), float(p[1])
        except (TypeError, ValueError) as e:
            raise ValueError("coordinate non valide") from e
        if not (ITALIA[0] <= x <= ITALIA[2] and ITALIA[1] <= y <= ITALIA[3]):
            raise ValueError("coordinate fuori dall'Italia")
        v = [round(x, 8), round(y, 8)]
        if not anello or distanza(anello[-1], v) > STESSO_PUNTO_M:
            anello.append(v)
        if k == lato:  # i vertici ripetuti si tolgono: il lato si ritrova dal suo primo vertice
            inizio = len(anello) - 1
    while len(anello) > 1 and distanza(anello[0], anello[-1]) <= STESSO_PUNTO_M:  # anello chiuso
        anello.pop()
    if len(anello) < 3:
        raise ValueError("servono almeno 3 vertici distinti")
    if len(anello) > MAX_VERTICI:
        raise ValueError(f"al più {MAX_VERTICI} vertici")
    inizio %= len(anello)
    if any(distanza(anello[0], v) > MAX_ESTENSIONE_M for v in anello):
        raise ValueError("vertici troppo lontani fra loro")
    if not semplice(in_metri(anello)):
        raise ValueError("i lati si incrociano")
    if area(anello) < AREA_MINIMA_M2:
        raise ValueError("falda troppo piccola")
    pendenza, gronda = numero(f.get("pendenza"), "pendenza", *PENDENZA), numero(f.get("gronda"), "quota di gronda", *GRONDA)
    z = quote(anello, inizio, pendenza, gronda)
    if min(z) < 0 or max(z) > 2 * GRONDA[1]:
        raise ValueError("con questo lato di gronda una parte della falda finisce sotto terra o troppo in alto")
    return {"anello": [[*v, q] for v, q in zip(anello, z, strict=True)], "lato": inizio, "pendenza": pendenza, "gronda": gronda}


def valida_falde(falde: Any) -> list[dict]:
    """Falde pulite, con le quote dei vertici ricalcolate; ValueError con il motivo."""
    if not isinstance(falde, list) or not falde:
        raise ValueError("disegna almeno una falda")
    if len(falde) > MAX_FALDE:
        raise ValueError(f"al più {MAX_FALDE} falde per tetto")
    pulite = []
    for n, f in enumerate(falde, 1):
        try:
            pulite.append(_falda(f))
        except ValueError as e:
            raise ValueError(f"falda {n}: {e}") from e
        if distanza(pulite[0]["anello"][0], pulite[-1]["anello"][0]) > MAX_ESTENSIONE_M:
            raise ValueError(f"falda {n}: troppo lontana dalle altre")
    return pulite


def pendenza_media(falde: list[dict]) -> float:
    """Pendenza media pesata sull'area in pianta, da 5 a 60 gradi: l'inclinazione scritta con le falde a mano, quella che
    usa chi legge solo forma e inclinazione (EuGEnio)."""
    aree = [area([v[:2] for v in f["anello"]]) for f in falde]
    return round(min(60.0, max(5.0, sum(a * f["pendenza"] for a, f in zip(aree, falde, strict=True)) / sum(aree))), 1)
