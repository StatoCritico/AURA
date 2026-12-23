"""AURA – Prev. incendi (23/12/2026): fabbisogno dell'adeguamento e importazione da Excel della strategia antincendio.

Le tabelle pi_* si leggono e scrivono con la griglia di Patrimonio (/api/v1/patrimonio/<tabella>); calcoli in
common/prevenzione_incendi/fabbisogno.py, importazione in common/prevenzione_incendi/importa.py.
"""

from __future__ import annotations

import logging
from http import HTTPStatus

from flask import Blueprint, request
from sqlalchemy.exc import DBAPIError

from auth.gruppi import permesso, richiede_voce
from deps import db_nocobase, ente, impostazioni, richiede_ente_nocobase, utente
from web import ErroreApi, allegato
from common import gruppi as G
from common.energia.importa import leggi_fogli
from common.models import Ruolo
from common.nocobase.db import messaggio_errore
from common.patrimonio import fogli as F
from common.prevenzione_incendi import fabbisogno as FB
from common.prevenzione_incendi import importa as I

log = logging.getLogger("atti_api.prevenzione_strategia")
bp = Blueprint("prevenzione_strategia", __name__, url_prefix="/api/v1/prevenzione-incendi")

MAX_ANTEPRIMA = 500


@bp.get("/fabbisogno")
@richiede_voce("prevenzione_incendi", "mostra", scheda=lambda _: "programma")
async def fabbisogno():
    """Interventi ancora da fare, sommati per scadenza di legge, struttura e ambito, divisi fra ospedali e territorio,
    accanto alle stime comunicate. Importi numerici, date ISO; `scadenza` nulla = nessuna scadenza di legge."""
    richiede_ente_nocobase()
    return FB.per_json(await FB.leggi(db_nocobase()))


@bp.get("/strategia/modello.xlsx")
@richiede_voce("prevenzione_incendi", "mostra")
async def modello():
    """Cartella vuota da compilare, con un foglio per tabella (nessun dato dell'ente)."""
    return allegato(I.modello_xlsx(), F.FORMATI["xlsx"], "strategia_antincendio_modello.xlsx")


@bp.post("/strategia/importa")
@richiede_voce("prevenzione_incendi", "mostra")  # «usa» si controlla sulla scheda di ogni foglio compilato
async def importa():
    """Carica la cartella Excel (`file`): anteprima; con `conferma=1` salva in una transazione sola le righe buone.
    Quelle scartate, con il motivo, e quelle con la sede da indicare restano nell'elenco e non fermano le altre."""
    richiede_ente_nocobase()
    f = request.files.get("file")
    if f is None or not f.filename:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegli un file .xlsx o .xls")
    try:
        fogli = leggi_fogli(f.read(impostazioni().upload_max_mb * 1024 * 1024), f.filename)
    except Exception as e:  # noqa: BLE001 - file non leggibile come foglio di calcolo
        log.info("Importazione strategia: file non leggibile (%s)", type(e).__name__)
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il file non si legge come foglio di calcolo .xlsx o .xls") from e
    try:
        letto = I.leggi(fogli)
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    if not letto.fogli:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nessuna riga da importare: i fogli devono avere i nomi del modello di AURA")
    vietati = [x.nome for x in letto.fogli if not G.basta(await permesso(x.scheda), G.USA)]
    if vietati:
        raise ErroreApi(HTTPStatus.FORBIDDEN, f"Non hai il permesso di modificare: {', '.join(vietati)}")
    conferma = request.form.get("conferma") == "1"
    s = db_nocobase()
    try:
        esito = await I.importa(s, letto, utente().username, utente().ha_ruolo(Ruolo.ADMIN),
                                 {"ente": ente().nome, "direzione": (ente().dati_json or {}).get("direzione") or None})
        await (s.commit() if conferma else s.rollback())
    except DBAPIError as e:
        await s.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                        f"Il database ha rifiutato i dati, non è stato salvato niente: {messaggio_errore(e)}") from e  # fmt: skip
    # le righe da guardare per prime, se non ci stanno tutte
    esito["righe"].sort(key=lambda r: r["esito"] in ("nuove", "aggiornate", "invariate") and not r["avvisi"])
    esito.update(totale=len(esito["righe"]), righe=esito["righe"][:MAX_ANTEPRIMA], applicata=conferma)
    return esito
