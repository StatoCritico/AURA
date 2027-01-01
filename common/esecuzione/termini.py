"""Termini di esecuzione di un contratto: consegna, durata, sospensioni, proroghe, fine dei lavori. Modulo puro più una lettura dal database.

È il punto comune fra Verbali (che scrive i fatti) e chi usa le date: Cronoprogramma, Varianti, Sicurezza, calendario.

Regole:
- il termine decorre dalla data del verbale di consegna; con consegne parziali, dall'ultimo dei verbali (D.Lgs. 36/2023, art. 121, comma 9, e
  allegato II.14, art. 3, comma 9). Una consegna in via d'urgenza vale finché non c'è quella totale o parziale;
- scadenza = consegna + durata in giorni naturali e consecutivi + giorni di sospensione + giorni di proroga, come il conto dei giorni di
  «CRE e collaudo» (il giorno della consegna non si conta);
- i giorni di una sospensione vanno dalla sua data a quella della ripresa. Due sospensioni totali sovrapposte non contano due volte;
- una sospensione parziale non sposta il termine da sola: contano i giorni scritti nel verbale di ripresa;
- una sospensione aperta non è nella scadenza: si aggiunge alla ripresa ([scadenza_provvisoria] dice dove cadrebbe riprendendo oggi);
- dove non c'è un verbale registrato si usano le date di `procedimento_dati` (scheda CRE e collaudo), dicendolo negli avvisi."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

CONSEGNA, SOSPENSIONE, RIPRESA, PROROGA, ULTIMAZIONE = "consegna", "sospensione", "ripresa", "proroga", "ultimazione"
TOTALE, PARZIALE, URGENZA = "totale", "parziale", "urgenza"
VERBALE, SCHEDA = "verbale", "scheda"  # da dove viene un dato: un verbale registrato o la scheda CRE e collaudo


@dataclass
class Termini:
    """Un dato che AURA non conosce resta None ed è spiegato in `avvisi`: mai una data inventata."""

    consegna: date | None = None
    durata_giorni: int | None = None  # naturali e consecutivi, dal contratto
    giorni_sospensione: int = 0
    giorni_proroga: int = 0
    sospeso_dal: date | None = None  # sospensione ancora aperta
    scadenza: date | None = None  # termine contrattuale aggiornato
    ultimazione: date | None = None  # effettiva
    sospensioni: list[tuple[date, date | None]] = field(default_factory=list)  # totali
    avvisi: list[str] = field(default_factory=list)
    sospensioni_parziali: list[tuple[date, date | None]] = field(default_factory=list)
    parziale_dal: date | None = None  # sospensione parziale ancora aperta
    fonti: dict[str, str] = field(default_factory=dict)  # consegna, ultimazione, sospensione, proroga → VERBALE o SCHEDA


def coppie(fatti: Iterable[Any]) -> list[tuple[Any, Any | None]]:
    """(sospensione, ripresa o None): la ripresa chiude la sospensione che indica, altrimenti l'ultima ancora aperta prima di lei."""
    fatti = sorted(fatti, key=lambda f: (f.data, f.numero))
    sospensioni = [f for f in fatti if f.tipo == SOSPENSIONE]
    chiuse: dict[str, Any] = {}
    riprese = [f for f in fatti if f.tipo == RIPRESA]
    for r in sorted(riprese, key=lambda r: r.sospensione_id is None):  # prima quelle che dicono quale
        aperte = [s for s in sospensioni if s.id not in chiuse and s.data <= r.data]
        scelta = next((s for s in aperte if s.id == r.sospensione_id), None) if r.sospensione_id else aperte[-1] if aperte else None
        if scelta is not None:
            chiuse[scelta.id] = r
    return [(s, chiuse.get(s.id)) for s in sospensioni]


def giorni_sospesi(periodi: Iterable[tuple[date, date | None]], dal: date | None = None, fino: date | None = None) -> int:
    """I giorni dei periodi, contati una volta sola se si sovrappongono. Prima di [dal] non contano; quelli aperti solo con [fino]."""
    totale, coperto = 0, dal
    for inizio, fine in sorted((a, b or fino) for a, b in periodi if b or fino):
        inizio = max(inizio, coperto) if coperto else inizio
        if fine > inizio:
            totale += (fine - inizio).days
        coperto = max(coperto, fine) if coperto else fine
    return totale


def calcola(fatti: Iterable[Any], durata: int | None, dati: Any = None) -> Termini:
    """[fatti]: verbali registrati (tipo, modalita, data, giorni, id, numero, sospensione_id); [dati]: la riga di `procedimento_dati`."""
    fatti = sorted(fatti, key=lambda f: (f.data, f.numero))
    t = Termini(durata_giorni=durata if durata and durata > 0 else None)

    def dalla_scheda(campo: str) -> Any:
        return getattr(dati, campo, None) if dati is not None else None

    consegne = [f for f in fatti if f.tipo == CONSEGNA]
    totali = [f for f in consegne if f.modalita == TOTALE]
    parziali = [f for f in consegne if f.modalita == PARZIALE]
    if scelta := totali[0] if totali else parziali[-1] if parziali else consegne[0] if consegne else None:
        t.consegna, t.fonti["consegna"] = scelta.data, VERBALE
        if not totali:
            t.avvisi.append("La consegna è parziale: il termine decorre dall'ultimo verbale e si sposta se ne arriva un altro" if parziali
                            else "C'è solo la consegna in via d'urgenza: il termine decorre da quella finché non si registra la consegna definitiva")  # fmt: skip
    elif x := dalla_scheda("data_consegna"):
        t.consegna, t.fonti["consegna"] = x, SCHEDA
        t.avvisi.append("La consegna viene dalla scheda «CRE e collaudo»: manca il verbale")

    legate = coppie(fatti)
    totali_, parziali_ = [(s, r) for s, r in legate if s.modalita != PARZIALE], [(s, r) for s, r in legate if s.modalita == PARZIALE]
    t.sospensioni = [(s.data, r.data if r else None) for s, r in totali_]
    t.sospensioni_parziali = [(s.data, r.data if r else None) for s, r in parziali_]
    t.sospeso_dal = min((a for a, b in t.sospensioni if b is None), default=None)
    t.parziale_dal = min((a for a, b in t.sospensioni_parziali if b is None), default=None)
    if legate:
        t.giorni_sospensione = giorni_sospesi(t.sospensioni, t.consegna) + sum(r.giorni or 0 for _, r in parziali_ if r)
        t.fonti["sospensione"] = VERBALE
        if any(r is not None and r.giorni is None for _, r in parziali_):
            t.avvisi.append("Una sospensione parziale è finita senza i giorni che spostano il termine: contano zero finché non si scrivono nel verbale di ripresa")
    elif x := dalla_scheda("giorni_sospensione"):
        t.giorni_sospensione, t.fonti["sospensione"] = x, SCHEDA
        t.avvisi.append("I giorni di sospensione vengono dalla scheda «CRE e collaudo»: mancano i verbali")

    if proroghe := [f for f in fatti if f.tipo == PROROGA]:
        t.giorni_proroga, t.fonti["proroga"] = sum(f.giorni or 0 for f in proroghe), VERBALE
    elif x := dalla_scheda("giorni_proroga"):
        t.giorni_proroga, t.fonti["proroga"] = x, SCHEDA
        t.avvisi.append("I giorni di proroga vengono dalla scheda «CRE e collaudo»: mancano i verbali")

    if ultimazioni := [f for f in fatti if f.tipo == ULTIMAZIONE]:
        t.ultimazione, t.fonti["ultimazione"] = ultimazioni[-1].data, VERBALE
    elif x := dalla_scheda("data_ultimazione"):
        t.ultimazione, t.fonti["ultimazione"] = x, SCHEDA
        t.avvisi.append("L'ultimazione viene dalla scheda «CRE e collaudo»: manca il verbale")

    if t.consegna is None:
        t.avvisi.append("Manca la consegna: senza, la scadenza non si calcola")
    if t.durata_giorni is None:
        t.avvisi.append("Manca la durata in giorni: senza, la scadenza non si calcola")
    if t.consegna and t.durata_giorni:
        t.scadenza = t.consegna + timedelta(days=t.durata_giorni + t.giorni_sospensione + t.giorni_proroga)
    if t.sospeso_dal and t.ultimazione is None:
        t.avvisi.append(f"Sospensione aperta dal {t.sospeso_dal:%d/%m/%Y}: la scadenza si sposterà alla ripresa")
    return t


def scadenza_provvisoria(t: Termini, oggi: date) -> date | None:
    """Dove cadrebbe la scadenza se la sospensione totale aperta finisse oggi; None se non c'è una sospensione aperta o una scadenza."""
    if t.scadenza is None or t.sospeso_dal is None or t.ultimazione is not None:
        return None
    return t.scadenza + timedelta(days=giorni_sospesi(t.sospensioni, t.consegna, oggi) - giorni_sospesi(t.sospensioni, t.consegna))


def conto(t: Termini, oggi: date) -> dict[str, Any]:
    """Giorni che mancano o di ritardo: `giorni` è positivo se mancano, negativo in ritardo, None se non si può dire."""
    provvisoria = scadenza_provvisoria(t, oggi)
    fine = provvisoria or t.scadenza
    giorni = None if fine is None else (fine - (t.ultimazione or oggi)).days
    return {"giorni": giorni, "finiti": t.ultimazione is not None, "scadenza_provvisoria": provvisoria}


async def leggi_verbali(db: Any, ente_id: str, contratto_id: int, ordine_id: str | None = None) -> list[Any]:
    """I verbali registrati del contratto (senza quelli degli ordini di lavoro) o di un ordine di lavoro."""
    from sqlalchemy import select

    from common.esecuzione.modelli_verbali import REGISTRATO, Verbale

    q = select(Verbale).where(Verbale.ente_id == ente_id, Verbale.contratto_id == contratto_id, Verbale.stato == REGISTRATO,
                              Verbale.eliminato_il.is_(None), Verbale.ordine_id == ordine_id if ordine_id else Verbale.ordine_id.is_(None))  # fmt: skip
    return list(await db.scalars(q.order_by(Verbale.data, Verbale.numero)))


async def termini(db: Any, ente_id: str, contratto_id: str) -> Termini:
    """I termini del contratto dai verbali registrati e, dove mancano, da `procedimento_dati`."""
    from sqlalchemy import select

    from common.dati_ente import scrittura
    from common.dati_ente.db import ha_colonna
    from common.dati_ente.modelli import Contratto
    from common.procedimento.modelli import ProcedimentoDati

    numero = int(contratto_id)
    c = await scrittura.leggi(db, Contratto, numero)
    durata = c.durata_giorni if c is not None and await ha_colonna(db, Contratto, "durata_giorni") else None
    dati = await db.scalar(select(ProcedimentoDati).where(ProcedimentoDati.ente_id == ente_id, ProcedimentoDati.contratto_id == str(numero)))
    return calcola(await leggi_verbali(db, ente_id, numero), durata, dati)


async def termini_ordine(db: Any, ente_id: str, contratto_id: str, ordine_id: str) -> Termini:
    """I termini di un ordine di lavoro: solo dai suoi verbali. La durata è quella scritta nel verbale di consegna."""
    fatti = await leggi_verbali(db, ente_id, int(contratto_id), ordine_id)
    durata = next((f.giorni for f in reversed(fatti) if f.tipo == CONSEGNA and f.giorni), None)
    return calcola(fatti, durata)
