"""Dati di una fattura da un PDF (23/12/2026): una copia di cortesia non è la fattura, quindi il risultato è sempre da
confermare accanto al PDF.

1. `testo_pdf`: il testo del PDF (pypdf). Una scansione si legge sul server con Tesseract (ocr.py) e AURA lo dice; la stampa
   del gestionale ha un lettore suo (fattura_stampa.py), che usa le posizioni.
2. `leggi_testo`: regole per numero, data, partita IVA, imponibile, IVA, totale, CIG e CUP. Ogni valore ha il pezzo di
   testo da cui viene. Fra più importi possibili si accettano solo terne in cui imponibile più IVA dà il totale.
3. `completa_con_modello`: per i dati che mancano, la proposta del modello linguistico, accettata SOLO se il valore si
   ritrova nel testo. Il testo è dichiarato riservato: va soltanto al modello interno (common/riservatezza) e con gli
   IBAN mascherati.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
from datetime import date
from decimal import Decimal
from typing import Any

from common.contabilita.fatturapa import FatturaLetta, FatturaNonLeggibile, senza_iban
from common.contabilita.numeri import CENT, ZERO, d
from common.contratti.cig import cig_valido, cup_valido, normalizza
from common.riservatezza.rilevatore import piva_valida

log = logging.getLogger("common.contabilita.fattura_pdf")

MASSIMO_PAGINE = 60
MASSIMO_TESTO = 200_000
TEMPO_MODELLO = 90.0
CAMPI = ("numero", "data", "fornitore_piva", "fornitore", "imponibile", "iva", "totale")  # servono per confermare
LETTA_DA_IMMAGINE = "Dati letti da una scansione: controllali con il documento, soprattutto numero e importi"
SCANSIONE = "Il PDF è una scansione o un'immagine: non c'è testo da leggere. Scrivi i dati a mano o carica il file XML"

_MESI = {m: i for i, m in enumerate(("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
                                     "ottobre", "novembre", "dicembre"), 1)}  # fmt: skip
_DATA = r"(\d{1,2})\s?[./-]\s?(\d{1,2})\s?[./-]\s?(\d{4}|\d{2})\b|(\d{1,2})[°º]?\s+(" + "|".join(_MESI) + r")\s+(\d{4})|(\d{4})-(\d{2})-(\d{2})"
_IMPORTO = r"-?\d{1,3}(?:[.\u00a0' ]\d{3})+,\d{2}(?!\d)|-?\d+,\d{2}(?!\d)|-?\d{1,3}(?:,\d{3})+\.\d{2}(?!\d)|-?\d+\.\d{2}(?![\d.])"
_NUMERO = re.compile(
    r"(?:fattura|parcella|nota\s+di\s+credito|documento)(?:\s+(?:elettronica|di\s+vendita|pa|proforma|immediata|differita))*"
    r"\s*(?:n(?:umero|r|\.|°|º)?[.°º]?|num\.?|:)\s*[:.]?\s*([A-Z0-9][A-Z0-9/_.\-]{0,24})", re.IGNORECASE)  # fmt: skip
_NUMERO_DEL = re.compile(r"\bfattura\s+([A-Z0-9][A-Z0-9/_.\-]{0,24})\s+del\s+(?:" + _DATA + ")", re.IGNORECASE)
_NUMERO_SOLO = re.compile(r"(?:numero\s+(?:documento|fattura)|n[.°º]\s*(?:documento|fattura|doc\.?))\s*[:.]?\s*([A-Z0-9][A-Z0-9/_.\-]{0,24})", re.IGNORECASE)
_PIVA = re.compile(r"(?:p(?:artita)?\.?\s*i(?:va)?\.?(?:\s*/\s*c\.?\s*f\.?)?|cod(?:ice)?\.?\s*fisc(?:ale)?\.?|c\.?\s?f\.?|vat)[^\d\n]{0,25}(?:IT)?\s*(\d{11})\b", re.IGNORECASE)
_CESSIONARIO = re.compile(r"(?:spett(?:\.|abile)|destinatario|cliente|cessionario|committente|intestatario)", re.IGNORECASE)
_CEDENTE = re.compile(r"(?:cedente|prestatore|fornitore|mittente)", re.IGNORECASE)
_CIG = re.compile(r"\bC\.?I\.?G\.?[^A-Z0-9]{0,12}([A-Z0-9]{10})\b", re.IGNORECASE)
_CUP = re.compile(r"\bC\.?U\.?P\.?[^A-Z0-9]{0,12}([A-Z]\d{2}[A-Z]\d{11})\b", re.IGNORECASE)
_ETICHETTE = {
    "totale": re.compile(r"totale\s+(?:documento|fattura|generale|complessivo|a\s+pagare|da\s+pagare|iva\s+(?:inclusa|compresa))|importo\s+totale(?:\s+documento)?", re.IGNORECASE),
    "imponibile": re.compile(r"(?:totale\s+)?imponibile|totale\s+(?:merce|netto|lavori|prestazioni)|importo\s+netto", re.IGNORECASE),
    "iva": re.compile(r"(?:totale|importo)\s+(?:i\.?v\.?a\.?|imposta)|\bimposta\b|\bi\.?v\.?a\.?(?!\s*[:/]?\s*(?:IT)?\d{11})(?:\s+(?:al\s+)?\d{1,2}(?:[.,]\d{1,2})?\s*%)?", re.IGNORECASE),
}  # fmt: skip


def testo_pdf(contenuto: bytes) -> str:
    """Il testo del PDF; FatturaNonLeggibile se è protetto o danneggiato, '' se è una scansione."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        pdf = PdfReader(io.BytesIO(contenuto))
        if pdf.is_encrypted and not pdf.decrypt(""):
            raise FatturaNonLeggibile("Il PDF è protetto da password")
        t = "\n".join(p.extract_text() or "" for p in pdf.pages[:MASSIMO_PAGINE])
    except FatturaNonLeggibile:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError, NotImplementedError) as e:
        raise FatturaNonLeggibile("Il PDF è danneggiato o non si legge") from e
    return t[:MASSIMO_TESTO] if len(re.sub(r"\W", "", t)) >= 40 else ""


def _data(gruppi: tuple) -> date | None:
    g, m, a, g2, m2, a2, a3, m3, g3 = gruppi
    try:
        if g:
            anno = int(a) + (2000 if len(a) == 2 else 0)
            return date(anno, int(m), int(g))
        return date(int(a2), _MESI[m2.lower()], int(g2)) if g2 else date(int(a3), int(m3), int(g3))
    except ValueError:
        return None


def _riga(testo: str, inizio: int, fine: int) -> str:
    a = testo.rfind("\n", 0, inizio) + 1
    b = testo.find("\n", fine)
    return " ".join((senza_iban(testo[a : b if b >= 0 else len(testo)]) or "").split())[:200]


def leggi_testo(testo: str, piva_ente: str | None = None) -> tuple[dict[str, Any], dict[str, str]]:
    """({campo: valore}, {campo: riga del PDF da cui viene}). [piva_ente]: partita IVA del cliente, da non scambiare per
    quella del fornitore. Quello che non è certo manca."""
    v: dict[str, Any] = {}
    fonti: dict[str, str] = {}

    def metti(campo: str, valore: Any, m: re.Match) -> None:
        v[campo] = valore
        fonti[campo] = _riga(testo, m.start(), m.end())

    for m in [*_NUMERO_DEL.finditer(testo), *_NUMERO.finditer(testo), *_NUMERO_SOLO.finditer(testo)]:
        numero = m.group(1).rstrip(".-/_")
        if any(c.isdigit() for c in numero) and not re.fullmatch(_DATA, numero):
            metti("numero", numero, m)
            dopo = re.compile(r"\b(?:del|in\s+data|data)?\s*:?\s*(?:" + _DATA + ")", re.IGNORECASE).search(testo, m.end(1), m.end(1) + 80)
            if dopo and (g := _data(dopo.groups())):
                metti("data", g, dopo)
            break
    if "data" not in v:
        for m in re.finditer(r"data\s+(?:documento|fattura|emissione|doc\.?)?\s*[:.]?\s*(?:" + _DATA + ")", testo, re.IGNORECASE):
            if g := _data(m.groups()):
                metti("data", g, m)
                break
    if re.search(r"\bnota\s+di\s+credito\b", testo[:3000], re.IGNORECASE):
        v["tipo_documento"] = "TD04"

    candidate = [m for m in _PIVA.finditer(testo) if piva_valida(m.group(1)) and m.group(1) != piva_ente]
    distinte = list(dict.fromkeys(m.group(1) for m in candidate))
    if len(distinte) > 1:  # quella del cliente ha «Spett.», «Destinatario», «Cliente» nelle righe sopra
        def cliente(m: re.Match) -> bool:
            prima = testo[max(0, m.start() - 350) : m.start()]
            c, f = ([x.start() for x in e.finditer(prima)] for e in (_CESSIONARIO, _CEDENTE))
            return bool(c) and (not f or c[-1] > f[-1])
        restano = list(dict.fromkeys(m.group(1) for m in candidate if not cliente(m)))
        distinte = restano if len(restano) == 1 else distinte
    if len(distinte) == 1:
        metti("fornitore_piva", distinte[0], next(m for m in candidate if m.group(1) == distinte[0]))

    for campo, espressione, valido in (("cig", _CIG, cig_valido), ("cup", _CUP, cup_valido)):
        trovati = [(x, m) for m in espressione.finditer(testo) if valido(x := normalizza(m.group(1)))]
        if trovati:
            metti(campo, list(dict.fromkeys(x for x, _ in trovati)), trovati[0][1])

    v_importi, f_importi = _importi(testo)
    return {**v, **v_importi}, {**fonti, **f_importi}


def _importi(testo: str) -> tuple[dict[str, Decimal], dict[str, str]]:
    """Imponibile, IVA e totale: solo se i tre valori tornano fra loro, altrimenti il solo totale se è unico."""
    vicini: dict[str, list[tuple[Decimal, str]]] = {k: [] for k in _ETICHETTE}
    for campo, etichetta in _ETICHETTE.items():
        for m in etichetta.finditer(testo):
            zona = testo[m.end() : m.end() + 160]
            for i, x in enumerate(re.finditer(_IMPORTO, zona)):
                if i == 4:
                    break
                if zona[x.end() : x.end() + 2].strip().startswith("%"):
                    continue
                valore = abs(d(x.group().replace(" ", "")) or ZERO)
                if valore and all(valore != y for y, _ in vicini[campo]):
                    vicini[campo].append((valore, _riga(testo, m.start(), m.end() + x.end())))
    terne = {(i, v, t): (fi, fv, ft) for t, ft in vicini["totale"] for i, fi in vicini["imponibile"] for v, fv in vicini["iva"]
             if v < i and abs(i + v - t) <= CENT}  # fmt: skip
    if terne:
        migliore = max(terne, key=lambda x: x[2])  # il totale del documento è il più alto
        return dict(zip(("imponibile", "iva", "totale"), migliore, strict=True)), dict(zip(("imponibile", "iva", "totale"), terne[migliore], strict=True))
    if len(vicini["totale"]) == 1:
        return {"totale": vicini["totale"][0][0]}, {"totale": vicini["totale"][0][1]}
    return {}, {}


# --------------------------------------------------------------------------- modello linguistico

SCHEMA = {
    "type": "object",
    "properties": {
        "numero": {"type": ["string", "null"], "description": "Numero della fattura, com'è scritto"},
        "data": {"type": ["string", "null"], "description": "Data della fattura, aaaa-mm-gg"},
        "fornitore": {"type": ["string", "null"], "description": "Denominazione di chi emette la fattura"},
        "fornitore_piva": {"type": ["string", "null"], "description": "Partita IVA di chi emette la fattura, 11 cifre"},
        "imponibile": {"type": ["string", "null"], "description": "Totale imponibile, com'è scritto"},
        "iva": {"type": ["string", "null"], "description": "Totale dell'IVA, com'è scritto"},
        "totale": {"type": ["string", "null"], "description": "Totale del documento, com'è scritto"},
        "cig": {"type": "array", "items": {"type": "string"}},
        "cup": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["numero", "data", "fornitore", "fornitore_piva", "imponibile", "iva", "totale", "cig", "cup"],
}  # fmt: skip


def accetta(risposta: dict[str, Any], testo: str) -> tuple[dict[str, Any], dict[str, str]]:
    """Della risposta del modello, solo i valori che si ritrovano nel testo del PDF; il resto si scarta."""
    piatto = re.sub(r"\s+", " ", testo)
    compatto = re.sub(r"\s", "", testo).upper()
    v: dict[str, Any] = {}
    fonti: dict[str, str] = {}

    def trova(campo: str, valore: Any, pezzo: str) -> None:
        i = piatto.lower().find(pezzo.lower())
        v[campo] = valore
        fonti[campo] = " ".join((senza_iban(piatto[max(0, i - 60) : i + len(pezzo) + 40]) or "").split())[:200]

    for campo in ("numero", "fornitore"):
        x = " ".join(str(risposta.get(campo) or "").split())
        if x and re.search(rf"(?<!\w){re.escape(x)}(?!\w)", piatto, re.IGNORECASE):
            trova(campo, x[:60 if campo == "numero" else 255], x)
    piva = re.sub(r"\D", "", str(risposta.get("fornitore_piva") or ""))
    if piva_valida(piva) and re.search(rf"(?<!\d){piva}(?!\d)", testo):
        trova("fornitore_piva", piva, piva)
    try:
        g = date.fromisoformat(str(risposta.get("data") or "")[:10])
    except ValueError:
        g = None
    if g:
        m = next((m for m in re.finditer(_DATA, piatto, re.IGNORECASE) if _data(m.groups()) == g), None)
        if m:
            trova("data", g, m.group())
    scritti = {abs(x): m.group() for m in re.finditer(_IMPORTO, piatto) if (x := d(m.group().replace(" ", ""))) is not None}
    for campo in ("imponibile", "iva", "totale"):
        try:
            x = d(str(risposta.get(campo) or ""))
        except ValueError:
            x = None
        if x is not None and abs(x) in scritti:
            trova(campo, abs(x), scritti[abs(x)])
    if all(k in v for k in ("imponibile", "iva", "totale")) and abs(v["imponibile"] + v["iva"] - v["totale"]) > CENT:
        for k in ("imponibile", "iva"):  # non tornano: li sceglie l'utente
            v.pop(k), fonti.pop(k)
    for campo, valido in (("cig", cig_valido), ("cup", cup_valido)):
        elenco = [x for c in risposta.get(campo) or [] if valido(x := normalizza(str(c))) and x in compatto]
        if elenco:
            trova(campo, list(dict.fromkeys(elenco)), elenco[0])
    return v, fonti


async def completa_con_modello(llm: Any, testo: str) -> tuple[dict[str, Any], dict[str, str], str | None]:
    """(valori, fonti, avviso) dal modello linguistico; niente valori se non c'è, non risponde o non è interno."""
    from common.contratti.proposte import testo_per_importi
    from common.llm import testo_prompt
    from common.registro_ia import contesto_ia
    from common.riservatezza.instradamento import UscitaBloccata, con_livello
    from common.riservatezza.uscite import RISERVATO

    if llm is None:
        return {}, {}, None
    sistema = testo_prompt("fattura_sistema")
    messaggio = testo_prompt("fattura_utente", testo=testo_per_importi(senza_iban(testo) or ""))
    try:
        with contesto_ia(funzione="fatture"), con_livello(RISERVATO):
            risposta = await asyncio.wait_for(llm.dati_json(sistema, messaggio, SCHEMA, interattiva=True), TEMPO_MODELLO)
    except UscitaBloccata:
        return {}, {}, "Il testo della fattura non va a un modello di IA esterno: i dati che mancano si scrivono a mano"
    except Exception as e:  # noqa: BLE001 - è solo un aiuto: l'utente completa a mano
        log.info("Fattura in PDF non letta dal modello: %s", type(e).__name__)
        return {}, {}, "Il modello di IA non ha risposto: i dati che mancano si scrivono a mano"
    valori, fonti = accetta(risposta, testo)
    return valori, fonti, None


def _stampa(parole: list[Any], piva_ente: str | None) -> tuple[dict[str, Any], dict[str, str]]:
    """({campo: valore}, fonti) della stampa del gestionale; vuoto se il PDF non lo è."""
    from common.contabilita import fattura_stampa, ocr

    righe = ocr.testo(parole).split("\n")
    if not any(fattura_stampa.RICONOSCE.search(r) for r in righe):
        return {}, {}
    v = fattura_stampa.leggi(parole, piva_ente)
    fonti = {}
    for k in CAMPI:
        if k in v and (r := next((r for r in righe if _scritto(v[k]) in r), None)):
            fonti[k] = (senza_iban(r) or "")[:200]
    return v, fonti


def _scritto(x: Any) -> str:
    if isinstance(x, Decimal):
        return f"{x:,.2f}".translate(str.maketrans(",.", ".,"))
    return f"{x:%d/%m/%Y}" if isinstance(x, date) else str(x)


def _leggi_tutto(contenuto: bytes, piva_ente: str | None, ocr_ammesso: bool) -> tuple[str, dict[str, Any], dict[str, str], bool]:
    """(testo, valori, fonti, vero se viene da un'immagine)."""
    from common.contabilita import fattura_stampa, ocr

    testo = testo_pdf(contenuto)
    immagine, valori, fonti = not testo, {}, {}
    if immagine:
        parole = ocr.parole_pdf(contenuto) if ocr_ammesso else None
        if not parole:
            return "", {}, {}, True
        testo = ocr.testo(parole)[:MASSIMO_TESTO]
        valori, fonti = _stampa(parole, piva_ente)
    elif fattura_stampa.RICONOSCE.search(testo):
        valori, fonti = _stampa(ocr.parole_testo(contenuto) or [], piva_ente)
    if not valori:
        valori, fonti = leggi_testo(testo, piva_ente)
    return testo, valori, fonti, immagine


async def leggi_pdf(contenuto: bytes, llm: Any = None, piva_ente: str | None = None, *, ocr_ammesso: bool = True) -> FatturaLetta:
    """La fattura letta da un PDF: i campi incerti restano vuoti. `dati.lettura` dice da dove viene ogni valore."""
    testo, valori, fonti, immagine = await asyncio.to_thread(_leggi_tutto, contenuto, piva_ente, ocr_ammesso)
    f = FatturaLetta()
    if not testo:
        f.avvisi.append(SCANSIONE)
        f.dati["lettura"] = {"metodo": "nessuno", "fonti": {}, "mancano": list(CAMPI)}
        return f
    if immagine:
        f.avvisi.append(LETTA_DA_IMMAGINE)
    dal_modello: list[str] = []
    if any(k not in valori for k in CAMPI):
        altri, altre_fonti, avviso = await completa_con_modello(llm, testo)
        if "totale" in valori and "totale" in altri and valori["totale"] != altri["totale"]:
            altri = {k: x for k, x in altri.items() if k not in ("imponibile", "iva", "totale")}  # in disaccordo: decide l'utente
        for k, x in altri.items():
            if k not in valori and not (k == "fornitore_piva" and x == piva_ente):
                valori[k], fonti[k] = x, altre_fonti[k]
                dal_modello.append(k)
        if avviso:
            f.avvisi.append(avviso)
    f.numero = valori.get("numero", "")
    f.tipo_documento = valori.get("tipo_documento")
    f.segno = -1 if f.tipo_documento == "TD04" else 1
    for k in ("data", "fornitore", "fornitore_piva", "imponibile", "iva", "totale"):
        setattr(f, k, valori.get(k))
    f.cig, f.cup, f.split_payment = valori.get("cig", []), valori.get("cup", []), valori.get("split_payment")
    f.dati["lettura"] = {"metodo": ("scansione" if immagine else "testo") + (" e modello di IA" if dal_modello else ""), "fonti": fonti, "dal_modello": dal_modello,
                         "mancano": [k for k in CAMPI if k not in valori],
                         "scadenza_indicata": g.isoformat() if (g := valori.get("scadenza_indicata")) else None}  # fmt: skip
    return f
