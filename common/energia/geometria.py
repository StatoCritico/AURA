"""Energia – geometria degli impianti di produzione sulla mappa (23/12/2026): controlli, aree e potenza indicativa.

Contratto della colonna `energia_impianti.geometria` (JSON):
- fotovoltaico e solare termico: {"tipo": "superfici", "superfici": [{"anello": [[lon, lat], …], "quota_m",
  "altezza_m", "posa", "inclinazione", "azimut", "area_m2", "area_moduli_m2"}], "area_m2", "area_moduli_m2"};
- cogenerazione e gli altri: {"tipo": "punto", "lon", "lat", "livello": interrato | terra | copertura, "quota_m"}.

`quota_m` = metri dal suolo del piano d'appoggio (il tetto; 0 a terra e per le pensiline); `altezza_m` = metri dal
piano d'appoggio al filo dei moduli, al bordo più basso se sono inclinati (per la pensilina la sua altezza libera).
L'anello si salva aperto (senza ripetere il primo vertice).

`posa` (un impianto può averne più d'una): `piano` = moduli orizzontali sul tetto piano, o il piano unico della
pensilina (0-20°); `aderente` = complanare alla falda; `file` = file inclinate su supporti, a terra o sul tetto piano.
`azimut` = verso in cui scendono i moduli (0 nord, 90 est, 180 sud). Se `posa` manca (disegni vecchi) vale `posa_di`.

Aree, sempre calcolate dal server: `area_m2` è **in pianta**; `area_moduli_m2` è quella vera dei moduli.
Le stesse formule sono in frontend/src/web/mappa3d/aura_fv.js e in frontend/src/lib/ui/energia/fv_calcoli.dart; i tre
calcoli si provano sugli stessi casi (frontend/src/test/dati/fv_posa.json).
"""

from __future__ import annotations

import json
import math
from typing import Any

TIPI_SUPERFICIE = ("Fotovoltaico", "Solare termico")
TIPOLOGIE = ("tetto", "terra", "pensilina")
LIVELLI = ("interrato", "terra", "copertura")
MAX_SUPERFICI, MAX_VERTICI = 20, 200
MAX_DISTANZA_M = 2000.0
AREA_MINIMA_M2 = 1.0
ITALIA = (6.6, 35.4, 18.6, 47.1)  # ovest, sud, est, nord
QUOTA = (0.0, 200.0)
# altezza dei moduli sul piano d'appoggio: predefinita e intervallo ammesso
ALTEZZA = {"tetto": (0.3, 0.05, 5.0), "terra": (0.8, 0.1, 5.0), "pensilina": (3.0, 2.5, 5.0)}
ALTEZZA_ADERENTE = 0.15
POSE = {"tetto": ("piano", "aderente", "file"), "terra": ("file",), "pensilina": ("piano",)}
INCLINAZIONE_MASSIMA = {"piano": 20, "aderente": 80, "file": 60}
FILE_INCLINAZIONE, FILE_AZIMUT = 30.0, 180.0  # predefinite delle file: 30° verso sud
MODULO_M = 2.3  # lunghezza del modulo lungo la pendenza
DISTACCO_FILE_M = 0.5  # spazio minimo fra due file (passaggio)
DECLINAZIONE = 23.44  # solstizio d'inverno
# kWp per m² (ufficio, 23/12/2026): di moduli, o in pianta per le file (comprende le distanze)
DENSITA, DENSITA_FILE = 0.2, 0.1


class GeometriaNonValida(ValueError):
    """Geometria rifiutata (messaggio per l'utente)."""


def forma(tipo: str | None) -> str:
    """Come si disegna un tipo di impianto: `superfici` o `punto`."""
    return "superfici" if tipo in TIPI_SUPERFICIE else "punto"


def leggi(valore: Any) -> dict | None:
    """Geometria salvata: oggetto JSON, o testo se la colonna non è di tipo JSON; None se manca o non si legge."""
    if isinstance(valore, str):
        try:
            valore = json.loads(valore)
        except ValueError:
            return None
    return valore if isinstance(valore, dict) and valore.get("tipo") in ("superfici", "punto") else None


# --------------------------------------------------------------------------- misure

def metri_per_grado(lat: float) -> tuple[float, float]:
    """(metri per grado di longitudine, di latitudine) sull'ellissoide WGS84."""
    f = math.radians(lat)
    return (111412.84 * math.cos(f) - 93.5 * math.cos(3 * f) + 0.118 * math.cos(5 * f),
            111132.92 - 559.82 * math.cos(2 * f) + 1.175 * math.cos(4 * f) - 0.0023 * math.cos(6 * f))


def in_metri(anello: list, origine: list | None = None) -> list[tuple[float, float]]:
    lon0, lat0 = origine or anello[0]
    kx, ky = metri_per_grado(lat0)
    return [((p[0] - lon0) * kx, (p[1] - lat0) * ky) for p in anello]


def area(anello: list) -> float:
    """Area in pianta (m²) di un anello in gradi."""
    p = in_metri(anello)
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1], strict=True))) / 2


def posa_di(s: dict, tipologia: str | None) -> str:
    """Posa di una superficie; nei disegni che non la indicano: a terra file, pensilina piano, sul tetto aderente se
    c'è l'inclinazione."""
    if tipologia == "terra":
        return "file"
    if tipologia == "pensilina":
        return "piano"
    posa = s.get("posa")
    if posa in POSE["tetto"]:
        return "file" if posa == "piano" and (s.get("inclinazione") or 0) > 0 else posa
    return "aderente" if (s.get("inclinazione") or 0) > 0 else "piano"


def passo_file(inclinazione: float, azimut: float, lat: float) -> tuple[float, float]:
    """(profondità in pianta di una fila, passo fra le file) in metri: a mezzogiorno del solstizio d'inverno nessuna
    fila fa ombra alla successiva. L'ombra cade verso nord: conta la sua parte perpendicolare alle file."""
    b, sole = math.radians(inclinazione), math.radians(max(5.0, 90 - abs(lat) - DECLINAZIONE))
    profonda = MODULO_M * math.cos(b)
    ombra = MODULO_M * math.sin(b) / math.tan(sole) * math.cos(math.radians(azimut - FILE_AZIMUT))
    # file rivolte a nord: l'ombra cade prima sulla fila stessa
    return profonda, profonda + max(DISTACCO_FILE_M, ombra if ombra >= 0 else -ombra - profonda)


def _taglia(p: list[tuple[float, float]], d: tuple[float, float], da: float, a: float) -> list[tuple[float, float]]:
    """Parte del poligono con `da` <= p·d <= `a` (Sutherland-Hodgman: l'area è esatta anche se è concavo)."""
    for limite, segno in ((da, 1), (a, -1)):
        q, fuori = p, []
        for v, w in zip(q, q[1:] + q[:1], strict=True):
            x, y = ((v[0] * d[0] + v[1] * d[1]) - limite) * segno, ((w[0] * d[0] + w[1] * d[1]) - limite) * segno
            if x >= 0:
                fuori.append(v)
            if (x > 0 > y) or (x < 0 < y):
                t = x / (x - y)
                fuori.append((v[0] + (w[0] - v[0]) * t, v[1] + (w[1] - v[1]) * t))
        p = fuori
        if len(p) < 3:
            return []
    return p


def file_moduli(p: list[tuple[float, float]], inclinazione: float, azimut: float, lat: float) -> list[tuple[float, float]]:
    """Le file nel poligono (metri): intervalli lungo la direzione dell'azimut, dal bordo più a valle, solo intere (se
    non ce ne sta nemmeno una, una tagliata)."""
    d = (math.sin(math.radians(azimut)), math.cos(math.radians(azimut)))
    s = [v[0] * d[0] + v[1] * d[1] for v in p]
    profonda, passo = passo_file(inclinazione, azimut, lat)
    n = max(1, math.floor((max(s) - min(s) - profonda) / passo + 1e-6) + 1)
    return [(max(s) - k * passo - profonda, max(s) - k * passo) for k in range(n)]


def area_moduli(anello: list, posa: str, inclinazione: float | None, azimut: float | None) -> float:
    """Superficie vera dei moduli (m²): in pianta se orizzontali, ÷ cos(inclinazione) sul piano inclinato, somma delle
    strisce per le file."""
    b = FILE_INCLINAZIONE if inclinazione is None and posa == "file" else inclinazione or 0.0
    if posa != "file":
        return area(anello) / math.cos(math.radians(b))
    p, az = in_metri(anello), FILE_AZIMUT if azimut is None else azimut
    d = (math.sin(math.radians(az)), math.cos(math.radians(az)))
    totale = 0.0
    for da, a in file_moduli(p, b, az, anello[0][1]):
        q = _taglia(p, d, da, a)
        totale += abs(sum(v[0] * w[1] - w[0] * v[1] for v, w in zip(q, q[1:] + q[:1], strict=True))) / 2
    return totale / math.cos(math.radians(b))


def stima_kw(geometria: dict | None, tipo: str | None, tipologia: str | None) -> float | None:
    """Potenza indicativa (kWp) di un fotovoltaico disegnato; None per gli altri impianti. Predefinita della finestra
    di conferma: in archivio va solo il valore confermato dall'utente."""
    if tipo != "Fotovoltaico" or not geometria or geometria.get("tipo") != "superfici":
        return None
    kw = 0.0
    for s in geometria.get("superfici") or []:
        posa = posa_di(s, tipologia)
        kw += area(s["anello"]) * DENSITA_FILE if posa == "file" else (
            area_moduli(s["anello"], posa, s.get("inclinazione"), s.get("azimut")) * DENSITA)  # fmt: skip
    return round(kw, 1)


def distanza(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Metri fra due punti (lon, lat) vicini."""
    kx, ky = metri_per_grado((a[1] + b[1]) / 2)
    return math.hypot((b[0] - a[0]) * kx, (b[1] - a[1]) * ky)


def _verso(a, b, c) -> int:
    v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return 0 if abs(v) < 1e-6 else (1 if v > 0 else -1)


def _fra(a, b, p) -> bool:
    return all(min(a[k], b[k]) - 1e-6 <= p[k] <= max(a[k], b[k]) + 1e-6 for k in (0, 1))


def _si_toccano(a, b, c, d) -> bool:
    """I segmenti ab e cd (metri) si incrociano o si toccano."""
    if any(max(a[k], b[k]) + 1e-6 < min(c[k], d[k]) or max(c[k], d[k]) + 1e-6 < min(a[k], b[k]) for k in (0, 1)):
        return False
    v1, v2, v3, v4 = _verso(a, b, c), _verso(a, b, d), _verso(c, d, a), _verso(c, d, b)
    if v1 * v2 < 0 and v3 * v4 < 0:
        return True
    return any(v == 0 and _fra(x, y, p) for v, x, y, p in ((v1, a, b, c), (v2, a, b, d), (v3, c, d, a), (v4, c, d, b)))


def semplice(p: list[tuple[float, float]]) -> bool:
    """Il poligono (metri, aperto) non si incrocia né si ripiega su sé stesso."""
    n = len(p)
    for i in range(n):
        a, b, c = p[i], p[(i + 1) % n], p[(i + 2) % n]
        # lati consecutivi: non devono tornare indietro sulla stessa retta
        if _verso(a, b, c) == 0 and (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < 0:
            return False
        for j in range(i + 2, n):
            if (j + 1) % n != i and _si_toccano(a, b, p[j], p[(j + 1) % n]):
                return False
    return True


def _dentro(q: tuple[float, float], p: list[tuple[float, float]]) -> bool:
    d = False
    for a, b in zip(p, p[-1:] + p[:-1], strict=True):
        if (a[1] > q[1]) != (b[1] > q[1]) and q[0] < (b[0] - a[0]) * (q[1] - a[1]) / (b[1] - a[1]) + a[0]:
            d = not d
    return d


def _interno(p: list[tuple[float, float]]) -> tuple[float, float]:
    """Un punto dentro il poligono (anche concavo): a metà dei primi due lati tagliati da una retta orizzontale."""
    quote = sorted({v[1] for v in p})
    y = max(((quote[i + 1] - quote[i], (quote[i] + quote[i + 1]) / 2) for i in range(len(quote) - 1)), default=(0, p[0][1]))[1]
    x = sorted(a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) for a, b in zip(p, p[1:] + p[:1], strict=True) if (a[1] > y) != (b[1] > y))
    return ((x[0] + x[1]) / 2, y) if len(x) > 1 else p[0]


def _si_sovrappongono(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> bool:
    """Due superfici hanno una parte in comune (il solo contatto lungo un lato non conta)."""
    if any(max(v[k] for v in x) <= min(v[k] for v in y) for k in (0, 1) for x, y in ((a, b), (b, a))):
        return False
    for i in range(len(a)):
        for j in range(len(b)):
            p, q, r, s = a[i], a[(i + 1) % len(a)], b[j], b[(j + 1) % len(b)]
            if _verso(p, q, r) * _verso(p, q, s) < 0 and _verso(r, s, p) * _verso(r, s, q) < 0:
                return True
    return _dentro(_interno(a), b) or _dentro(_interno(b), a)


# --------------------------------------------------------------------------- controlli

def _numero(v: Any, nome: str, minimo: float, massimo: float, predefinito: float | None = None) -> float | None:
    if v is None or v == "":
        return predefinito
    try:
        x = math.nan if isinstance(v, bool) else float(v)
    except (TypeError, ValueError) as e:
        raise GeometriaNonValida(f"{nome}: non è un numero") from e
    if not math.isfinite(x) or not minimo <= x <= massimo:
        raise GeometriaNonValida(f"{nome}: ammesso da {minimo:g} a {massimo:g}".replace(".", ","))
    return round(x, 2)


def _posizione(lon: Any, lat: Any, sede: tuple[float, float] | None) -> list[float]:
    try:
        x, y = float(lon), float(lat)
    except (TypeError, ValueError) as e:
        raise GeometriaNonValida("Coordinate non valide") from e
    if not (math.isfinite(x) and math.isfinite(y) and ITALIA[0] <= x <= ITALIA[2] and ITALIA[1] <= y <= ITALIA[3]):
        raise GeometriaNonValida("Coordinate fuori dall'Italia")
    if sede is not None and distanza(sede, (x, y)) > MAX_DISTANZA_M:
        raise GeometriaNonValida("L'impianto è a più di 2 km dalla sede: controlla la posizione o la sede dell'impianto")
    return [round(x, 8), round(y, 8)]


def valida(dati: Any, *, tipo: str | None, tipologia: str | None = None,
           sede: tuple[float, float] | None = None) -> tuple[dict, list[str]]:
    """Geometria pulita (con `area_m2`) e avvisi che non impediscono di salvare. `sede` = (lon, lat) o None."""
    if not isinstance(dati, dict):
        raise GeometriaNonValida("Geometria mancante")
    attesa = forma(tipo)
    if dati.get("tipo") != attesa:
        raise GeometriaNonValida(f"Un impianto di tipo «{tipo or 'non indicato'}» si disegna come "
                                 f"{'superficie' if attesa == 'superfici' else 'punto'}")  # fmt: skip
    avvisi = [] if sede else ["La sede non ha coordinate: la distanza dell'impianto dalla sede non è stata controllata"]
    if attesa == "punto":
        lon, lat = _posizione(dati.get("lon"), dati.get("lat"), sede)
        livello = dati.get("livello") or "terra"
        if livello not in LIVELLI:
            raise GeometriaNonValida(f"Livello non valido: ammessi {', '.join(LIVELLI)}")
        # interrato: quota facoltativa sotto il suolo; a terra 0; in copertura la quota del tetto
        quota = 0.0 if livello == "terra" else _numero(
            dati.get("quota_m"), "Quota", *((-50.0, 0.0) if livello == "interrato" else QUOTA))  # fmt: skip
        if livello == "copertura" and quota is None:
            raise GeometriaNonValida("Indica la quota della copertura (metri dal suolo)")
        return {"tipo": "punto", "lon": lon, "lat": lat, "livello": livello, "quota_m": quota}, avvisi
    superfici = dati.get("superfici")
    if not isinstance(superfici, list) or not superfici:
        raise GeometriaNonValida("Disegna almeno una superficie")
    if len(superfici) > MAX_SUPERFICI:
        raise GeometriaNonValida(f"Al più {MAX_SUPERFICI} superfici per impianto")
    tipologia = tipologia or "tetto"
    predefinita, minima, massima = ALTEZZA[tipologia]
    pulite, piante, totale, totale_moduli = [], [], 0.0, 0.0
    for n, s in enumerate(superfici, 1):
        s = s if isinstance(s, dict) else {}
        grezzo = s.get("anello")
        if not isinstance(grezzo, list) or not all(isinstance(p, list | tuple) and len(p) >= 2 for p in grezzo):
            raise GeometriaNonValida(f"Superficie {n}: anello non valido")
        if len(grezzo) > MAX_VERTICI + 1:
            raise GeometriaNonValida(f"Superficie {n}: al più {MAX_VERTICI} vertici")
        try:
            anello: list[list[float]] = []
            for p in grezzo:
                v = _posizione(p[0], p[1], sede)
                if not anello or distanza(anello[-1], v) > 0.02:  # vertici ripetuti (doppio clic)
                    anello.append(v)
            while len(anello) > 1 and distanza(anello[0], anello[-1]) <= 0.02:  # anello chiuso
                anello.pop()
            if len(anello) < 3:
                raise GeometriaNonValida("servono almeno 3 vertici distinti")
            if len(anello) > MAX_VERTICI:
                raise GeometriaNonValida(f"al più {MAX_VERTICI} vertici")
            if not semplice(in_metri(anello)):
                raise GeometriaNonValida("i lati si incrociano")
            a = area(anello)
            if a < AREA_MINIMA_M2:
                raise GeometriaNonValida("area inferiore a 1 m²")
            quota = _numero(s.get("quota_m"), "quota", *QUOTA)
            if tipologia == "tetto" and quota is None:
                raise GeometriaNonValida("indica la quota del tetto (metri dal suolo)")
            if s.get("posa") and s["posa"] not in POSE[tipologia]:
                raise GeometriaNonValida(f"posa non valida: ammessa {', '.join(POSE[tipologia])}")
            inclinazione = _numero(s.get("inclinazione"), "inclinazione", 0, 90)
            azimut = _numero(s.get("azimut"), "azimut", 0, 360)
            posa = posa_di({**s, "inclinazione": inclinazione}, tipologia)
            if posa == "file":
                inclinazione = FILE_INCLINAZIONE if inclinazione is None else inclinazione
            if azimut is None and (posa == "file" or (inclinazione and posa == "piano")):
                azimut = FILE_AZIMUT
            _numero(inclinazione, "inclinazione", 0, INCLINAZIONE_MASSIMA[posa])
            if posa == "aderente" and inclinazione is None:
                avvisi.append(f"Superficie {n}: inclinazione della falda non indicata, l'area dei moduli è quella in pianta")
            moduli = area_moduli(anello, posa, inclinazione, azimut)
            pulite.append({
                "anello": anello, "quota_m": quota if tipologia == "tetto" else 0.0,
                "altezza_m": _numero(s.get("altezza_m"), "altezza", minima, massima,
                                     ALTEZZA_ADERENTE if posa == "aderente" else predefinita),
                "posa": posa, "inclinazione": inclinazione, "azimut": azimut,
                "area_m2": round(a, 1), "area_moduli_m2": round(moduli, 1)})  # fmt: skip
        except GeometriaNonValida as e:
            raise GeometriaNonValida(f"Superficie {n}: {e}") from e
        totale += a
        totale_moduli += moduli
        piante.append(in_metri(anello, pulite[0]["anello"][0]))
    # solo un avviso: con disegni enormi il confronto di ogni lato con ogni altro si salta
    n = len(piante) if sum(len(p) for p in piante) <= 800 else 0
    doppie = [f"{i + 1} e {j + 1}" for i in range(n) for j in range(i + 1, n) if _si_sovrappongono(piante[i], piante[j])]
    if doppie:
        avvisi.append(f"Superfici sovrapposte ({'; '.join(doppie[:5])}): l'area in comune è contata due volte")
    return {"tipo": "superfici", "superfici": pulite, "area_m2": round(totale, 1),
            "area_moduli_m2": round(totale_moduli, 1)}, avvisi  # fmt: skip
