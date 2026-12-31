"""Relazioni guidate: contratto fra il motore e i tipi di documento (31/12/2026).

Un tipo raccoglie i dati di AURA e le risposte dell'utente e ne fa sezioni; il modello scrive il testo di una sezione **solo** sui suoi
`dati`; il motore controlla numeri e norme e salva una bozza modificabile (Atti → Relazioni). Regole:
- importi, date, giorni e percentuali li calcola Python e stanno in `dati` e `tabelle`: il modello non fa conti;
- ogni fatto ha la sua [Fonte]; ciò che manca va in `mancanti` e nel documento resta scritto «Da verificare: ...»;
- `testo` già pronto (senza modello) quando basta una frase fissa: è preferibile, e il documento si fa anche con il modello spento;
- [riservata]: solo modello interno, mai quello esterno.

Come il motore (motore.py) chiama un tipo:
- `domande(contesto, soggetto)`: `soggetto` ha {contratto_id|sede_id} e in più `risposte` (già convertite) e `domande` (quelle già fatte, come
  dizionari). Il motore la richiama dopo ogni risposta: se tornano codici nuovi li chiede, così una domanda può dipendere dalle precedenti;
- `raccogli(contesto, soggetto, risposte)`: risposte convertite: numero Decimal, data date, si_no bool, gli altri str; senza risposta vale
  l'`ipotesi` (il codice è in `risposte["_ipotesi"]` e il motore la mostra in «Ipotesi usate») o None. LookupError = mancano dati: 409;
- `dati` e `tabelle` possono contenere Decimal e date: il motore li scrive in italiano (1.234,50 e 31/12/2026) prima di darli al modello;
- facoltative nel modulo del tipo: `foglio_calcolo(soggetto, risposte) -> (nome, bytes)`, il foglio con le formule; `verifica(raccolta,
  {sezione: testo}) -> list[str]`, i rilievi sul documento scritto, rifatti a ogni correzione.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from common.relazioni import Tabella


@dataclass(frozen=True)
class Fonte:
    etichetta: str  # "Contratto 26L012", "SAL n. 3 del 12/05/2026"
    voce: str = ""  # scheda di AURA
    id: int | str | None = None
    documento: str | None = None  # percorso o nome del file
    pagina: int | None = None


@dataclass(frozen=True)
class Domanda:
    codice: str
    testo: str
    tipo: str = "testo"  # testo, testo_lungo, numero, data, si_no, scelta
    opzioni: tuple[tuple[str, str], ...] = ()  # (valore, etichetta)
    obbligatoria: bool = False
    aiuto: str = ""
    ipotesi: str | None = None  # valore usato se non si risponde: nel documento resta «Da verificare»


@dataclass
class Sezione:
    id: str
    titolo: str
    dati: dict[str, Any] = field(default_factory=dict)  # i soli fatti che il modello può usare
    tabelle: list[Tabella] = field(default_factory=list)
    fonti: list[Fonte] = field(default_factory=list)
    istruzioni: str = ""  # che cosa scrivere, per il modello; vuoto = niente modello
    testo: str = ""  # testo fisso o di ripiego senza modello
    da_verificare: list[str] = field(default_factory=list)
    dopo: tuple[str, ...] = ()  # sezioni già scritte che il modello deve leggere (es. la conclusione legge gli argomenti)


@dataclass
class Raccolta:
    titolo: str
    sottotitolo: str = ""
    sezioni: list[Sezione] = field(default_factory=list)
    mancanti: list[str] = field(default_factory=list)
    contratto_id: int | None = None
    sede_id: int | None = None
    fase: str | None = None  # fase del contratto in cui archiviare (common/fasi_contratti)


@dataclass
class Contesto:
    """Quello che un tipo può usare. `permesso(voce)` dice se chi chiede può leggere quella scheda: un dato non leggibile non si raccoglie e si
    scrive fra i mancanti («non visibile con i tuoi permessi»)."""

    sessione: Any  # db()
    dbd: Any  # db_dati()
    ente_id: str
    utente: Any
    permesso: Callable[[str], Awaitable[bool]]
    impostazioni: Any = None
    llm: Any = None
    normattiva: Any = None
    embedding: Any = None


@dataclass(frozen=True)
class Tipo:
    codice: str  # "rup_stato", "variante", "parere", "docfap", "dip", "immobile"
    titolo: str
    descrizione: str
    soggetto: str  # "contratto", "sede", "libero"
    domande: Callable[[Contesto, dict[str, Any]], Awaitable[list[Domanda]]]
    raccogli: Callable[[Contesto, dict[str, Any], dict[str, Any]], Awaitable[Raccolta]]  # contesto, soggetto {contratto_id|sede_id|...}, risposte
    voci: tuple[str, ...] = ()  # schede che servono per avviarla
    riservata: bool = False
    togli_non_trovate: bool = False  # una norma o sentenza che non si trova si toglie dal testo, invece di segnalarla


# codice -> modulo che ha `TIPO: Tipo`
MODULI: dict[str, str] = {
    "rup_stato": "common.redazione.rup_stato",
    "variante": "common.redazione.variante",
    "parere": "common.redazione.parere",
    "docfap": "common.redazione.docfap",
    "dip": "common.redazione.dip",
    "immobile": "common.redazione.immobile",
}
