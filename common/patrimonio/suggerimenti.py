"""Completamento delle colonne di testo delle griglie (25/12/2026): i nomi che AURA conosce già.

Per ogni colonna l'elenco da cui proporre (utenti di AURA, persone, operatori economici, comuni, province, strutture); per
tutte, anche i valori già scritti nella stessa colonna. Sono proposte: il testo libero resta valido. Si danno solo a chi può
modificare la tabella (api/src/routers/patrimonio.py)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

UTENTI, PERSONE, OPERATORI, COMUNI, PROVINCE, STRUTTURE = "utenti", "persone", "operatori", "comuni", "province", "strutture"

# vale il nome della colonna; (tabella, colonna) quando lo stesso nome dice un'altra cosa
_COLONNE = {
    "utente": UTENTI,
    **dict.fromkeys(("referente", "responsabile", "rup", "sottoscritto_da", "redatta_da"), PERSONE),
    **dict.fromkeys(("ditta", "impresa", "laboratorio", "professionista", "fornitore", "terzo_responsabile", "controparte", "offerente",
                     "aggiudicatario", "proprietario", "costruttore", "distributore", "amministratore", "autore"), OPERATORI),
    "comune": COMUNI,
    "localita": COMUNI,
    "provincia": PROVINCE,
    **dict.fromkeys(("unita", "struttura"), STRUTTURE),
}  # fmt: skip
_PRECISE = {("pi_gruppo", "nome"): PERSONE, ("mt_referenti", "nome"): PERSONE, ("comuni", "denominazione"): None, ("comuni", "provincia"): PROVINCE}

DI_PERSONE = (UTENTI, PERSONE)  # elenchi che si aprono subito, con tutte le voci in ordine di cognome
MASSIMO = 30
MASSIMO_PERSONE = 500
LUNGHEZZA_MASSIMA = 200  # oltre questa lunghezza un valore è un testo, non un nome da riproporre


def elenco_di(tabella: str, campo: str) -> str | None:
    return _PRECISE.get((tabella, campo), _COLONNE.get(campo))


def unisci(testo: str, *gruppi: Iterable[str | None]) -> list[str]:
    """Le voci senza doppioni (maiuscole a parte), prima quelle che iniziano con [testo]; al massimo MASSIMO."""
    viste: dict[str, str] = {}
    for g in gruppi:
        for v in g:
            v = (v or "").strip()
            if v and len(v) <= LUNGHEZZA_MASSIMA:
                viste.setdefault(v.casefold(), v)
    t = testo.strip().casefold()
    return [v for k, v in sorted(viste.items(), key=lambda x: (not x[0].startswith(t), x[0]))][:MASSIMO]


_TITOLI = {"ing", "arch", "geom", "dott", "dottssa", "dr", "drssa", "avv", "per", "ind", "sig", "sigra", "prof", "rag"}


def _piano(testo: str) -> str:
    """Senza accenti, maiuscole e segni."""
    t = unicodedata.normalize("NFKD", testo).encode("ascii", "ignore").decode().casefold()
    return re.sub(r"[^a-z0-9 ]", "", t)


def cognome_prima(nome: str, email: str | None = None) -> str:
    """«Maria De Rossi» → «De Rossi Maria». Il cognome si riconosce dalla virgola, dalle maiuscole («DE ROSSI Maria») o
    dall'e-mail (maria.derossi@…); altrimenti il nome resta com'è scritto. I titoli (Ing., Dott.ssa) non si mostrano."""
    if "," in nome:
        return " ".join(nome.replace(",", " ").split())
    parole = [p for p in nome.split() if _piano(p).replace(" ", "") not in _TITOLI]
    if len(parole) < 2:
        return " ".join(parole) or nome.strip()
    alte = [p for p in parole if len(p) > 1 and p.isupper()]
    if alte and len(alte) < len(parole):
        return " ".join(alte + [p for p in parole if p not in alte])
    pezzi = (email or "").split("@")[0].split(".")
    if len(pezzi) >= 2:
        cognome = re.sub(r"\d+$", "", _piano("".join(pezzi[1:])))
        for n in range(1, len(parole)):  # il cognome sta in fondo o in testa, anche di più parole
            for c, altre in ((parole[-n:], parole[:-n]), (parole[:n], parole[n:])):
                if cognome and _piano("".join(c)) == cognome:
                    return " ".join(c + altre)
    return " ".join(parole)


def scegli_persone(testo: str, persone: Iterable[tuple[str | None, str | None, str | None]]) -> tuple[list[str], dict[str, str]]:
    """Da (valore da scrivere, nome, e-mail) le voci in ordine di cognome e, per ciascuna, il nome da mostrare. Ogni parola di
    [testo] deve iniziare una parola del nome, il nome utente o l'e-mail; prima chi ha il cognome che inizia così."""
    cercate = _piano(testo).split()
    trovate: dict[str, tuple[bool, str, str]] = {}
    for valore, nome, email in persone:
        valore = (valore or "").strip()
        if not valore or valore in trovate:
            continue
        mostra = cognome_prima(nome, email) if nome else valore
        parole = [*_piano(mostra).split(), _piano(valore), _piano(email or "")]
        if all(any(p.startswith(q) for p in parole) for q in cercate):
            trovate[valore] = (not _piano(mostra).startswith(" ".join(cercate)), _piano(mostra), mostra)
    voci = sorted(trovate, key=lambda v: (*trovate[v][:2], v))[:MASSIMO_PERSONE]
    return voci, {v: trovate[v][2] for v in voci}
