"""AURA – Energia: impianti di produzione sulla mappa (23/12/2026). Elenco degli impianti con la loro geometria (e di
quelli ancora da disegnare), salvataggio e cancellazione della geometria, impianto nuovo creato dal disegno. La potenza
stimata dal disegno non si salva mai da sola: solo quella che l'utente conferma (`potenza_kw`).

La tabella `energia_impianti` è di common/energia/produzione.py; formato, controlli e area in
common/energia/geometria.py; la mappa in frontend/src/web/mappa3d/aura_impianti.js. Lettura: energia.autoproduzione
«mostra»; scrittura: «usa».
"""

from __future__ import annotations

import json
import logging
from http import HTTPStatus

from auth.gruppi import permesso, richiede_voce
from deps import audit, db, db_nocobase, richiede_ente_nocobase, utente
from flask import Blueprint, request
from sqlalchemy import JSON, String, null, select, type_coerce
from sqlalchemy.exc import DBAPIError
from web import ErroreApi

from common import gruppi as G
from common.energia import geometria as GE
from common.energia import registro as EN
from common.nocobase import scrittura
from common.nocobase.db import messaggio_errore
from common.nocobase.modelli import Sede
from common.patrimonio import mappa, tabelle

log = logging.getLogger("atti_api.energia")
bp = Blueprint("energia_impianti", __name__, url_prefix="/api/v1/energia/impianti")
VOCE = "energia.autoproduzione"
TABELLA = "energia_impianti"


def _modello():
    """Il modello degli impianti (area produzione): importato qui perché l'API parta anche se manca."""
    try:
        from common.energia.produzione import Impianto
    except ImportError as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Impianti non ancora installati: manca la tabella energia_impianti") from e
    return Impianto


async def _sedi(ids: set[int]) -> dict[int, dict]:
    """Sedi con le coordinate lette come sulla mappa del Patrimonio (testo con la virgola, lat/lon scambiate)."""
    if not ids:
        return {}
    righe = await db_nocobase().execute(select(
        Sede.id, Sede.codice, Sede.denominazione, type_coerce(Sede.latitudine, String), type_coerce(Sede.longitudine, String),
    ).where(Sede.id.in_(ids)))  # fmt: skip
    uscita = {}
    for id_, codice, denominazione, la, lo in righe:
        lat, lon, _ = mappa.coordinate(la, lo)
        uscita[id_] = {"id": id_, "codice": codice, "denominazione": denominazione, "lat": lat, "lon": lon}
    return uscita


def _campo_potenza(tipo: str | None) -> str:
    """La potenza che si conferma sulla mappa: termica per il solare termico, elettrica per gli altri."""
    return "potenza_termica_kw" if tipo == "Solare termico" else "potenza_kw"


def _riga(o, sede: dict | None) -> dict:
    """`potenza_kw` è la potenza che si conferma sulla mappa (vedi _campo_potenza); `stima_kw` quella dal disegno."""
    potenza, geometria = getattr(o, _campo_potenza(o.tipo)), GE.leggi(o.geometria)
    return {"id": o.id, "codice": o.codice, "nome": o.denominazione or o.codice or f"{o.tipo or 'Impianto'} {o.id}",
            "tipo": o.tipo, "forma": GE.forma(o.tipo), "fv_tipologia": o.fv_tipologia, "stato": o.stato,
            "potenza_kw": float(potenza) if potenza is not None else None, "sede": sede,
            "geometria": geometria, "stima_kw": GE.stima_kw(geometria, o.tipo, o.fv_tipologia)}  # fmt: skip


@bp.get("/mappa")
@richiede_voce(VOCE, "mostra")
async def elenco():
    """Impianti (facoltativo ?sede_id=): con la geometria se disegnati, altrimenti `geometria` nulla."""
    richiede_ente_nocobase()
    modello, s = _modello(), db_nocobase()
    q = await scrittura.seleziona(s, modello)
    if grezzo := request.args.get("sede_id"):
        try:
            q = q.where(modello.sede_id == int(grezzo))
        except ValueError as e:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "sede_id: numero della sede") from e
    impianti = (await s.scalars(q.order_by(modello.sede_id, modello.id))).all()
    sedi = await _sedi({o.sede_id for o in impianti if o.sede_id})
    righe = [_riga(o, sedi.get(o.sede_id)) for o in impianti]
    return {"impianti": righe, "da_disegnare": sum(r["geometria"] is None for r in righe),
            "modificabile": G.basta(await permesso(VOCE), G.USA)}  # fmt: skip


async def _impianto(id_: int):
    richiede_ente_nocobase()
    modello, s = _modello(), db_nocobase()
    o = (await s.scalars((await scrittura.seleziona(s, modello)).where(modello.id == id_))).first()
    if o is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Impianto non trovato")
    return o


def _colonna(geometria: dict | None):
    if geometria is None:
        return null()  # NULL di SQL, non il «null» di JSON
    return geometria if isinstance(_modello().__table__.c.geometria.type, JSON) else json.dumps(geometria)


async def _salva(o, geometria: dict | None, azione: str, dettaglio: dict) -> None:
    o.geometria = _colonna(geometria)
    scrittura.segna_modifica(o, utente().username)
    audit(db(), utente(), TABELLA, str(o.id), azione, dettaglio)
    await _conferma()


async def _conferma() -> None:
    sessioni = dict.fromkeys((db_nocobase(), db()))
    try:
        for s in sessioni:
            await s.commit()
    except DBAPIError as e:
        for s in sessioni:
            await s.rollback()
        log.warning("Geometria dell'impianto non salvata: %s", type(e.orig).__name__)
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il database ha rifiutato la geometria dell'impianto") from e


def _corpo() -> dict:
    corpo = request.get_json(silent=True)
    return corpo if isinstance(corpo, dict) else {}


def _geometria(corpo: dict, tipo: str | None, tipologia: str | None, sede: dict | None) -> tuple[dict, list[str], str | None]:
    """Geometria controllata, avvisi e tipologia da salvare (None se non è un fotovoltaico)."""
    fv = tipo == "Fotovoltaico"
    if fv and tipologia not in GE.TIPOLOGIE:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegli dove sta il fotovoltaico: tetto, terra o pensilina")
    punto = (sede["lon"], sede["lat"]) if sede and sede["lat"] is not None else None
    try:
        geometria, avvisi = GE.valida(corpo.get("geometria"), tipo=tipo, tipologia=tipologia if fv else "tetto", sede=punto)
    except GE.GeometriaNonValida as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    return geometria, avvisi, tipologia if fv else None


def _converti(campo: str, valore):
    try:
        return tabelle.converti(TABELLA, campo, valore)
    except tabelle.ValoreNonValido as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e


async def _prepara(valori: dict, attuale=None) -> dict:
    """Le stesse regole della griglia degli impianti."""
    try:
        return await EN.prepara(db_nocobase(), TABELLA, valori, attuale)
    except EN.RegolaViolata as e:
        raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e


@bp.put("/<int:id_>/geometria")
@richiede_voce(VOCE, "usa")
async def salva_geometria(id_: int):
    """{geometria, fv_tipologia?, potenza_kw?}: controlla, calcola le aree e salva. `fv_tipologia` (tetto, terra,
    pensilina) solo per il fotovoltaico: si salva insieme al disegno. `potenza_kw` = potenza confermata dall'utente;
    se manca quella in archivio non cambia. Risponde con l'impianto e gli avvisi."""
    o, corpo = await _impianto(id_), _corpo()
    sede = (await _sedi({o.sede_id})).get(o.sede_id) if o.sede_id else None
    geometria, avvisi, tipologia = _geometria(corpo, o.tipo, corpo.get("fv_tipologia") or o.fv_tipologia, sede)
    valori = {}
    if tipologia and tipologia != o.fv_tipologia:
        valori["fv_tipologia"] = tipologia
    campo = _campo_potenza(o.tipo)
    potenza = _converti(campo, corpo.get("potenza_kw"))
    if potenza is not None and potenza != getattr(o, campo):
        valori[campo] = potenza
    dettaglio = {"tipo": geometria["tipo"], "area_m2": geometria.get("area_m2")}
    if valori:
        prima = getattr(o, campo)
        for k, v in (await _prepara(valori, o)).items():
            setattr(o, k, v)
            dettaglio[k] = float(v) if k == campo else v
        if campo in valori and prima is not None:
            dettaglio["potenza_precedente"] = float(prima)
    await _salva(o, geometria, "DISEGNATO", dettaglio)
    return {"impianto": _riga(await _impianto(id_), sede), "avvisi": avvisi}


@bp.post("/disegna")
@richiede_voce(VOCE, "usa")
async def disegna_nuovo():
    """{tipo, sede_id, denominazione, stato?, fv_tipologia?, potenza_kw?, geometria}: impianto nuovo con il suo disegno,
    in una sola transazione e con le regole della griglia. Stato predefinito: studio."""
    richiede_ente_nocobase()
    corpo, s = _corpo(), db_nocobase()
    valori = {c: _converti(c, corpo.get(c)) for c in ("tipo", "sede_id", "denominazione", "stato")}
    for c, messaggio in (("tipo", "Indica il tipo di impianto"), ("sede_id", "Scegli la sede dell'impianto"),
                         ("denominazione", "Scrivi il nome dell'impianto")):  # fmt: skip
        if not valori[c]:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, messaggio)
    if not (await s.scalars((await scrittura.seleziona(s, Sede)).where(Sede.id == valori["sede_id"]))).first():
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Sede non trovata")
    sede = (await _sedi({valori["sede_id"]})).get(valori["sede_id"])
    geometria, avvisi, tipologia = _geometria(corpo, valori["tipo"], corpo.get("fv_tipologia"), sede)
    campo = _campo_potenza(valori["tipo"])
    valori |= {"stato": valori["stato"] or "studio", "fv_tipologia": tipologia, campo: _converti(campo, corpo.get("potenza_kw"))}
    valori = await _prepara(valori)
    try:
        id_ = await scrittura.inserisci(s, _modello(), utente().username, {**valori, "geometria": _colonna(geometria)})
        await EN.dopo(s, TABELLA, await _impianto(id_))
    except DBAPIError as e:
        await s.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database ha rifiutato l'impianto: {messaggio_errore(e)}") from e
    audit(db(), utente(), TABELLA, str(id_), "CREATO_DALLA_MAPPA", {
        "tipo": valori["tipo"], "sede_id": valori["sede_id"], "area_m2": geometria.get("area_m2"),
        campo: float(valori[campo]) if valori[campo] is not None else None})  # fmt: skip
    await _conferma()
    return {"impianto": _riga(await _impianto(id_), sede), "avvisi": avvisi}, HTTPStatus.CREATED


@bp.delete("/<int:id_>/geometria")
@richiede_voce(VOCE, "usa")
async def cancella_geometria(id_: int):
    """Toglie l'impianto dalla mappa (la riga dell'impianto resta)."""
    o = await _impianto(id_)
    if GE.leggi(o.geometria) is not None:
        await _salva(o, None, "TOLTO_DALLA_MAPPA", {"geometria": GE.leggi(o.geometria)})
    sede = (await _sedi({o.sede_id})).get(o.sede_id) if o.sede_id else None
    return {"impianto": _riga(await _impianto(id_), sede), "avvisi": []}
