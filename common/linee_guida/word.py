"""Le proposte dentro una copia del .docx, come revisioni di Word (w:ins, w:del) da accettare o rifiutare: l'originale non si tocca.

La frase deve trovarsi una volta sola, dentro un solo capoverso e in testo semplice. Altrimenti (frase ripetuta, collegamenti, campi, note,
revisioni già presenti) non si indovina: diventa un commento sul capoverso, e se non si trova proprio resta nell'elenco a parte, che è un
commento in fondo al documento. Accettando tutto si ottiene il testo proposto, rifiutando tutto quello di partenza."""

from __future__ import annotations

import copy
import io
import re
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime

from lxml import etree

from common.citazioni import ESATTO, _modello

AUTORE = "AURA (proposta)"
REVISIONE, COMMENTO, ELENCO = "revisione", "commento", "elenco"  # dove è finita una proposta
MAX_XML = 60_000_000  # byte di word/document.xml: oltre, il file non è un documento normale

_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{_NS}}}"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_TIPI = "http://schemas.openxmlformats.org/package/2006/content-types"
_TIPO_COMMENTI = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"
_MIME_COMMENTI = "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"
_IN_CASELLA = (W + "txbxContent",)  # le caselle di testo sono scritte due volte (nuovo e vecchio formato)


class WordNonValido(ValueError):
    pass


@dataclass
class Proposta:
    id: str
    frase: str  # com'è nel documento
    nuovo: str  # vuoto: solo commento
    nota: str = ""


def _parser():
    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)


def _leggi(contenuto: bytes) -> tuple[zipfile.ZipFile, etree._Element]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(contenuto))
        if zf.getinfo("word/document.xml").file_size > MAX_XML:
            raise WordNonValido("Il documento Word è troppo grande")
        return zf, etree.fromstring(zf.read("word/document.xml"), _parser())
    except (zipfile.BadZipFile, KeyError, etree.XMLSyntaxError) as e:
        raise WordNonValido("Il file non è un documento Word leggibile") from e


def _testo_run(r: etree._Element) -> str | None:
    """Il testo di un w:r fatto solo di testo, tabulazioni e a capo; None se contiene altro (immagini, note, campi)."""
    parti = []
    for x in r:
        if x.tag == W + "rPr":
            continue
        if x.tag == W + "t":
            parti.append(x.text or "")
        elif x.tag == W + "tab":
            parti.append("\t")
        elif x.tag == W + "br" and x.get(W + "type") in (None, "textWrapping"):
            parti.append("\n")
        elif x.tag == W + "lastRenderedPageBreak":
            continue
        else:
            return None
    return "".join(parti)


_BARRIERA = "\uffff"  # un pezzo che non si può riscrivere: nessuna frase lo attraversa


def _capoverso(p: etree._Element) -> tuple[str, list[tuple[etree._Element, int, int]]]:
    """(testo, [(w:r, inizio, fine)]) dei soli pezzi che sono figli diretti del capoverso."""
    testo, pezzi = "", []
    for x in p:
        if x.tag == W + "r":
            t = _testo_run(x)
            if t is None:
                testo += _BARRIERA
            elif t:
                pezzi.append((x, len(testo), len(testo) + len(t)))
                testo += t
        elif x.tag not in (W + "pPr", W + "proofErr", W + "bookmarkStart", W + "bookmarkEnd", W + "commentRangeStart", W + "commentRangeEnd"):
            testo += _BARRIERA
    return testo, pezzi


def _tutto(p: etree._Element) -> str:
    return "".join(x.text or "" if x.tag == W + "t" else " " for x in p.iter(W + "t", W + "tab", W + "br"))


def _run(modello: etree._Element, testo: str, cancellato: bool = False) -> etree._Element:
    r = etree.Element(W + "r")
    if (rpr := modello.find(W + "rPr")) is not None:
        r.append(copy.deepcopy(rpr))
    for pezzo in re.split(r"([\t\n])", testo):
        if pezzo == "\t":
            etree.SubElement(r, W + "tab")
        elif pezzo == "\n":
            etree.SubElement(r, W + "br")
        elif pezzo:
            t = etree.SubElement(r, W + ("delText" if cancellato else "t"))
            t.text = pezzo
            t.set(_XML_SPACE, "preserve")
    return r


def _nucleo(vecchio: str, nuovo: str) -> tuple[int, int, str]:
    """Solo le parole che cambiano: (caratteri uguali all'inizio, uguali alla fine, testo nuovo), senza tagliare una parola."""
    a, b = re.findall(r"\s+|\S+", vecchio), re.findall(r"\s+|\S+", nuovo)
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    j = 0
    while j < min(len(a), len(b)) - i and a[-1 - j] == b[-1 - j]:
        j += 1
    return len("".join(a[:i])), len("".join(a[len(a) - j :])), "".join(b[i : len(b) - j])


class _Copia:
    def __init__(self, contenuto: bytes):
        self.zf, self.radice = _leggi(contenuto)
        self.capoversi = [p for p in self.radice.iter(W + "p") if not any(a.tag in _IN_CASELLA for a in p.iterancestors())]
        self.adesso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.commenti: list[tuple[int, str]] = []
        numeri = [int(v) for x in self.radice.iter() for k, v in x.attrib.items() if k == W + "id" and re.fullmatch(r"\d{1,9}", v)]
        self.prossimo = max(numeri, default=0) + 1
        self.esistenti = etree.fromstring(self.zf.read("word/comments.xml"), _parser()) if "word/comments.xml" in self.zf.namelist() else None
        for c in self.esistenti if self.esistenti is not None else ():
            if (c.get(W + "id") or "").isdigit():
                self.prossimo = max(self.prossimo, int(c.get(W + "id")) + 1)

    def _id(self) -> str:
        self.prossimo += 1
        return str(self.prossimo - 1)

    def _segno(self, nome: str) -> etree._Element:
        x = etree.Element(W + nome)
        x.set(W + "id", self._id())
        x.set(W + "author", AUTORE)
        x.set(W + "date", self.adesso)
        return x

    def commenta(self, prima: etree._Element, dopo: etree._Element, testo: str) -> None:
        """Un commento sul tratto fra due elementi dello stesso capoverso."""
        n = self._id()
        inizio, fine = etree.Element(W + "commentRangeStart"), etree.Element(W + "commentRangeEnd")
        inizio.set(W + "id", n)
        fine.set(W + "id", n)
        prima.addprevious(inizio)
        dopo.addnext(fine)
        r = etree.Element(W + "r")
        etree.SubElement(r, W + "commentReference").set(W + "id", n)
        fine.addnext(r)
        self.commenti.append((int(n), testo))

    def commenta_capoverso(self, p: etree._Element, testo: str) -> None:
        figli = [x for x in p if x.tag != W + "pPr"]
        if not figli:
            figli = [etree.SubElement(p, W + "r")]
        self.commenta(figli[0], figli[-1], testo)

    def applica(self, x: Proposta) -> str:
        cerca = _modello(x.frase, ESATTO) if x.frase.strip() else None
        if cerca is None:
            return ELENCO
        trovati = [(p, m) for p in self.capoversi for m in cerca.finditer(_capoverso(p)[0])]
        if len(trovati) == 1 and x.nuovo.strip():
            p, m = trovati[0]
            if self._sostituisci(p, m.start(), m.end(), x):
                return REVISIONE
        dove = trovati[0][0] if trovati else next((p for p in self.capoversi if cerca.search(_tutto(p))), None)
        if dove is None:
            return ELENCO
        self.commenta_capoverso(dove, _commento(x, con_testo=True))
        return COMMENTO

    def _sostituisci(self, p: etree._Element, inizio: int, fine: int, x: Proposta) -> bool:
        testo, pezzi = _capoverso(p)
        prima, dopo, nuovo = _nucleo(testo[inizio:fine], x.nuovo.strip())
        inizio, fine = inizio + prima, fine - dopo
        if inizio == fine and not nuovo:
            return False  # il testo proposto è uguale a quello del documento
        toccati = [(r, a, b) for r, a, b in pezzi if a < fine and b > inizio]
        if not toccati:  # solo un'aggiunta: si attacca al pezzo che la precede (o la segue)
            toccati = [(r, a, b) for r, a, b in pezzi if a <= inizio <= b][:1]
            if not toccati:
                return False
        cancellato = self._segno("del")
        primo, a0, _ = toccati[0]
        ultimo, z0, z1 = toccati[-1]
        t_primo, t_ultimo = _testo_run(primo), _testo_run(ultimo)
        for r, a, b in toccati:
            if parte := _testo_run(r)[max(0, inizio - a) : max(0, min(b, fine) - a)]:
                cancellato.append(_run(r, parte, cancellato=True))
        aggiunto = self._segno("ins")
        if nuovo:
            aggiunto.append(_run(primo, nuovo))
        nuovi = [_run(primo, t_primo[: inizio - a0])] if inizio > a0 else []
        segni = [s for s in (cancellato, aggiunto) if len(s)]
        nuovi += segni
        if fine < z1:
            nuovi.append(_run(ultimo, t_ultimo[fine - z0 :]))
        for n in nuovi:
            primo.addprevious(n)
        for r, _, _ in toccati:
            p.remove(r)
        self.commenta(segni[0], segni[-1], _commento(x, con_testo=False))
        return True

    def salva(self) -> bytes:
        nuovi = {"word/document.xml": _xml(self.radice)}
        nomi = self.zf.namelist()
        if self.commenti:
            radice = self.esistenti if self.esistenti is not None else etree.Element(W + "comments", nsmap={"w": _NS})
            for n, testo in self.commenti:
                c = etree.SubElement(radice, W + "comment")
                c.set(W + "id", str(n))
                c.set(W + "author", AUTORE)
                c.set(W + "date", self.adesso)
                c.set(W + "initials", "AURA")
                for riga in testo.split("\n"):
                    t = etree.SubElement(etree.SubElement(etree.SubElement(c, W + "p"), W + "r"), W + "t")
                    t.text = riga
                    t.set(_XML_SPACE, "preserve")
            nuovi["word/comments.xml"] = _xml(radice)
            if self.esistenti is None:
                nuovi |= self._collega_commenti()
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for nome in dict.fromkeys([*nomi, *nuovi]):
                z.writestr(nome, nuovi[nome] if nome in nuovi else self.zf.read(nome))
        return out.getvalue()

    def _collega_commenti(self) -> dict[str, bytes]:
        tipi = etree.fromstring(self.zf.read("[Content_Types].xml"), _parser())
        o = etree.SubElement(tipi, f"{{{_TIPI}}}Override")
        o.set("PartName", "/word/comments.xml")
        o.set("ContentType", _MIME_COMMENTI)
        nome = "word/_rels/document.xml.rels"
        rel = (etree.fromstring(self.zf.read(nome), _parser()) if nome in self.zf.namelist()
               else etree.Element(f"{{{_REL}}}Relationships", nsmap={None: _REL}))  # fmt: skip
        ids = {r.get("Id") for r in rel}
        r = etree.SubElement(rel, f"{{{_REL}}}Relationship")
        r.set("Id", next(f"rIdAura{n}" for n in range(1, 1000) if f"rIdAura{n}" not in ids))
        r.set("Type", _TIPO_COMMENTI)
        r.set("Target", "comments.xml")
        return {"[Content_Types].xml": _xml(tipi), nome: _xml(rel)}


def _xml(radice: etree._Element) -> bytes:
    return etree.tostring(radice, xml_declaration=True, encoding="UTF-8", standalone=True)


def _commento(x: Proposta, con_testo: bool) -> str:
    righe = [x.nota] if x.nota else []
    if con_testo and x.nuovo.strip():
        righe.append(f"Testo proposto al posto di «{x.frase}»: «{x.nuovo.strip()}»" if x.frase.strip() else f"Testo proposto: «{x.nuovo.strip()}»")
    return "\n".join(righe) or "Punto da rivedere"


def con_proposte(contenuto: bytes, proposte: list[Proposta]) -> tuple[bytes, dict[str, str]]:
    """(copia del documento con le revisioni, {id della proposta: revisione, commento o elenco})."""
    c = _Copia(contenuto)
    dove = {x.id: c.applica(x) for x in proposte}
    fuori = [x for x in proposte if dove[x.id] == ELENCO]
    if fuori and c.capoversi:
        c.commenta_capoverso(c.capoversi[-1], "Proposte senza un punto preciso nel documento:\n" + "\n".join(_commento(x, True) for x in fuori))
    return c.salva(), dove


def dopo(contenuto: bytes, *, accetta: bool) -> str:
    """Il testo del documento accettando o rifiutando tutte le revisioni."""
    _, radice = _leggi(contenuto)
    righe = []
    for p in radice.iter(W + "p"):
        t = ""
        for x in p.iter(W + "t", W + "delText", W + "tab", W + "br"):
            stati = {a.tag for a in x.iterancestors()}
            if W + "del" in stati and accetta or W + "ins" in stati and not accetta:
                continue
            t += (x.text or "") if x.tag in (W + "t", W + "delText") else "\t" if x.tag == W + "tab" else "\n"
        righe.append(t)
    return "\n".join(righe)
