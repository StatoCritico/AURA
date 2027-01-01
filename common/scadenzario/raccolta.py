"""Raccolta delle scadenze di tutti i moduli. Un modulo che non risponde non ferma gli altri: si dice quale manca. La lettura completa si tiene
in memoria per [DURATA] secondi in ogni processo, uguale per tutti: i permessi si applicano dopo, utente per utente (vista.py)."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from importlib import import_module
from typing import Any

from common.scadenzario.base import FONTI, Scadenza
from common.scadenzario.esistenti import ESISTENTI

log = logging.getLogger("aura.scadenzario")
ENTRO = 365  # giorni avanti letti dai moduli: le viste arrivano a 180, il calendario a un anno
DURATA = 60.0
NOMI = {"garanzie": "Garanzie", "subappalti": "Subappalti", "finanziamenti": "Finanziamenti", "accesso_atti": "Accesso agli atti", "esecuzione": "Esecuzione dei lavori", "libere": "Scritte a mano",
        **{k: n for k, (n, _) in ESISTENTI.items()}}  # fmt: skip


@dataclass(frozen=True)
class Raccolta:
    righe: list[Scadenza]
    mancanti: list[dict[str, str]] = field(default_factory=list)  # {fonte, nome}: moduli che non hanno risposto
    letta_il: datetime = field(default_factory=lambda: datetime.now().replace(microsecond=0))
    secondi: float = 0.0
    tempi: dict[str, float] = field(default_factory=dict)  # secondi per fonte


def funzioni() -> dict[str, Callable[..., Any]]:
    """Fonte -> funzione. I moduli si importano alla prima lettura: uno rotto dà errore solo per sé."""

    def del_modulo(percorso: str):
        async def leggi(*a):
            return await import_module(percorso).scadenze(*a)

        return leggi

    return {**{k: f for k, (_, f) in ESISTENTI.items()}, **{k: del_modulo(p) for k, p in FONTI.items()}}


async def raccogli(sessioni, ente_id: str, *, sessioni_dati=None, entro: int = ENTRO, con_dati: bool = True) -> Raccolta:
    """[sessioni]: la fabbrica di sessioni, perché una lettura fallita si annulla senza toccare quella di chi chiama. [con_dati] falso: l'ente
    non è quello dei dati dell'ufficio (ENTE_DATI) e vede solo la trasparenza e le scadenze scritte a mano."""
    inizio = time.monotonic()
    righe: list[Scadenza] = []
    mancanti, tempi = [], {}
    async with sessioni() as s, (sessioni_dati or sessioni)() as dbd:
        for fonte, leggi in funzioni().items():
            if not con_dati and fonte != "trasparenza":
                continue
            da = time.monotonic()
            try:
                lette = [r for r in await leggi(s, dbd, ente_id, entro) if isinstance(r.data, date)]
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Scadenzario: %s non letto", fonte)
                await s.rollback()
                await dbd.rollback()
                mancanti.append({"fonte": fonte, "nome": NOMI.get(fonte, fonte)})
            else:
                righe += lette
            tempi[fonte] = round(time.monotonic() - da, 3)
    righe.sort(key=lambda r: (r.data, r.voce, r.titolo, r.oggetto))
    return Raccolta(righe, mancanti, secondi=round(time.monotonic() - inizio, 3), tempi=tempi)


_memoria: dict[tuple[str, str, date, bool], tuple[float, Raccolta]] = {}


def azzera() -> None:
    _memoria.clear()


async def leggi(sessioni, ente_id: str, *, con_dati: bool = True, aggiorna: bool = False) -> Raccolta:
    """La raccolta di al massimo [DURATA] secondi fa. Se manca un modulo si riprova alla richiesta dopo."""
    async with sessioni() as s:
        chiave = (str(s.get_bind().url), ente_id, date.today(), con_dati)
    trovata = _memoria.get(chiave)
    if trovata and not aggiorna and time.monotonic() - trovata[0] < DURATA:
        return trovata[1]
    r = await raccogli(sessioni, ente_id, con_dati=con_dati)
    for k in [k for k in _memoria if k[2] != chiave[2]]:
        del _memoria[k]
    if r.mancanti:
        _memoria.pop(chiave, None)
    else:
        _memoria[chiave] = (time.monotonic(), r)
    return r
