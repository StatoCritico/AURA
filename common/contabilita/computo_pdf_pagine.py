"""Pagine di un PDF come righe di parole con la loro posizione (31/12/2026), per la lettura dei computi (computo_pdf.py).

Le posizioni sono in punti dall'angolo in alto a sinistra della pagina come si vede. Una pagina senza testo ma con un'immagine è una
scansione: la legge Tesseract (ocr.py), sul server. Nessun modello di IA.
"""

from __future__ import annotations

import ctypes
import logging
import statistics
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field

from common.contabilita import ocr

log = logging.getLogger("common.contabilita.computo_pdf")

MAX_PAGINE = 500
MAX_SCANSIONI = 80  # pagine da riconoscere in un file
POCHI_CARATTERI = 12  # sotto, con un'immagine, la pagina è una scansione


class PdfNonValido(ValueError):
    """Messaggio per l'utente."""


@dataclass(slots=True)
class Parola:
    testo: str
    x0: float
    x1: float
    y0: float
    y1: float
    certezza: float = 100.0

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def h(self) -> float:
        return self.y1 - self.y0


@dataclass
class Riga:
    parole: list[Parola]

    @property
    def y0(self) -> float:
        return min(p.y0 for p in self.parole)

    @property
    def y1(self) -> float:
        return max(p.y1 for p in self.parole)

    @property
    def testo(self) -> str:
        return " ".join(p.testo for p in self.parole)


@dataclass
class Pagina:
    numero: int
    larga: float
    alta: float
    righe: list[Riga] = field(default_factory=list)
    tratti: list[tuple[float, float, float]] = field(default_factory=list)  # linee orizzontali: (x0, x1, y)
    scansione: bool = False
    letta: bool = True  # falso: scansione che non si è potuta leggere


def _apri(contenuto: bytes):
    try:
        import pypdfium2 as P
    except ImportError as e:  # pragma: no cover - c'è nelle immagini di API e worker
        raise PdfNonValido("La lettura dei PDF non è disponibile su questo server") from e
    if b"%PDF" not in contenuto[:1024]:
        raise PdfNonValido("Il file non è un PDF")
    try:
        return P.PdfDocument(contenuto)
    except P.PdfiumError as e:
        raise PdfNonValido("Il PDF è protetto da password: togli la protezione e ricaricalo" if "assword" in str(e) else "Il PDF è danneggiato o non si legge") from e


def esame(contenuto: bytes) -> tuple[int, int]:
    """(pagine, pagine scansionate), senza leggerle: serve a scegliere se il lavoro va nel worker."""
    pdf = _apri(contenuto)
    try:
        return len(pdf), sum(_scansione(pdf[i]) for i in range(min(len(pdf), MAX_PAGINE)))
    finally:
        pdf.close()


def _scansione(pagina) -> bool:
    import pypdfium2.raw as R

    tp = pagina.get_textpage()
    try:
        if tp.count_chars() >= POCHI_CARATTERI:
            return False
    finally:
        tp.close()
    return any(o.type == R.FPDF_PAGEOBJ_IMAGE for o in pagina.get_objects(max_depth=3))


def leggi(contenuto: bytes, avanza: Callable[[int, int], None] | None = None) -> list[Pagina]:
    """Le pagine con le righe di parole. [avanza]: chiamata dopo ogni pagina con (lette, totale)."""
    import pypdfium2 as P

    pdf = _apri(contenuto)
    try:
        if len(pdf) > MAX_PAGINE:
            raise PdfNonValido(f"Il PDF ha {len(pdf)} pagine: al massimo {MAX_PAGINE}. Dividilo")
        fuori, scansioni, pronto = [], 0, None
        for i in range(len(pdf)):
            pagina = pdf[i]
            larga, alta = pagina.get_size()
            x = Pagina(i + 1, larga, alta)
            if _scansione(pagina):
                x.scansione = True
                scansioni += 1
                if scansioni > MAX_SCANSIONI:
                    raise PdfNonValido(f"Il PDF ha più di {MAX_SCANSIONI} pagine scansionate: dividilo")
                pronto = ocr.disponibile() if pronto is None else pronto
                x.letta = False
                if pronto:
                    try:
                        with ocr._POSTI:
                            tratti: list[tuple[int, int, int]] = []
                            parole, scala = ocr.leggi_pagina(pagina, i + 1, tratti=tratti)
                        x.righe, x.tratti = _raddrizza(parole, scala, tratti)
                        x.letta = True
                    except (subprocess.SubprocessError, OSError, ValueError, P.PdfiumError) as e:
                        log.warning("Pagina scansionata non letta: %s", type(e).__name__)
            else:
                x.righe = _in_righe(_parole(pagina))
                x.tratti = _tratti(pagina)
            fuori.append(x)
            pagina.close()
            if avanza:
                avanza(i + 1, len(pdf))
        return fuori
    finally:
        pdf.close()


def immagine(contenuto: bytes, numero: int, larghezza: int = 1100) -> bytes | None:
    """La pagina (da 1) in PNG; None se non c'è."""
    pdf = _apri(contenuto)
    try:
        if not 1 <= numero <= len(pdf):
            return None
        pagina = pdf[numero - 1]
        b = pagina.render(scale=min(larghezza / max(pagina.get_width(), 1), 4), grayscale=True)
        grezzi = bytes(b.buffer)
        return _png(b.width, b.height, [grezzi[y * b.stride : y * b.stride + b.width] for y in range(b.height)])
    finally:
        pdf.close()


def _png(w: int, h: int, righe: list[bytes]) -> bytes:
    """PNG in grigio scritto a mano: Pillow non è fra le dipendenze."""
    import struct
    import zlib

    def pezzo(nome: bytes, dati: bytes) -> bytes:
        return struct.pack(">I", len(dati)) + nome + dati + struct.pack(">I", zlib.crc32(nome + dati))

    return (b"\x89PNG\r\n\x1a\n" + pezzo(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + pezzo(b"IDAT", zlib.compress(b"".join(b"\x00" + r for r in righe), 6)) + pezzo(b"IEND", b""))  # fmt: skip


# --------------------------------------------------------------------------- testo


def _alla_vista(pagina) -> Callable[[float, float], tuple[float, float]]:
    """Dalle coordinate del PDF (origine in basso a sinistra, prima della rotazione) a quelle della pagina come si vede."""
    x0, y0, x1, y1 = pagina.get_cropbox(fallback_ok=True)
    rotazione = pagina.get_rotation() % 360
    if rotazione == 90:
        return lambda x, y: (y - y0, x - x0)
    if rotazione == 180:
        return lambda x, y: (x1 - x, y - y0)
    if rotazione == 270:
        return lambda x, y: (y1 - y, x1 - x)
    return lambda x, y: (x - x0, y1 - y)


def _parole(pagina) -> list[Parola]:
    """Caratteri uniti in parole dalla posizione: due colonne vicine restano separate anche se nel PDF non c'è uno spazio."""
    import pypdfium2.raw as R

    tp, vista = pagina.get_textpage(), _alla_vista(pagina)
    larga, alta = pagina.get_size()
    fuori: list[Parola] = []
    lettere: list[str] = []
    box = [0.0, 0.0, 0.0, 0.0]
    try:
        riquadro = R.FS_RECTF()
        sin, des, giu, su = (ctypes.c_double() for _ in range(4))

        def chiudi() -> None:
            t = "".join(lettere).strip()
            if t and box[0] < larga + 2 and box[1] > -2 and box[2] < alta + 2 and box[3] > -2:
                fuori.append(Parola(t, *box))
            lettere.clear()

        for i in range(tp.count_chars()):
            codice = R.FPDFText_GetUnicode(tp, i)
            if codice in (0, 9, 10, 13, 32, 160, 0x2007, 0x202F):
                chiudi()
                continue
            if R.FPDFText_GetLooseCharBox(tp, i, riquadro):
                a, b = vista(riquadro.left, riquadro.top), vista(riquadro.right, riquadro.bottom)
            elif R.FPDFText_GetCharBox(tp, i, sin, des, giu, su):
                a, b = vista(sin.value, su.value), vista(des.value, giu.value)
            else:
                continue
            x0, x1, y0, y1 = min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])
            if x1 - x0 > 5 * max(y1 - y0, 1) or y1 - y0 <= 0.5:  # riquadri senza misura
                continue
            if lettere and (x0 - box[1] > 0.22 * (y1 - y0) or x0 < box[0] - 1 or abs((y0 + y1) / 2 - (box[2] + box[3]) / 2) > 0.5 * (y1 - y0)):
                chiudi()
            c = "-" if codice in (2, 0xAD, 0x2010, 0x2011, 0x2212, 0xFFFE) else chr(codice)
            if lettere:
                box[1], box[2], box[3] = max(box[1], x1), min(box[2], y0), max(box[3], y1)
            else:
                box[:] = [x0, x1, y0, y1]
            lettere.append(c)
        chiudi()
    finally:
        tp.close()
    uniche: dict[tuple, Parola] = {}
    for p in fuori:  # il grassetto di alcuni programmi è lo stesso testo scritto due volte
        uniche.setdefault((p.testo, round(p.x0 / 2), round(p.y0 / 2)), p)
    return list(uniche.values())


def _in_righe(parole: list[Parola]) -> list[Riga]:
    righe: list[list[Parola]] = []
    for p in sorted(parole, key=lambda p: (p.cy, p.x0)):
        for r in righe[-3:][::-1]:
            alta = min(max(x.h for x in r), p.h)
            centro = statistics.fmean(x.cy for x in r)
            if abs(p.cy - centro) <= 0.45 * alta:
                r.append(p)
                break
        else:
            righe.append([p])
    fuori = [Riga(sorted(r, key=lambda p: p.x0)) for r in righe]
    return sorted(fuori, key=lambda r: statistics.fmean(p.cy for p in r.parole))


def _raddrizza(lette: list[ocr.Parola], scala: float, tratti: list[tuple[int, int, int]]) -> tuple[list[Riga], list[tuple[float, float, float]]]:
    """Le parole di Tesseract in righe e le linee, tolta l'inclinazione del foglio (dalle righe lunghe che Tesseract ha riconosciuto)."""
    per_riga: dict[tuple, list[ocr.Parola]] = {}
    for p in lette:
        per_riga.setdefault(p.riga, []).append(p)
    pendenze = [(r[-1].centro - r[0].centro) / (r[-1].x - r[0].x) for r in per_riga.values() if len(r) > 3 and r[-1].x - r[0].x > 300]
    pendenza = statistics.median(pendenze) if pendenze else 0.0
    if abs(pendenza) > 0.06:  # oltre 3 gradi non è un foglio storto
        pendenza = 0.0
    alte = [p.h for p in lette if any(c.isalnum() for c in p.testo)]
    tipica = statistics.median(alte) if alte else 20
    fuori = []
    for p in lette:
        t = p.testo.strip("|[]_—¦")
        if not t or p.h > 4 * tipica:
            continue
        centro = p.centro - pendenza * p.x
        alta = max(p.h, tipica * 0.8)  # una virgola o un trattino da soli non fanno riga a parte
        fuori.append(Parola(t, p.x / scala, p.destra / scala, (centro - alta / 2) / scala, (centro + alta / 2) / scala, p.certezza))
    linee = [(a / scala, b / scala, (y - pendenza * (a + b) / 2) / scala) for a, b, y in tratti]
    return _in_righe(fuori), _linee_intere(linee)


def _linee_intere(tratti: list[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    """I pezzi alla stessa altezza tornano una linea sola: una linea fotografata si spezza e ha più punti di spessore."""
    fuori, gruppo = [], []

    def chiudi() -> None:
        if gruppo:
            coperto, fino = 0.0, float("-inf")
            for a, b, _ in sorted(gruppo):
                coperto += max(b - max(a, fino), 0)
                fino = max(fino, b)
            a, b = min(g[0] for g in gruppo), max(g[1] for g in gruppo)
            if coperto > 0.6 * (b - a):
                fuori.append((a, b, statistics.fmean(g[2] for g in gruppo)))
        gruppo.clear()

    for t in sorted(tratti, key=lambda t: t[2]):
        if gruppo and t[2] - gruppo[-1][2] > 1.5:
            chiudi()
        gruppo.append(t)
    chiudi()
    return fuori


# --------------------------------------------------------------------------- linee


def _tratti(pagina) -> list[tuple[float, float, float]]:
    """Le linee orizzontali disegnate (bordi delle righe di una tabella)."""
    import pypdfium2 as P
    import pypdfium2.raw as R

    vista, fuori = _alla_vista(pagina), []
    try:
        for o in pagina.get_objects(filter=[R.FPDF_PAGEOBJ_PATH], max_depth=4):
            m, n = o.get_matrix(), R.FPDFPath_CountSegments(o)
            if n > 4000:
                continue
            punti: list[tuple[float, float]] = []
            x, y = ctypes.c_float(), ctypes.c_float()
            for i in range(n):
                s = R.FPDFPath_GetPathSegment(o, i)
                if not R.FPDFPathSegment_GetPoint(s, x, y):
                    continue
                q = vista(*m.on_point(x.value, y.value))
                if R.FPDFPathSegment_GetType(s) == R.FPDF_SEGMENT_MOVETO:
                    punti = [q]
                    continue
                if punti and abs(q[1] - punti[-1][1]) < 1.2 and abs(q[0] - punti[-1][0]) > 8:
                    fuori.append((min(q[0], punti[-1][0]), max(q[0], punti[-1][0]), (q[1] + punti[-1][1]) / 2))
                punti.append(q)
    except (P.PdfiumError, ValueError, AttributeError) as e:
        log.debug("Linee della pagina non lette: %s", e)
    return fuori
