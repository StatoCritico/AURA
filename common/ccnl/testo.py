"""Parole per la ricerca nei CCNL: minuscole senza accenti, senza parole vuote, ridotte a una radice
leggera (vocali finali tolte, «-che/-chi» → «-c», «-ghe/-ghi» → «-g»: impianto/impianti,
elettrico/elettriche, edile/edili coincidono). Stessa idea della ricerca dei CPV (common/cpv/ricerca.py),
tenuta qui per non legare i due pacchetti: vedi «Unificare i motori» in common/ccnl/__init__.py."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

_RE_PAROLA = re.compile(r"[a-z0-9]+")

PAROLE_VUOTE = frozenset(
    """
    a ad al allo alla ai agli alle all anche c che chi ci come con col coi contro cui da dal dallo dalla dai
    dagli dalle dall de del dello della dei degli delle dell di e ed ecc es fra gli i il in l la le lo loro
    ma mediante n ne nel nello nella nei negli nelle nell nonche o od per piu presso pro quale quali
    quella quelle quelli quello questa queste questi questo se si sia su sul sullo sulla sui sugli sulle
    sull tra tramite un una uno via vs ovvero oppure inoltre relativo relativa relativi relative vario vari
    varie varia altro altri altre altra nr num tipo tipologia n c a s r l
    affidamento affidare affidata affidato incarico diretto diretta oggetto preventivo offerta importo
    euro iva totale prezzo prezzi sconto ribasso oneri spett spettabile ditta societa srl spa snc sas
    cod codice cig cup rup data anno anni mese mesi giorni giorno durata entro circa compreso compresi
    comprensivo inclusi incluso escluso esclusi necessario necessaria necessari necessita eseguire
    esecuzione effettuare realizzare realizzazione richiesta richiesto chiede ns vostro nostro
    attivita servizio servizi lavoro lavori fornitura forniture prestazione prestazioni
    ccnl contratto contratti collettivo collettivi nazionale nazionali dipendenti lavoratori addetti
    imprese impresa aziende settore settori personale
    ospedale ospedaliero ospedaliera presidio padiglione reparto piano sede sedi stabilimento azienda
    aziendale usl ausl asl sanitaria sanitario struttura strutture edificio edifici immobile immobili
    """.split()
)


def senza_accenti(testo: str) -> str:
    return unicodedata.normalize("NFKD", testo).encode("ascii", "ignore").decode("ascii")


@lru_cache(maxsize=20000)
def radice(parola: str) -> str:
    p = parola
    if len(p) <= 4 or p.isdigit():
        return p
    for fine, sost in (("che", "c"), ("chi", "c"), ("ghe", "g"), ("ghi", "g")):
        if p.endswith(fine):
            return p[: -len(fine)] + sost
    while len(p) > 4 and p[-1] in "aeiou":
        p = p[:-1]
    return p


_RE_SOA = re.compile(r"\b(og|os)\s*[-.]?\s*(\d{1,2})\b")


def parole(testo: str | None, *, vuote: bool = False) -> list[str]:
    """Le parole del testo (minuscole, senza accenti), senza le parole vuote se [vuote] è falso. Le
    categorie SOA si uniscono («OG 11», «OS-28» → og11, os28)."""
    uscita = _RE_PAROLA.findall(_RE_SOA.sub(r"\1\2", senza_accenti((testo or "").lower())))
    return uscita if vuote else [p for p in uscita if p not in PAROLE_VUOTE and len(p) > 1]


def radici(testo: str | None) -> list[str]:
    return [radice(p) for p in parole(testo)]


def bigrammi(rad: list[str]) -> list[str]:
    return [f"{a}_{b}" for a, b in zip(rad, rad[1:]) if a != b]
