"""Accesso agli atti – bozze delle lettere: testo fisso con i dati della richiesta, senza IA. Ciò che manca resta scritto «Da verificare: …». Nessun invio.

Le bozze stanno in AURA accanto alla richiesta e non fra gli atti: contengono i dati del richiedente, visibili solo con il permesso della scheda."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Any

from common.accesso_atti import norme as N

CONTROINTERESSATI, ACCOGLIMENTO, PARZIALE, DINIEGO = "controinteressati", "accoglimento", "parziale", "diniego"
LETTERE = {
    CONTROINTERESSATI: "Comunicazione ai controinteressati",
    ACCOGLIMENTO: "Accoglimento",
    PARZIALE: "Accoglimento parziale o differimento",
    DINIEGO: "Diniego motivato",
}
FIRMA = "Da verificare: nome e qualifica del responsabile del procedimento di accesso"


def _g(d: date | None, che: str) -> str:
    return f"{d:%d/%m/%Y}" if d else f"Da verificare: {che}"


def componi(tipo: str, r: Any, documenti: Iterable[Any], controinteressati: Iterable[Any], *, contratto: str = "", scritto_a: Any | None = None,
            consegnare_dal: date | None = None) -> tuple[str, str]:  # fmt: skip
    """(titolo, testo) della bozza. [scritto_a]: il controinteressato destinatario."""
    if tipo not in LETTERE:
        raise ValueError("Lettera sconosciuta")
    documenti, tutti = list(documenti), list(controinteressati)
    n = f"{r.numero}/{r.anno}"
    prot = f" (prot. {r.protocollo})" if r.protocollo else ""
    su = f" relativa al contratto {contratto}" if contratto else ""
    istanza = f"richiesta di accesso n. {n} del {r.data:%d/%m/%Y}{prot}{su}"
    dati = [x for x in documenti if x.decisione != "escluso"]
    fuori = [x for x in documenti if x.decisione == "escluso"]
    if tipo == CONTROINTERESSATI:
        nome = scritto_a.nome if scritto_a is not None else "Da verificare: controinteressato"
        # al controinteressato si dice che cosa è chiesto, non chi lo chiede: l'identità la valuta l'ufficio
        p = [f"Spett.le {nome}", (scritto_a.contatti or "") if scritto_a is not None else "", f"Oggetto: {istanza}. Comunicazione ai controinteressati", "",
             f"È arrivata una richiesta di accesso ai sensi {N.NORMA[r.tipo]} con questo oggetto: {r.oggetto}",
             "La richiesta riguarda documenti che vi interessano:" if documenti else "Da verificare: documenti che riguardano il controinteressato", *(f"- {x.nome};" for x in documenti),
             f"Entro {N.GIORNI_OPPOSIZIONE} giorni dal ricevimento di questa comunicazione potete presentare un'opposizione motivata, anche per via telematica "
             + ("(art. 5, comma 5, del D.Lgs. 33/2013)." if r.tipo == N.GENERALIZZATO else "(art. 3 del D.P.R. 184/2006)."),
             "Indicate quali parti ritenete riservate e perché. Trascorso il termine decideremo comunque sulla richiesta.",
             "Da verificare: se comunicare anche il nome del richiedente e allegare copia della richiesta."]  # fmt: skip
        return f"{LETTERE[tipo]} – {nome}", "\n".join([*(x for i, x in enumerate(p) if x or i == 3), "", FIRMA])
    p = [f"A {r.richiedente}", r.contatti or "", f"Oggetto: {istanza}. " + {ACCOGLIMENTO: "Accoglimento", DINIEGO: "Diniego"}.get(
        tipo, "Differimento" if r.esito == N.DIFFERITA else "Accoglimento parziale"), ""]  # fmt: skip
    p.append(f"Vista la vostra richiesta, presentata ai sensi {N.NORMA[r.tipo]}, con oggetto: {r.oggetto}")
    if r.motivazione:
        p.append(f"Considerata la motivazione indicata: {r.motivazione}")
    if avvisati := [c for c in tutti if c.comunicazione]:
        opposti = sum(1 for c in avvisati if c.opposizione)
        p.append(f"Dato che i controinteressati sono stati avvisati ({len(avvisati)}) e che le opposizioni ricevute sono {opposti}, valutate in istruttoria;")
    motivo = r.esito_motivo or "Da verificare: motivazione con le norme e i fatti (D.P.R. 184/2006, art. 9; D.Lgs. 33/2013, art. 5-bis)"
    if tipo == DINIEGO:
        p += ["la richiesta è respinta.", f"Motivi: {motivo}"]
    elif tipo == PARZIALE and r.esito == N.DIFFERITA:
        p += [f"l'accesso è differito fino al {_g(r.differita_al, 'fino a quando (il differimento deve dire la durata)')}.", f"Motivi: {motivo}"]
    else:
        p.append("la richiesta è accolta." if tipo == ACCOGLIMENTO else "la richiesta è accolta in parte.")
        p.append("Documenti messi a disposizione:" if dati else "Da verificare: documenti da mettere a disposizione")
        p += [f"- {x.nome}{', con parti oscurate' if x.decisione == 'oscurato' else ''};" for x in dati]
        if any(x.decisione == "oscurato" for x in dati):
            p.append("Le parti oscurate contengono dati personali o informazioni riservate non necessari alla richiesta.")
        if tipo == PARZIALE:
            p += (["Documenti non messi a disposizione:", *(f"- {x.nome}: {x.motivo or 'Da verificare: motivo'};" for x in fuori)] if fuori else []) + [f"Motivi: {motivo}"]
        if consegnare_dal:
            p.append(f"I documenti si possono avere dal {consegnare_dal:%d/%m/%Y}.")
        if r.tipo in (N.DOCUMENTALE, N.GARA):
            p.append("Da verificare: ufficio, sede e orari per prendere visione o avere copia, entro un periodo non inferiore a quindici giorni (D.P.R. 184/2006, art. 7).")
    if tipo != ACCOGLIMENTO:
        p.append(f"Contro questa decisione: {N.RIMEDI[r.tipo]}.")
    return f"{LETTERE[tipo]} – richiesta {n}", "\n".join([*(x for i, x in enumerate(p) if x or i == 3), "", FIRMA])
