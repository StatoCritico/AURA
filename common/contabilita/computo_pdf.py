"""Computo metrico estimativo o elenco prezzi letto da un PDF (31/12/2026, progettazione/aura_computi_documenti.md).

`leggi` riconosce le colonne dai loro titoli e le voci dalla posizione delle parole; `verifica` rifà ogni quantità, ogni importo, i riporti
e il totale e dice che cosa non torna, con la pagina e i due valori. I numeri sono quelli stampati nel PDF o i conti rifatti qui: nessun modello
di IA. La lettura è una proposta: l'utente la corregge accanto alla pagina e la conferma.

Forma dei dati (JSON): {"tipo": computo|elenco, "pagine", "voci": [...], "totali": [...], "riporti": [...], "avvisi": [...], "totale_pdf"}.
Una voce: id, numero, codice, descrizione, um, categoria, quantita, prezzo, importo, misure, pagina, y0, y1 (frazioni della pagina), pagina_fine,
certezza, controllata. I numeri sono testi con il punto decimale, come nel resto dell'API.
"""

from __future__ import annotations

import re
import statistics
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from common.contabilita import controlli as K
from common.contabilita.computo_pdf_pagine import Pagina, Parola, PdfNonValido, Riga
from common.contabilita.computo_pdf_pagine import leggi as _pagine
from common.contabilita.numeri import ZERO, cent, d, euro, somma, testo
from common.contabilita.xpwe import formula

COMPUTO, ELENCO = "computo", "elenco"
MAX_VOCI = 2000  # come i computi in preparazione
FATTORI = ("parti", "lunghezza", "larghezza", "altezza")
NUMERICI = (*FATTORI, "quantita", "prezzo", "importo")
CERTEZZA = 60.0  # sotto, un numero letto da una scansione è da ricontrollare
CAMPI = {"numero": "Numero", "codice": "Codice", "descrizione": "Descrizione", "um": "U.M.", "parti": "Parti uguali", "lunghezza": "Lunghezza", "larghezza": "Larghezza",
         "altezza": "Altezza o peso", "quantita": "Quantità", "prezzo": "Prezzo unitario", "importo": "Importo"}  # fmt: skip

# titoli delle colonne, sul testo ridotto a lettere minuscole e cifre
_TITOLI = [(k, re.compile(rf"^(?:{r})$")) for k, r in (
    ("numero", r"n|nr|no|num|numero|n ord|nr ord|num ord|n d ord|numero d ordine|n ordine|n progr|progr|progressivo|pos|n voce"),
    ("codice", r"tariffa|codice|cod|articolo|art|codice articolo|cod articolo|cod art|codice voce|codice prezzario|voce di prezzario|art e p|n e p|elenco prezzi|riferimento prezzario|"
               r"codice e p|art elenco prezzi|rif prezzario|codice di prezzario"),
    ("descrizione", r"(?:designazione|descrizione|indicazione|denominazione|declaratoria)(?: .{0,60})?|lavorazione|lavorazioni|voce"),
    ("um", r"u m|um|udm|u d m|un mis|unita|unita di misura|unita di mis|unita misura|un di mis|un di misura"),
    ("parti", r"par ug|parti ug|parti uguali|p ug|p uguali|parti|n parti|numero parti|n parti uguali|n p u|part ug|parti simili"),
    ("lunghezza", r"lung|lungh|lunghezza|lungh m|lunghezza m"), ("larghezza", r"larg|largh|larghezza|largh m|larghezza m"),
    ("altezza", r"h peso|h|alt|altezza|alt peso|altezza peso|peso|h p|altezza o peso|altezza m|alt o peso|h o peso"),
    ("quantita", r"quantita(?: totale| totali)?|q ta|qta|quant|quantitativo|quan tita"),
    ("prezzo", r"prezzo|prezzo unitario|prezzo unit|unitario|p u|pr unitario|costo unitario|importo unitario|prezzo di elenco|prezzi|prezzi unitari|pu|prezzo euro|prezzo unitario euro|prezzo elementare"),
    ("importo", r"importo|totale|importo totale|prezzo totale|totale euro|importo euro|totali|costo totale|importo complessivo"))]  # fmt: skip

_SOMMANO = re.compile(r"^(?:somman[oi]|tornano|totale (?:voce|quantita|misure))\b")
_PARZIALI = re.compile(r"^(?:somman[oi]|totale|parziale) (?:positivi|negativi|parziale|detrazioni|a detrarre)\b|^parziale\b")
# solo la riga che dice «riporto» e basta: «riporto di terreno» è una lavorazione
_RIPORTO = re.compile(r"^(?:totale |importo |somme )?((?:a|da) ?riportare|riporto|riporti)(?: (?:euro|eur|dalla pagina precedente|alla pagina seguente|pag(?:ina)?(?: precedente| seguente)?|n))*$")
_TOTALE = re.compile(r"^(?:totale|parziale|sommano|importo (?:totale|complessivo|dei lavori)|in totale)\b")
_RIEPILOGO = re.compile(r"^(?:riepilogo|quadro (?:economico|riepilogativo)|riassunto)\b")
_DETRAZIONE = re.compile(r"^(?:a |in |si )?(?:detra|dedu|dedo)[a-z]*\b|\bin detrazione\b|\ba detrarre\b|\ba dedurre\b")
_PAGINA = re.compile(r"^(?:pag(?:ina)?\.? ?)?\d{1,4}(?: ?(?:di|/) ?\d{1,4})?$")
_UM = re.compile(r"^(?:%|m|ml|mm|cm|km|m2|mq|m3|mc|hmq|ha|dm2|dmq|dm3|dmc|cm2|cmq|kg|q|ql|t|ton|tonn|l|lt|litri|h|ora|ore|gg|g|giorn[oi]|sett|settimana|mese|mesi|anno|n|nr|cad|"
                 r"cadauno|cd|pz|paio|coppia|kw|kwh|kva|w|a?\s?corpo|a c|ac|corpo|sac|cp|set|(?:m2?|mq|m3|mc|kg|t|cad|n|ml|h|gg?|km)(?: ?x? ?(?:per )?(?:m|mq|cm|mm|km|mese|mesi|gg?|giorno|anno|h|ora|kg|settimana|dm|kw))+)$")
_LIVELLO = re.compile(r"\s*\((SpCat|Cat|SbCat)\s*\d*\)\s*$", re.I)
_VOCE_NUMERO = re.compile(r"^\d{1,5}(?:\s*/\s*\d{1,5})?[.)]?$")
_CIFRA = re.compile(r"\d")
_RIGA_NUMERO = re.compile(r"^[-+(]?[€\s]*[\d.,'´’`]*\d[\d.,'´’`]*\)?-?$")


def _norma(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _piano(t: str) -> str:
    """Minuscole senza accenti; le parole spaziate («T O T A L E») tornano unite."""
    t = re.sub(r"\b(?:[A-Za-zÀ-ú] ){2,}[A-Za-zÀ-ú]\b", lambda m: m[0].replace(" ", ""), t)
    return _norma(t)


# --------------------------------------------------------------------------- numeri


def numero(t: str, decimale: str = ",") -> Decimal | None:
    """Un numero come stampato: «1.234,56», «1'234,56», «(12,00)», «-3,5». [decimale]: il segno dei decimali del documento."""
    t = re.sub(r"[\s€'´’`]", "", t or "")
    negativo = t.startswith(("-", "(")) or t.endswith("-")
    t = t.strip("()-+")
    if not t or not re.fullmatch(r"[\d.,]+", t) or not _CIFRA.search(t):
        return None
    migliaia = "." if decimale == "," else ","
    if decimale in t:
        t = t.replace(migliaia, "")
    elif migliaia in t and not re.fullmatch(rf"\d{{1,3}}(?:{re.escape(migliaia)}\d{{3}})+", t):
        t = t.replace(migliaia, decimale) if t.count(migliaia) == 1 else ""  # «2.5» in un documento con la virgola
    else:
        t = t.replace(migliaia, "")
    try:
        n = Decimal(t.replace(decimale, "."))
    except InvalidOperation:
        return None
    return -n if negativo else n


def _fattore(t: str, decimale: str) -> tuple[Decimal | None, str]:
    """(valore, testo con il punto) di una misura: un numero o una formula stampata, come 2*(4,00+3,00). ValueError se non lo è."""
    t = re.sub(r"[\s€'´’`]", "", t or "")
    if not t:
        return None, ""
    if (n := numero(t, decimale)) is not None:
        return n, format(n, "f")
    pezzi = re.sub(r"\d[\d.,]*", lambda m: format(numero(m[0], decimale) or ZERO, "f"), t)
    return formula(pezzi), pezzi


def _segno_decimale(parole: list[str]) -> str:
    virgola = sum(bool(re.search(r"\d,\d{1,5}\)?$", t)) for t in parole)
    punto = sum(bool(re.search(r"^[-(]?[\d,']*\d\.\d{1,2}\)?$|^[-(]?\d+\.\d{4,5}$", t)) for t in parole)
    return "." if punto > virgola else ","


# --------------------------------------------------------------------------- colonne


@dataclass
class Colonne:
    """Le colonne di un'impaginazione, da sinistra: (campo, da x, a x). `numero` e `codice` possono stare nella stessa colonna."""

    campi: list[tuple[str, float, float]]
    insieme: bool = False  # numero sopra e codice sotto, nella stessa colonna

    def nomi(self) -> set[str]:
        return {c for c, _, _ in self.campi}

    def di(self, x: float) -> str:
        for c, a, b in self.campi:
            if a <= x < b:
                return c
        return self.campi[0][0] if x < self.campi[0][1] else self.campi[-1][0]


@dataclass
class _Titolo:
    campo: str
    x0: float
    x1: float
    y: float

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2


def _titoli_riga(r: Riga) -> list[_Titolo]:
    fuori, i, p = [], 0, r.parole
    while i < len(p):
        for n in range(min(8, len(p) - i), 0, -1):
            gruppo = p[i : i + n]
            if any(b.x0 - a.x1 > 1.1 * max(a.h, b.h) for a, b in zip(gruppo, gruppo[1:], strict=False)):
                continue
            t = _norma(" ".join(x.testo for x in gruppo))
            campo = next((c for c, regola in _TITOLI if regola.match(t)), None) if t else None
            if campo:
                fuori.append(_Titolo(campo, gruppo[0].x0, gruppo[-1].x1, (r.y0 + r.y1) / 2))
                i += n
                break
        else:
            i += 1
    return fuori


def _intestazione(righe: list[Riga]) -> tuple[int, int, list[_Titolo]] | None:
    """(prima riga, prima riga dopo i titoli, titoli scelti)."""
    for i, r in enumerate(righe):
        primi = _titoli_riga(r)
        if not primi:
            continue
        trovati, ultima = [], i
        for j in range(i, min(i + 7, len(righe))):
            if righe[j].y0 - r.y1 > 55:
                break
            t = _titoli_riga(righe[j])
            # una riga di lavori non è un titolo: i titoli non portano numeri con i decimali
            if any(re.search(r"\d[.,]\d", p.testo) for p in righe[j].parole):
                break
            if t:
                trovati += t
                ultima = j
        scelti = _scegli(trovati)
        campi = {t.campo for t in scelti}
        if "descrizione" in campi and len(campi) >= 3 and campi & {"prezzo", "importo", "quantita"}:
            return i, ultima + 1, scelti
    return None


def _scegli(trovati: list[_Titolo]) -> list[_Titolo]:
    """Un titolo per campo: se «Importi» sta sopra «unitario» e «totale» vale la riga più bassa."""
    scelti: dict[str, _Titolo] = {}
    for t in sorted(trovati, key=lambda t: t.y):
        prima = scelti.get(t.campo)
        if prima is not None and t.campo in ("descrizione", "numero", "codice", "um"):
            continue
        scelti[t.campo] = t
    fuori = sorted(scelti.values(), key=lambda t: t.cx)
    for a in list(fuori):  # due campi nello stesso posto: resta quello più in basso, salvo numero e codice
        for b in list(fuori):
            if a is b or a not in fuori or b not in fuori or {a.campo, b.campo} == {"numero", "codice"}:
                continue
            comune = min(a.x1, b.x1) - max(a.x0, b.x0)
            if comune > 0.5 * min(a.x1 - a.x0, b.x1 - b.x0) and a.y < b.y - 1:
                fuori.remove(a)
    return fuori


def _confini(titoli: list[_Titolo], corpo: list[Riga], larga: float) -> Colonne:
    """I confini fra le colonne: fra due titoli vicini (ognuno sta dentro la sua colonna), la striscia che meno parole attraversano."""
    insieme = False
    per_campo = {t.campo: t for t in titoli}
    if {"numero", "codice"} <= per_campo.keys():
        a, b = per_campo["numero"], per_campo["codice"]
        if min(a.x1, b.x1) - max(a.x0, b.x0) > 0.4 * min(a.x1 - a.x0, b.x1 - b.x0):
            insieme = True
            titoli = [t for t in titoli if t is not b]
    parole = [(p.x0, p.x1) for r in corpo for p in r.parole]
    tagli = [0.0]
    for a, b in zip(titoli, titoli[1:], strict=False):
        da, fino = (a.x1, b.x0) if b.x0 - a.x1 > 0.5 else (a.cx, b.cx)
        passo, conte = max((fino - da) / 160, 0.25), []
        x = da
        while x < fino:
            conte.append((sum(p0 < x < p1 for p0, p1 in parole), x))
            x += passo
        if not conte:
            tagli.append((da + fino) / 2)
            continue
        minimo = min(c for c, _ in conte)
        # la striscia libera più larga; a parità la più vicina al titolo di destra
        tratti, inizio = [], None
        for c, x in [*conte, (minimo + 1, fino)]:
            if c == minimo and inizio is None:
                inizio = x
            elif c != minimo and inizio is not None:
                tratti.append((inizio, x))
                inizio = None
        if a.campo == "numero":  # numeri allineati a destra, attaccati al codice: stanno nella loro colonna anche se il titolo finisce prima
            numeri = [r.parole[0].x1 for r in corpo if r.parole and _VOCE_NUMERO.match(r.parole[0].testo) and r.parole[0].x0 >= da - 1 and r.parole[0].x1 < fino]
            tratti = [t for t in tratti if t[1] > max(numeri, default=0)] or tratti
        t = max(tratti, key=lambda t: (round(t[1] - t[0], 1), t[0]))
        tagli.append((t[0] + t[1]) / 2)
    tagli.append(larga + 1)
    return Colonne([(t.campo, tagli[i], tagli[i + 1]) for i, t in enumerate(titoli)], insieme)


# --------------------------------------------------------------------------- righe della tabella


@dataclass
class _Riga:
    """Una riga del corpo: i testi per colonna e la posizione."""

    pagina: int
    y0: float
    y1: float
    celle: dict[str, list[Parola]]
    parole: list[Parola]
    alta: float  # della pagina
    salto: float = 0.0  # distanza dalla riga sopra, in altezze di riga
    blocco: bool = False  # sopra c'è una linea: comincia una riga della tabella
    prima: bool = False  # la prima sotto i titoli della pagina
    titolo: bool = False  # scritta che attraversa le colonne
    a_capo: list[str] | None = None  # le righe della descrizione, se la casella ne unisce più d'una

    def __post_init__(self) -> None:
        self.piano = _piano(" ".join(p.testo for p in self.parole))
        self.lettere = _piano(" ".join(p.testo for p in self.parole if not _RIGA_NUMERO.match(p.testo)))

    def cella(self, campo: str) -> str:
        return " ".join(p.testo for p in self.celle.get(campo, []))

    def valore(self, campo: str, decimale: str) -> Decimal | None:
        return numero(self.cella(campo), decimale)

    @property
    def certezza(self) -> float:
        return min((p.certezza for k in NUMERICI for p in self.celle.get(k, []) if _CIFRA.search(p.testo)), default=100.0)


def _celle(r: Riga, colonne: Colonne) -> dict[str, list[Parola]]:
    fuori: dict[str, list[Parola]] = {}
    for p in _stacca(r.parole, colonne):
        fuori.setdefault(colonne.di(p.cx), []).append(p)
    for campo in NUMERICI:  # le parole scritte nelle colonne dei numeri sono testo che esce dalla descrizione, «euro» compreso
        dentro = fuori.get(campo, [])
        testi = [p for p in dentro if not _numerica(p.testo)]
        if testi:
            fuori[campo] = [p for p in dentro if p not in testi]
            fuori.setdefault("descrizione", []).extend(p for p in testi if _norma(p.testo) not in ("euro", ""))
    return {k: sorted(v, key=lambda p: p.x0) for k, v in fuori.items() if v}


_ATTACCATI = re.compile(r"^(-?\d{1,3}(?:[.']?\d{3})*,\d{2}|-?\d{1,3}(?:[,']?\d{3})*\.\d{2})(-?\d[\d.,']*[.,]\d{2})$")


def _stacca(parole: list[Parola], colonne: Colonne) -> list[Parola]:
    """Due importi grandi in colonne strette si toccano («2.402,671.250,00»): si dividono dove passa il confine."""
    fuori = []
    for p in parole:
        m = _ATTACCATI.match(p.testo)
        if m and colonne.di(p.x0 + 1) != colonne.di(p.x1 - 1):
            taglio = p.x0 + (p.x1 - p.x0) * len(m[1]) / len(p.testo)
            fuori += [Parola(m[1], p.x0, taglio, p.y0, p.y1, p.certezza), Parola(m[2], taglio, p.x1, p.y0, p.y1, p.certezza)]
        else:
            fuori.append(p)
    return fuori


def _numerica(t: str) -> bool:
    return bool(re.fullmatch(r"[-+*/^()\d.,'´’`xX×€]+", t)) and (bool(_CIFRA.search(t)) or t in "+-*/()xX×")


def _titolo_largo(r: Riga, colonne: Colonne) -> bool:
    """Una scritta che attraversa le colonne con spazi normali fra le parole: il titolo di un gruppo, non una voce."""
    p = r.parole
    if any(_RIGA_NUMERO.match(x.testo) and colonne.di(x.cx) in NUMERICI for x in p):
        return False
    prime = [i for i, x in enumerate(p) if colonne.di(x.cx) in ("numero", "codice")]
    dopo = [i for i, x in enumerate(p) if colonne.di(x.cx) not in ("numero", "codice")]
    if not prime or not dopo:
        return False
    a, b = p[prime[-1]], p[dopo[0]]
    return b.x0 - a.x1 < 0.45 * max(a.h, b.h) or any(x.x0 < colonne_fine(colonne) - 2 < x.x1 for x in p)


def colonne_fine(colonne: Colonne) -> float:
    """Il confine a sinistra della descrizione."""
    return next(a for c, a, _ in colonne.campi if c == "descrizione")


def _ripetute(pagine: list[Pagina]) -> set[tuple[int, int]]:
    """(pagina, riga) delle scritte uguali in testa o in fondo a molte pagine: intestazioni, piè di pagina, numeri di pagina."""
    dove: dict[tuple[str, int], list[tuple[int, int]]] = {}
    for p in pagine:
        for i, r in enumerate(p.righe):
            if min(i, len(p.righe) - 1 - i) < 6 and (r.y0 < 0.18 * p.alta or r.y1 > 0.82 * p.alta):
                chiave = re.sub(r"\d+", "#", _norma(r.testo))
                dove.setdefault((chiave, round(r.y0 / 6)), []).append((p.numero, i))
    minimo = max(2, round(0.5 * len(pagine)))
    fuori = {x for (t, _), v in dove.items() if len(v) >= minimo and not re.search("riport", t) and "#" not in t.split()[-1:] for x in v}
    for p in pagine:  # il solo numero di pagina, anche una volta
        for i, r in enumerate(p.righe):
            if (r.y1 > 0.9 * p.alta or r.y0 < 0.08 * p.alta) and re.fullmatch(r"(?:pag(?:ina)? )?\d{1,4}(?: (?:di )?\d{1,4})?", _norma(r.testo)):
                fuori.add((p.numero, i))
    return fuori


def _unisci_caselle(righe: list[_Riga]) -> list[_Riga]:
    """Fra due linee orizzontali c'è una sola riga della tabella: i testi andati a capo tornano insieme, anche se i numeri sono scritti a
    metà altezza. Se dentro ci sono più righe con i numeri (le misure di una voce) restano separate."""
    fuori: list[_Riga] = []
    gruppo: list[_Riga] = []

    def chiudi() -> None:
        con_numeri = [r for r in gruppo if any(r.celle.get(k) for k in NUMERICI)]
        speciali = [r for r in gruppo if _RIPORTO.match(r.lettere) or _SOMMANO.match(r.piano) or _TOTALE.match(r.piano)]
        if len(gruppo) > 1 and len(con_numeri) <= 1 and not speciali:
            celle: dict[str, list[Parola]] = {}
            for r in gruppo:
                for k, v in r.celle.items():
                    celle.setdefault(k, []).extend(v)
            g = gruppo[0]
            u = _Riga(g.pagina, g.y0, gruppo[-1].y1, celle, [p for r in gruppo for p in r.parole], g.alta, g.salto, g.blocco, g.prima)
            u.a_capo = [r.cella("descrizione") for r in gruppo if r.celle.get("descrizione")]
            fuori.append(u)
        else:
            fuori.extend(gruppo)
        gruppo.clear()

    for r in righe:
        if r.blocco and gruppo:
            chiudi()
        gruppo.append(r)
    chiudi()
    return fuori


# --------------------------------------------------------------------------- voci


@dataclass
class _Voce:
    dati: dict[str, Any]
    testi: list[str] = field(default_factory=list)
    etichette: list[str] = field(default_factory=list)  # testi delle misure ancora senza numeri
    chiusa: bool = False
    subito: bool = False  # quantità o prezzo scritti sulla prima riga
    misurazioni: bool = False
    dal_sommano: bool = False


def _unisci(pezzi: list[str]) -> str:
    fuori = ""
    for t in (" ".join(x.split()) for x in pezzi):
        if not t:
            continue
        if fuori and re.search(r"[a-zà-ù]-$", fuori) and re.match(r"[a-zà-ù]", t):
            fuori = fuori[:-1] + t
        else:
            fuori = f"{fuori} {t}" if fuori else t
    return fuori


class _Lettore:
    def __init__(self, decimale: str, tipo: str, ha_misure: bool, colonna_numero: bool):
        self.dec, self.tipo, self.ha_misure, self.colonna_numero = decimale, tipo, ha_misure, colonna_numero
        self.insieme = False  # numero e codice nella stessa colonna (dipende dalla pagina)
        self.voci: list[dict[str, Any]] = []
        self.v: _Voce | None = None
        self.livelli: dict[str, str] = {}
        self.categoria = ""
        self.titolo_aperto: _Riga | None = None
        self.riporti: list[dict[str, Any]] = []
        self.totali: list[dict[str, Any]] = []
        self.avvisi: list[str] = []
        self.finito: int | None = None
        self.saltate = 0

    # ---- righe

    def pagina(self, righe: list[_Riga]) -> None:
        for n, r in enumerate(righe):
            if self.finito is not None:
                return
            if (m := _RIPORTO.match(r.lettere)) and not any(r.celle.get(k) for k in (*FATTORI, "quantita")):
                valore = r.valore("importo", self.dec)
                if valore is None:
                    numeri = [x for p in r.parole if (x := numero(p.testo, self.dec)) is not None]
                    valore = numeri[-1] if numeri else None
                verso = "a_riportare" if m[1].endswith("are") else "riporto"
                if valore is not None:
                    self.riporti.append({"pagina": r.pagina, "verso": verso, "importo": testo(valore), "y": round(r.y0 / r.alta, 4)})
                    if verso == "a_riportare":
                        self.saltate += len(righe) - n - 1
                        return  # sotto c'è solo il piè di pagina
                    continue
            self._riga(r)

    def _riga(self, r: _Riga) -> None:
        v = self.v
        if _RIEPILOGO.match(r.piano) and not r.celle.get("importo"):
            self.finito = r.pagina
            return
        aperta = v is not None and not v.chiusa
        if _PARZIALI.match(r.piano) and aperta and self.ha_misure:
            q = r.valore("quantita", self.dec)
            if q is not None:
                v.dati["parziali"].append({"testo": r.piano[:40], "quantita": testo(q), "pagina": r.pagina})
                self._svuota_etichette()
                return
        nuova = self._nuova(r)
        if nuova is None and aperta and (_SOMMANO.match(r.piano) or (_TOTALE.match(r.piano) and r.celle.get("quantita"))):
            self._sommano(r)
            return
        if nuova is None and _TOTALE.match(r.piano) and r.celle.get("importo"):
            valore = r.valore("importo", self.dec)
            if valore is not None:
                self._chiudi()
                self.totali.append({"pagina": r.pagina, "testo": " ".join(p.testo for p in r.parole if not _RIGA_NUMERO.match(p.testo) and _norma(p.testo) != "euro")[:200],
                                    "importo": testo(valore), "y": round(r.y0 / r.alta, 4)})  # fmt: skip
                return
        if nuova is not None:
            self._apri(r, *nuova)
            return
        if v is None or v.chiusa and not self._continua(r):
            self._titolo(r)
            return
        self._dentro(r)

    def _nuova(self, r: _Riga) -> tuple[str, str] | None:
        """(numero, codice) se la riga apre una voce."""
        v = self.v
        libera = v is None or v.chiusa
        if r.titolo:
            return None
        if self.colonna_numero:
            primo, *resto = r.celle.get("numero", [None])
            if primo is None:
                return None
            testo_ = r.cella("numero")
            if _VOCE_NUMERO.match(testo_):
                num, cod = testo_, r.cella("codice")
            elif _VOCE_NUMERO.match(primo.testo) and resto:
                num, cod = primo.testo, " ".join(p.testo for p in resto)
            else:
                return None
            if not libera and not r.blocco and not (r.celle.get("descrizione") or cod):
                return None
            if not libera and self.insieme and not r.celle.get("descrizione"):
                return None
            # una data o un codice di sole cifre sotto il numero non aprono un'altra voce
            if not libera and self.insieme and num.isdigit() and v.dati["numero"].split("/")[0].strip().isdigit() and int(num) != int(v.dati["numero"].split("/")[0]) + 1:
                return None
            return num.strip(" .)"), cod
        cod = r.cella("codice")
        if not cod:
            return None
        if not _CIFRA.search(cod) and not re.search(r"[A-Z]{2,}", cod):
            return None
        valori = any(r.celle.get(k) for k in ("quantita", "prezzo", "importo"))
        if not libera:
            return ("", cod) if r.blocco and valori else None
        if v is not None and v.subito and not valori and not r.blocco and r.salto < 1.2:
            return None  # il codice va a capo
        if v is not None and v.dati["codice"].endswith((".", "-", "/")) and not valori and not r.blocco:
            return None
        return "", cod

    def _continua(self, r: _Riga) -> bool:
        """Una riga dopo i valori della voce: il testo che prosegue, o un titolo?"""
        v = self.v
        if r.titolo:
            return False
        if v.dal_sommano:  # prezzo e importo sulla riga dopo «sommano»
            return (v.dati["prezzo"] is None or v.dati["importo"] is None) and bool(r.celle.get("prezzo") or r.celle.get("importo")) and not r.celle.get("quantita")
        if not v.subito or r.blocco:
            return False
        if r.salto >= 1.2:
            return False
        if (cod := r.cella("codice")) and not r.celle.get("descrizione") and not _CIFRA.search(cod):
            return False  # un titolo breve scritto nella prima colonna
        t, prima = r.cella("descrizione"), " ".join(v.testi)
        if r.prima and r.pagina != v.dati["pagina_fine"] and t[:1].isupper() and len(t.split()) <= 8 and not (r.a_capo and len(r.a_capo) > 1):
            if not prima.rstrip().endswith("."):
                self.avvisi.append(f"Pagina {r.pagina}: «{t[:60]}» in cima alla pagina è letto come categoria. Se è il seguito della voce {v.dati['codice'] or v.dati['numero']}, correggi")
            return False  # in cima a una pagina: un titolo corto, non il seguito della voce
        return not (t.isupper() and len(t) > 3 and not prima.isupper())

    # ---- costruzione

    def _apri(self, r: _Riga, num: str, cod: str) -> None:
        self._chiudi()
        self.titolo_aperto = None
        self.v = v = _Voce({"id": f"v{len(self.voci) + 1}", "numero": num, "codice": "", "descrizione": "", "um": "", "categoria": self.categoria, "quantita": None, "prezzo": None,
                            "importo": None, "misure": [], "parziali": [], "pagina": r.pagina, "y0": round(r.y0 / r.alta, 4), "y1": round(r.y1 / r.alta, 4), "pagina_fine": r.pagina,
                            "certezza": 100.0, "controllata": False})  # fmt: skip
        v.dati["codice"] = "".join(cod.split())
        self._testo(r)
        valori = {k: r.valore(k, self.dec) for k in ("quantita", "prezzo", "importo")}
        dimensioni = any(r.celle.get(k) for k in FATTORI)
        if valori["prezzo"] is not None or valori["importo"] is not None or (valori["quantita"] is not None and not self.ha_misure):
            v.subito = True
            self._valori(r, valori)
            if dimensioni:
                self._misura(r, "")
        elif dimensioni or valori["quantita"] is not None:
            self._misura(r, "")
        self._segna(r)

    def _testo(self, r: _Riga) -> None:
        v, t = self.v, r.cella("descrizione")
        if r.celle.get("um") and not v.dati["um"]:
            v.dati["um"] = r.cella("um")
        for riga in r.a_capo or [t]:
            if m := re.search(r"(?i)\bmisurazioni\s*:?\s*", riga):
                v.misurazioni = True
                v.testi.append(riga[: m.start()])
                if riga[m.end() :].strip():
                    v.etichette.append(riga[m.end() :])
            elif riga.strip():
                (v.etichette if v.misurazioni or v.dati["misure"] else v.testi).append(riga)

    def _valori(self, r: _Riga, valori: dict[str, Decimal | None]) -> None:
        for k, x in valori.items():
            if x is not None and self.v.dati[k] is None:
                self.v.dati[k] = testo(x)
        self.v.chiusa = self.v.dati["prezzo"] is not None and (self.tipo == ELENCO or self.v.dati["importo"] is not None)

    def _dentro(self, r: _Riga) -> None:
        v = self.v
        prima = "numero" if self.insieme else "codice"
        if r.celle.get(prima) and not re.fullmatch(r"\d{1,2}/\d{1,2}/\d{2,4}", r.cella(prima)):
            pezzo = "".join(r.cella(prima).split())
            if len(v.dati["codice"]) + len(pezzo) <= 80:
                v.dati["codice"] += pezzo
        valori = {k: r.valore(k, self.dec) for k in ("quantita", "prezzo", "importo")}
        dimensioni = any(r.celle.get(k) for k in FATTORI)
        if v.dal_sommano:
            self._valori(r, valori)
        elif valori["prezzo"] is not None or valori["importo"] is not None:
            self._testo(r)
            self._valori(r, valori)
            v.chiusa = True
        elif dimensioni or valori["quantita"] is not None:
            if self.ha_misure:
                self._misura(r, r.cella("descrizione"))
            else:
                self._testo(r)
                self._valori(r, valori)
        else:
            self._testo(r)
        self._segna(r)

    def _misura(self, r: _Riga, descrizione: str) -> None:
        v = self.v
        m: dict[str, Any] = {"descrizione": _unisci([*v.etichette, descrizione])[:500], "quantita": None, "detrazione": False, "pagina": r.pagina, "y0": round(r.y0 / r.alta, 4),
                             "y1": round(r.y1 / r.alta, 4)}  # fmt: skip
        v.etichette.clear()
        prodotto = Decimal(1)
        for k in FATTORI:
            try:
                n, t = _fattore(r.cella(k), self.dec)
            except ValueError:
                m["illeggibile"], n, t = f"{CAMPI[k]}: «{r.cella(k)[:40]}» non è una misura", None, ""
            m[k] = t
            prodotto *= n if n is not None else 1
        q = r.valore("quantita", self.dec)
        m["quantita"] = testo(q)
        if q is not None and not any(m[k] for k in FATTORI):
            m["parti"], m["solo_quantita"] = testo(abs(q)), True
            m["detrazione"] = q < 0
        elif q is not None:
            m["detrazione"] = q < 0 < prodotto
        if r.certezza < 100:
            m["certezza"] = round(r.certezza, 1)
        v.dati["misure"].append(m)

    def _svuota_etichette(self) -> None:
        v = self.v
        if v.etichette and v.dati["misure"]:
            m = v.dati["misure"][-1]
            m["descrizione"] = _unisci([m["descrizione"], *v.etichette])[:500]
        elif v.etichette:
            v.testi += v.etichette
        v.etichette.clear()

    def _sommano(self, r: _Riga) -> None:
        v = self.v
        self._svuota_etichette()
        um = r.cella("um")
        if not um:
            parole = [p.testo for p in r.celle.get("descrizione", [])]
            dopo = next((i for i, t in enumerate(parole) if re.match(r"(?i)(somman[oi]|tornano|totale)", t)), None)
            um = " ".join(t for t in parole[(dopo or 0) + 1 :] if _norma(t) not in ("euro", "voce", "quantita", "misure")).strip(" :.") if dopo is not None else ""
        if um:
            v.dati["um"] = um[:30]
        v.dal_sommano = True
        self._valori(r, {k: r.valore(k, self.dec) for k in ("quantita", "prezzo", "importo")})
        v.chiusa = True
        self._segna(r)

    def _segna(self, r: _Riga) -> None:
        v = self.v.dati
        v["pagina_fine"] = r.pagina
        if r.pagina == v["pagina"]:
            v["y1"] = max(v["y1"], round(r.y1 / r.alta, 4))
        v["certezza"] = min(v["certezza"], round(r.certezza, 1))

    def _titolo(self, r: _Riga) -> None:
        t = " ".join(p.testo for p in r.parole).strip()
        if any(r.celle.get(k) for k in NUMERICI) or not re.search(r"[A-Za-zÀ-ú]{2}", t):
            self.saltate += 1
            return
        self._chiudi()
        if m := _LIVELLO.search(t):
            livello, nome = m[1].lower(), t[: m.start()].strip()
            ordine = ("spcat", "cat", "sbcat")
            self.livelli[livello] = nome
            for sotto in ordine[ordine.index(livello) + 1 :]:
                self.livelli.pop(sotto, None)
            self.categoria = " – ".join(self.livelli[k] for k in ordine if self.livelli.get(k))[:255]
        else:
            continua = self.titolo_aperto is not None and self.titolo_aperto.pagina == r.pagina and r.salto < 1.2 and not r.blocco and re.match(r"[a-zà-ù(]", t)
            self.categoria = (f"{self.categoria} {t}" if continua else t)[:255]
        self.titolo_aperto = r

    def _chiudi(self) -> None:
        if self.v is None:
            return
        self._svuota_etichette()
        v, self.v = self.v, None
        x = v.dati
        x["descrizione"] = _unisci(v.testi).strip()[:20000]
        x["um"] = " ".join(x["um"].split())[:30]
        if not any(x[k] for k in ("quantita", "prezzo", "importo")) and not x["misure"]:
            if not x["numero"] or len(x["descrizione"]) < 120 and not self.ha_misure:
                self.categoria = _unisci([x["codice"], x["descrizione"]])[:255]  # un capitolo con il suo codice
                self.livelli.clear()
                return
        x["categoria"] = x["categoria"] or ""
        self.voci.append(x)
        x["id"] = f"v{len(self.voci)}"
        if len(self.voci) > MAX_VOCI:
            raise PdfNonValido(f"Il PDF ha più di {MAX_VOCI} voci: dividilo")

    def chiudi(self) -> None:
        self._chiudi()


# --------------------------------------------------------------------------- lettura


def leggi(contenuto: bytes, avanza: Callable[[int, int], None] | None = None) -> dict[str, Any]:
    """I dati del PDF, da verificare con [verifica]. PdfNonValido con un messaggio per l'utente."""
    return interpreta(_pagine(contenuto, avanza))


def interpreta(pagine: list[Pagina]) -> dict[str, Any]:
    if not any(p.righe for p in pagine):
        if any(p.scansione and not p.letta for p in pagine):
            raise PdfNonValido("Il PDF è una scansione e il riconoscimento del testo non è disponibile o non è riuscito: chiedi il PDF originale o il file XPWE")
        raise PdfNonValido("Nel PDF non c'è testo da leggere")
    avvisi: list[str] = []
    ripetute = _ripetute(pagine)
    corpi: list[tuple[Pagina, tuple | None, list[Riga]]] = []
    impaginazioni: dict[tuple, list[Riga]] = {}
    titoli_di: dict[tuple, list[_Titolo]] = {}
    ultima: tuple | None = None
    senza_titoli, prima_di = [], []
    for p in pagine:
        if p.scansione and not p.letta:
            avvisi.append(f"La pagina {p.numero} è una scansione e non si è potuta leggere: le sue voci mancano")
        trovata = _intestazione(p.righe)
        if trovata:
            _, dopo, titoli = trovata
            chiave = (tuple((t.campo, round(t.cx / 8)) for t in titoli), round(p.larga))
            vicina = next((k for k in titoli_di if k[1] == chiave[1] and [t.campo for t in titoli_di[k]] == [t.campo for t in titoli]
                           and all(abs(a.cx - b.cx) < 8 for a, b in zip(titoli_di[k], titoli, strict=True))), None)  # fmt: skip
            ultima = vicina or chiave
            titoli_di.setdefault(ultima, titoli)
            corpo = [r for i, r in enumerate(p.righe) if i >= dopo and (p.numero, i) not in ripetute]
        elif ultima is None:
            if p.righe:
                prima_di.append(p.numero)
            continue
        else:
            senza_titoli.append(p.numero)
            corpo = [r for i, r in enumerate(p.righe) if (p.numero, i) not in ripetute]
        corpi.append((p, ultima, corpo))
        impaginazioni.setdefault(ultima, []).extend(corpo)
    if not corpi:
        raise PdfNonValido("Non trovo i titoli delle colonne: servono almeno descrizione e prezzo, quantità o importo. Se il PDF è un computo, "
                           "chiedi il file XPWE o l'Excel")  # fmt: skip
    if prima_di:
        avvisi.append(f"Pagine senza tabella, non lette: {_elenco(prima_di)}")
    colonne = {k: _confini(titoli_di[k], r, max(p.larga for p, i, _ in corpi if i == k)) for k, r in impaginazioni.items()}
    campi = set().union(*(c.nomi() | ({"codice"} if c.insieme else set()) for c in colonne.values()))
    tipo = COMPUTO if campi & {"quantita", "importo"} else ELENCO
    numeri = [p.testo for _, k, corpo in corpi for r in corpo for p in r.parole if colonne[k].di(p.cx) in NUMERICI]
    lettore = _Lettore(_segno_decimale(numeri), tipo, bool(campi & set(FATTORI)), "numero" in campi)
    lettore.avvisi = avvisi
    linee = {p.numero: _linee(p, colonne[k]) for p, k, _ in corpi}
    griglie = {k for p, k, _ in corpi if len(linee[p.numero]) > 3}  # tabelle con un bordo sotto ogni riga
    for p, k, corpo in corpi:
        if lettore.finito is not None:
            break
        lettore.insieme = colonne[k].insieme
        lettore.pagina(_righe_tabella(p, corpo, colonne[k], linee[p.numero], k in griglie))
    lettore.chiudi()
    if lettore.finito is not None:
        avvisi.append(f"Il riepilogo da pagina {lettore.finito} in poi non è letto: i totali per categoria si ricalcolano dalle voci")
    if not lettore.voci:
        raise PdfNonValido("Ho trovato i titoli delle colonne ma nessuna voce")
    if lettore.dec == ".":
        avvisi.append("Nel PDF i decimali sono scritti con il punto")
    dati = {"tipo": tipo, "pagine": len(pagine), "scansioni": sum(p.scansione for p in pagine), "colonne": [k for k in CAMPI if k in campi], "voci": lettore.voci,
            "totali": lettore.totali, "riporti": lettore.riporti, "avvisi": avvisi}  # fmt: skip
    _detrazioni(dati)
    dati["totale_pdf"] = _totale_stampato(dati)
    return dati


def _elenco(numeri: list[int]) -> str:
    return ", ".join(map(str, numeri[:12])) + ("…" if len(numeri) > 12 else "")


def _linee(p: Pagina, colonne: Colonne) -> list[float]:
    """Le altezze delle linee che attraversano la descrizione."""
    a, b = next((a, b) for c, a, b in colonne.campi if c == "descrizione")
    b = min(b, p.larga)
    return sorted({round(y, 1) for x0, x1, y in p.tratti if min(x1, b) - max(x0, a) > 0.5 * (b - a)})


def _righe_tabella(p: Pagina, corpo: list[Riga], colonne: Colonne, linee: list[float], griglia: bool) -> list[_Riga]:
    righe: list[_Riga] = []
    alte = [r.y1 - r.y0 for r in corpo]
    tipica = statistics.median(alte) if alte else 10
    for i, r in enumerate(corpo):
        x = _Riga(p.numero, r.y0, r.y1, _celle(r, colonne), r.parole, p.alta)
        if i:
            x.salto = max(r.y0 - corpo[i - 1].y1, 0) / max(tipica, 1)
            x.blocco = griglia and any((corpo[i - 1].y0 + corpo[i - 1].y1) / 2 < y < (r.y0 + r.y1) / 2 for y in linee)
        else:
            x.prima = True
        x.titolo = _titolo_largo(r, colonne)
        righe.append(x)
    return _unisci_caselle(righe) if griglia else righe


def _detrazioni(dati: dict[str, Any]) -> None:
    """Una riga «a dedurre» stampata senza il segno meno: vale come detrazione solo se così la somma torna con quella stampata."""
    for v in dati["voci"]:
        q = d(v["quantita"])
        dubbie = [m for m in v["misure"] if not m["detrazione"] and _DETRAZIONE.search(_norma(m["descrizione"])) and (_quantita_misura(m) or ZERO) > 0]
        if q is None or not dubbie:
            continue
        somma_ = somma(_quantita_misura(m) for m in v["misure"])
        tolte = somma_ - 2 * somma(_quantita_misura(m) for m in dubbie)
        if abs(somma_ - q) > Decimal("0.02") and abs(tolte - q) <= Decimal("0.02"):
            for m in dubbie:
                m["detrazione"] = True
                if m["quantita"]:
                    m["quantita"] = testo(-abs(d(m["quantita"])))
            dati["avvisi"].append(f"Voce {_nome(v)}: «{dubbie[0]['descrizione'][:60]}» è letta come detrazione, come risulta dalla somma stampata")


def _totale_stampato(dati: dict[str, Any]) -> str | None:
    if not dati["totali"]:
        return None
    letti = somma(d(v["importo"]) for v in dati["voci"])
    uguale = next((t for t in reversed(dati["totali"]) if d(t["importo"]) == letti), None)
    if uguale:
        return uguale["importo"]
    veri = [t for t in dati["totali"] if not _norma(t["testo"]).startswith("parziale")] or dati["totali"]
    return testo(max(d(t["importo"]) for t in veri))


# --------------------------------------------------------------------------- verifica


def _nome(v: dict[str, Any]) -> str:
    return " ".join(x for x in (v.get("numero"), v.get("codice")) if x) or v["id"]


def _decimali(v: Decimal | None) -> int:
    return max(-v.as_tuple().exponent, 0) if v is not None else 2


def prodotto(m: dict[str, Any]) -> Decimal | None:
    """Il prodotto dei fattori scritti, con il segno della detrazione; None se non ce ne sono. ValueError se uno non è una misura."""
    valori = [x for k in FATTORI if (x := formula(str(m.get(k) or ""))) is not None]
    if not valori:
        return None
    n = Decimal(1)
    for x in valori:
        n *= x
    return -n if m.get("detrazione") else n


def _quantita_misura(m: dict[str, Any]) -> Decimal | None:
    try:
        n = prodotto(m)
    except ValueError:
        return None
    if n is None:
        return None
    return arrotonda(n, max(_decimali(d(m.get("quantita"))), 2) if m.get("quantita") else 2)


def arrotonda(n: Decimal, decimali: int) -> Decimal:
    from decimal import ROUND_HALF_UP

    return n.quantize(Decimal(1).scaleb(-decimali), ROUND_HALF_UP)


def fattore(pdf: Decimal | None, calcolato: Decimal | None) -> int | None:
    """10, 100 o 1000 se i due valori differiscono di quel fattore: una virgola spostata."""
    if not pdf or not calcolato or (pdf < 0) != (calcolato < 0):
        return None
    r = pdf / calcolato
    r = r if r > 1 else 1 / r
    return next((k for k in (10, 100, 1000) if abs(r / k - 1) < Decimal("0.006")), None)


def _q(v: Decimal | None) -> str:
    return "manca" if v is None else euro(v, max(2, min(_decimali(v), 5)))


def verifica(dati: dict[str, Any]) -> dict[str, Any]:
    """Rifà i conti. Per ogni voce quantità e importo calcolati e le segnalazioni, poi riporti e totale. Non cambia i dati.

    Le voci segnate `controllata` dall'utente restano segnalate ma non contano fra le dubbie."""
    segnalazioni: list[dict[str, Any]] = []
    conti: list[dict[str, Any]] = []
    elenco = dati.get("tipo") == ELENCO
    per_codice: dict[str, tuple[Decimal | None, str, dict]] = {}
    numero_prima: int | None = None

    def nota(gravita: str, controllo: str, messaggio: str, v: dict | None = None, riga: int | None = None, pagina: int | None = None, y: float | None = None,
             pdf: Decimal | None = None, calcolato: Decimal | None = None) -> None:  # fmt: skip
        segnalazioni.append({"gravita": gravita, "controllo": controllo, "messaggio": messaggio, "voce_id": v["id"] if v else None, "voce": _nome(v) if v else None, "riga": riga,
                             "pagina": pagina or (v or {}).get("pagina"), "y": y if y is not None else (v or {}).get("y0"), "nel_pdf": testo(pdf), "calcolato": testo(calcolato),
                             "controllata": bool(v and v.get("controllata"))})  # fmt: skip

    def confronta(controllo: str, cosa: str, pdf: Decimal, calcolato: Decimal, passo: Decimal, v: dict, riga: int | None = None, m: dict | None = None) -> None:
        if pdf == calcolato:
            return
        k = fattore(pdf, calcolato)
        dove = {"pagina": (m or {}).get("pagina") or (v["pagina_fine"] if controllo != "misura" else None), "y": (m or {}).get("y0")}
        testo_ = f"{cosa}: nel PDF {_q(pdf)}, il conto dà {_q(calcolato)}"
        if k:
            nota(K.ERRORE, "fattore", f"{testo_}. Sembra una virgola spostata (fattore {k})", v, riga, pdf=pdf, calcolato=calcolato, **dove)
        elif abs(pdf - calcolato) <= passo:
            nota(K.NOTA, "arrotondamento", f"{testo_}: differenza da arrotondamento", v, riga, pdf=pdf, calcolato=calcolato, **dove)
        else:
            nota(K.ERRORE, controllo, testo_, v, riga, pdf=pdf, calcolato=calcolato, **dove)

    for v in dati["voci"]:
        try:
            q_pdf, prezzo, imp_pdf = (d(v.get(k)) for k in ("quantita", "prezzo", "importo"))
        except ValueError as e:
            raise PdfNonValido(f"Voce {_nome(v)}: {e}") from e
        parziali: list[Decimal | None] = []
        for i, m in enumerate(v.get("misure") or [], 1):
            stampata = d(m.get("quantita"))
            try:
                n = prodotto(m)
            except ValueError as e:
                nota(K.ERRORE, "misura", f"Riga {i} delle misure: {e}", v, i, m.get("pagina"), m.get("y0"))
                n = None
            decimali = max(_decimali(stampata), 2) if stampata is not None else 2
            calcolata = arrotonda(n, decimali) if n is not None else None
            if m.get("illeggibile"):
                nota(K.ERRORE, "illeggibile", f"Riga {i} delle misure, {m['illeggibile']}", v, i, m.get("pagina"), m.get("y0"))
            if stampata is not None and calcolata is not None:
                confronta("misura", f"Riga {i} delle misure", stampata, calcolata, Decimal(1).scaleb(-decimali), v, i, m)
            if m.get("solo_quantita"):
                nota(K.NOTA, "senza_misure", f"Riga {i}: nel PDF c'è solo la quantità, senza dimensioni", v, i, m.get("pagina"), m.get("y0"))
            parziali.append(calcolata)
        righe = [x for x in parziali if x is not None]
        q = somma(righe) if righe else q_pdf
        if righe and q_pdf is not None:
            confronta("somma", "Somma delle misure", q_pdf, q, Decimal(1).scaleb(-_decimali(q_pdf)) * max(1, len(righe) // 4), v)
        for p in v.get("parziali") or []:
            segno = {"positivi": 1, "negativi": -1}.get(next((w for w in p["testo"].split() if w in ("positivi", "negativi")), ""), 0)
            if segno and (s := somma(x for x in righe if x * segno > 0)) != d(p["quantita"]) and abs(abs(s) - abs(d(p["quantita"]))) > Decimal("0.02"):
                nota(K.AVVISO, "parziale", f"«{p['testo']}»: nel PDF {_q(d(p['quantita']))}, la somma delle righe è {_q(s)}", v, pagina=p["pagina"], pdf=d(p["quantita"]), calcolato=s)
        importo = None if q is None or prezzo is None else cent(q * prezzo / 100 if v["um"].strip() == "%" else q * prezzo)
        if imp_pdf is not None and importo is not None:
            confronta("importo", "Importo", imp_pdf, importo, Decimal("0.01"), v)
        if prezzo is None:
            nota(K.ERRORE, "prezzo", "Manca il prezzo unitario", v)
        if not elenco:
            if q is None:
                nota(K.ERRORE, "quantita", "Mancano la quantità e le misure", v)
            if imp_pdf is None and importo is not None:
                nota(K.AVVISO, "importo_assente", f"Nel PDF non leggo l'importo: il conto dà {_q(importo)}", v, calcolato=importo)
            if q is not None and q < 0:
                nota(K.AVVISO, "negativa", f"La quantità è negativa ({_q(q)})", v)
        if not v["descrizione"].strip():
            nota(K.ERRORE, "descrizione", "Manca la descrizione", v)
        elif re.match(r"[a-zà-ù]{2}", v["descrizione"]):
            nota(K.AVVISO, "descrizione", f"La descrizione comincia a metà frase («{v['descrizione'][:40]}…»): l'inizio può essere finito nella categoria", v)
        if not v["um"].strip():
            nota(K.AVVISO, "um", "Manca l'unità di misura", v)
        elif not _UM.match(_norma(v["um"].replace("%", "").replace("²", "2").replace("³", "3")) or "%"):
            nota(K.AVVISO, "um", f"Unità di misura insolita: «{v['um']}»", v)
        if float(v.get("certezza") or 100) < CERTEZZA:
            nota(K.AVVISO, "lettura", f"Numeri letti con poca certezza dalla scansione ({v['certezza']:.0f}%): confrontali con la pagina", v)
        if v["codice"]:
            chiave = re.sub(r"\s", "", v["codice"]).upper()
            if chiave in per_codice:
                p0, um0, v0 = per_codice[chiave]
                if None not in (p0, prezzo) and p0 != prezzo:
                    k = fattore(p0, prezzo)
                    nota(K.ERRORE, "prezzo_diverso", f"Stesso codice della voce {_nome(v0)} con un altro prezzo: {_q(p0)} e {_q(prezzo)}" + (f" (fattore {k})" if k else ""), v, pdf=prezzo, calcolato=p0)
                if um0 and v["um"] and _norma(um0) != _norma(v["um"]):
                    nota(K.AVVISO, "um_diversa", f"Stesso codice della voce {_nome(v0)} con un'altra unità di misura: {um0} e {v['um']}", v)
            else:
                per_codice[chiave] = (prezzo, v["um"], v)
        n = re.match(r"\d+", v["numero"] or "")
        if n:
            n = int(n[0])
            if numero_prima is not None and n != numero_prima + 1 and not (n == 1):
                mancano = f"manca la voce {numero_prima + 1}" if n == numero_prima + 2 else f"dalla {numero_prima} si passa alla {n}"
                nota(K.AVVISO, "numerazione", f"La numerazione non è continua: {mancano}", v)
            numero_prima = n
        conti.append({"id": v["id"], "misure": [testo(x) for x in parziali], "quantita": testo(q), "importo": testo(importo)})

    letti = [d(v.get("importo")) for v in dati["voci"]]
    calcolati = [d(c["importo"]) for c in conti]
    totale, letto = somma(calcolati), somma(letti)
    if not elenco:
        _riporti(dati, letti, nota)
        _totali(dati, letti, nota)
    totale_pdf = d(dati.get("totale_pdf"))
    differenza = totale - totale_pdf if totale_pdf is not None else None
    if elenco:
        messaggio = f"Elenco prezzi con {len(dati['voci'])} voci: non ha quantità, quindi non c'è un totale"
    elif totale_pdf is None:
        messaggio = f"Nel PDF non trovo un totale. Il conto di AURA dà {euro(totale)} €: scrivi il totale del PDF per confrontarlo"
        nota(K.AVVISO, "totale", messaggio)
    elif differenza:
        messaggio = f"Il totale del PDF è {euro(totale_pdf)} €, il conto di AURA dà {euro(totale)} €: {euro(abs(differenza))} € in {'più' if differenza > 0 else 'meno'}"
        nota(K.ERRORE, "totale", messaggio, pdf=totale_pdf, calcolato=totale)
    else:
        messaggio = f"Il totale coincide con quello del PDF: {euro(totale)} €"
    ordine = sorted(segnalazioni, key=lambda a: K.GRAVITA.index(a["gravita"]))
    dubbie = {a["voce_id"] for a in segnalazioni if a["voce_id"] and a["gravita"] != K.NOTA and not a["controllata"]}
    return {"voci": conti, "segnalazioni": ordine[: K.MASSIMO], "conteggi": K.riepilogo(ordine), "dubbie": [v["id"] for v in dati["voci"] if v["id"] in dubbie],
            "totale": None if elenco else testo(totale), "somma_importi_pdf": None if elenco else testo(letto), "totale_pdf": testo(totale_pdf), "differenza": testo(differenza),
            "messaggio": messaggio, "uguale": differenza == 0 if differenza is not None else None}  # fmt: skip


def _riporti(dati: dict[str, Any], letti: list[Decimal | None], nota: Callable) -> None:
    """Il progressivo stampato in fondo e in testa alle pagine contro la somma degli importi letti fin lì. Uno scarto si dice una volta."""
    scarto = ZERO
    for r in dati.get("riporti") or []:
        fino = r["pagina"] if r["verso"] == "a_riportare" else r["pagina"] - 1
        progressivo = somma(x for v, x in zip(dati["voci"], letti, strict=True) if v["pagina_fine"] <= fino)
        stampato = d(r["importo"])
        nuovo = stampato - progressivo
        if nuovo != scarto:
            nota(K.ERRORE, "riporto", f"{'A riportare' if r['verso'] == 'a_riportare' else 'Riporto'}: nel PDF {_q(stampato)}, gli importi letti fin lì sommano {_q(progressivo)}. "
                 "Controlla le voci di questa pagina: può mancarne una", None, None, r["pagina"], r["y"], stampato, progressivo)  # fmt: skip
            scarto = nuovo


def _totali(dati: dict[str, Any], letti: list[Decimal | None], nota: Callable) -> None:
    """Ogni totale stampato deve essere la somma di tutte le voci fin lì, o di quelle di una categoria, o di altri totali."""
    voci = list(zip(dati["voci"], letti, strict=True))
    somme = {somma(x for _, x in voci)}
    for c in Counter(v["categoria"] for v, _ in voci):
        somme.add(somma(x for v, x in voci if v["categoria"] == c))
        pezzi = c.split(" – ")
        for i in range(1, len(pezzi)):
            capo = " – ".join(pezzi[:i])
            somme.add(somma(x for v, x in voci if v["categoria"] == capo or v["categoria"].startswith(capo + " – ")))
    precedenti: list[Decimal] = []
    progressivo = ZERO
    for _, x in voci:
        progressivo += x or ZERO
        somme.add(progressivo)
    principale = d(dati.get("totale_pdf"))
    for t in dati.get("totali") or []:
        n = d(t["importo"])
        if n != principale and n not in somme and n not in {somma(precedenti[i:]) for i in range(len(precedenti))}:
            vicino = min(somme, key=lambda s: abs(s - n))
            nota(K.AVVISO, "totale_parziale", f"«{t['testo'][:80]}» {_q(n)}: nessun gruppo di voci lette dà questa somma (la più vicina è {_q(vicino)})", None, None, t["pagina"], t["y"], n, vicino)
        precedenti.append(n)


# --------------------------------------------------------------------------- dalla lettura al computo


def dubbi(esito: dict[str, Any]) -> dict[str, str]:
    """{id della voce: che cosa non torna}, per il segno «da verificare»."""
    fuori: dict[str, list[str]] = {}
    for a in esito["segnalazioni"]:
        if a["voce_id"] and a["gravita"] != K.NOTA and not a["controllata"]:
            fuori.setdefault(a["voce_id"], []).append(a["messaggio"])
    return {k: "; ".join(v)[:500] for k, v in fuori.items()}


def per_bozza(dati: dict[str, Any], esito: dict[str, Any], del_prezzario: Callable[[str, str], tuple[int, Decimal | None, bool] | None] | None = None) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Le voci per un computo in preparazione. [del_prezzario]: (id, prezzo, stessa unità di misura) della voce con quel codice, data l'unità nel PDF.

    Una voce si lega al prezzario solo se codice, prezzo e unità coincidono: così il totale resta quello del PDF. Se il codice c'è ma il
    prezzo è un altro resta una voce fuori prezzario, con il prezzo del PDF e il segno «da verificare»."""
    motivi, fuori, conti = dubbi(esito), [], {"legate": 0, "prezzo_diverso": 0, "fuori_prezzario": 0}
    for v in dati["voci"]:
        prezzo, codice, motivo = d(v["prezzo"]), v["codice"], motivi.get(v["id"], "")
        x = {"voce_id": None, "categoria": v["categoria"] or None, "misure": [
            {k: m[k] for k in ("descrizione", *FATTORI) if m.get(k)} | ({"detrazione": True} if m.get("detrazione") else {}) for m in v["misure"]]}  # fmt: skip
        if not v["misure"]:
            x["quantita"] = v["quantita"]
        trovata = del_prezzario(codice, v["um"]) if del_prezzario and codice else None
        if trovata and prezzo is not None and trovata[1] == prezzo and trovata[2]:
            x["voce_id"] = trovata[0]
            conti["legate"] += 1
        else:
            if trovata:
                conti["prezzo_diverso"] += 1
                perche = f"nel prezzario il prezzo di {codice} è {_q(trovata[1])}, nel PDF {_q(prezzo)}" if trovata[1] != prezzo else f"nel prezzario {codice} ha un'altra unità di misura"
                motivo = "; ".join(t for t in (motivo, perche) if t)[:500]
                codice = f"{codice[:74]} (PDF)"
            else:
                conti["fuori_prezzario"] += 1
            x |= {"codice": codice[:80], "descrizione": v["descrizione"] or "Descrizione non letta nel PDF", "um": v["um"], "prezzo": testo(prezzo)}
        if motivo:
            x |= {"da_verificare": True, "motivo": motivo}
        fuori.append(x)
    return fuori, conti


def nota(nome_file: str, esito: dict[str, Any], totale: Decimal | None) -> str:
    """Da dove viene il computo e quanto si scosta dal PDF: resta scritto con il computo."""
    n = len(esito["dubbie"])
    parti = [f"Letto dal PDF «{nome_file}».", esito["messaggio"] + "."]
    if totale is not None and testo(totale) != esito["totale"]:
        parti.append(f"Il computo salvato dà {euro(totale)} €: AURA arrotonda ogni misura a due decimali.")
    if n:
        parti.append(f"Voci che non tornavano al momento della conferma: {n}.")
    return " ".join(parti)
