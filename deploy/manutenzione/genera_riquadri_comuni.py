"""Genera common/patrimonio/dati/riquadri_comuni.json (22/12/2026): per ogni comune italiano (codice ISTAT) il
riquadro [ovest, sud, est, nord] in gradi, la sigla della provincia e il codice della regione, dai confini ISTAT
generalizzati già nell'app (frontend/src/web/mappa3d/dati/mappa/01.json … 20.json: ISTAT, Confini delle unità
amministrative a fini statistici 2026, CC BY 4.0, via EuGEnio). Servono alla ricerca delle particelle del catasto a
riquadri (common/patrimonio/catasto_ricerca.py) e ai filtri per regione di Identifica. Precisione dei confini
generalizzati ≈ 100 m: il riquadro si allarga di 0,01° per lato.

Uso: python3 deploy/manutenzione/genera_riquadri_comuni.py
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
DATI = RADICE / "frontend/src/web/mappa3d/dati/mappa"
USCITA = RADICE / "common/patrimonio/dati/riquadri_comuni.json"

# stessa trasformazione di confini_gl.js: svg = S·E + AX, −S·N + AY (UTM 32N), poi Gauss–Krüger inversa
S, AX, AY = 0.0010012596459353985, -313.67365575107954, 5226.851664605516
A, F = 6378137.0, 1 / 298.257223563
E2 = F * (2 - F)
EP2 = E2 / (1 - E2)
K0, L0 = 0.9996, 9 * math.pi / 180
MARGINE = 0.01


def utm_lonlat(e: float, n: float) -> tuple[float, float]:
    x = e - 500000
    m = n / K0
    mu = m / (A * (1 - E2 / 4 - 3 * E2 ** 2 / 64 - 5 * E2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - E2)) / (1 + math.sqrt(1 - E2))
    f1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
          + (151 * e1 ** 3 / 96) * math.sin(6 * mu) + (1097 * e1 ** 4 / 512) * math.sin(8 * mu))
    s, c, t = math.sin(f1), math.cos(f1), math.tan(f1)
    c1, t1 = EP2 * c * c, t * t
    n1 = A / math.sqrt(1 - E2 * s * s)
    r1 = A * (1 - E2) / (1 - E2 * s * s) ** 1.5
    d = x / (n1 * K0)
    lat = f1 - (n1 * t / r1) * (d * d / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 * c1 - 9 * EP2) * d ** 4 / 24
                                + (61 + 90 * t1 + 298 * c1 + 45 * t1 * t1 - 252 * EP2 - 3 * c1 * c1) * d ** 6 / 720)
    lon = L0 + (d - (1 + 2 * t1 + c1) * d ** 3 / 6 + (5 - 2 * c1 + 28 * t1 - 3 * c1 * c1 + 8 * EP2 + 24 * t1 * t1) * d ** 5 / 120) / c
    return math.degrees(lon), math.degrees(lat)


def riquadro(d: str) -> list[float]:
    xs, ys = [], []
    for x, y in re.findall(r"(-?[\d.]+),(-?[\d.]+)", d):
        lon, lat = utm_lonlat((float(x) - AX) / S, (AY - float(y)) / S)
        xs.append(lon)
        ys.append(lat)
    return [round(min(xs) - MARGINE, 4), round(min(ys) - MARGINE, 4), round(max(xs) + MARGINE, 4), round(max(ys) + MARGINE, 4)]


def main() -> None:
    comuni, regioni = {}, {}
    for f in sorted(DATI.glob("[0-2][0-9].json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        regioni[r["regione"]] = r["nome"]
        for c in r["comuni"]:
            comuni[c["istat"]] = riquadro(c["d"]) + [c.get("prov") or "", r["regione"]]
    USCITA.parent.mkdir(parents=True, exist_ok=True)
    USCITA.write_text(json.dumps({"fonte": "ISTAT, Confini delle unità amministrative a fini statistici 2026 "
                                           "(generalizzati), CC BY 4.0; riquadri allargati di 0,01°",
                                  "formato": "istat: [ovest, sud, est, nord, sigla provincia, codice regione]",
                                  "regioni": regioni, "comuni": comuni}, ensure_ascii=False, separators=(",", ":")),
                      encoding="utf-8")
    print(f"{len(comuni)} comuni, {len(regioni)} regioni → {USCITA}")


if __name__ == "__main__":
    main()
