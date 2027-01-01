"""BIM → Verifica progetto → Qualità (31/12/2026, common/bim/qualita.py). Tutto sotto /api/v1/bim/qualita.

- `GET /?sede_id=`: ogni modello della sede con i controlli fatti, il loro andamento e le segnalazioni aperte
- `GET /possibili?sede_id=`: IDS e matrici da scegliere, e perché un controllo non si può fare
- `POST /controlla` {sede_id, modelli?, controlli, ids?, matrici?}: mette in coda quelli che mancano; con `rifai` anche quelli già fatti"""

from __future__ import annotations

from http import HTTPStatus
from typing import Literal

from deps import audit, db, ente_id, utente
from flask import Blueprint, request
from pydantic import BaseModel, Field
from routers import bim as B
from web import ErroreApi, corpo

from common.bim import qualita as Q
from common.bim.verifiche import VerificaNonValida
from common.dati_ente.modelli import Sede

bp = Blueprint("bim_qualita", __name__, url_prefix="/api/v1/bim/qualita")
bp.register_error_handler(VerificaNonValida, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))


def _sede() -> int:
    if (s := request.args.get("sede_id", type=int)) is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare la sede (sede_id)")
    return s


@bp.get("")
@B._voce("mostra", "verifica")
async def quadro():
    return {"nomi": Q.CONTROLLI, "stati": Q.STATI, **await Q.quadro(db(), ente_id(), _sede(), utente().username)}


@bp.get("/possibili")
@B._voce("mostra", "verifica")
async def possibili():
    return await Q.possibili(db(), ente_id(), _sede(), utente().username)


class ControllaIn(BaseModel):
    sede_id: B.Id
    modelli: list[str] | None = Field(None, max_length=500)  # vuoto: tutti
    controlli: list[Literal[tuple(Q.CONTROLLI)]] = Field(min_length=1, max_length=len(Q.CONTROLLI))
    ids: list[str] = Field(default_factory=list, max_length=20)
    matrici: list[str] = Field(default_factory=list, max_length=20)
    rifai: bool = False  # anche i controlli già fatti


@bp.post("/controlla")
@B._voce("usa", "verifica")
async def controlla():
    dati = corpo(ControllaIn)
    await B._leggi_dati(Sede, dati.sede_id, "Sede")
    r = await Q.metti_in_coda(db(), ente_id=ente_id(), sede_id=dati.sede_id, utente=utente().username, modelli=dati.modelli, controlli=dati.controlli,
                              ids=list(dict.fromkeys(dati.ids)), matrici=list(dict.fromkeys(dati.matrici)), rifai=dati.rifai)  # fmt: skip
    for v in r["verifiche"]:
        audit(db(), utente(), "bim_verifica", v, "CREAZIONE", {"da": "qualita"})
    await db().commit()
    return r, HTTPStatus.ACCEPTED
