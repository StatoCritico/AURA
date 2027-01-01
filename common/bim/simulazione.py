"""Simulazione 4D e 5D (31/12/2026, progettazione/aura_bim_simulazione.md): attività del cronoprogramma ↔ elementi del modello, situazione a una data.

Funzioni pure. Le regole dello stato di un elemento sono anche in bim/src/web/dati/simulazione.ts, per far scorrere le date nel browser: i casi di
bim/tests/dati/simulazione_casi.json li provano tutti e due.

- Il primo e l'ultimo giorno di un'attività sono lavorati: «in corso» vale da `inizio` a `fine` compresi, «finito» dal giorno dopo.
- Un elemento può avere più attività: conta quella in corso (prima la demolizione, poi la costruzione); altrimenti l'ultima finita; altrimenti la prima
  che comincerà. Prima di una demolizione l'elemento c'è già, prima di una costruzione no.
- Gli importi non si calcolano qui: vengono da common/esecuzione/cronoprogramma_economia.py e valgono per l'attività, mai per il singolo elemento."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from common.bim import classi as K
from common.bim import esplora as X
from common.contabilita import computo_origini as O
from common.contabilita.numeri import ZERO, cent, somma
from common.esecuzione import cronoprogramma_economia as E
from common.esecuzione.cronoprogramma import Attivita

COSTRUZIONE, DEMOLIZIONE, PROVVISORIO, SOLO_TEMPO = "costruzione", "demolizione", "provvisorio", "solo_tempo"
TIPI = {COSTRUZIONE: "Costruzione", DEMOLIZIONE: "Demolizione", PROVVISORIO: "Opera provvisoria", SOLO_TEMPO: "Solo tempo"}
NON_INIZIATO, IN_CORSO, IN_DEMOLIZIONE, IN_USO = "non_iniziato", "in_corso", "in_demolizione", "in_uso"
PRESENTE, TOLTO, ESISTENTE, SENZA_DATE, SENZA_ATTIVITA = "presente", "tolto", "esistente", "senza_date", "senza_attivita"
STATI = {NON_INIZIATO: "Non ancora iniziato", IN_CORSO: "In corso", IN_DEMOLIZIONE: "In demolizione", IN_USO: "Opera provvisoria presente", PRESENTE: "Finito",
         TOLTO: "Demolito o rimosso", ESISTENTE: "Esistente, da demolire", SENZA_DATE: "Attività senza date", SENZA_ATTIVITA: "Senza attività"}  # fmt: skip
STATI_ATTIVITA = {"senza_date": "Senza date", "non_iniziata": "Non iniziata", "in_corso": "In corso", "finita": "Finita"}
# non sono cose che si costruiscono: volumi, fori e contenitori (come SPENTE_ALL_APERTURA in bim/src/web/dati/classi_it.ts)
NON_COSTRUITE = frozenset({"IFCSPACE", "IFCSPATIALZONE", "IFCOPENINGELEMENT", "IFCOPENINGSTANDARDCASE", "IFCVIRTUALELEMENT", "IFCEXTERNALSPATIALELEMENT", "IFCVOIDINGFEATURE"})
_CONTENITORI = frozenset({"IFCPROJECT", "IFCSITE", "IFCBUILDING", "IFCBUILDINGSTOREY", "IFCSPACE", "IFCSPATIALZONE", "IFCFACILITY", "IFCFACILITYPART", "IFCBRIDGE",
                          "IFCBRIDGEPART", "IFCROAD", "IFCROADPART", "IFCRAILWAY", "IFCRAILWAYPART"})  # fmt: skip
MAX_GIORNI = 20_000
MAX_GUID = 100_000  # scelti a mano per un'attività in un modello
MOSTRATI = 200
SCARTO = Decimal(1)  # punti percentuali sotto i quali un'attività è «in linea»

Tempi = tuple[str, date | None, date | None]  # tipo dell'attività, inizio, fine


# --------------------------------------------------------------------------- stato a una data


def stato(attivita: Iterable[Tempi], giorno: date) -> str:
    """Lo stato di un elemento con queste attività. Quelle di solo tempo non contano."""
    vere = [a for a in attivita if a[0] != SOLO_TEMPO]
    if not vere:
        return SENZA_ATTIVITA
    datate = [a for a in vere if a[1] and a[2]]
    if not datate:
        return SENZA_DATE
    in_corso = {t for t, i, f in datate if i <= giorno <= f}
    if in_corso:
        return IN_DEMOLIZIONE if DEMOLIZIONE in in_corso else IN_CORSO if COSTRUZIONE in in_corso else IN_USO
    if finite := [(f, t == DEMOLIZIONE) for t, _, f in datate if f < giorno and t != PROVVISORIO]:
        return TOLTO if max(finite)[1] else PRESENTE
    if any(f < giorno for _, _, f in datate):  # solo opere provvisorie finite
        return NON_INIZIATO if any(t == COSTRUZIONE for t, _, _ in datate) else TOLTO
    return ESISTENTE if min((i, t == DEMOLIZIONE) for t, i, _ in datate)[1] else NON_INIZIATO


def stato_attivita(a: Attivita, giorno: date) -> str:
    if not (a.inizio and a.fine):
        return "senza_date"
    return "non_iniziata" if giorno < a.inizio else "finita" if giorno > a.fine else "in_corso"


def previsto(a: Attivita, giorno: date) -> Decimal | None:
    """Percentuale di tempo trascorsa a tutto il [giorno]: lo stesso andamento uniforme della curva degli importi."""
    if not (a.inizio and a.fine):
        return None
    if giorno < a.inizio:
        return ZERO
    if giorno >= a.fine:
        return Decimal(100)
    return Decimal(100) * ((giorno - a.inizio).days + 1) / ((a.fine - a.inizio).days + 1)


def confronto(a: Attivita, giorno: date, oggi: date) -> str | None:
    """indietro, in_linea, avanti. None se non si può dire: attività senza date, o giorno futuro (l'avanzamento registrato è quello di adesso)."""
    if giorno > oggi or (p := previsto(a, giorno)) is None:
        return None
    d = a.avanzamento - p
    return "indietro" if d < -SCARTO else "avanti" if d > SCARTO else "in_linea"


# --------------------------------------------------------------------------- 5D


def previsto_per_giorno(elenco: Iterable[Attivita]) -> tuple[date, list[Decimal]] | None:
    """(primo giorno, importo previsto cumulato a tutto quel giorno e i successivi) dalla vigilia dei lavori alla fine: i valori di `maturato`, la curva
    del cronoprogramma. None se nessuna attività ha date e importo o il periodo è troppo lungo."""
    att = E.con_importo(elenco)
    if not att:
        return None
    dal, al = min(a.inizio for a in att) - timedelta(1), max(a.fine for a in att)
    if (al - dal).days > MAX_GIORNI:
        return None
    comincia: dict[date, list[Attivita]] = {}
    for a in att:
        comincia.setdefault(a.inizio, []).append(a)
    aperte: list[Attivita] = []
    finite, valori = ZERO, []
    for n in range((al - dal).days + 1):
        g = dal + timedelta(n)
        aperte += comincia.get(g, [])
        valori.append(cent(finite + E.maturato(aperte, g)))
        if any(a.fine <= g for a in aperte):
            finite += somma(a.importo for a in aperte if a.fine <= g)
            aperte = [a for a in aperte if a.fine > g]
    return dal, valori


def alla_data(punti: list[dict[str, Any]], giorno: date) -> dict[str, Any] | None:
    """L'ultimo SAL registrato fino a quel giorno, da `cronoprogramma_economia.serie_sal`."""
    return next((p for p in reversed(punti) if p["data"] <= giorno), None)


# --------------------------------------------------------------------------- collegamenti con un cronoprogramma nuovo


@dataclass
class Legame:
    """Un'attività collegata com'è salvata."""

    id: str
    attivita_id: str
    codice: str
    nome: str
    tipo: str = COSTRUZIONE


@dataclass
class Ritrovata:
    legame: Legame
    attivita: Attivita | None
    come: str = ""  # id, uguale (codice e nome), nome, codice
    motivo: str = ""  # perché non c'è più, o che cosa controllare


def _n(testo: str | None) -> str:
    return " ".join((testo or "").split()).casefold()


def ritrova(legami: Iterable[Legame], attivita: Iterable[Attivita]) -> list[Ritrovata]:
    """Per ogni attività collegata quella del cronoprogramma di adesso: per id; poi per codice e nome; poi per il solo nome, se è uno solo; poi per il solo
    codice, da controllare. Un'attività non si dà a due collegamenti. Chi non si ritrova resta fra i persi, con il motivo."""
    legami, tutte = list(legami), list(attivita)
    foglie = [a for a in tutte if not a.gruppo]
    esito: dict[str, Ritrovata] = {}
    prese: set[str] = set()

    def giro(come: str, chiave_l, chiave_a) -> None:
        per: dict[Any, list[Attivita]] = {}
        for a in foglie:
            per.setdefault(chiave_a(a), []).append(a)
        for x in legami:
            trovate = per.get(chiave_l(x), []) if x.id not in esito else []
            if len(trovate) == 1 and (a := trovate[0]).id not in prese:
                prese.add(a.id)
                esito[x.id] = Ritrovata(x, a, come)

    giro("id", lambda x: x.attivita_id, lambda a: a.id)
    giro("uguale", lambda x: (_n(x.codice), _n(x.nome)), lambda a: (_n(a.codice), _n(a.nome)))
    giro("nome", lambda x: _n(x.nome), lambda a: _n(a.nome))
    giro("codice", lambda x: _n(x.codice), lambda a: _n(a.codice))
    gruppi = {a.id for a in tutte if a.gruppo} | {(_n(a.codice), _n(a.nome)) for a in tutte if a.gruppo}
    for x in legami:
        r = esito.get(x.id)
        if r is None:
            motivo = "Ora è un gruppo: collega le attività che contiene" if x.attivita_id in gruppi or (_n(x.codice), _n(x.nome)) in gruppi else "Non è più nel cronoprogramma"
            esito[x.id] = Ritrovata(x, None, motivo=motivo)
        elif r.come == "codice":
            r.motivo = f"Il codice {x.codice} ora è «{r.attivita.nome[:100]}», prima era «{x.nome[:100]}»: controlla"
        elif r.come == "nome":
            r.motivo = f"Il codice era {x.codice}, ora è {r.attivita.codice}"
    return [esito[x.id] for x in legami]


# --------------------------------------------------------------------------- elementi


@dataclass
class Scelta:
    """Gli elementi di un'attività in un modello, com'è salvata."""

    filtri: list[dict[str, Any]] | None
    modo: str
    guid: list[str]


@dataclass
class Presi:
    da_regola: list[str] = field(default_factory=list)
    a_mano: list[str] = field(default_factory=list)
    persi: list[str] = field(default_factory=list)  # scelti a mano, non più nel modello
    errore: str | None = None  # la regola non si può leggere

    @property
    def tutti(self) -> list[str]:
        return list(dict.fromkeys([*self.da_regola, *self.a_mano]))


def controlla_regola(filtri: list[dict[str, Any]], modo: str) -> None:
    """RicercaNonValida se un filtro è sbagliato o non ce n'è nessuno (prenderebbe tutto il modello)."""
    if not filtri:
        raise X.RicercaNonValida("Aggiungi almeno un filtro: una regola senza filtri prende tutto il modello")
    X.filtro(filtri, modo)


def leggi_elementi(scelte: dict[str, Scelta], elementi: Iterable[tuple[dict, dict]]) -> dict[str, Presi]:
    """Una passata sull'indice di una versione per tutte le attività. Un elemento senza GUID non si può collegare."""
    esiti = {k: Presi() for k in scelte}
    prove = []
    for k, s in scelte.items():
        if s.filtri:
            try:
                controlla_regola(s.filtri, s.modo)
                prove.append((esiti[k], X.filtro(s.filtri, s.modo)))
            except X.RicercaNonValida as e:
                esiti[k].errore = str(e)
    cercati = {g for s in scelte.values() for g in s.guid}
    presenti: set[str] = set()
    piani, di = {}, None
    for testata, e in elementi:
        guid = e.get("guid")
        if not guid:
            continue
        if guid in cercati:
            presenti.add(guid)
        if prove:
            if di is not testata:
                piani, di = X._piani(testata), testata
            for esito, prova in prove:
                if prova(e, piani):
                    esito.da_regola.append(guid)
    for k, s in scelte.items():
        p = esiti[k]
        p.da_regola = list(dict.fromkeys(p.da_regola))
        for g in dict.fromkeys(s.guid):
            (p.a_mano if g in presenti else p.persi).append(g)
    return esiti


def _contenuti(testata: dict) -> dict[int, list[int]]:
    """{id di un insieme (scala, facciata…): id di tutte le sue parti}, dall'albero dell'indice. Piani ed edifici non sono insiemi."""
    out: dict[int, list[int]] = {}
    radici = testata.get("spaziale") or []
    pila = [(n, ()) for n in (radici if isinstance(radici, list) else [radici]) if isinstance(n, dict)]
    while pila:
        n, sopra = pila.pop()
        if n.get("id") is None:
            continue
        for k in sopra:
            out[k].append(n["id"])
        dentro = sopra
        if (n.get("figli") or n.get("elementi")) and str(n.get("classe") or "").upper() not in _CONTENITORI:
            dentro = (*sopra, n["id"])
            out.setdefault(n["id"], [])
        for k in dentro:
            out[k] += n.get("elementi") or []
        pila += [(f, dentro) for f in n.get("figli") or []]
    return out


def elementi_per_attivita(presi: dict[str, list[str]], elementi: Iterable[tuple[dict, dict]]) -> list[dict[str, Any]]:
    """Gli elementi disegnati del modello con le loro attività: {guid, classe, nome, tipo, piano, attivita: [chiave di `presi`]}. Collegare un insieme
    collega le sue parti. Locali, fori e volumi vuoti ci sono solo se hanno un'attività."""
    per_guid: dict[str, list[str]] = {}
    for k, guid in presi.items():
        for g in guid:
            per_guid.setdefault(g, []).append(k)
    tutti = list(elementi)
    testata = tutti[-1][0] if tutti else {}
    piani = X._piani(testata)
    contenuti = _contenuti(testata)
    per_id: dict[Any, list[str]] = {}
    for _, e in tutti:
        if (ks := per_guid.get(e.get("guid") or "")) is not None:
            for i in (e.get("id"), *contenuti.get(e.get("id"), ())):
                x = per_id.setdefault(i, [])
                x += [k for k in ks if k not in x]
    out = []
    for _, e in tutti:
        ks = per_id.get(e.get("id"), [])
        if e.get("box") is None or not ks and str(e.get("classe") or "").upper() in NON_COSTRUITE:
            continue
        out.append({"guid": e.get("guid"), "classe": K.nome_ifc(e.get("classe")) or e.get("classe"), "nome": e.get("nome"), "tipo": e.get("tipo"),
                    "piano": next(iter(X.valori(e, "piano", piani)), None), "attivita": ks})  # fmt: skip
    return out


def nomi(guid: Iterable[str], elementi: Iterable[tuple[dict, dict]]) -> dict[str, str]:
    """{guid: «classe nome»} per dire quali elementi mancano, letti dalla versione in cui c'erano."""
    cercati = set(guid)
    return {e["guid"]: f"{K.nome_ifc(e.get('classe')) or e.get('classe') or ''} {e.get('nome') or ''}".strip() for _, e in elementi if e.get("guid") in cercati}


# --------------------------------------------------------------------------- proposta dal computo

CATEGORIE, CAPITOLI = "categorie", "capitoli"


@dataclass
class Proposta:
    gruppo: str  # categoria o capitolo del computo
    attivita: Attivita | None = None
    motivo: str = ""  # perché non c'è un'attività
    guid: dict[str, list[str]] = field(default_factory=dict)  # versione del modello da cui viene la misura -> elementi
    detrazioni: int = 0  # righe saltate


def _livelli(nome: str) -> tuple[str, ...]:
    return tuple(_n(x) for x in nome.split(">") if x.strip())


def _attivita_del_gruppo(nome: str, foglie: list[tuple[tuple[str, ...], Attivita]]) -> tuple[Attivita | None, str]:
    livelli = _livelli(nome) or (_n("Senza categoria"),)
    # una categoria che ha anche sottocategorie sta in un'attività con lo stesso nome dentro il gruppo (cronoprogramma.dai_gruppi)
    for prova in (lambda p: p in (livelli, (*livelli, livelli[-1])), lambda p: p[-1] == livelli[-1]):
        trovate = [a for p, a in foglie if prova(p)]
        if len(trovate) == 1:
            return trovate[0], ""
        if trovate:
            return None, f"{len(trovate)} attività hanno questo nome: scegli tu"
    return None, "Nessuna attività ha questo nome: scegli tu"


def proponi(dati: dict[str, Any], per: str, attivita: Iterable[Attivita]) -> list[Proposta]:
    """Dalle misure prese dal modello (`origine` IFC) di un computo: gli elementi di ogni categoria o capitolo e l'attività con lo stesso nome. Le
    detrazioni non contano: una finestra tolta dall'intonaco non è intonaco."""
    tutte = list(attivita)
    per_id = {a.id: a for a in tutte}

    def percorso(a: Attivita) -> tuple[str, ...]:
        p, x = [], a
        while x is not None and len(p) < 50:
            p.append(_n(x.nome))
            x = per_id.get(x.padre_id)
        return tuple(reversed(p))

    foglie = [(percorso(a), a) for a in tutte if not a.gruppo]
    out: dict[str, Proposta] = {}
    voci = dati.get("voci") or []
    for i, _, m, o in O.con_origine(dati):
        if o["tipo"] != O.IFC or not o.get("versione"):
            continue
        nome = (voci[i].get("categoria" if per == CATEGORIE else "capitolo") or "").strip() or "Senza categoria"
        if nome not in out:
            a, motivo = _attivita_del_gruppo(nome, foglie)
            out[nome] = Proposta(nome, a, motivo)
        x = out[nome]
        if m.get("detrazione"):
            x.detrazioni += 1
            continue
        x.guid.setdefault(o["versione"], []).extend(O.elementi(o))
    for x in out.values():
        x.guid = {v: list(dict.fromkeys(g)) for v, g in x.guid.items()}
    return [x for x in out.values() if x.guid]
