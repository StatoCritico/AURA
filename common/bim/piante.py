"""Piante DXF sotto il modello (progettazione/aura_bim_correzioni_piante.md): dal disegno a poche linee compatte da mostrare nel
visualizzatore, alla quota di un piano. Non si misura e non si interpreta niente: per le quantità c'è common/contabilita/planimetria.py.

- `prepara(percorso, uscita)` legge il DXF con ezdxf e scrive `disegno.bin`; nel worker gira in un processo a parte
  (`python -m common.bim.piante '<json>'`), con memoria limitata;
- coordinate: restano nell'unità del disegno, riferite a un'origine vicina (float32 senza perdere i millimetri anche con coordinate
  geografiche). Unità, posizione e quota si applicano dopo, quindi si cambiano senza rileggere il file;
- posizione: q = traslazione + scala · R(rotazione) · k · p, con p il punto del disegno, k i metri per unità, q il punto IFC in metri.
  Con due punti si calcolano spostamento, rotazione e scala; una scala diversa da 1 si segnala sempre.

disegno.bin: «AURAPDX1», lunghezza del JSON (uint32), JSON, zeri fino a un multiplo di 4, punti float32 [x, y…], lunghezze uint32 delle
polilinee. Nel JSON ogni layer dice da quale punto e da quale polilinea comincia e quanti ne ha."""

from __future__ import annotations

import gzip
import json
import math
import re
import struct
import sys
from array import array
from collections import Counter
from pathlib import Path
from typing import Any

from common.bim import archivio as A

FIRMA = b"AURAPDX1"
CARTELLA, ORIGINALE, DISEGNO = "_piante", "originale.dxf", "disegno.bin"
UNITA = {"mm": 0.001, "cm": 0.01, "dm": 0.1, "m": 1.0, "in": 0.0254, "ft": 0.3048}
_INSUNITS = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m", 14: "dm"}
MAX_MB = 80
MAX_OGGETTI, MAX_PUNTI, MAX_TESTI, MAX_LAYER = 400_000, 3_000_000, 20_000, 2_000
MEMORIA_MB, TEMPO_S = 3000, 900
PASSO_ARCO = math.radians(7.5)
SCALA_UGUALE = 0.002  # oltre lo 0,2 % la scala si segnala
LIVELLI = 8  # blocchi dentro blocchi
_NON_DISEGNATI = {"HATCH": "campiture", "MPOLYGON": "campiture", "IMAGE": "immagini", "WIPEOUT": "coperture", "PDFUNDERLAY": "PDF di sfondo", "DWFUNDERLAY": "DWF di sfondo",
                  "DGNUNDERLAY": "DGN di sfondo", "OLE2FRAME": "oggetti incorporati", "3DSOLID": "solidi 3D", "BODY": "solidi 3D", "REGION": "regioni", "SURFACE": "superfici",
                  "MESH": "mesh", "ACAD_PROXY_ENTITY": "oggetti di altri programmi", "ACAD_TABLE": "tabelle"}  # fmt: skip

Punto = tuple[float, float]


class PiantaNonValida(ValueError):
    """Messaggio per l'utente."""


def piani_indice(percorso: Path) -> list[dict[str, Any]]:
    """[{nome, quota}] dei piani di un modello, dall'inizio del suo indice: gli elementi, che sono il grosso, non si leggono."""
    testo, prima = b"", re.compile(rb'"elementi"\s*:\s*\[')
    with gzip.open(percorso, "rb") as f:
        while not prima.search(testo) and len(testo) < 16 * 1024 * 1024 and (pezzo := f.read(256 * 1024)):
            testo += pezzo
    if m := prima.search(testo):
        testo = testo[: m.start()]
    t = testo.decode("utf-8", "ignore")
    piani: list[Any] = []
    if m := re.search(r'"piani"\s*:\s*(?=\[)', t):
        try:
            piani, _ = json.JSONDecoder().raw_decode(t, m.end())
        except ValueError:
            piani = []
    else:  # un indice con i piani dopo gli elementi
        piani = next((x for k, x in A.scorri(A._leggi_testo(percorso)) if k == "piani"), None) or []
    return [{"nome": p.get("nome"), "quota": p["quota"]} for p in piani if isinstance(p, dict) and isinstance(p.get("quota"), int | float)]


# --- posizione ---------------------------------------------------------------------------------------------


def due_punti(disegno: list[Punto], modello: list[Punto], k: float, tieni_scala: bool = False) -> dict[str, Any]:
    """Spostamento, rotazione (gradi, antioraria) e scala che portano i due punti del [disegno] (nella sua unità) sui due del [modello]
    (metri). [tieni_scala]: scala 1, con i punti medi che coincidono; `scala_trovata` dice comunque quella vera."""
    (ax, ay), (bx, by) = ((x * k, y * k) for x, y in disegno)
    (cx, cy), (dx, dy) = modello
    prima, dopo = math.hypot(bx - ax, by - ay), math.hypot(dx - cx, dy - cy)
    if prima < 1e-6 or dopo < 0.05:
        raise PiantaNonValida("I due punti sono troppo vicini: sceglierne due lontani fra loro")
    trovata = dopo / prima
    if not 1e-5 < trovata < 1e5:
        raise PiantaNonValida("I punti non corrispondono: la scala che ne viene è impossibile")
    angolo = math.atan2(dy - cy, dx - cx) - math.atan2(by - ay, bx - ax)
    scala = 1.0 if tieni_scala else trovata
    c, s = math.cos(angolo) * scala, math.sin(angolo) * scala
    mx, my, nx, ny = (ax + bx) / 2, (ay + by) / 2, (cx + dx) / 2, (cy + dy) / 2
    return {"rotazione": round((math.degrees(angolo) + 180) % 360 - 180, 9), "scala": scala, "scala_trovata": trovata,
            "traslazione": [nx - (c * mx - s * my), ny - (s * mx + c * my)]}  # fmt: skip


def applica(posizione: dict[str, Any] | None, p: Punto, k: float) -> Punto:
    """Il punto del modello (metri) dove va il punto [p] del disegno."""
    x, y = p[0] * k, p[1] * k
    if not posizione:
        return x, y
    a = math.radians(posizione["rotazione"])
    c, s = math.cos(a) * posizione["scala"], math.sin(a) * posizione["scala"]
    return c * x - s * y + posizione["traslazione"][0], s * x + c * y + posizione["traslazione"][1]


def avviso_scala(trovata: float, unita: str) -> str | None:
    """Che cosa dire se la scala non è 1; se torna con un'altra unità lo si suggerisce."""
    if abs(trovata - 1) <= SCALA_UGUALE:
        return None
    altra = next((u for u, k in UNITA.items() if u != unita and abs(trovata * UNITA[unita] / k - 1) <= 0.01), None)
    testo = f"La scala non è 1: il disegno va ingrandito {_n(trovata)} volte" if trovata > 1 else f"La scala non è 1: il disegno va ridotto a {_n(trovata)}"
    return f"{testo}. " + (f"Con «{altra}» come unità di misura tornerebbe: controllala" if altra else "Controlla i punti e l'unità di misura")


def _n(v: float) -> str:
    return f"{v:.4g}".replace(".", ",") if 1e-3 <= v < 1e4 else f"{v:.3e}".replace(".", ",")


def giudica_unita(riquadro: list[float] | None) -> str:
    """Quando il file non dice l'unità: quella con cui il disegno è grande come un edificio."""
    if not riquadro:
        return "m"
    lato = max(riquadro[2] - riquadro[0], riquadro[3] - riquadro[1], 1e-9)
    return min(("mm", "cm", "m"), key=lambda u: abs(math.log(lato * UNITA[u] / 60)))


# --- lettura del DXF -------------------------------------------------------------------------------------------


def controlla(testa: bytes) -> None:
    """Dai primi byte del file."""
    if testa[:4] == b"AC10":
        raise PiantaNonValida("È un DWG: aprirlo nel CAD e salvarlo in DXF (qualsiasi versione dal 2000)")
    if testa[:4] == b"PK\x03\x04":
        raise PiantaNonValida("È un archivio zip: estrarre il DXF e caricare quello")
    if not testa.strip():
        raise PiantaNonValida("Il file è vuoto")


class _Raccolta:
    def __init__(self) -> None:
        self.layer: dict[str, dict[str, Any]] = {}
        self.testi: list[dict[str, Any]] = []
        self.oggetti = self.punti = self.testi_persi = self.rotti = 0
        self.saltati: Counter[str] = Counter()
        self.esterni: set[str] = set()

    def di(self, nome: str) -> dict[str, Any]:
        chiave = nome.lower()
        if chiave not in self.layer:
            if len(self.layer) >= MAX_LAYER:
                raise PiantaNonValida(f"Il disegno ha troppi layer (oltre {MAX_LAYER}): eliminare quelli vuoti nel CAD e salvare di nuovo")
            self.layer[chiave] = {"nome": nome, "linee": [], "testi": 0}
        return self.layer[chiave]

    def linea(self, layer: str, punti: list[Punto]) -> None:
        puliti = [punti[0]] if punti else []
        for p in punti[1:]:
            if p != puliti[-1]:
                puliti.append(p)
        if len(puliti) < 2 or not all(math.isfinite(v) and abs(v) < 1e15 for p in puliti for v in p):
            return
        self.punti += len(puliti)
        if self.punti > MAX_PUNTI:
            raise PiantaNonValida(f"Il disegno è troppo pesante (oltre {MAX_PUNTI // 1_000_000} milioni di punti): lasciare solo la pianta che serve e salvare di nuovo")
        self.di(layer)["linee"].append(puliti)


def _xy(punti) -> list[Punto]:
    return [(float(p[0]), float(p[1])) for p in punti]


def _angoli(da: float, a: float) -> list[float]:
    """Gradi da [da] ad [a] in senso antiorario, a passi di al più 7,5°."""
    ampiezza = (a - da) % 360 or 360.0
    n = max(1, math.ceil(math.radians(ampiezza) / PASSO_ARCO))
    return [da + ampiezza * i / n for i in range(n + 1)]


def _linee(e) -> list[list[Punto]] | None:
    """Le spezzate di un'entità semplice; None se non è una linea."""
    t = e.dxftype()
    if t == "LINE":
        return [_xy([e.dxf.start, e.dxf.end])]
    if t == "ARC":
        return [_xy(e.vertices(_angoli(e.dxf.start_angle, e.dxf.end_angle)))]
    if t == "CIRCLE":
        return [_xy(e.vertices(_angoli(0, 360)))]
    if t == "LWPOLYLINE":
        if e.has_arc:
            return _catena([_linee(x) or [] for x in e.virtual_entities()])
        p = _xy(e.vertices_in_wcs())
        return [[*p, p[0]] if e.closed and p else p]
    if t == "POLYLINE":
        if e.is_poly_face_mesh or e.is_polygon_mesh:
            return [x for f in e.virtual_entities() for x in _linee(f) or []]
        if e.has_arc:
            return _catena([_linee(x) or [] for x in e.virtual_entities()])
        p = _xy(e.points_in_wcs())
        return [[*p, p[0]] if e.is_closed and p else p]
    if t in ("SPLINE", "ELLIPSE"):
        from ezdxf import path

        p = path.make_path(e)
        c = _xy(p.control_vertices())
        lato = max(max(x for x, _ in c) - min(x for x, _ in c), max(y for _, y in c) - min(y for _, y in c)) if c else 0
        return [_xy(p.flattening(max(lato / 500, 1e-9), segments=8))]
    if t in ("SOLID", "TRACE", "3DFACE"):
        p = _xy(e.wcs_vertices())
        return [[*p, p[0]]] if p else []
    return None


def _catena(pezzi: list[list[list[Punto]]]) -> list[list[Punto]]:
    """I tratti di una polilinea con archi, uniti di nuovo quando si toccano."""
    fuori: list[list[Punto]] = []
    for p in (x for pezzo in pezzi for x in pezzo if x):
        if fuori and math.dist(fuori[-1][-1], p[0]) <= 1e-6 * max(1.0, abs(p[0][0]), abs(p[0][1])):
            fuori[-1] += p[1:]
        elif fuori and math.dist(fuori[-1][-1], p[-1]) <= 1e-6 * max(1.0, abs(p[0][0]), abs(p[0][1])):
            fuori[-1] += p[-2::-1]  # un arco con la curvatura negativa va percorso al contrario
        else:
            fuori.append(list(p))
    return fuori


def _scritta(e) -> dict[str, Any] | None:
    t = e.dxftype()
    if t == "MTEXT":
        x, alto, giro = e.dxf.insert, e.dxf.char_height, e.get_rotation()
        testo = e.plain_text()
    elif t in ("TEXT", "ATTRIB", "ATTDEF"):
        if t == "ATTDEF" or (t == "ATTRIB" and e.is_invisible):
            return None
        x, alto, giro, testo = e.ocs().to_wcs(e.dxf.insert), e.dxf.height, e.dxf.rotation, e.plain_text()
    else:
        return None
    testo = " ".join(testo.split())[:200]
    if not testo or not all(math.isfinite(v) for v in (x[0], x[1], alto, giro)):
        return None
    return {"t": testo, "x": float(x[0]), "y": float(x[1]), "h": float(alto), "r": round(float(giro), 3)}


def _raccogli(doc) -> _Raccolta:
    r = _Raccolta()

    def giro(entita, padre: str | None, livello: int) -> None:
        for e in entita:
            r.oggetti += 1
            if r.oggetti > MAX_OGGETTI:
                raise PiantaNonValida(f"Il disegno ha troppi oggetti (oltre {MAX_OGGETTI}): lasciare solo la pianta che serve e salvare di nuovo")
            layer = e.dxf.get("layer", "0")
            layer = padre if padre and layer == "0" else layer  # il layer 0 di un blocco è quello del blocco inserito
            if e.dxf.get("invisible", 0):
                continue
            t = e.dxftype()
            try:
                if t == "INSERT":
                    blocco = e.block()
                    if blocco is None or blocco.block.is_xref:
                        r.esterni.add(e.dxf.name)
                        continue
                    if livello >= LIVELLI:
                        r.saltati["blocchi annidati"] += 1
                        continue
                    for x in e.multi_insert() if e.mcount > 1 else (e,):
                        giro(x.virtual_entities(), layer, livello + 1)
                        giro(x.attribs, layer, livello + 1)
                elif t in ("DIMENSION", "ARC_DIMENSION", "LEADER", "MULTILEADER", "MLINE"):
                    giro(e.virtual_entities(), layer, livello + 1)
                elif (linee := _linee(e)) is not None:
                    for p in linee:
                        r.linea(layer, p)
                elif (s := _scritta(e)) is not None:
                    if len(r.testi) < MAX_TESTI:
                        r.testi.append({**s, "l": layer.lower()})
                        r.di(layer)["testi"] += 1
                    else:
                        r.testi_persi += 1
                elif t in _NON_DISEGNATI:
                    r.saltati[_NON_DISEGNATI[t]] += 1
            except PiantaNonValida:
                raise
            except Exception:  # noqa: BLE001 - un oggetto rovinato non ferma la lettura degli altri
                r.rotti += 1

    giro(doc.modelspace(), None, 0)
    return r


def leggi(percorso: Path) -> tuple[dict[str, Any], array, array]:
    """(testata, punti, lunghezze) del disegno."""
    with open(percorso, "rb") as f:
        controlla(f.read(64))
    from ezdxf import recover
    from ezdxf.colors import aci2rgb

    try:
        doc, _ = recover.readfile(percorso)
    except Exception as e:  # noqa: BLE001 - ezdxf solleva errori di ogni tipo su un file danneggiato
        raise PiantaNonValida("Il file non è un DXF leggibile: salvarlo di nuovo dal CAD in formato DXF") from e
    r = _raccogli(doc)
    xs = [p[0] for x in r.layer.values() for linea in x["linee"] for p in linea]
    ys = [p[1] for x in r.layer.values() for linea in x["linee"] for p in linea]
    if not xs:
        raise PiantaNonValida("Nel disegno non ci sono linee da mostrare: la pianta deve stare nello spazio modello, non nei layout")
    riquadro = [min(xs), min(ys), max(xs), max(ys)]
    ox, oy = (riquadro[0] + riquadro[2]) / 2, (riquadro[1] + riquadro[3]) / 2
    punti, lunghezze, layer = array("f"), array("I"), []
    definiti = {x.dxf.name.lower(): x for x in doc.layers}
    for chiave, x in sorted(r.layer.items()):
        d = definiti.get(chiave)
        rgb = (d.rgb if d is not None else None) or aci2rgb(abs(d.color) if d is not None and 0 < abs(d.color) < 256 else 7)
        layer.append({"nome": x["nome"], "colore": "#{:02x}{:02x}{:02x}".format(*rgb), "spento": bool(d is not None and (d.is_off() or d.is_frozen())),
                      "linee": len(x["linee"]), "testi": x["testi"], "da_punto": len(punti) // 2, "da_linea": len(lunghezze),
                      "punti": sum(len(p) for p in x["linee"])})  # fmt: skip
        for p in x["linee"]:
            lunghezze.append(len(p))
            for a, b in p:
                punti.append(a - ox)
                punti.append(b - oy)
    posto = {chiave: i for i, chiave in enumerate(sorted(r.layer))}
    avvisi = []
    if r.esterni:
        avvisi.append(f"Riferimenti esterni non compresi nel file: {', '.join(sorted(r.esterni)[:5])}. Nel CAD vanno uniti al disegno")
    if r.saltati:
        avvisi.append("Non si mostrano: " + ", ".join(f"{n} {k}" for k, n in sorted(r.saltati.items())))
    if r.testi_persi:
        avvisi.append(f"{r.testi_persi} scritte oltre le prime {MAX_TESTI} non si mostrano")
    if r.rotti:
        avvisi.append(f"{r.rotti} oggetti del disegno sono rovinati e non si mostrano")
    unita = _INSUNITS.get(doc.header.get("$INSUNITS", 0))
    if unita is None:
        avvisi.append(f"Il file non dice l'unità di misura: si è scelto «{giudica_unita(riquadro)}» dalla grandezza del disegno, da controllare")
    testata = {"origine": [ox, oy], "riquadro": riquadro, "unita_file": unita, "unita": unita or giudica_unita(riquadro), "layer": layer, "punti": len(punti) // 2,
               "linee": len(lunghezze), "testi": [{**{k: v for k, v in t.items() if k != "l"}, "x": t["x"] - ox, "y": t["y"] - oy, "l": posto[t["l"]]} for t in r.testi],
               "avvisi": avvisi}  # fmt: skip
    return testata, punti, lunghezze


def scrivi(uscita: Path, testata: dict[str, Any], punti: array, lunghezze: array) -> None:
    if sys.byteorder != "little":
        punti.byteswap()
        lunghezze.byteswap()
    j = json.dumps(testata, ensure_ascii=False, separators=(",", ":")).encode()
    with open(uscita, "wb") as f:
        f.write(FIRMA + struct.pack("<I", len(j)) + j + b"\0" * (-len(j) % 4))
        punti.tofile(f)
        lunghezze.tofile(f)


def prepara(sorgente: Path, uscita: Path) -> dict[str, Any]:
    """Scrive disegno.bin; restituisce ciò che va nella riga del database."""
    testata, punti, lunghezze = leggi(sorgente)
    scrivi(uscita, testata, punti, lunghezze)
    return {"unita_file": testata["unita_file"], "unita": testata["unita"], "riquadro": testata["riquadro"], "avvisi": testata["avvisi"],
            "layer": [{k: x[k] for k in ("nome", "colore", "spento", "linee", "testi")} for x in testata["layer"]],
            "punti": testata["punti"], "linee": testata["linee"], "testi": len(testata["testi"]), "dimensione": uscita.stat().st_size}  # fmt: skip


def _principale() -> None:
    p = json.loads(sys.argv[1])
    if memoria := p.get("memoria_mb"):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (memoria * 1024 * 1024,) * 2)
    try:
        esito = {"esito": prepara(Path(p["sorgente"]), Path(p["uscita"]))}
    except PiantaNonValida as e:
        esito = {"errore": str(e)}
    except (MemoryError, RecursionError):
        esito = {"errore": "Il disegno è troppo grande per la memoria a disposizione: lasciare solo la pianta che serve e salvare di nuovo"}
    print(json.dumps(esito, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    _principale()
