"""Disciplinare tecnico: lettura dei testi da un Word e documento sulla carta intestata (31/12/2026). Anche la richiesta di spiegazioni di un'offerta.

Il documento si compone in ODT, come gli atti (common/odt.py), e l'API lo converte in .docx."""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape

from lxml import etree

from common.contabilita.disciplinare import Blocco, blocchi, norme_citate
from common.odt import PARTI, compila, con_parti, estrai_segnaposto

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MASSIMO_XML = 60 * 1024 * 1024
MAX_SEZIONI = 500
_CONTROLLO = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")


class WordNonValido(ValueError):
    """Messaggio per l'utente."""


@dataclass
class Sezione:
    titolo: str
    livello: int
    capitolo: str  # i titoli che la contengono
    testo: str = ""
    norme: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- lettura


def _xml(z: zipfile.ZipFile, nome: str, obbligatorio: bool = True):
    try:
        info = z.getinfo(nome)
    except KeyError as e:
        if obbligatorio:
            raise WordNonValido("Il file non è un documento Word (.docx): manca il testo") from e
        return None
    if info.file_size > MASSIMO_XML:
        raise WordNonValido("Il documento è troppo grande")
    try:
        return etree.fromstring(z.read(info), etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_comments=True))
    except etree.XMLSyntaxError as e:
        raise WordNonValido("Il documento Word è danneggiato") from e


def _val(e, percorso: str) -> str | None:
    x = e.find(percorso) if e is not None else None
    return x.get(_W + "val") if x is not None else None


def _livelli_stili(stili) -> dict[str, int]:
    """{id dello stile: livello del titolo da 1}. Il livello può venire dallo stile da cui deriva."""
    fuori: dict[str, int] = {}
    padri: dict[str, str] = {}
    for s in stili.iter(_W + "style") if stili is not None else []:
        id_, nome = s.get(_W + "styleId") or "", (_val(s, _W + "name") or "").lower()
        livello = _val(s, f"{_W}pPr/{_W}outlineLvl")
        m = re.match(r"(?:heading|titolo|intestazione) (\d)$", nome)
        if m:
            fuori[id_] = int(m[1])
        elif livello and livello.isdigit() and int(livello) < 9:
            fuori[id_] = int(livello) + 1
        if padre := _val(s, _W + "basedOn"):
            padri[id_] = padre
    for id_ in padri:
        p, visti = id_, set()
        while p in padri and p not in fuori and p not in visti:
            visti.add(p)
            p = padri[p]
        if p in fuori:
            fuori.setdefault(id_, fuori[p])
    return fuori


def _acceso(rpr, nome: str) -> bool:
    x = rpr.find(_W + nome) if rpr is not None else None
    return x is not None and (x.get(_W + "val") or "1") not in ("0", "false", "none")


def _testo_segnato(p) -> str:
    """Il capoverso con i segni di grassetto e corsivo; i pezzi uguali di fila si uniscono."""
    tratti: list[list[Any]] = []
    for r in p.iter(_W + "r"):
        if any(a.tag == _W + "del" for a in r.iterancestors()):  # testo cancellato con le revisioni
            continue
        testo = "".join((x.text or "") if x.tag == _W + "t" else " " for x in r.iter(_W + "t", _W + "tab", _W + "br"))
        if not testo:
            continue
        rpr = r.find(_W + "rPr")
        aspetto = (_acceso(rpr, "b"), _acceso(rpr, "i"))
        if tratti and (tratti[-1][1] == aspetto or not testo.strip()):
            tratti[-1][0] += testo
        else:
            tratti.append([testo, aspetto])
    fuori = ""
    for testo, (g, c) in tratti:
        t = testo.replace("*", "")
        segno = "*" * (2 * g + c)
        nudo = t.strip()
        fuori += t.replace(nudo, f"{segno}{nudo}{segno}", 1) if segno and nudo else t
    return " ".join(fuori.split())


def leggi_word(contenuto: bytes) -> list[Sezione]:
    """Una sezione per ogni titolo del documento, con il testo che lo segue. WordNonValido se non è un .docx o non ha titoli."""
    try:
        z = zipfile.ZipFile(io.BytesIO(contenuto))
    except zipfile.BadZipFile as e:
        raise WordNonValido("Il file non è un documento Word (.docx)") from e
    with z:
        corpo = _xml(z, "word/document.xml").find(_W + "body")
        livelli = _livelli_stili(_xml(z, "word/styles.xml", False))
        numeri = _elenchi_numerati(_xml(z, "word/numbering.xml", False))
    fuori: list[Sezione] = []
    aperti: dict[int, str] = {}
    righe: list[str] = []

    def chiudi() -> None:
        if fuori:
            fuori[-1].testo = re.sub(r"\n{3,}", "\n\n", "\n".join(righe)).strip()
            fuori[-1].norme = norme_citate(fuori[-1].testo.replace("*", ""))
        righe.clear()

    for e in corpo if corpo is not None else []:
        if e.tag == _W + "tbl":
            for tr in e.iter(_W + "tr"):
                celle = [" ".join(filter(None, (_testo_segnato(p).replace("*", "") for p in c.iter(_W + "p")))) for c in tr.findall(_W + "tc")]
                if any(celle):
                    righe.append("- " + " – ".join(x for x in celle if x))
            righe.append("")
            continue
        for p in [e] if e.tag == _W + "p" else e.iter(_W + "p"):
            ppr = p.find(_W + "pPr")
            stile = _val(ppr, _W + "pStyle") or ""
            diretto = _val(ppr, _W + "outlineLvl")
            livello = int(diretto) + 1 if diretto and diretto.isdigit() and int(diretto) < 9 else livelli.get(stile)
            testo = _testo_segnato(p)
            if not testo:
                righe.append("")
                continue
            if livello:
                chiudi()
                titolo = testo.replace("*", "")[:255]
                aperti = {k: v for k, v in aperti.items() if k < livello}
                fuori.append(Sezione(titolo, livello, " – ".join(aperti[k] for k in sorted(aperti))[:255]))
                aperti[livello] = titolo
                if len(fuori) > MAX_SEZIONI:
                    raise WordNonValido(f"Il documento ha più di {MAX_SEZIONI} titoli: dividilo")
                continue
            num = ppr.find(_W + "numPr") if ppr is not None else None
            if num is not None and _val(num, _W + "numId") not in (None, "0"):
                righe.append(("1. " if (_val(num, _W + "numId"), _val(num, _W + "ilvl") or "0") in numeri else "- ") + testo)
            else:
                righe += [testo, ""]
    chiudi()
    if not fuori:
        raise WordNonValido("Nel documento non ci sono titoli: usa gli stili «Titolo 1», «Titolo 2»… per i titoli dei paragrafi e ricaricalo")
    return fuori


def _elenchi_numerati(numerazione) -> set[tuple[str, str]]:
    """(numId, livello) degli elenchi con i numeri; gli altri hanno il punto."""
    if numerazione is None:
        return set()
    astratti = {a.get(_W + "abstractNumId"): {lv.get(_W + "ilvl"): _val(lv, _W + "numFmt") for lv in a.findall(_W + "lvl")} for a in numerazione.findall(_W + "abstractNum")}
    return {(n.get(_W + "numId"), lv) for n in numerazione.findall(_W + "num") for lv, f in astratti.get(_val(n, _W + "abstractNumId"), {}).items() if f not in ("bullet", "none", None)}


# --------------------------------------------------------------------------- documento

_SEGNO = "AURA-DISCIPLINARE-QUI"
_NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
       'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"')  # fmt: skip
_CAPOVERSI = {  # nome: (proprietà del capoverso, del testo)
    "AuraDTitolo": ('fo:text-align="center" fo:margin-top="0.4cm" fo:margin-bottom="0.5cm"', 'fo:font-weight="bold" fo:font-size="15pt"'),
    "AuraDCap": ('fo:margin-top="0.7cm" fo:margin-bottom="0.2cm" fo:keep-with-next="always"', 'fo:font-weight="bold" fo:font-size="13pt"'),
    "AuraDPar": ('fo:margin-top="0.45cm" fo:margin-bottom="0.15cm" fo:keep-with-next="always"', 'fo:font-weight="bold"'),
    "AuraDSub": ('fo:margin-top="0.25cm" fo:margin-bottom="0.1cm" fo:keep-with-next="always"', 'fo:font-weight="bold" fo:font-style="italic"'),
    "AuraDTesto": ('fo:text-align="justify" fo:margin-top="0.12cm" fo:margin-bottom="0.18cm"', ""),
    "AuraDPunto": ('fo:text-align="justify" fo:margin-left="0.8cm" fo:text-indent="-0.45cm" fo:margin-bottom="0.08cm"', ""),
    "AuraDNota": ('fo:margin-bottom="0.4cm"', 'fo:font-weight="bold" fo:color="#b00020" fo:font-size="9pt"'),
    "AuraDDestra": ('fo:margin-left="9cm"', ""),
    "AuraDOggetto": ('fo:margin-top="0.7cm" fo:margin-bottom="0.4cm"', 'fo:font-weight="bold"'),
    "AuraDFirma": ('fo:text-align="center" fo:margin-left="9cm" fo:margin-top="0.4cm"', ""),
    "AuraDVoci": ('fo:margin-bottom="0.18cm" fo:keep-with-next="always"', 'fo:font-size="8.5pt" fo:font-style="italic"'),
}


def _stili() -> str:
    fuori = [f'<style:style style:name="{n}" style:family="paragraph" style:parent-style-name="Standard"><style:paragraph-properties {p}/><style:text-properties {t}/></style:style>'
             for n, (p, t) in _CAPOVERSI.items()]  # fmt: skip
    fuori += [f'<style:style style:name="{n}" style:family="text"><style:text-properties {t}/></style:style>' for n, t in (
        ("AuraDG", 'fo:font-weight="bold"'), ("AuraDC", 'fo:font-style="italic"'), ("AuraDGC", 'fo:font-weight="bold" fo:font-style="italic"'))]  # fmt: skip
    return "".join(fuori)


def _e(t: str) -> str:
    return escape(_CONTROLLO.sub(" ", t))


def _pezzi(b: Blocco) -> str:
    nomi = {(True, False): "AuraDG", (False, True): "AuraDC", (True, True): "AuraDGC"}
    return "".join(f'<text:span text:style-name="{nomi[(g, c)]}">{_e(t)}</text:span>' if g or c else _e(t) for t, g, c in b.pezzi)


def _p(stile: str, xml: str) -> str:
    return f'<text:p text:style-name="{stile}">{xml}</text:p>'


def _h(stile: str, livello: int, testo: str) -> str:
    return f'<text:h text:style-name="{stile}" text:outline-level="{livello}">{_e(testo)}</text:h>'


def _corpo(testo: str) -> str:
    fuori, n = [], 0
    for b in blocchi(testo):
        n = n + 1 if b.tipo == "numero" else 0
        if b.tipo == "sottotitolo":
            fuori.append(_p("AuraDSub", _pezzi(b)))
        elif b.tipo in ("punto", "numero"):
            fuori.append(_p("AuraDPunto", ("• " if b.tipo == "punto" else f"{n}. ") + _pezzi(b)))
        else:
            fuori.append(_p("AuraDTesto", _pezzi(b)))
    return "".join(fuori)


def componi(carta: bytes, titolo: str, dati: list[tuple[str, str]], capitoli: list[dict[str, Any]], norme: list[dict[str, Any]], fissi: dict[str, str] | None = None) -> bytes:
    """Il documento in ODT sulla carta intestata. [capitoli]: [{"titolo", "paragrafi": [{"titolo", "testo", "voci": [codici]}]}]; [norme]: da
    disciplinare.stato_norme."""
    xml = [_h("AuraDTitolo", 1, titolo), *(_p("AuraDTesto", f'<text:span text:style-name="AuraDG">{_e(k)}: </text:span>{_e(v)}') for k, v in dati)]
    n = 0
    for c in capitoli:
        xml.append(_h("AuraDCap", 1, c["titolo"]))
        for p in c["paragrafi"]:
            n += 1
            xml.append(_h("AuraDPar", 2, f"{n}. {p['titolo']}"))
            if p.get("voci"):
                xml.append(_p("AuraDVoci", _e("Voci del computo: " + ", ".join(p["voci"]))))
            xml.append(_corpo(p["testo"]))
    if norme:
        xml.append(_h("AuraDCap", 1, "Norme citate"))
        for x in norme:
            coda = f' <text:span text:style-name="AuraDG">({_e(x["messaggio"])})</text:span>' if x["stato"] == "non_in_vigore" else ""
            xml.append(_p("AuraDPunto", "• " + _e(x["norma"]) + coda))
    return _su_carta(carta, xml, fissi)


def lettera(carta: bytes, righe: list[tuple[str, str]], fissi: dict[str, str] | None = None) -> bytes:
    """Una lettera in ODT sulla carta intestata. [righe]: (stile, testo) con stile testo, nota, destra, oggetto, dato, numero, firma."""
    stili = {"testo": "AuraDTesto", "nota": "AuraDNota", "destra": "AuraDDestra", "oggetto": "AuraDOggetto", "dato": "AuraDTesto", "numero": "AuraDPunto", "firma": "AuraDFirma"}
    xml, n = [], 0
    for stile, testo in righe:
        n = n + 1 if stile == "numero" else 0
        xml.append(_p(stili[stile], _e(f"{n}. {testo}" if n else testo)))
    return _su_carta(carta, xml, fissi)


def _su_carta(carta: bytes, xml: list[str], fissi: dict[str, str] | None) -> bytes:
    if not set(estrai_segnaposto(carta)) & set(PARTI):
        carta = con_parti(carta)
    parti = dict.fromkeys(PARTI, "")
    presenti = [p for p in PARTI if p in estrai_segnaposto(carta)]
    parti["dispositivo" if "dispositivo" in presenti else presenti[0]] = _SEGNO
    return _inserisci(compila(carta, parti, impagina=True, fissi=fissi), "".join(xml))


def _inserisci(odt: bytes, xml: str) -> bytes:
    """Mette i capoversi al posto di quello con il segno e aggiunge i loro stili."""
    ingresso, uscita = zipfile.ZipFile(io.BytesIO(odt)), io.BytesIO()
    radice = etree.fromstring(ingresso.read("content.xml"))
    ns = {"office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0", "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0"}
    posto = next(p for p in radice.iterfind(".//text:p", ns) if _SEGNO in "".join(p.itertext()))
    for nuovo in etree.fromstring(f"<r {_NS}>{xml}</r>".encode()):
        posto.addprevious(nuovo)
    posto.getparent().remove(posto)
    stili = radice.find("office:automatic-styles", ns)
    if stili is None:
        stili = etree.Element(f"{{{ns['office']}}}automatic-styles")
        radice.find("office:body", ns).addprevious(stili)
    stili.extend(etree.fromstring(f"<r {_NS}>{_stili()}</r>".encode()))
    with zipfile.ZipFile(uscita, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), ingresso.read("mimetype"), compress_type=zipfile.ZIP_STORED)
        for info in ingresso.infolist():
            if info.filename != "mimetype":
                z.writestr(info, etree.tostring(radice, xml_declaration=True, encoding="UTF-8") if info.filename == "content.xml" else ingresso.read(info.filename), compress_type=zipfile.ZIP_DEFLATED)
    return uscita.getvalue()
