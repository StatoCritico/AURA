"""Configurazione delle voci del menu per l'app (AURA, 8/12/2026): quali funzioni sono pronte.

`GET /api/v1/configurazione/voci`: per l'utente collegato lo stato delle voci che vede (permesso
Mostra o Usa; l'amministratore le vede tutte): `configurata` (false = pulsante arancio) e
`limitata`; all'amministratore anche i requisiti mancanti e le limitazioni ({cosa, dove}), per il
«?». Nessun valore di impostazioni o segreti: solo che cosa manca e dove si configura.
Il registro dei requisiti è common/configurazione_voci.py; i controlli non fanno chiamate di
rete. Il risultato resta in memoria 60 secondi per ente; `?aggiorna=1` lo rifà (l'app lo chiede
dopo essere passata da Amministrazione o Archivi, dove si configura).
"""

from __future__ import annotations

import logging
import time

from flask import Blueprint, request

from deps import autenticato, db, ente, impostazioni, utente
from common import configurazione_voci as CV
from common import gruppi as G
from common.models import Ruolo

bp = Blueprint("configurazione", __name__, url_prefix="/api/v1/configurazione")

log = logging.getLogger("aura.configurazione_voci")
DURATA_CACHE = 60.0  # secondi
_CACHE: dict[str, tuple[float, dict[str, CV.Stato]]] = {}


async def _dati_atti_mancanti() -> list[str] | None:
    from routers.modelli import _stato_ente

    try:
        s = await _stato_ente(db())
    except Exception as x:  # noqa: BLE001 - un modello non leggibile non ferma i colori del menu
        log.warning("Dati per gli atti non controllati: %r", x)
        await db().rollback()
        return None
    mancanti = [c["etichetta"] or c["nome"] for c in s["campi"] if s["valori"].get(c["nome"]) in (None, "", [], {})]
    return ([] if s["carta_intestata"] else ["Carta intestata"]) + mancanti


async def stati_ente(aggiorna: bool = False) -> dict[str, CV.Stato]:
    e = ente()
    adesso = time.monotonic()
    if not aggiorna and (in_memoria := _CACHE.get(e.id)) and adesso - in_memoria[0] < DURATA_CACHE:
        return in_memoria[1]
    contesto = await CV.leggi_contesto(db(), e, impostazioni())
    contesto.dati_atti_mancanti = await _dati_atti_mancanti()
    stati = CV.valuta(contesto)
    _CACHE[e.id] = (time.monotonic(), stati)
    return stati


@bp.get("/voci")
@autenticato(modulo=None)
async def voci():
    aggiorna = (request.args.get("aggiorna") or "").lower() in ("1", "true", "si", "sì")
    stati = await stati_ente(aggiorna)
    u = utente()
    amministratore = Ruolo.ADMIN in (u.ruoli or [])
    if amministratore:
        visibili = list(G.VOCI)
    else:
        _, permessi = await G.voci_utente(db(), u)
        visibili = [k for k in G.VOCI if permessi.get(k, G.INATTIVO) != G.INATTIVO]
    return {
        "amministratore": amministratore,
        "validita_secondi": int(DURATA_CACHE),
        "voci": {k: stati[k].json(dettagli=amministratore) for k in visibili if k in stati},
    }
