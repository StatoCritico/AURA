#!/usr/bin/env python3
"""Icone disegnate per AURA dove il carattere Material non ne ha una adatta (25/12/2026).

Scrive il carattere `src/assets/fonts/IconeAura.ttf` (usato da `lib/ui/icone_aura.dart`). Griglia 24 x 24 come le icone Material, y verso il basso. Serve fonttools:

    pip install fonttools && python frontend/icone/genera.py
"""

from __future__ import annotations

import math
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

RADICE = Path(__file__).resolve().parents[2]
UNITA = 40  # unità del carattere per punto della griglia: 960 in tutto
Punto = tuple[float, float]


def orario(p: list[Punto]) -> list[Punto]:
    """Tutti i pezzi girano nello stesso verso: dove si sovrappongono restano pieni."""
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, [*p[1:], p[0]], strict=True))
    return p if area > 0 else p[::-1]


def punto(c: Punto, r: float) -> list[list[Punto]]:
    return [orario([(c[0] + r * math.cos(a * math.pi / 12), c[1] + r * math.sin(a * math.pi / 12)) for a in range(24)])]


def freccia(a: Punto, b: Punto, *, doppia: bool = False, spessore: float = 1.7, punta: float = 3.4) -> list[list[Punto]]:
    """Asta da [a] a [b] con la punta in b (e in a se è doppia)."""
    lunga = math.dist(a, b)
    u = ((b[0] - a[0]) / lunga, (b[1] - a[1]) / lunga)
    n = (-u[1], u[0])

    def p(t: float, s: float) -> Punto:
        return a[0] + u[0] * t + n[0] * s, a[1] + u[1] * t + n[1] * s

    m, mezza = spessore / 2, punta * 0.72
    da, fino = (punta * 0.8 if doppia else 0), lunga - punta * 0.8
    pezzi = [[p(da, -m), p(fino, -m), p(fino, m), p(da, m)], [p(lunga, 0), p(lunga - punta, mezza), p(lunga - punta, -mezza)]]
    if doppia:
        pezzi.append([p(0, 0), p(punta, mezza), p(punta, -mezza)])
    return [orario(x) for x in pezzi]


def fra(a: Punto, b: Punto, margine: float) -> tuple[Punto, Punto]:
    """Il tratto fra due punti senza toccarli."""
    k = margine / math.dist(a, b)
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k), (b[0] - (b[0] - a[0]) * k, b[1] - (b[1] - a[1]) * k)


def rettangolo(x1: float, y1: float, x2: float, y2: float, smusso: float = 0) -> list[Punto]:
    """Rettangolo pieno, con gli angoli tagliati di [smusso]."""
    k = smusso
    p = [(x1 + k, y1), (x2 - k, y1), (x2, y1 + k), (x2, y2 - k), (x2 - k, y2), (x1 + k, y2), (x1, y2 - k), (x1, y1 + k)]
    return orario([q for i, q in enumerate(p) if k or i % 2 == 0])


ORIGINE = (4.4, 12.0)
CER = ((12.0, 4.4), (4.0, 18.8), (20.0, 18.8))
ICONE = {
    # Procedimento → Collegamenti: frecce che escono verso destra da un punto
    "aura_collegamenti": [*punto(ORIGINE, 2.6), *freccia(ORIGINE, (21.0, 4.0)), *freccia(ORIGINE, (22.0, 12.0)), *freccia(ORIGINE, (21.0, 20.0))],
    # Energia → CER: tre punti a triangolo con frecce nei due versi
    "aura_cer": [x for c in CER for x in punto(c, 2.5)]
                + [x for a, b in ((CER[0], CER[1]), (CER[1], CER[2]), (CER[2], CER[0])) for x in freccia(*fra(a, b, 3.3), doppia=True, spessore=1.6, punta=3.2)],
    # Chat AI: walkie-talkie con antenna, manopola, schermo e altoparlante
    "aura_walkie_talkie": [
        rettangolo(7.4, 1.6, 9.4, 8.4, 0.5), rettangolo(13.4, 5.6, 16.2, 8.4, 0.5),  # antenna e manopola
        rettangolo(6.0, 7.6, 18.0, 9.4, 0.8), rettangolo(6.0, 20.6, 18.0, 22.4, 0.8), rettangolo(6.0, 8.2, 7.8, 21.8), rettangolo(16.2, 8.2, 18.0, 21.8),
        rettangolo(9.2, 10.8, 14.8, 13.6, 0.3), *(rettangolo(9.2, y, 14.8, y + 1.1) for y in (15.0, 16.9, 18.8)),
    ],
}  # fmt: skip


def carattere() -> None:
    nomi = [".notdef", *ICONE]
    glifi = {".notdef": TTGlyphPen(None).glyph()}
    for nome, pezzi in ICONE.items():
        pen = TTGlyphPen(None)
        for pezzo in pezzi:
            punti = [(round(x * UNITA), round((24 - y) * UNITA)) for x, y in pezzo]
            pen.moveTo(punti[0])
            for q in punti[1:]:
                pen.lineTo(q)
            pen.closePath()
        glifi[nome] = pen.glyph()
    f = FontBuilder(24 * UNITA, isTTF=True)
    f.setupGlyphOrder(nomi)
    f.setupCharacterMap({0xE000 + i: nome for i, nome in enumerate(ICONE)})
    f.setupGlyf(glifi)
    f.setupHorizontalMetrics({n: (24 * UNITA, getattr(glifi[n], "xMin", 0) or 0) for n in nomi})
    f.setupHorizontalHeader(ascent=24 * UNITA, descent=0)
    f.setupNameTable({"familyName": "IconeAura", "styleName": "Regular"})
    f.setupOS2(sTypoAscender=24 * UNITA, sTypoDescender=0, usWinAscent=24 * UNITA, usWinDescent=0)
    f.setupPost()
    f.font["head"].created = f.font["head"].modified = 3849465600  # data fissa: stesso file a ogni giro
    f.font.recalcTimestamp = False
    f.save(RADICE / "frontend/src/assets/fonts/IconeAura.ttf")


if __name__ == "__main__":
    carattere()
