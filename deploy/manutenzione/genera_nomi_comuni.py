#!/usr/bin/env python3
"""Genera frontend/src/web/mappa3d/dati/comuni_nomi.json: un punto per comune (dove scriverne il nome
sulla mappa del Patrimonio) con la popolazione, per lo strato «Nomi dei comuni» (01/12/2026).

    python3 deploy/manutenzione/genera_nomi_comuni.py comuni.json

- punti: x, y di ciascun comune nei file dei confini già presenti (dati/mappa/01.json … 20.json, ISTAT
  2026 via EuGEnio, CC BY 4.0), riportati in WGS84 con la stessa trasformazione di confini_gl.js;
- popolazione: comuni.json di https://github.com/matteocontrini/comuni-json (dati ISTAT, censimento
  2011), unito per codice ISTAT e, per i comuni nati da fusioni dopo il 2011, per nome; se manca
  resta 0 (il nome compare solo agli zoom maggiori).

Uscita: {"fonte": ..., "comuni": [[lon, lat, nome, abitanti], ...]} ordinata per abitanti decrescenti
(la mappa dà la precedenza ai comuni più grandi quando i nomi si sovrappongono)."""

import json
import math
import sys
import unicodedata
from pathlib import Path

CARTELLA = Path(__file__).resolve().parents[2] / "frontend/src/web/mappa3d/dati"
S, AX, AY = 0.0010012596459353985, -313.67365575107954, 5226.851664605516
A, F, K0, L0 = 6378137, 1 / 298.257223563, 0.9996, math.radians(9)
E2 = F * (2 - F)
EP2 = E2 / (1 - E2)


def utm_lonlat(e: float, n: float) -> tuple[float, float]:
    """UTM 32N → lon, lat (inversa di Gauss–Krüger, come utmLonlat di confini_gl.js)."""
    x, m = e - 500000, n / K0
    mu = m / (A * (1 - E2 / 4 - 3 * E2**2 / 64 - 5 * E2**3 / 256))
    e1 = (1 - math.sqrt(1 - E2)) / (1 + math.sqrt(1 - E2))
    f1 = (mu + (3 * e1 / 2 - 27 * e1**3 / 32) * math.sin(2 * mu) + (21 * e1**2 / 16 - 55 * e1**4 / 32) * math.sin(4 * mu)
          + (151 * e1**3 / 96) * math.sin(6 * mu) + (1097 * e1**4 / 512) * math.sin(8 * mu))
    s, c, t = math.sin(f1), math.cos(f1), math.tan(f1)
    c1, t1 = EP2 * c * c, t * t
    n1 = A / math.sqrt(1 - E2 * s * s)
    r1 = A * (1 - E2) / (1 - E2 * s * s) ** 1.5
    d = x / (n1 * K0)
    lat = f1 - (n1 * t / r1) * (d * d / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 * c1 - 9 * EP2) * d**4 / 24
                                + (61 + 90 * t1 + 298 * c1 + 45 * t1 * t1 - 252 * EP2 - 3 * c1 * c1) * d**6 / 720)
    lon = L0 + (d - (1 + 2 * t1 + c1) * d**3 / 6
                + (5 - 2 * c1 + 28 * t1 - 3 * c1 * c1 + 8 * EP2 + 24 * t1 * t1) * d**5 / 120) / c
    return math.degrees(lon), math.degrees(lat)


def chiave(nome: str) -> str:
    t = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    return "".join(ch for ch in t if ch.isalnum())


def main(percorso_popolazione: str) -> None:
    pop = json.loads(Path(percorso_popolazione).read_text(encoding="utf-8"))
    per_codice = {c["codice"]: int(c.get("popolazione") or 0) for c in pop}
    per_nome = {(c["regione"]["codice"], chiave(c["nome"])): int(c.get("popolazione") or 0) for c in pop}
    uscita, senza = [], []
    for k in range(1, 21):
        reg = f"{k:02d}"
        dati = json.loads((CARTELLA / "mappa" / f"{reg}.json").read_text(encoding="utf-8"))
        for c in dati.get("comuni", []):
            if c.get("x") is None or c.get("y") is None:
                continue
            lon, lat = utm_lonlat((c["x"] - AX) / S, (AY - c["y"]) / S)
            ab = per_codice.get(c["istat"])
            if ab is None:
                ab = per_nome.get((reg, chiave(c["nome"])))
            if ab is None:
                senza.append(c["nome"])
                ab = 0
            uscita.append([round(lon, 5), round(lat, 5), c["nome"], ab])
    uscita.sort(key=lambda r: -r[3])
    (CARTELLA / "comuni_nomi.json").write_text(json.dumps({
        "fonte": "Punti: ISTAT, confini 2026 (generalizzati), CC BY 4.0; abitanti: ISTAT, censimento 2011 "
                 "(via github.com/matteocontrini/comuni-json)",
        "comuni": uscita,
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(uscita)} comuni, {sum(r[3] >= 10000 for r in uscita)} sopra i 10.000 abitanti, "
          f"{len(senza)} senza popolazione: {', '.join(senza[:20])}{' …' if len(senza) > 20 else ''}")


if __name__ == "__main__":
    main(sys.argv[1])
