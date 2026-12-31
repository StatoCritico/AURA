"""Scadenze per lo scadenzario unico (common/scadenzario/base.py). Mai il nome del richiedente: lo scadenzario va anche per e-mail."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from common.accesso_atti import dati as D
from common.accesso_atti import norme as N
from common.accesso_atti import termini as T
from common.accesso_atti.modelli import SCHEDA, Controinteressato, Richiesta
from common.scadenzario.base import Scadenza


async def scadenze(sessione, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    oggi = date.today()
    richieste = list((await sessione.scalars(select(Richiesta).where(Richiesta.ente_id == ente_id, Richiesta.stato.in_(N.APERTI)))).all())
    if not richieste:
        return []
    contro: dict[int, list[Controinteressato]] = {}
    for c in (await sessione.scalars(select(Controinteressato).where(Controinteressato.richiesta_id.in_([r.id for r in richieste])))).all():
        contro.setdefault(c.richiesta_id, []).append(c)
    contratti = await D.contratti(dbd, {r.contratto_id for r in richieste if r.contratto_id})
    uscita = []
    for r in richieste:
        c = contratti.get(r.contratto_id)
        t = T.calcola(r, contro.get(r.id, []), oggi, vecchio=D.vecchio_codice(c))
        if t.scadenza and t.scadenza <= oggi + timedelta(days=entro):
            uscita.append(Scadenza(
                "accesso_atti", f"richiesta:{r.id}:termine", t.scadenza, "Risposta a una richiesta di accesso", SCHEDA, percorso=("Accesso agli atti",), id=r.id,
                oggetto=f"Richiesta {r.numero}/{r.anno}" + (f", contratto {c.codice}" if c is not None else ""), contratto_id=r.contratto_id,
                dettaglio=N.TIPI[r.tipo] + (", data stimata" if t.provvisorio else ""), peso="alto"))  # fmt: skip
    return uscita
