"""PDF delle tavole sul server: controllo di quelli arrivati dal visualizzatore, unione di molte tavole in un file (o uno per serie, o uno
ZIP), riduzione di formato, elenco degli elaborati, immagini e confronto di due revisioni. Il disegno nasce nel visualizzatore
(bim/src/web/dati/foglio_pdf.ts); qui si lavora sulle pagine già pronte, senza ridisegnarle.

Le funzioni sono sincrone e possono durare: vanno chiamate in un thread. PDFium non ammette due thread insieme: c'è un blocco."""

from __future__ import annotations

import json
import os
import re
import struct
import threading
import uuid
import zipfile
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from common.bim import archivio as A
from common.bim import tavole as T

PT = 72 / 25.4
_PDFIUM = threading.Lock()
MAX_PUNTI = 16_000_000  # di un'immagine
CORPO = 2048 / 1456  # corpo di Roboto per un'altezza delle maiuscole di 1


class PdfNonValido(ValueError):
    pass


# --- controllo --------------------------------------------------------------------------------------------------


def controlla(percorso: Path) -> tuple[float, float]:
    """Un PDF di una tavola: una pagina, senza azioni, moduli, note o allegati. Restituisce le misure in mm."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        with open(percorso, "rb") as f:
            if f.read(5) != b"%PDF-":
                raise PdfNonValido("Il file ricevuto non è un PDF")
            lettore = PdfReader(f)
            if lettore.is_encrypted or len(lettore.pages) != 1:
                raise PdfNonValido("Il PDF di una tavola deve avere una sola pagina")
            radice, pagina = lettore.trailer["/Root"].get_object(), lettore.pages[0]
            if any(k in radice for k in ("/OpenAction", "/AA", "/AcroForm", "/Names", "/AF")) or any(k in pagina for k in ("/Annots", "/AA")):
                raise PdfNonValido("Il PDF contiene azioni, note o allegati: non è una tavola di AURA")
            b = pagina.mediabox
            return float(b.width) / PT, float(b.height) / PT
    except PdfNonValido:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, RecursionError, zlib.error) as e:
        raise PdfNonValido("Il PDF ricevuto non si legge") from e


# --- immagini e confronto -----------------------------------------------------------------------------------------


def _grigi(percorso: Path, larga: int, scala: float | None = None) -> tuple[bytes, int, int, float]:
    """(un byte per punto, larghezza, altezza, scala) della prima pagina."""
    import pypdfium2 as P

    with _PDFIUM:
        try:
            pdf = P.PdfDocument(str(percorso))
        except P.PdfiumError as e:
            raise PdfNonValido("Il PDF non si legge") from e
        try:
            pagina = pdf[0]
            w, h = pagina.get_size()
            s = scala or min(larga / max(w, 1), (MAX_PUNTI / max(w * h, 1)) ** 0.5)
            b = pagina.render(scale=s, grayscale=True)
            grezzi, w, h = bytes(b.buffer), b.width, b.height
            return grezzi if b.stride == w else b"".join(grezzi[y * b.stride : y * b.stride + w] for y in range(h)), w, h, s
        finally:
            pdf.close()


def _png(punti: bytes | bytearray, w: int, h: int, canali: int) -> bytes:
    def pezzo(tipo: bytes, dati: bytes) -> bytes:
        return struct.pack(">I", len(dati)) + tipo + dati + struct.pack(">I", zlib.crc32(tipo + dati))

    passo = w * canali
    z = zlib.compressobj(6)
    corpo = [z.compress(b"\0" + punti[y * passo : (y + 1) * passo]) for y in range(h)]
    corpo.append(z.flush())
    testata = struct.pack(">IIBBBBB", w, h, 8, 2 if canali == 3 else 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + pezzo(b"IHDR", testata) + pezzo(b"IDAT", b"".join(corpo)) + pezzo(b"IEND", b"")


def immagine(percorso: Path, larga: int = 1600) -> bytes:
    """La tavola come PNG in toni di grigio."""
    punti, w, h, _ = _grigi(percorso, larga)
    return _png(punti, w, h, 1)


def _su_misura(punti: bytes, w: int, h: int, l_: int, a: int) -> bytes:
    if (w, h) == (l_, a):
        return punti
    vuota = b"\xff" * (l_ - w)
    return b"".join(punti[y * w : (y + 1) * w] + vuota for y in range(h)) + b"\xff" * (l_ * (a - h))


def confronto(prima: Path, dopo: Path, larga: int = 2400) -> tuple[bytes, float]:
    """Due revisioni una sull'altra: rosso = solo nella prima, blu = solo nella seconda, nero = in tutte e due. Con la quota di punti
    diversi. Il rosso è luminoso dove la seconda è bianca, il blu dove lo è la prima: non serve toccare i punti uno per uno."""
    pa, wa, ha, scala = _grigi(prima, larga)
    pb, wb, hb, _ = _grigi(dopo, larga, scala)
    w, h = max(wa, wb), max(ha, hb)
    pa, pb = _su_misura(pa, wa, ha, w, h), _su_misura(pb, wb, hb, w, h)
    soglia = bytes(0 if i < 160 else 255 for i in range(256))
    na, nb = int.from_bytes(pa.translate(soglia), "little"), int.from_bytes(pb.translate(soglia), "little")
    diversi = (na ^ nb).bit_count() / 8
    tutti = (int.from_bytes(pa, "little") & int.from_bytes(pb, "little")).to_bytes(w * h, "little")
    colori = bytearray(3 * w * h)
    colori[0::3], colori[1::3], colori[2::3] = pb, tutti, pa
    return _png(colori, w, h, 3), diversi / (w * h)


# --- pagine -----------------------------------------------------------------------------------------------------


class _Caratteri:
    """Roboto (estratto) incorporato con la codifica WinAnsi: per l'elenco degli elaborati e le scritte aggiunte dal server."""

    def __init__(self, scrittore: Any):
        from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject

        cartella = Path(__file__).parent / "dati"
        self.larghezze = json.loads((cartella / "roboto_larghezze.json").read_text("ascii"))
        self.risorse = DictionaryObject()
        for sigla, nome in (("AuN", "normale"), ("AuG", "grassetto")):
            dati = (cartella / f"roboto-{nome}.ttf").read_bytes()
            flusso = DecodedStreamObject()
            flusso.set_data(dati)
            flusso[NameObject("/Length1")] = NumberObject(len(dati))
            tipo = NameObject("/AURATV+Roboto" + ("-Bold" if nome == "grassetto" else "-Regular"))
            descrizione = DictionaryObject({
                NameObject("/Type"): NameObject("/FontDescriptor"), NameObject("/FontName"): tipo, NameObject("/Flags"): NumberObject(32),
                NameObject("/FontBBox"): ArrayObject(NumberObject(x) for x in (-913, -271, 2061, 1057)), NameObject("/ItalicAngle"): NumberObject(0),
                NameObject("/Ascent"): NumberObject(928), NameObject("/Descent"): NumberObject(-244), NameObject("/CapHeight"): NumberObject(711),
                NameObject("/StemV"): NumberObject(140 if nome == "grassetto" else 88),
                NameObject("/FontFile2"): scrittore._add_object(flusso.flate_encode()),
            })  # fmt: skip
            self.risorse[NameObject(f"/{sigla}")] = scrittore._add_object(DictionaryObject({
                NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/TrueType"), NameObject("/BaseFont"): tipo,
                NameObject("/FirstChar"): NumberObject(32), NameObject("/LastChar"): NumberObject(255),
                NameObject("/Widths"): ArrayObject(NumberObject(x) for x in self.larghezze[nome]),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"), NameObject("/FontDescriptor"): scrittore._add_object(descrizione),
            }))  # fmt: skip

    def larghezza(self, testo: str, alto: float, grassetto: bool = False) -> float:
        w = self.larghezze["grassetto" if grassetto else "normale"]
        return sum(w[b - 32] for b in _ansi(testo) if b >= 32) / 1000 * alto * CORPO

    def corto(self, testo: str, larga: float, alto: float, grassetto: bool = False) -> str:
        if self.larghezza(testo, alto, grassetto) <= larga:
            return testo
        while testo and self.larghezza(testo + "…", alto, grassetto) > larga:
            testo = testo[:-1]
        return testo.rstrip() + "…"

    def scrivi(self, testo: str, x: float, y: float, alto: float, grassetto: bool = False) -> bytes:
        """Una riga di testo; x, y e alto in mm, dal basso."""
        corpo = re.sub(rb"([()\\])", rb"\\\1", _ansi(testo))
        return b"BT /%s %.2f Tf %.2f %.2f Td (%s) Tj ET\n" % (b"AuG" if grassetto else b"AuN", alto * CORPO * PT, x * PT, y * PT, corpo)


def _ansi(testo: str) -> bytes:
    return testo.replace("→", "->").encode("cp1252", "replace")


@dataclass
class Voce:
    """Una tavola da mettere nel file."""

    percorso: Path | None  # None: non riuscita, sta solo nell'elenco
    numero: str
    titolo: str
    sede: str = ""
    serie: str = ""
    serie_id: str = ""
    formato: str = ""
    scala: str = ""
    revisione: str = ""
    data: str = ""
    stato: str = ""
    errore: str = ""
    filigrana: str = ""  # scritta dal server, sotto il disegno
    valori: dict[str, Any] = field(default_factory=dict)  # per il nome del file


@dataclass
class Opzioni:
    uscita: str = "unico"  # unico, serie, zip
    nome: str = T.NOME_PREDEFINITO
    titolo: str = "Tavole"
    elenco: bool = True
    lavora: bool = False  # sui PDF in archivio: riduzione, colori e spessori li fa il server
    formato: str | None = None
    colori: str = "colori"
    spessori: float = 1.0
    autore: str = ""


_COLORE = re.compile(rb"(?m)(?<![\w.<>-])([\d.]+) ([\d.]+) ([\d.]+) (RG|rg)(?![\w])")
_PENNA = re.compile(rb"(?m)^([\d.]+) w(?=[ \r\n]|$)")


def _ricolora(dati: bytes, colori: str, spessori: float) -> bytes:
    """Cambia colori e spessori nel contenuto scritto da AURA. I testi lì sono codici esadecimali: non si confondono coi comandi."""
    if colori != "colori":

        def cambia(m: re.Match) -> bytes:
            r, g, b = (float(m[i]) for i in (1, 2, 3))
            v = 0.299 * r + 0.587 * g + 0.114 * b
            if colori == "nero":
                v = 1.0 if v > 0.97 else 0.0
            return b"%.3f %.3f %.3f %s" % (v, v, v, m[4])

        dati = _COLORE.sub(cambia, dati)
    if spessori != 1:
        dati = _PENNA.sub(lambda m: b"%.3f w" % (float(m[1]) * spessori), dati)
    return dati


def _lavora(pagina: Any, scrittore: Any, car: _Caratteri, v: Voce, o: Opzioni) -> None:
    """Filigrana, e per i PDF in archivio riduzione, colori e spessori."""
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, RectangleObject

    w, h = float(pagina.mediabox.width), float(pagina.mediabox.height)
    ridotta = bool(o.lavora and o.formato and abs(max(w, h) / PT - T.FORMATI[o.formato][0]) > 1)
    ricolora = o.lavora and (o.colori != "colori" or o.spessori != 1)
    if not (v.filigrana or ridotta or ricolora):
        return
    contenuto = pagina["/Contents"].get_object()
    dati = contenuto.get_data() if not isinstance(contenuto, list) else b"\n".join(x.get_object().get_data() for x in contenuto)
    if ricolora:
        dati = _ricolora(dati, o.colori, o.spessori)
    prima = b""
    if v.filigrana:
        prima = _filigrana(car, v.filigrana, w / PT, h / PT)
    dopo = b""
    if ridotta:
        lato, corto = T.FORMATI[o.formato]
        nw, nh = ((lato, corto) if w >= h else (corto, lato))
        k = min(nw * PT / w, nh * PT / h)
        dx, dy = (nw * PT - w * k) / 2, (nh * PT - h * k) / 2
        prima = b"q %.6f 0 0 %.6f %.3f %.3f cm\n" % (k, k, dx, dy) + prima
        dopo = b"\nQ\n0 0 0 rg " + car.scrivi(
            f"RIDOTTA in {o.formato} da {v.formato or 'altro formato'} (×{f'{k:.3f}'.replace('.', ',')}): le scale scritte valgono nel formato originale. "
            + _ridotte(v.scala, k), 8, 3, 1.8)  # fmt: skip
        pagina[NameObject("/MediaBox")] = RectangleObject((0, 0, nw * PT, nh * PT))
        pagina.pop("/CropBox", None)
    nuovo = DecodedStreamObject()
    nuovo.set_data(prima + b"q\n" + dati + b"\nQ\n" + dopo)
    pagina[NameObject("/Contents")] = scrittore._add_object(nuovo.flate_encode())
    risorse = DictionaryObject(pagina["/Resources"].get_object())
    risorse[NameObject("/Font")] = DictionaryObject({**(risorse.get("/Font") or DictionaryObject()).get_object(), **car.risorse})
    pagina[NameObject("/Resources")] = risorse


def _ridotte(scala: str, k: float) -> str:
    """«1:100» ridotta di 0,5 → «Qui 1:100 = 1:200»."""
    coppie = []
    for s in re.findall(r"1:([\d,.]+)", scala):
        v = float(s.replace(",", "."))
        coppie.append(f"1:{s} = {T.testo_scala(tonda(v / k))}")
    return f"Qui {', '.join(coppie)}." if coppie else ""


def tonda(scala: float) -> float:
    """La scala dopo una riduzione fra formati A è quasi tonda (1:200,24): sotto lo 0,5% si scrive tonda."""
    for cifre in (1, 2, 3):
        passo = 10 ** (len(str(int(scala))) - cifre)
        t = round(scala / passo) * passo
        if t and abs(t - scala) / scala < 0.005:
            return t
    return round(scala)


def _filigrana(car: _Caratteri, testo: str, larga: float, alta: float) -> bytes:
    import math

    a = math.atan2(alta, larga)
    alto = min(alta * 0.22, 0.75 * math.hypot(larga, alta) / max(car.larghezza(testo, 1, True), 0.1))
    l_ = car.larghezza(testo, alto, True)
    c, s = math.cos(a), math.sin(a)
    x = larga / 2 - c * l_ / 2 + s * alto / 2
    y = alta / 2 - s * l_ / 2 - c * alto / 2
    return b"q 0.880 0.880 0.880 rg BT /AuG %.2f Tf %.5f %.5f %.5f %.5f %.2f %.2f Tm (%s) Tj ET Q\n" % (
        alto * CORPO * PT, c, s, -s, c, x * PT, y * PT, re.sub(rb"([()\\])", rb"\\\1", _ansi(testo)))  # fmt: skip


COLONNE = (("N.", 9), ("Numero", 26), ("Titolo", 101), ("Formato", 17), ("Scala", 24), ("Rev.", 12), ("Data", 20), ("Stato", 28), ("Pag.", 10))
RIGHE_PAGINA = 28


def _elenco(scrittore: Any, car: _Caratteri, voci: list[Voce], o: Opzioni, quante: Callable[[int], int]) -> int:
    """Le pagine dell'elenco degli elaborati, in testa al file. [quante](n) = pagina della tavola n. Restituisce quante pagine sono."""
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    fatte = [v for v in voci if v.percorso]
    mancano = [v for v in voci if not v.percorso]
    righe: list[tuple[str, Any]] = []
    ultimo = None
    for i, v in enumerate(fatte):
        gruppo = " · ".join(x for x in (v.sede, v.serie) if x)
        if gruppo != ultimo:
            righe.append(("gruppo", gruppo))
            ultimo = gruppo
        righe.append(("voce", (i, v)))
    if mancano:
        righe.append(("mancano", f"NON SONO IN QUESTO FILE: {len(mancano)} tavole su {len(voci)}"))
        righe += [("manca", v) for v in mancano]
    pagine = max(1, -(-len(righe) // RIGHE_PAGINA))
    for p in range(pagine):
        s = bytearray(b"0 0 0 rg 0 0 0 RG 0.35 w\n")
        s += car.scrivi("ELENCO DEGLI ELABORATI" + (" – FILE INCOMPLETO" if mancano else ""), 25, 191, 4.5, True)
        s += car.scrivi(car.corto(o.titolo, 190, 3), 25, 184, 3)
        s += car.scrivi(f"{len(fatte)} tavole · {datetime.now():%d/%m/%Y %H:%M} · pagina {p + 1} di {pagine}", 220, 184, 2.2)
        y = 177.0
        s += b"%.2f %.2f m %.2f %.2f l S\n" % (25 * PT, (y - 2) * PT, 287 * PT, (y - 2) * PT)
        x = 25.0
        for nome, larga in COLONNE:
            s += car.scrivi(nome, x + 1, y, 2.2, True)
            x += larga
        s += b"0.1 w\n"
        for tipo, r in righe[p * RIGHE_PAGINA : (p + 1) * RIGHE_PAGINA]:
            y -= 5.8
            if tipo in ("gruppo", "mancano"):
                s += car.scrivi(car.corto(r, 258, 2.4, True), 26, y, 2.4, True)
            else:
                i, v = r if tipo == "voce" else (None, r)
                celle = ["" if i is None else str(i + 1), v.numero, v.titolo if i is not None else f"{v.titolo}: {v.errore}", v.formato, v.scala, v.revisione,
                         v.data, v.stato, "" if i is None else str(quante(i) + pagine)]  # fmt: skip
                x = 25.0
                for (_, larga), t in zip(COLONNE, celle, strict=True):
                    s += car.scrivi(car.corto(t, larga - 2, 2.1), x + 1, y, 2.1)
                    x += larga
            s += b"%.2f %.2f m %.2f %.2f l S\n" % (25 * PT, (y - 1.8) * PT, 287 * PT, (y - 1.8) * PT)
        scrittore.insert_blank_page(297 * PT, 210 * PT, p)
        pagina = scrittore.pages[p]
        flusso = DecodedStreamObject()
        flusso.set_data(bytes(s))
        pagina[NameObject("/Contents")] = scrittore._add_object(flusso.flate_encode())
        pagina[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): car.risorse})
    return pagine


def _riusa_caratteri(pagina: Any, visti: dict[str, Any]) -> None:
    """Ogni tavola porta gli stessi caratteri incorporati: nel file unito se ne tiene una copia sola."""
    from pypdf.generic import NameObject

    try:
        tipi = pagina["/Resources"].get_object().get("/Font")
        if tipi is None:
            return
        tipi = tipi.get_object()
        for nome in list(tipi):
            f = tipi[nome].get_object()
            chiave = str(f.get("/BaseFont")) + str(f.get("/Encoding"))
            figli = f.get("/DescendantFonts")
            if figli is None:
                continue
            descrittore = figli[0].get_object()["/FontDescriptor"].get_object()
            flusso = descrittore["/FontFile2"].get_object()
            chiave += str(zlib.crc32(flusso.get_data()))
            if chiave in visti:
                tipi[NameObject(nome)] = visti[chiave]
            else:
                visti[chiave] = tipi.raw_get(nome)
    except (KeyError, AttributeError, TypeError, IndexError):  # un PDF di altra forma resta com'è
        return


def unisci(voci: list[Voce], o: Opzioni, destinazione: Path, battito: Callable[[], None] = lambda: None) -> int:
    """Le tavole riuscite in un solo PDF, con segnalibri e, se richiesto, l'elenco davanti. Restituisce le pagine scritte."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import BooleanObject, DictionaryObject, NameObject, TextStringObject

    scrittore = PdfWriter()
    car = _Caratteri(scrittore)
    visti: dict[str, Any] = {}
    fatte = [v for v in voci if v.percorso]
    for i, v in enumerate(fatte):
        with open(v.percorso, "rb") as f:
            pagina = scrittore.add_page(PdfReader(f).pages[0])
            _riusa_caratteri(pagina, visti)
            _lavora(pagina, scrittore, car, v, o)
        if i % 10 == 9:
            battito()
    davanti = _elenco(scrittore, car, voci, o, lambda i: i + 1) if o.elenco else 0
    if davanti:
        scrittore.add_outline_item("Elenco degli elaborati", 0)
    serie = {v.serie_id for v in fatte}
    padri: dict[str, Any] = {}
    for i, v in enumerate(fatte):
        padre = None
        if len(serie) > 1:
            if v.serie_id not in padri:
                padri[v.serie_id] = scrittore.add_outline_item(" · ".join(x for x in (v.sede, v.serie) if x) or "Serie", davanti + i)
            padre = padri[v.serie_id]
        scrittore.add_outline_item(f"{v.numero} – {v.titolo}" + (f" (rev. {v.revisione})" if v.revisione else ""), davanti + i, parent=padre)
    scrittore.add_metadata({"/Title": o.titolo + (" (INCOMPLETO)" if len(fatte) < len(voci) else ""), "/Author": o.autore, "/Creator": "AURA",
                            "/Subject": f"{len(fatte)} tavole", "/Producer": "AURA"})  # fmt: skip
    radice = scrittore._root_object
    radice[NameObject("/Lang")] = TextStringObject("it-IT")
    radice[NameObject("/PageMode")] = NameObject("/UseOutlines")
    # una tavola in scala non si deve adattare al foglio della stampante
    radice[NameObject("/ViewerPreferences")] = DictionaryObject({NameObject("/PrintScaling"): NameObject("/None"),
                                                                 NameObject("/PickTrayByPDFSize"): BooleanObject(True)})  # fmt: skip
    battito()
    scrittore.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)
    n = len(scrittore.pages)
    _scrivi(destinazione, scrittore.write)
    return n


def _scrivi(destinazione: Path, scrive: Callable[[Any], Any]) -> None:
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    prov = destinazione.with_name(f".{uuid.uuid4().hex}.tmp")
    try:
        with open(prov, "wb") as f:
            scrive(f)
        os.replace(prov, destinazione)
    finally:
        prov.unlink(missing_ok=True)


TITOLI_ELENCO = ["Sede", "Serie", "Numero", "Titolo", "Formato", "Scala", "Revisione", "Data", "Stato", "Nel file", "Motivo"]


def righe_elenco(voci: list[Voce]) -> list[list[Any]]:
    return [[v.sede, v.serie, v.numero, v.titolo, v.formato, v.scala, v.revisione, v.data, v.stato, "sì" if v.percorso else "no", v.errore] for v in voci]


def componi(voci: list[Voce], o: Opzioni, cartella: Path, battito: Callable[[], None] = lambda: None) -> list[dict[str, Any]]:
    """I file da scaricare, in [cartella]: [{nome, file, dimensione, sha256, pagine}]."""
    from common.patrimonio import fogli

    if not any(v.percorso for v in voci):
        raise PdfNonValido("Nessuna tavola è riuscita: non c'è niente da unire")
    incompleto = "_INCOMPLETO" if any(not v.percorso for v in voci) else ""
    fuori: list[dict[str, Any]] = []

    def registra(p: Path, nome: str, pagine: int | None) -> None:
        fuori.append({"nome": nome, "file": p.name, "dimensione": p.stat().st_size, "sha256": A.impronta(p), "pagine": pagine})

    if o.uscita == "zip":
        nomi = T.nomi_file(o.nome, [v.valori for v in voci])
        p = cartella / f"{uuid.uuid4().hex}.zip"
        singola = Opzioni(**{**o.__dict__, "elenco": False})

        def scrivi(f) -> None:
            with zipfile.ZipFile(f, "w", zipfile.ZIP_STORED, allowZip64=True) as z:  # i PDF sono già compressi
                for i, (v, nome) in enumerate(zip(voci, nomi, strict=True)):
                    if not v.percorso:
                        continue
                    if o.lavora or v.filigrana:
                        prov = cartella / f".{uuid.uuid4().hex}.pdf"
                        try:
                            unisci([v], Opzioni(**{**singola.__dict__, "titolo": f"{v.numero} – {v.titolo}"}), prov)
                            z.write(prov, nome)
                        finally:
                            prov.unlink(missing_ok=True)
                    else:
                        z.write(v.percorso, nome)
                    if i % 10 == 9:
                        battito()
                if o.elenco:
                    z.writestr("_Elenco degli elaborati.xlsx", fogli.scrivi("xlsx", ["File", *TITOLI_ELENCO], [
                        [n if v.percorso else "", *r] for n, v, r in zip(nomi, voci, righe_elenco(voci), strict=True)], "Elaborati"))  # fmt: skip
                if incompleto:
                    z.writestr("_INCOMPLETO - tavole non riuscite.txt", "\r\n".join(
                        ["Queste tavole NON sono nello ZIP:", ""] + [f"{v.numero} – {v.titolo} ({v.serie}): {v.errore}" for v in voci if not v.percorso]).encode("utf-8-sig"))  # fmt: skip

        _scrivi(p, scrivi)
        registra(p, T.ripulisci(o.titolo) + incompleto + ".zip", None)
        return fuori
    gruppi: list[tuple[str, list[Voce]]] = []
    if o.uscita == "serie":
        per: dict[str, list[Voce]] = {}
        for v in voci:
            per.setdefault(v.serie_id, []).append(v)
        gruppi = [(" - ".join(x for x in (g[0].sede, g[0].serie) if x) or o.titolo, g) for g in per.values()]
    else:
        gruppi = [(o.titolo, voci)]
    presi: set[str] = set()
    for titolo, g in gruppi:
        if not any(v.percorso for v in g):  # di questa serie non c'è niente: lo dicono la stampa e l'elenco
            continue
        p = cartella / f"{uuid.uuid4().hex}.pdf"
        pagine = unisci(g, Opzioni(**{**o.__dict__, "titolo": titolo}), p, battito)
        nome, n = T.ripulisci(titolo), 1
        while nome.casefold() in presi:
            n += 1
            nome = f"{T.ripulisci(titolo)}_{n}"
        presi.add(nome.casefold())
        registra(p, nome + ("_INCOMPLETO" if any(not v.percorso for v in g) else "") + ".pdf", pagine)
        battito()
    return fuori

