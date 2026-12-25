"""Regole delle tabelle della strategia antincendio (common/prevenzione_incendi/strategia.py) prima del salvataggio.

`RegolaViolata` (common/prevenzione_incendi/attivita.py) diventa un 409 con il messaggio per l'utente. Valgono per la
scheda singola, la griglia, il foglio reimportato e l'importazione della strategia (common/prevenzione_incendi/importa.py).

- padiglione della stessa sede; lotto della stessa struttura dell'intervento; struttura del SGSA della stessa sede;
- una sola struttura valida per sede + padiglione + nome (senza badare a maiuscole e spazi: due strutture possono stare
  nello stesso edificio), una sola riga del SGSA per sede + nome, una sola edizione per anno + revisione;
- edizione firmata: restano modificabili solo il file e le note, i suoi testi no. Lo stato «Firmata» si mette e si toglie
  solo con la firma e la riapertura del RTA (api/src/routers/prevenzione_documento.py);
- numeri mai negativi, percentuali fra 0 e 100, fine non prima dell'inizio nel gruppo di lavoro.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Integer, Numeric, select

from common.prevenzione_incendi import strategia as S
from common.prevenzione_incendi.attivita import RegolaViolata

FIRMATA = "Firmata"
LIBERI_FIRMATA = {"documento", "note"}
PERCENTUALI = {("pi_strutture", "percentuale"), ("pi_scadenze_legge", "percentuale")}
# tabelle con un padiglione: da dove si prende la sede
_CON_PADIGLIONE = ("pi_strutture", "pi_lotti", "pi_eventi")


def chiave_nome(v: Any) -> str:
    """Nome confrontabile: senza maiuscole e senza spazi."""
    return "".join(str(v or "").split()).casefold()


def _uguali(a: Any, b: Any) -> bool:
    return (a in (None, "") and b in (None, "")) or a == b


async def _valida(sessione, modello, id_):
    """Riga valida con questo id, o None."""
    if id_ in (None, ""):
        return None
    o = await sessione.get(modello, int(id_))
    return o if o is not None and o.valido_al is None else None


async def _altre(sessione, modello, attuale, *condizioni) -> list:
    q = select(modello).where(modello.valido_al.is_(None), *condizioni)
    if attuale is not None:
        q = q.where(modello.id != attuale.id)
    return list((await sessione.scalars(q)).all())


def _numeri(tabella: str, valori: dict[str, Any]) -> None:
    colonne = S.TABELLE[tabella].modello.__table__.columns
    for campo, v in valori.items():
        c = colonne.get(campo)
        if v is None or c is None or not isinstance(c.type, Integer | Numeric) or c.info.get("tipo") == "rif":
            continue
        if v < 0:
            raise RegolaViolata(f"{c.info['etichetta']}: non può essere negativo")
        if (tabella, campo) in PERCENTUALI and v > 100:
            raise RegolaViolata(f"{c.info['etichetta']}: da 0 a 100")


async def _padiglione(sessione, tabella: str, unito: dict[str, Any]) -> None:
    if unito.get("padiglione_id") in (None, ""):
        return
    from common.dati_ente import scrittura
    from common.dati_ente.modelli import Padiglione

    sede_id = unito.get("sede_id")
    if tabella == "pi_lotti":
        struttura = await _valida(sessione, S.Struttura, unito.get("struttura_id"))
        sede_id = struttura.sede_id if struttura is not None else None
    p = await scrittura.leggi(sessione, Padiglione, int(unito["padiglione_id"]))
    if p is None or p.sede_id != sede_id:
        raise RegolaViolata("Il padiglione è di un'altra sede")


async def _firmata(sessione, tabella: str, valori: dict[str, Any], attuale) -> None:
    if tabella == "pi_edizioni" and attuale is not None and attuale.stato == FIRMATA:
        cambiati = {k for k, v in valori.items() if not _uguali(getattr(attuale, k, None), v)}
        if cambiati <= LIBERI_FIRMATA:
            return
        raise RegolaViolata("Edizione firmata: si cambiano solo il file e le note. Per modificarla il RTA la riapre da Edizioni")
    if tabella == "pi_edizioni" and valori.get("stato") == FIRMATA:
        raise RegolaViolata("Lo stato «Firmata» si mette con «Firma», in Documento di strategia → Edizioni")
    if tabella == "pi_testi":
        edizioni = {valori.get("edizione_id"), attuale.edizione_id if attuale is not None else None} - {None, ""}
        for e in edizioni:
            edizione = await sessione.get(S.Edizione, int(e))
            if edizione is not None and edizione.stato == FIRMATA:
                raise RegolaViolata("L'edizione è firmata: i suoi testi non si modificano. La riapre il RTA")


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    """Controlla i valori di una riga nuova (`attuale` None) o modificata; RegolaViolata se non vanno."""
    colonne = [c.name for c in S.TABELLE[tabella].modello.__table__.columns]
    unito = {**({c: getattr(attuale, c) for c in colonne} if attuale is not None else {}), **valori}
    await _firmata(sessione, tabella, valori, attuale)
    _numeri(tabella, valori)
    if tabella in _CON_PADIGLIONE:
        await _padiglione(sessione, tabella, unito)

    if tabella == "pi_strutture":
        doppie = await _altre(sessione, S.Struttura, attuale, S.Struttura.sede_id == unito.get("sede_id"))
        k = (unito.get("padiglione_id") or None, chiave_nome(unito.get("denominazione")))
        if any((x.padiglione_id, chiave_nome(x.denominazione)) == k for x in doppie):
            raise RegolaViolata(f"C'è già la struttura «{unito.get('denominazione')}» in questa sede"
                                + (" e in questo padiglione" if k[0] else ""))  # fmt: skip
    elif tabella == "pi_lotti" and attuale is not None and "struttura_id" in valori:
        if await _altre(sessione, S.InterventoPI, None, S.InterventoPI.lotto_id == attuale.id,
                        S.InterventoPI.struttura_id != valori["struttura_id"]):  # fmt: skip
            raise RegolaViolata("Il lotto ha interventi di questa struttura: spostali prima di cambiare struttura")
    elif tabella == "pi_interventi" and unito.get("lotto_id") not in (None, ""):
        lotto = await _valida(sessione, S.Lotto, unito["lotto_id"])
        if lotto is None or lotto.struttura_id != unito.get("struttura_id"):
            raise RegolaViolata("Il lotto è di un'altra struttura")
    elif tabella == "pi_sgsa":
        struttura = await _valida(sessione, S.Struttura, unito.get("struttura_id"))
        if struttura is not None and struttura.sede_id != unito.get("sede_id"):
            raise RegolaViolata("La struttura è di un'altra sede")
        doppie = await _altre(sessione, S.SquadraSede, attuale, S.SquadraSede.sede_id == unito.get("sede_id"))
        if any(chiave_nome(x.denominazione) == chiave_nome(unito.get("denominazione")) for x in doppie):
            raise RegolaViolata(f"C'è già «{unito.get('denominazione')}» nel SGSA di questa sede")
    elif tabella == "pi_gruppo":
        dal, al = unito.get("dal"), unito.get("al")
        if isinstance(dal, date) and isinstance(al, date) and al < dal:
            raise RegolaViolata("Gruppo di lavoro: «Al» è prima di «Dal»")
    elif tabella == "pi_edizioni":
        doppie = await _altre(sessione, S.Edizione, attuale, S.Edizione.anno == unito.get("anno"))
        if any(chiave_nome(x.revisione) == chiave_nome(unito.get("revisione")) for x in doppie):
            raise RegolaViolata(f"C'è già l'edizione {unito.get('anno')}"
                                + (f" revisione {unito['revisione']}" if unito.get("revisione") else " senza revisione"))  # fmt: skip
    return valori


def riservato(tabella: str, valori: dict[str, Any], attuale=None) -> bool:
    """Modifica che spetta all'amministratore: chi è il RTA e con quale utente firma il documento di strategia."""
    if tabella != "pi_gruppo":
        return False
    cambia = {k for k, v in valori.items() if not _uguali(getattr(attuale, k, None), v)}
    rta = "RTA" in (valori.get("ruolo"), getattr(attuale, "ruolo", None))
    return "utente" in cambia or (rta and bool(cambia & {"ruolo", "dal", "al"}))


RISERVATO = "Il RTA e l'utente con cui firma li indica l'amministratore"


async def puo_firmare(sessione, username: str, email: str | None, oggi: date | None = None) -> bool:
    """Vero se l'utente è il RTA in carica nel gruppo di lavoro."""
    oggi = oggi or date.today()
    miei = {x.strip().casefold() for x in (username, email) if x and x.strip()}
    rta = await _altre(sessione, S.Componente, None, S.Componente.ruolo == "RTA", S.Componente.utente.is_not(None))
    return any(c.utente.strip().casefold() in miei and (c.dal is None or c.dal <= oggi) and (c.al is None or c.al >= oggi) for c in rta)


async def prima_di_eliminare(sessione, tabella: str, o) -> None:
    """Un'edizione firmata e i suoi testi non si eliminano."""
    if tabella == "pi_edizioni" and o.stato == FIRMATA:
        raise RegolaViolata("Edizione firmata: non si elimina. La riapre il RTA")
    if tabella == "pi_testi":
        await _firmata(sessione, tabella, {}, o)
