"""Riconoscitore deterministico dei dati sensibili (relazione rev. 2, C2).

Espressioni regolari e controlli di validità, senza modello: veloce, ripetibile, usabile
prima di qualunque uscita (C1), per scegliere il modello (C3), per oscurare un testo da
salvare (registro delle ricerche) e, in seguito, per la pseudonimizzazione (C4).

Ogni rilevamento ha una **forza**:
- `forte`: il dato identifica una persona o il testo è marcato come riservato (codice fiscale
  valido, IBAN valido, marcature esplicite come «strettamente riservato»);
- `debole`: dato che da solo non basta a dire che il testo è riservato, ma va valutato
  (email, telefoni, POD, PDR, partite IVA, codici fiscali con il carattere di controllo
  sbagliato, termini clinici vicino a un nome o a un codice fiscale, «riservato» senza altro).

Come l'hook `privacy-check.js` di BetterCallClaude Italia, le parole comuni (riservato, PDR,
partita IVA a 11 cifre) contano solo con un **discriminante** vicino (la parola PDR, «P.IVA»,
un nome di persona nella stessa frase...), per non segnalare ogni testo amministrativo.

Limiti: le espressioni regolari non trovano tutto (nomi senza titolo, indirizzi, dati
scritti in modi insoliti) e possono sbagliare: il riconoscitore riduce il rischio, non
sostituisce la valutazione di chi tratta i dati (progettazione/aura_riservatezza.md).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

FORTE = "forte"
DEBOLE = "debole"

# Categorie (stessi nomi di common/llm.py CategoriaDato dove coincidono)
CODICE_FISCALE = "CODICE_FISCALE"
IBAN = "IBAN"
POD = "POD"
PDR = "PDR"
PARTITA_IVA = "PARTITA_IVA"
EMAIL = "EMAIL"
TELEFONO = "TELEFONO"
MARCATURA_RISERVATO = "MARCATURA_RISERVATO"
SALUTE = "SALUTE"
NUMERO = "NUMERO"  # solo con oscura(numeri_lunghi=True): numeri lunghi qualsiasi

CATEGORIE = (CODICE_FISCALE, IBAN, POD, PDR, PARTITA_IVA, EMAIL, TELEFONO, MARCATURA_RISERVATO, SALUTE)


@dataclass(frozen=True)
class Rilevamento:
    categoria: str
    forza: str  # 'forte' | 'debole'
    testo: str
    inizio: int
    fine: int


# --- controlli di validità -----------------------------------------------------------------

_DISPARI = {
    **dict(zip("0123456789", (1, 0, 5, 7, 9, 13, 15, 17, 19, 21))),
    **dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
               (1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 2, 4, 18, 20, 11, 3, 6, 8, 12, 14, 16, 10, 22, 25, 24, 23))),
}  # fmt: skip


def _pari(c: str) -> int:
    return int(c) if c.isdigit() else ord(c) - ord("A")


def carattere_controllo_cf(primi15: str) -> str:
    """Carattere di controllo del codice fiscale delle persone fisiche (D.M. 23/12/1976)."""
    s = primi15.upper()
    totale = sum(_DISPARI[c] if i % 2 == 0 else _pari(c) for i, c in enumerate(s))
    return chr(ord("A") + totale % 26)


def cf_valido(cf: str) -> bool:
    cf = cf.upper()
    return len(cf) == 16 and carattere_controllo_cf(cf[:15]) == cf[15]


def iban_valido(iban: str) -> bool:
    """Controllo modulo 97 (ISO 13616)."""
    s = re.sub(r"\s", "", iban).upper()
    if len(s) < 15 or not s[:2].isalpha() or not s[2:4].isdigit():
        return False
    numero = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(numero) % 97 == 1


def piva_valida(piva: str) -> bool:
    """Cifra di controllo della partita IVA (11 cifre)."""
    if not re.fullmatch(r"\d{11}", piva) or piva == "0" * 11:
        return False
    somma = 0
    for i, c in enumerate(piva[:10]):
        n = int(c)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        somma += n
    return (10 - somma % 10) % 10 == int(piva[10])


# --- espressioni -----------------------------------------------------------------------------

_F = re.IGNORECASE
# Omocodia: le cifre del codice possono essere sostituite da L M N P Q R S T U V
_N = "[0-9LMNPQRSTUV]"
_RE_CF = re.compile(rf"(?<![A-Z0-9])[A-Z]{{6}}{_N}{{2}}[A-Z]{_N}{{2}}[A-Z]{_N}{{3}}[A-Z](?![A-Z0-9])", _F)
# IBAN: italiano e di San Marino (27 caratteri, anche a gruppi di 4) e degli altri paesi (compatti)
_RE_IBAN_IT = re.compile(
    r"(?<![A-Z0-9])(?:IT|SM)\d{2}[ ]?[A-Z]\d{3}[ ]?(?:\d{4}[ ]?){2}(?:[0-9A-Z]{4}[ ]?){2}[0-9A-Z]{3}(?![A-Z0-9])", _F
)
_RE_IBAN = re.compile(r"(?<![A-Z0-9])[A-Z]{2}\d{2}[A-Z0-9]{11,30}(?![A-Z0-9])", _F)
_RE_POD = re.compile(r"(?<![A-Z0-9])IT\d{3}E\d{7,8}[A-Z]?(?![A-Z0-9])", _F)
_RE_PDR = re.compile(r"(?<!\d)\d{14}(?!\d)")
_CONTESTO_PDR = re.compile(r"\bP\.?\s?D\.?\s?R\b\.?|punto\s+di\s+riconsegna", _F)
_RE_PIVA = re.compile(r"(?<![\dA-Z])(?:IT\s?)?(\d{11})(?!\d)", _F)
_CONTESTO_PIVA = re.compile(
    r"\bP\.?\s?IVA\b|\bP\.\s?I\.|partita\s+I\.?V\.?A\.?|\bC\.\s?F\.|\bcod(?:ice|\.)\s*fisc(?:ale|\.)|\bVAT\b", _F
)
_RE_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}(?![\w-])")
# Telefoni: con il prefisso internazionale, oppure con una parola che li annuncia
_RE_TEL_PREFISSO = re.compile(r"(?<![\w+])(?:\+|00)39[\s./-]?[03]\d(?:[\s./-]?\d){4,9}(?!\d)")
_RE_TEL_CONTESTO = re.compile(
    r"\b(?:tel(?:efono|ef)?|cell(?:ulare)?|fax|recapit[oi](?:\s+telefonic[oi])?|n(?:umero|\.)\s*(?:di\s+)?tel(?:efono)?)"
    r"\.?\s*(?:[:.]\s*)?(?:n\.?\s*)?((?:(?:\+|00)39[\s./-]?)?[03]\d(?:[\s./-]?\d){4,9})(?!\d)",
    _F,
)
# Numeri lunghi qualsiasi (solo per oscurare i testi da salvare: registro delle ricerche)
_RE_NUMERO_LUNGO = re.compile(r"(?<![\w])\+?\d[\d .\-/]{5,}\d")

# Marcature di riservatezza. Forti: scritte apposta per dire che il testo non deve uscire.
_MARCATURE_FORTI = re.compile(
    r"\bstrettamente\s+(?:riservat[oaie]|confidenzial[ei])\b"
    r"|\briservatissim[oaie]\b"
    r"|\bnon\s+divulgare\b|\bdivieto\s+di\s+divulgazione\b|\bvietata\s+la\s+(?:divulgazione|diffusione)\b"
    r"|\bsegreto\s+d['’ ]\s?ufficio\b"
    r"|\b(?:ad|per|solo\s+per|esclusivamente\s+per)\s+uso\s+(?:esclusivamente\s+)?interno\b"
    r"|\buso\s+interno\s+(?:esclusivo|riservato)\b"
    r"|\b(?:documento|nota|comunicazione|allegato|informazion[ei]|contenuto)\s+(?:strettamente\s+)?riservat[oaie]\b"
    r"|\bstrictly\s+confidential\b",
    _F,
)
# Deboli: parole che compaiono anche nei testi normali («posto riservato», «uso interno dei
# locali»): contano solo con un discriminante (un'altra marcatura o una parola di trasmissione)
_MARCATURE_DEBOLI = re.compile(r"\briservat[oaie]\b|\bconfidenzial[ei]\b|\buso\s+interno\b|\bconfidential\b", _F)
_CONTESTO_MARCATURA = re.compile(
    r"\b(?:documento|nota|comunicazione|trasmissione|inoltr\w*|divulga\w*|diffus\w*|segret[oaie]|"
    r"riservatezza|destinatari[oa]?|allegat[oaie])\b",
    _F,
)

# Dati relativi alla salute (art. 9 GDPR): termini clinici, solo con una persona nella stessa frase
_TERMINI_SALUTE = re.compile(
    r"\b(?:diagnos[ie]|ricover[oi]|ricoverat[oaie]|patologi[ae]|referto|referti|anamnesi|prognosi|"
    r"cartella\s+clinica|malattia|malattie|terapi[ae]|invalidit[aà]|disabilit[aà]|handicap|"
    r"certificato\s+medico|sieropositiv[oaie]|HIV|oncologic[oaie]|tumore|tumori|psichiatric[oaie]|"
    r"tossicodipenden\w+|gravidanza|infortunio|esenzione\s+per\s+patologia|L\.?\s*104)\b",
    _F,
)
# Persona: titolo o ruolo seguito da un nome con l'iniziale maiuscola, oppure «nato/a a»
_PERSONA = re.compile(
    r"\b(?i:sig(?:\.|nor|nora|\.ra|ra\.?)|dott(?:\.|or|ssa|\.ssa)|dr\.|prof(?:\.|essor|\.ssa|essoressa)|"
    r"ing\.|avv\.|paziente|assistit[oa]|dipendente|lavorat(?:ore|rice)|utente|richiedente|"
    r"(?:il|la)\s+sottoscritt[oa])\s+[A-ZÀ-Ý][a-zà-ÿ'’]+(?:\s+[A-ZÀ-Ý][a-zà-ÿ'’]+)?"
    r"|\b[A-ZÀ-Ý][a-zà-ÿ'’]+\s+[A-ZÀ-Ý][a-zà-ÿ'’]+,?\s+nat[oa]\s+(?:a|il)\b",
)
# Fine di una frase: punto, punto e virgola, a capo doppio (le abbreviazioni come «sig.» non
# chiudono la frase perché sono seguite da una maiuscola nel nome: si accetta l'approssimazione)
_FINE_FRASE = re.compile(r"(?<!\b[A-Za-z])(?<!\bsig)(?<!\bdott)(?<!\bing)(?<!\bavv)(?<!\bprof)[.;!?](?=\s+[A-Z0-9])|\n\s*\n")

_VICINO = 40  # caratteri prima del numero in cui cercare la parola che lo annuncia


def _prima(testo: str, inizio: int, quanto: int = _VICINO) -> str:
    return testo[max(0, inizio - quanto) : inizio]


def _frasi(testo: str) -> list[tuple[int, int]]:
    """Intervalli (inizio, fine) delle frasi del testo."""
    intervalli, inizio = [], 0
    for m in _FINE_FRASE.finditer(testo):
        intervalli.append((inizio, m.end()))
        inizio = m.end()
    intervalli.append((inizio, len(testo)))
    return intervalli


def _codici_fiscali(testo: str) -> Iterable[Rilevamento]:
    for m in _RE_CF.finditer(testo):
        forza = FORTE if cf_valido(m.group()) else DEBOLE
        yield Rilevamento(CODICE_FISCALE, forza, m.group(), m.start(), m.end())


def _iban(testo: str) -> Iterable[Rilevamento]:
    visti: list[tuple[int, int]] = []
    for rx in (_RE_IBAN_IT, _RE_IBAN):
        for m in rx.finditer(testo):
            if any(a <= m.start() < b for a, b in visti):
                continue
            valore = m.group().rstrip()
            if iban_valido(valore):
                forza = FORTE
            elif rx is _RE_IBAN_IT or re.search(r"\bIBAN\b", _prima(testo, m.start()), _F):
                forza = DEBOLE  # forma di IBAN con un errore: va comunque guardato
            else:
                continue
            visti.append((m.start(), m.start() + len(valore)))
            yield Rilevamento(IBAN, forza, valore, m.start(), m.start() + len(valore))


def _pod(testo: str) -> Iterable[Rilevamento]:
    for m in _RE_POD.finditer(testo):
        yield Rilevamento(POD, DEBOLE, m.group(), m.start(), m.end())


def _pdr(testo: str) -> Iterable[Rilevamento]:
    for m in _RE_PDR.finditer(testo):
        if _CONTESTO_PDR.search(_prima(testo, m.start())):
            yield Rilevamento(PDR, DEBOLE, m.group(), m.start(), m.end())


def _partite_iva(testo: str) -> Iterable[Rilevamento]:
    for m in _RE_PIVA.finditer(testo):
        if piva_valida(m.group(1)) and _CONTESTO_PIVA.search(_prima(testo, m.start())):
            yield Rilevamento(PARTITA_IVA, DEBOLE, m.group(), m.start(), m.end())


def _email(testo: str) -> Iterable[Rilevamento]:
    for m in _RE_EMAIL.finditer(testo):
        yield Rilevamento(EMAIL, DEBOLE, m.group(), m.start(), m.end())


def _telefoni(testo: str) -> Iterable[Rilevamento]:
    for m in _RE_TEL_PREFISSO.finditer(testo):
        yield Rilevamento(TELEFONO, DEBOLE, m.group(), m.start(), m.end())
    for m in _RE_TEL_CONTESTO.finditer(testo):
        yield Rilevamento(TELEFONO, DEBOLE, m.group(1), m.start(1), m.end(1))


def _marcature(testo: str) -> Iterable[Rilevamento]:
    forti = [(m.start(), m.end()) for m in _MARCATURE_FORTI.finditer(testo)]
    for a, b in forti:
        yield Rilevamento(MARCATURA_RISERVATO, FORTE, testo[a:b], a, b)
    deboli = [m for m in _MARCATURE_DEBOLI.finditer(testo) if not any(a <= m.start() < b for a, b in forti)]
    # discriminante: un'altra marcatura nel testo o una parola di trasmissione vicina
    for m in deboli:
        intorno = testo[max(0, m.start() - 60) : m.end() + 60]
        if forti or len(deboli) >= 2 or _CONTESTO_MARCATURA.search(intorno):
            yield Rilevamento(MARCATURA_RISERVATO, DEBOLE, m.group(), m.start(), m.end())


def _salute(testo: str, codici: list[Rilevamento]) -> Iterable[Rilevamento]:
    for a, b in _frasi(testo):
        frase = testo[a:b]
        if not _TERMINI_SALUTE.search(frase):
            continue
        if not (_PERSONA.search(frase) or any(a <= c.inizio < b for c in codici)):
            continue
        for m in _TERMINI_SALUTE.finditer(frase):
            yield Rilevamento(SALUTE, DEBOLE, m.group(), a + m.start(), a + m.end())


def _senza_sovrapposizioni(rilevamenti: list[Rilevamento]) -> list[Rilevamento]:
    """Se due rilevamenti si sovrappongono resta il più forte, poi il più lungo."""
    ordinati = sorted(rilevamenti, key=lambda r: (r.forza != FORTE, -(r.fine - r.inizio), r.inizio))
    scelti: list[Rilevamento] = []
    for r in ordinati:
        if all(r.fine <= s.inizio or r.inizio >= s.fine for s in scelti):
            scelti.append(r)
    return sorted(scelti, key=lambda r: r.inizio)


def rileva(testo: str | None, *, numeri_lunghi: bool = False) -> list[Rilevamento]:
    """Dati sensibili nel testo, in ordine di posizione, senza sovrapposizioni.

    [numeri_lunghi]: anche tutti i numeri di 7 o più caratteri (categoria NUMERO, debole), per
    oscurare in modo prudente un testo da conservare (registro delle ricerche)."""
    if not testo:
        return []
    codici = list(_codici_fiscali(testo))
    trovati = [*codici, *_iban(testo), *_pod(testo), *_pdr(testo), *_partite_iva(testo), *_email(testo),
               *_telefoni(testo), *_marcature(testo), *_salute(testo, codici)]  # fmt: skip
    if numeri_lunghi:
        trovati += [Rilevamento(NUMERO, DEBOLE, m.group(), m.start(), m.end()) for m in _RE_NUMERO_LUNGO.finditer(testo)]
    return _senza_sovrapposizioni(trovati)


def oscura(testo: str | None, *, segnaposto: str | None = None, numeri_lunghi: bool = False,
           solo_forti: bool = False) -> str:  # fmt: skip
    """Il testo con i rilevamenti (forti e deboli) sostituiti da `[CATEGORIA]`, o da
    [segnaposto] se indicato. [solo_forti]: lascia i deboli."""
    if not testo:
        return testo or ""
    parti, fine = [], 0
    for r in rileva(testo, numeri_lunghi=numeri_lunghi):
        if solo_forti and r.forza != FORTE:
            continue
        parti += [testo[fine : r.inizio], segnaposto or f"[{r.categoria}]"]
        fine = r.fine
    parti.append(testo[fine:])
    return "".join(parti)


def categorie(rilevamenti: Iterable[Rilevamento]) -> list[str]:
    """Categorie distinte, in ordine alfabetico (per il registro: mai il testo)."""
    return sorted({r.categoria for r in rilevamenti})
