#!/usr/bin/env python3
"""Icone disegnate per AURA dove il carattere Material non ne ha una adatta (25/12/2026), e simboli che mancano a Roboto (26/12/2026).

Scrive i caratteri `src/assets/fonts/IconeAura.ttf` (usato da `lib/ui/icone_aura.dart`) e `SimboliAura.ttf` (riserva di Roboto in
`temaApp`: frecce, spunte... Senza, Flutter li cerca su un sito di Google, che la CSP non lascia raggiungere: al loro posto un
rettangolo). Griglia 24 x 24 come le icone Material, y verso il basso. Serve fonttools:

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


def tratto(a: Punto, b: Punto, spessore: float = 2.0) -> list[list[Punto]]:
    """Segmento con le estremità squadrate."""
    lunga = math.dist(a, b)
    n = (-(b[1] - a[1]) / lunga * spessore / 2, (b[0] - a[0]) / lunga * spessore / 2)
    return [orario([(a[0] - n[0], a[1] - n[1]), (b[0] - n[0], b[1] - n[1]), (b[0] + n[0], b[1] + n[1]), (a[0] + n[0], a[1] + n[1])])]


def giro(c: Punto, raggi: tuple[float, ...], n: int, da: float = -math.pi / 2) -> list[Punto]:
    """[n] punti intorno a [c], con i raggi a turno."""
    return [(c[0] + raggi[i % len(raggi)] * math.cos(da + i * math.tau / n), c[1] + raggi[i % len(raggi)] * math.sin(da + i * math.tau / n)) for i in range(n)]


def contorno(p: list[Punto], spessore: float) -> list[list[Punto]]:
    return [x for a, b in zip(p, [*p[1:], p[0]], strict=True) for x in tratto(a, b, spessore)]


# la riga di base del testo è a y = 18, le maiuscole arrivano a y = 1: i simboli stanno nel mezzo delle minuscole
BASE = 18
M = 11.2
CENTRO = (11.0, 10.4)
SIMBOLI = {
    "→": freccia((1.5, M), (20.5, M), punta=5.2), "←": freccia((20.5, M), (1.5, M), punta=5.2), "↔": freccia((0.8, M), (21.2, M), doppia=True, punta=4.8),
    "↑": freccia((11, 18.5), (11, 2), punta=5.2), "↓": freccia((11, 2), (11, 18.5), punta=5.2),
    "↳": [rettangolo(3.2, 2.5, 4.9, 13), *freccia((3.2, 12.2), (20, 12.2), punta=5.2)],
    "✓": [*tratto((3, 10.6), (8.2, 16.2), 2.3), *tratto((7.4, 16.2), (18.6, 4), 2.3)], "✗": [*tratto((4, 4), (18, 17), 2.3), *tratto((18, 4), (4, 17), 2.3)],
    "★": [orario(giro(CENTRO, (9.8, 3.9), 10))], "●": punto(CENTRO, 5.6), "○": contorno(giro(CENTRO, (5.2,), 24), 1.4),
    "■": [rettangolo(4, 3.6, 18, 17.6)], "▾": [orario([(5.5, 8), (16.5, 8), (11, 14.4)])], "▸": [orario([(8, 5.5), (8, 16.5), (14.4, 11)])],
    "⚠": [*contorno([(11, 2.6), (20, 17.2), (2, 17.2)], 1.7), rettangolo(10.1, 7.4, 11.9, 12.6), *punto((11, 14.7), 1.1)],
    "⚙": [*contorno(giro(CENTRO, (5.2,), 24), 2.6), *(x for a, b in zip(giro(CENTRO, (5.6,), 8), giro(CENTRO, (8.9,), 8), strict=True) for x in tratto(a, b, 2.9))],
}  # fmt: skip


def carattere(famiglia: str, disegni: dict[str, list[list[Punto]]], codici: dict[int, str], *, base: float, larga: float, ascesa: float, discesa: float) -> None:
    nomi = [".notdef", *disegni]
    glifi = {".notdef": TTGlyphPen(None).glyph()}
    for nome, pezzi in disegni.items():
        pen = TTGlyphPen(None)
        for pezzo in pezzi:
            punti = [(round(x * UNITA), round((base - y) * UNITA)) for x, y in pezzo]
            pen.moveTo(punti[0])
            for q in punti[1:]:
                pen.lineTo(q)
            pen.closePath()
        glifi[nome] = pen.glyph()
    alto, basso = round(ascesa * UNITA), round(discesa * UNITA)
    f = FontBuilder(24 * UNITA, isTTF=True)
    f.setupGlyphOrder(nomi)
    f.setupCharacterMap(codici)
    f.setupGlyf(glifi)
    f.setupHorizontalMetrics({n: (round(larga * UNITA), getattr(glifi[n], "xMin", 0) or 0) for n in nomi})
    f.setupHorizontalHeader(ascent=alto, descent=-basso)
    f.setupNameTable({"familyName": famiglia, "styleName": "Regular"})
    f.setupOS2(sTypoAscender=alto, sTypoDescender=-basso, usWinAscent=alto, usWinDescent=basso)
    f.setupPost()
    f.font["head"].created = f.font["head"].modified = 3849465600  # data fissa: stesso file a ogni giro
    f.font.recalcTimestamp = False
    f.save(RADICE / f"frontend/src/assets/fonts/{famiglia}.ttf")


if __name__ == "__main__":
    carattere("IconeAura", ICONE, {0xE000 + i: nome for i, nome in enumerate(ICONE)}, base=24, larga=24, ascesa=24, discesa=0)
    # stesse proporzioni di Roboto (ascesa e discesa), così la riga non cambia altezza
    simboli = {f"uni{ord(c):04X}": d for c, d in SIMBOLI.items()}
    carattere("SimboliAura", simboli, {ord(c): f"uni{ord(c):04X}" for c in SIMBOLI}, base=BASE, larga=22, ascesa=22.27, discesa=5.86)
