"""M7 – Esame di polizze e fideiussioni (31/12/2026, progettazione/aura_garanzie.md).

1. [leggi_pagine]: testo pagina per pagina; le pagine senza testo si leggono con Tesseract (common/contabilita/ocr.py) o, se manca, con il RAG dell'ente.
2. [estrai]: il modello interno trova i dati e le frasi, una domanda per volta. Ogni frase si cerca nel testo (common/citazioni.py): se non c'è si scarta.
   Senza modello restano le ricerche in Python, e il resto è «da controllare».
3. [valuta]: le regole in Python danno il colore di ogni punto. Mai verde senza una frase trovata nel documento.

AURA non accerta che il garante sia autorizzato, che la polizza sia autentica né che la firma sia valida.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from common.citazioni import SEZIONE_DIVERSA, TOLLERANZA, VERIFICATA, Citazione, Fonte, Verificatore
from common.contabilita.fattura_pdf import _DATA, _IMPORTO, _data
from common.contabilita.numeri import d as numero
from common.contratti.cig import cig_valido
from common.garanzie import modelli as M
from common.garanzie import norme as N
from common.garanzie.calcolo import Dovuto, Posizione, euro

log = logging.getLogger("common.garanzie.esame")

MASSIMO_PAGINE, MASSIMO_OCR = 40, 25
MASSIMO_BRANI = 9000  # caratteri per domanda: il modello interno è piccolo
MASSIMO_PERIODO = 500
TEMPO_MODELLO = 240.0
VERDE, GIALLO, ROSSO, DA_CONTROLLARE = "verde", "giallo", "rosso", "da_controllare"


class PdfNonLeggibile(ValueError):
    pass


# --------------------------------------------------------------------------- testo


@dataclass
class Testo:
    pagine: list[str] = field(default_factory=list)
    da_immagine: list[int] = field(default_factory=list)  # lette con l'OCR
    non_lette: list[int] = field(default_factory=list)
    totale: int = 0

    @property
    def leggibile(self) -> bool:
        return sum(_lettere(p) for p in self.pagine) >= 200

    def vista(self) -> dict[str, Any]:
        return {"pagine": self.totale, "da_immagine": self.da_immagine, "non_lette": self.non_lette, "leggibile": self.leggibile}


def _lettere(t: str) -> int:
    return len(re.sub(r"[\W\d_]", "", t))


def _pagine_pdf(pdf: bytes) -> tuple[list[str], int]:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        r = PdfReader(io.BytesIO(pdf))
        if r.is_encrypted and not r.decrypt(""):
            raise PdfNonLeggibile("Il PDF è protetto da password")
        return [p.extract_text() or "" for p in r.pages[:MASSIMO_PAGINE]], len(r.pages)
    except PdfNonLeggibile:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError, NotImplementedError) as e:
        raise PdfNonLeggibile("Il PDF è danneggiato o non si legge") from e


async def leggi_pagine(pdf: bytes, rag: Callable[[], Awaitable[list[str]]] | None = None) -> Testo:
    """[rag]: legge tutte le pagine con il RAG dell'ente, se Tesseract non c'è."""
    from common.contabilita import ocr

    pagine, totale = await asyncio.to_thread(_pagine_pdf, pdf)
    t = Testo(pagine, totale=totale)
    vuote = [n for n, p in enumerate(pagine, 1) if _lettere(p) < 40]
    if vuote:
        parole = await asyncio.to_thread(ocr.parole_pdf, pdf, vuote[:MASSIMO_OCR]) or []
        for n in vuote[:MASSIMO_OCR]:
            pagine[n - 1] = ocr.testo([x for x in parole if x.pagina == n]) or pagine[n - 1]
        if rag is not None and not any(_lettere(pagine[n - 1]) >= 40 for n in vuote):
            try:
                lette = await rag()
            except Exception as e:  # noqa: BLE001 - è un ripiego: le pagine restano non lette
                log.info("Pagine non lette dal RAG: %s", e)
                lette = []
            if len(lette) == totale:
                for n in vuote:
                    pagine[n - 1] = lette[n - 1]
        t.da_immagine = [n for n in vuote if _lettere(pagine[n - 1]) >= 40]
        t.non_lette = [n for n in vuote if n not in t.da_immagine]
    t.non_lette += list(range(len(pagine) + 1, totale + 1))
    return t


# --------------------------------------------------------------------------- frasi


@dataclass(frozen=True)
class Frase:
    testo: str
    pagina: int
    origine: str  # "modello" o "regole"


class Documento:
    def __init__(self, pagine: list[str]):
        self.pagine = [unicodedata.normalize("NFC", p) for p in pagine]
        self.verificatore = Verificatore({"g": Fonte("g", "garanzia", {n: p for n, p in enumerate(self.pagine, 1) if p.strip()}, completa=True)})

    def cita(self, frase: Any, pagina: Any) -> Frase | None:
        """La frase del modello com'è nel documento, con la pagina vera; None se non c'è."""
        f = " ".join(str(frase or "").split()).strip(" «»\"“”")
        if not f:
            return None
        try:
            n = int(pagina)
        except (TypeError, ValueError):
            n = 1
        r = self.verificatore.verifica(Citazione(0, "", "garanzia", n, None, f))
        if r["esito"] not in (VERIFICATA, TOLLERANZA, SEZIONE_DIVERSA):
            return None
        return Frase(" ".join(r["estratto"].split()), r["sezione_trovata"] or n, "modello")

    def periodi(self, tema: re.Pattern) -> Iterator[Frase]:
        """I periodi del documento che parlano di un tema."""
        for n, p in enumerate(self.pagine, 1):
            fine = -1
            for m in tema.finditer(p):
                if m.start() < fine:
                    continue
                a, fine = self._estremi(p, m.start(), m.end())
                yield Frase(" ".join(p[a:fine].split()), n, "regole")

    @staticmethod
    def _estremi(p: str, inizio: int, fine: int) -> tuple[int, int]:
        # un periodo finisce con «. » o «;» prima di una maiuscola, o con una riga vuota: «art. 1944» e «D.Lgs. 36» non lo chiudono
        tagli = [m.end() for m in re.finditer(r"(?<!\bart)(?<!\bartt)(?<!\bn)(?<!\bc)(?<!\bLgs)(?<!\bco)[.;:]\s+(?=[A-ZÈ«\d(])|\n\s*\n", p)]
        a = max([x for x in tagli if x <= inizio], default=0)
        b = min([x for x in tagli if x >= fine], default=len(p))
        return max(a, inizio - MASSIMO_PERIODO), min(b, fine + MASSIMO_PERIODO)

    def periodo_di(self, f: Frase) -> Frase:
        """La frase citata allargata al suo periodo: una negazione subito prima cambia tutto."""
        primo = re.compile(r"\s+".join(re.escape(x) for x in f.testo.split()[:6]), re.IGNORECASE)
        m = primo.search(self.pagine[f.pagina - 1])
        if not m:
            return f
        p = self.pagine[f.pagina - 1]
        a, b = self._estremi(p, m.start(), min(len(p), m.start() + len(f.testo)))
        return Frase(" ".join(p[a:b].split()), f.pagina, f.origine)

    def brani(self, tema: re.Pattern | None) -> str:
        """I brani da dare al modello: intorno al tema o, se non si trova, dall'inizio del documento."""
        pezzi, conto = [], 0
        for n, p in enumerate(self.pagine, 1):
            if tema is None:
                scelti = [p]
            else:
                tratti: list[list[int]] = []
                for m in tema.finditer(p):
                    a, b = max(0, m.start() - 700), min(len(p), m.end() + 700)
                    if tratti and a <= tratti[-1][1]:
                        tratti[-1][1] = b
                    else:
                        tratti.append([a, b])
                scelti = [p[a:b] for a, b in tratti]
            for x in scelti:
                if x.strip() and conto < MASSIMO_BRANI:
                    x = x[: MASSIMO_BRANI - conto]
                    conto += len(x)
                    pezzi.append(f"[Pagina {n}]\n{x.strip()}")
        return "\n\n".join(pezzi) if pezzi or tema is None else self.brani(None)


# --------------------------------------------------------------------------- dati della garanzia

CAMPI = {
    "garante": "Garante", "numero": "Numero", "contraente": "Contraente", "beneficiario": "Beneficiario", "oggetto": "Oggetto", "importo": "Importo garantito",
    "decorrenza": "Decorrenza", "scadenza": "Scadenza", "massimale_rct": "Massimale RCT",
}  # fmt: skip
_DOMANDE = (
    (("garante", "numero", "contraente", "beneficiario"),
     "chi è il garante (banca o compagnia che emette), qual è il numero della polizza o fideiussione, chi è il contraente (impresa) e chi è il beneficiario (stazione appaltante)?",
     re.compile(r"garante|compagnia|banca|polizza\s+n|fideiussione\s+n|numero|contraente|beneficiari|stazione\s+appaltante|ente\s+garantito", re.IGNORECASE)),
    (("oggetto", "importo", "decorrenza", "scadenza"),
     "qual è l'oggetto dell'appalto garantito, qual è l'importo garantito o la somma assicurata (non il premio), da quando decorre e quando scade la garanzia? Se vale fino al "
     "collaudo, in `scadenza` metti valore null e la frase che lo dice.",
     re.compile(r"oggetto|lavori|servizi|appalto|(?:somma|importo|capitale)\s+(?:garantit|assicurat)|massimale|decorren|effetto|scaden|dalle\s+ore|validit|collaudo", re.IGNORECASE)),
)  # fmt: skip
_voce = {"type": "object", "properties": {"valore": {"type": ["string", "null"]}, "frase": {"type": ["string", "null"]}, "pagina": {"type": ["integer", "null"]}},
         "required": ["valore", "frase", "pagina"]}  # fmt: skip
_CERCA = {  # senza modello, o dove il modello non ha trovato
    "numero": re.compile(r"(?:polizza|fideiussione|garanzia|cauzione)(?:\s+\w+){0,2}\s+(?:n(?:umero|r|\.|°|º)?[.°º]?)\s*:?\s*([A-Z0-9][A-Z0-9/.\-]{3,30})", re.IGNORECASE),
    "importo": re.compile(r"(?:somma|importo|capitale)\s+(?:massim\w+\s+)?(?:complessiv\w+\s+)?(?:garantit\w|assicurat\w)\D{0,60}?(" + _IMPORTO + ")", re.IGNORECASE),
    "massimale_rct": re.compile(r"(?:massimale|responsabilit\w+\s+civile|R\.?C\.?T\.?)\D{0,80}?(" + _IMPORTO + ")", re.IGNORECASE),
    "decorrenza": re.compile(r"(?:decorrenza|decorre\s+dal|effetto\s+dal|dalle\s+ore\s+\d+(?:[:.]\d+)?\s+del)[^\d\n]{0,30}(?:" + _DATA + ")", re.IGNORECASE),
    "scadenza": re.compile(r"(?:scadenza|scade\s+il|fino\s+al(?:le\s+ore\s+\d+(?:[:.]\d+)?\s+del)?|alle\s+ore\s+\d+(?:[:.]\d+)?\s+del)[^\d\n]{0,30}(?:" + _DATA + ")", re.IGNORECASE),
    "beneficiario": re.compile(r"(?:beneficiari\w|stazione\s+appaltante|ente\s+garantito)\s*:\s*([^\n]{4,150})", re.IGNORECASE),
    "garante": re.compile(r"(?:garante|compagnia|banca)\s*:\s*([^\n]{4,150})", re.IGNORECASE),
    "contraente": re.compile(r"contraente\s*:\s*([^\n]{4,150})", re.IGNORECASE),
    "oggetto": re.compile(r"oggetto(?:\s+dell['’]appalto)?\s*:\s*([^\n]{4,300})", re.IGNORECASE),
}  # fmt: skip
_FINO_AL_COLLAUDO = re.compile(r"(?:fino|sino|cessa|valid|efficac)[^.;]{0,200}(?:certificato\s+di\s+(?:collaudo|regolare\s+esecuzione)|collaudo\s+provvisorio|verifica\s+di\s+conformit)", re.IGNORECASE)


def _importi(t: str) -> list[Decimal]:
    out = []
    for m in re.finditer(_IMPORTO, t):
        try:
            if (v := numero(re.sub(r"[\s']", "", m.group()))) is not None:
                out.append(abs(v))
        except ValueError:
            continue
    out += [Decimal(m.group().replace(".", "")) for m in re.finditer(r"(?<![\d.,])\d{1,3}(?:\.\d{3})+(?![\d.]|,\d)", t)]
    return out


def _date(t: str) -> list[date]:
    return [g for m in re.finditer(_DATA, t, re.IGNORECASE) if (g := _data(m.groups()))]


def _converti(campo: str, valore: Any, frase: str) -> Any:
    """Il valore solo se sta nella frase trovata nel documento."""
    v = " ".join(str(valore or "").split())
    if not v:
        return None
    if campo in ("importo", "massimale_rct"):
        voluti = _importi(v) or ([Decimal(re.sub(r"\D", "", v))] if re.fullmatch(r"\D*\d+\D*", v) else [])
        return next((x for x in voluti if x in _importi(frase)), None)
    if campo in ("decorrenza", "scadenza"):
        try:
            g = date.fromisoformat(v[:10])
        except ValueError:
            g = next(iter(_date(v)), None)
        return g if g in _date(frase) else None
    return v[:255] if _semplice(v) in _semplice(frase) else None


def _semplice(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


async def _chiedi(llm: Any, domanda: str, testo: str, schema: dict[str, Any]) -> dict[str, Any] | None:
    from common.llm import testo_prompt
    from common.registro_ia import contesto_ia
    from common.riservatezza.instradamento import con_livello
    from common.riservatezza.uscite import RISERVATO

    if llm is None:
        return None
    try:
        with contesto_ia(funzione="garanzie"), con_livello(RISERVATO):  # solo il modello interno: nomi e dati delle imprese
            return await asyncio.wait_for(llm.dati_json(testo_prompt("garanzia_sistema"), testo_prompt("garanzia_utente", domanda=domanda, testo=testo), schema), TEMPO_MODELLO)
    except Exception as e:  # noqa: BLE001 - il modello è un aiuto: ciò che manca resta da controllare
        log.info("Esame della garanzia, domanda senza risposta: %s", type(e).__name__)
        return None


async def dati(doc: Documento, llm: Any) -> tuple[dict[str, dict[str, Any]], int]:
    """({campo: {valore, frase, pagina, origine}}, domande senza risposta). Si tengono solo i valori che stanno in una frase del documento."""
    out: dict[str, dict[str, Any]] = {}
    mute = 0
    for campi, domanda, tema in _DOMANDE:
        r = await _chiedi(llm, domanda, doc.brani(tema), {"type": "object", "properties": {c: _voce for c in campi}, "required": list(campi)})
        mute += r is None
        for c in campi:
            x = (r or {}).get(c)
            if isinstance(x, dict) and (f := doc.cita(x.get("frase"), x.get("pagina"))) and (v := _converti(c, x.get("valore"), f.testo)) is not None:
                out[c] = {"valore": v, "frase": f.testo, "pagina": f.pagina, "origine": "modello"}
    for c, cerca in _CERCA.items():
        if c in out:
            continue
        for n, p in enumerate(doc.pagine, 1):
            m = cerca.search(p)
            if not m:
                continue
            v = next(iter(_date(m.group())), None) if c in ("decorrenza", "scadenza") else next(iter(_importi(m.group(1))), None) if c in ("importo", "massimale_rct") else " ".join(m.group(1).split()).rstrip(".,;-" if c == "numero" else ",;-")
            if v is not None and v != "" and (c != "numero" or any(x.isdigit() for x in v)):
                out[c] = {"valore": v, "frase": " ".join(m.group().split())[:400], "pagina": n, "origine": "regole"}
                break
    if "scadenza" not in out and (f := next(doc.periodi(_FINO_AL_COLLAUDO), None)):
        out["scadenza"] = {"valore": None, "frase": f.testo, "pagina": f.pagina, "origine": "regole", "fino_al_collaudo": True}
    return out, mute


# --------------------------------------------------------------------------- clausole

OK, CONTRARIA, INCERTA = "ok", "contraria", "incerta"
_NEGA_RINUNCIA = re.compile(r"\bnon\s+(?:\w+\s+){0,3}rinunc|\bsenza\s+(?:\w+\s+){0,2}rinunc|\besclus\w+\s+(?:la\s+)?rinunc", re.IGNORECASE)
_PAROLE_GIORNI = {"quindici": 15, "trenta": 30, "sessanta": 60, "dieci": 10, "venti": 20, "quarantacinque": 45, "novanta": 90}


def _escussione(t: str, _tipo: str) -> str:
    if _NEGA_RINUNCIA.search(t) or re.search(r"(?:conserva|mantiene|spetta|salvo|fatto\s+salvo)[^.;]{0,60}beneficio[^.;]{0,40}escussione", t, re.IGNORECASE):
        return CONTRARIA
    return OK if re.search(r"rinunc", t, re.IGNORECASE) else INCERTA


def _art1957(t: str, _tipo: str) -> str:
    if _NEGA_RINUNCIA.search(t):
        return CONTRARIA
    secondo = re.search(r"1957\W{0,6}(?:co(?:mma)?|c)?\W{0,3}(?:secondo|2|II)\b|(?:secondo\s+comma|comma\s+(?:2|secondo)|c\.\s*2|2°\s*comma)[^.;]{0,40}1957", t, re.IGNORECASE)
    return OK if re.search(r"rinunc", t, re.IGNORECASE) and secondo else INCERTA


def _giorni(t: str) -> list[int]:
    trovati = [int(m.group(1)) for m in re.finditer(r"\b(\d{1,3})\s*(?:\([a-z]+\)\s*)?(?:giorni|gg)", t, re.IGNORECASE)]
    return trovati + [n for p, n in _PAROLE_GIORNI.items() if re.search(rf"\b{p}\s*(?:\(\d+\)\s*)?giorni", t, re.IGNORECASE)]


def _pagamento(t: str, tipo: str) -> str:
    massimo = N.GIORNI_PAGAMENTO_118 if tipo in (M.BUON_ADEMPIMENTO, M.RISOLUZIONE) else N.GIORNI_PAGAMENTO
    if re.search(r"previ[oa]\s+(?:\w+\s+){0,3}(?:accertament|dimostrazion|prov|sentenz)|(?:documentat|motivat)a\s+richiesta|richiesta\s+(?:\w+\s+){0,2}(?:documentat|motivat)a", t, re.IGNORECASE):
        return CONTRARIA
    giorni = _giorni(t)
    if giorni and min(giorni) > massimo:
        return CONTRARIA
    return OK if giorni and re.search(r"semplice\s+richiesta(?:\s+scritta)?|prima\s+richiesta", t, re.IGNORECASE) else INCERTA


@dataclass(frozen=True)
class Clausola:
    codice: str
    titolo: str
    tema: re.Pattern  # quali periodi ne parlano
    giudica: Callable[[str, str], str]
    domanda: str
    chiedi: str  # che cosa chiedere al garante se manca o è contraria


CLAUSOLE = (
    Clausola("escussione", "Rinuncia alla preventiva escussione (art. 1944 c.c.)", re.compile(r"\b1944\b|(?:preventiva|beneficio\s+d(?:ella|i))\s+(?:preventiva\s+)?escussione", re.IGNORECASE),
             _escussione, "il garante rinuncia al beneficio della preventiva escussione del debitore principale (art. 1944 del codice civile)? Riporta la frase che ne parla, anche se dice il contrario.",
             "inserire la rinuncia espressa al beneficio della preventiva escussione del debitore principale (art. 1944 c.c.)"),
    Clausola("art1957", "Rinuncia all'eccezione dell'art. 1957, secondo comma, c.c.", re.compile(r"\b1957\b"), _art1957,
             "il garante rinuncia all'eccezione dell'articolo 1957, secondo comma, del codice civile? Riporta la frase che ne parla, anche se dice il contrario.",
             "inserire la rinuncia espressa all'eccezione di cui all'art. 1957, secondo comma, c.c."),
    Clausola("pagamento", "Pagamento a semplice richiesta scritta entro 15 giorni",
             re.compile(r"(?:semplice|prima)\s+richiesta|richiesta\s+(?:scritta|\w+ta)[^.;]{0,80}(?:giorni|gg)|(?:giorni|gg)[^.;]{0,100}richiesta|pag\w+[^.;]{0,120}(?:entro|giorni)[^.;]{0,120}(?:richiesta|escussione)", re.IGNORECASE),
             _pagamento, "entro quanti giorni il garante paga e a quale condizione (semplice richiesta scritta della stazione appaltante)? Riporta la frase che lo dice.",
             "prevedere l'operatività della garanzia entro quindici giorni, a semplice richiesta scritta della stazione appaltante"),
)  # fmt: skip
_LIMITI = (
    ("Il mancato pagamento del premio toglie o sospende la garanzia", re.compile(r"mancat\w+\s+pagament\w+\s+(?:\w+\s+){0,3}premi\w*", re.IGNORECASE), re.compile(r"sospe|inefficac|decad|risol|cess|non\s+(?:è|sarà)\s+(?:operant|efficac|valid)|privo", re.IGNORECASE)),
    ("Termine di decadenza per chiedere il pagamento", re.compile(r"\ba\s+pena\s+di\s+decadenza|decad\w+\s+(?:dal|da\s+ogni)\s+diritt", re.IGNORECASE), None),
    ("Franchigia o scoperto", re.compile(r"\bfranchigi|\bscopert\w+\s+(?:del|pari|a\s+carico)", re.IGNORECASE), None),
    ("Efficacia legata a una condizione", re.compile(r"(?:efficacia|operativit\w+)[^.;]{0,60}(?:subordinat|condizionat)", re.IGNORECASE), None),
    ("Esclusioni dalla copertura", re.compile(r"(?:garanzia|copertura|assicurazione)\s+non\s+(?:copre|comprende|opera)|(?:sono|restano)\s+esclus\w+\s+(?:dalla|le|i)\b", re.IGNORECASE), None),
    ("Facoltà di recesso del garante", re.compile(r"(?:garante|compagnia|societ\w+)[^.;]{0,60}(?:può|potrà|facolt\w+\s+di)\s+recedere|diritto\s+di\s+recesso\s+(?:del|della)\s+(?:garante|compagnia)", re.IGNORECASE), None),
)  # fmt: skip
_NON_OPPONIBILE = re.compile(r"non\s+(?:\w+\s+){0,4}oppo|non\s+opponibil|in\s+nessun\s+caso\s+(?:\w+\s+){0,4}oppo|senza\s+(?:alcuna\s+)?franchigi|non\s+(?:sono\s+)?(?:previst|applicat)\w+\s+franchigi", re.IGNORECASE)
_TEMA_LIMITI = re.compile(r"esclus|decad|franchigi|scopert|sospe|premio|subordinat|condizion|recedere|recesso|limit|non\s+copre|non\s+opera", re.IGNORECASE)
_schema_frase = {"type": "object", "properties": {"frase": {"type": ["string", "null"]}, "pagina": {"type": ["integer", "null"]}}, "required": ["frase", "pagina"]}
_schema_frasi = {"type": "object", "properties": {"clausole": {"type": "array", "maxItems": 5, "items": _schema_frase}}, "required": ["clausole"]}


async def clausole(doc: Documento, llm: Any, tipo: str) -> tuple[dict[str, tuple[str | None, Frase | None]], int]:
    """({codice: (giudizio, frase)}, domande senza risposta). Un periodo contrario, ovunque sia, vince su quello favorevole."""
    out: dict[str, tuple[str | None, Frase | None]] = {}
    mute = 0
    for c in CLAUSOLE:
        r = await _chiedi(llm, c.domanda, doc.brani(c.tema), _schema_frase)
        mute += r is None
        trovate = list(doc.periodi(c.tema))
        if r and (f := doc.cita(r.get("frase"), r.get("pagina"))):
            trovate.insert(0, doc.periodo_di(f))
        giudizi = [(c.giudica(f.testo, tipo), f) for f in trovate]
        out[c.codice] = next((x for voluto in (CONTRARIA, OK, INCERTA) for x in giudizi if x[0] == voluto), (None, None))
    return out, mute


async def limiti(doc: Documento, llm: Any) -> list[tuple[str, Frase]]:
    """Clausole che possono ridurre la copertura, da leggere."""
    out, viste = [], set()
    for nome, tema, serve in _LIMITI:
        for f in doc.periodi(tema):
            if (serve is None or serve.search(f.testo)) and not _NON_OPPONIBILE.search(f.testo) and f.testo not in viste:
                viste.add(f.testo)
                out.append((nome, f))
    r = await _chiedi(llm, "quali clausole limitano la copertura per la stazione appaltante (esclusioni, franchigie, decadenze, condizioni, premio non pagato)? Al massimo 5 frasi; "
                      "nessuna se non ce ne sono.", doc.brani(_TEMA_LIMITI), _schema_frasi)  # fmt: skip
    for x in ((r or {}).get("clausole") or [])[:5]:
        f = doc.cita(x.get("frase"), x.get("pagina")) if isinstance(x, dict) else None
        if f and not _NON_OPPONIBILE.search(doc.periodo_di(f).testo) and not any(_semplice(f.testo) in _semplice(v) or _semplice(v) in _semplice(f.testo) for v in viste):
            viste.add(f.testo)
            out.append(("Indicata dal modello", f))
    return out[:12]


# --------------------------------------------------------------------------- estrazione

_TIPI_NEL_TESTO = (
    (M.ANTICIPAZIONE, r"(?:garanzia|fideiussion\w+|polizza)[^.;]{0,80}anticipazion"), (M.RATA_SALDO, r"rata\s+di\s+saldo"), (M.DECENNALE, r"(?:indennitaria|postuma)\s+decennale"),
    (M.CAR, r"contractors|\bC\.?A\.?R\.?\b|tutti\s+i\s+rischi"), (M.PROFESSIONALE, r"responsabilit\w+\s+(?:civile\s+)?professionale"),
    (M.PROVVISORIA, r"(?:garanzia|cauzione)\s+(?:fideiussoria\s+)?provvisoria"), (M.DEFINITIVA, r"(?:garanzia|cauzione)\s+(?:fideiussoria\s+)?(?:per\s+la\s+cauzione\s+)?definitiva|schema\s+tipo\s+1\.?2\b"),
)  # fmt: skip


def tipo_dal_testo(doc: Documento) -> str | None:
    """Il tipo nominato per primo nelle prime due pagine."""
    t = "\n".join(doc.pagine[:2])
    trovati = [(m.start(), tipo) for tipo, x in _TIPI_NEL_TESTO if (m := re.search(x, t, re.IGNORECASE))]
    return min(trovati)[1] if trovati else None


def schema_tipo(doc: Documento) -> tuple[str, Frase] | None:
    """Lo schema ministeriale citato nel documento; quello vigente vince."""
    for nome, num, anno, _vigente in N.SCHEMI:
        tema = re.compile(rf"(?:D\.?\s?M\.?|decreto)[^.;]{{0,120}}(?<!\d)(?:{num}\s*(?:/|del\s+|\s)[^;]{{0,30}}{anno}|{anno}[^;]{{0,20}}\b{num})(?!\d)|(?<!\d){num}\s*/\s*{anno}(?!\d)", re.IGNORECASE)
        if f := next(doc.periodi(tema), None):
            return nome, f
    return None


@dataclass
class Estratto:
    testo: Testo
    tipo: str | None = None
    tipo_ricavato: bool = False
    dati: dict[str, dict[str, Any]] = field(default_factory=dict)
    clausole: dict[str, tuple[str | None, Frase | None]] = field(default_factory=dict)
    limiti: list[tuple[str, Frase]] = field(default_factory=list)
    schema: tuple[str, Frase] | None = None
    cig: list[tuple[str, int]] = field(default_factory=list)
    mute: int = 0  # domande senza risposta del modello
    modello: str | None = None


async def estrai(testo: Testo, llm: Any, tipo: str | None) -> Estratto:
    e = Estratto(testo, tipo, modello=getattr(llm, "modello", None) if llm is not None else None)
    if not testo.leggibile:
        return e
    doc = Documento(testo.pagine)
    if not tipo:
        e.tipo, e.tipo_ricavato = tipo_dal_testo(doc), True
    e.dati, e.mute = await dati(doc, llm)
    if e.tipo is None or e.tipo in M.FIDEIUSSORIE:
        e.clausole, mute = await clausole(doc, llm, e.tipo or "")
        e.mute += mute
    e.limiti = await limiti(doc, llm)
    e.schema = schema_tipo(doc)
    for n, p in enumerate(doc.pagine, 1):
        for m in re.finditer(r"\bC\.?\s?I\.?\s?G\.?\W{0,15}([A-Z0-9]{10})\b", p, re.IGNORECASE):
            if cig_valido(m.group(1).upper()) and all(m.group(1).upper() != c for c, _ in e.cig):
                e.cig.append((m.group(1).upper(), n))
    return e


# --------------------------------------------------------------------------- giudizio


@dataclass
class Contesto:
    """Quello che AURA sa: contratto, dovuto, altre garanzie dello stesso tipo, nome dell'ente, firme trovate nel file."""

    posizione: Posizione
    ente: str
    dovuto: Dovuto | None = None
    altre: Decimal = Decimal(0)
    firme: list[Mapping[str, Any]] = field(default_factory=list)
    errore_firma: str | None = None


def _punto(codice: str, titolo: str, colore: str, esito: str, *, frase: str | None = None, pagina: int | None = None, norma: str = "", chiedi: str | None = None) -> dict[str, Any]:
    return {"codice": codice, "titolo": titolo, "colore": colore, "esito": esito, "frase": frase, "pagina": pagina, "norma": norma, "chiedi": chiedi}


def _parole(t: str) -> set[str]:
    return {x for x in _semplice(t).split() if len(x) > 3 and x not in {"della", "delle", "degli", "dell", "presso", "lavori", "servizio", "fornitura"}}


def valuta(e: Estratto, c: Contesto) -> dict[str, Any]:
    p, tipo = c.posizione, e.tipo
    fid = tipo is None or tipo in M.FIDEIUSSORIE
    punti: list[dict[str, Any]] = []
    manca = "Il documento non si legge: controllalo a mano" if not e.testo.leggibile else "Non trovato nel testo: controllalo sul documento"

    def dato(campo: str) -> tuple[Any, dict[str, Any]]:
        x = e.dati.get(campo) or {}
        return x.get("valore"), {"frase": x.get("frase"), "pagina": x.get("pagina")}

    # beneficiario
    v, f = dato("beneficiario")
    if v is None:
        punti.append(_punto("beneficiario", "Beneficiario", DA_CONTROLLARE, manca))
    else:
        nostre, sue = _parole(c.ente) or set(_semplice(c.ente).split()), set(_semplice(v).split())
        quota = len(nostre & sue) / len(nostre) if nostre else 0
        colore = VERDE if quota >= 0.75 else GIALLO if quota > 0 else ROSSO
        punti.append(_punto("beneficiario", "Beneficiario", colore, f"In polizza: {v}" + ("" if colore == VERDE else f". L'ente è {c.ente}"), **f,
                            chiedi=None if colore == VERDE else f"indicare come beneficiario {c.ente}"))  # fmt: skip
    # CIG
    giusto = next(((x, n) for x, n in e.cig if x in p.cig), None)
    if giusto:
        punti.append(_punto("cig", "CIG", VERDE, f"{giusto[0]}, quello del contratto", frase=f"CIG {giusto[0]}", pagina=giusto[1]))
    elif e.cig and p.cig:
        punti.append(_punto("cig", "CIG", ROSSO, f"In polizza {e.cig[0][0]}, nel contratto {', '.join(p.cig)}", frase=f"CIG {e.cig[0][0]}", pagina=e.cig[0][1], chiedi=f"correggere il CIG in {p.cig[0]}"))
    else:
        punti.append(_punto("cig", "CIG", DA_CONTROLLARE, "Il contratto non ha un CIG in AURA" if e.cig else manca, chiedi=f"indicare il CIG {p.cig[0]}" if p.cig and e.testo.leggibile else None))
    # oggetto
    v, f = dato("oggetto")
    if v is None or not p.titolo:
        punti.append(_punto("oggetto", "Oggetto", DA_CONTROLLARE, manca))
    else:
        nostre = _parole(p.titolo)
        quota = len(nostre & _parole(v)) / len(nostre) if nostre else 0
        punti.append(_punto("oggetto", "Oggetto", VERDE if quota >= 0.6 else GIALLO, f"In polizza: {v}" + ("" if quota >= 0.6 else f". Nel contratto: {p.titolo}"), **f,
                            chiedi=None if quota >= 0.6 else f"riportare l'oggetto del contratto: «{p.titolo}»"))  # fmt: skip
    punti.append(_importo(e, c, dato, manca))
    if c.dovuto is not None and c.dovuto.massimale_rct is not None:
        v, f = dato("massimale_rct")
        if v is None:
            punti.append(_punto("massimale", "Massimale RCT", DA_CONTROLLARE, f"{manca}. Dovuti {euro(c.dovuto.massimale_rct)}", norma=N.RCT.norma))
        else:
            basta = v >= c.dovuto.massimale_rct
            punti.append(_punto("massimale", "Massimale RCT", VERDE if basta else ROSSO, f"In polizza {euro(v)}, dovuti {euro(c.dovuto.massimale_rct)}", **f, norma=N.RCT.norma,
                                chiedi=None if basta else f"portare il massimale RCT ad almeno {euro(c.dovuto.massimale_rct)}"))  # fmt: skip
    punti.append(_durata(e, p, dato, manca))
    if fid:
        for cl in CLAUSOLE:
            punti.append(_clausola(cl, e, manca))
    punti += _limiti(e, manca)
    punti.append(_schema(e, manca))
    punti.append(_firma(c))
    modifiche = [x["chiedi"] for x in punti if x["chiedi"] and x["colore"] in (ROSSO, GIALLO)]
    conto = {k: sum(1 for x in punti if x["colore"] == k) for k in (VERDE, GIALLO, ROSSO, DA_CONTROLLARE)}
    avvertenze = ["AURA non accerta che il garante sia autorizzato, che la polizza sia autentica né che la firma sia valida: chiedi conferma al garante con i recapiti degli albi ufficiali."]
    if e.testo.da_immagine:
        avvertenze.append("Pagine lette da una scansione: controlla numeri e date sul documento.")
    if e.testo.non_lette:
        avvertenze.append(f"Pagine non lette: {', '.join(map(str, e.testo.non_lette[:20]))}.")
    if e.testo.leggibile and e.modello is None:
        avvertenze.append("Esame fatto senza il modello di IA: valgono solo le ricerche automatiche nel testo.")
    elif e.mute:
        avvertenze.append(f"Il modello di IA non ha risposto a {e.mute} domande: per quelle valgono solo le ricerche automatiche.")
    return {
        "testo": e.testo.vista(), "tipo": tipo, "tipo_ricavato": e.tipo_ricavato, "modello": e.modello, "punti": punti, "conto": conto, "modifiche": modifiche,
        "avvertenze": avvertenze + p.avvertenze, "dovuto": {k: (float(x) if isinstance(x, Decimal) else x) for k, x in c.dovuto.vista().items()} if c.dovuto else None,
        "dati": {k: {"etichetta": CAMPI[k], **x, "valore": float(x["valore"]) if isinstance(x.get("valore"), Decimal) else x["valore"].isoformat() if isinstance(x.get("valore"), date) else x.get("valore")}
                 for k in CAMPI if (x := e.dati.get(k))},
    }  # fmt: skip


def _importo(e: Estratto, c: Contesto, dato, manca: str) -> dict[str, Any]:
    v, f = dato("importo")
    d = c.dovuto
    if v is None:
        return _punto("importo", "Importo", DA_CONTROLLARE, manca + (f". Dovuti {euro(d.importo)}" if d and d.importo is not None else ""), norma=d.norma if d else "")
    if d is None or d.importo is None:
        perche = " ".join(d.note) if d else "Scegli il tipo di garanzia per confrontarlo con il dovuto."
        return _punto("importo", "Importo", DA_CONTROLLARE, f"In polizza {euro(v)}. {perche}", **f)
    if v + Decimal(1) >= d.importo:
        return _punto("importo", "Importo", VERDE, f"In polizza {euro(v)}, dovuti {euro(d.importo)}: {d.formula}", **f, norma=d.norma)
    if c.altre and v + c.altre + Decimal(1) >= d.importo:
        return _punto("importo", "Importo", GIALLO, f"In polizza {euro(v)}, dovuti {euro(d.importo)}: basta solo sommando le altre garanzie nel registro ({euro(c.altre)})", **f, norma=d.norma)
    return _punto("importo", "Importo", ROSSO, f"In polizza {euro(v)}, dovuti {euro(d.importo)}: mancano {euro(d.importo - v)}. {d.formula}", **f, norma=d.norma, chiedi=f"portare l'importo garantito ad almeno {euro(d.importo)}")


def _durata(e: Estratto, p: Posizione, dato, manca: str) -> dict[str, Any]:
    v, f = dato("scadenza")
    norma = N.SVINCOLO_MASSIMO.norma if e.tipo in (None, M.DEFINITIVA) else ""
    if (e.dati.get("scadenza") or {}).get("fino_al_collaudo"):
        return _punto("durata", "Durata", VERDE, "Vale fino al certificato di collaudo o di regolare esecuzione", **f, norma=norma)
    if v is None:
        return _punto("durata", "Durata", DA_CONTROLLARE, manca, norma=norma)
    if p.fine is None:
        return _punto("durata", "Durata", DA_CONTROLLARE, f"Scade il {v:%d/%m/%Y}; in AURA il contratto non ha la data di fine", **f, norma=norma)
    if v < p.fine:
        return _punto("durata", "Durata", ROSSO, f"Scade il {v:%d/%m/%Y}, prima della fine prevista ({p.fine:%d/%m/%Y})", **f, norma=norma, chiedi="estendere la durata fino al certificato di collaudo o di regolare esecuzione")
    if e.tipo in (None, M.DEFINITIVA, M.CAR) and (v - p.fine).days < 365:
        return _punto("durata", "Durata", GIALLO, f"Scade il {v:%d/%m/%Y}: copre la fine prevista ({p.fine:%d/%m/%Y}) ma può non arrivare al collaudo", **f, norma=norma,
                      chiedi="prevedere la validità fino al certificato di collaudo o di regolare esecuzione")  # fmt: skip
    return _punto("durata", "Durata", VERDE, f"Scade il {v:%d/%m/%Y}, dopo la fine prevista ({p.fine:%d/%m/%Y})", **f, norma=norma)


def _clausola(cl: Clausola, e: Estratto, manca: str) -> dict[str, Any]:
    giudizio, f = e.clausole.get(cl.codice, (None, None))
    speciale = e.tipo in (M.BUON_ADEMPIMENTO, M.RISOLUZIONE)
    norma = N.NORMA_CLAUSOLE_118 if speciale else N.NORMA_CLAUSOLE
    titolo = cl.titolo.replace("15 giorni", "30 giorni") if speciale else cl.titolo
    chiedi = cl.chiedi.replace("quindici", "trenta") if speciale else cl.chiedi
    if f is None:
        rimando = f". Il testo richiama lo schema tipo ({e.schema[0]}): la clausola può essere lì, chiedi le condizioni complete" if e.schema else ""
        return _punto(cl.codice, titolo, DA_CONTROLLARE, manca + rimando, norma=norma, chiedi=chiedi)
    testo = {OK: "Clausola presente", CONTRARIA: "La clausola dice il contrario o mette altre condizioni", INCERTA: "Il testo ne parla ma non basta: leggi la frase"}[giudizio]
    return _punto(cl.codice, titolo, {OK: VERDE, CONTRARIA: ROSSO, INCERTA: GIALLO}[giudizio], testo, frase=f.testo, pagina=f.pagina, norma=norma, chiedi=None if giudizio == OK else chiedi)


def _limiti(e: Estratto, manca: str) -> list[dict[str, Any]]:
    if not e.testo.leggibile:
        return [_punto("limiti", "Clausole che limitano la copertura", DA_CONTROLLARE, manca)]
    if not e.limiti:
        return [_punto("limiti", "Clausole che limitano la copertura", DA_CONTROLLARE, "AURA non ne ha trovate; non è una prova che non ci siano: scorri le condizioni")]
    return [_punto(f"limiti_{i}", f"Limite: {nome.lower()}", GIALLO, "Clausola da leggere: può ridurre la copertura", frase=f.testo, pagina=f.pagina,
                   chiedi=f"togliere o chiarire la clausola a pagina {f.pagina}: «{f.testo[:160]}{'…' if len(f.testo) > 160 else ''}»") for i, (nome, f) in enumerate(e.limiti, 1)]  # fmt: skip


def _schema(e: Estratto, manca: str) -> dict[str, Any]:
    vigente = N.SCHEMI[0][0]
    if e.schema is None:
        return _punto("schema", "Schema tipo", DA_CONTROLLARE, f"{manca}. Lo schema vigente è quello del {vigente}", norma=N.NORMA_SCHEMA, chiedi=f"usare lo schema tipo del {vigente}")
    nome, f = e.schema
    if nome == vigente:
        return _punto("schema", "Schema tipo", VERDE, f"Il testo richiama il {nome}: la conformità va letta sul documento", frase=f.testo, pagina=f.pagina, norma=N.NORMA_SCHEMA)
    return _punto("schema", "Schema tipo", ROSSO, f"Richiama il {nome}, sostituito dal {vigente}", frase=f.testo, pagina=f.pagina, norma=N.NORMA_SCHEMA, chiedi=f"usare lo schema tipo del {vigente}")


def _firma(c: Contesto) -> dict[str, Any]:
    if c.errore_firma:
        return _punto("firma", "Firma", DA_CONTROLLARE, c.errore_firma, norma=N.NORMA_FIRMA)
    if not c.firme:
        return _punto("firma", "Firma", DA_CONTROLLARE, "Nessuna firma digitale nel file: se è una copia o una scansione chiedi l'originale firmato digitalmente", norma=N.NORMA_FIRMA,
                      chiedi="trasmettere l'originale firmato digitalmente dal garante")  # fmt: skip
    nomi = ", ".join(dict.fromkeys(f.get("firmatario") or "firmatario non leggibile" for f in c.firme))
    problemi = [x for f in c.firme for x in f.get("errori") or []]
    if problemi:
        return _punto("firma", "Firma", GIALLO, f"Firma digitale presente ({nomi}) ma con segnalazioni: {problemi[0]}", norma=N.NORMA_FIRMA, chiedi="trasmettere di nuovo l'originale firmato digitalmente")
    return _punto("firma", "Firma", VERDE, f"Firma digitale presente: {nomi}. AURA dice solo che c'è: la validità e i poteri di chi firma vanno verificati", norma=N.NORMA_FIRMA)


def firme_del_file(contenuto: bytes) -> tuple[list[dict[str, Any]], str | None]:
    from common.contabilita import firma

    try:
        return [f.vista() for f in firma.analizza(contenuto).firme], None
    except firma.FirmaNonLeggibile as x:
        return [], f"Firma non leggibile: {x}"


def valori_proposti(esito: Mapping[str, Any], contratto_id: int, tipo: str | None, nome: str) -> dict[str, Any]:
    """La riga per il registro: solo dati con una frase nel documento. La conferma una persona."""
    x = {k: v.get("valore") for k, v in (esito.get("dati") or {}).items()}
    tipo = tipo or esito.get("tipo") or M.DEFINITIVA
    forma = "Polizza assicurativa" if tipo in (M.CAR, M.DECENNALE, M.PROFESSIONALE) else "Fideiussione bancaria" if re.search(r"\bbanca|\bcredito", _semplice(x.get("garante") or "")) else "Polizza fideiussoria"
    return {"contratto_id": contratto_id, "tipo": tipo, "stato": M.ATTIVA, "forma": forma, "garante": x.get("garante"), "numero": x.get("numero"), "importo_prestato": x.get("importo"),
            "massimale_rct": x.get("massimale_rct") if tipo in (M.CAR, M.DECENNALE) else None, "decorrenza": x.get("decorrenza"), "scadenza": x.get("scadenza"), "documento": nome}  # fmt: skip
