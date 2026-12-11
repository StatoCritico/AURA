"""A2 - ricerca testuale nei documenti accessibili (common/ricerca_documenti.py, progettazione/mikeoss_ricerca.md).

    GET /api/v1/documenti/cerca?testo=&ambito=&contratto_id=&fase=&documento_id=&offset=&limite=
        documenti visibili che contengono il testo (letterale, 2-500 caratteri, senza maiuscole):
        per ognuno il primo estratto con pagina e scostamento; paginazione per documento (1-20,
        `prossimo`); sempre la copertura dell'ambito
    GET /api/v1/documenti/copertura?ambito=&contratto_id=&fase=
        documenti indicizzati, in attesa, falliti, con OCR incompleto, troppo grandi, esclusi
    GET /api/v1/documenti/contratti
        contratti con documenti visibili (per scegliere dove cercare)
    GET /api/v1/documenti/<id>/testo?pagina=
        testo di una pagina (o del documento, se non ha pagine) per l'anteprima

Prima i permessi (le regole di «I miei atti»: Admin e Amministrativi tutto, RUP i suoi contratti e
i suoi atti, gli altri i propri atti), poi conteggi ed estratti. Un documento non visibile risponde
404 come uno inesistente. Permesso della voce Atti («Mostra» basta: è consultazione).
"""

from __future__ import annotations

from http import HTTPStatus

from flask import Blueprint, request

from auth.gruppi import richiede_voce
from common import gruppi as G
from common import ricerca_documenti as rd
from deps import audit, db, db_nocobase_ente, ente_id, utente
from web import ErroreApi

bp = Blueprint("ricerca_documenti", __name__, url_prefix="/api/v1/documenti")

VOCE = "atti"


async def _permessi() -> rd.Permessi:
    return await rd.permessi(db(), db_nocobase_ente(), utente(), ente_id())


def _intero(nome: str, predefinito: int | None = None) -> int | None:
    valore = request.args.get(nome)
    if valore in (None, ""):
        return predefinito
    try:
        return int(valore)
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Parametro {nome} non valido") from e


def _ambito() -> rd.Ambito:
    a = request.args
    try:
        return rd.Ambito.da_valori(a.get("ambito"), a.get("contratto_id"), a.get("fase"), a.get("documento_id"))
    except rd.RicercaNonValida as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e


@bp.get("/cerca")
@richiede_voce(VOCE, G.MOSTRA)
async def cerca():
    ambito = _ambito()
    try:
        risposta = await rd.cerca(db(), await _permessi(), request.args.get("testo", ""), ambito,
                                  offset=_intero("offset", 0), limite=_intero("limite", 10))  # fmt: skip
    except rd.RicercaNonValida as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    except rd.RicercaTroppoLunga as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e
    # registro: ambito e numero di risultati, mai il testo cercato
    audit(db(), utente(), "documenti", ambito.contratto_id or ambito.documento_id or ambito.tipo, "CERCA",
          {"ambito": ambito.out(), "risultati": len(risposta["risultati"])})  # fmt: skip
    await db().commit()
    return risposta


@bp.get("/copertura")
@richiede_voce(VOCE, G.MOSTRA)
async def copertura():
    return await rd.copertura(db(), await _permessi(), _ambito())


@bp.get("/contratti")
@richiede_voce(VOCE, G.MOSTRA)
async def contratti():
    """Contratti con documenti visibili: [{id, etichetta, documenti}], i più recenti prima."""
    from common import atti_aura as aa

    conteggi = await rd.contratti_cercabili(db(), await _permessi())
    dbn = db_nocobase_ente()
    etichette = {}
    if conteggi and dbn is not None:
        etichette = {c["id"]: c["etichetta"] for c in await aa.contratti(db(), ente_id(), dbn=dbn) or []}
    elenco = [{"id": cid, "etichetta": etichette.get(cid) or f"Contratto {cid}", "documenti": n}
              for cid, n in conteggi.items()]  # fmt: skip
    ordine = {cid: i for i, cid in enumerate(etichette)}
    return sorted(elenco, key=lambda c: (ordine.get(c["id"], len(ordine)), c["etichetta"]))


@bp.get("/<documento_id>/testo")
@richiede_voce(VOCE, G.MOSTRA)
async def testo(documento_id: str):
    try:
        vista = await rd.testo_documento(db(), await _permessi(), documento_id[:36], _intero("pagina"))
    except rd.RicercaNonValida as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    if vista is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non trovato")
    audit(db(), utente(), "documenti", vista["id"], "LEGGE_TESTO", {"pagina": vista.get("pagina")})
    await db().commit()
    return vista
