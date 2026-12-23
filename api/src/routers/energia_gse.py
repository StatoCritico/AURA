"""AURA – Energia: riepilogo delle CER (common/energia/cer.py). Le tabelle del GSE e delle CER si leggono e si scrivono
con la griglia di Patrimonio (/api/v1/patrimonio/energia_gse_*, energia_cer*)."""

from __future__ import annotations

from flask import Blueprint

from auth.gruppi import richiede_voce
from deps import db_nocobase, richiede_ente_nocobase
from common.energia import cer

bp = Blueprint("energia_gse", __name__, url_prefix="/api/v1/energia/gse")


@bp.get("/cer/riepilogo")
@richiede_voce("energia.cer", "mostra")
async def riepilogo_cer():
    """Ogni CER con ruoli dell'ente, cabine primarie, POD di oggi e link; `avvisi`: POD in più CER, POD senza cabina."""
    richiede_ente_nocobase()
    return await cer.riepilogo(db_nocobase())
