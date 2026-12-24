"""Template OpenDocument Text (.odt) con segnaposto `{{ nome_campo }}`.

Un .odt è un archivio ZIP; il testo è in `content.xml`. LibreOffice spezza spesso un
segnaposto in più `<text:span>`: per questo la sostituzione lavora a livello di
paragrafo, ricomponendo il testo e mantenendo lo stile del paragrafo.

Convenzioni:
- `{{ campo }}` è sostituito dal valore del campo; i ritorni a capo diventano nuovi paragrafi
  con lo stesso stile.
- Un segnaposto senza valore resta nel documento come `[[campo]]`, così è riconoscibile
  dal controllo dei segnaposto non compilati.
"""

from __future__ import annotations

import io
import re
import zipfile
from copy import deepcopy

from lxml import etree

NS = {
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
    "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
}
_TEXT = f"{{{NS['text']}}}"

PARTI = ("intestazione", "preambolo", "dispositivo", "chiusura")  # le quattro parti del testo nella carta intestata
SEGNAPOSTO = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
NON_COMPILATO = re.compile(r"\[\[([a-zA-Z_][\w.]*)\]\]")  # anche "impegni.importo"

_MANIFEST = """<?xml version="1.0" encoding="UTF-8"?>
<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">
 <manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>
 <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
 <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>
</manifest:manifest>"""

_CONTENT = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" office:version="1.2">
 <office:body><office:text>{corpo}</office:text></office:body>
</office:document-content>"""


# pagina A4 con margini di 2 cm, Arial 11: l'impaginazione dei documenti senza carta intestata
_STYLES = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
 xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" office:version="1.2">
 <office:styles><style:style style:name="Standard" style:family="paragraph"><style:text-properties
  fo:font-family="Arial" style:font-name-asian="Arial" fo:font-size="11pt" fo:language="it" fo:country="IT"/></style:style></office:styles>
 <office:automatic-styles><style:page-layout style:name="A4"><style:page-layout-properties fo:page-width="21cm"
  fo:page-height="29.7cm" fo:margin-top="2cm" fo:margin-bottom="2cm" fo:margin-left="2cm" fo:margin-right="2cm"/></style:page-layout></office:automatic-styles>
 <office:master-styles><style:master-page style:name="Standard" style:page-layout-name="A4"/></office:master-styles>
</office:document-styles>"""


class OdtNonValido(ValueError):
    pass


def _leggi_content(odt: bytes) -> tuple[zipfile.ZipFile, etree._Element]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(odt))
        if zf.read("mimetype").decode().strip() != "application/vnd.oasis.opendocument.text":
            raise OdtNonValido("Il file non è un documento ODT")
        radice = etree.fromstring(zf.read("content.xml"))
    except (zipfile.BadZipFile, KeyError, etree.XMLSyntaxError) as e:
        raise OdtNonValido("File ODT non leggibile") from e
    return zf, radice


def _testo_paragrafo(p: etree._Element) -> str:
    parti: list[str] = []

    def visita(el: etree._Element) -> None:
        if el.tag == _TEXT + "s":
            parti.append(" " * int(el.get(_TEXT + "c", "1")))
        elif el.tag == _TEXT + "tab":
            parti.append("\t")
        elif el.tag == _TEXT + "line-break":
            parti.append("\n")
        elif el.text:
            parti.append(el.text)
        for figlio in el:
            visita(figlio)
            if figlio.tail:
                parti.append(figlio.tail)

    visita(p)
    return "".join(parti)


def _paragrafi(radice: etree._Element) -> list[etree._Element]:
    return radice.findall(".//text:p", NS) + radice.findall(".//text:h", NS)


def nuovo_odt(paragrafi: list[str], xml_grezzo: bool = False) -> bytes:
    """ODT minimale valido: un paragrafo per elemento (testo semplice o XML se xml_grezzo)."""
    from xml.sax.saxutils import escape

    corpo = "".join(
        f'<text:p text:style-name="Standard">{p if xml_grezzo else escape(p)}</text:p>'
        for p in paragrafi
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr(
            zipfile.ZipInfo("mimetype"),
            "application/vnd.oasis.opendocument.text",
            compress_type=zipfile.ZIP_STORED,
        )
        zf.writestr("META-INF/manifest.xml", _MANIFEST)
        zf.writestr("content.xml", _CONTENT.format(corpo=corpo))
        zf.writestr("styles.xml", _STYLES)
    return out.getvalue()


def estrai_testo(odt: bytes) -> str:
    _, radice = _leggi_content(odt)
    corpo = radice.find(".//office:text", NS)
    if corpo is None:
        return ""
    righe = [_testo_paragrafo(el) for el in corpo.iter(_TEXT + "p", _TEXT + "h")]
    return "\n".join(righe)


def estrai_segnaposto(odt: bytes) -> list[str]:
    """Nomi dei segnaposto nell'ordine di prima comparsa."""
    _, radice = _leggi_content(odt)
    visti: list[str] = []
    for p in _paragrafi(radice):
        for nome in SEGNAPOSTO.findall(_testo_paragrafo(p)):
            if nome not in visti:
                visti.append(nome)
    return visti


DA_VERIFICARE = "AuraDaVerificare"  # stile dei testi «da verificare»: sfondo giallo


def _stile_giallo(radice: etree._Element) -> None:
    stili = radice.find("office:automatic-styles", NS)
    if stili is None:
        stili = etree.Element(f"{{{NS['office']}}}automatic-styles", nsmap={"style": NS["style"], "fo": NS["fo"]})
        radice.find("office:body", NS).addprevious(stili)
    st = f"{{{NS['style']}}}"
    stile = etree.SubElement(stili, st + "style", {st + "name": DA_VERIFICARE, st + "family": "text"})
    etree.SubElement(stile, st + "text-properties", {f"{{{NS['fo']}}}background-color": "#ffff00"},
                     nsmap={"fo": NS["fo"]})  # fmt: skip


def _scrivi_riga(p: etree._Element, riga: str, gialle: list[str]) -> bool:
    """La riga nel paragrafo; il testo da verificare, se c'è, in uno span con lo sfondo giallo."""
    giallo = next((g for g in gialle if g in riga), None)
    if giallo is None:
        p.text = riga
        return False
    prima, dopo = riga.split(giallo, 1)
    p.text = prima
    span = etree.SubElement(p, _TEXT + "span", {_TEXT + "style-name": DA_VERIFICARE})
    span.text, span.tail = giallo, dopo
    return True


# --- impaginazione del testo dei modelli (23/12/2026) -------------------------------------------------
#
# Il testo dei modelli è semplice, un capoverso per riga: senza queste regole tutte le righe avrebbero lo stile del
# segnaposto. Le parole non cambiano: titolo, formule centrate («DICHIARA»), elenchi con il rientro, firma a destra
# e note più piccole dopo la riga di asterischi.

_FIRMA = re.compile(r"\(?\s*(sottoscritto|firmato|firma)\s+(digitalmente|elettronicamente)([^.]*| da .{3,150})$", re.I)
_ASTERISCHI = re.compile(r"\*(\s*\*){2,}$")
_FORMULA = re.compile(r"[A-ZÀ-Ü0-9][A-ZÀ-Ü0-9 '’.,()/-]{3,59}:?$")
_CORPO = {"fo:text-align": "justify", "fo:margin-bottom": "0.1cm"}
_ASPETTI: dict[str, tuple[dict[str, str], dict[str, str]]] = {  # nome -> (proprietà del capoverso, del testo)
    "Titolo": ({"fo:text-align": "justify", "fo:border": "0.5pt solid #000000", "fo:padding": "0.1cm",
                "fo:margin-bottom": "0.3cm"}, {"fo:font-weight": "bold"}),
    "Formula": ({"fo:text-align": "center", "fo:margin-top": "0.2cm", "fo:margin-bottom": "0.2cm",
                 "fo:keep-with-next": "always"}, {"fo:font-weight": "bold"}),
    "Elenco": ({**_CORPO, "fo:margin-left": "0.8cm", "fo:text-indent": "-0.35cm"}, {}),
    "Firma": ({"fo:text-align": "center", "fo:margin-left": "9cm", "fo:margin-top": "0.5cm", "fo:margin-bottom": "0.8cm"}, {}),
    "Corpo": (_CORPO, {}),
}  # fmt: skip


def _aspetto(riga: str, note: bool, titolo: bool) -> str:
    r = riga.strip()
    if titolo:
        return "Titolo"
    if _ASTERISCHI.match(r):
        return "Formula"
    if note:
        return "NotaTitolo" if r.startswith("*") else "NotaElenco" if r.startswith(("- ", "• ")) else "NotaCorpo"
    if _FIRMA.match(r):
        return "Firma"
    if r.startswith(("- ", "– ", "• ")):
        return "Elenco"
    return "Formula" if _FORMULA.match(r) and any(c.isalpha() for c in r) else "Corpo"


def _con_prefisso(nome: str) -> str:
    p, n = nome.split(":")
    return f"{{{NS[p]}}}{n}"


class _Impaginazione:
    """Assegna ai capoversi gli stili di [_ASPETTI], ognuno derivato dallo stile che il segnaposto ha nella carta."""

    def __init__(self, radice: etree._Element):
        self.radice = radice
        self.note = False
        self.fatti: set[str] = set()

    def stili(self) -> etree._Element:
        s = self.radice.find("office:automatic-styles", NS)
        if s is None:
            s = etree.Element(_con_prefisso("office:automatic-styles"), nsmap={"style": NS["style"], "fo": NS["fo"]})
            self.radice.find("office:body", NS).addprevious(s)
        return s

    def applica(self, p: etree._Element, riga: str, titolo: bool = False) -> None:
        aspetto = _aspetto(riga, self.note, titolo)
        if _ASTERISCHI.match(riga.strip()):
            self.note = True
        base = p.get(_TEXT + "style-name") or "Standard"
        nome = f"Aura{aspetto}_{base}"
        if nome not in self.fatti:
            self.fatti.add(nome)
            self._crea(nome, aspetto, base)
        p.set(_TEXT + "style-name", nome)

    def _crea(self, nome: str, aspetto: str, base: str) -> None:
        stili = self.stili()
        nome_stile, padre = _con_prefisso("style:name"), _con_prefisso("style:parent-style-name")
        origine = next((x for x in stili if x.get(nome_stile) == base and x.get(_con_prefisso("style:family")) == "paragraph"), None)
        if origine is not None:  # stile della carta scritto a mano sul capoverso: si copia
            nuovo = deepcopy(origine)
            nuovo.attrib.pop(_con_prefisso("style:master-page-name"), None)
        else:
            nuovo = etree.Element(_con_prefisso("style:style"), {_con_prefisso("style:family"): "paragraph", padre: base},
                                  nsmap={"style": NS["style"], "fo": NS["fo"]})  # fmt: skip
        nuovo.set(nome_stile, nome)
        capoverso, testo = _ASPETTI["Corpo" if aspetto == "NotaTitolo" else aspetto.removeprefix("Nota")]
        if aspetto.startswith("Nota"):
            if aspetto == "NotaTitolo":
                capoverso = capoverso | {"fo:keep-with-next": "always"}
            testo = {"fo:font-size": "8pt"} | ({"fo:font-weight": "bold"} if aspetto == "NotaTitolo" else {})
        for elemento, proprieta in (("style:paragraph-properties", capoverso), ("style:text-properties", testo)):
            if not proprieta:
                continue
            e = nuovo.find(elemento, NS)
            if e is None:
                e = etree.Element(_con_prefisso(elemento))
                nuovo.insert(0, e) if elemento == "style:paragraph-properties" else nuovo.append(e)
            for k, v in proprieta.items():
                e.set(_con_prefisso(k), v)
        stili.append(nuovo)


# --- dati dell'unità operativa nella carta intestata (23/12/2026) ------------------------------------


def _nodi(p: etree._Element) -> list[tuple[etree._Element, str]]:
    """I testi del capoverso, nell'ordine: (elemento, «text» o «tail»)."""
    out: list[tuple[etree._Element, str]] = []

    def visita(el: etree._Element) -> None:
        if el.text:
            out.append((el, "text"))
        for figlio in el:
            visita(figlio)
            if figlio.tail:
                out.append((figlio, "tail"))

    visita(p)
    return out


# etichetta di un recapito, con il separatore davanti, attaccata al segnaposto in fondo al testo
_ETICHETTA_VUOTA = re.compile(r"(?:\s*[-–|·,;]\s*)?\b(?:tel(?:efono)?|fax|cell|e-?mail|pe[co]|peo)\b\.?\s*:?\s*\{\{\s*\w+\s*\}\}$", re.I)


def _compila_fissi(radice: etree._Element, fissi: dict[str, str]) -> None:
    """Sostituisce i segnaposto di [fissi] (dati dell'unità operativa) senza toccare il formato del resto del
    capoverso, anche in intestazione e piè di pagina. Un capoverso i cui segnaposto sono tutti senza valore resta vuoto."""

    def valore(m: re.Match) -> str:
        return str(fissi[m.group(1)] or "") if m.group(1) in fissi else m.group(0)

    for p in _paragrafi(radice):
        nodi = _nodi(p)
        unito = "".join(getattr(e, k) for e, k in nodi)
        nomi = [n for n in SEGNAPOSTO.findall(unito) if n in fissi]
        if not nomi:
            continue
        if not any(fissi[n] for n in nomi):
            for e, k in nodi:
                setattr(e, k, None)
            continue
        # un segnaposto spezzato su più pezzi di testo va tutto nel primo, con il suo formato; senza valore se ne va
        # con la sua etichetta («- Fax {{uo_fax}}»)
        for m in reversed([m for m in SEGNAPOSTO.finditer(unito) if m.group(1) in fissi]):
            nuovo = valore(m)
            if not nuovo:
                m = _ETICHETTA_VUOTA.search(unito, 0, m.end()) or m
            posizione = 0
            for e, k in nodi:
                t = getattr(e, k) or ""
                inizio, fine = max(m.start() - posizione, 0), min(m.end() - posizione, len(t))
                posizione += len(t)
                if inizio < fine:
                    setattr(e, k, t[:inizio] + nuovo + t[fine:])
                    nuovo = ""


def con_parti(odt: bytes) -> bytes:
    """Una carta intestata senza nessuno dei segnaposto delle quattro parti (la solita carta dell'ufficio, con logo e
    recapiti in testa e a piè di pagina) li riceve in fondo al testo, al posto dei capoversi vuoti finali."""
    zf, radice = _leggi_content(odt)
    corpo = radice.find(".//office:text", NS)
    if corpo is None or set(estrai_segnaposto(odt)) & set(PARTI):
        return odt
    ultimo = None
    for p in reversed(corpo.findall("text:p", NS)):
        if p.getnext() is not None or len(p) or (p.text or "").strip():
            break
        ultimo = p
        corpo.remove(p)
    stile = ultimo.get(_TEXT + "style-name") if ultimo is not None else "Standard"
    for nome in PARTI:
        p = etree.SubElement(corpo, _TEXT + "p", {_TEXT + "style-name": stile or "Standard"})
        p.text = f"{{{{{nome}}}}}"
    return _riscrivi(zf, {"content.xml": radice})


def _riscrivi(zf: zipfile.ZipFile, cambiati: dict[str, etree._Element]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as nuovo_zip:
        # "mimetype" deve essere il primo file, non compresso
        nuovo_zip.writestr(
            zipfile.ZipInfo("mimetype"), zf.read("mimetype"), compress_type=zipfile.ZIP_STORED
        )
        for info in zf.infolist():
            if info.filename == "mimetype":
                continue
            radice = cambiati.get(info.filename)
            dati = (
                etree.tostring(radice, xml_declaration=True, encoding="UTF-8")
                if radice is not None
                else zf.read(info.filename)
            )
            nuovo_zip.writestr(info, dati, compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


def compila(odt: bytes, valori: dict[str, str], da_verificare: list[str] | None = None, *, impagina: bool = False,
            fissi: dict[str, str] | None = None) -> bytes:  # fmt: skip
    """[da_verificare]: testi da evidenziare in giallo (capoversi con la nota «da verificare»). [impagina]: titolo,
    formule, elenchi, firma e note con il loro aspetto; una parte vuota sparisce. [fissi]: dati dell'unità operativa,
    anche in testa e a piè di pagina."""
    zf, radice = _leggi_content(odt)
    cambiati = {"content.xml": radice}
    if fissi:
        _compila_fissi(radice, fissi)
        if "styles.xml" in zf.namelist():
            cambiati["styles.xml"] = etree.fromstring(zf.read("styles.xml"))
            _compila_fissi(cambiati["styles.xml"], fissi)
    aspetto = _Impaginazione(radice) if impagina else None
    gialle = sorted({r.strip() for t in da_verificare or [] for r in t.split("\n") if r.strip()}, key=len, reverse=True)
    evidenziato = False

    for p in _paragrafi(radice):
        testo = _testo_paragrafo(p)
        if not SEGNAPOSTO.search(testo):
            continue
        parte = m.group(1) if aspetto and (m := SEGNAPOSTO.fullmatch(testo.strip())) and m.group(1) in PARTI else None
        if parte and valori.get(parte) == "" and len(p.getparent()) > 1:
            p.getparent().remove(p)
            continue

        def sostituisci(m: re.Match) -> str:
            valore = valori.get(m.group(1))
            return f"[[{m.group(1)}]]" if valore in (None, "") else str(valore)

        nuovo = SEGNAPOSTO.sub(sostituisci, testo)
        righe = nuovo.split("\n")

        # svuota il paragrafo mantenendone attributi e stile
        for figlio in list(p):
            p.remove(figlio)
        evidenziato |= _scrivi_riga(p, righe[0], gialle)
        precedente = p
        scritti = [(p, righe[0])]
        for riga in righe[1:]:
            copia = deepcopy(p)
            for figlio in list(copia):
                copia.remove(figlio)
            evidenziato |= _scrivi_riga(copia, riga, gialle)
            precedente.addnext(copia)
            precedente = copia
            scritti.append((copia, riga))
        if parte and aspetto:
            pieni = [r for _, r in scritti if r.strip()]
            for capoverso, riga in scritti:
                aspetto.applica(capoverso, riga, titolo=parte == "intestazione" and len(pieni) == 1 and bool(riga.strip()))
    if evidenziato:
        _stile_giallo(radice)

    return _riscrivi(zf, cambiati)


def segnaposto_non_compilati(testo: str) -> list[str]:
    """Segnaposto rimasti in un testo: `{{campo}}` mai sostituiti o `[[campo]]` vuoti."""
    nomi = SEGNAPOSTO.findall(testo) + NON_COMPILATO.findall(testo)
    return list(dict.fromkeys(nomi))
