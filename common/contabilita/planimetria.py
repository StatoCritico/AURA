"""Quantità da una planimetria DXF (25/12/2026, progettazione/aura_contabilita.md): locali, porte, finestre, pareti da demolire e da
costruire, con le misure pronte per il computo.

Il disegno si legge con regole fisse e senza modelli linguistici; quello che non si ricava si chiede o si segnala. Ogni layer ha un ruolo
proposto dal nome, che l'utente cambia. Le regole di misura sono le avvertenze dell'Elenco regionale dei prezzi 2026
dell'Emilia-Romagna (`FONTI`); per un altro prezzario le soglie si cambiano nei parametri.

Limiti: serve il contorno chiuso di ogni locale (polilinea o tratteggio); i DWG vanno salvati in DXF; niente volte né pareti inclinate.
"""

from __future__ import annotations

import io
import math
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

from common.contabilita.computo_bozza import BozzaNonValida, Lavorazione

LOCALI, MURI, PORTE, FINESTRE, DEMOLIZIONI, COSTRUZIONI, TESTI, IGNORA = (
    "locali", "muri", "porte", "finestre", "demolizioni", "costruzioni", "testi", "ignora")  # fmt: skip
RUOLI = {LOCALI: "Contorni dei locali", MURI: "Muri e pilastri", PORTE: "Porte", FINESTRE: "Finestre", DEMOLIZIONI: "Da demolire", COSTRUZIONI: "Da costruire",
         TESTI: "Nomi dei locali", IGNORA: "Non usare"}  # fmt: skip
UNITA = {"mm": 0.001, "cm": 0.01, "m": 1.0}
_INSUNITS = {4: "mm", 5: "cm", 6: "m"}
MAX_ENTITA = 300_000
MURO_MASSIMO = 0.90  # distanza fra due locali separati da un muro
FONTI = {
    "pavimenti": "Elenco prezzi ER 2026, A15, avvertenze (p. 308): superfici in vista, si detraggono le zone non pavimentate oltre 0,50 mq",
    "pareti": "Elenco prezzi ER 2026, A08 e A20, avvertenze (pp. 212 e 405): muri oltre 15 cm vuoto per pieno, si detraggono i vani oltre 4 mq; muri fino a 15 cm, si detraggono tutti",
    "rivestimenti": "Elenco prezzi ER 2026, A16, avvertenze (p. 341): superficie effettiva",
    "murature": "Elenco prezzi ER 2026, A05, avvertenze (p. 155): si detraggono i vuoti oltre 1 mq",
}  # fmt: skip

_NOMI = (  # l'ordine conta: «demolizione tramezzi» è una demolizione, non un muro
    (DEMOLIZIONI, r"demol|giall|rimoz|da\W*togliere"),
    (COSTRUZIONI, r"costruz|ricostr|ross[io]|nuov[aei]\W*(?:par|mur|tram|oper)"),
    (IGNORA, r"arred|quot|dimens|sanitar|retin|hatch|asse|assi|cartigl|squadr|defpoint|impiant|elettr|idraul|verde|scala_grafica|legend"),
    (LOCALI, r"local|vani|stanz|ambient|superfic|aree|room|contorn[oi]\W*(?:loc|int)"),
    (PORTE, r"port[ae]|door"),
    (FINESTRE, r"finestr|serrament|infiss|window|vetrat"),
    (TESTI, r"test[io]|nom[ie]|etichett|scritt|text|destinaz"),
    (MURI, r"mur[io]|muratur|tramezz|paret|pilastr|struttur|wall"),
)
_BAGNI = re.compile(r"(?i)\b(?:w\.?c\.?|bagn[oi]|doccia|docce|servizi[o]? igienic|antibagno|vuotatoio|spogliatoi[o]?|lavaggio)\b")
_AREA = re.compile(r"(?i)(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(?:mq|m²|m2)(?!\w)|\b(?:s(?:up)?\.?|mq|m²|m2)\s*=?\s*(\d+[.,]\d+)")
_ALTEZZA = re.compile(r"(?i)\bh\s*(?:media)?\s*[=:.]?\s*(\d(?:[.,]\d+)?)\s*m?\b")
_LUCE = re.compile(r"(?<!\d)(\d{2,3})\s*[xX×/_]\s*(\d{2,3})(?!\d)")
_PIANO = re.compile(r"(?i)\b(?:piano|livello|interrato|seminterrato|rialzato|ammezzato|sottotetto)\b")

Punto = tuple[float, float]


# --------------------------------------------------------------------------- geometria


def area(p: list[Punto]) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1], strict=True)) / 2


def perimetro(p: list[Punto]) -> float:
    return sum(math.dist(a, b) for a, b in zip(p, p[1:] + p[:1], strict=True))


def baricentro(p: list[Punto]) -> Punto:
    a = area(p)
    if not a:
        return p[0]
    x = sum((q[0] + r[0]) * (q[0] * r[1] - r[0] * q[1]) for q, r in zip(p, p[1:] + p[:1], strict=True))
    y = sum((q[1] + r[1]) * (q[0] * r[1] - r[0] * q[1]) for q, r in zip(p, p[1:] + p[:1], strict=True))
    return x / (6 * a), y / (6 * a)


def dentro(q: Punto, p: list[Punto]) -> bool:
    si = False
    for (x1, y1), (x2, y2) in zip(p, p[1:] + p[:1], strict=True):
        if (y1 > q[1]) != (y2 > q[1]) and q[0] < (x2 - x1) * (q[1] - y1) / (y2 - y1) + x1:
            si = not si
    return si


def riquadro(p: Iterable[Punto]) -> tuple[float, float, float, float]:
    x, y = zip(*p, strict=True)
    return min(x), min(y), max(x), max(y)


def _pulisci(p: list[Punto]) -> list[Punto]:
    out: list[Punto] = []
    for q in p:
        if not out or math.dist(out[-1], q) > 1e-4:
            out.append(q)
    if len(out) > 1 and math.dist(out[0], out[-1]) <= 1e-4:
        out.pop()
    return out


def rettangolo(p: list[Punto]) -> tuple[float, float] | None:
    """(lato lungo, lato corto) se il poligono è un rettangolo, a meno di 5 mm."""
    q = [b for a, b, c in zip(p[-1:] + p[:-1], p, p[1:] + p[:1], strict=True)
         if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) > 0.005 * max(math.dist(a, c), 0.01)]  # fmt: skip
    if len(q) != 4 or abs(math.dist(q[0], q[2]) - math.dist(q[1], q[3])) > 0.005 or abs(math.dist(q[0], q[1]) - math.dist(q[2], q[3])) > 0.005:
        return None
    a, b = math.dist(q[0], q[1]), math.dist(q[1], q[2])
    return max(a, b), min(a, b)


def striscia(p: list[Punto]) -> tuple[float, float]:
    """(lunghezza sull'asse, spessore) di un muro disegnato come impronta: A = L·s, P = 2(L + s), anche per muri a L."""
    a, m = abs(area(p)), perimetro(p) / 2
    delta = m * m - 4 * a
    s = (m - math.sqrt(delta)) / 2 if delta > 0 else math.sqrt(a)
    return a / s, s


# --------------------------------------------------------------------------- ciò che si legge


@dataclass
class Locale:
    id: str
    nome: str
    piano: str
    area: float
    perimetro: float
    altezza: float | None  # scritta nel disegno
    bagno: bool
    lati: tuple[float, float] | None = None  # se è un rettangolo
    pilastri: list[tuple[float, float]] = field(default_factory=list)  # (area, perimetro)
    area_scritta: float | None = None
    punti: list[Punto] = field(default_factory=list, repr=False)


@dataclass
class Apertura:
    id: str
    tipo: str  # porte, finestre
    larghezza: float
    altezza: float | None
    locali: list[str]
    spessore: float | None  # del muro; None: apertura verso l'esterno
    blocco: str
    misurata: bool = False  # larghezza presa dal disegno del blocco, non scritta
    davanzale: float | None = None
    centro: Punto = (0.0, 0.0)  # serve a riconoscerla in una pianta nuova (computo_pianta.py)


@dataclass
class Elemento:
    id: str
    tipo: str  # demolizioni, costruzioni
    piano: str
    lunghezza: float
    spessore: float
    centro: Punto = (0.0, 0.0)


@dataclass
class Lettura:
    unita: str
    layer: list[dict[str, Any]]
    locali: list[Locale]
    aperture: list[Apertura]
    elementi: list[Elemento]
    piani: list[str]
    avvisi: list[str]
    unita_file: str | None = None  # dichiarata nel DXF, che può essere sbagliata

    def json(self) -> dict[str, Any]:
        def arrotonda(v: Any) -> Any:
            if isinstance(v, float):
                return round(v, 3)
            if isinstance(v, list | tuple):
                return [arrotonda(x) for x in v]
            return {k: arrotonda(x) for k, x in v.items()} if isinstance(v, dict) else v

        return arrotonda({**asdict(self), "ruoli": RUOLI, "fonti": FONTI})


def ruolo(nome: str) -> str:
    n = nome.lower().replace("$0$", " ")
    return next((r for r, regola in _NOMI if re.search(regola, n)), IGNORA)


def _apri(contenuto: bytes):
    if contenuto[:4] == b"AC10":
        raise BozzaNonValida("È un DWG: aprilo nel tuo CAD e salvalo in DXF (qualsiasi versione dal 2000)")
    if contenuto[:4] == b"PK\x03\x04":
        raise BozzaNonValida("È un archivio zip: estrai il DXF e carica quello")
    from ezdxf import recover

    try:
        doc, _ = recover.read(io.BytesIO(contenuto))
    except Exception as e:  # noqa: BLE001 - ezdxf solleva errori di ogni tipo su un file danneggiato
        raise BozzaNonValida("Il file non è un DXF leggibile: salvalo di nuovo dal CAD in formato DXF") from e
    return doc


def _spazio(doc) -> list[tuple[Any, str]]:
    """Le entità visibili dello spazio modello con il layer effettivo; i blocchi che non sono porte o finestre si aprono."""
    spenti = {x.dxf.name.lower() for x in doc.layers if x.is_off() or x.is_frozen()}
    out: list[tuple[Any, str]] = []

    def aggiungi(entita, padre: str | None, livello: int) -> None:
        for e in entita:
            layer = e.dxf.get("layer", "0")
            layer = padre if padre and layer == "0" else layer
            if layer.lower() in spenti or e.dxf.get("invisible", 0):
                continue
            if len(out) > MAX_ENTITA:
                raise BozzaNonValida("Il disegno è troppo grande: tieni solo le piante da misurare e salva di nuovo")
            if e.dxftype() == "INSERT" and _tipo_apertura(e, layer) is None:
                if livello < 6:
                    try:
                        aggiungi(e.virtual_entities(), layer, livello + 1)
                    except Exception:  # noqa: BLE001 - un blocco rotto non ferma la lettura degli altri
                        continue
                out.extend((a, layer) for a in e.attribs)
                continue
            out.append((e, layer))

    aggiungi(doc.modelspace(), None, 0)
    return out


def _tipo_apertura(e, layer: str, ruoli: dict[str, str] | None = None) -> str | None:
    r = (ruoli or {}).get(layer) or ruolo(layer)
    if r in (DEMOLIZIONI, COSTRUZIONI) or (ruoli and r == IGNORA):
        return None
    nome = ruolo(e.dxf.name)
    return nome if nome in (PORTE, FINESTRE) else r if r in (PORTE, FINESTRE) else None


def _anelli(e, tolleranza: float) -> list[list[Punto]]:
    """Contorni chiusi di una polilinea, di un cerchio o di un tratteggio; gli archi diventano spezzate."""
    from ezdxf import path

    t = e.dxftype()
    try:
        if t in ("LWPOLYLINE", "POLYLINE", "CIRCLE", "ELLIPSE", "SPLINE"):
            p = path.make_path(e)
            punti = [(v.x, v.y) for v in p.flattening(tolleranza)]
            if t == "LWPOLYLINE" and e.closed or t == "POLYLINE" and e.is_closed or len(punti) > 3 and math.dist(punti[0], punti[-1]) <= 5 * tolleranza:
                return [punti]
            return []
        if t in ("HATCH", "MPOLYGON"):
            return [[(v.x, v.y) for v in p.flattening(tolleranza)] for p in path.from_hatch(e)][:1]
    except Exception:  # noqa: BLE001 - un'entità degenere si salta
        return []
    return []


def _scritta(e) -> tuple[str, Punto] | None:
    t = e.dxftype()
    if t == "MTEXT":
        return e.plain_text(), (e.dxf.insert.x, e.dxf.insert.y)
    if t in ("TEXT", "ATTRIB"):
        p = e.get_placement()[1]
        return e.plain_text() if hasattr(e, "plain_text") else e.dxf.text, (p.x, p.y)
    return None


def _n(t: str) -> float:
    return float(t.replace(",", "."))


def _metri(v: str) -> float | None:
    """«90», «0,90», «900» → 0,90."""
    m = re.search(r"\d+(?:[.,]\d+)?", v or "")
    if not m:
        return None
    n = _n(m[0])
    n = n / 1000 if n >= 500 else n / 100 if n >= 10 else n
    return n if 0.2 <= n <= 12 else None


def _luce(e) -> tuple[float | None, float | None, float | None]:
    """(larghezza, altezza, davanzale) scritte negli attributi o nel nome del blocco."""
    larga = alta = davanzale = None
    for a in e.attribs:
        tag = a.dxf.tag.upper()
        if re.match(r"L(?:ARG|$)|WIDTH", tag):
            larga = _metri(a.dxf.text)
        elif re.match(r"H$|ALT|HEIGHT", tag):
            alta = _metri(a.dxf.text)
        elif re.match(r"DAV|SILL|HD", tag):
            davanzale = 0.0 if re.fullmatch(r"\s*0+(?:[.,]0+)?\s*", a.dxf.text or "") else _metri(a.dxf.text)
        elif m := _LUCE.search(a.dxf.text or ""):
            larga, alta = larga or _metri(m[1]), alta or _metri(m[2])
    if (larga is None or alta is None) and (m := _LUCE.search(e.dxf.name)):
        larga, alta = larga or _metri(m[1]), alta or _metri(m[2])
    return larga, alta, davanzale


# --------------------------------------------------------------------------- lettura


def leggi(contenuto: bytes, ruoli: dict[str, str] | None = None, unita: str | None = None) -> Lettura:
    """`ruoli`: layer → ruolo scelto dall'utente; `unita`: mm, cm o m se quella del file è sbagliata o manca."""
    doc = _apri(contenuto)
    avvisi: list[str] = []
    entita = _spazio(doc)
    scelti = {l: r for l, r in (ruoli or {}).items() if r in RUOLI}
    conta: dict[str, int] = {}
    for _, l in entita:
        conta[l] = conta.get(l, 0) + 1
    assegnati = {l: scelti.get(l) or ruolo(l) for l in conta}
    unita_file = _INSUNITS.get(doc.header.get("$INSUNITS", 0))
    if unita not in UNITA:
        unita = unita_file
        if unita is None:
            unita = _indovina(entita, assegnati)
            avvisi.append(f"Il disegno non dice l'unità di misura: AURA ha usato «{unita}». Controlla la superficie di un locale che conosci")
    k = UNITA[unita]
    fine = 0.002 / k

    def anelli(e) -> list[list[Punto]]:
        out = []
        for p in _anelli(e, fine):
            p = _pulisci([(x * k, y * k) for x, y in p])
            if len(p) >= 3 and abs(area(p)) > 0.005:
                out.append(p if area(p) > 0 else p[::-1])
        return out

    per_ruolo: dict[str, list[list[Punto]]] = {r: [] for r in RUOLI}
    scritte, inserti, aperti = [], [], 0
    for e, l in entita:
        r = assegnati[l]
        if e.dxftype() == "INSERT":
            if tipo := _tipo_apertura(e, l, assegnati):
                inserti.append((e, tipo))
            continue
        if (s := _scritta(e)) is not None:
            if r not in (IGNORA, DEMOLIZIONI, COSTRUZIONI) and s[0].strip():
                scritte.append((" ".join(s[0].split()), (s[1][0] * k, s[1][1] * k)))
            continue
        if r in (LOCALI, MURI, DEMOLIZIONI, COSTRUZIONI):
            trovati = anelli(e)
            per_ruolo[r] += trovati
            if r == LOCALI and not trovati and e.dxftype() in ("LWPOLYLINE", "POLYLINE", "LINE", "ARC"):
                aperti += 1
    if aperti:
        avvisi.append(f"{aperti} linee nei layer dei locali non sono contorni chiusi e non si misurano: chiudi le polilinee nel CAD")
    poligoni = _unici(per_ruolo[LOCALI], avvisi, "locali")
    poligoni = _senza_involucri(poligoni, avvisi)
    if not poligoni:
        avvisi.append("Nessun locale: scegli il layer con i contorni chiusi dei locali, oppure disegnali nel CAD")
    gruppi = _piani(poligoni, scritte)
    locali = _locali(poligoni, gruppi, scritte, _unici(per_ruolo[MURI], [], ""), avvisi)
    aperture = _aperture(inserti, locali, k, avvisi)
    elementi = []
    for tipo in (DEMOLIZIONI, COSTRUZIONI):
        for i, p in enumerate(_unici(per_ruolo[tipo], avvisi, RUOLI[tipo].lower()), 1):
            lungo, s = striscia(p)
            elementi.append(Elemento(f"{tipo[0].upper()}{i}", tipo, _piano_vicino(baricentro(p), locali), lungo, s, baricentro(p)))
    grossi = [e.id for e in elementi if e.spessore > 1.2]
    if grossi:
        avvisi.append(f"{', '.join(grossi[:5])}: spessore oltre 1,20 m, forse non è l'impronta di un muro")
    layer = [{"nome": l, "entita": n, "ruolo": assegnati[l]} for l, n in sorted(conta.items(), key=lambda x: (assegnati[x[0]] == IGNORA, x[0].lower()))]
    return Lettura(unita, layer, locali, aperture, elementi, list(dict.fromkeys(x.piano for x in locali)), avvisi, unita_file)


def _indovina(entita, assegnati) -> str:
    aree = sorted(abs(area(p)) for e, l in entita if assegnati[l] == LOCALI for p in _anelli(e, 1.0) if len(p) >= 3)
    if not aree:
        return "m"
    media = aree[len(aree) // 2]
    return min(UNITA, key=lambda u: abs(math.log(max(media * UNITA[u] ** 2, 1e-12) / 15)))


def _unici(poligoni: list[list[Punto]], avvisi: list[str], che_cosa: str) -> list[list[Punto]]:
    """Lo stesso contorno disegnato due volte (o come polilinea e tratteggio) conta una volta."""
    out, visti, doppi = [], [], 0
    for p in poligoni:
        a, c = abs(area(p)), baricentro(p)
        if any(abs(a - b) <= max(0.01, a * 0.005) and math.dist(c, d) <= 0.03 for b, d in visti):
            doppi += 1
            continue
        visti.append((a, c))
        out.append(p)
    if doppi and che_cosa:
        avvisi.append(f"{doppi} contorni doppi ({che_cosa}): contati una volta sola")
    return out


def _senza_involucri(poligoni: list[list[Punto]], avvisi: list[str]) -> list[list[Punto]]:
    """Toglie il contorno di un piano intero, che contiene gli altri locali."""
    centri = [(abs(area(p)), p, baricentro(p)) for p in poligoni]
    out = []
    for a, p, _ in centri:
        contenuti = [b for b, q, c in centri if q is not p and b < a and dentro(c, p) and dentro(q[0], p)]
        if len(contenuti) > 1 and sum(contenuti) > a / 2:
            avvisi.append(f"Un contorno di {a:.0f} m² contiene altri {len(contenuti)} locali: è l'ingombro del piano e non si misura")
        else:
            out.append(p)
    return out


def _piani(poligoni: list[list[Punto]], scritte: list[tuple[str, Punto]]) -> list[str]:
    """Il piano di ogni locale: i locali vicini stanno nella stessa pianta, che prende il nome dalla scritta «Piano …» più vicina."""
    r = [riquadro(p) for p in poligoni]
    padre = list(range(len(r)))

    def radice(i: int) -> int:
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    for i, a in enumerate(r):
        for j in range(i):
            b = r[j]
            if max(a[0], b[0]) - min(a[2], b[2]) < 2 and max(a[1], b[1]) - min(a[3], b[3]) < 2:
                padre[radice(i)] = radice(j)
    piante: dict[int, list[int]] = {}
    for i in range(len(r)):
        piante.setdefault(radice(i), []).append(i)
    titoli = [(t, p) for t, p in scritte if _PIANO.search(t) and len(t) <= 80 and not any(dentro(p, q) for q in poligoni)]
    nomi: dict[int, str] = {}
    for n, (k, membri) in enumerate(piante.items(), 1):
        x = [min(r[i][0] for i in membri), min(r[i][1] for i in membri), max(r[i][2] for i in membri), max(r[i][3] for i in membri)]

        def distanza(p: Punto, x=x) -> float:
            return math.hypot(max(x[0] - p[0], 0, p[0] - x[2]), max(x[1] - p[1], 0, p[1] - x[3]))

        vicino = min(titoli, key=lambda t: distanza(t[1]), default=None)
        nomi[k] = vicino[0][:60] if vicino and distanza(vicino[1]) < 15 else "" if len(piante) == 1 else f"Pianta {n}"
    return [nomi[radice(i)] for i in range(len(r))]


def _locali(poligoni, piani, scritte, muri, avvisi) -> list[Locale]:
    ordine = sorted(range(len(poligoni)), key=lambda i: abs(area(poligoni[i])))
    testi: dict[int, list[str]] = {}
    for t, p in scritte:
        i = next((i for i in ordine if dentro(p, poligoni[i])), None)
        if i is not None:
            testi.setdefault(i, []).append(t)
    out, diversi, senza = [], [], 0
    for i, p in enumerate(poligoni):
        intero = " ".join(testi.get(i, []))
        scritta = next((_n(m[1] or m[2]) for m in _AREA.finditer(intero)), None)
        alta = next((_n(m[1]) for m in _ALTEZZA.finditer(intero) if 2 <= _n(m[1]) <= 9.9), None)
        nome = re.sub(r"\s+", " ", _ALTEZZA.sub("", _AREA.sub("", intero))).strip(" -–:;,.=")[:80]
        if not nome:
            senza += 1
        a = abs(area(p))
        x = Locale(f"L{i + 1}", nome or f"Locale {i + 1}", piani[i], a, perimetro(p), alta, bool(_BAGNI.search(nome)), rettangolo(p), area_scritta=scritta, punti=p)
        for m in muri:
            if abs(area(m)) < a / 4 and all(dentro(q, p) for q in m):
                x.pilastri.append((abs(area(m)), perimetro(m)))
        if scritta and abs(scritta - a) > max(0.05, a * 0.02):
            diversi.append(f"{x.nome} (scritti {scritta:.2f} m², misurati {a:.2f})".replace(".", ","))
        out.append(x)
    if senza:
        avvisi.append(f"{senza} locali senza nome nel disegno")
    if diversi:
        avvisi.append("Superficie scritta diversa da quella misurata: " + "; ".join(diversi[:8]) + (f" e altri {len(diversi) - 8}" if len(diversi) > 8 else ""))
    return out


def _piano_vicino(q: Punto, locali: list[Locale]) -> str:
    def distanza(x: Locale) -> float:
        a = riquadro(x.punti)
        return math.hypot(max(a[0] - q[0], 0, q[0] - a[2]), max(a[1] - q[1], 0, q[1] - a[3]))

    return min(locali, key=distanza).piano if locali else ""


def _aperture(inserti, locali: list[Locale], k: float, avvisi: list[str]) -> list[Apertura]:
    from ezdxf import bbox

    lati = [(a, b, x) for x in locali for a, b in zip(x.punti, x.punti[1:] + x.punti[:1], strict=True)]
    out, fuori, misurate, senza_altezza = [], 0, 0, 0
    for n, (e, tipo) in enumerate(inserti, 1):
        larga, alta, davanzale = _luce(e)
        punti = []
        try:
            for v in e.virtual_entities():
                if v.dxftype() not in ("TEXT", "MTEXT", "ATTRIB", "ATTDEF") and (b := bbox.extents([v])).has_data:
                    punti += [(b.extmin.x * k, b.extmin.y * k), (b.extmax.x * k, b.extmax.y * k), (b.extmin.x * k, b.extmax.y * k), (b.extmax.x * k, b.extmin.y * k)]
        except Exception:  # noqa: BLE001 - un blocco che non si apre ha solo il punto di inserimento
            punti = []
        origine = (e.dxf.insert.x * k, e.dxf.insert.y * k)
        if not lati or not (vicino := min(((_distanza(origine, a, b), a, b) for a, b, _ in lati), key=lambda t: t[0])) or vicino[0] > MURO_MASSIMO + 0.3:
            fuori += 1
            continue
        _, a, b = vicino
        lungo = math.dist(a, b)
        u = ((b[0] - a[0]) / lungo, (b[1] - a[1]) / lungo)
        s = [p[0] * u[0] + p[1] * u[1] for p in punti] or [origine[0] * u[0] + origine[1] * u[1]]
        if larga is None:
            larga, misura = max(s) - min(s), True
            if not 0.3 <= larga <= 8:
                fuori += 1
                continue
            misurate += 1
        else:
            misura = False
        meta = (max(s) + min(s)) / 2
        t = -a[0] * u[1] + a[1] * u[0]  # il lato del locale: da qui si cerca il muro nei due versi
        spessore, vicini = _attraverso(lambda d_, u=u, meta=meta, t=t: (meta * u[0] - (t + d_) * u[1], meta * u[1] + (t + d_) * u[0]), locali)
        if not vicini:
            fuori += 1
            continue
        if alta is None:
            senza_altezza += 1
        out.append(Apertura(f"{tipo[0].upper()}{n}", tipo, larga, alta, vicini, spessore, e.dxf.name, misura, davanzale, origine))
    if fuori:
        avvisi.append(f"{fuori} porte o finestre non toccano un locale misurato: escluse")
    if misurate:
        avvisi.append(f"{misurate} porte o finestre senza larghezza scritta: misurata sul disegno del blocco, da controllare")
    if senza_altezza:
        avvisi.append(f"{senza_altezza} porte o finestre senza altezza scritta: si usa quella predefinita")
    return out


def _distanza(q: Punto, a: Punto, b: Punto) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.dist(q, (a[0] + t * dx, a[1] + t * dy))


def _attraverso(punto, locali: list[Locale]) -> tuple[float | None, list[str]]:
    """Lungo la perpendicolare al muro: i locali dalle due parti e la distanza fra loro."""

    def chi(d_: float) -> Locale | None:
        return next((x for x in locali if dentro(punto(d_), x.punti)), None)

    passo = 0.01
    limite = int(MURO_MASSIMO / passo) + 2
    lato = next((v for v in (1, -1) if chi(v * passo)), 0)  # da quale parte sta il locale del lato trovato
    if not lato:
        return None, []
    primo = chi(lato * passo)
    for i in range(1, limite):
        x = chi(-lato * i * passo)
        if x is not None and x is not primo:
            return (i - 0.5) * passo, [primo.id, x.id]
    return None, [primo.id]


# --------------------------------------------------------------------------- quantità


@dataclass
class Parametri:
    altezza: float = 3.0
    altezza_porte: float = 2.10
    altezza_finestre: float = 1.40
    davanzale: float = 1.00
    altezza_rivestimento: float = 2.00
    muro_esterno: float = 0.30
    muro_sottile: float = 0.15  # fino a qui si detraggono tutti i vani
    vano_detratto: float = 4.0  # m²: oltre, il vano si detrae anche nei muri grossi
    non_pavimentato: float = 0.5
    riquadrature: bool = False


# chiave → (nome, parole da cercare nel prezzario, unità, categoria)
LAVORI: dict[str, tuple[str, str, str, str]] = {
    "demolizione_tramezzi": ("Demolizione di tramezzi (fino a 15 cm)", "demolizione muratura una testa", "m²", "Demolizioni"),
    "demolizione_murature": ("Demolizione di murature (oltre 15 cm)", "demolizione muratura mattoni", "m³", "Demolizioni"),
    "demolizione_pavimenti": ("Demolizione dei pavimenti", "demolizione pavimento piastrelle ceramica", "m²", "Demolizioni"),
    "nuovi_tramezzi": ("Nuovi tramezzi (fino a 15 cm)", "parete divisoria lastre cartongesso", "m²", "Opere murarie"),
    "nuove_murature": ("Nuove murature (oltre 15 cm)", "muratura blocchi laterizio", "m²", "Opere murarie"),
    "intonaco": ("Intonaco delle pareti", "intonaco civile interno pareti", "m²", "Finiture"),
    "pavimenti": ("Pavimenti", "pavimento gres porcellanato", "m²", "Finiture"),
    "battiscopa": ("Battiscopa", "zoccolino battiscopa", "m", "Finiture"),
    "rivestimenti": ("Rivestimento delle pareti dei bagni", "rivestimento piastrelle ceramica", "m²", "Finiture"),
    "controsoffitti": ("Controsoffitti", "controsoffitto pannelli fibra minerale", "m²", "Finiture"),
    "tinta_pareti": ("Tinteggiatura delle pareti", "tinteggiatura idropittura superfici interne", "m²", "Finiture"),
    "tinta_soffitti": ("Tinteggiatura dei soffitti", "tinteggiatura idropittura superfici interne", "m²", "Finiture"),
    "porte": ("Porte interne", "porta interna tamburata", "cad", "Serramenti"),
    "finestre": ("Finestre", "serramento alluminio prestazione termica trasmittanza", "m²", "Serramenti"),
}


def _f(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


def _riga(descrizione: str, *fattori: float | None, da: tuple[str, ...], parti: float | None = None, detrazione: bool = False) -> dict[str, Any]:
    r: dict[str, Any] = {"descrizione": descrizione, "da": da}
    if parti is not None:
        r["parti"] = f"{parti:g}"
    for k, v in zip(("lunghezza", "larghezza", "altezza"), fattori, strict=False):
        if v is not None:
            r[k] = _f(v)
    if detrazione:
        r["detrazione"] = True
    return r


def _nome(x: Locale, piani: int) -> str:
    return f"{x.piano} – {x.nome}" if piani > 1 and x.piano else x.nome


def quantita(l: Lettura, scelte: list[str], par: Parametri, locali: dict[str, dict[str, Any]] | None = None,
             aperture: dict[str, dict[str, Any]] | None = None, ricerche: dict[str, str] | None = None, provenienza: bool = False) -> list[Lavorazione]:  # fmt: skip
    """Le lavorazioni scelte (chiavi di LAVORI) con le righe di misura. `locali` e `aperture`: correzioni dell'utente per id
    (nome, altezza, bagno, escluso; larghezza, altezza, escluso). Con `provenienza` ogni riga ha `da`: (che cosa, id del locale o
    dell'elemento, altro), da cui computo_pianta.py ricava la chiave stabile."""
    locali, aperture = locali or {}, aperture or {}
    stanze: dict[str, tuple[Locale, float]] = {}
    for x in l.locali:
        c = locali.get(x.id) or {}
        if not c.get("escluso"):
            y = Locale(**{**x.__dict__, "nome": c.get("nome") or x.nome, "bagno": c.get("bagno", x.bagno)})
            stanze[x.id] = (y, c.get("altezza") or x.altezza or par.altezza)
    vani: list[tuple[Apertura, float, float, float, float]] = []  # apertura, larghezza, altezza, quota inferiore, spessore del muro
    for v in l.aperture:
        c = aperture.get(v.id) or {}
        if c.get("escluso"):
            continue
        porta = v.tipo == PORTE
        alta = c.get("altezza") or v.altezza or (par.altezza_porte if porta else par.altezza_finestre)
        sotto = 0.0 if porta or alta >= 2 else v.davanzale if v.davanzale is not None else par.davanzale
        vani.append((v, c.get("larghezza") or v.larghezza, alta, sotto, v.spessore if v.spessore is not None else par.muro_esterno))
    np = len(l.piani)
    out: list[Lavorazione] = []

    def aggiungi(chiave: str, misure: list[dict[str, Any]], note: str = "") -> None:
        if chiave in scelte and misure:
            if not provenienza:
                misure = [{k: v for k, v in m.items() if k != "da"} for m in misure]
            nome, cerca, um, categoria = LAVORI[chiave]
            out.append(Lavorazione(nome, um=um, categoria=categoria, ricerca=(ricerche or {}).get(chiave) or cerca, misure=misure, note=note))

    superfici, soffitti, zoccoli, tinte, intonaci, piastrelle = [], [], [], [], [], []
    for x, h in stanze.values():
        nome = _nome(x, np)
        pianta = _riga(nome, *x.lati, da=("superficie", x.id)) if x.lati else _riga(f"{nome}, superficie", x.area, da=("superficie", x.id))
        superfici.append(pianta)
        soffitti.append(pianta)
        superfici += [_riga(f"{nome}, a detrarre pilastro", a, da=("pilastro", x.id, _f(a)), detrazione=True) for a, _ in x.pilastri if a > par.non_pavimentato]
        miei = [v for v in vani if x.id in v[0].locali]
        rivestito = min(par.altezza_rivestimento, h) if x.bagno else 0.0
        if x.bagno:
            piastrelle.append(_riga(f"{nome}, perimetro", x.perimetro, None, rivestito, da=("perimetro", x.id)))
            for v, larga, alta, sotto, _ in miei:
                if (coperta := min(sotto + alta, rivestito) - sotto) > 0:
                    piastrelle.append(_riga(f"{nome}, a detrarre {v.id}", larga, None, coperta, da=("vano", x.id, v.id), detrazione=True))
        else:
            zoccoli.append(_riga(f"{nome}, perimetro", x.perimetro, da=("perimetro", x.id)))
            zoccoli += [_riga(f"{nome}, a detrarre {v.id}", larga, da=("vano", x.id, v.id), detrazione=True) for v, larga, _, sotto, _ in miei if not sotto]
        for elenco, da in ((tinte, rivestito), (intonaci, 0.0)):
            if h - da <= 0:
                continue
            elenco.append(_riga(f"{nome}, perimetro", x.perimetro, None, h - da, da=("perimetro", x.id)))
            elenco += [_riga(f"{nome}, pilastro", p, None, h - da, da=("pilastro", x.id, _f(p))) for _, p in x.pilastri]
            for v, larga, alta, sotto, s in miei:
                if s > par.muro_sottile + 0.005 and larga * alta <= par.vano_detratto:
                    continue  # vuoto per pieno
                scoperta = min(sotto + alta, h) - max(sotto, da)
                if scoperta > 0:
                    elenco.append(_riga(f"{nome}, a detrarre {v.id}", larga, None, scoperta, da=("vano", x.id, v.id), detrazione=True))
                    if par.riquadrature:
                        elenco.append(_riga(f"{nome}, riquadratura {v.id}", larga + 2 * scoperta, s / 2, da=("riquadratura", x.id, v.id)))

    def muri(tipo: str, sottili: bool, a_superficie: bool = False) -> list[dict[str, Any]]:
        righe = []
        for e in l.elementi:
            if e.tipo == tipo and (e.spessore <= par.muro_sottile + 0.005) == sottili:
                nome = f"{e.piano} – {e.id}" if np > 1 and e.piano else e.id
                righe.append(_riga(f"{nome}, spessore {e.spessore * 100:.0f} cm", e.lunghezza, None if sottili or a_superficie else e.spessore, par.altezza, da=("muro", e.id)))
        return righe

    alzata = f"Altezza di {_f(par.altezza)} m per tutti i muri: controlla. Un vano porta interrotto nel disegno non è contato"
    aggiungi("demolizione_tramezzi", muri(DEMOLIZIONI, True), alzata)
    aggiungi("demolizione_murature", muri(DEMOLIZIONI, False), alzata)
    aggiungi("demolizione_pavimenti", superfici)
    aggiungi("nuovi_tramezzi", muri(COSTRUZIONI, True), alzata)
    aggiungi("nuove_murature", muri(COSTRUZIONI, False, True), alzata)
    aggiungi("intonaco", intonaci, FONTI["pareti"])
    aggiungi("pavimenti", superfici, FONTI["pavimenti"])
    aggiungi("battiscopa", zoccoli)
    aggiungi("rivestimenti", piastrelle, FONTI["rivestimenti"])
    aggiungi("controsoffitti", soffitti)
    aggiungi("tinta_pareti", tinte, FONTI["pareti"])
    aggiungi("tinta_soffitti", soffitti)
    porte: dict[tuple[str, str], int] = {}
    finestre: dict[tuple[str, str], int] = {}
    for v, larga, alta, _, _ in vani:
        if any(i in stanze for i in v.locali):
            gruppo = porte if v.tipo == PORTE else finestre
            gruppo[_f(larga), _f(alta)] = gruppo.get((_f(larga), _f(alta)), 0) + 1
    aggiungi("porte", [{"descrizione": f"luce {a} × {b}", "parti": str(n), "da": ("luce", "", f"{a} × {b}")} for (a, b), n in sorted(porte.items())])
    aggiungi("finestre", [{"descrizione": f"luce {a} × {b}", "parti": str(n), "larghezza": a, "altezza": b, "da": ("luce", "", f"{a} × {b}")} for (a, b), n in sorted(finestre.items())])
    return out
