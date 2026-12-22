"""Assistenza nella scelta del CCNL di un affidamento: 4-5 proposte con il motivo, dal testo (oggetto,
motivazione, tipo di intervento, categorie SOA), dal testo dei preventivi, dalla natura della prestazione
e dai CPV scelti. Il CCNL lo sceglie l'attivatore (ufficio amministrativo), che può anche verificarlo con
l'impresa: AURA propone, non decide.

Criteri (art. 11 d.lgs. 36/2023 e all. I.01 art. 2; indicazioni del CNEL per le stazioni appaltanti):
1. **CCNL indicato nel preventivo** (codice CNEL o nome dopo «CCNL» / «contratto collettivo»): viene
   per primo, perché è quello che l'impresa applica (da verificare che sia pertinente);
2. **attività dell'appalto → divisioni ATECO 2025** (con cui il CNEL classifica il campo di applicazione
   dei CCNL): dalla natura (lavori → 41-43...), dai CPV (45 → costruzioni, 909 → pulizie...), dalle
   parole dell'oggetto (regole.yaml) e dalla ricerca nelle descrizioni delle attività ATECO collegate ai
   CCNL nel file del CNEL;
3. **CCNL leader**: firmati da CGIL, CISL e UIL (organizzazioni comparativamente più rappresentative),
   «di settore» per il CNEL, più diffusi (dipendenti INPS) e più specifici (un CCNL che copre decine di
   settori, come il terziario o gli studi professionali, pesa meno per un'attività precisa);
4. **servizi di natura intellettuale** (incarichi professionali): si propone per primo il CCNL degli studi
   professionali (H442, PRIMO_PER_NATURA), perché gli studi possono avere dipendenti (decisione
   dell'utente del 19/12/2026). «Non applicabile» (codice NA) non è mai tra le proposte di AURA: resta
   il pulsante del dialogo per i casi particolari.
Con il modello (facoltativo) una rosa di candidati va all'LLM di AURA, che sceglie e motiva: non può
inventare codici; la richiesta rispetta l'instradamento della riservatezza e si registra nel Registro IA
(funzione «ccnl»). Se il modello non risponde restano le proposte calcolate.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any

from common.ccnl import settori as S
from common.ccnl import testo as T
from common.ccnl.elenco import Elenco, Voce, elenco

log = logging.getLogger("common.ccnl")

ROSA = 12  # candidati mandati al modello
MAX_TESTO_LLM = 2500
TEMPO_MODELLO = 45  # secondi: oltre, restano le proposte già calcolate (22/12/2026: la finestra girava a vuoto)
MAX_CONTESTO_LLM = 3000
PESO_CONTESTO = 0.5  # parole del preventivo rispetto a oggetto e motivazione
PESO_NATURA = 0.55
PESO_CPV_SECONDARIO = 0.6
PESO_OGGETTO_INTELLETTUALI = 0.3  # parole dell'opera (impianti, edilizia) in un incarico professionale
SOGLIA_RELATIVA = 0.45  # proposte calcolate sotto questa frazione della prima: si tolgono (ne restano almeno 3)
MINIMO_PROPOSTE = 3
FINESTRA = 90  # caratteri dopo «CCNL» in cui cercare il nome del contratto
# CCNL proposto per primo (dopo quello indicato nel preventivo) per una natura della prestazione
PRIMO_PER_NATURA = {"servizi_intellettuali": "H442"}  # studi professionali: gli studi possono avere dipendenti
MOTIVO_PRIMO = {
    "servizi_intellettuali": "Incarico professionale: si propone il CCNL degli studi professionali, che si applica "
                             "agli eventuali dipendenti dello studio impiegati nell'incarico.",
}

_RE_CCNL = re.compile(r"\b(?:c\.?\s?c\.?\s?n\.?\s?l\.?|contratt[oi]\s+collettiv[oi](?:\s+nazional[ei])?(?:\s+di\s+lavoro)?)",
                      re.IGNORECASE)  # fmt: skip
_RE_CODICE = re.compile(r"\b([A-Z][A-Z0-9]{3})\b")
_RE_CONTESTO_CODICE = re.compile(r"ccnl|c\.c\.n\.l|contratt|cnel|uniemens|codice", re.IGNORECASE)


@dataclass
class SuggerimentoCcnl:
    codice: str  # codice CNEL (es. "F012") o "NA"
    titolo: str
    settore: str
    punteggio: float  # 0..1, relativo alla prima proposta
    motivo: str
    parole: list[str] = field(default_factory=list)
    attivita: list[dict[str, str]] = field(default_factory=list)  # attività ATECO che hanno portato al CCNL
    principale: bool = False  # firmato da CGIL, CISL e UIL
    di_settore: bool = False
    dipendenti: int | None = None
    scadenza: str | None = None
    scaduto: bool = False
    stato_descrizione: str = ""
    fonte: str = "calcolo"  # preventivo | calcolo | modello | non_applicabile (solo `non_applicabile()`, mai proposto)

    def come_dict(self) -> dict[str, Any]:
        return asdict(self)


def _natura(natura: str | None) -> str | None:
    if natura in (None, "", "nessuna"):
        return None
    if natura not in S.NATURE:
        raise ValueError(f"Natura non prevista: {natura} (ammesse: {', '.join(S.NATURE)})")
    return natura


def _lista_cpv(cpv) -> list[str]:
    if not cpv:
        return []
    if isinstance(cpv, str):
        return [c for c in re.split(r"[,;\s]+", cpv) if c]
    return [str(c) for c in cpv if c]


# --------------------------------------------------------------------------- riconoscimento nel preventivo

def _uguale(parola: str, radice: str) -> bool:
    """Stessa radice, o radice lunga che è l'inizio della parola (progett → progettazione; non port → portierato)."""
    return parola == radice or (len(radice) >= 6 and parola.startswith(radice))


def _contiene_frase(rad: list[str], frase: tuple[str, ...]) -> bool:
    """La frase (radici) compare nelle radici, parole vicine (al più una in mezzo)."""
    if not frase:
        return False
    for i, r in enumerate(rad):
        if not _uguale(r, frase[0]):
            continue
        j, ok = i, True
        for f in frase[1:]:
            k = next((k for k in range(j + 1, min(j + 3, len(rad))) if _uguale(rad[k], f)), None)
            if k is None:
                ok = False
                break
            j = k
        if ok:
            return True
    return False


def riconosci(el: Elenco, testo: str | None) -> list[tuple[str, str]]:
    """CCNL dichiarati nel testo (preventivo): [(codice, citazione)], senza ripetizioni, nell'ordine."""
    if not testo:
        return []
    trovati: dict[str, str] = {}
    # 1. codice alfanumerico del CNEL vicino a «CCNL», «contratto», «CNEL», «UniEmens», «codice»
    for m in _RE_CODICE.finditer(testo):
        codice = m.group(1)
        if codice in el.voci and _RE_CONTESTO_CODICE.search(testo[max(0, m.start() - 60):m.end() + 20]):
            trovati.setdefault(codice, f"codice {codice}")
    # 2. nome del contratto dopo «CCNL» o «contratto collettivo»
    regole = S.regole().riconoscimento
    for m in _RE_CCNL.finditer(testo):
        finestra = re.split(r"[.;\n\r()]", testo[m.end():m.end() + FINESTRA], maxsplit=1)[0]
        rad = T.radici(finestra)
        if not rad:
            continue
        for regola in regole:
            if not any(_contiene_frase(rad, f) for f in regola.frasi):
                continue
            codice = next((c for v, c in regola.varianti if any(_uguale(r, v) or r.startswith(v) for r in rad)), regola.ccnl)
            if codice in el.voci:
                citazione = " ".join((testo[m.start():m.end()] + finestra).split())[:120]
                trovati.setdefault(codice, citazione)
            break
    return list(trovati.items())


# --------------------------------------------------------------------------- calcolo

@dataclass
class _Analisi:
    divisioni: dict[str, float] = field(default_factory=dict)  # divisione ATECO -> peso 0..1
    ragioni: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))  # divisione -> perché
    bonus: dict[str, float] = field(default_factory=lambda: defaultdict(float))  # CCNL tipici delle parole
    regole_trovate: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))  # CCNL -> nomi delle regole
    lessicale: dict[str, float] = field(default_factory=dict)  # CCNL -> attività ATECO trovate (0..1)
    attivita: dict[str, list[tuple[str, str]]] = field(default_factory=lambda: defaultdict(list))
    titolo: dict[str, float] = field(default_factory=dict)
    parole: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))  # CCNL -> parole originali

    def aggiungi(self, divisione: str, peso: float, ragione: str) -> None:
        if peso > self.divisioni.get(divisione, 0):
            self.divisioni[divisione] = peso
        if ragione not in self.ragioni[divisione]:
            self.ragioni[divisione].append(ragione)


def _origini(testo: str) -> dict[str, str]:
    """radice -> prima parola originale (per mostrare le parole trovate)."""
    uscita: dict[str, str] = {}
    for p in T.parole(testo):
        uscita.setdefault(T.radice(p), p)
    return uscita


def analizza(el: Elenco, testo: str, natura: str | None, cpv: list[str], contesto: str | None) -> _Analisi:
    r = S.regole()
    a = _Analisi()
    if natura:
        for d, w in r.natura.get(natura, {}).items():
            a.aggiungi(d, PESO_NATURA * w, f"natura «{S.ETICHETTE_NATURA[natura]}»")
    for i, codice in enumerate(cpv):
        trovato = r.divisioni_cpv(codice)
        if trovato:
            for d, w in trovato[1].items():
                a.aggiungi(d, w * (1.0 if i == 0 else PESO_CPV_SECONDARIO), f"CPV {codice}")
    origini = _origini(f"{testo} {contesto or ''}")
    for sorgente, peso in ((testo, 1.0), (contesto, PESO_CONTESTO)):
        rad = T.radici(sorgente)
        if not rad:
            continue
        for regola in r.parole:
            frasi = [f for f in regola.frasi if _contiene_frase(rad, f)]
            if not frasi:
                continue
            parole = {" ".join(origini.get(x, x) for x in f) for f in frasi}
            # in un incarico professionale le parole dell'opera (impianti, edilizia) dicono poco del CCNL
            p = peso * (PESO_OGGETTO_INTELLETTUALI if natura == "servizi_intellettuali" and not regola.professionale else 1.0)
            for d, w in regola.divisioni.items():
                a.aggiungi(d, w * p, f"parole: {', '.join(sorted(parole))}")
            for c in regola.ccnl:
                a.bonus[c] = max(a.bonus[c], p)
                if regola.nome not in a.regole_trovate[c]:
                    a.regole_trovate[c].append(regola.nome)
                a.parole[c].update(parole)
    # ricerca nelle attività ATECO collegate ai CCNL e nei titoli
    termini: dict[str, float] = {}
    for sorgente, peso in ((testo, 1.0), (contesto, 0.3)):
        rad = T.radici(sorgente)
        for t in rad:
            termini[t] = max(termini.get(t, 0), peso)
        for b in T.bigrammi(rad):
            termini[b] = max(termini.get(b, 0), 1.3 * peso)
    if termini:
        indice = el.indice()
        risultati = indice.cerca(termini, "a:", 25)
        if risultati:
            massimo = risultati[0][1]
            for ateco, punteggio, trovati in risultati:
                p = punteggio / massimo
                if p < 0.35:
                    continue
                a.aggiungi(ateco[:2], 0.45 * p, f"attività ATECO {ateco}")
                for c in el.ccnl_di_ateco.get(ateco, ()):
                    if p > a.lessicale.get(c, 0):
                        a.lessicale[c] = p
                    if len(a.attivita[c]) < 3:
                        a.attivita[c].append((ateco, el.descrizioni_ateco.get(ateco, "")))
                    a.parole[c].update(origini.get(t, t) for t in trovati if "_" not in t)
        titoli = indice.cerca(termini, "c:", 15)
        if titoli:
            massimo = titoli[0][1]
            for c, punteggio, trovati in titoli:
                a.titolo[c] = punteggio / massimo
                a.parole[c].update(origini.get(t, t) for t in trovati if "_" not in t)
    return a


def _punteggio(el: Elenco, v: Voce, a: _Analisi) -> float:
    pesi = sorted((a.divisioni[d] for d in v.divisioni if d in a.divisioni), reverse=True)
    settore = (pesi[0] + 0.15 * sum(pesi[1:3])) if pesi else 0.0
    valore = settore * el.specificita.get(v.codice, 1.0) + 0.6 * a.bonus.get(v.codice, 0) + \
        0.5 * a.lessicale.get(v.codice, 0) + 0.25 * a.titolo.get(v.codice, 0)
    if valore <= 0:
        return 0.0
    return valore * (1.0 if v.principale else 0.5) * (1.0 if v.di_settore else 0.6) * el.peso_diffusione(v.codice)


def _motivo(el: Elenco, v: Voce, a: _Analisi) -> str:
    pezzi = []
    divisioni = [d for d in v.divisioni if d in a.divisioni]
    divisioni.sort(key=lambda d: -a.divisioni[d])
    if divisioni:
        d = divisioni[0]
        ragioni = "; ".join(a.ragioni.get(d, [])[:3])
        pezzi.append(f"Campo di applicazione: ATECO {d} «{S.descrizione_divisione(d)}»" + (f" ({ragioni})." if ragioni else "."))
    if a.attivita.get(v.codice):
        ateco, descrizione = a.attivita[v.codice][0]
        pezzi.append(f"Attività collegata dal CNEL: {ateco} «{descrizione}».")
    if a.regole_trovate.get(v.codice):
        pezzi.append(f"CCNL tipico per: {', '.join(a.regole_trovate[v.codice])}.")
    qualita = []
    if v.principale:
        qualita.append("firmato da CGIL, CISL e UIL")
    if v.di_settore:
        qualita.append("CCNL di settore per il CNEL")
    if v.dipendenti:
        qualita.append(f"{v.dipendenti:,} dipendenti".replace(",", ".") + (f" ({v.anno_dati})" if v.anno_dati else ""))
    if qualita:
        pezzi.append(", ".join(qualita).capitalize() + ".")
    if v.scaduto:
        pezzi.append(f"Scaduto il {v.scadenza:%d/%m/%Y}: si applica fino al rinnovo.")
    return " ".join(pezzi)


def _suggerimento(v: Voce, punteggio: float, motivo: str, parole: list[str], attivita, fonte: str) -> SuggerimentoCcnl:
    return SuggerimentoCcnl(
        codice=v.codice, titolo=v.titolo, settore=v.settore, punteggio=round(punteggio, 3), motivo=motivo,
        parole=parole[:8], attivita=[{"codice": c, "descrizione": d} for c, d in attivita][:3],
        principale=v.principale, di_settore=v.di_settore, dipendenti=v.dipendenti,
        scadenza=v.scadenza.isoformat() if v.scadenza else None, scaduto=v.scaduto,
        stato_descrizione=v.stato_descrizione, fonte=fonte,
    )  # fmt: skip


def non_applicabile(punteggio: float = 1.0, motivo: str | None = None) -> SuggerimentoCcnl:
    """La voce «Non applicabile» (NA): AURA non la propone più (19/12/2026), resta per chi la usa a mano."""
    return SuggerimentoCcnl(
        codice=S.NON_APPLICABILE, titolo=S.ETICHETTA_NON_APPLICABILE, settore="", punteggio=round(punteggio, 3),
        motivo=motivo or ("Prestazione di natura intellettuale resa personalmente dal professionista: se "
                          "nell'esecuzione non sono impiegati lavoratori dipendenti il CCNL non si indica. Se lo "
                          "studio impiega dipendenti, di solito si applica il CCNL degli studi professionali."),
        stato_descrizione="", fonte="non_applicabile",
    )  # fmt: skip


def calcola(el: Elenco, testo: str, natura: str | None, cpv: list[str], contesto: str | None,
            limite: int) -> tuple[list[SuggerimentoCcnl], list[tuple[Voce, float]], _Analisi]:  # fmt: skip
    """(proposte, rosa ordinata dei candidati con il punteggio, analisi): senza modello."""
    a = analizza(el, testo, natura, cpv, contesto)
    riconosciuti = riconosci(el, f"{contesto or ''}\n{testo}")
    rosa = []
    for v in el.voci.values():
        if not v.proponibile:
            continue
        p = _punteggio(el, v, a)
        if p > 0:
            rosa.append((v, p))
    rosa.sort(key=lambda x: (-x[1], x[0].codice))
    massimo = rosa[0][1] if rosa else 1.0
    uscita: list[SuggerimentoCcnl] = []
    for codice, citazione in riconosciuti:
        v = el.voci[codice]
        motivo = (f"Indicato nel preventivo («{citazione}»): è il CCNL che l'impresa dichiara di applicare. "
                  "Verificare che sia pertinente all'oggetto e firmato da organizzazioni comparativamente più "
                  "rappresentative.")  # fmt: skip
        if not v.proponibile:
            motivo += f" Attenzione: nell'archivio del CNEL risulta {v.stato_descrizione}."
        elif not v.principale:
            motivo += " Attenzione: non risulta firmato da CGIL, CISL e UIL."
        uscita.append(_suggerimento(v, 1.0, motivo, [], [], "preventivo"))
    primo = _primo(el, natura, a)
    if primo is not None and all(u.codice != primo.codice for u in uscita):
        uscita.append(primo)
    for v, p in rosa:
        if len(uscita) >= limite:
            break
        if any(u.codice == v.codice for u in uscita):
            continue
        if p / massimo < SOGLIA_RELATIVA and len(uscita) >= MINIMO_PROPOSTE:
            break
        uscita.append(_suggerimento(v, p / massimo, _motivo(el, v, a), sorted(a.parole.get(v.codice, set())),
                                    a.attivita.get(v.codice, []), "calcolo"))  # fmt: skip
    return uscita[:limite], rosa, a


def _primo(el: Elenco, natura: str | None, a: _Analisi) -> SuggerimentoCcnl | None:
    """Il CCNL da proporre per primo per la natura (PRIMO_PER_NATURA), se c'è ed è proponibile."""
    codice = PRIMO_PER_NATURA.get(natura or "")
    v = el.voci.get(codice) if codice else None
    if v is None or not v.proponibile:
        return None
    motivo = f"{MOTIVO_PRIMO.get(natura or '', '')} {_motivo(el, v, a)}".strip()
    return _suggerimento(v, 1.0, motivo, sorted(a.parole.get(v.codice, set())), a.attivita.get(v.codice, []), "calcolo")


async def suggerisci(testo: str, natura: str | None, cpv: str | list[str] | None = None, limite: int = 5,
                     sessione=None, *, contesto: str | None = None, llm=None) -> list[SuggerimentoCcnl]:  # fmt: skip
    """4-5 CCNL più probabili per l'affidamento.

    [testo]: oggetto, motivazione, tipo di intervento, categorie SOA (pesa di più); [natura]: natura della
    prestazione del modulo RUP; [cpv]: codice CPV principale ed eventuali secondari (stringa o lista);
    [contesto]: testo estratto dai preventivi (riconoscimento del CCNL dichiarato, parole con peso minore);
    [sessione]: database di AURA (senza: il seme incluso); [llm]: client common.llm per il riordino."""
    natura = _natura(natura)
    limite = max(1, min(int(limite or 5), 10))
    el = await elenco(sessione)
    proposte, rosa, a = calcola(el, testo or "", natura, _lista_cpv(cpv), contesto, limite)
    if llm is None or not rosa:
        return proposte
    try:
        return await asyncio.wait_for(_riordina(llm, el, testo or "", contesto, natura, _lista_cpv(cpv), rosa[:ROSA], a, proposte, limite), TEMPO_MODELLO)
    except Exception as e:  # noqa: BLE001 - il modello è facoltativo: restano le proposte calcolate
        log.warning("Riordino dei CCNL con il modello non riuscito (%s): proposte calcolate", type(e).__name__)
        return proposte


# --------------------------------------------------------------------------- seconda fase: il modello

SCHEMA_RIORDINO = {
    "type": "object",
    "properties": {
        "scelte": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"codice": {"type": "string"}, "motivo": {"type": "string"}},
                "required": ["codice", "motivo"],
            },
        }
    },
    "required": ["scelte"],
}


def _candidati_testo(el: Elenco, rosa: list[tuple[Voce, float]], a: _Analisi) -> str:
    righe = []
    for v, _ in rosa:
        divisioni = ", ".join(f"{d} {S.descrizione_divisione(d)}" for d in v.divisioni[:6])
        info = []
        if v.principale:
            info.append("firmato da CGIL-CISL-UIL")
        if v.dipendenti:
            info.append(f"{v.dipendenti} dipendenti")
        if v.scaduto:
            info.append("scaduto, ultrattivo")
        righe.append(f"- {v.codice} | {v.titolo} | settore: {v.settore} | ATECO: {divisioni} | {', '.join(info)}")
    return "\n".join(righe)


async def _riordina(llm, el: Elenco, testo: str, contesto: str | None, natura: str | None, cpv: list[str],
                    rosa: list[tuple[Voce, float]], a: _Analisi, calcolate: list[SuggerimentoCcnl],
                    limite: int) -> list[SuggerimentoCcnl]:  # fmt: skip
    from common.llm import testo_prompt
    from common.registro_ia import contesto_ia

    sistema = testo_prompt("ccnl_sistema")
    messaggio = testo_prompt(
        "ccnl_utente",
        natura=S.ETICHETTE_NATURA.get(natura or "", "non indicata"),
        cpv=", ".join(cpv) or "non indicati",
        limite=str(limite),
        testo=testo[:MAX_TESTO_LLM],
        preventivo=(contesto or "")[:MAX_CONTESTO_LLM] or "(nessun preventivo)",
        candidati=_candidati_testo(el, rosa, a),
    )
    with contesto_ia(funzione="ccnl"):
        risposta = await llm.dati_json(sistema, messaggio, SCHEMA_RIORDINO, interattiva=True)
    per_codice = {v.codice: (v, p) for v, p in rosa}
    # il CCNL indicato nel preventivo resta in testa: il modello sceglie gli altri
    uscita = [s for s in calcolate if s.fonte == "preventivo"]
    for scelta in (risposta.get("scelte") or [])[: limite * 2]:
        if not isinstance(scelta, dict) or len(uscita) >= limite:
            continue
        codice = str(scelta.get("codice") or "").strip().upper()
        motivo = " ".join(str(scelta.get("motivo") or "").split())[:500]
        if any(u.codice == codice for u in uscita):
            continue
        if codice not in per_codice:
            continue  # inventato o fuori dalla rosa
        v, _ = per_codice[codice]
        uscita.append(_suggerimento(v, 0, motivo or _motivo(el, v, a), sorted(a.parole.get(codice, set())),
                                    a.attivita.get(codice, []), "modello"))  # fmt: skip
    if not any(u.fonte == "modello" for u in uscita):
        return calcolate
    primo = next((s for s in calcolate if s.codice == PRIMO_PER_NATURA.get(natura or "")), None)
    if primo is not None:  # il CCNL della natura resta subito dopo quello del preventivo
        uscita = [u for u in uscita if u.codice != primo.codice]
        uscita.insert(sum(1 for u in uscita if u.fonte == "preventivo"), primo)
        uscita = uscita[:limite]
    for s in calcolate:  # completa con le proposte calcolate
        if len(uscita) >= limite:
            break
        if all(u.codice != s.codice for u in uscita):
            uscita.append(s)
    for i, s in enumerate(uscita):
        s.punteggio = round(max(0.05, 1.0 - i * (0.8 / max(1, len(uscita)))), 3)
    return uscita
