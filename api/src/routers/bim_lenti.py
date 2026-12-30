"""AURA – BIM (25/12/2026, progettazione/aura_bim_2.md): lenti: regole di colore salvate e condivise.

Una lente è di chi la salva: la vede solo lui, o tutti quelli dell'ente se è condivisa; la cambia chi l'ha salvata, la
elimina anche l'amministratore. Le lenti pronte non stanno qui: le calcola il visualizzatore (bim/src/web/dati/lenti.ts)."""

from __future__ import annotations

from http import HTTPStatus
from typing import Annotated, Any

from auth.gruppi import richiede_voce
from deps import audit, db, db_dati, ente_id, richiede_ente_dati, utente
from flask import Blueprint, request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import or_, select
from web import ErroreApi, corpo, nessun_contenuto

from common.bim import lenti as L
from common.bim.modelli import adesso
from common.bim.modelli_lenti import BimLente
from common.models import Ruolo
from common.dati_ente import scrittura
from common.dati_ente.modelli import Sede

bp = Blueprint("bim_lenti", __name__, url_prefix="/api/v1/bim")
MAX_CORPO = 1024 * 1024

bp.register_error_handler(L.LenteNonValida, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))

Titolo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Descrizione = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class LenteIn(BaseModel):
    titolo: Titolo
    descrizione: Descrizione | None = None
    dati: dict[str, Any]
    condivisa: bool = False
    sede_id: Annotated[int, Field(gt=0)] | None = None  # assente = per tutto l'ente


class LenteModifica(LenteIn):
    titolo: Titolo = "-"
    dati: dict[str, Any] = Field(default_factory=dict)


def _fuori(o: BimLente) -> dict[str, Any]:
    return {**{k: getattr(o, k) for k in ("id", "titolo", "descrizione", "dati", "condivisa", "sede_id", "creato_da")},
            "creato_il": o.creato_il.isoformat(), "aggiornato_il": o.aggiornato_il.isoformat() if o.aggiornato_il else None,
            "mia": o.creato_da == utente().username}  # fmt: skip


def _visibili():
    return select(BimLente).where(BimLente.ente_id == ente_id(), BimLente.eliminato_il.is_(None),
                                  or_(BimLente.condivisa.is_(True), BimLente.creato_da == utente().username))  # fmt: skip


async def _lente(id_: str) -> BimLente:
    o = await db().scalar(_visibili().where(BimLente.id == id_))
    if o is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Lente non trovata, o non condivisa")
    return o


async def _dati(schema) -> dict[str, Any]:
    if (request.content_length or 0) > MAX_CORPO:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Lente troppo grande")
    dati = corpo(schema).model_dump(exclude_unset=schema is LenteModifica)
    if "dati" in dati:
        dati["dati"] = L.controlla(dati["dati"])
    if dati.get("sede_id") is not None:
        richiede_ente_dati()
        if await scrittura.leggi(db_dati(), Sede, dati["sede_id"]) is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Sede inesistente")
    return dati


@bp.get("/lenti")
@richiede_voce("bim", "mostra")
async def elenco_lenti():
    """Le proprie e quelle condivise; con ?sede_id= quelle di tutto l'ente e della sede, senza sono tutte."""
    q = _visibili()
    if (sede := request.args.get("sede_id", type=int)) is not None:
        q = q.where(or_(BimLente.sede_id.is_(None), BimLente.sede_id == sede))
    return [_fuori(o) for o in (await db().scalars(q.order_by(BimLente.titolo, BimLente.id).limit(500))).all()]


@bp.get("/lenti/<id_>")
@richiede_voce("bim", "mostra")
async def leggi_lente(id_: str):
    return _fuori(await _lente(id_))


@bp.post("/lenti")
@richiede_voce("bim", "usa", scheda=lambda _kw: "visualizzatore")
async def nuova_lente():
    o = BimLente(ente_id=ente_id(), creato_da=utente().username, creato_il=adesso(), **await _dati(LenteIn))
    db().add(o)
    await db().flush()
    audit(db(), utente(), "bim_lente", o.id, "CREAZIONE", {"titolo": o.titolo, "condivisa": o.condivisa})
    await db().commit()
    return _fuori(o), HTTPStatus.CREATED


@bp.patch("/lenti/<id_>")
@richiede_voce("bim", "usa", scheda=lambda _kw: "visualizzatore")
async def modifica_lente(id_: str):
    o = await _lente(id_)
    if o.creato_da != utente().username:
        raise ErroreApi(HTTPStatus.FORBIDDEN, "La può cambiare solo chi l'ha salvata: si può salvare una copia")
    dati = await _dati(LenteModifica)
    for k, v in dati.items():
        setattr(o, k, v)
    o.modificato_da, o.aggiornato_il = utente().username, adesso()
    audit(db(), utente(), "bim_lente", o.id, "MODIFICA", {k: v for k, v in dati.items() if k != "dati"})
    await db().commit()
    return _fuori(o)


@bp.delete("/lenti/<id_>")
@richiede_voce("bim", "usa", scheda=lambda _kw: "visualizzatore")
async def elimina_lente(id_: str):
    o = await _lente(id_)
    if o.creato_da != utente().username and not utente().ha_ruolo(Ruolo.ADMIN):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "La può eliminare solo chi l'ha salvata")
    o.eliminato_il = adesso()
    audit(db(), utente(), "bim_lente", o.id, "ELIMINAZIONE", {"titolo": o.titolo})
    await db().commit()
    return nessun_contenuto()
