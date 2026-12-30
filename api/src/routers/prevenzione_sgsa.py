"""AURA – Prev. incendi (23/12/2026): riepiloghi delle schede SGSA, Programma e risorse e Riferimenti. I calcoli
stanno in common/prevenzione_incendi/sgsa.py; le righe si leggono e si scrivono con la griglia di Patrimonio.
"""

from __future__ import annotations

from datetime import date
from http import HTTPStatus

from flask import Blueprint, request

from auth.gruppi import richiede_voce
from common.patrimonio.in_costruzione import esclusioni
from common.prevenzione_incendi import sgsa
from common.prevenzione_incendi import strategia as S
from deps import db_dati, richiede_ente_dati
from web import ErroreApi

bp = Blueprint("prevenzione_sgsa", __name__, url_prefix="/api/v1/prevenzione-incendi")


async def _righe(*modelli) -> list[list]:
    richiede_ente_dati()
    return [await sgsa.valide(db_dati(), m) for m in modelli]


async def _padiglione_della_struttura(es):
    """Riga della squadra -> padiglione della sua struttura (la riga ha solo la sede e la struttura)."""
    di = {s.id: s.padiglione_id for s in await sgsa.valide(db_dati(), S.Struttura)} if es.padiglioni else {}
    return lambda r: di.get(r.struttura_id)


@bp.get("/sgsa/squadre")
@richiede_voce("prevenzione_incendi.squadra", "mostra")
async def squadre():
    """Addetti di squadra e di compartimento (ospedali, altre strutture, totale) e righe con la composizione che non torna."""
    (righe,) = await _righe(S.SquadraSede)
    es = await esclusioni(db_dati())
    righe = es.filtra(righe, padiglione_di=await _padiglione_della_struttura(es))
    return sgsa.riepilogo_squadre(righe) | {"in_costruzione": es.come_dict()}


@bp.get("/sgsa/piani")
@richiede_voce("prevenzione_incendi.squadra", "mostra")
async def piani():
    """Sedi soggette a SGSA senza piano di emergenza e piano più recente di ogni sede, con la nota delle verifiche."""
    righe, elenco = await _righe(S.SquadraSede, S.PianoEmergenza)
    es = await esclusioni(db_dati())
    righe, elenco = es.filtra(righe, padiglione_di=await _padiglione_della_struttura(es)), es.filtra(elenco)
    nomi = await sgsa.nomi_sedi(db_dati(), [r.sede_id for r in (*righe, *elenco)])
    return sgsa.controllo_piani(righe, elenco, nomi) | {"in_costruzione": es.come_dict()}


@bp.get("/sgsa/formazione")
@richiede_voce("prevenzione_incendi.squadra", "mostra")
async def formazione():
    """Edizioni e costi, previsti e svolti (anno: tutti se manca)."""
    try:
        anno = int(request.args["anno"]) if request.args.get("anno") else None
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "anno: quattro cifre") from e
    (righe,) = await _righe(S.Formazione)
    return sgsa.totali_formazione(righe, anno)


@bp.get("/programma/finanziamenti")
@richiede_voce("prevenzione_incendi.programma", "mostra")
async def finanziamenti():
    """Importo, impegnato (interventi collegati) e residuo di ogni finanziamento."""
    return sgsa.impegni(*await _righe(S.Finanziamento, S.InterventoPI))


@bp.get("/programma/spese")
@richiede_voce("prevenzione_incendi.programma", "mostra")
async def spese():
    """Spese del SGSA per anno, con quelle della formazione."""
    return {"anni": sgsa.spese_per_anno(*await _righe(S.SpesaSGSA, S.Formazione))}


@bp.get("/riferimenti/scadenze-legge")
@richiede_voce("prevenzione_incendi.riferimenti", "mostra")
async def scadenze_legge():
    """Scadenze di legge da oggi in avanti, con i giorni che mancano."""
    (righe,) = await _righe(S.ScadenzaLegge)
    return {"scadenze": sgsa.prossime_scadenze_legge(righe, date.today())}
