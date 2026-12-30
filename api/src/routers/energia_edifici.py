"""AURA – Energia: rotte degli edifici (23/12/2026): copertura di APE e diagnosi sulle sedi, secondo le soglie di
superficie dell'ufficio (common/energia/edifici.py), e riepilogo degli interventi di efficientamento. Le tabelle si leggono con la griglia di Patrimonio."""

from __future__ import annotations

from collections import Counter
from http import HTTPStatus

from flask import Blueprint, request

from auth.gruppi import permesso, richiede_voce
from deps import db_dati, richiede_ente_dati
from web import ErroreApi
from common import gruppi as G
from common.energia import edifici as E
from common.energia import interventi as IN
from common.patrimonio.in_costruzione import esclusioni
from common.patrimonio.tabelle import serializza

bp = Blueprint("energia_edifici", __name__, url_prefix="/api/v1/energia/edifici")


@bp.get("/copertura")
@richiede_voce("energia", "mostra")  # poi il permesso della scheda chiesta (energia.ape o energia.diagnosi)
async def copertura():
    """?tipo=ape|diagnosi: ogni edificio in uso con obbligo (si, no, da_verificare) e situazione."""
    tipo = request.args.get("tipo", "ape")
    if tipo not in ("ape", "diagnosi"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "tipo: ape o diagnosi")
    if not G.basta(await permesso(f"energia.{tipo}"), G.MOSTRA):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Serve «Mostra» sulla scheda corrispondente di Energia")
    richiede_ente_dati()
    es = await esclusioni(db_dati())
    righe = await E.copertura(db_dati(), tipo, es=es)
    return {
        "tipo": tipo, "soglia_mq": E.SOGLIA_APE_MQ if tipo == "ape" else E.SOGLIA_DIAGNOSI_MQ,
        "stati": E.ETICHETTE_STATO, "conteggi": Counter(r["stato"] for r in righe),
        "obblighi": Counter(r["obbligo"] for r in righe),
        "sedi": [{k: serializza(v) for k, v in r.items()} for r in righe], "in_costruzione": es.come_dict(),
    }  # fmt: skip


@bp.get("/interventi")
@richiede_voce("energia", "mostra", scheda=lambda _kw: "interventi")
async def interventi():
    """Risparmi degli interventi realizzati per anno e per sede; `dal` e `al` = anni di esercizio."""
    richiede_ente_dati()
    return await IN.riepilogo(db_dati(), request.args.get("dal", type=int), request.args.get("al", type=int))
