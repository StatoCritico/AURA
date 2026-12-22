"""Testi delle fonti in passaggi: per articolo e comma le norme (struttura della libreria normativa),
per paragrafi gli altri testi (pagine HTML, PDF, testi di EUR-Lex). Conversione best effort di HTML e
PDF in testo, senza servizi esterni (BeautifulSoup, pypdf se installato)."""

from __future__ import annotations

import hashlib
import io
import logging
import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

log = logging.getLogger("common.specialistica")

MAX_PASSAGGIO = 2500  # caratteri al massimo di un passaggio (un comma lungo si divide)
MODULO_CON_TESTO = 3000  # caratteri oltre i quali un <form> è la pagina e non un modulo di ricerca
MAX_XML = 50 * 1024 * 1024
MIN_PARAGRAFO = 400  # paragrafi brevi si uniscono ai successivi
_SPAZI = re.compile(r"[ \t ]+")


@dataclass
class Passaggio:
    riferimento: str
    testo: str

    @property
    def impronta(self) -> str:
        return hashlib.sha256(f"{self.riferimento}\n{self.testo}".encode()).hexdigest()


def _dividi(testo: str, massimo: int = MAX_PASSAGGIO) -> list[str]:
    """Testo lungo in pezzi, preferibilmente alla fine di una frase."""
    testo = testo.strip()
    pezzi = []
    while len(testo) > massimo:
        taglio = max(testo.rfind(". ", 0, massimo), testo.rfind("; ", 0, massimo))
        if taglio < massimo // 2:
            taglio = testo.rfind(" ", 0, massimo)
        if taglio <= 0:
            taglio = massimo
        pezzi.append(testo[: taglio + 1].strip())
        testo = testo[taglio + 1 :].strip()
    if testo:
        pezzi.append(testo)
    return pezzi


def riferimento_articolo(articolo: str, comma: str | None = None, allegato: str | None = None) -> str:
    rif = f"art. {articolo}"
    if comma:
        rif += f", comma {comma}"
    if allegato:
        rif = f"allegato {allegato}, {rif}"
    return rif


def passaggi_articolo(articolo: str, struttura: dict, allegato: str | None = None) -> list[Passaggio]:
    """Un passaggio per comma (Articolo.to_dict della libreria normativa); la rubrica apre il primo."""
    rubrica = (struttura.get("rubrica") or "").strip()
    uscita: list[Passaggio] = []
    commi = struttura.get("commi") or []
    for i, c in enumerate(commi):
        testo = (c.get("testo") or "").strip()
        if not testo:
            continue
        if i == 0 and rubrica:
            testo = f"({rubrica}) {testo}"
        numero = c.get("numero") or None
        unico = len(commi) == 1
        pezzi = _dividi(testo)
        for j, pezzo in enumerate(pezzi):
            rif = riferimento_articolo(articolo, None if unico else numero, allegato)
            if len(pezzi) > 1:
                rif += f" (parte {j + 1})"
            uscita.append(Passaggio(rif, pezzo))
    return uscita


def passaggi_testo(testo: str, prefisso: str = "paragrafo") -> list[Passaggio]:
    """Testo libero in passaggi: paragrafi (righe vuote), uniti fino a MIN_PARAGRAFO caratteri e
    divisi oltre MAX_PASSAGGIO; i riferimenti sono «paragrafo 1», «paragrafo 2»... Se il testo ha
    articoli («Art. 3») il riferimento li segue."""
    righe = [_SPAZI.sub(" ", r).strip() for r in testo.replace("\r", "").split("\n")]
    paragrafi: list[str] = []
    corrente: list[str] = []
    for r in righe:
        if not r:
            if corrente:
                paragrafi.append(" ".join(corrente))
                corrente = []
            continue
        corrente.append(r)
    if corrente:
        paragrafi.append(" ".join(corrente))
    uniti: list[str] = []
    for p in paragrafi:
        if uniti and len(uniti[-1]) < MIN_PARAGRAFO and not re.match(r"^(Art\.|Articolo)\s*\d", p):
            uniti[-1] = f"{uniti[-1]}\n{p}"
        else:
            uniti.append(p)
    uscita: list[Passaggio] = []
    articolo = None
    n = 0
    for p in uniti:
        if m := re.match(r"^(?:Art\.|Articolo)\s*(\d+[\s-]*(?:bis|ter|quater|quinquies|sexies)?)", p):
            articolo = re.sub(r"\s+", "", m.group(1))
        for pezzo in _dividi(p):
            n += 1
            rif = f"art. {articolo}" if articolo else f"{prefisso} {n}"
            uscita.append(Passaggio(rif, pezzo))
    return uscita


def da_html(html: str) -> str:
    """Testo visibile di una pagina HTML, con i blocchi su righe separate."""
    soup = BeautifulSoup(html, "html.parser")
    for el in soup(["script", "style", "nav", "header", "footer", "noscript", "aside"]):
        el.decompose()
    for modulo in soup("form"):
        # nei siti ASP.NET (es. leggi di Puglia e Basilicata) tutta la pagina sta in un modulo: si tiene se ha testo
        if len(modulo.get_text(" ", strip=True)) >= MODULO_CON_TESTO:
            modulo.unwrap()
        else:
            modulo.decompose()
    corpo = soup.find("main") or soup.find("article") or soup.body or soup
    for br in corpo.find_all("br"):
        br.replace_with("\n")
    blocchi = []
    for el in corpo.find_all(["p", "li", "h1", "h2", "h3", "h4", "td", "div"]):
        if el.find(["p", "li", "div", "table"]):
            continue  # solo i blocchi "foglia"
        t = _SPAZI.sub(" ", el.get_text(" ")).strip()
        if t:
            blocchi.append(t)
    if not blocchi:
        return _SPAZI.sub(" ", corpo.get_text("\n")).strip()
    return "\n\n".join(blocchi)


def da_pdf(contenuto: bytes) -> str:
    """Testo di un PDF con pypdf (se installato); stringa vuota se il PDF non ha testo (scansione)."""
    try:
        from pypdf import PdfReader  # type: ignore[import-not-found]
    except ImportError:
        log.info("pypdf non installato: il testo dei PDF non si estrae")
        return ""
    try:
        lettore = PdfReader(io.BytesIO(contenuto))
        return "\n\n".join((pagina.extract_text() or "") for pagina in lettore.pages)
    except Exception as e:  # noqa: BLE001 - PDF danneggiati o cifrati
        log.info("PDF non leggibile: %r", e)
        return ""


def da_docx(contenuto: bytes) -> str:
    """Testo di un DOCX (paragrafi e celle, senza intestazioni); vuoto se il file non è leggibile."""
    import zipfile

    try:
        with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
            if z.getinfo("word/document.xml").file_size > MAX_XML:
                return ""
            soup = BeautifulSoup(z.read("word/document.xml"), "xml")
    except (zipfile.BadZipFile, KeyError, OSError) as e:
        log.info("DOCX non leggibile: %r", e)
        return ""
    paragrafi = ("".join(t.get_text() for t in p.find_all("t")).strip() for p in soup.find_all("p"))
    return "\n\n".join(p for p in paragrafi if p)


def da_contenuto(contenuto: bytes, tipo: str, codifica: str | None = None) -> str:
    """Testo da un file scaricato secondo il Content-Type (o il contenuto)."""
    if tipo == "application/pdf" or contenuto[:5] == b"%PDF-":
        return da_pdf(contenuto)
    if contenuto[:4] == b"PK\x03\x04":
        return da_docx(contenuto)
    if contenuto[:4] == b"\xd0\xcf\x11\xe0":  # DOC di Word 97-2003: resta il documento originale
        return ""
    testo = contenuto.decode(codifica or "utf-8", errors="replace")
    if "html" in tipo or "xml" in tipo or testo.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        return da_html(testo)
    if tipo.startswith("text/") or not tipo:
        return testo
    return ""


def impronta(passaggi: list[Passaggio]) -> str:
    h = hashlib.sha256()
    for p in passaggi:
        h.update(p.impronta.encode())
    return h.hexdigest()
