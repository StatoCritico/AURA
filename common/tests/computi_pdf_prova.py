"""PDF di prova dei computi (dati inventati), con impaginazioni diverse. Tre si disegnano qui, senza programmi esterni; due le stampa LibreOffice.

- `con_misure`: numero e codice nella stessa colonna, dimensioni, riga «SOMMANO», riporti a ogni pagina, categorie, detrazioni;
- `a_righe`: tabella con i bordi, una riga per voce con quantità, prezzo e importo; testi andati a capo e numeri a metà altezza;
- `elenco`: elenco prezzi senza quantità;
- `foglio`: un foglio Excel stampato da LibreOffice; `documento`: una tabella HTML stampata da LibreOffice Writer."""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path

from common.contabilita.numeri import cent, euro
from common.contabilita.pdf_semplice import Pdf, a_capo, larghezza

D = Decimal
LUNGA = ("Fornitura e posa in opera di muratura portante in blocchi di laterizio, eseguita con malta di cemento, compresi i ponteggi interni fino a quattro metri, "
         "gli sfridi, la formazione di spalle e architravi e ogni altro onere per dare il lavoro finito a regola d'arte")  # fmt: skip
# (codice, descrizione, um, prezzo, categoria, [(testo, parti, lunghezza, larghezza, altezza, detrazione)])
VOCI = [
    ("X01.001.a", "Scavo di sbancamento in terra di qualsiasi natura, compreso il carico", "m³", "8.50", "Demolizioni e scavi",
     [("area nuova", None, "12.50", "8.00", "1.20", False), ("rampa", "2", "3.00", "2.50", "0.60", False)]),
    ("X01.002.b", "Demolizione di tramezzi in laterizio forato", "m²", "14.20", "Demolizioni e scavi",
     [("corridoio", None, "15.40", None, "3.00", False), ("a dedurre porta", "2", "0.90", None, "2.10", True)]),
    ("X02.010.005", LUNGA, "m³", "312.45", "Murature", [("parete nord", None, "18.00", "0.30", "3.20", False), ("parete sud", None, "18.00", "0.30", "3.20", False)]),
    ("X02.015", "Intonaco civile per interni in tre strati", "m²", "1050.10", "Murature", [("pareti", "4", "25.00", None, "3.00", False)]),
    ("X03.100", "Compenso per lo smaltimento in discarica autorizzata", "a corpo", "1250.00", "Oneri", [("", "1", None, None, None, False)]),
]


def _d(t):
    return None if t is None else D(t)


def misure(voce) -> list[Decimal]:
    fuori = []
    for _, *f, meno in voce[5]:
        n = D(1)
        for x in f:
            n *= D(x) if x else 1
        fuori.append(cent(-n if meno else n))
    return fuori


def quantita(voce) -> Decimal:
    return sum(misure(voce), D(0))


def importo(voce) -> Decimal:
    return cent(quantita(voce) * D(voce[3]))


def totale(voci=VOCI) -> Decimal:
    return sum((importo(v) for v in voci), D(0))


class _Foglio:
    """Testi e linee in punti dall'alto, su A4."""

    def __init__(self):
        self.p = Pdf("prova")

    def testo(self, x, y, t, corpo=8, grassetto=False, destra=False):
        self.p._testo(x - larghezza(t, corpo, grassetto) if destra else x, 841.89 - y, t, corpo, grassetto)

    def linea(self, x0, y0, x1, y1):
        self.p.pagine[-1].append(b"0.5 w 0 G %.2f %.2f m %.2f %.2f l S" % (x0, 841.89 - y0, x1, 841.89 - y1))

    def nuova(self):
        self.p.nuova_pagina()

    def byte(self) -> bytes:
        return self.p.byte()


def con_misure(voci=VOCI, *, cambia: dict | None = None, per_pagina: int = 420, totale_stampato: Decimal | None = None) -> bytes:
    """[cambia]: valori stampati al posto di quelli giusti: ("q", voce, riga), ("somma", voce), ("importo", voce), ("prezzo", voce)."""
    cambia = cambia or {}
    f = _Foglio()
    dx = {"parti": 318, "lung": 353, "larg": 388, "alt": 423, "q": 470, "prezzo": 515, "importo": 570}
    progressivo = D(0)
    pagina, y = 1, 0.0

    def testa():
        nonlocal y
        f.testo(260, 40, f"pag. {pagina}", 7)
        for x in (30, 95, 290, 322, 357, 392, 427, 474, 519, 574):
            f.linea(x, 55, x, 780)
        f.linea(30, 55, 574, 55)
        f.testo(42, 64, "Num.Ord.", 6.5)
        f.testo(42, 74, "TARIFFA", 6.5)
        f.testo(140, 68, "DESIGNAZIONE DEI LAVORI", 7)
        f.testo(335, 62, "DIMENSIONI", 6.5)
        for x, t in ((293, "par.ug."), (328, "lung."), (363, "larg."), (397, "H/peso")):
            f.testo(x, 74, t, 6.5)
        f.testo(436, 68, "Quantità", 6.5)
        f.testo(525, 62, "IMPORTI", 6.5)
        f.testo(484, 74, "unitario", 6.5)
        f.testo(533, 74, "TOTALE", 6.5)
        f.linea(30, 80, 574, 80)
        y = 92.0
        if pagina > 1:
            f.testo(230, y, "R I P O R T O", 8)
            f.testo(dx["importo"], y, euro(progressivo), 8, destra=True)
            y += 16

    def spazio(alto):
        nonlocal pagina, y
        if y + alto > 80 + per_pagina:
            f.testo(230, y + 6, "A   R I P O R T A R E", 8)
            f.testo(dx["importo"], y + 6, euro(progressivo), 8, destra=True)
            f.testo(35, 792, "COMMITTENTE: Azienda USL di Esempio", 7)
            f.nuova()
            pagina += 1
            testa()

    testa()
    f.testo(100, y, "LAVORI A MISURA", 8, True)
    y += 14
    categoria = None
    for n, v in enumerate(voci, 1):
        codice, descrizione, um, prezzo, cat, righe = v
        if cat != categoria:
            spazio(40)
            f.testo(100, y, f"{cat} (Cat {n})", 8, True)
            y += 14
            categoria = cat
        spazio(24)
        f.testo(45, y, str(n), 8)
        pezzi = a_capo(descrizione, 185, 8)
        for i, t in enumerate(pezzi):
            spazio(10)
            if i == 1 or (len(pezzi) == 1 and i == 0):
                f.testo(35, y + (10 if len(pezzi) == 1 else 0), codice, 8)
            f.testo(100, y, t, 8)
            y += 10
        if len(pezzi) == 1:
            y += 2
        f.testo(100, y, "MISURAZIONI:", 8)
        y += 10
        for i, ((t, *fattori, _), q) in enumerate(zip(righe, misure(v), strict=True)):
            spazio(12)
            f.testo(100, y, t, 8)
            for x, k in zip(fattori, ("parti", "lung", "larg", "alt"), strict=True):
                if x:
                    f.testo(dx[k], y, euro(D(x)), 8, destra=True)
            f.testo(dx["q"], y, euro(cambia.get(("q", n, i + 1), q)), 8, destra=True)
            y += 10
        spazio(16)
        y += 4
        f.testo(200, y, f"SOMMANO {um}", 8)
        f.testo(dx["q"], y, euro(cambia.get(("somma", n), quantita(v))), 8, destra=True)
        f.testo(dx["prezzo"], y, euro(cambia.get(("prezzo", n), D(prezzo))), 8, destra=True)
        stampato = cambia.get(("importo", n), importo(v))
        f.testo(dx["importo"], y, euro(stampato), 8, destra=True)
        progressivo += stampato
        y += 18
    spazio(50)
    f.testo(100, y, "Parziale LAVORI A MISURA euro", 8)
    f.testo(dx["importo"], y, euro(progressivo), 8, destra=True)
    y += 20
    f.testo(100, y, "T O T A L E   euro", 8, True)
    f.testo(dx["importo"], y, euro(totale_stampato or progressivo), 8, True, destra=True)
    y += 30
    f.testo(100, y, "Il Tecnico", 8)
    return f.byte()


def a_righe(voci=VOCI, *, cambia: dict | None = None, linee: bool = True) -> bytes:
    """Una riga per voce, con i bordi; i numeri stanno a metà dell'altezza della casella e il codice va a capo."""
    cambia = cambia or {}
    f = _Foglio()
    colonne = [("N.", 30, 55), ("Codice", 55, 110), ("Descrizione dei lavori", 110, 330), ("U.M.", 330, 365), ("Quantità", 365, 420), ("Prezzo unitario €", 420, 495), ("Importo €", 495, 565)]
    y = 60.0
    f.testo(150, 45, "Computo metrico estimativo – Ambulatori di Esempio", 11, True)

    def bordo(alto):
        if linee:
            f.linea(30, y - 10, 565, y - 10)
            f.linea(30, y - 10 + alto, 565, y - 10 + alto)
            for x in (30, 55, 110, 330, 365, 420, 495, 565):
                f.linea(x, y - 10, x, y - 10 + alto)

    bordo(16)
    for t, x0, _ in colonne:
        f.testo(x0 + 3, y, t, 7.5, True)
    y += 16
    categoria = None
    for n, v in enumerate(voci, 1):
        codice, descrizione, um, prezzo, cat, _ = v
        if cat != categoria:
            bordo(14)
            f.testo(113, y, cat.upper(), 8, True)
            y += 14
            categoria = cat
        pezzi = a_capo(descrizione, 210, 8)
        alto = 10 * max(len(pezzi), 1) + 4
        if y + alto > 790:
            f.nuova()
            y = 60.0
        bordo(alto)
        meta = y + 10 * (len(pezzi) - 1) / 2 if linee else y
        f.testo(33, meta, str(n), 8)
        f.testo(58, meta, codice, 8)
        for i, t in enumerate(pezzi):
            f.testo(113, y + 10 * i, t, 8)
        f.testo(334, meta, um, 8)
        f.testo(417, meta, euro(cambia.get(("somma", n), quantita(v))), 8, destra=True)
        f.testo(492, meta, euro(cambia.get(("prezzo", n), D(prezzo))), 8, destra=True)
        f.testo(562, meta, euro(cambia.get(("importo", n), importo(v))), 8, destra=True)
        y += alto
    y += 6
    f.testo(113, y, "Totale complessivo dei lavori", 8, True)
    f.testo(562, y, euro(sum((cambia.get(("importo", i), importo(v)) for i, v in enumerate(voci, 1)), D(0))), 8, True, destra=True)
    return f.byte()


def elenco(voci=VOCI) -> bytes:
    f = _Foglio()

    def testa():
        for x, t in ((40, "Tariffa"), (120, "Descrizione dell'articolo"), (425, "Unità di"), (490, "Prezzo")):
            f.testo(x, 60, t, 8, True)
        f.testo(425, 70, "misura", 8, True)
        f.testo(490, 70, "unitario", 8, True)

    testa()
    y = 90.0
    for codice, descrizione, um, prezzo, _, _ in voci:
        if y + 10 * len(a_capo(descrizione, 290, 8)) > 800:
            f.nuova()
            testa()
            y = 90.0
        f.testo(40, y, codice, 8)
        for i, t in enumerate(a_capo(descrizione, 290, 8)):
            f.testo(120, y, t, 8)
            if i == 0:
                f.testo(430, y, um, 8)
                f.testo(530, y, euro(D(prezzo)), 8, destra=True)
            y += 10
        y += 12
    return f.byte()


# --------------------------------------------------------------------------- LibreOffice

SOFFICE = shutil.which("soffice")


def stampa(contenuto: bytes, nome: str, filtro: str = "pdf") -> bytes:
    with tempfile.TemporaryDirectory() as c:
        (Path(c) / nome).write_bytes(contenuto)
        subprocess.run([SOFFICE, f"-env:UserInstallation=file://{c}/profilo", "--headless", "--convert-to", filtro, "--outdir", c, str(Path(c) / nome)], check=True, capture_output=True, timeout=180)
        return (Path(c) / nome).with_suffix(".pdf").read_bytes()


def foglio(voci=VOCI) -> bytes:
    """Un computo in Excel, con le misure sotto ogni voce e l'unità in una colonna sua; stampato da Calc in orizzontale."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment

    wb = Workbook()
    ws = wb.active
    ws.append(["Computo metrico dei lavori"])
    ws.append([])
    ws.append(["N. ord.", "Codice", "Descrizione", "U.M.", "N. parti", "Lunghezza", "Larghezza", "Altezza", "Quantità", "Prezzo unitario", "Importo"])
    for n, v in enumerate(voci, 1):
        ws.append([n, v[0], v[1], v[2]])
        for (t, *fattori, _), q in zip(v[5], misure(v), strict=True):
            ws.append([None, None, t or None, None, *map(_d, fattori), q])
        ws.append([None, None, "Sommano", None, None, None, None, None, quantita(v), D(v[3]), importo(v)])
    ws.append([None, None, "TOTALE LAVORI", None, None, None, None, None, None, None, totale(voci)])
    for lettera, w in zip("ABCDEFGHIJK", (7, 14, 60, 9, 9, 10, 10, 9, 11, 14, 14), strict=True):
        ws.column_dimensions[lettera].width = w
    for r in ws.iter_rows(min_row=3):
        for c in r:
            c.alignment = Alignment(wrap_text=c.column == 3, vertical="top")
            if c.column > 4 and r[0].row > 3:
                c.number_format = "[$-410]#,##0.00"
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToHeight = "landscape", 9, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "3:3"
    b = io.BytesIO()
    wb.save(b)
    return stampa(b.getvalue(), "computo.xlsx")


def documento(voci=VOCI) -> bytes:
    """Una relazione con la tabella delle voci, da Writer: bordi, testi andati a capo, categorie su tutta la riga."""
    righe, categoria = [], None
    for v in voci:
        if v[4] != categoria:
            righe.append(f"<tr><td colspan=6><b>{v[4]}</b></td></tr>")
            categoria = v[4]
        righe.append(f"<tr><td>{v[0]}</td><td>{v[1]}</td><td>{v[2]}</td><td align=right>{euro(quantita(v))}</td><td align=right>{euro(D(v[3]))}</td><td align=right>{euro(importo(v))}</td></tr>")
    righe.append(f"<tr><td></td><td>Totale</td><td></td><td></td><td></td><td align=right>{euro(totale(voci))}</td></tr>")
    titoli = "".join(f"<th width={w}>{t}</th>" for t, w in (("Art. E.P.", 80), ("Descrizione", 260), ("Un. mis.", 60), ("Quantità", 70), ("Prezzo<br>unitario", 80), ("Importo<br>totale", 90)))
    html = f"<html><meta charset=utf-8><body><p>Relazione di stima del progetto di prova, con le voci principali.</p><table border=1 cellpadding=3 cellspacing=0><thead><tr>{titoli}</tr></thead>{''.join(righe)}</table></body></html>"
    return stampa(html.encode(), "computo.html", "pdf:writer_web_pdf_Export")


def scansione(pdf: bytes, storta: float = 0.0) -> bytes:
    """Lo stesso PDF come fotografia delle pagine: nessun testo dentro. [storta]: pendenza del foglio."""
    import pypdfium2 as P
    import zlib

    fonte, oggetti, figli = P.PdfDocument(pdf), [b"", b""], []
    for pagina in fonte:
        b = pagina.render(scale=200 / 72, grayscale=True)
        grezzi = bytes(b.buffer)
        punti = zlib.compress(b"".join(grezzi[y * b.stride : y * b.stride + b.width] for y in range(b.height)))
        w, h = pagina.get_size()
        oggetti.append(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n" % (b.width, b.height, len(punti)) + punti + b"\nendstream")
        c = b"q %.3f %.3f %.3f %.3f 0 0 cm /I Do Q" % (w, storta * w, -storta * h, h)
        oggetti.append(b"<< /Length %d >>\nstream\n" % len(c) + c + b"\nendstream")
        oggetti.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Resources << /XObject << /I %d 0 R >> >> /Contents %d 0 R >>" % (w, h, len(oggetti) - 1, len(oggetti)))
        figli.append(b"%d 0 R" % len(oggetti))
    oggetti[0], oggetti[1] = b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(figli), len(figli))
    uscita, posizioni = bytearray(b"%PDF-1.4\n"), []
    for n, o in enumerate(oggetti, 1):
        posizioni.append(len(uscita))
        uscita += b"%d 0 obj\n" % n + o + b"\nendobj\n"
    inizio = len(uscita)
    uscita += b"xref\n0 %d\n0000000000 65535 f \n" % (len(oggetti) + 1) + b"".join(b"%010d 00000 n \n" % p for p in posizioni)
    return bytes(uscita + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(oggetti) + 1, inizio))
