"""AURA – Prev. incendi, Adeguamento: albero di ambiti, sedi, strutture e attività soggette con lo stato
(common/prevenzione_incendi/albero.py). Una lettura per tabella; nessuna IA."""

from __future__ import annotations

import os
from collections import defaultdict

from flask import Blueprint, request
from sqlalchemy import select

from auth.gruppi import richiede_voce
from deps import db_nocobase, richiede_ente_nocobase
from common.nocobase.modelli import Ambito, Padiglione, Sede
from common.nocobase.scrittura import seleziona
from common.prevenzione_incendi import adeguamento_calcoli, albero
from common.prevenzione_incendi.modelli import AttivitaPI, SedeAttivitaPI
from common.prevenzione_incendi.strategia import Lotto, ScadenzaLegge, Struttura

bp = Blueprint("prevenzione_albero", __name__, url_prefix="/api/v1/prevenzione-incendi")


def _giorni() -> int:
    """Come gli avvisi del worker (PI_SCADENZE_GIORNI)."""
    try:
        return int(os.environ.get("PI_SCADENZE_GIORNI") or albero.GIORNI)
    except ValueError:
        return albero.GIORNI


@bp.get("/adeguamento/albero")
@richiede_voce("prevenzione_incendi.adeguamento", "mostra")
async def albero_adeguamento():
    """Ambiti → sedi → strutture e attività soggette. tutte=1: anche gli edifici in uso senza attività."""
    richiede_ente_nocobase()
    s = db_nocobase()

    async def valide(modello):
        return (await s.scalars(select(modello).where(modello.valido_al.is_(None)))).all()

    sedi = (await s.scalars(await seleziona(s, Sede))).all()
    ambiti = (await s.scalars(await seleziona(s, Ambito))).all()
    padiglioni = (await s.scalars(await seleziona(s, Padiglione))).all()
    strutture, scadenze = await valide(Struttura), await valide(ScadenzaLegge)
    lotti = defaultdict(list)
    for x in await valide(Lotto):
        lotti[x.struttura_id].append(x)
    attivita = (await s.execute(
        select(SedeAttivitaPI, AttivitaPI).join(AttivitaPI, AttivitaPI.id == SedeAttivitaPI.attivita_id)
        .where(SedeAttivitaPI.valido_al.is_(None), SedeAttivitaPI.stato != "cessata"))).all()  # fmt: skip
    della_sede = defaultdict(list)
    for riga, _ in attivita:
        della_sede[riga.sede_id].append(riga)
    # colonna facoltativa: se manca nella base dei dati non si legge
    posti = {x.id: x.__dict__.get("posti_letto") for x in sedi}
    return albero.costruisci(
        ambiti=ambiti, sedi=sedi, padiglioni=padiglioni, attivita=attivita, strutture=strutture,
        valuta=lambda r: adeguamento_calcoli.situazione(
            r, lotti=lotti[r.id], attivita=della_sede[r.sede_id], scadenze_legge=scadenze, posti_letto_sede=posti.get(r.sede_id)),
        giorni=_giorni(), tutte=request.args.get("tutte") == "1")  # fmt: skip
