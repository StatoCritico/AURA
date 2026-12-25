"""Rapporti di prova della legionella (25/12/2026): dal PDF del laboratorio ai valori di un campione.

I PDF stanno nella cartella della materia, di solito uno per campione, in una cartella per giornata di prelievo. Chi ha «Usa» avvia la
lettura, corregge e conferma: qui non si scrive niente. Regole deterministiche, nessuna IA: ogni laboratorio impagina a modo suo, quindi
si cercano le etichette e, con il valore, si restituisce la riga letta. Ciò che non si trova o è incerto finisce in `dubbi`: mai un valore
inventato. Le scansioni si leggono con lo stesso OCR delle fatture (common/contabilita/ocr.py), se il server lo ha."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any

from common.contabilita import ocr
from common.manutenzione.registro_eventi import prima_data

NON_RILEVATA = re.compile(r"\b(non\s+rilevat\w*|non\s+rilevabil\w*|assent\w*|n\.\s?r\.|not\s+detected)", re.I)
_NUMERO = r"\d{1,3}(?:[.' ]\d{3})+(?!\d)|\d+(?:[.,]\d+)?"
_POTENZA = re.compile(r"(\d+(?:[.,]\d+)?)\s*[x×·*]\s*10\s*[\^]?\s*(\d)\b", re.I)
_SCIENTIFICO = re.compile(r"\b(\d+(?:[.,]\d+)?)E\+?0?(\d)\b", re.I)
_UNITA = re.compile(r"\b(?:ufc|cfu)\s*/\s*(?:l\b|litro\b|1\s?l\b|1[.']?000\s*ml\b)", re.I)
# numeri che non sono il risultato: norme e metodi, sierogruppi, volumi, date
_ALTRO = re.compile(r"(?:UNI|EN|ISO|APAT|ISTISAN|IRSA|CNR|Man\.?|MI|MP|rev\.?|ed\.?)[\s\w.:/()+-]*?\d[\d:./()+-]*(?:\s+(?:19|20)\d{2}(?!\d|\s*(?:UFC|CFU)))?"
                    r"|(?:sierogrupp\w*|serogroup|sg\.?|sgr\.?)\s*\d+(?:\s*(?:[-–,/]|e|a)\s*\d+)*|\d{1,2}/\d{1,2}/\d{2,4}", re.I)  # fmt: skip


def righe(parole: list[Any]) -> list[str]:
    """Le righe come si vedono: parole alla stessa altezza, da sinistra a destra."""
    uscita: list[list[Any]] = []
    for p in sorted(parole, key=lambda p: (p.pagina, p.centro, p.x)):
        u = uscita[-1] if uscita else None
        if u and u[0].pagina == p.pagina and abs(u[0].centro - p.centro) <= max(u[0].h, p.h) * 0.45:
            u.append(p)
        else:
            uscita.append([p])
    return [" ".join(p.testo for p in sorted(r, key=lambda p: p.x)) for r in uscita]


def testo_pdf(contenuto: bytes) -> tuple[list[str], bool]:
    """(righe, letto con l'OCR). Righe vuote: il PDF non si legge."""
    r = righe(ocr.parole_testo(contenuto) or [])
    if sum(len(x) for x in r) >= 80:
        return r, False
    return righe(ocr.parole_pdf(contenuto) or []), True


def _dopo(testo: list[str], etichette: str, vietate: str = r"(?!)") -> str | None:
    """Il testo dopo un'etichetta, sulla stessa riga o su quella dopo."""
    e = re.compile(rf"(?:{etichette})\s*[:.\-]*\s*(.*)", re.I)
    for i, r in enumerate(testo):
        m = e.search(r)
        if m and not re.search(vietate, r, re.I):
            v = m[1].strip(" :;-–|")
            if not v and i + 1 < len(testo):
                v = testo[i + 1].strip(" :;-–|")
            if v:
                return v
    return None


def _valore(t: str) -> Decimal:
    t = t.strip()
    if re.fullmatch(r"\d{1,3}(?:[.' ]\d{3})+", t):
        return Decimal(re.sub(r"\D", "", t))
    return Decimal(t.replace(",", "."))


def _risultato(riga: str) -> tuple[int, int | None] | None:
    """(UFC/L, limite) di una riga del risultato: «<50» → (0, 50); «2.100» → (2100, None)."""
    pulita = _ALTRO.sub(" ", riga)
    if m := _POTENZA.search(pulita) or _SCIENTIFICO.search(pulita):
        return int(Decimal(m[1].replace(",", ".")) * 10 ** int(m[2])), None
    if m := re.search(rf"(?:<|&lt;|inferiore a)\s*({_NUMERO})", pulita, re.I):
        return 0, int(_valore(m[1]))
    if NON_RILEVATA.search(pulita):
        return 0, None
    u = _UNITA.search(pulita)
    if u:
        prima, dopo = re.findall(_NUMERO, pulita[:u.start()]), re.findall(_NUMERO, pulita[u.end():])
        # il numero accanto all'unità: prima (2100 UFC/L) o dopo (UFC/L 2100)
        if re.search(rf"(?:{_NUMERO})\s*$", pulita[:u.start()].rstrip(" ±")):
            return int(_valore(prima[-1])), None
        if dopo:
            return int(_valore(dopo[0])), None
        return (int(_valore(prima[-1])), None) if prima else None
    n = re.findall(_NUMERO, pulita)
    return (int(_valore(n[0])), None) if len(n) == 1 else None


def legionella(testo: list[str]) -> dict[str, Any]:
    """Il risultato più alto fra le righe della Legionella (spp, pneumophila, sierogruppi), con la riga letta."""
    trovati: list[tuple[int, int | None, str]] = []
    for i, r in enumerate(testo):
        if not re.search(r"legionell", r, re.I):
            continue
        insieme = r
        ris = _risultato(r) if _UNITA.search(r) or NON_RILEVATA.search(r) or "<" in r else None
        if ris is None:
            # il valore può stare sulla riga dopo; non se è quella di un altro parametro della Legionella
            for s in testo[i + 1:i + 3]:
                if re.search(r"legionell", s, re.I):
                    break
                if _UNITA.search(s) or "<" in s or NON_RILEVATA.search(s):
                    ris, insieme = _risultato(s), f"{r} {s}"
                    break
        if ris is not None:
            trovati.append((*ris, insieme))
    if not trovati:
        return {"ufc_l": None, "limite": None, "specie": None, "letto": None}
    ufc, limite, riga = max(trovati, key=lambda t: t[0])
    specie = None
    if ufc > 0:
        # la specie dalla riga più precisa fra quelle positive
        precise = [t[2] for t in trovati if t[0] > 0 and re.search(r"pneumophila|sierogr|sg\b", t[2], re.I)]
        if precise and (m := re.search(r"L(?:egionella|\.)\s*pneumophila(?:[^\d<]{0,30}(?:sierogrupp\w*|sg\.?|sgr\.?)\s*\d+(?:\s*[-–]\s*\d+)?)?", precise[0], re.I)):
            specie = re.sub(r"\s+", " ", m[0])[:80]
    return {"ufc_l": ufc, "limite": limite if ufc == 0 else None, "specie": specie, "letto": riga[:200]}


def _acqua(*testi: str | None) -> str | None:
    t = " ".join(x for x in testi if x).lower()
    calda = re.search(r"\bcald[ao]\b|\bacs\b|ricircolo|bollitore|boiler", t)
    fredda = re.search(r"\bfredd[ao]\b|\bafs\b", t)
    if re.search(r"\btorr[ei]\b|evaporativ", t):
        return "altro"
    return None if bool(calda) == bool(fredda) else "calda" if calda else "fredda"


def estrai(testo: list[str], nome_file: str = "", cartella: str = "") -> dict[str, Any]:
    """I valori di un campione da un rapporto di prova, con i `dubbi` da controllare."""
    dubbi: list[str] = []
    d: dict[str, Any] = {"nome": nome_file}
    # numero del rapporto: dal testo, altrimenti dal nome del file
    r = _dopo(testo, r"(?:rapporto\s+di\s+prova|test\s+report|certificato\s+di\s+analisi)\s*(?:n[.°º]*r?[.°º]*|numero)?")
    m = re.match(r"(?=\S*\d)[A-Z0-9][\w/.-]{3,29}", r or "", re.I)
    dal_nome = re.match(r"(?=\w*\d{4})(\w{6,20})(?=[-_ .]|$)", nome_file)
    d["rapporto"] = m[0].rstrip(".-/") if m else dal_nome[1] if dal_nome else None
    quando = _dopo(testo, r"data\s+(?:e\s+ora\s+)?(?:(?:di|del|inizio)\s+)?(?:prelievo|campionamento)|prelevato\s+il|campionato\s+il|campionamento\s+del")
    d["data"] = prima_data(quando)
    if d["data"] is None:
        c = re.search(r"(20\d{2})[_.-](\d{2})[_.-](\d{2})", f"{cartella}/{nome_file}")
        try:
            d["data"] = date(int(c[1]), int(c[2]), int(c[3])) if c else None
        except ValueError:
            pass
        dubbi.append("data presa dal nome della cartella" if d["data"] else "manca la data del prelievo")
    if d["data"] and d["data"] > date.today():
        dubbi.append("la data è nel futuro")
        d["data"] = None
    punto = _dopo(testo, r"punto\s+(?:di\s+)?(?:prelievo|campionamento)|luogo\s+(?:di|del)\s+(?:prelievo|campionamento)|descrizione\s+(?:del\s+)?campione"
                  r"|identificazione\s+(?:del\s+)?campione|denominazione\s+(?:del\s+)?campione", r"data\s+(?:di|del)")
    d["punto"] = re.sub(r"\s+", " ", punto)[:150] if punto else None
    if not d["punto"]:
        dubbi.append("manca il punto di prelievo")
    matrice = _dopo(testo, r"matrice|tipo\s+(?:di\s+)?campione|natura\s+(?:del\s+)?campione")
    d["acqua"] = _acqua(d["punto"], matrice)
    if d["acqua"] is None:
        dubbi.append("acqua calda o fredda?")
    t = " ".join(x for x in (d["punto"], matrice) if x).lower()
    d["filtro"] = "senza filtro" if re.search(r"senza\s+filtro|s/f\b", t) else "con filtro" if re.search(r"con\s+filtro|c/f\b", t) else None
    d["punto_tipo"] = ("impianto (dopo scorrimento)" if re.search(r"\(?impianto\)?|dopo\s+scorrimento|post[- ]?flussaggio", t)
                       else "utenza (senza scorrimento)" if re.search(r"\(?utenza\)?|senza\s+scorrimento|istantaneo", t) else None)  # fmt: skip
    d["temperatura"] = None
    for x in testo:
        if re.search(r"temperatura", x, re.I) and not re.search(r"trasport|ricevimento|incubaz|arrivo|conservaz|accettaz", x, re.I):
            v = re.search(r"(\d{1,2}(?:[.,]\d)?)\s*°?\s*C\b", x) or re.search(r"°\s*C\D{0,10}(\d{1,2}(?:[.,]\d)?)\b", x)
            if v:
                d["temperatura"] = float(v[1].replace(",", "."))
                break
    d["biocida_mg_l"] = None
    for x in testo:
        if re.search(r"cloro\s+(?:residuo|libero|attivo)|biossido|monocloram|clorammin", x, re.I) and (v := re.search(r"(\d+[.,]\d+|\d+)\s*mg\s*/\s*l", x, re.I) or re.search(
                r"mg\s*/\s*l\D{0,5}(\d+[.,]\d+|\d+)", x, re.I)):  # fmt: skip
            if "<" not in x[:v.start(1)][-3:]:
                d["biocida_mg_l"] = float(v[1].replace(",", "."))
            break
    d |= legionella(testo)
    if d["ufc_l"] is None:
        dubbi.append("non trovo il valore della Legionella")
    d["dubbi"] = dubbi
    return d


def leggi(contenuto: bytes, nome_file: str, cartella: str = "") -> dict[str, Any]:
    testo, con_ocr = testo_pdf(contenuto)
    if not testo:
        return {"nome": nome_file, "dubbi": ["PDF non leggibile: scrivi i valori a mano"], "ocr": con_ocr, **dict.fromkeys(
            ("rapporto", "data", "punto", "acqua", "filtro", "punto_tipo", "temperatura", "biocida_mg_l", "ufc_l", "limite", "specie", "letto"))}  # fmt: skip
    d = estrai(testo, nome_file, cartella)
    d["ocr"] = con_ocr
    if not re.search(r"legionell", " ".join(testo), re.I):
        d["dubbi"] = ["non è un rapporto sulla Legionella", *d["dubbi"]]
        d["estraneo"] = True
    elif con_ocr:
        d["dubbi"].append("scansione: controlla tutti i valori")
    return d
