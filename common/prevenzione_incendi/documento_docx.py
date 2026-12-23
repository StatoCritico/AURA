"""Documento di strategia antincendio in Word (.docx), dai blocchi di common/prevenzione_incendi/documento.py (23/12/2026).

Il file si scrive direttamente (zip di XML, solo libreria standard). La strada degli altri documenti di AURA (HTML o carta
intestata ODT, poi LibreOffice nel servizio documenti) non dà sommario, intestazione a tre colonne con «Pagina X di Y» e
righe di tabella che non si spezzano; una libreria per il .docx sarebbe una dipendenza nuova nell'immagine dell'API.

I numeri di pagina del sommario si leggono dal PDF dello stesso documento (`pagine_dei_titoli`), scritto dal servizio
documenti; senza, li calcola Word all'apertura, chiedendo conferma.
"""

from __future__ import annotations

import io
import re
import struct
import zipfile
from typing import Any
from xml.sax.saxutils import escape

MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
LARGHEZZA = 9638  # A4 meno due margini di 2 cm, in ventesimi di punto
CARATTERE = "Arial"
_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
       'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')  # fmt: skip
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
# grassetto; e ciò che resta da sistemare (segnaposto ignoti, parti da completare, valori mancanti), evidenziato
_PEZZI = re.compile(r"(\*\*.+?\*\*|\{\{.*?\}\}|\[\[.*?\]\]|\[da completare[^\]]*\]|……)", re.I)
_VIETATI = re.compile(r"[^\t\n\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_ALLINEA = {"sinistra": "left", "centro": "center", "destra": "right"}


def _t(testo: Any) -> str:
    return escape(_VIETATI.sub("", str(testo)))


def _run(testo: str, prop: str = "") -> str:
    """Testo con gli a capo; [prop]: proprietà del carattere già in XML."""
    parti = "<w:br/>".join(f'<w:t xml:space="preserve">{_t(r)}</w:t>' for r in testo.split("\n"))
    return f"<w:r>{f'<w:rPr>{prop}</w:rPr>' if prop else ''}{parti}</w:r>"


def _testo(testo: str, prop: str = "") -> str:
    uscita = []
    for p in _PEZZI.split(testo or ""):
        if not p:
            continue
        if p.startswith("**") and len(p) > 4:
            uscita.append(_run(p[2:-2], ("<w:b/>" if "<w:b/>" not in prop else "") + prop))
        elif _PEZZI.fullmatch(p):
            uscita.append(_run(p, prop + '<w:highlight w:val="yellow"/>'))
        else:
            uscita.append(_run(p, prop))
    return "".join(uscita)


def _par(contenuto: str, prop: str = "") -> str:
    return f"<w:p>{f'<w:pPr>{prop}</w:pPr>' if prop else ''}{contenuto}</w:p>"


def _campo(istruzione: str, valore: str = "1", prop: str = "") -> str:
    r = f"<w:rPr>{prop}</w:rPr>" if prop else ""
    return (f'<w:r>{r}<w:fldChar w:fldCharType="begin"/></w:r><w:r>{r}<w:instrText xml:space="preserve"> {istruzione} </w:instrText></w:r>'
            f'<w:r>{r}<w:fldChar w:fldCharType="separate"/></w:r><w:r>{r}<w:t>{valore}</w:t></w:r><w:r>{r}<w:fldChar w:fldCharType="end"/></w:r>')


# --------------------------------------------------------------------------- blocchi

def _bordi(nome: str) -> str:
    lati = "".join(f'<w:{x} w:val="single" w:sz="4" w:space="0" w:color="7F7F7F"/>' for x in ("top", "left", "bottom", "right", "insideH", "insideV"))
    return f"<w:{nome}>{lati}</w:{nome}>"


def _inizio_tabella(larghezze: list[int]) -> str:
    return (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(larghezze)}" w:type="dxa"/>{_bordi("tblBorders")}<w:tblLayout w:type="fixed"/>'
            '<w:tblCellMar><w:top w:w="40" w:type="dxa"/><w:left w:w="80" w:type="dxa"/><w:bottom w:w="40" w:type="dxa"/>'
            '<w:right w:w="80" w:type="dxa"/></w:tblCellMar></w:tblPr>'
            f'<w:tblGrid>{"".join(f"<w:gridCol w:w={chr(34)}{x}{chr(34)}/>" for x in larghezze)}</w:tblGrid>')  # fmt: skip


def _cella(contenuto: str, larghezza: int, *, unite: int = 1, sfondo: str | None = None) -> str:
    return (f'<w:tc><w:tcPr><w:tcW w:w="{larghezza}" w:type="dxa"/>' + (f'<w:gridSpan w:val="{unite}"/>' if unite > 1 else "")
            + (f'<w:shd w:val="clear" w:color="auto" w:fill="{sfondo}"/>' if sfondo else "")
            + f'<w:vAlign w:val="center"/></w:tcPr>{contenuto}</w:tc>')  # fmt: skip


def larghezze(pesi: list[int], totale: int = LARGHEZZA) -> list[int]:
    uscita = [totale * p // sum(pesi) for p in pesi]
    uscita[-1] += totale - sum(uscita)
    return uscita


def _tabella(b: dict[str, Any]) -> str:
    colonne = b["colonne"]
    lar = larghezze([c["peso"] for c in colonne])

    def par(testo: str, allinea: str, grassetto: bool = False, unita: bool = False) -> str:
        return _par(_testo(testo, "<w:b/>" if grassetto else ""),
                    '<w:pStyle w:val="Cella"/>' + ("<w:keepNext/>" if unita else "") + f'<w:jc w:val="{_ALLINEA[allinea]}"/>')  # fmt: skip

    righe = ['<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>' + "".join(
        _cella(par(c["titolo"], "centro", True, True), x, sfondo="D9D9D9") for c, x in zip(colonne, lar, strict=True)) + "</w:tr>"]
    for r in b["righe"]:
        if r["stile"] == "gruppo":
            celle = _cella(par(r["celle"][0], "centro", True, True), sum(lar), unite=len(colonne), sfondo="EFEFEF")
        else:
            totale = r["stile"] == "totale"
            celle = "".join(_cella(par(v or "", c["allinea"], totale), x, sfondo="EFEFEF" if totale else None)
                            for v, c, x in zip(r["celle"], colonne, lar, strict=True))  # fmt: skip
        righe.append(f"<w:tr><w:trPr><w:cantSplit/></w:trPr>{celle}</w:tr>")
    nota = "".join(_par(_testo(n), '<w:pStyle w:val="Nota"/>') for n in (b.get("nota") or "").split("\n") if n)
    return _inizio_tabella(lar) + "".join(righe) + "</w:tbl>" + nota + _par("", '<w:pStyle w:val="Stacco"/>')


def _blocco(b: dict[str, Any], segnalibro: int) -> str:
    match b["tipo"]:
        case "titolo":
            return _par(f'<w:bookmarkStart w:id="{segnalibro}" w:name="_Toc{segnalibro:06d}"/>{_testo(b["testo"])}<w:bookmarkEnd w:id="{segnalibro}"/>',
                        f'<w:pStyle w:val="Titolo{b["livello"]}"/>')  # fmt: skip
        case "paragrafo":
            unito = b.get("unito") or b["testo"].rstrip().endswith(":")  # con quello che segue: elenco o tabella
            return _par(_testo(b["testo"]), "<w:keepNext/>" if unito else "")
        case "elenco":
            return "".join(_par(_run(v["marca"]) + "<w:r><w:tab/></w:r>" + _testo(v["testo"]), '<w:pStyle w:val="Elenco"/>') for v in b["voci"])
        case "tabella":
            return _tabella(b)
        case "firma":
            data = _par(_testo(f"Data: {b['data']}"), "<w:keepNext/><w:spacing w:before=\"480\"/>") if b.get("data") else ""
            centro = '<w:keepNext/><w:spacing w:before="{}" w:after="60"/><w:ind w:left="4819"/><w:jc w:val="center"/>'
            return data + _par(_testo(b["ruolo"]), centro.format(480)) + _par(_testo(b["nome"]), centro.format(60).replace("<w:keepNext/>", ""))
    raise ValueError(f"Blocco sconosciuto: {b['tipo']}")


def _sommario(blocchi: list[dict[str, Any]], pagine: dict[int, int]) -> str:
    voci = [(i, b) for i, b in enumerate(blocchi, 1) if b["tipo"] == "titolo" and b["livello"] <= 3]
    if not voci:
        return ""
    apri = ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> TOC \\h \\z \\t '
            '&quot;Titolo 1;1;Titolo 2;2;Titolo 3;3&quot; </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>')  # fmt: skip
    righe = []
    for n, (i, b) in enumerate(voci):
        testo = b["testo"].replace("**", "")
        ancora = f"_Toc{i:06d}"
        righe.append(_par((apri if n == 0 else "") + f'<w:hyperlink w:anchor="{ancora}" w:history="1">{_run(testo)}<w:r><w:tab/></w:r>'
                          f'{_campo(f"PAGEREF {ancora} " + chr(92) + "h", str(pagine.get(i, "")))}</w:hyperlink>'
                          + ('<w:r><w:fldChar w:fldCharType="end"/></w:r>' if n == len(voci) - 1 else ""),
                          f'<w:pStyle w:val="Sommario{b["livello"]}"/>'))  # fmt: skip
    return "".join(righe)


# --------------------------------------------------------------------------- intestazione e stili

def dimensioni_immagine(contenuto: bytes) -> tuple[int, int] | None:
    """Larghezza e altezza in punti immagine di un PNG o JPEG."""
    if contenuto[:8] == b"\x89PNG\r\n\x1a\n" and len(contenuto) >= 24:
        return struct.unpack(">II", contenuto[16:24])
    if contenuto[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(contenuto) and contenuto[i] == 0xFF:
            marca, lunga = contenuto[i + 1], int.from_bytes(contenuto[i + 2:i + 4])
            if 0xC0 <= marca <= 0xCF and marca not in (0xC4, 0xC8, 0xCC):
                return int.from_bytes(contenuto[i + 7:i + 9]), int.from_bytes(contenuto[i + 5:i + 7])
            i += 2 + lunga
    return None


def _immagine(dim: tuple[int, int]) -> str:
    """Logo nell'intestazione: al più 4,6 × 1,3 cm."""
    scala = min(4.6 / dim[0], 1.3 / dim[1])
    cx, cy = (max(1, int(x * scala * 360000)) for x in dim)
    return (
        '<w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="1" name="Logo" descr="Logo dell\'ente"/>'
        '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr><pic:cNvPr id="1" name="Logo"/><pic:cNvPicPr/></pic:nvPicPr>'
        '<pic:blipFill><a:blip r:embed="rIdLogo"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
        "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )


def _intestazione(i: dict[str, Any], logo: tuple[int, int] | None) -> str:
    lar = [3000, 4438, 2200]

    def par(contenuto: str) -> str:
        return _par(contenuto, '<w:pStyle w:val="Cella"/><w:jc w:val="center"/>')

    ente, direzione = i.get("ente"), i.get("direzione")
    prima = (par(_immagine(logo)) if logo else par(_testo(ente, "<w:b/>")) if ente else "") + (par(_testo(direzione)) if direzione else "")
    piccolo = '<w:color w:val="595959"/>'
    terza = "".join(par(_testo(x, piccolo + e)) for x, e in (
        (f"Rev. {i['revisione']}" if i.get("revisione") else None, ""),
        (f"del {i['data_revisione']}" if i.get("data_revisione") else None, ""),
        (i.get("codice"), ""),
    ) if x)  # fmt: skip
    pagina = par(_testo("Pagina ", piccolo) + _campo("PAGE", prop=piccolo) + _testo(" di ", piccolo) + _campo("NUMPAGES", prop=piccolo))
    celle = _cella(prima or par(""), lar[0]) + _cella(par(_testo(i["titolo"], '<w:sz w:val="20"/>')), lar[1]) + _cella(terza + pagina, lar[2])
    return (f"{_XML}<w:hdr {_NS}>{_inizio_tabella(lar)}<w:tr><w:trPr><w:cantSplit/></w:trPr>{celle}</w:tr></w:tbl>"
            f'{_par("", chr(60) + "w:pStyle w:val=" + chr(34) + "Stacco" + chr(34) + "/>")}</w:hdr>')  # fmt: skip


def _stile(id_: str, nome: str, p: str = "", r: str = "", base: str = "Normale", predefinito: bool = False) -> str:
    return (f'<w:style w:type="paragraph"{" w:default=" + chr(34) + "1" + chr(34) if predefinito else ""} w:styleId="{id_}"><w:name w:val="{nome}"/>'
            + ("" if predefinito else f'<w:basedOn w:val="{base}"/>') + "<w:qFormat/>"
            + (f"<w:pPr>{p}</w:pPr>" if p else "") + (f"<w:rPr>{r}</w:rPr>" if r else "") + "</w:style>")  # fmt: skip


def _stili() -> str:
    def titolo(n: int, prima: int, r: str, allinea: str = "left") -> str:
        return _stile(f"Titolo{n}", f"heading {n}", f'<w:keepNext/><w:keepLines/><w:spacing w:before="{prima}" w:after="120" w:line="240" w:lineRule="auto"/>'
                      f'<w:jc w:val="{allinea}"/><w:outlineLvl w:val="{n - 1}"/>', r)  # fmt: skip

    def sommario(n: int) -> str:
        rientro = (n - 1) * 284
        return _stile(f"Sommario{n}", f"toc {n}", f'<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="{LARGHEZZA}"/></w:tabs>'
                      f'<w:spacing w:after="60" w:line="240" w:lineRule="auto"/><w:ind w:left="{rientro}" w:right="567"/><w:jc w:val="left"/>',
                      '<w:b/><w:sz w:val="20"/>' if n == 1 else '<w:sz w:val="20"/>')  # fmt: skip

    return (
        f'{_XML}<w:styles {_NS}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="{CARATTERE}" w:hAnsi="{CARATTERE}" w:cs="{CARATTERE}" w:eastAsia="{CARATTERE}"/>'
        '<w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="it-IT"/></w:rPr></w:rPrDefault></w:docDefaults>'
        + _stile("Normale", "Normal", '<w:spacing w:after="120" w:line="276" w:lineRule="auto"/><w:jc w:val="both"/>', predefinito=True)
        + _stile("Copertina", "Title", '<w:spacing w:before="240" w:after="240"/><w:jc w:val="center"/>', '<w:b/><w:caps/><w:sz w:val="32"/>')
        + titolo(1, 480, '<w:b/><w:caps/><w:sz w:val="28"/>', "center")
        + titolo(2, 360, "<w:b/><w:sz w:val=\"24\"/>") + titolo(3, 280, "<w:b/>") + titolo(4, 240, '<w:b/><w:color w:val="404040"/>')
        + sommario(1) + sommario(2) + sommario(3)
        + _stile("Elenco", "List Paragraph", '<w:tabs><w:tab w:val="left" w:pos="567"/></w:tabs><w:spacing w:after="60"/><w:ind w:left="567" w:hanging="283"/>')
        + _stile("Cella", "Cella", '<w:spacing w:after="0" w:line="240" w:lineRule="auto"/><w:jc w:val="left"/>', '<w:sz w:val="18"/><w:szCs w:val="18"/>')
        + _stile("Nota", "Nota", '<w:spacing w:before="60" w:after="0" w:line="240" w:lineRule="auto"/>', '<w:i/><w:sz w:val="18"/>')
        + _stile("Stacco", "Stacco", '<w:spacing w:after="0" w:line="200" w:lineRule="exact"/>', '<w:sz w:val="12"/>')
        + "</w:styles>"
    )


def pagine_dei_titoli(testi_pagine: list[str], blocchi: list[dict[str, Any]]) -> dict[int, int]:
    """Numero di blocco (da 1) → pagina dei titoli, dai testi delle pagine del PDF (la prima è il sommario). Vuoto se anche
    un solo titolo non si trova: meglio far calcolare i numeri a Word che scriverne di sbagliati."""

    def chiave(testo: str) -> str:
        return "".join(testo.replace("**", "").split()).casefold()

    pagine = [chiave(t) for t in testi_pagine]
    uscita: dict[int, int] = {}
    # il testo comincia dopo il sommario (righe di puntini); i titoli sono in ordine: si riparte da dove era il precedente
    n, da = next((k for k, t in enumerate(testi_pagine) if k > 0 and "....." not in t), len(pagine)), 0
    for i, b in enumerate(blocchi, 1):
        if b["tipo"] != "titolo":
            continue
        cerca = chiave(b["testo"])
        while n < len(pagine) and (dove := pagine[n].find(cerca, da)) < 0:
            n, da = n + 1, 0
        if n >= len(pagine):
            return {}
        uscita[i], da = n + 1, dove + len(cerca)
    return uscita


def scrivi(documento: dict[str, Any], logo: bytes | None = None, pagine: dict[int, int] | None = None) -> bytes:
    """Il .docx dell'istantanea {"intestazione", "blocchi"}; [logo]: PNG o JPEG dell'ente; [pagine]: per il sommario."""
    i, blocchi = documento["intestazione"], documento["blocchi"]
    dim = dimensioni_immagine(logo) if logo else None
    est = "png" if logo and logo[:4] == b"\x89PNG" else "jpeg"
    sommario = _sommario(blocchi, pagine or {})
    corpo = (_par(_testo(i["titolo"]), '<w:pStyle w:val="Copertina"/>')
             + _par(_testo(f"Anno {i['anno']}", '<w:b/><w:sz w:val="28"/>'), '<w:spacing w:after="480"/><w:jc w:val="center"/>')
             + sommario + (_par('<w:r><w:br w:type="page"/></w:r>', '<w:pStyle w:val="Stacco"/>') if sommario else "")
             + "".join(_blocco(b, n) for n, b in enumerate(blocchi, 1)))  # fmt: skip
    sezione = ('<w:sectPr><w:headerReference w:type="default" r:id="rIdTesta"/><w:pgSz w:w="11906" w:h="16838"/>'
               '<w:pgMar w:top="2268" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>')  # fmt: skip

    def relazioni(voci: list[tuple[str, str, str]]) -> str:
        return (f'{_XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + "".join(f'<Relationship Id="{a}" Type="{b}" Target="{c}"/>' for a, b, c in voci) + "</Relationships>")  # fmt: skip

    tipo = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    file = {
        "[Content_Types].xml": f'{_XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/><Default Extension="jpeg" ContentType="image/jpeg"/>'
        f'<Override PartName="/word/document.xml" ContentType="{tipo}.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="{tipo}.styles+xml"/>'
        f'<Override PartName="/word/settings.xml" ContentType="{tipo}.settings+xml"/><Override PartName="/word/header1.xml" ContentType="{tipo}.header+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>',
        "_rels/.rels": relazioni([("rId1", f"{_REL}/officeDocument", "word/document.xml"),
                                  ("rId2", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties", "docProps/core.xml")]),
        "docProps/core.xml": f'{_XML}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        f'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{_t(i["titolo"])} – {i["anno"]}</dc:title><dc:language>it-IT</dc:language></cp:coreProperties>',
        "word/document.xml": f"{_XML}<w:document {_NS}><w:body>{corpo}{sezione}</w:body></w:document>",
        "word/styles.xml": _stili(),
        "word/settings.xml": f'{_XML}<w:settings {_NS}>{"" if pagine else '<w:updateFields w:val="true"/>'}</w:settings>',
        "word/header1.xml": _intestazione(i, dim),
        "word/_rels/document.xml.rels": relazioni([("rIdStili", f"{_REL}/styles", "styles.xml"), ("rIdImpostazioni", f"{_REL}/settings", "settings.xml"),
                                                   ("rIdTesta", f"{_REL}/header", "header1.xml")]),
        "word/_rels/header1.xml.rels": relazioni([("rIdLogo", f"{_REL}/image", f"media/logo.{est}")] if dim else []),
    }  # fmt: skip
    uscita = io.BytesIO()
    with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, contenuto in file.items():
            z.writestr(nome, contenuto)
        if dim:
            z.writestr(f"word/media/logo.{est}", logo)
    return uscita.getvalue()
