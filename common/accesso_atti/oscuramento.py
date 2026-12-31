"""Accesso agli atti – copia oscurata di un PDF in cui il testo coperto non c'è più.

Il documento nuovo si costruisce da zero con le sole **immagini** delle pagine: prima si disegnano i rettangoli neri sui punti dell'immagine, poi la si
salva. Nel file non passa niente dell'originale: testo, livelli, commenti, allegati, moduli, metadati. Prima di darla, [oscura] riapre la copia e si
rifiuta di consegnarla se trova anche un solo carattere, o se un punto da coprire non è nero.

AURA trova il testo solo dove c'è: una pagina scansionata senza testo si può coprire tutta o lasciare fuori dalla copia, non oscurare in parte.
I Word si convertono prima in PDF (converter). Fogli di calcolo, immagini, file firmati .p7m e altri formati non si producono."""

from __future__ import annotations

import ctypes
import zlib
from collections.abc import Iterable
from dataclasses import dataclass, field

PDF, DA_CONVERTIRE = "pdf", {"docx", "doc", "odt", "rtf"}
MOTIVI_NO = {
    "p7m": "File firmato (.p7m): salva prima il documento senza la busta della firma e usa quello",
    **dict.fromkeys(("xlsx", "xls", "ods", "csv"), "Foglio di calcolo: può avere righe, colonne e fogli nascosti. Stampalo in PDF e usa quello"),
    **dict.fromkeys(("png", "jpg", "jpeg", "tif", "tiff", "bmp"), "Immagine: AURA non sa dove sono i dati. Oscurala a mano"),
}
MASSIMO_PAGINE = 150
DPI = 150
MARGINE = 1.5  # punti attorno al testo
POCHI_CARATTERI = 20  # sotto, la pagina è una scansione o è vuota


class NonOscurabile(ValueError):
    """Il file non si può oscurare in modo sicuro: il messaggio dice perché."""


@dataclass(frozen=True)
class Pagina:
    numero: int  # da 1
    testo: str  # un carattere per ogni carattere del PDF: le posizioni servono per coprirlo
    senza_testo: bool
    immagini: bool = False  # foto o scansioni dentro la pagina: AURA non le legge


@dataclass(frozen=True)
class Copertura:
    pagina: int
    inizio: int
    fine: int


@dataclass
class Copia:
    contenuto: bytes
    pagine: int
    coperte: int  # tratti di testo coperti
    pagine_coperte: list[int] = field(default_factory=list)


def ammesso(formato: str | None) -> str | None:
    """None se AURA può produrre la copia oscurata, altrimenti il motivo."""
    f = (formato or "").lower().lstrip(".")
    if f == PDF or f in DA_CONVERTIRE:
        return None
    return MOTIVI_NO.get(f, f"Formato {f or 'sconosciuto'}: AURA non può garantire che il testo coperto sparisca")


def _apri(contenuto: bytes):
    import pypdfium2 as P

    try:
        pdf = P.PdfDocument(contenuto)
    except P.PdfiumError as e:
        raise NonOscurabile("Il PDF è protetto o danneggiato e non si apre") from e
    if len(pdf) > MASSIMO_PAGINE:
        n = len(pdf)
        pdf.close()
        raise NonOscurabile(f"Il documento ha {n} pagine: al massimo {MASSIMO_PAGINE}. Dividilo e riprova")
    return pdf


def _testo(tp) -> str:
    """Il testo carattere per carattere, così l'indice nella stringa è quello di pdfium."""
    import pypdfium2.raw as c

    codici = (c.FPDFText_GetUnicode(tp, i) for i in range(tp.count_chars()))
    return "".join(chr(x) if x == 10 or 32 <= x < 0x110000 and not 0xD800 <= x < 0xE000 else " " for x in codici)


def pagine(contenuto: bytes) -> list[Pagina]:
    import pypdfium2.raw as c

    pdf = _apri(contenuto)
    try:
        uscita = []
        for n in range(len(pdf)):
            t = _testo(pdf[n].get_textpage())
            con_immagini = any(True for _ in pdf[n].get_objects(filter=[c.FPDF_PAGEOBJ_IMAGE]))
            uscita.append(Pagina(n + 1, t, sum(1 for x in t if x.isalnum()) < POCHI_CARATTERI, con_immagini))
        return uscita
    finally:
        pdf.close()


def _riquadri(pagina, tp, inizio: int, fine: int, larga: int, alta: int) -> list[tuple[int, int, int, int]] | None:
    """Rettangoli in punti dell'immagine (sinistra, alto, larghezza, altezza), uno per carattere: valgono anche nelle pagine ruotate.
    None se pdfium non dà nessuna posizione; elenco vuoto se il testo è tutto fuori dalla pagina visibile, quindi anche dall'immagine."""
    import pypdfium2.raw as c

    uscita, x, y, trovati = [], ctypes.c_int(), ctypes.c_int(), 0
    for i in range(inizio, fine):
        s, g, d, a = tp.get_charbox(i, loose=True)
        if d <= s and a <= g:
            continue  # spazi e a capo aggiunti da pdfium
        trovati, punti = trovati + 1, []
        for px, py in ((s - MARGINE, g - MARGINE), (d + MARGINE, a + MARGINE)):
            c.FPDF_PageToDevice(pagina, 0, 0, larga, alta, 0, px, py, x, y)
            punti.append((x.value, y.value))
        (x1, y1), (x2, y2) = punti
        sin, alto, des, giu = max(0, min(x1, x2)), max(0, min(y1, y2)), min(larga, max(x1, x2) + 1), min(alta, max(y1, y2) + 1)
        if des > sin and giu > alto:
            uscita.append((sin, alto, des - sin, giu - alto))
    return uscita if trovati else None


def _nero(riga: bytearray, passo: int, riquadri: Iterable[tuple[int, int, int, int]]) -> None:
    for sin, alto, larga, alta in riquadri:
        vuoto = bytes(larga * 3)
        for y in range(alto, alto + alta):
            da = y * passo + sin * 3
            riga[da : da + larga * 3] = vuoto


def oscura(contenuto: bytes, coperture: Iterable[Copertura], pagine_intere: Iterable[int] = (), escluse: Iterable[int] = ()) -> Copia:
    """La copia con i tratti e le pagine intere coperti e senza le pagine escluse. NonOscurabile se non si può garantire il risultato."""
    intere, fuori = set(pagine_intere), set(escluse)
    per: dict[int, list[Copertura]] = {}
    for x in coperture:
        per.setdefault(x.pagina, []).append(x)
    pdf = _apri(contenuto)
    try:
        if (set(per) | intere | fuori) - set(range(1, len(pdf) + 1)):
            raise NonOscurabile("Le scelte non corrispondono alle pagine del documento: rifai la ricerca dei dati")
        immagini, coperte = [], 0
        for n in range(1, len(pdf) + 1):
            if n in fuori:
                continue
            pagina = pdf[n - 1]
            larghezza, altezza = pagina.get_size()
            scala = min(DPI / 72, (12_000_000 / max(larghezza * altezza, 1)) ** 0.5)
            b = pagina.render(scale=scala, rev_byteorder=True, force_bitmap_format=2, may_draw_forms=True)  # 2 = tre byte per punto
            larga, alta, passo, dati = b.width, b.height, b.stride, bytearray(b.buffer)
            if n in intere:
                riquadri = [(0, 0, larga, alta)]
            else:
                tp, riquadri = pagina.get_textpage(), []
                for x in per.get(n, ()):
                    if not 0 <= x.inizio < x.fine <= tp.count_chars():
                        raise NonOscurabile("Il documento è cambiato dopo la ricerca dei dati: ripetila")
                    suoi = _riquadri(pagina, tp, x.inizio, x.fine, larga, alta)
                    if suoi is None:
                        raise NonOscurabile(f"Pagina {n}: AURA non trova dove si trova un testo da coprire. Copri la pagina intera")
                    riquadri += suoi
                    coperte += 1
            _nero(dati, passo, riquadri)
            stretti = bytes(dati) if passo == larga * 3 else b"".join(dati[y * passo : y * passo + larga * 3] for y in range(alta))
            for sin, alto, w, h in riquadri:
                if any(stretti[(alto + h // 2) * larga * 3 + sin * 3 : (alto + h // 2) * larga * 3 + (sin + w) * 3]):
                    raise NonOscurabile("Una copertura non è riuscita: la copia non è stata prodotta")
            immagini.append((larghezza, altezza, larga, alta, zlib.compress(stretti, 6)))
    finally:
        pdf.close()
    if not immagini:
        raise NonOscurabile("Non resta nessuna pagina da dare")
    copia = _scrivi(immagini)
    _verifica(copia, len(immagini))
    return Copia(copia, len(immagini), coperte, sorted(intere - fuori))


def _scrivi(immagini: list[tuple[float, float, int, int, bytes]]) -> bytes:
    """PDF minimo: catalogo, pagine e un'immagine per pagina. Nient'altro."""
    oggetti: list[bytes] = [b"<</Type/Catalog/Pages 2 0 R>>", b""]
    figli = []
    for larghezza, altezza, larga, alta, dati in immagini:
        n = len(oggetti) + 1
        comandi = b"q %.2f 0 0 %.2f 0 0 cm /I Do Q" % (larghezza, altezza)
        figli.append(b"%d 0 R" % n)
        oggetti += [
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 %.2f %.2f]/Resources<</XObject<</I %d 0 R>>>>/Contents %d 0 R>>" % (larghezza, altezza, n + 1, n + 2),
            b"<</Type/XObject/Subtype/Image/Width %d/Height %d/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/FlateDecode/Length %d>>\nstream\n"
            % (larga, alta, len(dati)) + dati + b"\nendstream",
            b"<</Length %d>>\nstream\n" % len(comandi) + comandi + b"\nendstream",
        ]
    oggetti[1] = b"<</Type/Pages/Kids[" + b" ".join(figli) + b"]/Count %d>>" % len(figli)
    uscita, posizioni = bytearray(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n"), []
    for i, o in enumerate(oggetti, 1):
        posizioni.append(len(uscita))
        uscita += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    inizio = len(uscita)
    uscita += b"xref\n0 %d\n0000000000 65535 f \n" % (len(oggetti) + 1) + b"".join(b"%010d 00000 n \n" % p for p in posizioni)
    uscita += b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(oggetti) + 1, inizio)
    return bytes(uscita)


def _verifica(copia: bytes, quante: int) -> None:
    """La copia riaperta non ha un solo carattere di testo, né allegati o metadati."""
    import pypdfium2 as P

    pdf = P.PdfDocument(copia)
    try:
        if len(pdf) != quante or any(pdf[n].get_textpage().count_chars() for n in range(len(pdf))) or pdf.count_attachments() or any(pdf.get_metadata_dict().values()):
            raise NonOscurabile("La verifica della copia non è riuscita: AURA non la produce")
    finally:
        pdf.close()
