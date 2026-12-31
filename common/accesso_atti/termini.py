"""Accesso agli atti – termini di una richiesta: funzioni pure, senza IA. Un termine che cade in un giorno festivo non si sposta in avanti (data prudente)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from common.accesso_atti import norme as N
from common.calcoli.termini import calcola_termine

NON_CALCOLATE = "Procedura avviata prima dell'1/7/2023 (D.Lgs. 50/2016, art. 53): regole non calcolate"


@dataclass
class Termini:
    scadenza: date | None = None
    rimasti: int | None = None
    sospeso: bool = False
    provvisorio: bool = False  # dipende da un evento non ancora avvenuto o non registrato
    decidere_dal: date | None = None  # prima i controinteressati possono ancora opporsi
    consegnare_dal: date | None = None
    note: list[str] = field(default_factory=list)


def _piu(giorno: date, giorni: int) -> date:
    return date.fromisoformat(calcola_termine(giorno, giorni, regola_scadenza_festiva=False)["valore"])


def opposizione_entro(c: Any) -> date | None:
    return _piu(c.ricevuta, N.GIORNI_OPPOSIZIONE) if c.ricevuta else None


def _sospensione(avvisati: list[Any]) -> tuple[date, date, bool]:
    """Inizio, fine e se la fine è solo stimata: dalla prima comunicazione all'ultima opposizione o alla fine dei dieci giorni."""
    fini, stimata = [], False
    for c in avvisati:
        limite = opposizione_entro(c)
        if limite is None:
            limite, stimata = _piu(c.comunicazione, N.GIORNI_OPPOSIZIONE), True
        fini.append(min(c.opposizione, limite) if c.opposizione else limite)
    return min(c.comunicazione for c in avvisati), max(fini), stimata


def calcola(r: Any, controinteressati: Iterable[Any], oggi: date, *, vecchio: bool | None = None) -> Termini:
    """`vecchio`: la gara è del D.Lgs. 50/2016 (None: non si sa)."""
    t, tutti = Termini(), list(controinteressati)
    avvisati = [c for c in tutti if c.comunicazione]
    if r.tipo == N.GARA and vecchio:
        t.note.append(NON_CALCOLATE)
        return t
    if r.tipo == N.CIVICO and tutti:
        t.note.append("L'accesso civico semplice riguarda dati da pubblicare: di regola non ha controinteressati")
    inizio, giorni = r.data, N.GIORNI
    if r.correzione_chiesta and r.tipo in (N.DOCUMENTALE, N.GARA):
        if r.correzione_ricevuta is None:
            t.note.append("In attesa della richiesta corretta: poi i 30 giorni ricominciano (D.P.R. 184/2006, art. 6 c. 5)")
            t.sospeso = True
            return t
        inizio = r.correzione_ricevuta
        t.note.append("Trenta giorni dalla richiesta corretta (D.P.R. 184/2006, art. 6 c. 5)")
        if (r.correzione_chiesta - r.data).days > N.GIORNI_CORREZIONE:
            t.note.append(f"La correzione è stata chiesta dopo {N.GIORNI_CORREZIONE} giorni: il nuovo inizio è da verificare")
    elif r.correzione_chiesta:
        t.note.append("Per l'accesso civico la legge non fa ricominciare il termine se la richiesta va corretta")
    if r.tipo == N.GENERALIZZATO and avvisati:
        da, a, t.provvisorio = _sospensione(avvisati)
        giorni += max((a - da).days, 0)
        t.sospeso = da <= oggi < a
        t.note.append(f"Sospeso dal {da:%d/%m/%Y} al {a:%d/%m/%Y} per i controinteressati (art. 5 c. 5)" + (", data stimata: manca una ricevuta" if t.provvisorio else ""))
    t.scadenza = _piu(inizio, giorni)
    t.rimasti = (t.scadenza - oggi).days
    if r.tipo in (N.DOCUMENTALE, N.GARA):
        t.note.append("Senza risposta nel termine la richiesta si intende respinta (L. 241/1990, art. 25 c. 4)")
    if avvisati and r.tipo != N.CIVICO:
        limiti = [opposizione_entro(c) for c in avvisati if not c.opposizione]
        if None in limiti:
            t.note.append("Manca la data di ricezione di una comunicazione: non si può decidere finché non c'è")
        elif limiti:
            t.decidere_dal = max(limiti) + timedelta(days=1)
            if t.scadenza < t.decidere_dal:
                t.note.append("Il termine scade prima della fine delle opposizioni: la legge non lo sospende, valuta un differimento")
    _consegna(t, r, avvisati, vecchio)
    return t


def _consegna(t: Termini, r: Any, avvisati: list[Any], vecchio: bool | None) -> None:
    if r.tipo == N.GARA:
        if vecchio is None:
            t.note.append("Data di avvio della procedura non indicata: ipotizzato il D.Lgs. 36/2023")
        if r.aggiudicazione is None:
            t.note.append("Offerte, verbali e atti di valutazione non si danno prima dell'aggiudicazione (art. 35 c. 2 e 3)")
        elif r.oscuramento_negato:
            t.consegnare_dal = _piu(r.aggiudicazione, N.GIORNI_OSCURAMENTO) + timedelta(days=1)
            t.note.append("Le parti dichiarate segrete e non riconosciute si danno solo dopo i 10 giorni per il ricorso (art. 36 c. 5)")
    elif r.tipo == N.GENERALIZZATO and r.esito in (N.ACCOLTA, N.PARZIALE) and (opposti := [c for c in avvisati if c.opposizione]):
        if any(c.avviso_ricevuto is None for c in opposti):
            t.note.append("Accolta nonostante l'opposizione: avvisa chi si è opposto e registra la ricezione, poi servono 15 giorni (art. 5 c. 6)")
        else:
            t.consegnare_dal = max(_piu(c.avviso_ricevuto, N.GIORNI_CONSEGNA) for c in opposti)
            t.note.append("Accolta nonostante l'opposizione: i documenti si danno dopo 15 giorni dall'avviso (art. 5 c. 6)")
