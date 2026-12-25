"""Prezzari nel database: importazione a blocchi, ricerca, confronto fra edizioni (23/12/2026, migrazione 0171).

La stessa voce in due edizioni si riconosce prima dal codice uguale, poi dalla `chiave` (codice senza prefisso di Regione e anno).
Ricerca: tutte le parole devono esserci, anche in parte; le parole intere si cercano per radice (murature → muratur…). È un LIKE
sulle voci dei prezzari scelti. L'indice FULLTEXT non c'è di proposito: misurato su MySQL 8.0 con 118.000 voci vere, il parser ngram
è più lento (3-5 s contro 0,3-0,4 s in un prezzario, 1-2 s in tutti e cinque) e raddoppia l'importazione; il parser predefinito non
trova le parole dopo l'apostrofo («dell'acqua»).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import snowballstemmer
from sqlalchemy import Select, case, delete, func, insert, literal, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from common.contabilita import prezzari_lettura as L
from common.contabilita.modelli import Prezzario, VocePrezzario
from common.contabilita.numeri import testo

REGIONALE, CONTRATTO, NUOVI_PREZZI, ALTRO = "regionale", "contratto", "nuovi_prezzi", "altro"
TIPI = {REGIONALE: "Prezzario regionale", CONTRATTO: "Elenco prezzi di contratto", NUOVI_PREZZI: "Nuovi prezzi", ALTRO: "Altro elenco"}
NUOVO, AGGIORNA, SOSTITUISCI = "nuovo", "aggiorna", "sostituisci"
BLOCCO = 1000
V = VocePrezzario
_COLONNE = ("codice", "articolo", "descrizione", "descrizione_ridotta", "um", "prezzo", "altri_prezzi", *L.INCIDENZE, "capitolo")


class ImportazioneNonValida(ValueError):
    """Messaggio per l'utente."""


def voce_out(v: Any, intera: bool = True) -> dict[str, Any]:
    out = {"id": v.id, "prezzario_id": v.prezzario_id, "codice": v.codice, "descrizione": v.descrizione, "descrizione_ridotta": v.descrizione_ridotta,
           "um": v.um, "prezzo": testo(v.prezzo), **{k: testo(getattr(v, k)) for k in L.INCIDENZE}, "capitolo": v.capitolo, "ha_analisi": bool(v.analisi)}  # fmt: skip
    if intera:
        out |= {"articolo": v.articolo, "altri_prezzi": v.altri_prezzi, "analisi": v.analisi}
    return out


# --------------------------------------------------------------------------- importazione


def _riga(prezzario_id: str, v: L.Voce, ordine: int) -> dict[str, Any]:
    return {"prezzario_id": prezzario_id, "chiave": L.chiave(v.codice), "ordine": ordine, **{k: getattr(v, k) for k in _COLONNE}}


def _forma(v: Any) -> Any:
    return v.quantize(Decimal("0.00001")) if isinstance(v, Decimal) else v or None


def _uguale(a: Any, b: L.Voce) -> bool:
    return all(_forma(getattr(a, k)) == _forma(getattr(b, k)) for k in _COLONNE)


async def _presenti(db: AsyncSession, prezzario_id: str) -> dict[str, Any]:
    righe = (await db.execute(select(V.id, V.ordine, *(getattr(V, k) for k in _COLONNE)).where(V.prezzario_id == prezzario_id))).all()
    return {r.codice.casefold(): r for r in righe}


async def differenze(db: AsyncSession, prezzario_id: str, voci: list[L.Voce]) -> dict[str, int]:
    """Che cosa cambia nel prezzario con queste voci."""
    presenti = await _presenti(db, prezzario_id)
    conta = {"nuove": 0, "modificate": 0, "uguali": 0, "prezzo_cambiato": 0}
    for v in voci:
        r = presenti.pop(v.codice.casefold(), None)
        if r is None:
            conta["nuove"] += 1
        elif _uguale(r, v):
            conta["uguali"] += 1
        else:
            conta["modificate"] += 1
            conta["prezzo_cambiato"] += _forma(r.prezzo) != _forma(v.prezzo)
    return {**conta, "assenti": len(presenti)}


async def importa(db: AsyncSession, p: Prezzario, voci: list[L.Voce], modo: str) -> dict[str, int]:
    """Scrive le voci nel prezzario (già nel database). «aggiorna»: cambia quelle con lo stesso codice, aggiunge le nuove e lascia
    le altre; «sostituisci»: l'elenco diventa quello del file. Non fa il commit."""
    conta = {"nuove": 0, "modificate": 0, "uguali": 0, "tolte": 0}
    if modo == SOSTITUISCI:
        if await db.scalar(select(func.count()).select_from(V).where(V.prezzario_id == p.id, V.analisi.is_not(None))):
            raise ImportazioneNonValida("Questo elenco contiene analisi di nuovi prezzi, che andrebbero perse: scegli «Aggiorna»")
        conta["tolte"] = (await db.execute(delete(V).where(V.prezzario_id == p.id))).rowcount
    da_aggiungere, inizio = voci, 0
    if modo == AGGIORNA:
        presenti = await _presenti(db, p.id)
        inizio = max((r.ordine for r in presenti.values()), default=-1) + 1
        da_aggiungere, cambiate = [], []
        for v in voci:
            r = presenti.get(v.codice.casefold())
            if r is None:
                da_aggiungere.append(v)
            elif _uguale(r, v):
                conta["uguali"] += 1
            else:
                cambiate.append({"id": r.id, "chiave": L.chiave(v.codice), **{k: getattr(v, k) for k in _COLONNE}})
        for i in range(0, len(cambiate), BLOCCO):
            await db.execute(update(V), cambiate[i : i + BLOCCO])
        conta["modificate"] = len(cambiate)
    for i in range(0, len(da_aggiungere), BLOCCO):
        await db.execute(insert(V), [_riga(p.id, v, inizio + i + n) for n, v in enumerate(da_aggiungere[i : i + BLOCCO])])
    conta["nuove"] = len(da_aggiungere)
    await conta_voci(db, p)
    return conta


async def conta_voci(db: AsyncSession, p: Prezzario) -> None:
    await db.flush()
    p.numero_voci = await db.scalar(select(func.count()).select_from(V).where(V.prezzario_id == p.id)) or 0


# --------------------------------------------------------------------------- ricerca


_VUOTE = set("a ad al allo alla ai agli alle con da dal dalla dei del della delle dello di e ed gli i il in la le lo nel nella o per su sul "
             "tra fra un una uno".split())  # fmt: skip

def parole(q: str) -> list[str]:
    """Le parole da cercare, ridotte alla radice quando sono parole intere; senza articoli e preposizioni."""
    tutte = [p for x in q.lower().split() if (p := x.strip(",;:()[]\"«»"))][:12]
    utili = [p for p in tutte if p not in _VUOTE] or tutte
    stemmer = snowballstemmer.stemmer("italian")
    out = []
    for p in utili:
        if len(p) >= 5 and p.isalpha():
            radice = stemmer.stemWord(p)
            p = radice if len(radice) >= 4 and p.startswith(radice) else p
        if p not in out:
            out.append(p)
    return out


def _like(t: str) -> str:
    return t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def ricerca(base: Select, q: str, ordine_prezzo: bool = False) -> tuple[Select, Select]:
    """(query degli id ordinati per pertinenza, query del conteggio) a partire da `base`, una select di VocePrezzario già filtrata
    per ente e prezzari."""
    q = " ".join((q or "").split())[:200]
    elenco = parole(q)
    punti = literal(0)
    if elenco:
        codice = _like("".join(q.split()))
        condizioni = []
        for p in elenco:
            x = _like(p)
            condizioni.append(or_(V.codice.like(f"%{x}%", escape="\\"), V.descrizione.like(f"%{x}%", escape="\\")))
            punti = punti + case((V.descrizione.like(f"{x}%", escape="\\"), 8), else_=0)
            punti = punti + case((or_(V.descrizione.like(f"% {x}%", escape="\\"), V.descrizione.like(f"%'{x}%", escape="\\")), 3), else_=0)
            punti = punti + case((V.descrizione_ridotta.like(f"%{x}%", escape="\\"), 5), else_=0)
        base = base.where(*condizioni)
        punti = punti + case((V.codice == q, 1000), (V.codice.like(f"{codice}%", escape="\\"), 500), (V.codice.like(f"%{codice}%", escape="\\"), 200), else_=0)
        if len(elenco) > 1:
            punti = punti + case((V.descrizione.like(f"%{_like(q)}%", escape="\\"), 20), else_=0)
    conteggio = select(func.count()).select_from(base.with_only_columns(V.id).order_by(None).subquery())
    chiavi = [V.prezzo] if ordine_prezzo else [punti.desc()] if elenco else []
    if elenco and not ordine_prezzo and not (len(elenco) == 1 and any(c.isdigit() for c in q)):  # cercando un codice vale l'ordine del prezzario
        chiavi.append(func.length(V.descrizione))
    return base.with_only_columns(V.id).order_by(*chiavi, V.prezzario_id, V.ordine, V.id), conteggio


async def capitoli(db: AsyncSession, prezzario_id: str) -> list[dict[str, Any]]:
    """Tutti i livelli dei capitoli con il numero di voci: {percorso, nome, livello, voci}."""
    righe = (await db.execute(select(V.capitolo, func.count(), func.min(V.ordine)).where(V.prezzario_id == prezzario_id, V.capitolo.is_not(None))
                              .group_by(V.capitolo))).all()  # fmt: skip
    conta: dict[str, list[int]] = {}
    for percorso, n, ordine in sorted(righe, key=lambda r: r[2]):
        pezzi = percorso.split(L.SEPARATORE)
        for i in range(1, len(pezzi) + 1):
            voce = conta.setdefault(L.SEPARATORE.join(pezzi[:i]), [0, i - 1])
            voce[0] += n
    # i sotto capitoli subito dopo il loro capitolo
    figli: dict[str, list[str]] = {}
    for percorso in conta:
        figli.setdefault(percorso.rpartition(L.SEPARATORE)[0], []).append(percorso)
    out = []

    def aggiungi(padre: str) -> None:
        for percorso in figli.get(padre, ()):
            n, livello = conta[percorso]
            out.append({"percorso": percorso, "nome": percorso.rpartition(L.SEPARATORE)[2], "livello": livello, "voci": n})
            aggiungi(percorso)

    aggiungi("")
    return out


def nel_capitolo(percorso: str):
    return or_(V.capitolo == percorso, V.capitolo.like(f"{_like(percorso)}{L.SEPARATORE}%", escape="\\"))


# --------------------------------------------------------------------------- abbinamento e confronto


@dataclass
class Indice:
    """Voci di un prezzario per codice e per chiave. Una chiave che indica più voci non abbina."""

    per_codice: dict[str, Any] = field(default_factory=dict)
    per_chiave: dict[str, Any] = field(default_factory=dict)

    def trova(self, codice: str) -> Any | None:
        return self.per_codice.get(codice.strip().casefold()) or self.per_chiave.get(L.chiave(codice)) or None


def indicizza(righe: Iterable[Any]) -> Indice:
    i = Indice()
    for r in righe:
        i.per_codice[r.codice.casefold()] = r
        i.per_chiave[r.chiave] = None if r.chiave in i.per_chiave else r
    return i


async def indice(db: AsyncSession, prezzario_id: str, codici: list[str] | None = None) -> Indice:
    """`codici`: solo le voci che servono (un computo ne usa poche su decine di migliaia)."""
    base = select(V).where(V.prezzario_id == prezzario_id)
    if codici is None:
        return indicizza((await db.scalars(base)).all())
    righe: dict[int, Any] = {}
    chiavi = sorted({L.chiave(c) for c in codici if c.strip()})
    for i in range(0, len(chiavi), 500):
        righe |= {r.id: r for r in (await db.scalars(base.where(V.chiave.in_(chiavi[i : i + 500])))).all()}
    return indicizza(righe.values())


AUMENTATO, DIMINUITO, UGUALE, NUOVA, TOLTA = "aumentato", "diminuito", "uguale", "nuova", "tolta"
STATI = {AUMENTATO: "Prezzo aumentato", DIMINUITO: "Prezzo diminuito", UGUALE: "Prezzo uguale", NUOVA: "Voce nuova", TOLTA: "Voce tolta"}


@dataclass
class Differenza:
    stato: str
    prima: Any | None  # righe con id, codice, um, prezzo, capitolo, ordine
    dopo: Any | None
    um_diversa: bool = False
    descrizione_diversa: bool = False

    @property
    def variazione(self) -> Decimal | None:
        """Percentuale sul prezzo di prima; None se manca un prezzo o cambia l'unità di misura."""
        if self.prima is None or self.dopo is None or self.um_diversa or not self.prima.prezzo or self.dopo.prezzo is None:
            return None
        return ((self.dopo.prezzo - self.prima.prezzo) * 100 / self.prima.prezzo).quantize(Decimal("0.01"))


@dataclass
class Confronto:
    righe: list[Differenza]
    conteggi: dict[str, int]
    media: Decimal | None  # media semplice delle variazioni
    capitoli: list[dict[str, Any]]


async def confronta(db: AsyncSession, prima_id: str, dopo_id: str) -> Confronto:
    colonne = (V.id, V.codice, V.chiave, V.um, V.prezzo, V.capitolo, V.ordine)
    prima = (await db.execute(select(*colonne).where(V.prezzario_id == prima_id).order_by(V.ordine))).all()
    dopo = (await db.execute(select(*colonne).where(V.prezzario_id == dopo_id).order_by(V.ordine))).all()
    vecchie, usate, righe = indicizza(prima), set(), []
    for r in dopo:
        v = vecchie.trova(r.codice)
        if v is None or v.id in usate:
            righe.append(Differenza(NUOVA, None, r))
            continue
        usate.add(v.id)
        x = Differenza(UGUALE, v, r, um_diversa=L.um_confronto(v.um) != L.um_confronto(r.um))
        if v.prezzo != r.prezzo:
            x.stato = DIMINUITO if v.prezzo is not None and (r.prezzo is None or r.prezzo < v.prezzo) else AUMENTATO
        righe.append(x)
    righe += [Differenza(TOLTA, v, None) for v in prima if v.id not in usate]
    # descrizioni: si leggono a blocchi e si confrontano senza differenze di forma
    coppie = [x for x in righe if x.prima is not None and x.dopo is not None]
    for i in range(0, len(coppie), 2000):
        blocco = coppie[i : i + 2000]
        testi = await descrizioni(db, [x.prima.id for x in blocco] + [x.dopo.id for x in blocco])
        for x in blocco:
            a, b = testi[x.prima.id][0], testi[x.dopo.id][0]
            x.descrizione_diversa = a != b and L.testo_confronto(a) != L.testo_confronto(b)
    conteggi = dict.fromkeys((*STATI, "um_diversa", "descrizione_diversa"), 0)
    variazioni, per_capitolo = [], {}
    for x in righe:
        conteggi[x.stato] += 1
        conteggi["um_diversa"] += x.um_diversa
        conteggi["descrizione_diversa"] += x.descrizione_diversa
        if (n := x.variazione) is not None:
            variazioni.append(n)
            per_capitolo.setdefault((x.dopo.capitolo or "Senza capitolo").split(L.SEPARATORE)[0], []).append(n)

    def media(v: list[Decimal]) -> Decimal:
        return (sum(v, Decimal(0)) / len(v)).quantize(Decimal("0.01"))

    return Confronto(righe, conteggi, media(variazioni) if variazioni else None,
                     [{"capitolo": k, "voci": len(v), "media": testo(media(v))} for k, v in per_capitolo.items()])  # fmt: skip


async def descrizioni(db: AsyncSession, ids: list[int]) -> dict[int, tuple[str, str | None]]:
    out: dict[int, tuple[str, str | None]] = {}
    for i in range(0, len(ids), 5000):
        for r in (await db.execute(select(V.id, V.descrizione, V.descrizione_ridotta).where(V.id.in_(ids[i : i + 5000])))).all():
            out[r.id] = (r.descrizione, r.descrizione_ridotta)
    return out


def filtra(c: Confronto, stato: str | None, q: str | None, cerca: Callable[[str], str] = str.casefold) -> list[Differenza]:
    """Righe di uno stato (o «um_diversa», «descrizione_diversa», «cambiate») e con il testo nel codice o nel capitolo."""
    righe = c.righe
    if stato == "cambiate":
        righe = [x for x in righe if x.stato != UGUALE or x.um_diversa]
    elif stato in ("um_diversa", "descrizione_diversa"):
        righe = [x for x in righe if getattr(x, stato)]
    elif stato:
        righe = [x for x in righe if x.stato == stato]
    if q:
        t = cerca(q.strip())
        righe = [x for x in righe if any(t in cerca(y) for r in (x.prima, x.dopo) if r is not None for y in (r.codice, r.capitolo or ""))]
    return righe


async def applicabili(db: AsyncSession, sd: AsyncSession, contratti: Iterable[Any], colonne: Iterable[str]) -> dict[int, dict[str, Any]]:
    """{contratto: {id, nome, anno, territorio, ereditato}}: il prezzario scritto nel contratto o, se manca, quello del suo accordo quadro.
    [colonne]: quelle presenti nella tabella dei contratti (senza la migrazione 0178 non ce n'è nessuno)."""
    from common.dati_ente.modelli import Contratto

    if "prezzario_id" not in colonne:
        return {}
    contratti = list(contratti)
    padri = {c.padre_id for c in contratti if not c.prezzario_id and c.padre_id}
    del_padre = dict((await sd.execute(select(Contratto.id, Contratto.prezzario_id).where(Contratto.id.in_(padri)))).tuples().all()) if padri else {}
    scelti = {c.id: (c.prezzario_id, False) if c.prezzario_id else (del_padre.get(c.padre_id), True) for c in contratti}
    ids = {p for p, _ in scelti.values() if p}
    nomi = {p.id: p for p in (await db.scalars(select(Prezzario).where(Prezzario.id.in_(ids)))).all()} if ids else {}
    return {i: {"id": p, "nome": nomi[p].nome, "anno": nomi[p].anno, "territorio": nomi[p].territorio, "ereditato": e} for i, (p, e) in scelti.items() if p in nomi}
