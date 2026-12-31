"""Il documento di una relazione guidata in ODT, sulla carta intestata dell'ente: titoli, testo, tabelle, fonti; in giallo ciò che è da verificare.
Il DOCX lo fa il convertitore da questo ODT."""

from __future__ import annotations

import re
from typing import Any

from lxml import etree

from common import odt as O

NS = {**O.NS, "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0"}
GIALLO = O.DA_VERIFICARE
_STILI: dict[str, tuple[dict[str, str], dict[str, str]]] = {
    "RelTitolo": ({"fo:text-align": "center", "fo:margin-top": "0.4cm", "fo:margin-bottom": "0.2cm"}, {"fo:font-weight": "bold", "fo:font-size": "14pt"}),
    "RelSotto": ({"fo:text-align": "center", "fo:margin-bottom": "0.4cm"}, {"fo:font-style": "italic"}),
    "RelCapitolo": ({"fo:margin-top": "0.5cm", "fo:margin-bottom": "0.2cm", "fo:keep-with-next": "always"}, {"fo:font-weight": "bold", "fo:font-size": "12pt"}),
    "RelDidascalia": ({"fo:margin-top": "0.2cm", "fo:margin-bottom": "0.1cm", "fo:keep-with-next": "always"}, {"fo:font-weight": "bold", "fo:font-size": "9pt"}),
    "RelTesto": ({"fo:text-align": "justify", "fo:margin-bottom": "0.15cm"}, {}),
    "RelElenco": ({"fo:text-align": "justify", "fo:margin-bottom": "0.1cm", "fo:margin-left": "0.8cm", "fo:text-indent": "-0.35cm"}, {}),
    "RelCella": ({"fo:margin": "0.05cm"}, {"fo:font-size": "8.5pt"}),
    "RelCellaTitolo": ({"fo:margin": "0.05cm"}, {"fo:font-size": "8.5pt", "fo:font-weight": "bold"}),
    "RelNota": ({"fo:margin-bottom": "0.05cm"}, {"fo:font-size": "8pt"}),
}  # fmt: skip


def _q(nome: str) -> str:
    p, n = nome.split(":")
    return f"{{{NS[p]}}}{n}"


def _stili(radice: etree._Element) -> None:
    s = radice.find("office:automatic-styles", O.NS)
    if s is None:
        s = etree.Element(_q("office:automatic-styles"), nsmap={k: NS[k] for k in ("style", "fo", "table")})
        radice.find("office:body", O.NS).addprevious(s)
    for nome, (capoverso, testo) in _STILI.items():
        e = etree.SubElement(s, _q("style:style"), {_q("style:name"): nome, _q("style:family"): "paragraph", _q("style:parent-style-name"): "Standard"})
        etree.SubElement(e, _q("style:paragraph-properties"), {_q(k): v for k, v in capoverso.items()})
        if testo:
            etree.SubElement(e, _q("style:text-properties"), {_q(k): v for k, v in testo.items()})
    e = etree.SubElement(s, _q("style:style"), {_q("style:name"): "RelTabella", _q("style:family"): "table"})
    etree.SubElement(e, _q("style:table-properties"), {_q("fo:margin-bottom"): "0.3cm", _q("table:align"): "margins"})
    e = etree.SubElement(s, _q("style:style"), {_q("style:name"): "RelCasella", _q("style:family"): "table-cell"})
    etree.SubElement(e, _q("style:table-cell-properties"), {_q("fo:border"): "0.5pt solid #888888", _q("fo:padding"): "0.05cm"})
    O._stile_giallo(radice)


def _scrivi(p: etree._Element, testo: str, gialli: list[str]) -> None:
    """Il testo nel capoverso; ogni occorrenza dei [gialli], come parola intera, con lo sfondo giallo."""
    testo = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", testo).replace("\t", " ")
    schema = "|".join(rf"(?<![\w.,/]){re.escape(g)}(?![\w/]|[.,]\d)" for g in sorted(set(gialli), key=len, reverse=True) if g)
    ultimo, i = None, 0

    def metti(t: str) -> None:
        if ultimo is None:
            p.text = (p.text or "") + t
        else:
            ultimo.tail = (ultimo.tail or "") + t

    for m in re.finditer(schema, testo) if schema else ():
        metti(testo[i:m.start()])
        ultimo = etree.SubElement(p, _q("text:span"), {_q("text:style-name"): GIALLO})
        ultimo.text, i = m[0], m.end()
    metti(testo[i:])


def _capoverso(testo: str, stile: str, gialli: list[str] = (), tutto_giallo: bool = False) -> etree._Element:
    p = etree.Element(_q("text:p"), {_q("text:style-name"): stile})
    if tutto_giallo:
        s = etree.SubElement(p, _q("text:span"), {_q("text:style-name"): GIALLO})
        _scrivi(s, testo, [])
    else:
        _scrivi(p, testo, list(gialli))
    return p


def _tabella(t: dict[str, Any], n: int) -> list[etree._Element]:
    colonne = max(1, len(t["intestazioni"]))
    out = [_capoverso(t["titolo"], "RelDidascalia")] if t.get("titolo") else []
    e = etree.Element(_q("table:table"), {_q("table:name"): f"Tabella{n}", _q("table:style-name"): "RelTabella"}, nsmap={"table": NS["table"]})
    etree.SubElement(e, _q("table:table-column"), {_q("table:number-columns-repeated"): str(colonne)})
    testata = etree.SubElement(e, _q("table:table-header-rows"))
    for i, riga in enumerate([t["intestazioni"], *t["righe"]]):
        r = etree.SubElement(e if i else testata, _q("table:table-row"))
        for c in (list(riga) + [""] * colonne)[:colonne]:
            cella = etree.SubElement(r, _q("table:table-cell"), {_q("table:style-name"): "RelCasella", _q("office:value-type"): "string"})
            cella.append(_capoverso("" if c is None else str(c), "RelCella" if i else "RelCellaTitolo"))
    return [*out, e]


def blocchi(titolo: str, sottotitolo: str | None, sezioni: list[dict[str, Any]], mancanti: list[str], nota: str,
            ipotesi: list[dict[str, str]] = ()) -> list[etree._Element]:
    out = [_capoverso(titolo, "RelTitolo")]
    if sottotitolo:
        out.append(_capoverso(sottotitolo, "RelSotto"))
    fonti: list[str] = []
    n = 0
    altre = max((int(m[1]) for s in sezioni if (m := re.match(r"(\d+)[.)]", s["titolo"]))), default=0)  # chi non ha il numero prosegue da lì
    for s in sezioni:
        numerato = re.match(r"\d+[.)]|\d+\.\d|[a-z]\)", s["titolo"])  # «1.1 Premessa», «g) Limiti»: il tipo ha la sua numerazione
        altre += not numerato
        i = altre
        out.append(_capoverso(s["titolo"] if numerato else f"{i}. {s['titolo']}", "RelCapitolo"))
        gialli = [a["testo"] for a in s["avvisi"]]
        for riga in (x.strip() for x in s["testo"].split("\n")):
            if riga:
                giallo = riga.lstrip("- ").lower().startswith("da verificare")
                out.append(_capoverso(riga, "RelElenco" if riga.startswith("- ") else "RelTesto", gialli, giallo))
        for t in s["tabelle"]:
            if not t["righe"]:
                out.append(_capoverso(f"{t.get('titolo') or 'Tabella'}: nessuna riga.", "RelTesto"))
                continue
            n += 1
            out += _tabella(t, n)
        out += [_capoverso(f"Da verificare: {x}", "RelTesto", (), True) for x in s["da_verificare"] if x.strip().rstrip(".").lower() not in s["testo"].lower()]  # già scritto nel testo: una volta basta
        for f in s["fonti"]:
            fonti.append(f"{'Sezione ' + str(i) if not numerato else s['titolo']}: {f['etichetta']}" + (f", {f['documento']}" if f["documento"] and f["documento"] not in f["etichetta"] else "")
                         + (f", pagina {f['pagina']}" if f["pagina"] else ""))  # fmt: skip
    if ipotesi:
        out.append(_capoverso("Ipotesi usate al posto delle risposte", "RelCapitolo"))
        out += [_capoverso(f"- {x['domanda']} {x['valore']}", "RelElenco", (), True) for x in ipotesi]
    if mancanti:
        out.append(_capoverso("Dati mancanti e punti da verificare", "RelCapitolo"))
        out += [_capoverso(f"- {x}", "RelElenco", (), True) for x in mancanti]
    if fonti:
        out.append(_capoverso("Fonti", "RelCapitolo"))
        out += [_capoverso(x, "RelNota") for x in dict.fromkeys(fonti)]
    out.append(_capoverso(nota, "RelNota"))
    return out


def componi(carta: bytes, contenuto: list[etree._Element], fissi: dict[str, str] | None = None) -> bytes:
    """[contenuto] al posto dei segnaposto delle quattro parti nella carta intestata (in fondo, se non ci sono)."""
    carta = O.con_parti(carta)
    zf, radice = O._leggi_content(carta)
    cambiati = {"content.xml": radice}
    if fissi:
        O._compila_fissi(radice, fissi)
        if "styles.xml" in zf.namelist():
            cambiati["styles.xml"] = etree.fromstring(zf.read("styles.xml"))
            O._compila_fissi(cambiati["styles.xml"], fissi)
    _stili(radice)
    messo = False
    for p in O._paragrafi(radice):
        if not (set(O.SEGNAPOSTO.findall(O._testo_paragrafo(p))) & set(O.PARTI)):
            continue
        if not messo:
            for e in contenuto:
                p.addprevious(e)
            messo = True
        p.getparent().remove(p)
    if not messo:
        corpo = radice.find(".//office:text", O.NS)
        corpo.extend(contenuto)
    return O._riscrivi(zf, cambiati)
