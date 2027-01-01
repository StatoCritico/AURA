"""Testo di un PDF scansionato (24/12/2026): pagine disegnate da pypdfium2, righe delle tabelle tolte (attaccate alle cifre le
fanno leggere male) e parole con la loro posizione da Tesseract, che gira sul server. Niente esce dalla macchina.

Senza Tesseract o pypdfium2 [parole_pdf] restituisce None e la fattura resta «scansione da compilare a mano».
"""

from __future__ import annotations

import csv
import io
import logging
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass

log = logging.getLogger("common.contabilita.ocr")

DPI = 200
MASSIMO_PAGINE = 6
MASSIMO_PUNTI = 12_000_000  # per pagina: un formato grande si disegna più piccolo
SECONDI_PAGINA = 40
_POSTI = threading.BoundedSemaphore(2)  # letture insieme: il server fa anche altro
_LUNGA = re.compile(rb"1{70,}")  # a 200 dpi nessuna lettera ha un tratto dritto così lungo
_SOGLIA = bytes(49 if i < 150 else 48 for i in range(256))


@dataclass(frozen=True)
class Parola:
    testo: str
    pagina: int
    riga: tuple[int, int, int]
    x: int
    y: int
    w: int
    h: int
    certezza: float

    @property
    def destra(self) -> int:
        return self.x + self.w

    @property
    def centro(self) -> float:
        return self.y + self.h / 2


def disponibile() -> bool:
    try:
        import pypdfium2  # noqa: F401
    except ImportError:
        return False
    return shutil.which("tesseract") is not None


def senza_linee(punti: bytes, w: int, h: int) -> bytes:
    """Immagine in grigio (un byte per punto) senza i tratti dritti lunghi."""
    neri, uscita = punti.translate(_SOGLIA), bytearray(punti)
    for y in range(h):
        for m in _LUNGA.finditer(neri, y * w, (y + 1) * w):
            for r in (y - 1, y, y + 1):
                if 0 <= r < h:
                    a, b = r * w + m.start() - y * w, r * w + m.end() - y * w
                    uscita[a:b] = b"\xff" * (b - a)
    for x in range(w):
        for m in _LUNGA.finditer(neri[x::w]):
            for c in (x - 1, x, x + 1):
                if 0 <= c < w:
                    uscita[c + m.start() * w : c + m.end() * w : w] = b"\xff" * (m.end() - m.start())
    return bytes(uscita)


def _lingue() -> str:
    try:
        elenco = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=10).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return "eng"
    return "+".join(x for x in ("ita", "eng") if x in elenco) or "eng"


def _tesseract(pgm: bytes, lingue: str, pagina: int) -> list[Parola]:
    r = subprocess.run(["tesseract", "stdin", "stdout", "-l", lingue, "--psm", "3", "--dpi", str(DPI), "tsv"], input=pgm, capture_output=True,
                       timeout=SECONDI_PAGINA, check=True, env={"OMP_THREAD_LIMIT": "1", "PATH": "/usr/bin:/usr/local/bin:/bin"})  # fmt: skip
    uscita = []
    for v in csv.DictReader(io.StringIO(r.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        if v.get("level") == "5" and (t := (v.get("text") or "").strip()):
            uscita.append(Parola(t, pagina, (int(v["block_num"]), int(v["par_num"]), int(v["line_num"])), int(v["left"]), int(v["top"]), int(v["width"]),
                                 int(v["height"]), float(v["conf"])))  # fmt: skip
    return uscita


def parole_pdf(contenuto: bytes, pagine: list[int] | None = None) -> list[Parola] | None:
    """Le parole della scansione, pagina per pagina; None se non si può leggere. [pagine]: solo queste, da 1 (chi chiama ne limita il numero)."""
    if not disponibile():
        return None
    with _POSTI:
        return _leggi(contenuto, pagine)


def leggi_pagina(pagina, numero: int, lingue: str | None = None, tratti: list[tuple[int, int, int]] | None = None) -> tuple[list[Parola], float]:
    """Le parole di una pagina di pypdfium2 riconosciute da Tesseract e la scala del disegno (punti dell'immagine per punto del PDF).
    [tratti]: vi si aggiungono i tratti orizzontali lunghi (x0, x1, y), nei punti dell'immagine: i bordi di una tabella."""
    larghezza, altezza = pagina.get_size()
    scala = min(DPI / 72, (MASSIMO_PUNTI / max(larghezza * altezza, 1)) ** 0.5)
    b = pagina.render(scale=scala, grayscale=True)
    grezzi = bytes(b.buffer)
    punti = grezzi if b.stride == b.width else b"".join(grezzi[y * b.stride : y * b.stride + b.width] for y in range(b.height))
    if tratti is not None:
        neri = punti.translate(_SOGLIA)
        for y in range(b.height):
            tratti += [(m.start() - y * b.width, m.end() - y * b.width, y) for m in _LUNGA.finditer(neri, y * b.width, (y + 1) * b.width)]
    return _tesseract(b"P5 %d %d 255\n" % (b.width, b.height) + senza_linee(punti, b.width, b.height), lingue or _lingue(), numero), scala


def _leggi(contenuto: bytes, pagine: list[int] | None = None) -> list[Parola] | None:
    import pypdfium2 as P

    lingue, uscita = _lingue(), []
    try:
        pdf = P.PdfDocument(contenuto)
    except P.PdfiumError:
        return None
    try:
        for n in range(min(len(pdf), MASSIMO_PAGINE)) if pagine is None else [x - 1 for x in pagine if 0 < x <= len(pdf)]:
            uscita += leggi_pagina(pdf[n], n + 1, lingue)[0]
    except (P.PdfiumError, subprocess.SubprocessError, OSError, ValueError) as e:
        log.warning("Scansione non letta: %s", type(e).__name__)
        return uscita or None
    finally:
        pdf.close()
    return uscita


def testo(parole: list[Parola]) -> str:
    """Le parole riga per riga, nell'ordine di Tesseract."""
    righe: dict[tuple, list[str]] = {}
    for p in parole:
        righe.setdefault((p.pagina, *p.riga), []).append(p.testo)
    return "\n".join(" ".join(r) for r in righe.values())


def parole_testo(contenuto: bytes) -> list[Parola] | None:
    """Come [parole_pdf] per un PDF che ha già il testo: le posizioni vengono dal PDF, senza riconoscimento."""
    try:
        import pypdfium2 as P
    except ImportError:
        return None
    k, uscita = DPI / 72, []
    try:
        pdf = P.PdfDocument(contenuto)
    except P.PdfiumError:
        return None
    try:
        for n in range(min(len(pdf), MASSIMO_PAGINE)):
            pagina = pdf[n]
            alto, tp, riga = pagina.get_height(), pagina.get_textpage(), 0
            caratteri = tp.get_text_range()
            for m in re.finditer(r"\S+|\n", caratteri):
                if m.group() == "\n":
                    riga += 1
                    continue
                box = [tp.get_charbox(i) for i in range(m.start(), m.end())]
                sin, giu, des, su = min(b[0] for b in box), min(b[1] for b in box), max(b[2] for b in box), max(b[3] for b in box)
                uscita.append(Parola(m.group(), n + 1, (0, 0, riga), int(sin * k), int((alto - su) * k), int((des - sin) * k), int((su - giu) * k) + 1, 100.0))
    except P.PdfiumError:
        return None
    finally:
        pdf.close()
    return uscita
