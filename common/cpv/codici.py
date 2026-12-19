"""Struttura dei codici CPV del vocabolario principale (regolamento (CE) 213/2008; comunicato ANAC del
9/5/2023): livelli, padre, natura della divisione, cifra di controllo, codici proponibili.

- **Livelli**: divisione XX000000, gruppo XXX00000, classe XXXX0000, categoria XXXXX000; le ultime tre
  cifre danno un grado di precisione maggiore dentro la categoria (qui: «sottocategoria», livello 5).
  Il livello si ricava dalle cifre significative (senza gli zeri finali, almeno 2).
- **Proponibili** (regola in un punto solo: `proponibile()` e le costanti sotto):
  1. la cifra di controllo non è 0: alcune piattaforme regionali di e-procurement non accettano i codici «-0»
     (decisione dell'utente del 19/12/2026; sono 965 su 9454, di ogni livello, es. 03115130-0 Lino);
  2. livello non inferiore alla categoria (comunicato ANAC del 9/5/2023: almeno cinque cifre
     significative). Eccezione (FOGLIE_PROPONIBILI, decisione dell'utente del 19/12/2026): un gruppo
     o una classe senza codici più precisi sotto (335 foglie, es. 50750000-7 Servizi di manutenzione di
     ascensori) è il codice più preciso che esiste, quindi si può proporre;
  3. il codice è valido (non ritirato da una versione nuova del vocabolario).
- **Natura**: forniture = divisioni 03-44 e 48; lavori = 45; servizi = 50-98.
- **Cifra di controllo**: l'Ufficio delle pubblicazioni non la pubblica (SPARQL: solo le 8 cifre).
  Verificata sui 9454 codici del file ufficiale (20/12/2026): somma pesata delle 8 cifre con i pesi
  3, 7, 1, 3, 7, 1, 3, 7, modulo 10 — corrisponde per 8922 codici (94,4%). I 532 che non tornano
  sono interi rami (03.3, 09, 42, 72...) rinumerati nella revisione del 2008, che hanno tenuto la
  cifra di prima con uno scarto costante: per questi vale solo la cifra della fonte. Quindi: la
  cifra della fonte (seme, file di TED, tabella) prevale sempre; quella calcolata si usa solo per un
  codice nuovo che arriva senza, e si segna (`controllo_calcolato`).
"""

from __future__ import annotations

import re

PESI = (3, 7, 1, 3, 7, 1, 3, 7)

LIVELLI = {1: "divisione", 2: "gruppo", 3: "classe", 4: "categoria", 5: "sottocategoria"}
LIVELLO_MINIMO_PROPONIBILE = 4  # categoria
CONTROLLI_ESCLUSI = frozenset("0")  # cifre di controllo non accettate da alcune piattaforme regionali
FOGLIE_PROPONIBILI = True  # gruppi e classi senza codici più precisi sotto: proponibili

FORNITURE, LAVORI, SERVIZI = "forniture", "lavori", "servizi"

# Natura della prestazione del modulo RUP -> natura delle divisioni CPV
NATURE_MODULO = {
    "lavori": LAVORI,
    "servizi": SERVIZI,
    "servizi_intellettuali": SERVIZI,
    "fornitura": FORNITURE,
    "fornitura_posa": FORNITURE,
}
ETICHETTE_NATURA = {
    "lavori": "Lavori",
    "servizi": "Servizi",
    "servizi_intellettuali": "Servizi di natura intellettuale / incarichi professionali",
    "fornitura": "Fornitura (mera)",
    "fornitura_posa": "Fornitura con posa",
}
# Divisioni privilegiate per i servizi di natura intellettuale (senza escludere gli altri servizi):
# 71 architettura e ingegneria, 72 informatica, 73 ricerca e sviluppo, 79 servizi per le imprese
# (consulenza giuridica, contabile...), 85 sanità; 90 per la consulenza ambientale (9071...).
DIVISIONI_INTELLETTUALI = ("71", "72", "73", "79", "85")
# Servizi di installazione e di riparazione/manutenzione: secondari tipici di una fornitura con posa.
DIVISIONI_POSA = ("50", "51")

_RE_CODICE = re.compile(r"^\s*(\d{8})(?:\s*[-‐–/ ]?\s*(\d))?\s*$")


def cifra_controllo(codice8: str) -> str:
    """Cifra di controllo calcolata (pesi 3-7-1, modulo 10): vale per il 94% dei codici; per gli
    altri prevale quella della fonte (vedi il docstring del modulo)."""
    if len(codice8) != 8 or not codice8.isdigit():
        raise ValueError(f"Codice CPV non valido: {codice8!r}")
    return str(sum(int(c) * p for c, p in zip(codice8, PESI)) % 10)


def separa(testo: str | None) -> tuple[str, str | None] | None:
    """(8 cifre, cifra di controllo o None) da "45331000-6", "45331000", "45331000 6"; None se il
    testo non è un codice."""
    m = _RE_CODICE.match(str(testo or ""))
    return (m.group(1), m.group(2)) if m else None


def cifre_significative(codice8: str) -> int:
    return max(2, len(codice8.rstrip("0")))


def livello(codice8: str) -> int:
    """1 divisione, 2 gruppo, 3 classe, 4 categoria, 5 sottocategoria (6-8 cifre significative)."""
    return min(5, cifre_significative(codice8) - 1)


def motivo_non_proponibile(codice8: str, controllo: str, *, foglia: bool = False, valido: bool = True) -> str | None:
    """Perché il codice non si può proporre né scegliere (None: si può). Unico punto della regola."""
    if not valido:
        return "codice non più presente nel vocabolario in vigore"
    if controllo in CONTROLLI_ESCLUSI:
        return "codice con cifra di controllo -0: non accettato da alcune piattaforme regionali di e-procurement"
    if livello(codice8) < LIVELLO_MINIMO_PROPONIBILE and not (FOGLIE_PROPONIBILI and foglia):
        return f"{LIVELLI[livello(codice8)]}: raggruppamento, ANAC chiede almeno la categoria"
    return None


def proponibile(codice8: str, controllo: str, *, foglia: bool = False, valido: bool = True) -> bool:
    return motivo_non_proponibile(codice8, controllo, foglia=foglia, valido=valido) is None


def natura_divisione(codice8: str) -> str:
    d = int(codice8[:2])
    if d == 45:
        return LAVORI
    if d >= 50:
        return SERVIZI
    return FORNITURE


def padre_calcolato(codice8: str, esistenti) -> str | None:
    """Il codice esistente più vicino sopra [codice8], togliendo una cifra significativa alla volta
    (03115110 → 03115100 → 03115000...). None per le divisioni o se non c'è."""
    n = cifre_significative(codice8)
    while n > 2:
        n -= 1
        candidato = codice8[:n].ljust(8, "0")
        if candidato in esistenti:
            return candidato
    return None


def con_controllo(codice8: str, controllo: str | None) -> str:
    return f"{codice8}-{controllo if controllo is not None else cifra_controllo(codice8)}"


def divisioni_della_natura(natura_modulo: str | None) -> tuple[str, ...] | None:
    """Prefissi di divisione ammessi per la natura del modulo (None = tutte)."""
    n = NATURE_MODULO.get(natura_modulo or "")
    if n == LAVORI:
        return ("45",)
    if n == SERVIZI:
        return tuple(f"{d:02d}" for d in range(50, 99))
    if n == FORNITURE:
        return tuple(f"{d:02d}" for d in range(3, 45)) + ("48",)
    return None


def coerente(codice8: str, natura_modulo: str | None) -> bool:
    """La divisione del codice è della natura del modulo (avviso ANAC sulla coerenza)."""
    ammesse = divisioni_della_natura(natura_modulo)
    return ammesse is None or codice8[:2] in ammesse
