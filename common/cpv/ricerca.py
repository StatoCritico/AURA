"""Ricerca lessicale nel vocabolario CPV, prima fase dell'assistenza nella scelta del codice.

Il comunicato ANAC del 9/5/2023 avverte che la sola parola chiave inganna (es. «software»: forniture
della divisione 48 e servizi della 72) e che il codice va scelto guardando la sua posizione nell'albero.
Per questo:

- **parole**: minuscole senza accenti, senza parole vuote, ridotte a una radice leggera (vocali finali
  tolte, «-che/-chi» → «-c»: impianto/impianti, elettrico/elettriche coincidono). Le parole di
  contesto dell'ufficio (ospedale, padiglione, reparto, azienda...) contano poco: compaiono in quasi
  tutti gli oggetti e trascinerebbero verso i «servizi ospedalieri». Coppie di parole vicine (bigrammi,
  es. «impiant_elettric») premiano la frase intera;
- **sinonimi e sigle** del settore tecnico sanitario ed edile (`sinonimi.yaml`: UTA, DL, CSE, VVF,
  serramenti, tinteggiatura...) allargano la domanda con le parole del vocabolario, con peso minore;
- **punteggio BM25F**: la descrizione del codice pesa per intero, quelle dei livelli superiori
  (percorso nell'albero) con PESO_PERCORSO, così «Lavori di installazione di impianti elettrici» (classe,
  non proponibile) porta in alto le sue categorie;
- **natura**: filtro per divisione (lavori 45, forniture 03-44 e 48, servizi 50-98); i servizi di
  natura intellettuale privilegiano 71/72/73/79/85 senza escludere gli altri servizi; la fornitura con
  posa ammette anche i servizi di installazione e manutenzione (50, 51) con peso minore;
- **solo codici proponibili** (categoria o sottocategoria, validi) e **diversificazione**: un codice
  vicino (fratello, padre o figlio) a uno già scelto perde punti, così le 5 proposte non sono 5 fratelli
  quasi uguali.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import yaml

from common.cpv import codici as C

# BM25
K1 = 1.2
B = 0.6
PESO_PERCORSO = 0.35  # descrizioni dei livelli superiori rispetto a quella del codice
PESO_BIGRAMMA = 1.3
PESO_SINONIMO = 0.6
PESO_PREFISSO = 0.45  # radice della domanda che è l'inizio di una radice del vocabolario (o viceversa)
PESO_CONTESTO = 0.35  # testo dei preventivi rispetto all'oggetto
PESO_PAROLA_CONTESTO = 0.15  # ospedale, reparto, padiglione...
MAX_TERMINI_CONTESTO = 40
PESO_PERCORSO_COPERTURA = 0.5  # una parola spiegata solo dal percorso conta metà
ESPONENTE_COPERTURA = 1.5  # quanto conta spiegare tutte le parole della domanda e non una sola
# natura
BONUS_INTELLETTUALI = 1.35
PESO_POSA_SERVIZI = 0.55
# diversificazione
PENALITA_FRATELLO = 0.72
PENALITA_PARENTE = 0.55
PENALITA_STESSA_CLASSE = 0.85

_RE_PAROLA = re.compile(r"[a-z0-9]+")

PAROLE_VUOTE = frozenset(
    """
    a ad al allo alla ai agli alle all anche c che chi ci come con col coi contro cui da dal dallo dalla dai
    dagli dalle dall de del dello della dei degli delle dell di e ed ecc es fra gli i il in l la le lo loro
    ma mediante n ne nel nello nella nei negli nelle nell nonche o od per piu presso pro quale quali
    quella quelle quelli quello questa queste questi questo se si sia su sul sullo sulla sui sugli sulle
    sull tra tramite un una uno via vs ovvero oppure inoltre relativo relativa relativi relative
    relativamente vario vari varie varia altro altri altre altra nr num tipo tipologia
    affidamento affidare affidata affidato incarico diretto diretta oggetto preventivo offerta importo
    euro iva totale prezzo prezzi sconto ribasso oneri spett spettabile ditta societa srl spa snc sas
    cod codice cig cup rup data anno anni mese mesi giorni giorno durata entro circa compreso compresi
    comprensivo inclusi incluso escluso esclusi necessario necessaria necessari necessita eseguire
    esecuzione effettuare realizzare realizzazione richiesta richiesto chiede ns vs vostro nostro
    """.split()
)
# Parole del contesto di un ufficio tecnico sanitario: quasi sempre presenti, dicono poco del CPV
PAROLE_CONTESTO = frozenset(
    """
    ospedale ospedaliero ospedaliera ospedalieri ospedaliere presidio presidi padiglione padiglioni
    reparto reparti piano piani sede sedi stabilimento azienda aziendale aziendali usl ausl asl
    sanitaria sanitario sanitarie sanitari struttura strutture locale locali edificio edifici blocco
    corpo ala distretto poliambulatorio casa comunita amministrativa amministrativo amministrativi
    amministrative
    """.split()
)


# Tipo di intervento: nei lavori qualifica l'opera ma non è l'oggetto («manutenzione straordinaria
# dell'impianto elettrico» è un lavoro sugli impianti elettrici), quindi pesa meno
PAROLE_INTERVENTO = frozenset(
    """
    manutenzione manutenzioni ordinaria ordinarie straordinaria straordinarie ristrutturazione
    adeguamento adeguamenti rifacimento rifacimenti realizzazione nuovo nuova nuovi nuove
    sostituzione sostituzioni messa norma ripristino ripristini completamento integrazione
    potenziamento riqualificazione intervento interventi opere
    """.split()
)
PESO_INTERVENTO_LAVORI = 0.4


def normalizza(testo: str) -> str:
    t = unicodedata.normalize("NFKD", (testo or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def radice(parola: str) -> str:
    """Radice leggera: vocali finali tolte (almeno 3 lettere), «ch/gh» finali → «c/g»."""
    r = parola
    while len(r) > 3 and r[-1] in "aeiou":
        r = r[:-1]
    if len(r) > 3 and r[-2:] in ("ch", "gh"):
        r = r[:-1]
    return r


def parole(testo: str) -> list[str]:
    """Parole del testo (normalizzate), senza le parole vuote e i numeri lunghi."""
    uscita = []
    for p in _RE_PAROLA.findall(normalizza(testo)):
        if p in PAROLE_VUOTE or len(p) < 2 or p.isdigit():
            continue
        uscita.append(p)
    return uscita


def radici(testo: str) -> list[str]:
    return [radice(p) for p in parole(testo)]


def bigrammi(r: list[str]) -> list[str]:
    return [f"{a}_{b}" for a, b in zip(r, r[1:]) if a != b]


@cache
def sinonimi() -> tuple[dict[tuple[str, ...], tuple[str, ...]], int]:
    """{radici della sigla o frase: radici aggiunte} da sinonimi.yaml, e la lunghezza massima delle frasi."""
    dati = yaml.safe_load(Path(__file__).with_name("sinonimi.yaml").read_text(encoding="utf-8")) or {}
    mappa: dict[tuple[str, ...], tuple[str, ...]] = {}
    for chiave, aggiunte in dati.items():
        k = tuple(radice(p) for p in parole(str(chiave)))
        if not k:
            continue
        valori = []
        for a in aggiunte or []:
            valori += [radice(p) for p in parole(str(a))]
        mappa[k] = tuple(dict.fromkeys(mappa.get(k, ()) + tuple(valori)))
    return mappa, max((len(k) for k in mappa), default=1)


@dataclass
class Termini:
    """Radici (e bigrammi) della domanda con il peso e la parola scritta dall'utente."""

    pesi: dict[str, float] = field(default_factory=dict)
    origine: dict[str, str] = field(default_factory=dict)  # radice -> parola com'era nel testo
    # radice -> radici delle parole scritte che rappresenta (sé stessa, la sigla di un sinonimo...):
    # servono per la copertura (quante parole della domanda un codice spiega); i bigrammi non ne hanno
    fonti: dict[str, frozenset[str]] = field(default_factory=dict)
    peso_parola: dict[str, float] = field(default_factory=dict)  # radice scritta -> peso nella domanda

    def aggiungi(self, termine: str, peso: float, parola: str, fonti: frozenset[str] | None = None) -> None:
        if fonti:
            self.fonti[termine] = self.fonti.get(termine, frozenset()) | fonti
        if peso > self.pesi.get(termine, 0.0):
            self.pesi[termine] = peso
            self.origine.setdefault(termine, parola)


def _termini_testo(testo: str, peso: float, t: Termini, lavori: bool = False) -> None:
    sequenza = [(radice(p), p) for p in parole(testo)]
    intervento = PAROLE_INTERVENTO if lavori else frozenset()

    def fattore(*ps: str) -> float:
        return PESO_INTERVENTO_LAVORI if all(p in intervento for p in ps) else 1.0

    sin, lung = sinonimi()
    # sigle e frasi dei sinonimi (le parole vuote in mezzo non contano: «direzione dei lavori»)
    rad = [r for r, _ in sequenza]
    i = 0
    while i < len(rad):
        for n in range(min(lung, len(rad) - i), 0, -1):
            if tuple(rad[i:i + n]) in sin:
                chiave = frozenset(rad[i:i + n])
                f = fattore(*(p for _, p in sequenza[i:i + n]))
                for a in sin[tuple(rad[i:i + n])]:
                    t.aggiungi(a, peso * f * PESO_SINONIMO, " ".join(p for _, p in sequenza[i:i + n]), chiave)
                break
        i += 1
    conta = Counter(rad)
    for r, p in sequenza:
        w = peso * fattore(p) * (PESO_PAROLA_CONTESTO if p in PAROLE_CONTESTO else 1.0) * (1 + 0.3 * math.log(conta[r]))
        t.aggiungi(r, w, p, frozenset((r,)))
        t.peso_parola[r] = max(t.peso_parola.get(r, 0.0), w)
    for (a, pa), (b, pb) in zip(sequenza, sequenza[1:]):
        if a != b and pa not in PAROLE_CONTESTO and pb not in PAROLE_CONTESTO:
            t.aggiungi(f"{a}_{b}", peso * PESO_BIGRAMMA * max(fattore(pa), fattore(pb)) ** 0.5 * min(fattore(pa), fattore(pb)) ** 0.5, f"{pa} {pb}")


def termini_domanda(testo: str, contesto: str | None = None, idf: dict[str, float] | None = None,
                    natura: str | None = None) -> Termini:  # fmt: skip
    lavori = natura == "lavori"
    t = Termini()
    _termini_testo(testo or "", 1.0, t, lavori)
    if contesto:
        c = Termini()
        _termini_testo(contesto, PESO_CONTESTO, c, lavori)
        # del testo dei preventivi solo i termini più specifici (idf), non già presenti
        scelti = sorted(c.pesi, key=lambda k: -(c.pesi[k] * (idf or {}).get(k, 0.0)))[:MAX_TERMINI_CONTESTO]
        for k in scelti:
            if idf is None or k in idf:
                t.aggiungi(k, c.pesi[k], c.origine[k], c.fonti.get(k))
                for f in c.fonti.get(k, ()):
                    if f in c.peso_parola:
                        t.peso_parola[f] = max(t.peso_parola.get(f, 0.0), c.peso_parola[f])
    return t


# --------------------------------------------------------------------------- indice

class Indice:
    """Indice invertito delle descrizioni (e dei percorsi) dei codici validi del vocabolario."""

    def __init__(self, voc):
        self.voc = voc
        self.post: dict[str, list[tuple[str, float, bool]]] = defaultdict(list)  # (codice, tf, nella descrizione)
        self.lunghezza: dict[str, int] = {}
        proprie: dict[str, Counter] = {}
        for c, v in voc.voci.items():
            if not v.valido:
                continue
            r = radici(v.descrizione)
            proprie[c] = Counter(r) + Counter(bigrammi(r))
            self.lunghezza[c] = max(1, len(r))
        for c, tf in proprie.items():
            percorso: Counter = Counter()
            for i, a in enumerate(voc.antenati(c)):
                if a.codice in proprie:
                    for k in proprie[a.codice]:
                        percorso[k] = max(percorso[k], 1.0 / (1 + 0.5 * i))  # il padre più del nonno
            for k in set(tf) | set(percorso):
                self.post[k].append((c, tf.get(k, 0) + PESO_PERCORSO * percorso.get(k, 0.0), k in tf))
        n = len(proprie)
        self.n = n
        self.media = sum(self.lunghezza.values()) / max(1, n)
        self.idf = {k: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for k, p in self.post.items()}
        self.radici_note = sorted(k for k in self.post if "_" not in k)

    def _prefissi(self, r: str) -> list[str]:
        if len(r) < 5:
            return []
        import bisect

        uscita = []
        i = bisect.bisect_left(self.radici_note, r)
        while i < len(self.radici_note) and self.radici_note[i].startswith(r) and len(uscita) < 6:
            if self.radici_note[i] != r:
                uscita.append(self.radici_note[i])
            i += 1
        # la radice della domanda è più lunga di una del vocabolario (progettazion → progett)
        for n in range(len(r) - 1, 4, -1):
            if r[:n] in self.post:
                uscita.append(r[:n])
                break
        return uscita

    def espandi(self, t: Termini) -> Termini:
        """Termini sconosciuti al vocabolario: si provano le radici con lo stesso inizio."""
        for k in list(t.pesi):
            if "_" in k:
                continue
            # parole note: anche le forme derivate (radiolog → radiologic), con peso minore
            peso = PESO_PREFISSO if k not in self.post else PESO_PREFISSO * 0.6
            for x in self._prefissi(k):
                t.aggiungi(x, t.pesi[k] * peso, t.origine[k], t.fonti.get(k))
        return t

    def punteggi(self, t: Termini) -> dict[str, tuple[float, set[str], set[str]]]:
        """{codice: (punteggio, termini trovati, termini trovati solo nel percorso)}"""
        uscita: dict[str, list] = {}
        for k, wq in t.pesi.items():
            p = self.post.get(k)
            if not p:
                continue
            idf = self.idf[k]
            for c, tf, proprio in p:
                norma = K1 * (1 - B + B * self.lunghezza[c] / self.media)
                s = wq * idf * tf * (K1 + 1) / (tf + norma)
                u = uscita.setdefault(c, [0.0, set(), set()])
                u[0] += s
                u[1].add(k)
                if not proprio:
                    u[2].add(k)
        return {c: (s, k, kp) for c, (s, k, kp) in uscita.items()}


# --------------------------------------------------------------------------- natura

def peso_natura(codice8: str, natura: str | None) -> float:
    """Moltiplicatore del punteggio per la natura del modulo (0 = escluso)."""
    if not natura:
        return 1.0
    div = codice8[:2]
    if natura == "fornitura_posa" and div in C.DIVISIONI_POSA:
        return PESO_POSA_SERVIZI
    if not C.coerente(codice8, natura):
        return 0.0
    if natura == "servizi_intellettuali" and div in C.DIVISIONI_INTELLETTUALI:
        return BONUS_INTELLETTUALI
    return 1.0


@dataclass
class Trovato:
    codice: str  # 8 cifre
    punteggio: float
    radici: set[str]


def classifica(voc, testo: str, natura: str | None = None, *, contesto: str | None = None,
               solo_proponibili: bool = True, limite: int = 200) -> tuple[list[Trovato], Termini]:  # fmt: skip
    """Codici in ordine di punteggio (senza diversificazione)."""
    indice = voc.indice()
    t = indice.espandi(termini_domanda(testo, contesto, indice.idf, natura))
    grezzi = indice.punteggi(t)
    # copertura: le parole scritte (note al vocabolario) che il codice spiega, pesate per specificità
    peso_parola: dict[str, float] = {}
    for k, fonti in t.fonti.items():
        if k in indice.idf:
            for f in fonti:
                if f in t.peso_parola:
                    peso_parola[f] = max(peso_parola.get(f, 0.0), t.peso_parola[f] * indice.idf[k])
    totale = sum(peso_parola.values()) or 1.0
    uscita = []
    for c, (s, k, solo_percorso) in grezzi.items():
        v = voc.voci[c]
        if solo_proponibili and not v.proponibile:
            continue
        w = peso_natura(c, natura)
        if w <= 0:
            continue
        # lieve preferenza per la categoria rispetto alle sottocategorie più minute a parità di parole
        proprie = set().union(*(t.fonti.get(x, ()) for x in k if x not in solo_percorso))
        dal_percorso = set().union(*(t.fonti.get(x, ()) for x in solo_percorso)) - proprie
        copertura = (sum(peso_parola.get(f, 0.0) for f in proprie)
                     + PESO_PERCORSO_COPERTURA * sum(peso_parola.get(f, 0.0) for f in dal_percorso)) / totale
        s *= w * (1.0 if v.livello == 4 else 0.97) * (0.15 + copertura) ** ESPONENTE_COPERTURA
        uscita.append(Trovato(c, s, k))
    uscita.sort(key=lambda x: (-x.punteggio, x.codice))
    return uscita[:limite], t


def diversifica(voc, trovati: list[Trovato], limite: int) -> list[Trovato]:
    """Scelta golosa: a ogni passo il migliore dopo le penalità per la vicinanza ai già scelti."""
    rimasti = list(trovati[: max(limite * 12, 60)])
    scelti: list[Trovato] = []
    while rimasti and len(scelti) < limite:
        migliore, valore = None, -1.0
        for x in rimasti:
            v = x.punteggio
            for s in scelti:
                v *= _penalita(voc, x.codice, s.codice)
            if v > valore:
                migliore, valore = x, v
        rimasti.remove(migliore)
        scelti.append(Trovato(migliore.codice, valore, migliore.radici))
    scelti.sort(key=lambda x: -x.punteggio)
    return scelti


def _penalita(voc, a: str, b: str) -> float:
    va, vb = voc.voci[a], voc.voci[b]
    if va.padre and va.padre == vb.padre:
        return PENALITA_FRATELLO
    if a.startswith(b.rstrip("0")) or b.startswith(a.rstrip("0")):
        return PENALITA_PARENTE
    if a[:4] == b[:4]:
        return PENALITA_STESSA_CLASSE
    return 1.0


def cerca(voc, q: str, natura: str | None = None, limite: int = 50) -> list[str]:
    """Ricerca della scheda «Cerca»: codice o inizio di codice, oppure parole (tutti i livelli,
    i non proponibili restano visibili ma non selezionabili)."""
    q = (q or "").strip()
    cifre = re.sub(r"[\s-]", "", q)
    if cifre.isdigit() and len(cifre) >= 2:
        pref = cifre[:8]
        trovati = [c for c in sorted(voc.voci) if c.startswith(pref) and voc.voci[c].valido]
        return [c for c in trovati if peso_natura(c, natura) > 0][:limite]
    trovati, t = classifica(voc, q, natura, solo_proponibili=False, limite=limite * 3)
    # le parole scritte devono esserci tutte (o i loro sinonimi): prima chi le ha tutte
    scritte = {radice(p) for p in parole(q)}
    def copertura(x: Trovato) -> int:
        return sum(1 for r in scritte if r in x.radici or any(k.startswith(r[:5]) for k in x.radici))
    trovati.sort(key=lambda x: (-copertura(x), -x.punteggio))
    return [x.codice for x in trovati[:limite]]
