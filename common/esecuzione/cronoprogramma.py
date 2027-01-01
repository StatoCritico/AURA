"""Cronoprogramma dei lavori: struttura, date dai legami, percorso critico, riepiloghi (31/12/2026, progettazione/aura_esecuzione_cronoprogramma.md).

Tutto è in giorni naturali e consecutivi, come i termini dei contratti di lavori. Modulo puro; alla fine le due letture dal database.

Regole del calcolo:
- un'attività comincia il giorno più lontano fra il suo «non prima del» (`vincolo`) e ciò che chiedono i legami; senza l'uno e gli altri comincia
  all'inizio del cronoprogramma. Con `fissa` la data scritta resta e il legame non rispettato si segnala;
- fine = inizio + durata - 1 (la durata conta anche il primo e l'ultimo giorno). Un'attività cardine dura zero giorni: dopo un'attività cade il suo
  ultimo giorno, da sola il giorno indicato;
- legami fine-inizio (FI) e inizio-inizio (II) con un ritardo in giorni, anche negativo;
- un legame scritto su un gruppo vale per tutte le sue attività;
- il margine è di quanti giorni può slittare un'attività senza spostare la fine dei lavori; critica = nessun margine.
"""

from __future__ import annotations

import re
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from common.contabilita.numeri import ZERO, cent, somma

FI, II = "FI", "II"
TIPI_LEGAME = {FI: "Fine-inizio", II: "Inizio-inizio"}
MAX_ATTIVITA = 2000
MAX_DURATA = 20_000
MAX_RITARDO = 3650
ANNO_MIN, ANNO_MAX = 1990, 2100
CENTO = Decimal(100)


class CronoprogrammaNonValido(ValueError):
    """Il messaggio è per l'utente."""


@dataclass(frozen=True)
class Legame:
    da: str  # id dell'attività che precede
    tipo: str = FI
    ritardo: int = 0


@dataclass
class Attivita:
    """Le prime otto voci sono l'accordo con chi usa le attività (simulazione 4D). `inizio`, `fine`, `margine`, `critica`, `livello`, `gruppo` e, per i
    gruppi, `importo` e `avanzamento` li scrive [calcola]."""

    id: str
    codice: str
    nome: str
    inizio: date | None = None
    fine: date | None = None
    importo: Decimal | None = None
    avanzamento: Decimal = ZERO
    padre_id: str | None = None
    durata: int | None = None
    vincolo: date | None = None
    fissa: bool = False
    cardine: bool = False
    predecessori: list[Legame] = field(default_factory=list)
    ordine: int = 0
    livello: int = 0
    gruppo: bool = False
    margine: int | None = None
    critica: bool = False
    da_legami: date | None = None  # l'inizio che chiederebbero i soli legami


@dataclass
class Violazione:
    attivita: str
    precede: str
    giorni: int
    messaggio: str


@dataclass
class Esito:
    attivita: list[Attivita]
    inizio: date | None
    fine: date | None
    durata: int
    violati: list[Violazione]
    importo: Decimal | None
    avanzamento: Decimal
    senza_durata: int


# --------------------------------------------------------------------------- albero


def ordina(elenco: Iterable[Attivita]) -> list[Attivita]:
    """Copie nell'ordine a video (ogni gruppo seguito dalle sue attività), con livello, gruppo e ordine rifatti. Un padre che non c'è, o un giro di
    padri, porta l'attività al primo livello."""
    tutte = [replace(a, predecessori=list(a.predecessori)) for a in elenco]
    per_id = {a.id: a for a in tutte}
    for a in tutte:
        visti, p = {a.id}, a.padre_id
        while p is not None:
            if p in visti or p not in per_id:
                a.padre_id = None
                break
            visti.add(p)
            p = per_id[p].padre_id
    figli: dict[str | None, list[Attivita]] = {}
    for a in sorted(tutte, key=lambda a: a.ordine):
        figli.setdefault(a.padre_id, []).append(a)
    out: list[Attivita] = []
    pila = [(a, 0) for a in reversed(figli.get(None, []))]
    while pila:
        a, livello = pila.pop()
        a.livello, a.gruppo, a.ordine = livello, a.id in figli, len(out)
        out.append(a)
        pila += [(f, livello + 1) for f in reversed(figli.get(a.id, []))]
    return out


def discendenti(elenco: list[Attivita], id_: str) -> set[str]:
    """L'attività con tutto ciò che contiene. [elenco] già ordinato."""
    dentro = {id_}
    for a in elenco:
        if a.padre_id in dentro:
            dentro.add(a.id)
    return dentro


SU, GIU, DENTRO, FUORI = "su", "giu", "dentro", "fuori"


def muovi(elenco: Iterable[Attivita], id_: str, verso: str) -> list[Attivita]:
    """L'elenco con l'attività (e ciò che contiene) spostata: su e giù fra quelle dello stesso gruppo, dentro il gruppo di quella sopra, fuori dal suo."""
    att = ordina(elenco)
    per_id = {a.id: a for a in att}
    a = per_id[id_]
    pari = [x for x in att if x.padre_id == a.padre_id]
    i = pari.index(a)
    if verso in (SU, GIU):
        j = i - 1 if verso == SU else i + 1
        if not 0 <= j < len(pari):
            raise CronoprogrammaNonValido("È già la prima del suo gruppo" if verso == SU else "È già l'ultima del suo gruppo")
        a.ordine, pari[j].ordine = pari[j].ordine, a.ordine
    elif verso == DENTRO:
        if i == 0:
            raise CronoprogrammaNonValido("Sopra non c'è un'attività dello stesso livello in cui metterla")
        a.padre_id = pari[i - 1].id
    elif verso == FUORI:
        if a.padre_id is None:
            raise CronoprogrammaNonValido("È già al primo livello")
        vecchio = per_id[a.padre_id]
        nonno = [x for x in att if x.padre_id == vecchio.padre_id]
        for x in nonno[nonno.index(vecchio) + 1 :]:
            x.ordine += len(att)
        a.padre_id, a.ordine = vecchio.padre_id, len(att)
    else:
        raise CronoprogrammaNonValido("Spostamento non previsto")
    return ordina(att)


def inserisci(elenco: Iterable[Attivita], nuova: Attivita, dopo_id: str | None = None) -> list[Attivita]:
    """[nuova] subito dopo [dopo_id] (stesso gruppo, dopo ciò che contiene), o in fondo al suo gruppo."""
    att = ordina(elenco)
    if dopo_id is not None:
        dopo = next(a for a in att if a.id == dopo_id)
        nuova.padre_id = dopo.padre_id
        for a in att:
            if a.ordine > dopo.ordine:
                a.ordine += 1
        nuova.ordine = dopo.ordine + 1
    else:
        nuova.ordine = len(att) + 1
    return ordina([*att, nuova])


def togli(elenco: Iterable[Attivita], id_: str) -> tuple[list[Attivita], set[str], int]:
    """(elenco senza l'attività e ciò che contiene, id tolti, legami delle altre che se ne vanno con lei)."""
    att = ordina(elenco)
    via, legami = discendenti(att, id_), 0
    resto = [a for a in att if a.id not in via]
    for a in resto:
        tenuti = [x for x in a.predecessori if x.da not in via]
        legami += len(a.predecessori) - len(tenuti)
        a.predecessori = tenuti
    return ordina(resto), via, legami


def non_piu_gruppi(prima: Iterable[Attivita], dopo: list[Attivita]) -> list[Attivita]:
    """I gruppi rimasti vuoti tornano attività: durata, importo e avanzamento erano la somma di ciò che contenevano, e tenerli conterebbe due volte gli
    stessi lavori. Li svuota e li restituisce."""
    erano = {a.id for a in prima if a.gruppo}
    ex = [a for a in dopo if a.id in erano and not a.gruppo]
    for a in ex:
        a.durata, a.importo, a.avanzamento = None, None, ZERO
    return ex


def codice_nuovo(elenco: Iterable[Attivita]) -> str:
    """Il primo numero dopo il più alto fra i codici fatti di sole cifre."""
    return str(max((int(a.codice) for a in elenco if a.codice.isascii() and a.codice.isdigit() and len(a.codice) < 10), default=0) + 1)


# --------------------------------------------------------------------------- legami scritti come testo

_RITARDO = re.compile(r"\s*([+-]\s*\d{1,4})\s*(?:g|gg|giorni|giorno|d)?$", re.I)
_TIPO = re.compile(r"\s*(FI|II|FS|SS|FF|IF|SF)$", re.I)


def leggi_legami(testo: str | None, codici: dict[str, str]) -> list[Legame]:
    """«3; 5II+10; 7-2» → legami. [codici]: codice minuscolo → id. Senza tipo è fine-inizio."""
    out: dict[str, Legame] = {}
    for pezzo in re.split(r"[;,\n]", testo or ""):
        t = pezzo.strip()
        if not t:
            continue
        ritardo, tipo = 0, FI
        if (id_ := codici.get(t.casefold())) is None:
            if m := _RITARDO.search(t):
                ritardo, t = int(m[1].replace(" ", "")), t[: m.start()].strip()
            if (id_ := codici.get(t.casefold())) is None and (m := _TIPO.search(t)):
                tipo, t = {"FS": FI, "SS": II}.get(m[1].upper(), m[1].upper()), t[: m.start()].strip()
                id_ = codici.get(t.casefold())
        if id_ is None:
            raise CronoprogrammaNonValido(f"Predecessori: «{t or pezzo.strip()}» non è il codice di un'attività. Si scrive il codice, poi se serve II e i giorni: 3; 5II+10")
        if tipo not in TIPI_LEGAME:
            raise CronoprogrammaNonValido(f"Predecessori: «{pezzo.strip()}» usa un legame che AURA non tratta. Ci sono FI (fine-inizio) e II (inizio-inizio)")
        if abs(ritardo) > MAX_RITARDO:
            raise CronoprogrammaNonValido(f"Predecessori: il ritardo di «{pezzo.strip()}» è troppo lungo")
        if id_ in out:
            raise CronoprogrammaNonValido(f"Predecessori: «{t}» è scritta due volte")
        out[id_] = Legame(id_, tipo, ritardo)
    return list(out.values())


def scrivi_legami(legami: Iterable[Legame], codici: dict[str, str]) -> str:
    """Il contrario di [leggi_legami]; [codici]: id → codice."""
    return "; ".join(codici[x.da] + (x.tipo if x.tipo != FI else "") + (f"{x.ritardo:+d}" if x.ritardo else "") for x in legami if x.da in codici)


# --------------------------------------------------------------------------- calcolo


@dataclass
class _Nodo:
    """Un'attività, o il cancello di entrata («prima») o di uscita («dopo») di un gruppo. I tempi sono numeri di giorno: l'istante x è l'inizio del giorno x."""

    durata: int = 0
    att: Attivita | None = None
    prima: list[tuple[str, str, int]] = field(default_factory=list)  # (nodo, tipo, ritardo)
    poi: list[tuple[str, str, int]] = field(default_factory=list)
    parte: int | None = None  # None: niente da rispettare
    arriva: int | None = None
    sera: bool = False  # l'istante è la fine del giorno prima, non l'inizio del giorno


def _nome(a: Attivita) -> str:
    return f"{a.codice} {a.nome}"[:80].strip()


def _rete(att: list[Attivita]) -> dict[str, _Nodo]:
    per_id = {a.id: a for a in att}
    nodi: dict[str, _Nodo] = {}
    for a in att:
        if a.gruppo:
            nodi["<" + a.id], nodi[">" + a.id] = _Nodo(), _Nodo()
        else:
            nodi[a.id] = _Nodo(0 if a.cardine else a.durata or 0, a)

    def entra(a: Attivita) -> str:
        return "<" + a.id if a.gruppo else a.id

    def esce(a: Attivita) -> str:
        return ">" + a.id if a.gruppo else a.id

    def lega(da: str, a: str, tipo: str = FI, ritardo: int = 0) -> None:
        nodi[a].prima.append((da, tipo, ritardo))
        nodi[da].poi.append((a, tipo, ritardo))

    for a in att:
        if a.padre_id is not None:
            lega("<" + a.padre_id, entra(a))
            lega(esce(a), ">" + a.padre_id)
        for x in a.predecessori:
            p = per_id.get(x.da)
            if p is None:
                continue
            if x.da == a.id:
                raise CronoprogrammaNonValido(f"«{_nome(a)}» è legata a sé stessa")
            if p.gruppo and x.tipo == II:
                raise CronoprogrammaNonValido(f"«{_nome(a)}»: un legame inizio-inizio parte da un'attività, non dal gruppo «{_nome(p)}»")
            lega(esce(p), entra(a), x.tipo, x.ritardo)
    return nodi


def _in_ordine(nodi: dict[str, _Nodo], per_id: dict[str, Attivita]) -> list[str]:
    """Ordine in cui si calcolano le date; CronoprogrammaNonValido se i legami girano in tondo."""
    attese = {k: len(n.prima) for k, n in nodi.items()}
    coda = deque(k for k, n in attese.items() if n == 0)
    fatti: list[str] = []
    while coda:
        k = coda.popleft()
        fatti.append(k)
        for altro, _, _ in nodi[k].poi:
            attese[altro] -= 1
            if attese[altro] == 0:
                coda.append(altro)
    if len(fatti) == len(nodi):
        return fatti
    # chi resta ha almeno un predecessore che resta: risalendo si torna per forza su un nodo già visto
    resta = {k for k, n in attese.items() if n > 0}
    k, visti = next(k for k in nodi if k in resta), []
    while k not in visti:
        visti.append(k)
        k = next(p for p, _, _ in nodi[k].prima if p in resta)
    giro = [per_id[x.lstrip("<>")] for x in reversed(visti[visti.index(k) :])]
    nomi = list(dict.fromkeys(_nome(a) for a in giro))
    raise CronoprogrammaNonValido("I legami girano in tondo: " + " → ".join(f"«{n}»" if n != "…" else n for n in [*nomi[:8], *(["…"] if len(nomi) > 8 else []), nomi[0]]) + ". Togli uno di questi legami")


def calcola(elenco: Iterable[Attivita], inizio: date) -> Esito:
    """Date, margini e riepiloghi di tutte le attività. Non cambia quelle date; CronoprogrammaNonValido se i legami girano in tondo."""
    att = ordina(elenco)
    per_id = {a.id: a for a in att}
    nodi = _rete(att)
    ordine = _in_ordine(nodi, per_id)
    base = inizio.toordinal()
    violati: list[Violazione] = []
    for k in ordine:
        n = nodi[k]
        chiede: int | None = None
        for p, tipo, ritardo in n.prima:
            q = nodi[p]
            da = q.arriva if tipo == FI else q.parte
            if da is None:
                continue
            v = da + ritardo
            sera = q.sera or (tipo == FI and q.durata > 0)
            if chiede is None or v > chiede:
                chiede, n.sera = v, sera
            elif v == chiede:
                n.sera = n.sera or sera
        a = n.att
        if a is None:
            n.parte = n.arriva = chiede
            continue
        vincolo = a.vincolo.toordinal() if a.vincolo else None
        zero = n.durata == 0
        a.da_legami = None if chiede is None else _data(chiede - (1 if zero and a.cardine and n.sera else 0))
        if vincolo is not None and a.fissa:
            n.parte = vincolo
            if chiede is not None and a.da_legami > a.vincolo:
                violati += _violazioni(a, n, nodi, per_id)
            n.sera = False
        elif vincolo is not None and (chiede is None or vincolo >= chiede):
            n.parte, n.sera = vincolo, False
        elif chiede is not None:
            n.parte = chiede
        else:
            n.parte, n.sera = base, False
        n.arriva = n.parte + n.durata
        if a.cardine:
            a.inizio = a.fine = _data(n.parte - (1 if n.sera else 0))
        else:
            n.sera = False
            a.inizio = _data(n.parte)
            a.fine = None if a.durata is None else _data(n.arriva - 1)
    foglie = [a for a in att if not a.gruppo]
    termine = max((nodi[a.id].arriva for a in foglie), default=base)
    tardi: dict[str, tuple[int, int]] = {}  # inizio e fine più tardi possibili
    for k in reversed(ordine):
        n = nodi[k]
        ultimo = termine
        for s, tipo, ritardo in n.poi:
            limite = tardi[s][0] - ritardo + (n.durata if tipo == II else 0)
            ultimo = min(ultimo, limite)
        tardi[k] = (ultimo - n.durata, ultimo)
        if n.att is not None:
            n.att.margine = tardi[k][0] - n.parte
            n.att.critica = n.att.margine <= 0
    _riepiloghi(att)
    prime = [a for a in att if a.padre_id is None]
    date_ = [a.inizio for a in foglie if a.inizio]
    fini = [a.fine for a in foglie if a.fine]
    dal, al = min(date_, default=None), max(fini, default=None)
    return Esito(att, dal, al, (al - dal).days + 1 if dal and al else 0, violati, _somma(prime), _avanzamento(foglie),
                 sum(1 for a in foglie if a.durata is None and not a.cardine))  # fmt: skip


def _data(giorno: int) -> date:
    if not date(ANNO_MIN, 1, 1).toordinal() <= giorno <= date(ANNO_MAX, 12, 31).toordinal():
        raise CronoprogrammaNonValido(f"Le date escono dagli anni {ANNO_MIN}-{ANNO_MAX}: controlla durate e ritardi")
    return date.fromordinal(giorno)


def _violazioni(a: Attivita, n: _Nodo, nodi: dict[str, _Nodo], per_id: dict[str, Attivita]) -> list[Violazione]:
    out = []
    for p, tipo, ritardo in n.prima:
        q = nodi[p]
        da = q.arriva if tipo == FI else q.parte
        if da is None:
            continue
        tolti = 1 if a.cardine and (q.sera or (tipo == FI and q.durata > 0)) else 0
        giorni = da + ritardo - tolti - n.parte
        if giorni <= 0:
            continue
        altra = per_id[p.lstrip("<>")]
        perche = "del suo gruppo" if altra.id == a.padre_id else f"con «{_nome(altra)}»"
        out.append(Violazione(a.id, altra.id, giorni, f"«{_nome(a)}» ha una data fissa che non rispetta il legame {perche}: "
                              f"dovrebbe cominciare {'un giorno' if giorni == 1 else f'{giorni} giorni'} dopo"))  # fmt: skip
    return out


def _somma(elenco: list[Attivita]) -> Decimal | None:
    valori = [a.importo for a in elenco if a.importo is not None]
    return somma(valori) if valori else None


def _avanzamento(foglie: list[Attivita]) -> Decimal:
    """Media pesata con gli importi; se manca anche un solo importo, con le durate."""
    con_peso = [a for a in foglie if not a.cardine] or foglie
    if con_peso and all(a.importo is not None for a in con_peso) and somma(a.importo for a in foglie) > 0:
        pesi = [(a, a.importo or ZERO) for a in foglie]
    else:
        pesi = [(a, Decimal(a.durata or 0)) for a in con_peso]
    totale = sum((p for _, p in pesi), ZERO)
    if not totale:
        pesi, totale = [(a, Decimal(1)) for a in con_peso], Decimal(len(con_peso))
    return cent(sum((a.avanzamento * p for a, p in pesi), ZERO) / totale) if totale else ZERO


def _riepiloghi(att: list[Attivita]) -> None:
    """Date, importo, avanzamento e margine dei gruppi, dal più interno."""
    foglie: dict[str, list[Attivita]] = {}
    per_id = {a.id: a for a in att}
    for a in att:
        if not a.gruppo:
            p = a.padre_id
            while p is not None:
                foglie.setdefault(p, []).append(a)
                p = per_id[p].padre_id
    for a in att:
        if a.gruppo:
            f = foglie[a.id]
            a.inizio, a.fine = min((x.inizio for x in f if x.inizio), default=None), max((x.fine for x in f if x.fine), default=None)
            a.durata = (a.fine - a.inizio).days + 1 if a.inizio and a.fine else None
            a.importo, a.avanzamento = _somma(f), _avanzamento(f)
            a.margine = min((x.margine for x in f if x.margine is not None), default=None)
            a.critica = any(x.critica for x in f)
            a.vincolo, a.fissa, a.cardine, a.da_legami = None, False, False, None


def togli_vincoli_inutili(elenco: Iterable[Attivita], inizio: date) -> list[Attivita]:
    """Toglie i «non prima del» che i legami, o l'inizio del cronoprogramma, danno già: le date non cambiano e, spostando chi precede, le altre seguono.
    Le date fisse restano."""
    att = calcola(elenco, inizio).attivita
    for a in att:
        if a.vincolo is not None and not a.fissa and a.vincolo == (a.da_legami or inizio):
            a.vincolo = None
    return att


# --------------------------------------------------------------------------- dopo una sospensione o una proroga


def finita(a: Attivita) -> bool:
    return a.avanzamento >= CENTO


@dataclass
class Spostamento:
    attivita: list[Attivita]  # quelle della versione nuova
    esito: Esito
    righe: list[dict[str, Any]]  # che cosa cambia, per l'anteprima
    finite: int


def sposta_non_finite(elenco: Iterable[Attivita], inizio: date, giorni: int) -> Spostamento:
    """Le attività finite restano dove sono, quelle in corso si allungano, quelle da cominciare partono [giorni] dopo."""
    if not 1 <= giorni <= MAX_DURATA:
        raise CronoprogrammaNonValido("Scrivi di quanti giorni spostare le attività")
    prima = {a.id: a for a in calcola(elenco, inizio).attivita}
    nuove = [replace(a, predecessori=list(a.predecessori)) for a in prima.values()]
    finite = 0
    for a in nuove:
        if a.gruppo:
            continue
        if finita(a):
            finite += 1
            a.vincolo, a.fissa = a.inizio, True
        elif a.avanzamento > 0:
            a.vincolo, a.fissa = a.inizio, True
            a.durata = None if a.durata is None or a.cardine else a.durata + giorni
        else:
            a.vincolo = a.inizio + timedelta(giorni)
    for a in nuove:
        if not a.gruppo and a.durata is not None and a.durata > MAX_DURATA:
            raise CronoprogrammaNonValido(f"«{_nome(a)}» supera la durata massima")
    nuove = togli_vincoli_inutili(nuove, inizio)
    esito = calcola(nuove, inizio)
    righe = []
    for a in esito.attivita:
        p = prima[a.id]
        if a.gruppo or (a.inizio, a.fine) == (p.inizio, p.fine):
            continue
        righe.append({"id": a.id, "codice": a.codice, "nome": a.nome, "inizio_prima": p.inizio, "fine_prima": p.fine, "inizio": a.inizio, "fine": a.fine,
                      "come": "in corso: dura di più" if p.avanzamento > 0 else "parte dopo"})  # fmt: skip
    return Spostamento(nuove, esito, righe, finite)


# --------------------------------------------------------------------------- dal computo


def dai_gruppi(gruppi: list[dict[str, Any]], elenco: Iterable[Attivita], nuovo_id: Any, separatore: str = " > ") -> list[Attivita]:
    """Attività dalle categorie di un computo: `gruppi` = [{nome, importo}] nell'ordine del file. I livelli diventano gruppi; durate vuote. L'importo di
    una categoria che ha anche sottocategorie va in un'attività con lo stesso nome dentro il gruppo."""
    att = list(elenco)
    ordine = max((a.ordine for a in att), default=-1)
    codice = int(codice_nuovo(att)) - 1
    percorsi = [tuple(x.strip() for x in (g["nome"] or "Senza categoria").split(separatore) if x.strip()) or ("Senza categoria",) for g in gruppi]
    con_figli = {p[:i] for p in percorsi for i in range(1, len(p))}
    creati: dict[tuple[str, ...], str] = {}

    def crea(nome: str, padre: str | None, importo: Decimal | None) -> str:
        nonlocal ordine, codice
        ordine, codice = ordine + 1, codice + 1
        a = Attivita(nuovo_id(), str(codice), nome[:500], importo=importo, padre_id=padre, ordine=ordine)
        att.append(a)
        return a.id

    for g, p in zip(gruppi, percorsi, strict=True):
        padre = None
        for i in range(1, len(p) + (1 if p in con_figli else 0)):
            if p[:i] not in creati:
                creati[p[:i]] = crea(p[i - 1], padre, None)
            padre = creati[p[:i]]
        crea(p[-1], padre, cent(g["importo"]))
    return ordina(att)


# --------------------------------------------------------------------------- database


def da_riga(r: Any) -> Attivita:
    """Da AttivitaCronoprogramma."""
    return Attivita(r.id, r.codice, r.nome, r.inizio, r.fine, r.importo, Decimal(r.avanzamento or 0), r.padre_id, r.durata, r.vincolo, bool(r.fissa), bool(r.cardine),
                    [Legame(x["da"], x.get("tipo") or FI, int(x.get("ritardo") or 0)) for x in r.predecessori or []], r.ordine, margine=r.margine, critica=bool(r.critica))  # fmt: skip


async def leggi_attivita(db: Any, cronoprogramma_id: str) -> list[Attivita]:
    from sqlalchemy import select

    from common.esecuzione.modelli_cronoprogramma import AttivitaCronoprogramma as R

    return ordina([da_riga(r) for r in await db.scalars(select(R).where(R.cronoprogramma_id == cronoprogramma_id).order_by(R.ordine))])


async def attivita_vigenti(db: Any, ente_id: str, contratto_id: str) -> list[Attivita]:
    """Le attività del cronoprogramma vigente del contratto, nell'ordine a video e con le date calcolate; vuoto se non ce n'è uno vigente."""
    from sqlalchemy import select

    from common.esecuzione.modelli_cronoprogramma import VIGENTE, Cronoprogramma

    if not str(contratto_id).isdecimal():
        return []
    v = await db.scalar(select(Cronoprogramma.id).where(Cronoprogramma.ente_id == ente_id, Cronoprogramma.contratto_id == int(contratto_id), Cronoprogramma.stato == VIGENTE,
                                                        Cronoprogramma.eliminato_il.is_(None)).order_by(Cronoprogramma.numero.desc()).limit(1))  # fmt: skip
    return await leggi_attivita(db, v) if v else []
