"""Segnali per il cruscotto (common/cruscotto/base.py)."""

from __future__ import annotations

from common.cruscotto.base import DOCUMENTI, GIALLO, NON_VALUTABILE, ROSSO, VERDE, Segnale
from common.garanzie import avvisi as A
from common.garanzie import modelli as M
from common.garanzie.dati import leggi
from common.procedimento import regole as R

VOCE = "contratti.garanzie"


async def segnali(sessione, dbd, ente_id: str, contratti: list[int]) -> dict[int, list[Segnale]]:
    d = await leggi(sessione, dbd, ente_id, contratti)
    out: dict[int, list[Segnale]] = {}
    for i, p in d.posizioni.items():
        garanzie = d.di(i)
        trovati = A.avvisi(p, garanzie, d.tassi, d.oggi)
        alti = [a for a in trovati if a.gravita == A.ALTA]
        medi = [a for a in trovati if a.gravita == A.MEDIA and a.codice != "da_valutare"]
        dubbi = [a for a in trovati if a.codice == "da_valutare"]
        if alti or medi:
            scelti = alti or medi
            s = Segnale(DOCUMENTI, ROSSO if alti else GIALLO, "Garanzie: " + "; ".join(dict.fromkeys(a.avviso.lower() for a in scelti[:3])), VOCE)
        elif p.codice_appalti != R.C36:
            s = Segnale(DOCUMENTI, NON_VALUTABILE, "Garanzie: regole non calcolate per il codice applicabile", VOCE)
        elif dubbi:
            s = Segnale(DOCUMENTI, NON_VALUTABILE, "Garanzie: " + "; ".join(a.avviso.lower() for a in dubbi[:2]), VOCE)
        elif any(g.tipo in M.FIDEIUSSORIE for g in garanzie):
            s = Segnale(DOCUMENTI, VERDE, "Garanzie registrate, senza avvisi", VOCE)
        else:
            s = Segnale(DOCUMENTI, NON_VALUTABILE, "Garanzie: nessuna nel registro", VOCE)
        out[i] = [s]
    return out
