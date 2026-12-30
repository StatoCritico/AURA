"""Ricerca fra le procedure guidate, senza modello: «come registro una sede?» → le procedure adatte, prima quelle della pagina aperta.

Parole ridotte alla radice italiana e sinonimi (common/ricerca.py, più `sinonimi.yaml` per le parole dell'ufficio), punteggio BM25 con il
titolo che pesa di più, tolleranza per gli errori di battitura e un premio alle procedure della pagina aperta. Una domanda generica («che
cosa posso fare qui?») dà le procedure della pagina nell'ordine consigliato. La usa l'assistente (api/src/strumenti_chat.py) e, per
scegliere esempi e operazioni da mostrare al modello, la scrittura delle bozze (common/macro/bozza.py)."""

from __future__ import annotations

import difflib
import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path

import yaml

from common import ricerca as R
from common.macro import procedure as P
from common.macro.sintassi import Procedura

MASSIMO = 5
SOGLIA_RELATIVA = 0.35  # sotto questa parte del punteggio migliore è rumore
PESO_SINONIMO, PESO_SIMILE = 0.8, 0.6
PESO_AZIONE = 0.7  # «registra», «importa», «scade» sono in decine di procedure: conta di più la cosa
PESO_LUNGHEZZA = 0.75  # b del BM25: quanto pesa contro un testo lungo
COPERTURA = 0.7  # quanto conta rispondere a tutte le parole della domanda
PESI = {"titolo": 8.0, "pagine": 1.5, "descrizione": 1.0, "domande": 0.6}
# premio della pagina aperta: moltiplica il punteggio
PAGINA, SCHEDA, VOCE = 1.6, 1.4, 1.2
MAX_PAROLE = 60  # della domanda

# parole che non dicono che cosa si cerca: da sole («che cosa posso fare in questa pagina?») valgono «le procedure di qui»
_GENERICHE = frozenset(R.radici(
    "qui qua pagina scheda sottoscheda sezione menu voce aura programma procedura procedure macro guidata guidato guida automatico attività "
    "aiuto aiutami aiutare posso puoi possiamo potrei fare faccio facciamo si può cosa cose operazione operazioni funzione funzioni "
    "disponibile disponibili proposta proponi propormi suggerisci suggerimenti consigli consigliami spiegami dimmi mostrami lavoro lavorare "
    "ciao grazie buongiorno per favore adesso ora oggi subito tutto tutti tutte ogni qualcosa altro mi serve bisogno usare uso funziona "
    "comincio cominciare iniziare inizio parto dove deve devono dovrei dobbiamo ancora prossimi prossimo mesi settimane abbiamo stiamo sto sta "
    "dato dati nostro nostra nessun nessuno qualche alcuni quest"
)) - frozenset(R.radici("attività"))  # fmt: skip


@cache
def _file() -> dict[str, list[list[str]]]:
    return yaml.safe_load(Path(__file__).with_name("sinonimi.yaml").read_text(encoding="utf-8"))


@cache
def _azioni() -> frozenset[str]:
    """Radici delle parole che dicono che cosa si fa (registrare, importare, scadere…)."""
    return frozenset(x for gruppo in _file()["azioni"] for parola in gruppo for x in R.radici(str(parola)))


@cache
def _sinonimi() -> dict[str, frozenset[str]]:
    gruppi = [x for parte in _file().values() for x in parte]
    mappa: dict[str, set[str]] = {k: set(v) for k, v in R._sinonimi().items()}
    for gruppo in gruppi:
        radici = {x for parola in gruppo for x in R.radici(str(parola))}
        for x in radici:
            mappa.setdefault(x, set()).update(radici - {x})
    return {k: frozenset(v) for k, v in mappa.items()}


@dataclass(frozen=True)
class Testo:
    """Un testo da cercare già ridotto a radici: radice -> peso (volte che compare × peso del campo)."""

    pesi: dict[str, float]
    lunghezza: float


def radici(testo: str) -> list[str]:
    return R.radici(re.sub(r"(?i)\bf[- ]gas\b", "fgas", testo))  # una sigla, non la lettera F e il gas


def prepara(campi: Iterable[tuple[str, float]]) -> Testo:
    pesi: Counter[str] = Counter()
    for testo, peso in campi:
        for r in radici(testo):
            pesi[r] += peso
    return Testo(dict(pesi), sum(pesi.values()))


def termini(domanda: str, vocabolario: Iterable[str]) -> dict[str, float]:
    """radice -> peso: le parole scritte, i loro sinonimi e, per una parola che non c'è da nessuna parte, quella più simile."""
    note = set(vocabolario)
    scritte = [r for r in dict.fromkeys(radici(domanda)[:MAX_PAROLE]) if r not in _GENERICHE]
    uscita: dict[str, float] = {}
    for r in scritte:
        if r in note or r in _sinonimi():
            uscita[r] = 1.0
        elif len(r) >= 5:
            for s in difflib.get_close_matches(r, note, n=2, cutoff=0.82):
                uscita.setdefault(s, PESO_SIMILE)
    for r in list(uscita):
        for s in _sinonimi().get(r, ()):
            uscita.setdefault(s, PESO_SINONIMO * uscita[r])
    return uscita


def _concetti(domanda: str, vocabolario: set[str]) -> list[dict[str, float]]:
    """I concetti della domanda, ognuno {radice: peso}. Due parole dello stesso gruppo di sinonimi («registro una sede nuova») sono uno solo."""
    cercati = termini(domanda, vocabolario)
    concetti: list[dict[str, float]] = []
    visti: set[str] = set()
    for r, peso in cercati.items():  # prima le parole scritte, poi i sinonimi
        if r in visti or any(r in c for c in concetti):
            if peso == 1.0:
                next(c for c in concetti if r in c)[r] = 1.0
            continue
        concetto = {r: peso} | {s: cercati[s] for s in _sinonimi().get(r, ()) if s in cercati and cercati[s] <= peso}
        visti |= set(concetto)
        concetti.append(concetto)
    return concetti


def punteggi(domanda: str, testi: list[Testo]) -> list[float]:
    """BM25 per concetti: una parola e i suoi sinonimi valgono come una sola, con la rarità di tutto il gruppo (altrimenti un sinonimo raro
    supererebbe la parola scritta) e conta il termine migliore. Chi non parla di nessuna delle cose cercate vale zero."""
    concetti = _concetti(domanda, {x for t in testi for x in t.pesi})
    if not concetti or not testi:
        return [0.0] * len(testi)
    n = len(testi)
    media = sum(t.lunghezza for t in testi) / n or 1.0
    pesi = []  # di ogni concetto: rarità, e la metà se è un'azione
    for c in concetti:
        df = sum(1 for t in testi if any(r in t.pesi for r in c))
        pesi.append(math.log(1 + (n - df + 0.5) / (df + 0.5)) * (PESO_AZIONE if c.keys() & _azioni() else 1.0))
    cose = {i for i, c in enumerate(concetti) if not c.keys() & _azioni()}
    uscita = []
    for t in testi:
        norma = 1.2 * (1 - PESO_LUNGHEZZA + PESO_LUNGHEZZA * t.lunghezza / media)
        voti = [peso * max((p * f * 2.2 / (f + norma) for r, p in c.items() if (f := t.pesi.get(r))), default=0.0) for c, peso in zip(concetti, pesi)]
        trovati = {i for i, v in enumerate(voti) if v > 0}
        # chi risponde a tutta la domanda viene prima
        uscita.append(0.0 if cose and not cose & trovati else sum(voti) * (len(trovati) / len(concetti)) ** COPERTURA)
    return uscita


# --------------------------------------------------------------------------- procedure


@lru_cache(maxsize=4096)
def _testo_procedura(titolo: str, descrizione: str, pagine: tuple[str, ...], domande: str) -> Testo:
    nomi = " ".join(dict.fromkeys(x for p in pagine for x in P.nome_pagina(p).split(" → ")))
    return prepara([(titolo, PESI["titolo"]), (nomi, PESI["pagine"]), (descrizione, PESI["descrizione"]), (domande, PESI["domande"])])


def testo_procedura(p: Procedura) -> Testo:
    domande = " ".join(P._t(i.a.get("etichetta") if i.tipo != "scegli" else i.a.get("titolo")) for i in p.tutte() if i.tipo in ("chiedi", "scegli", "carica"))
    return _testo_procedura(p.titolo, p.descrizione, tuple(p.pagine), domande)


def pagina_nota(voce: str | None, sottopagina: str | None = None) -> str | None:
    """La pagina aperta, controllata: il browser manda la voce e, se c'è, la chiave completa con la sottoscheda. Una sottoscheda che non si
    conosce vale la scheda che la contiene; quello che non è una pagina di AURA non arriva mai al modello."""
    note = set(P.pagine())
    for chiave in (sottopagina, voce):
        while chiave:
            if chiave in note:
                return chiave
            chiave = chiave.rsplit("#", 1)[0] if "#" in chiave else ""
    return None


def premio(p: Procedura, pagina: str | None) -> float:
    if not pagina:
        return 1.0
    if pagina in p.pagine:
        return PAGINA
    voci = {P.voce_di(x) for x in p.pagine}
    if P.voce_di(pagina) in voci:
        return SCHEDA
    return VOCE if pagina.split(".")[0].split("#")[0] in {v.split(".")[0] for v in voci} else 1.0


def cerca(domanda: str, procedure: list[Procedura], pagina: str | None = None, massimo: int = MASSIMO) -> list[Procedura]:
    """Le procedure più adatte, dalla migliore. Domanda generica: quelle della pagina aperta."""
    della_pagina = P.per_pagina(procedure, pagina, lambda p: p.pagine) if pagina else []
    if e_generica(domanda):
        return della_pagina[:massimo]
    for p in procedure:  # il codice scritto per intero
        if p.codice == domanda.strip().lower():
            return [p]
    voti = [(v * premio(p, pagina), n) for n, (v, p) in enumerate(zip(punteggi(domanda, [testo_procedura(p) for p in procedure]), procedure))]
    voti = sorted((x for x in voti if x[0] > 0), key=lambda x: (-x[0], x[1]))
    if not voti:
        return []
    return [procedure[n] for v, n in voti if v >= voti[0][0] * SOGLIA_RELATIVA][:massimo]


def e_generica(domanda: str) -> bool:
    """«Che cosa posso fare qui?», «aiuto», una domanda vuota."""
    return all(r in _GENERICHE for r in R.radici(domanda))
