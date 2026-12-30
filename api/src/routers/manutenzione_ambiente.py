"""AURA – Manutenzione (23/12/2026): riepilogo per sede degli impianti di combustione. Le tabelle si
leggono e si scrivono con la griglia di Patrimonio (/api/v1/patrimonio/mt_..., regole in common/manutenzione)."""

from __future__ import annotations

from auth.gruppi import richiede_voce
from deps import db_dati, richiede_ente_dati
from flask import Blueprint

from common.manutenzione import emissioni
from common.patrimonio.in_costruzione import esclusioni

bp = Blueprint("manutenzione_ambiente", __name__, url_prefix="/api/v1/manutenzione")


@bp.get("/emissioni/riepilogo")
@richiede_voce("manutenzione.autorizzazioni", "mostra")
async def emissioni_riepilogo():
    """Impianti di combustione per sede, potenza sommata e aggregazioni da valutare."""
    richiede_ente_dati()
    es = await esclusioni(db_dati())
    return {"sedi": await emissioni.riepilogo(db_dati(), es), "in_costruzione": es.come_dict()}
