"""Ontologia dell'ente in Turtle (OWL, RDFS, SKOS) e in IDS 1.0 (Information Delivery Specification).

**Turtle**: le classi sono `owl:Class`, le proprietà `owl:DatatypeProperty` con `rdfs:domain`, le relazioni
`owl:ObjectProperty` fra le classi (punning di OWL 2: la classe vale anche come individuo). La classe IFC4X3
corrispondente è uno `skos:closeMatch` verso l'URI di bSDD. Ciò che non ha un termine standard (classe IFC, tipo
predefinito, categoria degli asset, colore, Pset, obbligatorietà, unità, valori) sta nel vocabolario `aura:`.
[da_turtle] rilegge ciò che scrive [a_turtle] con un lettore minimo di Turtle: non è un importatore di ontologie qualsiasi.

**IDS 1.0** (https://standards.buildingsmart.org/IDS/1.0/ids.xsd): una specifica per classe con una classe IFC; le
proprietà obbligatorie sono requisiti `required`, quelle facoltative con valori ammessi `optional`. IDS non considera la
gerarchia di IFC (si elencano tutte le classi concrete) e vuole le misure in unità SI: si convertono se l'unità è
conosciuta, altrimenti il valore si lascia fuori e si avvisa.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from typing import Any

from lxml import etree

from common.bim import classi as K
from common.bim.ontologia import (TIPI, Classe, ErroreOntologia, Ontologia, Proprieta, Relazione, famiglia, nome_relazione,
                                  valida)

AURA = "urn:aura:bim:vocabolario:"
BASE = "urn:aura:bim:ontologia:"
PREFISSI = {
    "ente": BASE, "aura": AURA, "owl": "http://www.w3.org/2002/07/owl#", "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#", "skos": "http://www.w3.org/2004/02/skos/core#",
    "xsd": "http://www.w3.org/2001/XMLSchema#", "dcterms": "http://purl.org/dc/terms/",
}  # fmt: skip
XSD = {"testo": "string", "numero": "decimal", "intero": "integer", "booleano": "boolean", "data": "date"}
RDF_TYPE = PREFISSI["rdf"] + "type"

# --------------------------------------------------------------------------- Turtle: scrittura

_LOCALE = re.compile(r"^[A-Za-z_](?:[A-Za-z0-9_-]*)$")


def _iri(prefisso: str, locale: str) -> str:
    """Nome abbreviato se semplice, altrimenti l'IRI intero con i caratteri speciali in %XX."""
    if _LOCALE.match(locale):
        return f"{prefisso}:{locale}"
    from urllib.parse import quote

    return f"<{PREFISSI[prefisso]}{quote(locale, safe='-._~')}>"


def _stringa(v: str) -> str:
    v = v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    return '"' + re.sub(r"[\x00-\x1f\x7f]", lambda m: f"\\u{ord(m.group()):04X}", v) + '"'


def _letterale(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    return f'"{v!r}"^^xsd:double' if isinstance(v, float) else _stringa(str(v))


def a_turtle(o: Ontologia, titolo: str = "Ontologia BIM dell'ente") -> str:
    righe = [f"@prefix {p}: <{u}> ." for p, u in PREFISSI.items()] + ["", f"<{BASE.rstrip(':')}>"]

    def blocco(coppie: list[tuple[str, str | None]]) -> None:
        piene = [f"    {p} {v}" for p, v in coppie if v is not None]
        righe.append(" ;\n".join(piene) + " .\n")

    t = lambda v: _stringa(v) if v else None  # noqa: E731
    blocco([("a", "owl:Ontology"), ("dcterms:title", _stringa(titolo) + "@it"), ("dcterms:created", f'"{date.today().isoformat()}"^^xsd:date')])
    righe.append("# Relazioni")
    for tipo in sorted({r.tipo for r in o.relazioni}):
        righe.append(_iri("aura", f"rel_{tipo}"))
        blocco([("a", "owl:ObjectProperty"), ("rdfs:label", _stringa(nome_relazione(tipo)) + "@it")])
    legami: dict[str, dict[str, list[str]]] = {}
    for r in sorted(o.relazioni, key=lambda r: (r.da, r.tipo, r.a)):
        legami.setdefault(r.da, {}).setdefault(r.tipo, []).append(_iri("ente", r.a))
    righe.append("# Classi e proprietà")
    for codice, c in sorted(o.classi.items()):
        in_ifc43 = c.classe_ifc and c.classe_ifc in K.schema_ifc("IFC4X3")["classi"]
        righe.append(_iri("ente", codice))
        blocco([
            ("a", "owl:Class"), ("skos:notation", _stringa(codice)), ("rdfs:label", _stringa(c.nome) + "@it"),
            ("skos:definition", _stringa(c.descrizione) + "@it" if c.descrizione else None),
            ("rdfs:subClassOf", _iri("ente", c.padre) if c.padre else None),
            ("skos:closeMatch", f"<{K.URI_IFC43}/class/{c.classe_ifc}>" if in_ifc43 else None),
            ("aura:classeIfc", t(c.classe_ifc)), ("aura:tipoPredefinito", t(c.tipo_predefinito)),
            ("aura:codiceCategoria", t(c.codice_categoria)), ("aura:colore", t(c.colore)),
            *[(_iri("aura", f"rel_{tipo}"), " , ".join(a)) for tipo, a in legami.get(codice, {}).items()],
        ])  # fmt: skip
        for p in sorted(c.proprieta, key=lambda p: p.chiave):
            v = p.valori or {}
            righe.append(_iri("ente", f"{codice}/{p.pset}/{p.nome}"))
            blocco([
                ("a", "owl:DatatypeProperty"), ("rdfs:label", _stringa(p.nome)), ("rdfs:domain", _iri("ente", codice)),
                ("rdfs:range", f"xsd:{XSD[famiglia(p.tipo)]}"), ("aura:pset", _stringa(p.pset)), ("aura:tipo", _stringa(p.tipo)),
                ("aura:unita", t(p.unita)), ("aura:obbligatoria", _letterale(p.obbligatoria)),
                ("aura:valoriAmmessi", f"( {' '.join(map(_letterale, v['ammessi']))} )" if v.get("ammessi") else None),
                ("aura:minimo", _letterale(v["minimo"]) if "minimo" in v else None),
                ("aura:massimo", _letterale(v["massimo"]) if "massimo" in v else None), ("aura:modello", t(v.get("modello"))),
                ("rdfs:seeAlso", f"<{p.uri}>" if p.uri else None),
            ])  # fmt: skip
    return "\n".join(righe)


# --------------------------------------------------------------------------- Turtle: lettura

_TOKEN = re.compile(r"""
    (?P<spazio>\s+|\#[^\n]*)
  | <(?P<iri>[^<>"{}|^`\\\x00-\x20]*)>
  | (?P<stringa>"(?:[^"\\\n\r]|\\.)*")
  | (?P<lingua>@[A-Za-z]+(?:-[A-Za-z0-9]+)*)
  | (?P<tipo>\^\^)
  | (?P<numero>[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)
  | (?P<nome>[A-Za-z][A-Za-z0-9_-]*:(?:[A-Za-z_][A-Za-z0-9_-]*)?|a\b|true\b|false\b)
  | (?P<segno>[.;,()])
""", re.X)
_FUGHE = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\", "b": "\b", "f": "\f", "'": "'"}
MAX_TOKEN = 2_000_000


class _Iri(str):
    pass


def _senza_fughe(s: str) -> str:
    def cambia(m: re.Match) -> str:
        c = m.group(1)
        if c[0] in "uU":
            return chr(int(c[1:], 16))
        if c not in _FUGHE:
            raise ErroreOntologia(f"Turtle: sequenza \\{c} non prevista")
        return _FUGHE[c]

    try:
        return re.sub(r"\\(u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8}|.)", cambia, s)
    except (ValueError, OverflowError) as e:
        raise ErroreOntologia("Turtle: carattere non valido") from e


def leggi_turtle(testo: str) -> list[tuple[str, str, Any]]:
    """Triple (soggetto, predicato, oggetto) del sottoinsieme di Turtle che scrive [a_turtle]. Gli oggetti IRI sono [_Iri],
    i letterali str, int, float o bool, le raccolte liste."""
    gettoni: list[tuple[str, str]] = []
    i = 0
    while i < len(testo):
        m = _TOKEN.match(testo, i)
        if m is None:
            riga = testo.count("\n", 0, i) + 1
            raise ErroreOntologia(f"Turtle non previsto alla riga {riga}: si importano solo i file esportati da AURA")
        i = m.end()
        if m.lastgroup != "spazio":
            gettoni.append((m.lastgroup, m.group(m.lastgroup)))
            if len(gettoni) > MAX_TOKEN:
                raise ErroreOntologia("File Turtle troppo grande")
    prefissi: dict[str, str] = {}
    triple: list[tuple[str, str, Any]] = []
    n = 0

    def prossimo() -> tuple[str, str]:
        nonlocal n
        if n >= len(gettoni):
            raise ErroreOntologia("Turtle interrotto prima della fine")
        n += 1
        return gettoni[n - 1]

    def attendi(segno: str) -> None:
        if (g := prossimo()) != ("segno", segno):
            raise ErroreOntologia(f"Turtle: atteso «{segno}», trovato «{g[1][:40]}»")

    def iri(g: tuple[str, str]) -> _Iri:
        if g[0] == "iri":
            return _Iri(g[1])
        if g[0] == "nome" and ":" in g[1]:
            p, _, locale = g[1].partition(":")
            if p in prefissi:
                return _Iri(prefissi[p] + locale)
        raise ErroreOntologia(f"Turtle: atteso un nome, trovato «{g[1][:40]}»")

    def oggetto(g: tuple[str, str]) -> Any:
        nonlocal n
        if g == ("segno", "("):
            r = []
            while (g := prossimo()) != ("segno", ")"):
                r.append(oggetto(g))
            return r
        if g[0] == "numero":
            return int(g[1]) if re.fullmatch(r"[+-]?\d+", g[1]) else float(g[1])
        if g[0] == "nome" and g[1] in ("true", "false"):
            return g[1] == "true"
        if g[0] == "stringa":
            v: Any = _senza_fughe(g[1][1:-1])
            if n < len(gettoni) and gettoni[n][0] == "lingua":
                n += 1
            elif n < len(gettoni) and gettoni[n][0] == "tipo":
                n += 1
                if iri(prossimo()) == PREFISSI["xsd"] + "double":
                    try:
                        v = float(v)
                    except ValueError as e:
                        raise ErroreOntologia(f"Turtle: numero non valido «{v[:40]}»") from e
            return v
        return iri(g)

    while n < len(gettoni):
        g = prossimo()
        if g == ("lingua", "@prefix"):
            nome, uri = prossimo(), prossimo()
            if nome[0] != "nome" or not nome[1].endswith(":") or uri[0] != "iri":
                raise ErroreOntologia("Turtle: prefisso non valido")
            prefissi[nome[1][:-1]] = uri[1]
            attendi(".")
            continue
        soggetto = iri(g)
        while True:
            g = prossimo()
            predicato = _Iri(RDF_TYPE) if g == ("nome", "a") else iri(g)
            while True:
                triple.append((soggetto, predicato, oggetto(prossimo())))
                g = prossimo()
                if g != ("segno", ","):
                    break
            if g == ("segno", "."):
                break
            if g != ("segno", ";"):
                raise ErroreOntologia(f"Turtle: atteso «;» o «.», trovato «{g[1][:40]}»")
    return triple


def da_turtle(testo: str) -> Ontologia:
    P = PREFISSI
    nodi: dict[str, dict[str, list[Any]]] = {}
    for s, p, v in leggi_turtle(testo):
        nodi.setdefault(s, {}).setdefault(p, []).append(v)

    def uno(n: dict[str, list[Any]], iri: str) -> Any:
        return (n.get(iri) or [None])[0]

    def testo_di(n: dict[str, list[Any]], iri: str) -> str | None:
        v = uno(n, iri)
        return None if v is None else str(v)

    classi = {s: n for s, n in nodi.items() if P["owl"] + "Class" in n.get(RDF_TYPE, ())}
    if not classi:
        raise ErroreOntologia("Il file Turtle non ha classi (owl:Class)")
    codici: dict[str, str] = {}
    for s, n in classi.items():
        if (codice := testo_di(n, P["skos"] + "notation")) is None:
            raise ErroreOntologia("Classe senza skos:notation: si importano solo i file Turtle esportati da AURA")
        if codice in codici.values():
            raise ErroreOntologia(f"Classe {codice[:60]} ripetuta")
        codici[s] = codice

    def codice_di(v: Any) -> str:
        if v not in codici:
            raise ErroreOntologia(f"Riferimento a una classe che non c'è: {str(v)[:100]}")
        return codici[v]

    o = Ontologia()
    for s, n in classi.items():
        padre = uno(n, P["rdfs"] + "subClassOf")
        o.classi[codici[s]] = Classe(
            codici[s], testo_di(n, P["rdfs"] + "label") or "", testo_di(n, P["skos"] + "definition"), codice_di(padre) if padre else None,
            testo_di(n, AURA + "classeIfc"), testo_di(n, AURA + "tipoPredefinito"), testo_di(n, AURA + "codiceCategoria"),
            testo_di(n, AURA + "colore"))  # fmt: skip
        for p, valori in n.items():
            if p.startswith(AURA + "rel_"):
                o.relazioni += [Relazione(codici[s], p.removeprefix(AURA + "rel_"), codice_di(v)) for v in valori]
    for s, n in nodi.items():
        if P["owl"] + "DatatypeProperty" not in n.get(RDF_TYPE, ()):
            continue
        v = {k: uno(n, AURA + iri) for k, iri in (("ammessi", "valoriAmmessi"), ("minimo", "minimo"), ("massimo", "massimo"), ("modello", "modello"))}
        o.classi[codice_di(uno(n, P["rdfs"] + "domain"))].proprieta.append(Proprieta(
            testo_di(n, AURA + "pset") or "", testo_di(n, P["rdfs"] + "label") or "", testo_di(n, AURA + "tipo") or "testo",
            testo_di(n, AURA + "unita"), uno(n, AURA + "obbligatoria") is True, {k: x for k, x in v.items() if x is not None} or None,
            testo_di(n, P["rdfs"] + "seeAlso")))  # fmt: skip
    valida(o)
    return o


# --------------------------------------------------------------------------- IDS 1.0

NS_IDS = "http://standards.buildingsmart.org/IDS"
NS_XS = "http://www.w3.org/2001/XMLSchema"
NS_XSI = "http://www.w3.org/2001/XMLSchema-instance"
VERSIONI_IDS = (("IFC4", "IFC4"), ("IFC4X3", "IFC4X3_ADD2"))

# unità → (fattore, scarto) verso l'unità SI che IDS usa per la misura
_LUNGHEZZA = {"m": 1, "km": 1e3, "dm": 0.1, "cm": 0.01, "mm": 0.001}
_UNITA: dict[str, dict[str, tuple[float, float] | float]] = {
    "Length": _LUNGHEZZA,
    "Area": {"m2": 1, "cm2": 1e-4, "mm2": 1e-6},
    "Volume": {"m3": 1, "dm3": 1e-3, "l": 1e-3, "cm3": 1e-6},
    "Mass": {"kg": 1, "g": 1e-3, "t": 1e3},
    "Power": {"W": 1, "kW": 1e3, "MW": 1e6},
    "Energy": {"J": 1, "kJ": 1e3, "MJ": 1e6, "kWh": 3.6e6},
    "Pressure": {"Pa": 1, "kPa": 1e3, "MPa": 1e6, "bar": 1e5, "mbar": 100},
    "ElectricVoltage": {"V": 1, "kV": 1e3},
    "ElectricCurrent": {"A": 1, "mA": 1e-3},
    "Frequency": {"Hz": 1, "kHz": 1e3},
    "ThermodynamicTemperature": {"K": 1, "°C": (1, 273.15)},
    "VolumetricFlowRate": {"m3/s": 1, "l/s": 1e-3, "m3/h": 1 / 3600, "l/h": 1e-3 / 3600},
    "ThermalTransmittance": {"W/m2K": 1, "W/(m2K)": 1},
    "Illuminance": {"lx": 1, "lux": 1},
    "LuminousFlux": {"lm": 1},
    "Ratio": {"%": 0.01, "": 1},
}  # fmt: skip


def in_si(v: float, unita: str | None, tipo: str) -> float | None:
    """Il valore nell'unità SI della misura IFC [tipo]; None se l'unità non è conosciuta. Senza unità vale già come SI."""
    if not unita:
        return v
    misura = tipo.removeprefix("Ifc").removesuffix("Measure")
    misura = re.sub(r"^(Positive|NonNegative|Normalised)(?=Length|Ratio)", "", misura)
    pulita = unita.replace("²", "2").replace("³", "3").replace("·", "").replace("*", "").replace(" ", "")
    fattore = _UNITA.get(misura, {}).get(pulita)
    if fattore is None:
        return None
    a, b = fattore if isinstance(fattore, tuple) else (fattore, 0.0)
    return float(f"{v * a + b:.12g}")


def _q(nome: str) -> str:
    return f"{{{NS_IDS}}}{nome}"


def _testo_xml(v: Any) -> str:
    """Testo senza i caratteri che XML 1.0 non ammette."""
    return re.sub(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", str(v))


def _valore(padre: etree._Element, nome: str, valori: list[Any] | None = None, *, base: str = "string",
            vincoli: list[tuple[str, Any]] | None = None) -> None:  # fmt: skip
    e = etree.SubElement(padre, _q(nome))
    if vincoli is None and valori is not None and len(valori) == 1:
        etree.SubElement(e, _q("simpleValue")).text = _testo_xml(valori[0])
        return
    r = etree.SubElement(e, f"{{{NS_XS}}}restriction", base=f"xs:{base}")
    for faccetta, v in vincoli if vincoli is not None else [("enumeration", v) for v in valori or []]:
        etree.SubElement(r, f"{{{NS_XS}}}{faccetta}", value=_testo_xml(v))


def _requisito(req: etree._Element, p: Proprieta, chi: str, avvisi: list[str]) -> None:
    f, misura = famiglia(p.tipo), p.tipo not in TIPI
    dt = p.tipo.upper() if misura else {"booleano": "IFCBOOLEAN", "data": "IFCDATE"}.get(p.tipo)
    v, dove = p.valori or {}, f"{chi}, {p.pset}.{p.nome}"
    vincoli: list[tuple[str, Any]] | None = None
    ammessi: list[Any] | None = None

    def numero(x: Any) -> Any:
        if f not in ("numero", "intero") or not isinstance(x, (int, float)):
            return x
        if not misura:
            return x
        return in_si(float(x), p.unita, p.tipo) if p.unita else x

    if v.get("ammessi"):
        ammessi = [{True: "true", False: "false"}[x] if isinstance(x, bool) else str(x).lower() if f == "booleano" else numero(x) for x in v["ammessi"]]
        if "minimo" in v or "massimo" in v or "modello" in v:
            avvisi.append(f"{dove}: in IDS vanno solo i valori ammessi, non minimo, massimo o modello")
    elif "minimo" in v or "massimo" in v:
        vincoli = [(k, numero(v[c])) for k, c in (("minInclusive", "minimo"), ("maxInclusive", "massimo")) if c in v]
        if "modello" in v:
            avvisi.append(f"{dove}: in IDS vanno minimo e massimo, non il modello")
    elif "modello" in v:
        vincoli = [("pattern", v["modello"])]
    if any(x is None for x in (ammessi or [x for _, x in vincoli or []])):
        avvisi.append(f"{dove}: unità «{p.unita}» non convertibile in unità SI per {p.tipo}: in IDS si chiede solo la presenza")
        ammessi = vincoli = None
    elif not misura and p.unita and f in ("numero", "intero") and (ammessi or vincoli):
        avvisi.append(f"{dove}: il tipo «{p.tipo}» non è una misura IFC, i valori vanno in IDS come sono scritti ({p.unita})")
    attributi = {"cardinality": "required" if p.obbligatoria else "optional"}
    if dt:
        attributi["dataType"] = dt
    if p.uri:
        attributi["uri"] = p.uri
    if p.unita:
        attributi["instructions"] = _testo_xml(f"Unità di misura: {p.unita}")
    e = etree.SubElement(req, _q("property"), attributi)
    _valore(e, "propertySet", [p.pset])
    _valore(e, "baseName", [p.nome])
    base = {"numero": "double", "intero": "integer", "booleano": "boolean", "data": "date"}.get(f, "string")
    if ammessi:
        _valore(e, "value", ammessi, base=base)
    elif vincoli:
        _valore(e, "value", base="string" if vincoli[0][0] == "pattern" else base, vincoli=vincoli)


def _fuga_xsd(s: str) -> str:
    """Le sole sequenze che le espressioni regolari di XSD ammettono (re.escape ne usa altre)."""
    return re.sub(r"([.\\?*+{}()\[\]|^-])", r"\\\1", s)


def _nomi_ifc(classe: str, versione: str) -> tuple[str, ...]:
    """Le classi concrete che un IDS deve nominare: IDS non conosce la gerarchia."""
    schema = K.schema_ifc(versione)["classi"]
    return tuple(c.upper() for c in K.discendenti(classe, versione) if not schema[c].get("astratta"))


def _pset_standard(nome: str) -> bool:
    return any(nome in K.schema_ifc(v)["pset"] for v in K.VERSIONI_IFC)


def a_ids(o: Ontologia, titolo: str = "Requisiti informativi BIM", *, data: date | None = None) -> tuple[bytes, list[str]]:
    """(file IDS 1.0, avvisi su ciò che IDS non può dire)."""
    avvisi: list[str] = []
    radice = etree.Element(_q("ids"), nsmap={None: NS_IDS, "xs": NS_XS, "xsi": NS_XSI})
    radice.set(f"{{{NS_XSI}}}schemaLocation", f"{NS_IDS} http://standards.buildingsmart.org/IDS/1.0/ids.xsd")
    info = etree.SubElement(radice, _q("info"))
    for nome, v in (("title", titolo), ("description", "Generato dall'ontologia dell'ente in AURA"), ("date", (data or date.today()).isoformat())):
        etree.SubElement(info, _q(nome)).text = _testo_xml(v)
    specifiche = etree.SubElement(radice, _q("specifications"))
    identita = Counter(o.ifc(k) for k in o.classi)
    for codice, c in sorted(o.classi.items()):
        requisiti = [p for p, _ in o.proprieta(codice) if p.obbligatoria or p.valori]
        if not requisiti:
            continue
        ifc, tipo = o.ifc(codice)
        if ifc is None:
            avvisi.append(f"{codice}: senza classe IFC, le sue {len(requisiti)} proprietà non sono nel file IDS")
            continue
        for p in c.proprieta:
            if re.match(r"(Pset|Qto)_", p.pset) and not _pset_standard(p.pset):
                avvisi.append(f"{codice}: {p.pset} usa un prefisso riservato ai Pset standard ma non è fra quelli di buildingSMART")
            sopra = {q.chiave: q for a in o.antenate(codice)[1:] for q in a.proprieta}.get(p.chiave)
            if sopra is not None and sopra.valori != p.valori:
                avvisi.append(f"{codice}: {p.pset}.{p.nome} cambia i valori della classe padre; in IDS valgono tutte e due le specifiche")
        categoria = None
        if identita[(ifc, tipo)] > 1:
            if c.codice_categoria:
                categoria = c.codice_categoria
                avvisi.append(f"{codice}: più classi con {ifc}{f'/{tipo}' if tipo else ''}, la specifica vale solo per gli elementi con «{categoria}» nel Tag")
            elif c.padre and o.ifc(c.padre) == (ifc, tipo):
                avvisi.append(f"{codice}: stessa classe IFC della classe padre e nessuna categoria, la specifica vale per tutti gli elementi {ifc}")
        gruppi: dict[tuple[str, ...], list[str]] = {}
        for versione, nome_ids in VERSIONI_IDS:
            if nomi := _nomi_ifc(ifc, versione):
                gruppi.setdefault(nomi, []).append(nome_ids)
        for nomi, versioni in gruppi.items():
            s = etree.SubElement(specifiche, _q("specification"), name=_testo_xml(f"{codice} - {c.nome}"), ifcVersion=" ".join(versioni),
                                 identifier=codice)  # fmt: skip
            if c.descrizione:
                s.set("description", _testo_xml(c.descrizione))
            app = etree.SubElement(s, _q("applicability"), minOccurs="0", maxOccurs="unbounded")
            entita = etree.SubElement(app, _q("entity"))
            _valore(entita, "name", list(nomi))
            if tipo:
                _valore(entita, "predefinedType", [tipo])
            if categoria:
                a = etree.SubElement(app, _q("attribute"))
                _valore(a, "name", ["Tag"])
                _valore(a, "value", vincoli=[("pattern", rf"(.*[^A-Za-z0-9])?{_fuga_xsd(categoria)}[0-9]*([^A-Za-z0-9].*)?")])
            req = etree.SubElement(s, _q("requirements"))
            for p in requisiti:
                _requisito(req, p, codice, avvisi)
    if not len(specifiche):
        raise ErroreOntologia("Nessuna specifica da esportare: servono classi con la classe IFC e almeno una proprietà obbligatoria o con "
                              "valori ammessi")  # fmt: skip
    return etree.tostring(radice, xml_declaration=True, encoding="UTF-8", pretty_print=True), list(dict.fromkeys(avvisi))
