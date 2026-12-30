"""BIM → Verifica progetto: gruppi di interferenze, da guardare e segnalare insieme (progettazione/aura_bim_2.md).

Criteri: «elemento» (un tubo che attraversa dodici pareti è un problema solo), «vicinanza» (interferenze a meno di una
distanza, a catena), «piano». Ogni esito sta in un gruppo solo. Modulo puro: riceve gli esiti e restituisce i gruppi; con
5.000 esiti risponde in una frazione di secondo (common/tests/test_bim_raggruppa.py)."""

from __future__ import annotations

import hashlib
import heapq
import math
from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Any

from common.bim.classi import nomi_italiani

CRITERI = ("elemento", "vicinanza", "piano")
DISTANZA_M = 1.0
SENZA_PIANO = "Piano non indicato"


class CriterioNonValido(ValueError):
    pass


def _lato(e: dict, lato: str) -> dict:
    x = e.get(lato)
    return x if isinstance(x, dict) else {}


def _identita(e: dict, lato: str) -> str:
    """GUID e, se manca, modello e id: lo stesso elemento in due modelli (stesso GUID) è un elemento solo."""
    x = _lato(e, lato)
    return str(x["guid"]) if x.get("guid") else f"{x.get('modello')}:{x.get('id')}"


def centro(e: dict) -> tuple[float, float, float] | None:
    """Dov'è l'interferenza: il punto trovato o il centro del riquadro."""
    try:
        if (p := e.get("punto")) and len(p) == 3:
            c = tuple(float(x) for x in p)
        elif (b := e.get("box")) and len(b) == 6:
            c = tuple((float(b[i]) + float(b[i + 3])) / 2 for i in range(3))
        else:
            return None
    except (TypeError, ValueError):
        return None
    return c if all(map(math.isfinite, c)) else None


def nome_elemento(x: dict) -> str:
    """«Muro Parete 1»: la classe con il suo nome italiano, come nell'app e nel visualizzatore."""
    classe = x.get("classe")
    return " ".join(str(v) for v in (nomi_italiani().get(classe, classe), x.get("nome")) if v) or str(x.get("guid") or "elemento")


def _per_elemento(esiti: list[dict]) -> list[tuple[str, dict[str, Any], list[int]]]:
    """L'elemento con più interferenze prende le sue, poi si ricomincia con quelle rimaste."""
    di: dict[str, list[int]] = defaultdict(list)
    lati = []
    for i, e in enumerate(esiti):
        coppia = {k: lato for lato in ("b", "a") if (k := _identita(e, lato))}
        lati.append(coppia)
        for k in coppia:
            di[k].append(i)
    resto = {k: len(v) for k, v in di.items()}
    presi = [False] * len(esiti)
    coda = [(-n, k) for k, n in resto.items()]
    heapq.heapify(coda)
    gruppi = []
    while coda:
        n, k = heapq.heappop(coda)
        if -n != resto[k]:  # nel frattempo altri gli hanno preso qualche interferenza
            if resto[k]:
                heapq.heappush(coda, (-resto[k], k))
            continue
        if not resto[k]:
            continue
        suoi = [i for i in di[k] if not presi[i]]
        for i in suoi:
            presi[i] = True
            for altro in lati[i]:
                resto[altro] -= 1
        x = _lato(esiti[suoi[0]], lati[suoi[0]][k])
        gruppi.append((k, {"titolo": nome_elemento(x), "elemento": {c: x.get(c) for c in ("guid", "classe", "nome", "modello", "versione")}}, suoi))
    return gruppi


class _Insiemi:
    """Union-find."""

    def __init__(self, n: int):
        self.padre = list(range(n))

    def radice(self, i: int) -> int:
        while self.padre[i] != i:
            self.padre[i] = self.padre[self.padre[i]]
            i = self.padre[i]
        return i

    def unisci(self, i: int, j: int) -> None:
        i, j = self.radice(i), self.radice(j)
        if i != j:
            self.padre[max(i, j)] = min(i, j)


def _vicine(punti: list[tuple[int, tuple[float, float, float]]], quanti: int, distanza: float) -> _Insiemi:
    """Componenti connesse: i punti a non più di [distanza] stanno insieme, a catena. In una casella di lato d/√3 i punti sono
    tutti vicini fra loro: restano da confrontare solo caselle diverse, e solo finché non sono già nello stesso gruppo."""
    insiemi = _Insiemi(quanti)
    lato = distanza / math.sqrt(3) * (1 - 1e-9)
    caselle: dict[tuple[int, int, int], list[tuple[int, tuple[float, float, float]]]] = defaultdict(list)
    for i, p in punti:
        caselle[tuple(math.floor(x / lato) for x in p)].append((i, p))
    for dentro in caselle.values():
        for i, _ in dentro[1:]:
            insiemi.unisci(dentro[0][0], i)
    passi = [(x, y, z) for x in range(-2, 3) for y in range(-2, 3) for z in range(-2, 3) if (x, y, z) > (0, 0, 0)]
    d2 = distanza * distanza * (1 + 1e-9)
    for (cx, cy, cz), qui in caselle.items():
        for dx, dy, dz in passi:
            la = caselle.get((cx + dx, cy + dy, cz + dz))
            if la is None or insiemi.radice(qui[0][0]) == insiemi.radice(la[0][0]):
                continue
            if _si_toccano(qui, la, d2, distanza):
                insiemi.unisci(qui[0][0], la[0][0])
    return insiemi


def _si_toccano(qui: list, la: list, d2: float, distanza: float) -> bool:
    if len(qui) * len(la) > 256:  # caselle affollate: solo i punti vicini al riquadro dell'altra
        for _ in range(2):
            basso = [min(p[k] for _, p in la) - distanza for k in range(3)]
            alto = [max(p[k] for _, p in la) + distanza for k in range(3)]
            qui, la = la, [x for x in qui if all(basso[k] <= x[1][k] <= alto[k] for k in range(3))]
            if not la:
                return False
    return any((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2 <= d2 for _, p in qui for _, q in la)


def _per_vicinanza(esiti: list[dict], distanza: float) -> list[tuple[str, dict[str, Any], list[int]]]:
    punti = [(i, c) for i, e in enumerate(esiti) if (c := centro(e)) is not None]
    insiemi = _vicine(punti, len(esiti), distanza)
    zone: dict[int, list[int]] = defaultdict(list)
    for i in range(len(esiti)):  # un esito senza posizione sta da solo
        zone[insiemi.radice(i)].append(i)
    gruppi = []
    for dentro in zone.values():
        piani = sorted({p for i in dentro if (p := piano_di(esiti[i])) != SENZA_PIANO})
        dove = "" if not piani else f" al {piani[0].lower()}" if len(piani) == 1 and piani[0].lower().startswith("piano ") else f" ({', '.join(piani[:3])})"
        presenze = Counter(nome_elemento(_lato(esiti[i], lato)) for i in dentro for lato in ("b", "a"))
        attorno = min(presenze, key=lambda n: (-presenze[n], n))
        # la chiave non dipende dall'ordine degli esiti
        gruppi.append((min(str(esiti[i].get("chiave")) for i in dentro), {"titolo": f"Zona{dove}, attorno a {attorno}"}, dentro))
    return gruppi


def piano_di(e: dict) -> str:
    """Il piano dei due elementi; se stanno su piani diversi, tutti e due."""
    piani = list(dict.fromkeys(str(p) for lato in ("a", "b") if (p := _lato(e, lato).get("piano"))))
    return " / ".join(sorted(piani)) if piani else SENZA_PIANO


def _per_piano(esiti: list[dict]) -> list[tuple[str, dict[str, Any], list[int]]]:
    di: dict[str, list[int]] = defaultdict(list)
    for i, e in enumerate(esiti):
        di[piano_di(e)].append(i)
    return [(k, {"titolo": k, "piano": None if k == SENZA_PIANO else k}, v) for k, v in di.items()]


def riquadro(esiti: list[dict]) -> list[float] | None:
    """Il riquadro che contiene tutte le interferenze."""
    box: list[float] | None = None
    for e in esiti:
        b = e.get("box")
        if not isinstance(b, list) or len(b) != 6 or not all(isinstance(x, int | float) and math.isfinite(x) for x in b):
            c = centro(e)
            if c is None:
                continue
            b = [*c, *c]
        box = list(b) if box is None else [*map(min, box[:3], b[:3]), *map(max, box[3:], b[3:])]
    return box


def raggruppa(esiti: list[dict], criterio: str = "elemento", distanza_m: float = DISTANZA_M) -> list[dict[str, Any]]:
    """I gruppi, dal più numeroso: {id, titolo, conteggio, chiavi, stati, segnalazioni, peggiore_mm, box, …}. `id` è stabile."""
    fanno: dict[str, Callable[[], list]] = {"elemento": lambda: _per_elemento(esiti), "vicinanza": lambda: _per_vicinanza(esiti, distanza_m),
                                            "piano": lambda: _per_piano(esiti)}  # fmt: skip
    if criterio not in fanno:
        raise CriterioNonValido(f"criterio: {', '.join(CRITERI)}")
    if criterio == "vicinanza" and not (isinstance(distanza_m, int | float) and 0.01 <= distanza_m <= 1000):
        raise CriterioNonValido("distanza_m: da 0,01 a 1000 metri")
    fuori = []
    for ancora, altro, indici in fanno[criterio]():
        suoi = [esiti[i] for i in indici]
        stati: dict[str, int] = {}
        for e in suoi:
            s = e.get("stato") or "nuovo"
            stati[s] = stati.get(s, 0) + 1
        misure = [d for e in suoi if isinstance(d := e.get("distanza_mm"), int | float) and not isinstance(d, bool)]
        fuori.append({"id": hashlib.sha256(f"{criterio}|{ancora}".encode()).hexdigest()[:24], **altro, "conteggio": len(suoi),
                      "chiavi": [e["chiave"] for e in suoi], "stati": stati, "peggiore_mm": min(misure) if misure else None,
                      "segnalazioni": sorted({e["segnalazione_id"] for e in suoi if e.get("segnalazione_id")}), "box": riquadro(suoi)})  # fmt: skip
    return sorted(fuori, key=lambda g: (-g["conteggio"], g["titolo"], g["id"]))
