"""Preparazione di una nuvola di punti per il visualizzatore: si legge a flusso, si sfoltisce su una griglia e si divide in
ottanti con i livelli di dettaglio. Gira in un processo a parte del worker (worker/src/bim_nuvole.py), con la memoria limitata:

    python -m common.bim.nuvole_prepara '{"sorgente": …, "uscita": …, "temporanei": …, "passo_mm": 5, "punti_massimi": …}'

e scrive su stdout righe JSON: {"avanzamento": 0-100}, poi {"esito": {…}} oppure {"errore": "…"}.

1. Primo passaggio: ingombro, punti per cella da 1 m, colore a 8 o 16 bit, intensità; se i punti superano il massimo, quanti
   ne resterebbero con passi via via più larghi (conteggio per campioni di celle, a memoria costante).
2. Secondo passaggio: i punti vanno in secchi su disco, uno per ottante con al massimo SECCHIO punti.
3. Un secchio per volta: un punto per cella della griglia (un punto misurato, mai una media), poi i livelli. In ogni nodo resta
   un punto per cella di 1/64 del suo lato, gli altri scendono: la somma dei nodi da radice a foglia è la nuvola intera.

Coordinate: metri del file (Z in alto) meno `origine`, che sono metri interi; dentro si usano interi di 1/8192 m (0,12 mm).

punti.bin: per ogni nodo n × [x, y, z, intensità] uint16 e poi n × [r, g, b, resto] uint8, little endian. La posizione nel cubo
del nodo ha 18 bit per asse: (x · 4 + resto & 3) / 2^18 · lato; per y e z i bit di `resto` sono 2-3 e 4-5.
indice.json: {formato, origine, lato, passo_mm, punti, riquadro, colore, intensita, nodi: [[livello, x, y, z, byte, punti], …]}."""

from __future__ import annotations

import json
import os
import resource
import shutil
import sys
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from common.bim.archivio import MARGINE_DISCO
from common.bim.nuvole import BYTE_PUNTO, INDICE, PUNTI, UNITA, NuvolaNonValida
from common.bim.nuvole_lettori import apri

UNITA_METRO = 13  # 2^13 parti per metro
GRIGLIA = 6  # 2^6 celle per lato in ogni nodo
SECCHIO = 3_000_000
FOGLIA = 24_000  # un nodo con meno punti non si divide
POCHI = 1500  # un figlio con meno punti resta nel padre
CELLE = 4_000_000  # celle tenute nel primo passaggio: oltre, si raddoppia il lato
CAMPIONE = 40_000
PASSI, RAPPORTO = 40, 1.15  # passi provati e quanto cresce ognuno sul precedente
_MEZZO = 1 << 20
_REC = np.dtype([("p", "<i4", 3), ("i", "<u2"), ("c", "u1", 3), ("r", "u1")])


class _Spazio(NuvolaNonValida):
    pass


def _impacca(c: np.ndarray) -> np.ndarray:
    """Tre interi da 21 bit in un int64."""
    return (c[:, 0] << 42) | (c[:, 1] << 21) | c[:, 2]


def _cella(c: np.ndarray) -> np.ndarray:
    """Chiave di una cella. Più di 21 bit per asse non ci stanno: allora un'impronta (due celle diverse uguali: una su 10^12)."""
    if not c.size or c.max() < 1 << 21:
        return _impacca(c)
    return _impronte(c)


def _impronte(c: np.ndarray) -> np.ndarray:
    return _mescola(c[:, 0] * 73_856_093 ^ _mescola(c[:, 1] * 19_349_663 ^ _mescola(c[:, 2] * 83_492_791).astype(np.int64)).astype(np.int64))


def _spacca(k: np.ndarray) -> np.ndarray:
    m = (1 << 21) - 1
    return np.column_stack([k >> 42, (k >> 21) & m, k & m])


def _mescola(k: np.ndarray) -> np.ndarray:
    """Impronta a 64 bit ben distribuita (finale di splitmix64)."""
    h = k.astype(np.uint64)
    h ^= h >> np.uint64(30)
    h *= np.uint64(0xBF58476D1CE4E5B9)
    h ^= h >> np.uint64(27)
    h *= np.uint64(0x94D049BB133111EB)
    return h ^ (h >> np.uint64(31))


class _Conta:
    """Quante celle diverse di lato [passo] metri: si tengono solo quelle la cui impronta comincia con `bit` zeri."""

    def __init__(self, passo: float, bit: int = 0):
        self.passo, self.bit, self.visti = passo, bit, np.empty(0, np.uint64)

    def vedi(self, d: np.ndarray) -> None:
        c = np.floor(d / self.passo).astype(np.int64)
        h = _impronte(c)
        if self.bit:
            h = h[h >> np.uint64(64 - self.bit) == 0]
        self.visti = np.union1d(self.visti, h)
        while len(self.visti) > CAMPIONE:
            self.bit += 1
            self.visti = self.visti[self.visti >> np.uint64(64 - self.bit) == 0]

    @property
    def quante(self) -> int:
        return len(self.visti) << self.bit


def _uno_per_cella(chiavi: np.ndarray) -> np.ndarray:
    return np.unique(chiavi, return_index=True)[1]


def _chiave_passo(p: np.ndarray, passo: float, fase: np.ndarray) -> np.ndarray:
    """Cella della griglia di sfoltimento; [passo] in unità intere, 0 = solo i doppioni esatti. Con [fase] la griglia è la stessa
    del conto del primo passaggio: un muro a cavallo di due celle ne occupa il doppio."""
    c = np.floor((p + fase) / passo).astype(np.int64) if passo else p.astype(np.int64)
    return _cella(c)


def _scrivibile(dove: Path, serve: int, cosa: str) -> None:
    libero = shutil.disk_usage(dove).free
    if libero < serve + MARGINE_DISCO:
        raise _Spazio(f"Spazio insufficiente per {cosa}: servono {_mb(serve + MARGINE_DISCO)} MB, liberi {_mb(libero)} MB. "
                      "Liberare spazio, poi «Prepara di nuovo»")  # fmt: skip


def _mb(n: int) -> str:
    return f"{-(-n // 1048576):,}".replace(",", ".")


# --- primo passaggio --------------------------------------------------------------------------------


class _Misure:
    def __init__(self):
        self.validi = self.scartati = 0
        self.rif: np.ndarray | None = None
        self.min, self.max = np.full(3, np.inf), np.full(3, -np.inf)
        self.salto = 0  # lato delle celle = 2^salto metri
        self.chiavi, self.conti = np.empty(0, np.int64), np.empty(0, np.int64)
        self._attesa: list[tuple[np.ndarray, np.ndarray]] = []
        self.colore = self.intensita = False
        self.colore_max = 0.0
        self.campioni: list[np.ndarray] = []

    def vedi(self, xyz: np.ndarray, rgb, i) -> np.ndarray:
        """Aggiorna le misure e restituisce le coordinate relative al riferimento (servono anche a contare i passi)."""
        if self.rif is None:
            self.rif = np.floor(xyz.min(axis=0))
        d = xyz - self.rif
        self.validi += len(d)
        self.min, self.max = np.minimum(self.min, xyz.min(axis=0)), np.maximum(self.max, xyz.max(axis=0))
        if np.abs(d).max() >= _MEZZO / 2:
            raise NuvolaNonValida("I punti sono sparsi su centinaia di chilometri: l'unità di misura indicata è sbagliata o il file ha punti errati")
        c = (np.floor(d).astype(np.int64) >> self.salto) + (_MEZZO >> self.salto)
        self._attesa.append(np.unique(_impacca(c), return_counts=True))
        if sum(len(k) for k, _ in self._attesa) > CELLE // 2:
            self.unisci()
        if rgb is not None:
            self.colore, self.colore_max = True, max(self.colore_max, float(rgb.max()))
        if i is not None:
            self.intensita = True
            self.campioni.append(np.asarray(i[:: max(1, len(i) // 4000)], np.float32))
        return d

    def unisci(self) -> None:
        chiavi = np.concatenate([self.chiavi, *(k for k, _ in self._attesa)])
        conti = np.concatenate([self.conti, *(n for _, n in self._attesa)])
        self._attesa = []
        while True:
            self.chiavi, dove = np.unique(chiavi, return_inverse=True)
            self.conti = np.bincount(dove, weights=conti, minlength=len(self.chiavi)).astype(np.int64)
            if len(self.chiavi) <= CELLE:
                return
            self.salto += 1
            chiavi, conti = _impacca(_spacca(self.chiavi) >> 1), self.conti


def _filtra(lettore, unita: float, asse_su: str):
    """Blocchi in metri e Z in alto, senza le coordinate non valide; (…, scartati)."""
    for xyz, rgb, i in lettore.blocchi():
        buoni = np.isfinite(xyz).all(axis=1)
        scartati = len(xyz) - int(buoni.sum())
        if scartati:
            xyz, rgb, i = xyz[buoni], None if rgb is None else rgb[buoni], None if i is None else i[buoni]
        if not len(xyz):
            continue
        if asse_su == "y":
            xyz = np.column_stack([xyz[:, 0], -xyz[:, 2], xyz[:, 1]])
        yield (xyz * unita if unita != 1 else xyz), rgb, i, scartati


def _isolati(celle: np.ndarray, conti: np.ndarray) -> float:
    """Quante volte l'ingombro intero supera quello del 99,9% dei punti."""
    peggio = 1.0
    for asse in range(3):
        ordine = np.argsort(celle[:, asse])
        c, somma = celle[ordine, asse], np.cumsum(conti[ordine])
        a, b = np.searchsorted(somma, [somma[-1] * 0.0005, somma[-1] * 0.9995])
        peggio = max(peggio, (c[-1] - c[0] + 1) / (c[min(b, len(c) - 1)] - c[a] + 1))
    return peggio


# --- ottanti ----------------------------------------------------------------------------------------


def _piano(celle: np.ndarray, conti: np.ndarray, k: int) -> tuple[np.ndarray, list[tuple[int, tuple[int, int, int], int]]]:
    """Secchio di ogni cella: il nodo più alto con al massimo SECCHIO punti (al limite, la cella)."""
    di = np.full(len(celle), -1, np.int64)
    secchi: list[tuple[int, tuple[int, int, int], int]] = []
    liberi = np.arange(len(celle))
    for d in range(k + 1):
        nodi, dove = np.unique(_impacca(celle[liberi] >> (k - d)), return_inverse=True)
        quanti = np.bincount(dove, weights=conti[liberi]).astype(np.int64)
        chiusi = quanti <= SECCHIO if d < k else np.ones(len(nodi), bool)
        numero = np.full(len(nodi), -1, np.int64)
        for j in np.flatnonzero(chiusi):
            numero[j] = len(secchi)
            secchi.append((d, tuple(int(v) for v in _spacca(nodi[j : j + 1])[0]), int(quanti[j])))
        di[liberi] = numero[dove]
        liberi = liberi[~chiusi[dove]]
        if not len(liberi):
            break
    return di, secchi


class _Scrittore:
    def __init__(self, percorso: Path, lato_bit: int):
        self.f = open(percorso, "wb")  # noqa: SIM115 - chiuso da chi lo crea
        self.dove, self.lato_bit = percorso.parent, lato_bit
        self.byte = self.punti = self._controllati = 0
        self.nodi: list[list[int]] = []

    def nodo(self, d: int, n: tuple[int, int, int], r: np.ndarray) -> None:
        m = self.lato_bit - d
        q = r["p"].astype(np.int64) - (np.array(n, np.int64) << m)
        q = q << (18 - m) if m <= 18 else np.minimum((q + (1 << (m - 19))) >> (m - 18), (1 << 18) - 1)
        a, b = np.empty((len(r), 4), "<u2"), np.empty((len(r), 4), np.uint8)
        a[:, :3], a[:, 3] = q >> 2, r["i"]
        b[:, :3], b[:, 3] = r["c"], (q[:, 0] & 3) | (q[:, 1] & 3) << 2 | (q[:, 2] & 3) << 4
        self.nodi.append([d, *n, self.byte, len(r)])
        self.f.write(a.tobytes())
        self.f.write(b.tobytes())
        self.byte += len(r) * BYTE_PUNTO
        self.punti += len(r)
        if self.byte - self._controllati > 64 * 1024 * 1024:
            self._controllati = self.byte
            _scrivibile(self.dove, 0, "i punti preparati")


def _livelli(r: np.ndarray, d0: int, k: int, alti: dict, w: _Scrittore) -> None:
    """Assegna i punti di un secchio (nodo di livello [d0]) ai nodi: quelli sopra si accumulano in [alti]."""
    p = r["p"]
    resto = np.arange(len(r))
    for d in range(d0):
        presi = _uno_per_cella(_cella(p[resto].astype(np.int64) >> max(0, k - d - GRIGLIA)))
        # non oltre un quarto dei punti del secchio in ogni livello: ai nodi in basso deve restare qualcosa
        # (i punti sono già mescolati: i primi nell'ordine sono un campione, non un angolo)
        presi = np.sort(presi)[: max(1, len(resto) // 4)]
        scelti = resto[presi]
        if len(scelti):
            alti.setdefault((d, *(int(v) for v in p[scelti[0]].astype(np.int64) >> (k - d))), []).append(r[scelti])
            resto = np.delete(resto, presi)
    r = r[resto]  # quelli saliti non sono più di questo secchio
    p, resto = r["p"], np.arange(len(r))
    livello, nodo = np.empty(len(r), np.int64), np.empty(len(r), np.int64)
    d = d0
    while len(resto):
        q = p[resto].astype(np.int64)
        suoi, dove, quanti = np.unique(_impacca(q >> (k - d)), return_inverse=True, return_counts=True)
        fermi = quanti[dove] <= FOGLIA if d < min(k, 20) else np.ones(len(resto), bool)
        if not fermi.all():
            scendono = np.flatnonzero(~fermi)
            fermi[scendono[_uno_per_cella(_cella(q[scendono] >> max(0, k - d - GRIGLIA)))]] = True
            scendono = np.flatnonzero(~fermi)
            _, figlio, n = np.unique(_impacca(q[scendono] >> (k - d - 1)), return_inverse=True, return_counts=True)
            fermi[scendono[n[figlio] < POCHI]] = True
        livello[resto[fermi]], nodo[resto[fermi]] = d, suoi[dove[fermi]]
        resto = resto[~fermi]
        d += 1
    livelli = np.lexsort((nodo, livello))
    r, livello, nodo = r[livelli], livello[livelli], nodo[livelli]
    tagli = np.flatnonzero((np.diff(livello) != 0) | (np.diff(nodo) != 0)) + 1
    for a, b in zip([0, *tagli], [*tagli, len(r)], strict=True):
        if b > a:
            w.nodo(int(livello[a]), tuple(int(v) for v in _spacca(nodo[a : a + 1])[0]), r[a:b])


# --- tutto ------------------------------------------------------------------------------------------


def prepara(sorgente: Path, uscita: Path, temporanei: Path, *, passo_mm: float = 5, punti_massimi: int = 20_000_000,
            punti_letti_massimi: int = 500_000_000, unita: str = "m", asse_su: str = "z",
            avanza: Callable[[int], None] = lambda _n: None) -> dict[str, Any]:  # fmt: skip
    inizio = time.monotonic()
    lettore = apri(sorgente)
    totale = lettore.punti
    if totale > punti_letti_massimi:
        raise NuvolaNonValida(f"Il file ha {totale / 1e6:,.0f} milioni di punti, il massimo è {punti_letti_massimi / 1e6:,.0f}: sfoltirlo prima, "
                              "o alzare il limite in Rilievi → Limiti".replace(",", "."))  # fmt: skip
    fattore, avvisi = UNITA[unita], list(lettore.avvisi)

    # 1. misure
    m = _Misure()
    base = max(passo_mm, 1.0) / 1000
    # il conto serve preciso solo vicino al massimo: si comincia già da un campione
    bit = max(0, int(punti_massimi / CAMPIONE).bit_length() - 1)
    conte = [_Conta(base * RAPPORTO**j, bit) for j in range(PASSI)] if totale > punti_massimi else []
    letti = 0
    for xyz, rgb, i, scartati in _filtra(lettore, fattore, asse_su):
        letti += len(xyz) + scartati
        m.scartati += scartati
        d = m.vedi(xyz, rgb, i)
        for c in conte:
            c.vedi(d)
        conte = [c for c in conte if c is conte[-1] or c.quante <= punti_massimi * 1.1]  # il conto cresce soltanto
        avanza(int(35 * letti / totale))
    if not m.validi:
        raise NuvolaNonValida("Nel file non c'è nessun punto con coordinate valide")
    m.unisci()
    if m.scartati:
        avvisi.append(f"{m.scartati} punti senza coordinate valide non sono stati usati")
    passo = passo_mm / 1000
    if m.validi > punti_massimi:
        adatto = next((c for c in conte if c.quante <= punti_massimi * 0.98), None)
        passo = adatto.passo if adatto else conte[-1].passo * (conte[-1].quante / punti_massimi) ** 0.55
        if passo > passo_mm / 1000 + 1e-9:
            avvisi.append(f"Sfoltimento allargato da {passo_mm:g} a {passo * 1000:.1f} mm per restare entro {punti_massimi / 1e6:g} milioni di punti")
    if getattr(lettore, "singola", False) and max(np.abs(m.min).max(), np.abs(m.max).max()) / fattore > 32768:
        avvisi.append("Il file ha coordinate grandi in precisione singola: i punti sono già arrotondati di qualche millimetro o più")

    celle = _spacca(m.chiavi)
    minimo = celle.min(axis=0)
    celle -= minimo
    kc = int(np.ceil(np.log2(celle.max() + 1))) if celle.max() else 0
    k = kc + m.salto + UNITA_METRO
    if k > 30:
        raise NuvolaNonValida("I punti sono sparsi su più di 130 chilometri: l'unità di misura indicata è sbagliata o il file ha punti errati")
    if (volte := _isolati(celle, m.conti)) > 10:
        avvisi.append(f"Pochi punti isolati allargano l'ingombro di {volte:.0f} volte: conviene toglierli e caricare di nuovo il file")
    origine = m.rif + ((minimo - (_MEZZO >> m.salto)) << m.salto)
    pieno = lettore.colore_pieno or (255.0 if m.colore_max <= 255 else 65535.0)
    basso, alto = (float(v) for v in np.percentile(np.concatenate(m.campioni), [1, 99])) if m.intensita else (0.0, 1.0)
    if m.colore and not m.colore_max:
        m.colore = False  # campo presente ma mai riempito
    if m.intensita and alto <= basso:
        m.intensita = False

    # 2. secchi
    di, secchi = _piano(celle, m.conti, kc)
    chiavi_celle = _impacca(celle)
    ordine = np.argsort(chiavi_celle)
    chiavi_celle, di = chiavi_celle[ordine], di[ordine]
    parti = passo * (1 << UNITA_METRO)
    fase = (origine - m.rif) * (1 << UNITA_METRO) % parti if parti else np.zeros(3)
    temporanei.mkdir(parents=True, exist_ok=True)
    uscita.mkdir(parents=True, exist_ok=True)
    _scrivibile(uscita, min(m.validi, punti_massimi) * BYTE_PUNTO, "i punti preparati")
    letti = passati = 0
    scritti = [0] * len(secchi)
    for xyz, rgb, i, scartati in _filtra(lettore, fattore, asse_su):
        letti += len(xyz) + scartati
        r = np.zeros(len(xyz), _REC)
        r["p"] = np.clip(np.rint((xyz - origine) * (1 << UNITA_METRO)), 0, (1 << k) - 1)
        if m.colore and rgb is not None:
            r["c"] = rgb if pieno == 255.0 and rgb.dtype == np.uint8 else np.clip(np.asarray(rgb, np.float64) * (255.0 / pieno) + 0.5, 0, 255)
        else:
            r["c"] = 200
        if m.intensita:
            r["i"] = np.clip((np.asarray(i, np.float64) - basso) / (alto - basso) * 65535, 0, 65535)
        r = r[_uno_per_cella(_chiave_passo(r["p"], parti, fase))]
        # l'arrotondamento può portare un punto nella cella accanto, che può non esserci: si prende la più vicina nell'ordine
        dove = np.searchsorted(chiavi_celle, _impacca(r["p"].astype(np.int64) >> (UNITA_METRO + m.salto)))
        s = di[np.minimum(dove, len(di) - 1)]
        fila = np.argsort(s, kind="stable")
        r, s = r[fila], s[fila]
        numeri, inizi = np.unique(s, return_index=True)
        _scrivibile(temporanei, r.nbytes, "la preparazione (file provvisori)")
        for n, a, b in zip(numeri, inizi, [*inizi[1:], len(s)], strict=True):
            with open(temporanei / f"{n}.s", "ab") as f:
                r[a:b].tofile(f)
            scritti[n] += int(b - a)
        passati += len(r)
        avanza(35 + int(35 * letti / totale))

    # 3. ottanti
    provvisorio = uscita / f".{uuid.uuid4().hex}.tmp"
    w = _Scrittore(provvisorio, k)
    caso = np.random.default_rng(1)
    alti: dict[tuple[int, int, int, int], list[np.ndarray]] = {}
    fatti = 0
    try:
        with w.f:
            for n, (d0, _nodo, _) in enumerate(secchi):
                if not scritti[n]:
                    continue
                r = np.empty(0, _REC)
                with open(temporanei / f"{n}.s", "rb") as f:
                    while len(pezzo := np.fromfile(f, _REC, SECCHIO)):
                        r = np.concatenate([r, pezzo]) if len(r) else pezzo
                        r = r[_uno_per_cella(_chiave_passo(r["p"], parti, fase))]
                (temporanei / f"{n}.s").unlink()
                caso.shuffle(r)
                _livelli(r, d0, k, alti, w)
                fatti += scritti[n]
                avanza(70 + int(29 * fatti / max(1, passati)))
            for (d, *nodo), pezzi in sorted(alti.items(), key=lambda x: x[0]):
                w.nodo(d, tuple(nodo), np.concatenate(pezzi))
            w.f.flush()
            os.fsync(w.f.fileno())
        indice = {
            "formato": 1, "origine": [float(v) for v in origine], "lato": (1 << k) / (1 << UNITA_METRO), "passo_mm": round(passo * 1000, 2),
            "punti": w.punti, "punti_originali": m.validi, "griglia": 1 << GRIGLIA, "colore": m.colore, "intensita": m.intensita,
            "riquadro": [round(float(v), 4) for v in (*m.min, *m.max)], "nodi": sorted(w.nodi, key=lambda x: x[:4]),
        }  # fmt: skip
        testo = uscita / f".{uuid.uuid4().hex}.json"
        testo.write_text(json.dumps(indice, separators=(",", ":")))
        os.replace(provvisorio, uscita / PUNTI)
        os.replace(testo, uscita / INDICE)
    finally:
        provvisorio.unlink(missing_ok=True)
    avanza(100)
    return {
        "punti_originali": m.validi, "punti": w.punti, "spazio_dati": w.byte + (uscita / INDICE).stat().st_size, "nodi": len(w.nodi),
        "livelli": max(x[0] for x in w.nodi) + 1, "passo_mm": round(passo * 1000, 2), "riquadro": indice["riquadro"], "colore": m.colore,
        "intensita": m.intensita, "avvisi": avvisi, "secondi": round(time.monotonic() - inizio, 1),
        "memoria_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
    }  # fmt: skip


def main() -> int:
    a = json.loads(sys.argv[1])
    ultimo = [-1, 0.0]

    def dillo(**dati) -> None:
        print(json.dumps(dati, ensure_ascii=False), flush=True)

    def avanza(n: int) -> None:
        if n != ultimo[0] and time.monotonic() - ultimo[1] > 1:
            ultimo[:] = n, time.monotonic()
            dillo(avanzamento=min(100, n))

    if memoria := a.pop("memoria_mb", 0):
        resource.setrlimit(resource.RLIMIT_DATA, (memoria * 1024 * 1024,) * 2)
    try:
        esito = prepara(Path(a.pop("sorgente")), Path(a.pop("uscita")), Path(a.pop("temporanei")), avanza=avanza, **a)
    except NuvolaNonValida as e:
        dillo(errore=str(e))
        return 2
    except MemoryError:
        dillo(errore="La preparazione ha superato la memoria concessa: alzarla in Rilievi → Limiti, o usare un passo di sfoltimento più largo")
        return 2
    except ImportError as e:
        dillo(errore=f"Sul server manca un componente per questo formato ({e.name}): aggiornare l'immagine del worker")
        return 2
    except OSError as e:
        dillo(guasto=f"Errore di lettura o scrittura: {e.strerror or type(e).__name__}")
        return 3
    dillo(esito=esito)
    return 0


if __name__ == "__main__":
    sys.exit(main())
