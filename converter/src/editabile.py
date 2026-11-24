"""PDF in documento modificabile (DOCX o ODT), per lo strumento "Da PDF a documento
modificabile" (progettazione/strumenti.md).

Pagina per pagina, come la conversione in Markdown di pa-common:
- le pagine con testo passano da PyMuPDF4LLM con il layout AI e le immagini incorporate
  (data URI); le immagini che il layout riconosce con molto testo dentro (es. una nota
  stampata come immagine con il testo sovrapposto) diventano testo modificabile, quelle con
  poco testo (loghi, timbri) restano immagini;
- le pagine scansionate passano dall'OCR: se ne ricava il testo, non le immagini.

Intestazioni e piè di pagina: le righe ai bordi della pagina (testo o immagini) che si
ripetono in almeno metà delle pagine si tolgono dal testo e vanno, una volta sola, in
intestazione e piè di pagina del documento, prese dalla prima pagina in cui compaiono. I
numeri di pagina diventano il campo "numero di pagina". Le note a piè di pagina non si
ripetono: restano in fondo alla loro pagina, cioè subito dopo il testo che le richiama. Le
pagine si susseguono senza interruzioni forzate (il testo modificabile non occupa lo stesso
spazio del PDF); un paragrafo spezzato tra due pagine si ricompone.

Il documento si compone in HTML (Markdown -> HTML con markdown-it) e LibreOffice lo converte:
`<div title="header">` e `<div title="footer">` diventano intestazione e piè di pagina.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import html
import io
import logging
import re
import struct
from dataclasses import dataclass, field

from pa_common import processo
from pa_common.conversione import pdf as pdf_pa
from pa_common.errori import ConversioneNonRiuscita, OcrNonDisponibile, TempoScaduto, TroppePagine

log = logging.getLogger("converter.editabile")

DPI_IMMAGINI = 150  # risoluzione delle immagini estratte
TESTO_IN_IMMAGINE = 60  # caratteri oltre i quali un'immagine con testo diventa testo
RIGHE_BORDO = 3  # righe in cima e in fondo alla pagina dove stanno intestazioni e piè
IMMAGINE_MINIMA = 16  # px (96 dpi): sotto, in larghezza o in altezza, è una decorazione
LARGHEZZA_MASSIMA = 640  # px (96 dpi): larghezza utile di una pagina A4 con margini normali

_IMMAGINE = re.compile(r"!\[[^\]]*\]\((data:image/[a-z]+;base64,[A-Za-z0-9+/=]+)\)")
_TESTO_IMMAGINE = re.compile(
    r"(?P<img>!\[[^\]]*\]\(data:image/[a-z]+;base64,[A-Za-z0-9+/=]+\))?\s*"
    r"<!-- Start of picture text -->(?P<testo>.*?)<!-- End of picture text -->",
    re.DOTALL,
)
_NUMERO_PAGINA = re.compile(r"^[-–|\s]*(?:pag(?:ina|\.)?\s*)?\d{1,4}(?:\s*(?:di|/)\s*\d{1,4})?[-–|\s]*$", re.IGNORECASE)
_IMG_HTML = re.compile(r'<img src="(data:image/[a-z]+;base64,([A-Za-z0-9+/=]+))"')
_CAMPO_PAGINA = '<sdfield type=PAGE subtype=RANDOM format=PAGE>1</sdfield>'


@dataclass
class Statistiche:
    pagine: int = 0
    pagine_ocr: int = 0
    immagini: int = 0
    intestazione: bool = False
    pie_di_pagina: bool = False


@dataclass
class Documento:
    pagine: list[str]  # Markdown di ogni pagina, senza intestazione e piè di pagina
    intestazione: list[str] = field(default_factory=list)  # righe Markdown
    pie_di_pagina: list[str] = field(default_factory=list)
    numero_in_testa: bool = False  # numero di pagina in intestazione / nel piè di pagina
    numero_in_fondo: bool = False


# --- estrazione (in un processo separato) ----------------------------------------------------


def _immagini_con_testo(testo: str) -> str:
    """Le immagini con il testo riconosciuto dal layout: molto testo -> testo, poco -> immagine
    (loghi, timbri); un numero di pagina stampato come immagine torna testo, per toglierlo."""

    def sostituisci(m: re.Match) -> str:
        dentro = re.sub(r"\s*<br>\s*", "\n", m.group("testo")).strip()
        if len(dentro) >= TESTO_IN_IMMAGINE or not m.group("img") or _e_numero_pagina(dentro):
            return "\n\n" + dentro + "\n\n"
        return m.group("img")

    return _TESTO_IMMAGINE.sub(sostituisci, testo)


def _senza_decorazioni(testo: str) -> str:
    """Toglie le immagini minuscole (punti elenco, filetti disegnati come immagini)."""

    def filtra(m: re.Match) -> str:
        dati = m.group(1).split(",", 1)[1]
        try:
            dimensioni = _dimensioni_png(base64.b64decode(dati[:64] + "=" * (-len(dati[:64]) % 4)))
        except ValueError:
            return m.group(0)
        if dimensioni and min(dimensioni) * 96 / DPI_IMMAGINI < IMMAGINE_MINIMA:
            return ""
        return m.group(0)

    return _IMMAGINE.sub(filtra, testo)


def _markdown_pagina(documento, numero: int) -> str:
    import pymupdf4llm

    opzioni = {
        "pages": [numero], "header": True, "footer": True, "show_progress": False, "use_ocr": False,
        "embed_images": True, "image_format": "png", "dpi": DPI_IMMAGINI,
    }  # fmt: skip
    messaggi = io.StringIO()
    with contextlib.redirect_stdout(messaggi):
        testo = pymupdf4llm.to_markdown(documento, **opzioni)
    if messaggi.getvalue().strip():
        log.debug("PyMuPDF4LLM: %s", messaggi.getvalue().strip()[:500])
    return _senza_decorazioni(_immagini_con_testo(testo))


def estrai_pagine(contenuto: bytes) -> list[tuple[str, object]]:
    """Pagina per pagina ("testo", markdown con immagini) oppure ("immagine", png da
    trascrivere). Lavoro di CPU: da eseguire in un processo separato (`processo.esegui`)."""
    import pymupdf
    import pymupdf4llm

    limita = getattr(pdf_pa, "_limita_thread_onnx", None)
    if limita:
        limita()
    if hasattr(pymupdf4llm, "use_layout"):
        pymupdf4llm.use_layout(True)
    pagine: list[tuple[str, object]] = []
    try:
        documento = pymupdf.open(stream=contenuto, filetype="pdf")
    except (RuntimeError, ValueError) as e:
        raise ConversioneNonRiuscita("PDF non leggibile") from e
    with documento:
        for numero in range(len(documento)):
            pagina = documento[numero]
            area, caratteri, vettori, serve_ocr = pdf_pa.ispeziona_pagina(pagina)
            if serve_ocr:
                log.debug("Pagina %d all'OCR (%d caratteri, %d vettori)", numero + 1, caratteri, vettori)
                zoom = pymupdf.Matrix(pdf_pa.ZOOM_OCR, pdf_pa.ZOOM_OCR)
                pagine.append(("immagine", pagina.get_pixmap(matrix=zoom, alpha=False, clip=area).tobytes("png")))
            else:
                pagine.append(("testo", _markdown_pagina(documento, numero)))
    return pagine


# --- intestazioni e piè di pagina ------------------------------------------------------------


def _chiave(riga: str) -> str:
    """Forma confrontabile tra pagine: impronta per le immagini, testo senza formattazione,
    numeri e maiuscole per il resto."""
    if m := _IMMAGINE.fullmatch(riga.strip()):
        return "img:" + hashlib.sha1(m.group(1).encode()).hexdigest()
    riga = re.sub(r"[#*_`>|]", " ", riga)
    return " ".join(re.sub(r"\d+", "#", riga).lower().split())


def _e_numero_pagina(riga: str) -> bool:
    testo = re.sub(r"[#*_`>]", " ", riga).strip()
    return bool(testo) and bool(_NUMERO_PAGINA.match(testo))


def _bordi(righe: list[str]) -> tuple[list[int], list[int]]:
    """Indici delle righe non vuote in cima e in fondo (le tabelle non sono intestazioni)."""
    piene = [i for i, r in enumerate(righe) if r.strip()]
    candidata = lambda i: not righe[i].lstrip().startswith("|")  # noqa: E731
    cima = [i for i in piene[:RIGHE_BORDO] if candidata(i)]
    fondo = [i for i in piene[-RIGHE_BORDO:] if candidata(i) and i not in cima]
    return cima, fondo


def separa_intestazioni(pagine: list[str]) -> Documento:
    """Toglie dalle pagine le righe ai bordi ripetute in almeno metà delle pagine (almeno due)
    e i numeri di pagina; le prime trovate diventano intestazione e piè di pagina."""
    righe_pagine = [p.splitlines() for p in pagine]
    bordi = [_bordi(r) for r in righe_pagine]
    conteggio: dict[str, int] = {}
    for righe, (cima, fondo) in zip(righe_pagine, bordi):
        for chiave in {_chiave(righe[i]) for i in cima + fondo}:
            conteggio[chiave] = conteggio.get(chiave, 0) + 1
    soglia = max(2, (len(pagine) + 1) // 2)
    ripetute = {k for k, n in conteggio.items() if k and n >= soglia}

    doc = Documento(pagine=[])
    for righe, (cima, fondo) in zip(righe_pagine, bordi):
        togliere = set()
        for indici, parte in ((cima, "testa"), (fondo, "fondo")):
            trovate = []
            for i in indici:
                if _e_numero_pagina(righe[i]) and len(pagine) > 1:
                    togliere.add(i)
                    if parte == "testa":
                        doc.numero_in_testa = True
                    else:
                        doc.numero_in_fondo = True
                elif _chiave(righe[i]) in ripetute:
                    togliere.add(i)
                    trovate.append(righe[i])
            destinazione = doc.intestazione if parte == "testa" else doc.pie_di_pagina
            if trovate and not destinazione:
                destinazione.extend(trovate)
        doc.pagine.append("\n".join(r for i, r in enumerate(righe) if i not in togliere))
    if doc.numero_in_testa and doc.numero_in_fondo:
        doc.numero_in_testa = False  # un solo numero di pagina: nel piè
    return doc


# --- HTML per LibreOffice --------------------------------------------------------------------


def _dimensioni_png(dati: bytes) -> tuple[int, int] | None:
    if dati[:8] != b"\x89PNG\r\n\x1a\n" or len(dati) < 24:
        return None
    return struct.unpack(">II", dati[16:24])


def _misura_immagini(testo_html: str) -> str:
    """Larghezza e altezza delle immagini come nel PDF (estratte a DPI_IMMAGINI), entro la
    larghezza della pagina: senza, LibreOffice le ingrandirebbe."""

    def misura(m: re.Match) -> str:
        try:
            dimensioni = _dimensioni_png(base64.b64decode(m.group(2)[:64] + "=" * (-len(m.group(2)[:64]) % 4)))
        except ValueError:
            dimensioni = None
        if not dimensioni:
            return m.group(0)
        larghezza, altezza = (round(d * 96 / DPI_IMMAGINI) for d in dimensioni)
        if larghezza > LARGHEZZA_MASSIMA:
            larghezza, altezza = LARGHEZZA_MASSIMA, round(altezza * LARGHEZZA_MASSIMA / larghezza)
        return f'<img width="{max(larghezza, 1)}" height="{max(altezza, 1)}" src="{m.group(1)}"'

    return _IMG_HTML.sub(misura, testo_html)


_FINE_FRASE = re.compile(r"[.:;!?»”)\]]\s*$")


def unisci_pagine(pagine: list[str]) -> str:
    """Il testo delle pagine di seguito. Un paragrafo spezzato tra due pagine (la pagina finisce
    senza punteggiatura di chiusura e la successiva inizia con una minuscola) si ricompone."""
    testo = ""
    for pagina in pagine:
        pagina = pagina.strip("\n")
        if not pagina.strip():
            continue
        ultima = testo.rstrip().rsplit("\n", 1)[-1] if testo.strip() else ""
        prima = pagina.lstrip()
        spezzato = (
            ultima and not _FINE_FRASE.search(ultima) and not ultima.lstrip().startswith(("|", "#", "!["))
            and re.sub(r"^[_*\s]+", "", prima)[:1].islower()
        )
        testo = testo.rstrip() + " " + prima if spezzato else (testo + "\n\n" + pagina if testo else pagina)
    return re.sub(r"\n{3,}", "\n\n", testo)


def in_html(doc: Documento, titolo: str = "") -> str:
    from markdown_it import MarkdownIt

    md = MarkdownIt("commonmark", {"html": True}).enable("table").enable("strikethrough")

    def blocco(righe: list[str], numero: bool) -> str:
        corpo = md.render("\n\n".join(righe)) if righe else ""
        if numero:
            corpo += f'<p align="center">{_CAMPO_PAGINA}</p>'
        return corpo

    parti = [
        '<!DOCTYPE html><html><head><meta charset="utf-8">',
        f"<title>{html.escape(titolo)}</title></head><body>",
    ]
    if doc.intestazione or doc.numero_in_testa:
        parti.append(f'<div title="header">{blocco(doc.intestazione, doc.numero_in_testa)}</div>')
    parti.append(md.render(unisci_pagine(doc.pagine)))
    if doc.pie_di_pagina or doc.numero_in_fondo:
        parti.append(f'<div title="footer">{blocco(doc.pie_di_pagina, doc.numero_in_fondo)}</div>')
    parti.append("</body></html>")
    return _misura_immagini("\n".join(parti))


# --- catena completa -------------------------------------------------------------------------


async def pdf_in_html(
    contenuto: bytes,
    *,
    ocr=None,
    max_pagine: int | None = None,
    timeout: float = 900,
    titolo: str = "",
    in_processo: bool = True,
    statistiche: Statistiche | None = None,
) -> str:
    """HTML del PDF pronto per LibreOffice. Solleva `ConversioneNonRiuscita` e sottoclassi."""
    statistiche = statistiche if statistiche is not None else Statistiche()
    totale = pdf_pa.conta_pagine(contenuto)
    statistiche.pagine = totale
    if max_pagine and totale > max_pagine:
        raise TroppePagine(f"Il PDF ha {totale} pagine, oltre il limite di {max_pagine}")
    try:
        if in_processo:
            pagine = await asyncio.to_thread(processo.esegui, estrai_pagine, (contenuto,), timeout)
        else:
            pagine = await asyncio.to_thread(estrai_pagine, contenuto)
    except TempoScaduto as e:
        raise TempoScaduto(f"PDF troppo complesso: lettura non conclusa in {timeout:.0f} secondi") from e

    da_trascrivere = sum(1 for tipo, _ in pagine if tipo == "immagine")
    if da_trascrivere and ocr is None:
        raise OcrNonDisponibile(
            f"{da_trascrivere} pagine su {len(pagine)} sono scansionate e l'OCR non è configurato"
        )
    testi = []
    for tipo, dato in pagine:
        if tipo == "immagine":
            statistiche.pagine_ocr += 1
            testi.append(await ocr.trascrivi(dato, markdown=True))
        else:
            testi.append(dato)
    if len(re.sub(r"[\s#*|\-]", "", _IMMAGINE.sub("", "".join(testi)))) < pdf_pa.MIN_CARATTERI and "data:image" not in "".join(testi):
        raise ConversioneNonRiuscita("Il PDF non contiene testo né immagini leggibili")
    doc = separa_intestazioni(testi)
    statistiche.intestazione = bool(doc.intestazione)
    statistiche.pie_di_pagina = bool(doc.pie_di_pagina)
    risultato = in_html(doc, titolo)
    statistiche.immagini = risultato.count("<img ")
    return risultato
