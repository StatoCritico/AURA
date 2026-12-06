"""Pseudonimizzazione reversibile prima di un invio verso un modello esterno (relazione rev. 2, C4).

`pseudonimizza(testo)` sostituisce i dati personali con segnaposto coerenti e stabili
(`[PERSONA_01]`, `[CODICE_FISCALE_01]`, `[EMAIL_01]`...: stesso valore → stesso segnaposto, anche
con maiuscole e spazi diversi) e restituisce la [Tabella] per tornare indietro;
`ripristina(testo, tabella)` rimette i valori veri nella risposta del modello e
`segnaposto_sconosciuti(testo, tabella)` segnala quelli che il modello ha inventato o alterato.

Cosa si sostituisce:
- i rilevamenti del riconoscitore C2 (`rileva`) che sono dati di una persona o di un'utenza:
  codici fiscali, IBAN, email, telefoni, POD, PDR, partite IVA (non le marcature «riservato» né i
  termini sanitari, che non identificano nessuno e servono al modello per capire il testo);
- i nomi preceduti da un titolo (sig., dott.ssa, ing., avv....) o seguiti da «nato/a a/il»;
- i dati in più passati da chi chiama ([rilevamenti_extra]): nomi trovati dal modello interno
  (`common.dati_personali`), un elenco di nomi noti, altri rilevamenti; ogni loro ripetizione
  nel testo diventa lo stesso segnaposto.

La tabella vive **solo in memoria** per la durata della richiesta: non va salvata nel database,
scritta nei log o inviata. Per questo la sua rappresentazione testuale non mostra i valori e non
si può serializzare con pickle.

Limiti: i nomi senza titolo si trovano solo con il modello interno o con un elenco di nomi; il
cognome da solo, dopo il nome completo, prende un segnaposto diverso (o nessuno). I dati
pseudonimizzati restano dati personali (GDPR, considerando 26): la misura riduce il rischio, non
cambia la base giuridica del trattamento (progettazione/aura_riservatezza.md, C4).
"""

from __future__ import annotations

import contextvars
import json
import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from common.riservatezza.rilevatore import (
    CODICE_FISCALE,
    EMAIL,
    IBAN,
    PARTITA_IVA,
    PDR,
    POD,
    TELEFONO,
    rileva,
)

PERSONA = "PERSONA"
INDIRIZZO = "INDIRIZZO"
DATA_NASCITA = "DATA_NASCITA"
DOCUMENTO = "DOCUMENTO"

# Categorie del riconoscitore che diventano segnaposto
CATEGORIE_RILEVATORE = (CODICE_FISCALE, IBAN, EMAIL, TELEFONO, POD, PDR, PARTITA_IVA)
# Categorie del rilevamento con il modello (common.llm.CategoriaDato) → categoria del segnaposto.
# Le altre (SALUTE, CONDIZIONE_ECONOMICA...) sono frasi: sostituirle toglierebbe il senso al testo.
CATEGORIE_MODELLO = {
    "NOME": PERSONA, "CODICE_FISCALE": CODICE_FISCALE, "DATA_DI_NASCITA": DATA_NASCITA, "INDIRIZZO": INDIRIZZO,
    "TELEFONO": TELEFONO, "EMAIL": EMAIL, "IBAN": IBAN, "DOCUMENTO": DOCUMENTO,
}  # fmt: skip

# Un segnaposto: [CATEGORIA_NN]. In lettura si accettano le piccole alterazioni dei modelli
# (spazi dentro le parentesi, una cifra sola, parentesi mancanti) purché sia una parola intera.
_RE_SEGNAPOSTO = re.compile(r"\[([A-Z][A-Z_]*?)_(\d{1,4})\]")
_RE_SEGNAPOSTO_LIBERO = re.compile(
    r"\[\s*([A-Z][A-Z_]*?)_(\d{1,4})\s*\]"  # tra parentesi
    r"|(?<!\w)([A-Z][A-Z_]*?)_(\d{1,4})(?!\w)"  # senza parentesi (o con una sola)
)

# Nome dopo un titolo, o prima di «nato/a a/il». Volutamente stretto: i ruoli generici
# (dipendente, utente...) sono seguiti spesso da parole maiuscole che non sono nomi.
_NOME = r"[A-ZÀ-Ý][a-zà-ÿ'’]+(?:\s+(?:de|di|da|del|della|dello|van|von|De|Di|Da|Del|Della)?\s*[A-ZÀ-Ý][a-zà-ÿ'’]+)?"
_RE_PERSONA_TITOLO = re.compile(
    r"\b(?i:sig(?:\.|nor|nora|\.ra|ra\.?)|dott(?:\.|or|ssa|\.ssa)|dr\.|prof(?:\.|essor|\.ssa|essoressa)|"
    r"ing\.|avv\.|arch\.|geom\.|(?:il|la)\s+sottoscritt[oa])\s+(" + _NOME + ")"
)
_RE_PERSONA_NATO = re.compile(r"\b(" + _NOME + r"),?\s+nat[oa]\s+(?:a|il)\b")


class Tabella:
    """Corrispondenza segnaposto → valore vero, solo in memoria.

    `repr` e `str` non mostrano i valori; pickle è vietato (la tabella non deve uscire dal
    processo né finire in una coda o in una cache)."""

    def __init__(self) -> None:
        self._valori: dict[str, str] = {}  # "[PERSONA_01]" → "Mario Rossi"
        self._chiavi: dict[tuple[str, str], str] = {}  # (categoria, forma normalizzata) → segnaposto
        self._contatori: dict[str, int] = {}
        self.preesistenti: frozenset[tuple[str, int]] = frozenset()  # segnaposto già nel testo originale

    # --- costruzione ---
    def segnaposto(self, categoria: str, valore: str) -> str:
        chiave = (categoria, normalizza(categoria, valore))
        if chiave in self._chiavi:
            return self._chiavi[chiave]
        n = self._contatori.get(categoria, 0) + 1
        while (categoria, n) in self.preesistenti:
            n += 1
        self._contatori[categoria] = n
        s = f"[{categoria}_{n:02d}]"
        self._chiavi[chiave] = s
        self._valori[s] = valore
        return s

    # --- lettura ---
    def valore(self, categoria: str, numero: int) -> str | None:
        return self._valori.get(f"[{categoria}_{numero:02d}]")

    def segnaposti(self) -> list[str]:
        return list(self._valori)

    def categorie(self) -> dict[str, int]:
        """Quanti segnaposto per categoria (senza i valori: si può mostrare o registrare)."""
        conteggio: dict[str, int] = {}
        for s in self._valori:
            cat = s[1:].rsplit("_", 1)[0]
            conteggio[cat] = conteggio.get(cat, 0) + 1
        return conteggio

    def coppie(self) -> list[tuple[str, str]]:
        """Segnaposto e valore: solo per mostrarli a chi ha scritto il testo (prova dell'amministratore)."""
        return list(self._valori.items())

    def __len__(self) -> int:
        return len(self._valori)

    def __bool__(self) -> bool:
        return bool(self._valori)

    def __repr__(self) -> str:
        return f"<Tabella dei segnaposto: {len(self._valori)} valori, non mostrati>"

    __str__ = __repr__

    def __reduce__(self):
        raise TypeError("La tabella dei segnaposto resta in memoria: non si serializza")


def normalizza(categoria: str, valore: str) -> str:
    """Forma per confrontare due valori: senza maiuscole e senza spazi (o punti e trattini nei
    codici); nei telefoni senza il prefisso internazionale italiano."""
    v = valore.replace("’", "'").casefold()
    if categoria == EMAIL:
        return v.strip()
    if categoria in (PERSONA, INDIRIZZO, DATA_NASCITA):
        return re.sub(r"\s+", " ", v).strip(" ,.")
    v = re.sub(r"[\s.\-/()]", "", v)
    if categoria == TELEFONO:
        v = re.sub(r"^(?:\+|00)39", "", v)
    if categoria == PARTITA_IVA:
        v = v.removeprefix("it")
    return v


@dataclass(frozen=True)
class _Intervallo:
    inizio: int
    fine: int
    categoria: str
    valore: str


def segnaposto_presenti(testo: str | None) -> frozenset[tuple[str, int]]:
    """Segnaposto ([CATEGORIA_NN]) già presenti in un testo, come (categoria, numero)."""
    return frozenset((m.group(1), int(m.group(2))) for m in _RE_SEGNAPOSTO.finditer(testo or ""))


def _regex_valore(categoria: str, valore: str) -> re.Pattern[str]:
    """Espressione che trova le ripetizioni di [valore] con maiuscole e spazi diversi."""
    if categoria in (PERSONA, INDIRIZZO, DATA_NASCITA):
        pezzi = [re.escape(p).replace("'", "['’]") for p in valore.replace("’", "'").split()]
        corpo = r"\s+".join(pezzi)
    elif categoria == EMAIL:
        corpo = re.escape(valore.strip())
    else:  # codici: spazi, punti e trattini facoltativi fra un carattere e l'altro
        caratteri = [re.escape(c) for c in re.sub(r"[\s.\-/()]", "", valore)]
        corpo = r"[\s.\-/]?".join(caratteri)
    return re.compile(rf"(?<![\w@]){corpo}(?![\w@])", re.IGNORECASE)


def _extra(rilevamenti_extra: Iterable[Any] | None) -> list[tuple[str, str]]:
    """(categoria, valore) dai dati in più: stringhe (nomi), coppie, oggetti con categoria e testo."""
    risultato: list[tuple[str, str]] = []
    for r in rilevamenti_extra or ():
        if isinstance(r, str):
            categoria, valore = PERSONA, r
        elif isinstance(r, (tuple, list)) and len(r) == 2:
            categoria, valore = r
        else:
            categoria, valore = getattr(r, "categoria", None), getattr(r, "testo", None)
        if not isinstance(valore, str) or not valore.strip() or not isinstance(categoria, str):
            continue
        categoria = CATEGORIE_MODELLO.get(categoria, categoria)
        if categoria not in CATEGORIE_RILEVATORE and categoria not in CATEGORIE_MODELLO.values():
            continue  # frasi (salute, condizione economica...) e categorie sconosciute: si lasciano
        valore = valore.strip()
        if len(re.sub(r"\W", "", valore)) < 3:
            continue  # troppo corto: sostituirlo spezzerebbe parole qualsiasi
        risultato.append((categoria, valore))
    return risultato


def _scegli(intervalli: list[_Intervallo], occupati: list[tuple[int, int]]) -> list[_Intervallo]:
    """Intervalli senza sovrapposizioni: vince il più lungo, poi il primo. Non tocca gli [occupati]
    (segnaposto già presenti nel testo originale)."""
    scelti: list[_Intervallo] = []
    for i in sorted(intervalli, key=lambda i: (-(i.fine - i.inizio), i.inizio)):
        if i.fine <= i.inizio:
            continue
        if any(i.inizio < b and a < i.fine for a, b in occupati):
            continue
        if all(i.fine <= s.inizio or i.inizio >= s.fine for s in scelti):
            scelti.append(i)
    return sorted(scelti, key=lambda i: i.inizio)


def pseudonimizza(testo: str | None, *, rilevamenti_extra: Iterable[Any] | None = None,
                  tabella: Tabella | None = None) -> tuple[str, Tabella]:  # fmt: skip
    """Il testo con i dati personali sostituiti da segnaposto e la tabella per ripristinarli.

    [rilevamenti_extra]: nomi (stringhe), coppie (categoria, valore) o oggetti con `categoria` e
    `testo` (es. `DatoPersonale` di common.dati_personali, `Rilevamento`); categorie del modello
    come NOME diventano PERSONA. [tabella]: una tabella da continuare (più testi della stessa
    richiesta, es. i messaggi di una conversazione, con gli stessi segnaposto)."""
    tabella = tabella if tabella is not None else Tabella()
    if not testo:
        return testo or "", tabella
    # segnaposto già presenti nel testo: restano come sono e la numerazione li salta
    occupati = [(m.start(), m.end()) for m in _RE_SEGNAPOSTO.finditer(testo)]
    tabella.preesistenti = tabella.preesistenti | segnaposto_presenti(testo)

    candidati = [_Intervallo(r.inizio, r.fine, r.categoria, r.testo) for r in rileva(testo)
                 if r.categoria in CATEGORIE_RILEVATORE]  # fmt: skip
    for rx in (_RE_PERSONA_TITOLO, _RE_PERSONA_NATO):
        candidati += [_Intervallo(m.start(1), m.end(1), PERSONA, m.group(1)) for m in rx.finditer(testo)]
    for categoria, valore in _extra(rilevamenti_extra):
        candidati += [_Intervallo(m.start(), m.end(), categoria, m.group()) for m in _regex_valore(categoria, valore).finditer(testo)]
    scelti = _scegli(candidati, occupati)
    # coerenza: ogni ripetizione di un valore trovato diventa lo stesso segnaposto, anche dove il
    # riconoscitore non l'avrebbe visto (es. un telefono ripetuto senza la parola «tel.»)
    ripetizioni = []
    for i in {(s.categoria, normalizza(s.categoria, s.valore)): s for s in scelti}.values():
        ripetizioni += [_Intervallo(m.start(), m.end(), i.categoria, m.group())
                        for m in _regex_valore(i.categoria, i.valore).finditer(testo)]  # fmt: skip
    scelti = _scegli(scelti + ripetizioni, occupati)

    parti, fine = [], 0
    for i in scelti:
        parti += [testo[fine : i.inizio], tabella.segnaposto(i.categoria, i.valore)]
        fine = i.fine
    parti.append(testo[fine:])
    return "".join(parti), tabella


def _sostituzioni(testo: str, tabella: Tabella, sostituisci) -> tuple[str, list[str]]:
    sconosciuti: list[str] = []

    def uno(m: re.Match) -> str:
        tra_parentesi = m.group(1) is not None
        categoria = m.group(1) if tra_parentesi else m.group(3)
        numero = int(m.group(2) if tra_parentesi else m.group(4))
        valore = tabella.valore(categoria, numero)
        if valore is not None:
            return sostituisci(valore)
        if tra_parentesi and (categoria, numero) not in tabella.preesistenti:
            sconosciuti.append(f"[{categoria}_{m.group(2)}]")
        return m.group()

    return _RE_SEGNAPOSTO_LIBERO.sub(uno, testo), sconosciuti


def ripristina(testo: str | None, tabella: Tabella) -> str:
    """Il testo con i valori veri al posto dei segnaposto della tabella. I segnaposto che non
    sono nella tabella restano come sono (vedi segnaposto_sconosciuti)."""
    if not testo or not tabella:
        return testo or ""
    return _sostituzioni(testo, tabella, lambda v: v)[0]


def segnaposto_sconosciuti(testo: str | None, tabella: Tabella) -> list[str]:
    """Segnaposto nel testo (risposta del modello) che non sono nella tabella: inventati dal
    modello, o con un numero che non esiste. Esclusi quelli già presenti nel testo originale."""
    if not testo:
        return []
    visti: list[str] = []
    for s in _sostituzioni(testo, tabella, lambda v: v)[1]:
        if s not in visti:
            visti.append(s)
    return visti


def ripristina_valori(dati: Any, tabella: Tabella, sconosciuti: list[str] | None = None) -> Any:
    """Ripristina dentro i valori di testo (e le chiavi) di un dato JSON: dizionari, elenchi, stringhe."""
    if isinstance(dati, str):
        if sconosciuti is not None:
            sconosciuti += [s for s in segnaposto_sconosciuti(dati, tabella) if s not in sconosciuti]
        return ripristina(dati, tabella)
    if isinstance(dati, dict):
        return {ripristina_valori(k, tabella, sconosciuti) if isinstance(k, str) else k:
                ripristina_valori(v, tabella, sconosciuti) for k, v in dati.items()}  # fmt: skip
    if isinstance(dati, list):
        return [ripristina_valori(v, tabella, sconosciuti) for v in dati]
    return dati


def ripristina_risposta(testo: str, tabella: Tabella, *, json_atteso: bool = False) -> tuple[str, list[str]]:
    """Risposta del modello ripristinata e segnaposto sconosciuti.

    [json_atteso]: la risposta è un oggetto JSON (risposte con schema): si ripristina dentro i
    valori di testo e si riscrive il JSON, così un valore con virgolette o barre non rompe la
    sintassi; se non si riesce a leggere, sostituzione nel testo con i valori in forma JSON."""
    if not tabella:
        return testo, []
    if json_atteso:
        inizio, fine = testo.find("{"), testo.rfind("}")
        if inizio != -1 and fine > inizio:
            try:
                dati = json.loads(testo[inizio : fine + 1])
            except ValueError:
                dati = None
            if isinstance(dati, dict):
                sconosciuti: list[str] = []
                ripristinati = ripristina_valori(dati, tabella, sconosciuti)
                return json.dumps(ripristinati, ensure_ascii=False), sconosciuti
        nuovo, sconosciuti = _sostituzioni(testo, tabella, lambda v: json.dumps(v, ensure_ascii=False)[1:-1])
        return nuovo, list(dict.fromkeys(sconosciuti))
    return ripristina(testo, tabella), segnaposto_sconosciuti(testo, tabella)


def avviso_sconosciuti(sconosciuti: list[str]) -> str:
    """Nota per chi legge la risposta (senza valori: solo i segnaposto)."""
    elenco = ", ".join(sconosciuti[:10]) + (" e altri" if len(sconosciuti) > 10 else "")
    return (f"[Nota di AURA: la risposta del modello esterno contiene segnaposto che non corrispondono a dati "
            f"del testo inviato ({elenco}): controllare quei punti.]")  # fmt: skip


# --- nomi noti e avvisi della richiesta in corso -----------------------------------------------------

_NOMI_NOTI: contextvars.ContextVar[tuple[str, ...]] = contextvars.ContextVar("pseudonimi_nomi_noti", default=())
_AVVISI: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar("pseudonimi_avvisi", default=None)


@contextmanager
def con_nomi_noti(nomi: Iterable[str]) -> Iterator[None]:
    """Nomi di persona da pseudonimizzare negli invii al modello esterno dentro il blocco (es. le
    parti di una pratica che chi chiama conosce già)."""
    token = _NOMI_NOTI.set(_NOMI_NOTI.get() + tuple(n for n in nomi if n and n.strip()))
    try:
        yield
    finally:
        _NOMI_NOTI.reset(token)


def nomi_noti() -> tuple[str, ...]:
    return _NOMI_NOTI.get()


@contextmanager
def raccogli_avvisi() -> Iterator[list[str]]:
    """Raccoglie gli avvisi del ripristino (segnaposto sconosciuti nelle risposte con schema JSON,
    che non possono contenere una nota) delle richieste fatte dentro il blocco."""
    avvisi: list[str] = []
    token = _AVVISI.set(avvisi)
    try:
        yield avvisi
    finally:
        _AVVISI.reset(token)


def annota_avviso(avviso: str) -> None:
    raccolti = _AVVISI.get()
    if raccolti is not None:
        raccolti.append(avviso)

