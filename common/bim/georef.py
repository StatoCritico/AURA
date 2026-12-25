"""Dove sta nel mondo un modello IFC (26/12/2026, progettazione/aura_bim.md).

Serve al «Contesto» del visualizzatore: un punto del modello (l'origine, o x e y) in latitudine e longitudine, la rotazione
dell'asse Y rispetto al nord e la quota. Si legge il testo dell'IFC, che resta com'è:

  1. IfcMapConversion con un IfcProjectedCRS metrico (UTM, zone 32 e 33: WGS 84, ETRS89, RDN2008);
  2. IfcSite.RefLatitude/RefLongitude, con il nord vero del contesto geometrico.

Gauss-Boaga (EPSG 3003, 3004) e gli altri sistemi non si convertono: si dice quale sistema c'è e si parte dalla sede."""

from __future__ import annotations

import math
import mmap
import re
import zipfile
from pathlib import Path
from typing import Any

# fusi UTM ammessi: EPSG → meridiano centrale. WGS 84, ETRS89 e RDN2008 coincidono entro un metro
UTM = {32632: 9, 32633: 15, 25832: 9, 25833: 15, 7791: 9, 7792: 15, 6707: 9, 6708: 15}
MASSIMO_ZIP = 300 * 1024 * 1024
A_WGS, F_WGS = 6378137.0, 1 / 298.257223563
_ENTITA = re.compile(
    rb"#(\d+)\s*=\s*(IFCMAPCONVERSION|IFCPROJECTEDCRS|IFCSITE|IFCGEOMETRICREPRESENTATIONCONTEXT)\s*\(", re.IGNORECASE)  # fmt: skip


def _argomenti(testo: str) -> list[Any]:
    """Gli argomenti di un'entità STEP: numeri, testi, riferimenti (testo «#12»), liste, None."""
    pila: list[list[Any]] = [[]]
    i = 0
    while i < len(testo):
        c = testo[i]
        if c == "(":
            pila.append([])
        elif c == ")":
            if len(pila) == 1:
                return pila[0]
            chiusa = pila.pop()
            pila[-1].append(chiusa)
        elif c == "'":
            j = i + 1
            while (j := testo.find("'", j)) >= 0 and testo[j + 1:j + 2] == "'":
                j += 2
            if j < 0:
                break
            pila[-1].append(testo[i + 1:j].replace("''", "'"))
            i = j
        elif c in "$*":
            pila[-1].append(None)
        elif c not in ", \r\n\t":
            m = re.match(r"[^,()\s']+", testo[i:])
            p = m.group(0) if m else c
            i += len(p) - 1
            if testo[i + 1:i + 2] == "(":  # valore con il tipo, per esempio IFCLENGTHMEASURE(1.)
                pass
            else:
                try:
                    pila[-1].append(float(p))
                except ValueError:
                    pila[-1].append(p)
        i += 1
    return pila[0]


def _istruzione(dati, inizio: int) -> str:
    """Dal punto dopo la parentesi aperta fino al «;» fuori dagli apici."""
    fine, apici = inizio, False
    limite = min(len(dati), inizio + 20_000)
    while fine < limite:
        c = dati[fine:fine + 1]
        if c == b"'":
            apici = not apici
        elif c == b";" and not apici:
            break
        fine += 1
    return bytes(dati[inizio:fine]).decode("latin-1")


def _gradi(v: Any) -> float | None:
    """IfcCompoundPlaneAngleMeasure (gradi, primi, secondi, milionesimi) in gradi."""
    if not isinstance(v, list) or len(v) < 3 or not all(isinstance(x, float) for x in v):
        return None
    g = abs(v[0]) + abs(v[1]) / 60 + (abs(v[2]) + (abs(v[3]) / 1e6 if len(v) > 3 else 0)) / 3600
    return -g if any(x < 0 for x in v) else g


def da_utm(est: float, nord: float, meridiano: float) -> tuple[float, float, float]:
    """(latitudine, longitudine, convergenza in gradi) da coordinate UTM nord (serie di Krüger, errore sotto il millimetro)."""
    n = F_WGS / (2 - F_WGS)
    a = A_WGS / (1 + n) * (1 + n**2 / 4 + n**4 / 64)
    beta = (n / 2 - 2 * n**2 / 3 + 37 * n**3 / 96, n**2 / 48 + n**3 / 15, 17 * n**3 / 480)
    delta = (2 * n - 2 * n**2 / 3 - 2 * n**3, 7 * n**2 / 3 - 8 * n**3 / 5, 56 * n**3 / 15)
    xi, eta = nord / (0.9996 * a), (est - 500_000) / (0.9996 * a)
    xi1 = xi - sum(b * math.sin(2 * j * xi) * math.cosh(2 * j * eta) for j, b in enumerate(beta, 1))
    eta1 = eta - sum(b * math.cos(2 * j * xi) * math.sinh(2 * j * eta) for j, b in enumerate(beta, 1))
    chi = math.asin(math.sin(xi1) / math.cosh(eta1))
    lat = chi + sum(d * math.sin(2 * j * chi) for j, d in enumerate(delta, 1))
    dlon = math.atan2(math.sinh(eta1), math.cos(xi1))
    return math.degrees(lat), meridiano + math.degrees(dlon), math.degrees(math.atan(math.tan(dlon) * math.sin(lat)))


def _epsg(nome: Any, descrizione: Any = None) -> int | None:
    for t in (nome, descrizione):
        if isinstance(t, str) and (m := re.search(r"(?:EPSG\D{0,3})?\b(\d{4,5})\b", t)):
            return int(m.group(1))
    return None


def _giro(g: float) -> float:
    return round((g + 180) % 360 - 180, 4)


def da_testo(dati) -> dict[str, Any]:
    """{lat, lon, quota, rotazione, origine} con origine «crs» o «sito»; oppure {avviso} o {} se non c'è niente di utile."""
    trovate: dict[str, list[tuple[str, list[Any]]]] = {}
    for m in _ENTITA.finditer(dati):
        tipo = m.group(2).decode().upper()
        if len(trovate.setdefault(tipo, [])) < 20:
            trovate[tipo].append(("#" + m.group(1).decode(), _argomenti(_istruzione(dati, m.end()))))
    esito: dict[str, Any] = {}
    crs = dict(trovate.get("IFCPROJECTEDCRS", []))
    for _, a in trovate.get("IFCMAPCONVERSION", []):
        # SourceCRS, TargetCRS, Eastings, Northings, OrthogonalHeight, XAxisAbscissa, XAxisOrdinate, Scale
        c = crs.get(a[1]) if len(a) > 1 else None
        if not c or len(a) < 5 or not all(isinstance(x, float) for x in a[2:4]):
            continue
        codice = _epsg(c[0], c[1] if len(c) > 1 else None)
        if codice not in UTM:
            esito["avviso"] = f"Il modello è georeferenziato in {c[0] or 'un sistema senza nome'}, che AURA non converte."
            continue
        if not (100_000 < a[2] < 900_000 and 3_500_000 < a[3] < 5_500_000):
            continue  # valori di comodo (0, 0)
        lat, lon, convergenza = da_utm(a[2], a[3], UTM[codice])
        ax, ay = (a[5], a[6]) if len(a) > 6 and isinstance(a[5], float) and isinstance(a[6], float) and (a[5] or a[6]) else (1.0, 0.0)
        return {"lat": round(lat, 8), "lon": round(lon, 8), "quota": a[4] if isinstance(a[4], float) else None,
                "rotazione": _giro(convergenza - math.degrees(math.atan2(ay, ax))), "origine": "crs", "sistema": f"EPSG:{codice}"}  # fmt: skip
    for _, a in trovate.get("IFCSITE", []):
        # GlobalId, OwnerHistory, Name, Description, ObjectType, ObjectPlacement, Representation, LongName, CompositionType,
        # RefLatitude, RefLongitude, RefElevation, LandTitleNumber, SiteAddress
        lat, lon = (_gradi(a[9]), _gradi(a[10])) if len(a) > 10 else (None, None)
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180) or (abs(lat) < 0.01 and abs(lon) < 0.01):
            continue
        return {**esito, "lat": round(lat, 8), "lon": round(lon, 8), "quota": a[11] if len(a) > 11 and isinstance(a[11], float) else None,
                "rotazione": _nord(trovate, dati), "origine": "sito"}  # fmt: skip
    return esito


def da_coordinate(x: float, y: float) -> list[dict[str, Any]]:
    """Modello disegnato direttamente in coordinate UTM (senza IfcMapConversion): dove sta il suo punto (x, y), per i due
    fusi italiani. Decide chi chiama, con la distanza dalla sede."""
    if not (100_000 < x < 900_000 and 3_500_000 < y < 5_500_000):
        return []
    fuori = []
    for epsg, meridiano in ((32632, 9), (32633, 15)):
        lat, lon, convergenza = da_utm(x, y, meridiano)
        fuori.append({"origine": "coordinate", "lat": lat, "lon": lon, "rotazione": _giro(convergenza), "sistema": f"EPSG:{epsg}",
                      "x": x, "y": y})  # fmt: skip
    return fuori


def _nord(trovate, dati) -> float:
    """Azimut dell'asse Y del modello dal nord vero dichiarato (IfcGeometricRepresentationContext.TrueNorth); 0 se manca."""
    for _, a in trovate.get("IFCGEOMETRICREPRESENTATIONCONTEXT", []):
        rif = a[5] if len(a) > 5 else None
        if not isinstance(rif, str) or not re.fullmatch(r"#\d+", rif):
            continue
        m = re.search(rb"(?:^|[\s;])" + rif.encode() + rb"\s*=\s*IFCDIRECTION\s*\(", dati, re.IGNORECASE)
        if m and (d := _argomenti(_istruzione(dati, m.end()))) and isinstance(d[0], list) and len(d[0]) >= 2:
            x, y = d[0][:2]
            if isinstance(x, float) and isinstance(y, float) and (x or y):
                return _giro(math.degrees(math.atan2(-x, y)))
    return 0.0


def leggi(percorso: Path) -> dict[str, Any]:
    """Dal file dell'archivio (IFC o .ifczip). Un file illeggibile non ferma il contesto: si parte dalla sede."""
    try:
        if zipfile.is_zipfile(percorso):
            with zipfile.ZipFile(percorso) as z:
                x = next((i for i in z.infolist() if i.filename.lower().endswith(".ifc") and i.file_size <= MASSIMO_ZIP), None)
                return da_testo(z.read(x)) if x else {}
        with open(percorso, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as dati:
            return da_testo(dati)
    except (OSError, ValueError, zipfile.BadZipFile):
        return {}


def distanza(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Metri fra due punti (sfera): basta per dire se il modello è vicino alla sede."""
    a, b = math.radians(lat1), math.radians(lat2)
    h = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))
