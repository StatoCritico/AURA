"""Pezzi comuni di Tabelle di estrazione, Linee guida e Controllo prima della firma (31/12/2026): testo di un file con le pagine, brani da
dare al modello, frase citata ritrovata nel testo (common/citazioni.py), importi e date scritti in italiano. Nessuna scrittura nel database.

I lavori lunghi avanzano un passo alla volta sulla coda «assistente» (worker/src/documentali.py): così le domande degli utenti all'assistente
non restano dietro a una tabella di trecento celle."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from common import citazioni, scansioni
from common import testi_documenti as td
from common.documenti import DocumentiError
from common.llm import LlmError
from common.versioni import ConfrontoNonDisponibile, testo_docx

FORMATI = {".pdf", ".docx", ".doc", ".odt", ".rtf", ".xlsx", ".xls", ".ods", ".txt", ".png", ".jpg", ".tif"}  # file caricati (anche .p7m)
MAX_CARATTERI = 400_000  # testo conservato di un documento: oltre si taglia e lo si dice
MAX_BRANI = 18_000  # caratteri dati al modello per una domanda
PEZZO = 3_000

M = TypeVar("M", bound=BaseModel)


@dataclass
class Contesto:
    """Quello che serve a un passo del worker."""

    sessionmaker: Any
    settings: Any
    llm: Any = None
    documenti: Any = None
    rag_http: Any = None
    normattiva: Any = None


def ora() -> datetime:
    return datetime.now().replace(microsecond=0)


def presa(esistente: datetime | None, minuti: float) -> bool:
    """Il passo preso in carico è ancora vivo (altrimenti il worker si è fermato a metà e si riprende)."""
    return esistente is not None and (ora() - esistente).total_seconds() < minuti * 60


# --- testo -----------------------------------------------------------------------------------------


class LetturaNonRiuscita(Exception):
    def __init__(self, messaggio: str, temporaneo: bool = False):
        super().__init__(messaggio)
        self.temporaneo = temporaneo


async def leggi(c: Contesto, contenuto: bytes, nome: str, ente) -> tuple[str, list[dict] | None, str | None]:
    """(testo, pagine, avviso) di un file. Le pagine scansionate le legge l'OCR del RAG dell'ente (common/scansioni.py)."""
    fmt = td.formato(nome)
    try:
        if fmt == "docx":  # paragrafo per paragrafo: le proposte tornano nel punto giusto (common/linee_guida/word.py)
            testo, sezioni = td.pulisci(await asyncio.to_thread(testo_docx, contenuto)), None
        elif fmt in td.FORMATI_TESTO:
            testo, sezioni = td.pulisci(td.testo_di_file(contenuto)), None
        elif fmt in td.FORMATI_IMMAGINE:
            testo, sezioni = td.con_pagine(await _ocr(c, contenuto, nome, ente))
        else:
            if c.documenti is None:
                raise LetturaNonRiuscita("Servizio di conversione dei documenti non disponibile", True)
            try:
                testo, sezioni = td.da_markdown(await c.documenti.markdown(contenuto, nome, pagine_separate=True), fmt)
            except DocumentiError as e:
                if not e.scansionato:
                    raise
                testo, sezioni = td.con_pagine(await _ocr(c, contenuto, nome, ente))
    except ConfrontoNonDisponibile as e:
        raise LetturaNonRiuscita(str(e)) from e
    except DocumentiError as e:
        raise LetturaNonRiuscita(str(e), not e.definitivo) from e
    except scansioni.ScansioneNonLetta as e:
        raise LetturaNonRiuscita(str(e), e.temporaneo) from e
    if not testo.strip():
        raise LetturaNonRiuscita("Il documento non contiene testo")
    return taglia(testo, sezioni)


def taglia(testo: str, sezioni: list[dict] | None) -> tuple[str, list[dict] | None, str | None]:
    if len(testo) <= MAX_CARATTERI:
        return testo, sezioni, None
    dentro = [{**s, "fine": min(s["fine"], MAX_CARATTERI)} for s in sezioni or [] if s["inizio"] < MAX_CARATTERI] or None
    return testo[:MAX_CARATTERI], dentro, f"Letti solo i primi {MAX_CARATTERI:,} caratteri".replace(",", ".")


async def _ocr(c: Contesto, contenuto: bytes, nome: str, ente) -> list[str]:
    rag = scansioni.rag_dell_ente(c.rag_http, ente, c.settings.chiave_cifratura) if c.rag_http else None
    return await scansioni.pagine_dal_rag(rag, contenuto, nome, timeout=c.settings.rag_conversione_timeout)


# --- brani per il modello ---------------------------------------------------------------------------


def pezzi(testo: str, sezioni: list[dict] | None, massimo: int = PEZZO) -> list[tuple[int, int]]:
    """Il testo diviso in tratti: mai a cavallo di due pagine, tagliati fra due righe quando si può."""
    tratti = []
    for a, b in [(s["inizio"], s["fine"]) for s in sezioni] if sezioni else [(0, len(testo))]:
        while a < b:
            fine = min(b, a + massimo)
            if fine < b and (taglio := testo.rfind("\n", a + massimo // 2, fine)) > 0:
                fine = taglio + 1
            if testo[a:fine].strip():
                tratti.append((a, fine))
            a = fine
    return tratti


def brani(testo: str, sezioni: list[dict] | None, domanda: str, massimo: int = MAX_BRANI) -> tuple[str, bool]:
    """(testo per il modello con il numero di pagina davanti a ogni brano, vero se c'è tutto). Un documento lungo dà l'inizio e i tratti che
    contengono più parole della domanda."""
    tratti = pezzi(testo, sezioni)
    completo = sum(b - a for a, b in tratti) <= massimo
    if not completo:
        from common.ricerca import radici

        cercate = set(radici(domanda))
        voti = {}
        for i, (a, b) in enumerate(tratti):
            trovate = cercate & set(radici(testo[a:b]))
            voti[i] = len(trovate) + (0.5 if i == 0 else 0)
        scelti, spazio = [], massimo
        for i in sorted(voti, key=lambda i: (-voti[i], i)):
            a, b = tratti[i]
            if b - a <= spazio:
                scelti.append(i)
                spazio -= b - a
        tratti = [tratti[i] for i in sorted(scelti)]
    righe, ultima, pagina_prima = [], None, None
    for a, b in tratti:
        pagina = td.pagina_di(sezioni, a)
        if pagina and pagina != pagina_prima:
            righe.append(f"[pagina {pagina}]")
        elif ultima is not None and a > ultima + 2:
            righe.append("[…]")
        righe.append(testo[a:b].strip("\n"))
        ultima, pagina_prima = b, pagina
    return "\n".join(righe), completo


async def chiedi(llm, sistema: str, prompt: str, formato: type[M]) -> M:
    """Una richiesta breve con risposta strutturata, validata."""
    try:
        return formato.model_validate(await llm.dati_json(sistema, prompt, formato.model_json_schema()))
    except ValidationError as e:
        raise LlmError(f"Risposta del modello non valida: {e.error_count()} campi") from e


# --- frase nel testo ----------------------------------------------------------------------------------


@dataclass
class Trovata:
    frase: str  # com'è scritta nel documento
    inizio: int
    fine: int
    pagina: int | None
    esatta: bool
    motivo: str = ""


def trova_frase(testo: str, sezioni: list[dict] | None, frase: str | None) -> Trovata | None:
    """La frase citata dal modello, cercata nel testo con le tolleranze di common/citazioni.py; None se non c'è."""
    frase = (frase or "").strip().strip("«»\"“”").strip()
    if not frase:
        return None
    fonte = citazioni.Fonte.da_testo("d", "documento", testo)
    r = citazioni.Verificatore({"d": fonte}).verifica(citazioni.Citazione(0, "", "documento", 1, None, frase))
    if r["esito"] not in (citazioni.VERIFICATA, citazioni.TOLLERANZA):
        return None
    estratto = r["estratto"].removesuffix(" […]")
    inizio = testo.find(estratto)
    if inizio < 0:
        return None
    return Trovata(estratto, inizio, inizio + len(estratto), td.pagina_di(sezioni, inizio), r["esito"] == citazioni.VERIFICATA, r["motivo"])


def estratto(testo: str, inizio: int | None, fine: int | None, contesto: int = 500) -> dict[str, str]:
    """Il punto del testo con quello che c'è intorno, per l'app."""
    if inizio is None or fine is None:
        return {"prima": "", "frase": "", "dopo": ""}
    return {"prima": testo[max(0, inizio - contesto) : inizio], "frase": testo[inizio:fine], "dopo": testo[fine : fine + contesto]}


# --- importi e date --------------------------------------------------------------------------------------

_MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre")
_DATA = re.compile(
    r"(?<![\d/.-])(?:(\d{4})-(\d{2})-(\d{2})|(\d{1,2})\s?[/.-]\s?(\d{1,2})\s?[/.-]\s?(\d{4}|\d{2})|(\d{1,2})\s?[°º]?\s+(" + "|".join(_MESI) + r")\s+(\d{4}))(?![\d/])",
    re.IGNORECASE,
)  # fmt: skip
_NUMERO = re.compile(r"(?<![\w.,/])-?(?:\d{1,3}(?:[.'\u00a0\u202f ]\d{3})+(?:,\d{1,2})?|\d+,\d{1,2}|\d+\.\d{2}(?!\d)|\d+)(?![\w/]|[.,]\d)")
_VALUTA_PRIMA = re.compile(r"(?:€|\beuro|\beur)\s*$", re.IGNORECASE)
_VALUTA_DOPO = re.compile(r"\s*(?:€|euro\b|eur\b)", re.IGNORECASE)


@dataclass(frozen=True)
class Punto:
    valore: Any  # date (None se la data non esiste), Decimal
    inizio: int
    fine: int
    testo: str


def date_nel_testo(testo: str) -> list[Punto]:
    """Le date scritte per esteso o con le cifre; una data impossibile (31/02/2026) ha valore None."""
    trovate = []
    for m in _DATA.finditer(testo):
        a, me, g, g2, m2, a2, g3, m3, a3 = m.groups()
        if a:
            anno, mese, giorno = int(a), int(me), int(g)
        elif a2:
            anno, mese, giorno = int(a2) + (2000 if len(a2) == 2 else 0), int(m2), int(g2)
        else:
            anno, mese, giorno = int(a3), _MESI.index(m3.lower()) + 1, int(g3)
        try:
            v = date(anno, mese, giorno)
        except ValueError:
            v = None
        trovate.append(Punto(v, m.start(), m.end(), m.group(0)))
    return trovate


def numero(testo: str) -> Decimal | None:
    t = re.sub(r"['\u00a0\u202f ]", "", testo)
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def importi_nel_testo(testo: str, solo_euro: bool = True) -> list[Punto]:
    """I numeri che sono importi: con €/euro accanto, o con le migliaia e i centesimi. [solo_euro] falso: tutti i numeri."""
    date_ = [(p.inizio, p.fine) for p in date_nel_testo(testo)]
    trovati = []
    for m in _NUMERO.finditer(testo):
        if any(m.start() < b and a < m.end() for a, b in date_):
            continue
        euro = _VALUTA_PRIMA.search(testo[max(0, m.start() - 8) : m.start()]) or _VALUTA_DOPO.match(testo, m.end())
        pieno = re.fullmatch(r"-?\d{1,3}(?:[.'\u00a0\u202f ]\d{3})+,\d{2}", m.group(0))
        if solo_euro and not euro and not pieno:
            continue
        if (v := numero(m.group(0))) is not None:
            trovati.append(Punto(v, m.start(), m.end(), m.group(0)))
    return trovati


def euro(v: Decimal) -> str:
    """15000 -> «15.000,00»."""
    return f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def data_it(v: date) -> str:
    return v.strftime("%d/%m/%Y")
