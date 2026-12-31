"""Stato delle scadenze di ogni sede (funzione 7, 23/12/2026), ricavato in modo generico dai registri: tutte le tabelle
con `scadenza` e `sede_id`, senza elencarle qui (un registro nuovo entra da sé).

    rosso   almeno una scadenza passata              giallo  almeno una entro PREAVVISO_GIORNI (180)
    verde   tutte oltre, e nessuna riga incompleta   grigio  nessun dato, o righe senza data o da completare

Il verde non si dà mai se manca qualcosa: basta una riga senza scadenza, o con la data lontana ma con un avviso di dati
mancanti del suo registro (colonne COLONNE_AVVISI), e la sede è grigia, con il numero di quelle righe. Non contano le righe chiuse (valido_al), quelle in uno stato chiuso (dismesso,
cessata, non dovuta...) né le sedi dismesse. Una lettura aggregata per tabella, non una per sede."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Date, and_, case, func, literal, or_, select

from common.manutenzione.base import MATERIE, PREAVVISO_GIORNI, STATI_CHIUSI, Tabella, esito_scadenza
from common.manutenzione.documenti import materia as materia_riga
from common.manutenzione.documenti import valido
from common.manutenzione.inail import CHIUSE as CHIUSE_INAIL

ROSSO, GIALLO, VERDE, GRIGIO = "rosso", "giallo", "verde", "grigio"
# stati che chiudono le righe di una tabella, oltre a STATI_CHIUSI
CHIUSI_PROPRI: dict[str, frozenset[str]] = {
    "mt_adempimenti": frozenset({"fatto", "non dovuto"}), "mt_inail_pratiche": CHIUSE_INAIL}


# colonne calcolate dai registri con ciò che manca o va sistemato nella riga
COLONNE_AVVISI = ("da_completare", "da_fare", "avviso")


def colonna_avvisi(t: Tabella):
    return next((getattr(t.modello, c) for c in COLONNE_AVVISI if c in t.modello.__table__.columns), None)


def registri() -> dict[str, Tabella]:
    from common.manutenzione.registri import REGISTRI  # qui: registri.py importa i moduli del pacchetto

    return REGISTRI


def con_scadenza(schede: Iterable[str] | None = None) -> list[Tabella]:
    """Tabelle che contano nello stato; [schede] = le voci del menu che l'utente vede (None: tutte)."""
    ammesse = None if schede is None else set(schede)
    return [t for t in registri().values()
            if t.scadenza and "sede_id" in t.modello.__table__.columns and (ammesse is None or t.scheda in ammesse)]  # fmt: skip


def stati_chiusi(t: Tabella) -> frozenset[str]:
    return STATI_CHIUSI | CHIUSI_PROPRI.get(t.nome, frozenset())


def chiusa(t: Tabella, riga: Any) -> bool:
    return getattr(riga, "stato", None) in stati_chiusi(t)


def _aperte(t: Tabella, oggi: date):
    m = t.modello
    c = [valido(m, oggi)]
    if "stato" in m.__table__.columns:
        c.append(or_(m.stato.is_(None), m.stato.not_in(stati_chiusi(t))))
    return and_(*c)


@dataclass
class Stato:
    """Conteggi delle righe aperte di una sede (o di una materia di una sede)."""

    scadute: int = 0
    in_scadenza: int = 0
    ok: int = 0
    senza_data: int = 0
    incomplete: int = 0  # con la data lontana ma con dati mancanti
    prossima: date | None = None  # la scadenza più vicina (anche passata)

    def aggiungi(self, scadute: int, in_scadenza: int, ok: int, senza_data: int, incomplete: int, prossima: Any) -> None:
        self.scadute += int(scadute or 0)
        self.in_scadenza += int(in_scadenza or 0)
        self.ok += int(ok or 0)
        self.senza_data += int(senza_data or 0)
        self.incomplete += int(incomplete or 0)
        if prossima is not None:
            p = prossima if isinstance(prossima, date) else date.fromisoformat(str(prossima)[:10])
            self.prossima = p if self.prossima is None else min(self.prossima, p)

    @property
    def colore(self) -> str:
        if self.scadute:
            return ROSSO
        if self.in_scadenza:
            return GIALLO
        return VERDE if self.ok and not (self.senza_data or self.incomplete) else GRIGIO

    def testo(self) -> str:
        """In parole, senza affidarsi al colore."""
        parti = []
        if self.scadute:
            parti.append(f"{self.scadute} scadut{'a' if self.scadute == 1 else 'e'}")
        if self.in_scadenza:
            parti.append(f"{self.in_scadenza} entro {PREAVVISO_GIORNI} giorni")
        if not parti and self.ok:
            parti.append("nessuna scadenza vicina")
        if self.senza_data:
            parti.append(f"{self.senza_data} rig{'a' if self.senza_data == 1 else 'he'} senza data")
        if self.incomplete:
            parti.append(f"{self.incomplete} da completare")
        return ", ".join(parti) or "nessun dato nei registri"

    def json(self) -> dict[str, Any]:
        return {"stato": self.colore, "testo": self.testo(), "scadute": self.scadute, "in_scadenza": self.in_scadenza,
                "ok": self.ok, "senza_data": self.senza_data, "incomplete": self.incomplete,
                "prossima": self.prossima.isoformat() if self.prossima else None}  # fmt: skip


async def per_sede(sessione, schede: Iterable[str] | None = None, oggi: date | None = None) -> dict[int, Stato]:
    """Stato di tutte le sedi non dismesse che hanno almeno una riga aperta nei registri (le altre sono grigie)."""
    from common.dati_ente.modelli import Sede

    oggi = oggi or date.today()
    limite = oggi + timedelta(days=PREAVVISO_GIORNI)
    uscita: dict[int, Stato] = {}
    for t in con_scadenza(schede):
        m, s, av = t.modello, getattr(t.modello, t.scadenza), colonna_avvisi(t)
        incompleta = and_(s > limite, av.is_not(None), av != "") if av is not None else None
        q = (select(m.sede_id, func.sum(case((s < oggi, 1), else_=0)), func.sum(case((and_(s >= oggi, s <= limite), 1), else_=0)),
                    func.sum(case((s > limite, 1), else_=0)), func.sum(case((s.is_(None), 1), else_=0)),
                    func.sum(case((incompleta, 1), else_=0)) if incompleta is not None else literal(0), func.min(s, type_=Date))
             .join(Sede, Sede.id == m.sede_id)
             .where(_aperte(t, oggi), or_(Sede.dismessa.is_(None), Sede.dismessa.is_(False)), valido(Sede, oggi))
             .group_by(m.sede_id))  # fmt: skip
        for sede_id, *conti in (await sessione.execute(q)).all():
            uscita.setdefault(sede_id, Stato()).aggiungi(*conti)
    return uscita


async def della_sede(sessione, sede_id: int, schede: Iterable[str] | None = None, oggi: date | None = None) -> dict[str, Any]:
    """Dettaglio di una sede: le righe scadute, in scadenza e senza data per materia; quelle a posto solo contate."""
    oggi = oggi or date.today()
    materie: dict[str, dict[str, Any]] = {}
    totale = Stato()
    for t in con_scadenza(schede):
        s = getattr(t.modello, t.scadenza)
        q = select(t.modello).where(t.modello.sede_id == sede_id, _aperte(t, oggi)).order_by(s.is_(None), s, t.modello.id)
        for r in (await sessione.scalars(q)).all():
            quando = getattr(r, t.scadenza)
            esito = esito_scadenza(quando, oggi)
            av = colonna_avvisi(t)
            manca = (getattr(r, av.key) or None) if av is not None else None
            chiave = materia_riga(t, r)
            m = materie.setdefault(chiave, {"materia": chiave, "etichetta": MATERIE.get(chiave, chiave), "conti": Stato(), "righe": []})
            conti = (esito == "scaduta", esito == "in_scadenza", esito == "ok", esito == "senza_data", esito == "ok" and bool(manca), quando)
            m["conti"].aggiungi(*conti)
            totale.aggiungi(*conti)
            if esito != "ok" or manca:
                m["righe"].append({"tabella": t.nome, "registro": t.titolo, "scheda": t.scheda, "id": r.id,
                                   "etichetta": t.etichetta(r) or f"{t.titolo} {r.id}", "esito": esito, "manca": manca,
                                   "scadenza": quando.isoformat() if quando else None,
                                   "giorni": (quando - oggi).days if quando else None})  # fmt: skip
    ordine = list(MATERIE)
    elenco = sorted(materie.values(), key=lambda m: ordine.index(m["materia"]) if m["materia"] in ordine else len(ordine))
    for m in elenco:
        m.update(m.pop("conti").json())
        m["righe"].sort(key=lambda r: (r["scadenza"] is None, r["scadenza"] or ""))
    return {**totale.json(), "materie": elenco, "preavviso": PREAVVISO_GIORNI}


async def elenco(sessione, schede: Iterable[str] | None = None, entro: int | None = 365, sede_id: int | None = None,
                 padiglione_id: int | None = None, oggi: date | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """Tutte le scadenze dei registri, dalla più vecchia: quelle passate e quelle entro [entro] giorni (None: tutte). Con
    [padiglione_id] anche le righe della sede senza padiglione."""
    from common.dati_ente.modelli import Padiglione, Sede

    from common.patrimonio.in_costruzione import SUFFISSO, esclusioni

    oggi = oggi or date.today()
    es = await esclusioni(sessione)
    cantieri = es.sedi  # restano in elenco, riconoscibili
    uscita: list[dict[str, Any]] = []
    for t in con_scadenza(schede):
        m, s = t.modello, getattr(t.modello, t.scadenza)
        q = (select(m, Sede, Padiglione).join(Sede, Sede.id == m.sede_id).outerjoin(Padiglione, Padiglione.id == m.padiglione_id)
             .where(_aperte(t, oggi), s.is_not(None), or_(Sede.dismessa.is_(None), Sede.dismessa.is_(False)), valido(Sede, oggi)))  # fmt: skip
        if entro is not None:
            q = q.where(s <= oggi + timedelta(days=entro))
        if sede_id:
            q = q.where(m.sede_id == sede_id)
        if padiglione_id:
            q = q.where(or_(m.padiglione_id.is_(None), m.padiglione_id == padiglione_id))
        for r, sede, p in (await sessione.execute(q)).all():
            quando, chiave = getattr(r, t.scadenza), materia_riga(t, r)
            uscita.append({"tabella": t.nome, "registro": t.titolo, "scheda": t.scheda, "id": r.id, "materia": chiave, "etichetta_materia": MATERIE.get(chiave, chiave),
                           "etichetta": t.etichetta(r) or f"{t.titolo} {r.id}", "sede_id": sede.id,
                           "sede": f"{sede.codice} – {sede.denominazione}{SUFFISSO if sede.id in cantieri else ''}", "in_costruzione": es.fuori(sede.id, r.padiglione_id),
                           "padiglione": (f"{p.codice} – {p.nome}" if p.nome else p.codice) + (SUFFISSO if p.id in es.padiglioni else "") if p is not None else None,
                           "che_cosa": next((v for c in ("adempimento", "termine_di", "prossimo_adempimento") if (v := getattr(r, c, None))), None),
                           "scadenza": quando.isoformat(), "giorni": (quando - oggi).days, "esito": esito_scadenza(quando, oggi)})  # fmt: skip
    return sorted(uscita, key=lambda r: (r["scadenza"], r["sede"], r["tabella"], r["id"]))
