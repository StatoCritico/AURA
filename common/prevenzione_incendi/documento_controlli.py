"""Controlli del documento di strategia prima della firma (23/12/2026): testi rimasti indietro, date e importi sbagliati,
squadre che non tornano, strutture incomplete, stime diverse dagli interventi.

Ogni controllo: {"gravita": "errore"|"avviso", "codice", "messaggio", "tabella", "id", "campo"}; tabella e id dicono dove
correggere. AURA segnala e basta: non cambia né i testi né lo stato delle strutture.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any

from common.prevenzione_incendi import adeguamento_calcoli as AC
from common.prevenzione_incendi import fabbisogno as F
from common.prevenzione_incendi.documento import (
    AVVISO,
    ERRORE,
    RE_INDIRIZZO,
    RE_SEGNAPOSTO,
    Dati,
    Documento,
    componi,
    data_it,
    euro,
    nome_testo,
    posti_letto,
    problema,
)

RE_DATA = re.compile(r"(?<![\d/.-])(\d{1,2})\s?[-/.]\s?(\d{1,2})\s?[-/.]\s?((?:19|20)\d\d)(?!\d)")
# una data dopo queste parole è di una norma, di un atto o di una pratica, non una scadenza di legge
RE_PRIMA_NORMA = re.compile(
    r"(\bd\.?\s?m\b|\bd\.?\s?l\b|\bd\.?\s?lgs\b|\bd\.?\s?p\.?\s?r\b|\blegge\b|\bdecreto\b|\bregola\b|\bdeliber\w*|\bdetermin\w*|\bprot\w*"
    r"|\bscia\b|\bcpi\b|\bn[.°]|\brev\w*\.?)[^;,]{0,35}$", re.I)  # fmt: skip
RE_PERIODICA = re.compile(r"\b(scia|cpi|periodic\w+|rinnov\w+)\b", re.I)
RE_SCADENZA = re.compile(r"\bscad(?:enz[ae]|e|ut[aoie]|uto)\b|\btermin[ei]\b", re.I)
RE_ANNO_SCADENZA = re.compile(r"\bscadenz[ae]\s+(?:del|dell['’]\s?anno|di)\s+(20\d\d)\b", re.I)
RE_ANNO = re.compile(r"(?<![\d/.,-])(20\d\d)(?![\d/]|[.,-]\d)")
RE_FRASE = re.compile(r"(?<=[a-zà-ù)»”\"\d])\.\s+(?=[A-ZÀ-Ù])|\n|;")
RE_EURO = re.compile(r"(?:€\.?|\beuro)\s*(\d[\d.,]*\d|\d)|(?<![\d.,/-])(\d[\d.,]*,\d\d)(?!\d)(?!\s?%)", re.I)
RE_IMPORTO_BUONO = re.compile(r"(\d{1,3}(\.\d{3})+|\d+)(,\d{1,2})?")
RE_DA_COMPLETARE = re.compile(r"\[\s*da completare|…{2,}|\.{5,}|_{4,}|\bx{3,}\b", re.I)

_ABBREVIAZIONI = {"v.le": "viale", "p.zza": "piazza", "p.za": "piazza", "p.le": "piazzale", "c.so": "corso", "f.lli": "fratelli"}
_TIPI_STRADA = {"via", "viale", "piazza", "piazzale", "corso", "largo", "strada", "vicolo", "vicoletto", "contrada"}


@dataclass(frozen=True)
class Testo:
    """Un testo scritto dall'ufficio, con il posto in cui si corregge."""

    testo: str
    tabella: str
    id: Any
    campo: str
    nome: str
    struttura: Any | None = None

    def problema(self, gravita: str, codice: str, messaggio: str) -> dict[str, Any]:
        return problema(gravita, codice, f"{self.nome}: {messaggio}", self.tabella, self.id, self.campo)


def testi(d: Dati) -> Iterator[Testo]:
    for t in d.testi:
        for campo in ("titolo", "testo"):
            if getattr(t, campo):
                yield Testo(getattr(t, campo), "pi_testi", t.id, campo, nome_testo(t))
    for s in d.strutture:
        if s.descrizione:
            yield Testo(s.descrizione, "pi_strutture", s.id, "descrizione", s.denominazione, s)


# --------------------------------------------------------------------------- testi

def _data(m: re.Match) -> date | None:
    try:
        return date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        return None


def date_di_scadenza(testo: str) -> list[date]:
    """Date che il testo presenta come scadenze di legge: nella stessa frase, dopo «scadenza» o «termine», e non di una
    norma, di un atto o di una SCIA."""
    uscita: list[date] = []
    inizio = 0
    for fine in [*(m.start() for m in RE_FRASE.finditer(testo)), len(testo)]:
        frase, inizio = testo[inizio:fine], fine
        parola = RE_SCADENZA.search(frase)
        if parola is None:
            continue
        for m in RE_DATA.finditer(frase, parola.end()):
            tratto = frase[parola.end():m.start()]
            if RE_PRIMA_NORMA.search(tratto) or RE_PERIODICA.search(tratto):
                continue
            if (d := _data(m)) is not None:
                uscita.append(d)
    return uscita


def _controlla_testo(d: Dati, t: Testo) -> Iterator[dict[str, Any]]:
    pulito = RE_SEGNAPOSTO.sub(" ", t.testo)
    if RE_DA_COMPLETARE.search(pulito):
        yield t.problema(ERRORE, "da_completare", "c'è una parte ancora da completare")

    # anno dell'edizione precedente rimasto nel testo (le date e gli estremi delle norme non contano)
    vecchio = str(d.anno - 1)
    if any(m[1] == vecchio for m in RE_ANNO.finditer(pulito)):
        yield t.problema(AVVISO, "anno_vecchio", f"cita il {vecchio}: controlla che non sia rimasto dall'edizione precedente")

    for m in RE_DATA.finditer(pulito):
        if _data(m) is None:
            yield t.problema(ERRORE, "data_inesistente", f"la data {m[0]} non esiste")

    for m in RE_EURO.finditer(pulito):
        if not RE_IMPORTO_BUONO.fullmatch(m[1] or m[2]):
            yield t.problema(ERRORE, "importo_malformato", f"l'importo «{m[1] or m[2]}» è scritto male")

    yield from _scadenze_citate(d, t, pulito)


def _scadenze_citate(d: Dati, t: Testo, testo: str) -> Iterator[dict[str, Any]]:
    legge = d["pi_scadenze_legge"]
    if not legge:
        return
    valide = {x.scadenza for x in legge}
    superate = {x.scadenza_precedente: x.scadenza for x in legge if x.scadenza_precedente and x.scadenza_precedente not in valide}
    sue = {x.scadenza for x in d.scadenze_di(t.struttura)} if t.struttura is not None else None
    altre: list[str] = []
    for giorno in dict.fromkeys(date_di_scadenza(testo)):
        if giorno in superate:
            if "precedent" not in testo.lower() and "prorog" not in testo.lower():
                yield t.problema(ERRORE, "scadenza_superata",
                                 f"la scadenza {data_it(giorno)} è stata prorogata al {data_it(superate[giorno])}")  # fmt: skip
        elif giorno not in valide:
            yield t.problema(ERRORE, "scadenza_diversa", f"la scadenza {data_it(giorno)} non è fra quelle di legge (Riferimenti → Scadenze)")
        elif sue and giorno not in sue:
            altre.append(data_it(giorno))
    if altre:
        yield t.problema(ERRORE, "scadenza_di_altra_tipologia",
                         f"tipologia «{t.struttura.tipologia}», ma il testo cita {'le scadenze' if len(altre) > 1 else 'la scadenza'} "
                         f"{' e '.join(altre)} di un'altra tipologia")  # fmt: skip
    anni = {g.year for g in valide}
    for anno in dict.fromkeys(int(m[1]) for m in RE_ANNO_SCADENZA.finditer(testo)):
        if anno not in anni:
            nuova = next((n for v, n in superate.items() if v.year == anno), None)
            yield t.problema(ERRORE, "scadenza_superata" if nuova else "scadenza_diversa",
                             f"cita la scadenza del {anno}" + (f", prorogata al {data_it(nuova)}" if nuova else ", che non è fra quelle di legge"))  # fmt: skip


# --------------------------------------------------------------------------- indirizzi

def indirizzo(testo: str | None) -> tuple[frozenset[str], frozenset[str]] | None:
    """Parole della strada e numeri civici: «V.le Verdi, 12/14» -> ({verdi}, {12, 14}). None se non c'è un indirizzo."""
    m = RE_INDIRIZZO.search(testo or "")
    if m is None:
        return None
    resto = unicodedata.normalize("NFKD", testo[m.start():]).encode("ascii", "ignore").decode().lower()
    for breve, intera in _ABBREVIAZIONI.items():
        resto = re.sub(re.escape(breve).replace(r"\.", r"\.\s?"), f"{intera} ", resto)
    # la strada finisce al primo numero civico; senza numero, alla prima virgola o trattino
    n = re.search(r"[\s,]+(?:n\.?\s*)?(\d+[a-z]?(?:\s?[/-]\s?\d*[a-z]?)*)", resto)
    strada = resto[:n.start()] if n else re.split(r",| - ", resto)[0]
    parole = frozenset(p for p in re.findall(r"[a-z]{3,}|\d+", strada) if p not in _TIPI_STRADA)
    civici = frozenset(re.findall(r"\d+", n[1])) if n else frozenset()
    return (parole, civici) if parole else None


def indirizzi_diversi(a: str | None, b: str | None) -> bool:
    """Vero solo se tutti e due hanno un indirizzo e non può essere lo stesso."""
    x, y = indirizzo(a), indirizzo(b)
    if x is None or y is None:
        return False
    if not (x[0] & y[0]):
        return True
    return bool(x[1] and y[1] and not (x[1] & y[1]))


# --------------------------------------------------------------------------- dati

def _strutture(d: Dati) -> Iterator[dict[str, Any]]:
    con_sgsa = {r.struttura_id for r in d.squadre} - {None}
    sedi_sgsa = {r.sede_id for r in d.squadre if r.struttura_id is None}
    for s in d.strutture:
        def p(gravita, codice, messaggio, campo=None, s=s):
            return problema(gravita, codice, f"{s.denominazione}: {messaggio}", "pi_strutture", s.id, campo)

        for campo, nome in (("stato", "lo stato"), ("tipologia", "la tipologia")):
            if not getattr(s, campo):
                yield p(ERRORE, f"senza_{campo}", f"manca {nome}", campo)
        if not (s.descrizione or "").strip():
            yield p(AVVISO, "senza_testo", "manca il testo per il documento: AURA scrive solo lo stato e le scadenze", "descrizione")
        sede = d.sedi.get(s.sede_id)
        if sede and s.padiglione_id is None and indirizzi_diversi(s.denominazione, sede.indirizzo):
            yield p(AVVISO, "indirizzo_diverso", f"nella sede l'indirizzo è «{sede.indirizzo}»", "denominazione")
        ha_squadra = s.id in con_sgsa or s.sede_id in sedi_sgsa
        if s.sgsa and not ha_squadra:
            yield p(ERRORE, "sgsa_senza_squadra", "soggetta a SGSA, ma manca nell'elenco delle squadre", "sgsa")
        elif s.sgsa is False and s.id in con_sgsa:
            yield p(AVVISO, "sgsa_non_prevista", "è nell'elenco delle squadre, ma risulta non soggetta a SGSA", "sgsa")
        lotti = [x for x in d["pi_lotti"] if x.struttura_id == s.id]
        for i in AC.incoerenze(s, lotti=lotti, attivita=d["sedi_attivita_pi"], scadenze_legge=d["pi_scadenze_legge"],
                               posti_letto_sede=posti_letto(d, s), oggi=d.oggi):  # fmt: skip
            yield p(AVVISO, i["codice"], i["messaggio"])


def _squadre(d: Dati) -> Iterator[dict[str, Any]]:
    piano = {s.id for s in d.strutture}
    in_padiglione = {s.id for s in d.strutture if s.padiglione_id is not None}  # indirizzo del padiglione, non della sede
    sedi_piano = {s.sede_id for s in d.strutture}
    senza = [r for r in d.squadre if r.addetti_compartimento is None]
    if senza:
        yield problema(AVVISO, "compartimento_mancante", f"Addetti di compartimento non indicati per {len(senza)} strutture (la prima: "
                       f"{senza[0].denominazione}): nel quadro del SGSA il totale resta «–»", "pi_sgsa", senza[0].id, "addetti_compartimento")
    for r in d.squadre:
        def p(gravita, codice, messaggio, campo=None, r=r):
            return problema(gravita, codice, f"{r.denominazione}: {messaggio}", "pi_sgsa", r.id, campo)

        if r.addetti_squadra is None:
            yield p(AVVISO, "squadra_mancante", "manca il numero di addetti della squadra", "addetti_squadra")
        for quando in ("giorno", "notte"):
            tecnici, sanitari = getattr(r, f"tecnici_{quando}"), getattr(r, f"sanitari_{quando}")
            if r.addetti_squadra is None or (tecnici is None and sanitari is None):
                continue
            somma = (tecnici or 0) + (sanitari or 0)
            if somma != r.addetti_squadra:
                yield p(AVVISO, "somma_squadra", f"di {quando} {tecnici or 0} tecnici e {sanitari or 0} sanitari fanno {somma}, "
                        f"ma gli addetti della squadra sono {r.addetti_squadra}", "addetti_squadra")  # fmt: skip
        if not (r.locale_cge or "").strip():
            yield p(AVVISO, "senza_cge", "manca il locale CGE", "locale_cge")
        if (r.struttura_id not in piano) if r.struttura_id is not None else (r.sede_id not in sedi_piano):
            yield p(AVVISO, "sgsa_fuori_piano", "è in SGSA, ma non fra le strutture del documento", "struttura_id")
        sede = d.sedi.get(r.sede_id)
        if sede and r.struttura_id not in in_padiglione and indirizzi_diversi(r.denominazione, sede.indirizzo):
            yield p(AVVISO, "indirizzo_diverso", f"nella sede l'indirizzo è «{sede.indirizzo}»", "denominazione")


def _stime(d: Dati) -> Iterator[dict[str, Any]]:
    """Importi comunicati diversi di oltre il 10% da quelli degli interventi da finire (fabbisogno.py)."""
    confronto = F.calcola(d.strutture, d["pi_interventi"], d.stime, d["pi_scadenze_legge"], oggi=d.oggi)["stime"]
    for r in confronto:
        importo, calcolato = r["importo"], r["calcolato"]
        if importo is None or calcolato is None:
            continue
        if not calcolato:
            messaggio, codice = f"Stima «{r['voce']}» di {euro(importo)}: in AURA non ci sono interventi con importo", "stima_senza_interventi"
        elif abs(calcolato - importo) > max(calcolato, importo) / 10:
            messaggio, codice = f"Stima «{r['voce']}»: comunicati {euro(importo)}, dagli interventi {euro(calcolato)}", "stima_diversa"
        else:
            continue
        yield problema(AVVISO, codice, messaggio, "pi_stime", r["id"], "importo")


def _edizione(d: Dati) -> Iterator[dict[str, Any]]:
    e = d.edizione
    for campo, nome in (("codice", "il codice del documento"), ("revisione", "la revisione"), ("data_revisione", "la data della revisione")):
        if not getattr(e, campo):
            yield problema(AVVISO, "intestazione_incompleta", f"Nell'intestazione manca {nome}", "pi_edizioni", e.id, campo)
    if not e.responsabile and not any(c.ruolo == "RTA" for c in d.gruppo):
        yield problema(ERRORE, "senza_rta", "Manca il responsabile tecnico antincendio che firma", "pi_edizioni", e.id, "responsabile")
    if not d.testi:
        yield problema(ERRORE, "senza_testi", "L'edizione non ha testi", "pi_edizioni", e.id)
    for x in d["pi_scadenze_legge"]:
        if x.da_verificare:
            yield problema(AVVISO, "scadenza_da_verificare",
                           f"Scadenza di legge da verificare: {x.tipologia}, {x.percorso.lower()}, step {x.step}, {data_it(x.scadenza)}",
                           "pi_scadenze_legge", x.id, "da_verificare")  # fmt: skip


def _cantieri(d: Dati) -> Iterator[dict[str, Any]]:
    """I testi li scrive l'ufficio: AURA non li cambia, ma avvisa se nominano una sede (o il codice di un padiglione) in costruzione, che è fuori dalle tabelle."""
    for s in (*d.in_costruzione.sedi.values(), *d.in_costruzione.padiglioni.values()):
        che = "padiglione" if "sede_id" in s else "sede"
        nome = "" if che == "padiglione" else " ".join((s["denominazione"] or "").lower().split())  # «Blocco A» è di tante sedi
        for t in testi(d):
            testo = " ".join(t.testo.lower().split())
            if (len(nome) > 7 and nome in testo) or re.search(rf"\b{re.escape(s['codice'].lower())}\b", testo):
                yield t.problema(AVVISO, "sede_in_costruzione", f"nomina «{s['codice']} – {s['denominazione'] or ''}», {che} in costruzione: non è "
                                 "nelle tabelle del documento")  # fmt: skip


def controlla(d: Dati, documento: Documento | None = None) -> list[dict[str, Any]]:
    """Tutti i controlli, prima gli errori; senza ripetizioni."""
    documento = documento or componi(d)
    trovati = [*documento.problemi, *_edizione(d)]
    for t in testi(d):
        trovati += _controlla_testo(d, t)
    trovati += [*_strutture(d), *_squadre(d), *_stime(d), *_cantieri(d)]
    unici = {(p["codice"], p["messaggio"], p["tabella"], p["id"]): p for p in trovati}
    return sorted(unici.values(), key=lambda p: p["gravita"] != ERRORE)
