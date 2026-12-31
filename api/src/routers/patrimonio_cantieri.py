"""AURA – Promemoria della fine dei lavori dei cantieri all'apertura di AURA (30/12/2026): regole in common/patrimonio/cantieri.py.

Lo leggono tutti gli utenti (il RUP può non avere Patrimonio nel menu): la risposta è vuota per chi non ha cantieri suoi."""

from __future__ import annotations

from datetime import date
from http import HTTPStatus
from typing import Any

from deps import autenticato, db, db_dati, ente_dei_dati, ente_id, utente
from flask import Blueprint
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from web import ErroreApi, corpo

from common import atti_aura as aa
from common import gruppi as G
from common.models import Gruppo, Ruolo, User
from common.patrimonio import cantieri as C

bp = Blueprint("patrimonio_cantieri", __name__, url_prefix="/api/v1/patrimonio/cantieri")
VOCE = {C.SEDE: "patrimonio.sedi", C.PADIGLIONE: "patrimonio.padiglioni"}
TABELLA = {C.SEDE: "sedi", C.PADIGLIONE: "padiglioni"}


async def _amministrativo() -> bool:
    u = utente()
    if u.ha_ruolo(Ruolo.ADMIN):
        return True
    return bool(u.gruppo_id) and await db().scalar(select(Gruppo.codice).where(Gruppo.id == u.gruppo_id)) == "AMMINISTRATIVI"


async def _miei(oggi: date) -> list[C.Cantiere]:
    """I cantieri con la fine lavori passata che riguardano l'utente: i suoi come RUP o, per Amministrativi e Admin, quelli di cui
    non si ricava un RUP."""
    cantieri = await C.cantieri_scaduti(db_dati(), oggi) if ente_dei_dati() else []
    if not cantieri:
        return []
    attivi = [r for r in await aa.elenco_rup(db_dati()) if r["attivo"]]
    utenti = (await db().execute(select(User.email, User.username).where(User.ente_id == ente_id(), User.attivo.is_(True)))).all()
    seguiti = {r["email"].strip().lower() for u in utenti if (r := aa.rup_dell_utente(u.email, u.username, attivi))}
    await C.rup_dei_cantieri(db(), db_dati(), ente_id(), cantieri, seguiti)
    io = aa.rup_dell_utente(utente().email, utente().username, attivi)
    mia, amministrativo = io["email"].strip().lower() if io else None, await _amministrativo()
    return [c for c in cantieri if (mia in c.rup if c.rup else amministrativo)]


async def _mostrati() -> dict[tuple[str, int], C.CantiereAvviso]:
    righe = await db().scalars(select(C.CantiereAvviso).where(C.CantiereAvviso.ente_id == ente_id(), C.CantiereAvviso.utente == utente().username))
    return {(r.oggetto, r.oggetto_id): r for r in righe}


@bp.get("/scadenze")
@autenticato(modulo=None)
async def scadenze():
    """Cantieri dell'utente con la fine lavori prevista passata. Vuoto se oggi nessuno chiede l'avviso; altrimenti tutti, ciascuno con i
    giorni in cui l'avviso è stato saltato (`arretrati`)."""
    oggi = date.today()
    miei = await _miei(oggi)
    try:
        mostrati = await _mostrati() if miei else {}
    except SQLAlchemyError:  # manca la migrazione 0232: senza memoria l'avviso comparirebbe a ogni apertura
        return {"cantieri": []}
    uscita: list[dict[str, Any]] = []
    puo: dict[str, bool] = {}
    visto = {k: m.mostrato_il for c in miei if (m := mostrati.get(k := c.chiave)) is not None and m.scadenza == c.scadenza}
    if not any(C.da_mostrare(c.scadenza, oggi, visto.get(c.chiave)) for c in miei):
        return {"cantieri": []}
    for c in miei:
        if c.oggetto not in puo:
            puo[c.oggetto] = await G.permesso_utente(db(), utente(), VOCE[c.oggetto]) == G.USA
        uscita.append({"oggetto": c.oggetto, "tabella": TABELLA[c.oggetto], "id": c.id, "sede_id": c.sede_id, "etichetta": c.etichetta,
                       "fine_lavori_prevista": c.scadenza.isoformat(), "giorni": (oggi - c.scadenza).days, "modifica": puo[c.oggetto],
                       "arretrati": [d.isoformat() for d in C.arretrati(c.scadenza, oggi, visto.get(c.chiave))],
                       "motivo": f"Sei il RUP: {', '.join(c.contratti)}" if c.rup else C.SENZA_RUP})  # fmt: skip
    return {"cantieri": uscita}


class Voce(BaseModel):
    model_config = ConfigDict(extra="forbid")
    oggetto: str = Field(pattern="^(sede|padiglione)$")
    id: int


class Visti(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cantieri: list[Voce] = Field(min_length=1, max_length=500)


@bp.post("/visti")
@autenticato(modulo=None)
async def visti():
    """L'avviso è comparso: per questi cantieri non torna oggi, ma alla prossima data dovuta."""
    dati, oggi = corpo(Visti), date.today()
    miei = {c.chiave: c for c in await _miei(oggi)}
    scelti = {(v.oggetto, v.id) for v in dati.cantieri}
    if scelti - set(miei):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Cantiere non trovato fra quelli da seguire")
    mostrati = await _mostrati()
    for k in scelti:
        r = mostrati.get(k)
        if r is None:
            r = C.CantiereAvviso(ente_id=ente_id(), utente=utente().username, oggetto=k[0], oggetto_id=k[1])
            db().add(r)
        r.scadenza, r.mostrato_il = miei[k].scadenza, oggi
    await db().commit()
    return {"visti": len(scelti)}
