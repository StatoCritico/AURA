"""Patrimonio (AURA, progettazione/aura_patrimonio.md): ambiti, comuni, sedi, padiglioni, unità
catastali e visure.

- CRUD generico per tabella (`/api/v1/patrimonio/<tabella>`), con paginazione, filtri
  (`f.<campo>=valore`, più valori separati da "|", `_vuoto` = nullo), ricerca (`q`),
  ordinamento, modifica a blocchi (la griglia tipo foglio di calcolo salva più celle e righe
  insieme, tutto o niente), selettori ("Vai a scheda…"), esportazione e reimportazione in
  .ods/.xlsx/.csv ("Apri in LibreOffice") con anteprima delle differenze;
- mappa: sedi con le coordinate e tessere degli sfondi (proxy: la CSP dell'app ammette solo la
  stessa origine);
- visure: scaricamento con visura-api (attuali; storiche se il servizio le offre), archivio
  dei file nella cartella del catasto e allineamento di catasto_unita con anteprima.

Permessi: voce "patrimonio" della matrice dei gruppi (`richiede_voce`, api/src/auth/gruppi.py
dell'agente amministrazione): "mostra" per leggere, "usa" per modificare. Finché quel modulo
non c'è basta essere autenticati (TODO in DOMANDE_patrimonio.md).
"""

from __future__ import annotations

import base64
import json
import logging
import re
import unicodedata
from datetime import datetime
from functools import wraps
from http import HTTPStatus
from typing import Any

import httpx
from flask import Blueprint, current_app, request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from common.patrimonio import allinea, archivio_catasto, fogli, mappa, tabelle
from common.patrimonio.modelli import MODELLI, CatastoUnita, Comune, Padiglione, Sede, Visura
from common.patrimonio.tabelle import ValoreNonValido
from common.patrimonio.visura_client import ClientVisure, ErroreVisure, NonSupportato, configurato, unita_da_risposta
from deps import autenticato, db, ente_id, impostazioni, utente
from web import ErroreApi, allegato, nessun_contenuto

try:  # matrice dei permessi per gruppo (agente amministrazione)
    from auth.gruppi import richiede_voce as _richiede_voce  # type: ignore[import-not-found]
except ImportError:  # TODO: togliere quando auth/gruppi.py è nel ramo principale
    _richiede_voce = None

log = logging.getLogger("atti_api.patrimonio")
bp = Blueprint("patrimonio", __name__, url_prefix="/api/v1/patrimonio")

TABELLE = "any(" + ",".join(MODELLI) + ")"
PER_PAGINA_MAX = 1000
MAX_ANTEPRIMA = 500  # voci elencate nelle anteprime (i conteggi sono sempre completi)
_copia_tessere = mappa.Copia()
_letture_visure: dict[str, allinea.FileLetto] = {}  # impronta → file già letto (per processo)
# PNG 1×1 trasparente: tessera di una fonte che non risponde (la mappa resta usabile)
_VUOTA = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


def _accesso(livello: str):
    base = autenticato(modulo=None)

    def decoratore(vista):
        interna = _richiede_voce("patrimonio", livello)(vista) if _richiede_voce is not None else vista
        return wraps(vista)(base(interna))

    return decoratore


lettura = _accesso("mostra")
scrittura = _accesso("usa")


def _errore_valore(e: Exception) -> ErroreApi:
    return ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e))


def _filtri() -> dict[str, str]:
    return {k[2:]: v for k, v in request.args.items() if k.startswith("f.") and v != ""}


def _query(tabella: str, con_filtri: bool = True):
    m = MODELLI[tabella]
    q = select(m).where(m.ente_id == ente_id())
    if con_filtri:
        try:
            q = tabelle.applica_filtri(q, tabella, _filtri(), request.args.get("q") or None)
        except ValoreNonValido as e:
            raise _errore_valore(e) from e
    return q


async def _oggetto(tabella: str, id_: int):
    o = await db().get(MODELLI[tabella], id_)
    if o is None or o.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Elemento non trovato")
    return o


async def _etichette(tabella: str, oggetti: list) -> dict[str, dict[str, str]]:
    """Per ogni colonna di riferimento: id → nome dell'oggetto collegato."""
    uscita: dict[str, dict[str, str]] = {}
    for c in tabelle.descrivi(tabella):
        if c["tipo"] != "rif":
            continue
        ids = {getattr(o, c["campo"]) for o in oggetti} - {None}
        if not ids:
            uscita[c["campo"]] = {}
            continue
        m = MODELLI[c["rif"]]
        collegati = (await db().scalars(select(m).where(m.ente_id == ente_id(), m.id.in_(ids)))).all()
        uscita[c["campo"]] = {str(x.id): tabelle.etichetta(c["rif"], x) for x in collegati}
    return uscita


# --------------------------------------------------------------------------- descrizione

@bp.get("/tabelle")
@lettura
async def descrizione():
    """Colonne di tutte le tabelle (per la griglia, la scheda singola e i selettori)."""
    return {t: {"colonne": tabelle.descrivi(t)} for t in MODELLI}


# --------------------------------------------------------------------------- mappa

@bp.get("/mappa/config")
@lettura
async def mappa_config():
    return {
        "fonti": [f.pubblica() for f in mappa.fonti().values()],
        # Romagna: tra Ravenna, Forlì, Cesena e Rimini
        "centro": [44.18, 12.15],
        "zoom": 9,
    }


@bp.get("/mappa/sedi")
@lettura
async def mappa_sedi():
    """Sedi con le coordinate (con i filtri della query string) per i segnaposto."""
    q = _query("sedi").where(Sede.lat.is_not(None), Sede.lon.is_not(None)).order_by(Sede.denominazione)
    sedi = (await db().scalars(q)).all()
    etichette = await _etichette("sedi", sedi)
    return {"sedi": [{
        "id": s.id, "codice": s.codice, "denominazione": s.denominazione, "lat": s.lat, "lon": s.lon,
        "tipologia": s.tipologia, "dismesso": s.dismesso, "ha_padiglioni": s.ha_padiglioni,
        "indirizzo": " ".join(x for x in (s.indirizzo, s.civico) if x) or None,
        "comune": etichette["comune_id"].get(str(s.comune_id)), "ambito": etichette["ambito_id"].get(str(s.ambito_id)),
    } for s in sedi]}  # fmt: skip


@bp.get("/mappa/tessere/<fonte>/<int:z>/<int:x>/<int:y>.png")
@lettura
async def tessera(fonte: str, z: int, x: int, y: int):
    f = mappa.fonti().get(fonte)
    if f is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Fonte sconosciuta")
    if not (0 <= x < 2**z and 0 <= y < 2**z) or z > 22:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Tessera non valida")
    intestazioni = {"Cache-Control": "private, max-age=86400"}
    if z < f.zoom_min or z > f.zoom_max:
        return current_app.response_class(_VUOTA, mimetype="image/png", headers=intestazioni)
    chiave = f"{fonte}/{z}/{x}/{y}"
    copia = _copia_tessere.get(chiave)
    if copia is None:
        try:
            async with httpx.AsyncClient(timeout=15, headers={"User-Agent": "AURA-patrimonio/1.0"}, follow_redirects=True) as c:
                r = await c.get(mappa.url_tessera(f, z, x, y))
            tipo = r.headers.get("Content-Type", "")
            if r.status_code != 200 or not tipo.startswith("image/"):
                raise ValueError(f"{r.status_code} {tipo}")
            copia = (r.content, tipo.split(";")[0])
            _copia_tessere.put(chiave, copia)
        except (httpx.HTTPError, ValueError) as e:
            log.info("Tessera %s non disponibile: %s", chiave, e)
            return current_app.response_class(_VUOTA, mimetype="image/png", headers={"Cache-Control": "no-store"})
    return current_app.response_class(copia[0], mimetype=copia[1], headers=intestazioni)


# --------------------------------------------------------------------------- visure

def _client_visure() -> ClientVisure:
    try:
        return ClientVisure()
    except ErroreVisure as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e


async def _cartella():
    return await archivio_catasto.cartella_catasto(db(), ente_id(), impostazioni().archivio_dir)


@bp.get("/visure/stato")
@lettura
async def visure_stato():
    """visura-api (configurato, raggiungibile, autenticato) e cartella del catasto."""
    stato: dict[str, Any] = {"configurato": configurato(), "raggiungibile": False}
    if configurato():
        try:
            async with ClientVisure(timeout=5) as c:
                s = await c.salute()
                stato.update(raggiungibile=True, autenticato=bool(s.get("authenticated")), coda=s.get("queue_size"),
                             storiche=c.storiche)  # fmt: skip
        except ErroreVisure as e:
            stato["errore"] = str(e)
    try:
        cartella = str(await _cartella())
    except OSError as e:
        cartella, stato["errore_cartella"] = None, f"Cartella del catasto non accessibile: {e}"
    in_coda = await db().scalar(select(func.count()).select_from(Visura).where(
        Visura.ente_id == ente_id(), Visura.stato == "in_coda"))  # fmt: skip
    return {"visura_api": stato, "cartella": cartella, "in_coda": in_coda or 0}


@bp.get("/visure/sedi")
@lettura
async def visure_sedi():
    """Sedi da visurare (filtri: f.ambito_id, f.comune_id, f.dismesso, f.tipologia), con le
    particelle e la data dell'ultima visura scaricata."""
    sedi = (await db().scalars(_query("sedi").order_by(Sede.denominazione))).all()
    etichette = await _etichette("sedi", sedi)
    ultime = dict((await db().execute(
        select(Visura.sede_id, func.max(Visura.scaricata_il)).where(Visura.ente_id == ente_id(), Visura.sede_id.is_not(None))
        .group_by(Visura.sede_id))).all())  # fmt: skip
    return {"sedi": [{
        "id": s.id, "etichetta": tabelle.etichetta("sedi", s), "dismesso": s.dismesso, "tipologia": s.tipologia,
        "comune": etichette["comune_id"].get(str(s.comune_id)), "ambito": etichette["ambito_id"].get(str(s.ambito_id)),
        "particelle": [f"{fg}/{pt}" for fg, pt in allinea.particelle_sede(tabelle.riga(s))],
        "ultima_visura": tabelle.serializza(ultime.get(s.id)),
    } for s in sedi]}  # fmt: skip


@bp.post("/visure/scarica")
@scrittura
async def visure_scarica():
    """Accoda a visura-api le visure delle sedi scelte: {"tipo": "attuale"|"storica",
    "sede_ids": [...], "catasto": "F"|"T"|null}. Una richiesta per particella (e per catasto)."""
    corpo = request.get_json(silent=True) or {}
    tipo = corpo.get("tipo", "attuale")
    if tipo not in ("attuale", "storica"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Tipo non valido: attuale o storica")
    catasto = corpo.get("catasto") or None
    if catasto not in (None, "F", "T"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Catasto non valido: F, T o entrambi")
    ids = [int(x) for x in corpo.get("sede_ids") or []]
    if not ids or len(ids) > 200:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegli da 1 a 200 sedi")
    sedi = (await db().scalars(select(Sede).where(Sede.ente_id == ente_id(), Sede.id.in_(ids)))).all()
    comuni = {c.id: c for c in (await db().scalars(select(Comune).where(Comune.ente_id == ente_id()))).all()}
    create, errori = [], []
    client = _client_visure()
    try:
        for s in sedi:
            nome = tabelle.etichetta("sedi", s)
            comune = comuni.get(s.comune_id)
            particelle = allinea.particelle_sede(tabelle.riga(s))
            if comune is None or not comune.provincia_nome:
                errori.append(f"{nome}: manca il comune o la sua provincia (pagina Comuni)")
                continue
            if not particelle:
                errori.append(f"{nome}: manca foglio e particella")
                continue
            for foglio, particella in particelle:
                try:
                    richieste = await client.richiedi(
                        provincia=comune.provincia_nome, comune=comune.nome, foglio=foglio, particella=particella,
                        sezione=s.sezione, tipo_catasto=catasto, storica=tipo == "storica",
                    )  # fmt: skip
                except NonSupportato as e:
                    raise ErroreApi(HTTPStatus.NOT_IMPLEMENTED, str(e)) from e
                except ErroreVisure as e:
                    errori.append(f"{nome} fg {foglio} part {particella}: {e}")
                    continue
                for rid in richieste:
                    cat = catasto or ("T" if "_T_" in rid else "F" if "_F_" in rid else None)
                    v = Visura(ente_id=ente_id(), sede_id=s.id, tipo=tipo, catasto=cat, provincia=comune.provincia_nome,
                               comune=comune.nome, sezione=s.sezione, foglio=foglio, particella=particella,
                               stato="in_coda", richiesta_id=rid, utente_id=utente().id,
                               extra={"codice_comune": comune.codice_catastale})  # fmt: skip
                    db().add(v)
                    create.append(v)
    finally:
        await client.chiudi()
    await db().commit()
    return {"richieste": [tabelle.riga(v) for v in create], "errori": errori}


@bp.post("/visure/aggiorna")
@scrittura
async def visure_aggiorna():
    """Chiede a visura-api l'esito delle richieste in coda e archivia i risultati completati
    nella cartella del catasto (JSON con richiesta e risposta)."""
    in_coda = (await db().scalars(select(Visura).where(
        Visura.ente_id == ente_id(), Visura.stato == "in_coda", Visura.richiesta_id.is_not(None)))).all()  # fmt: skip
    if not in_coda:
        return {"completate": 0, "errori": 0, "in_coda": 0, "visure": []}
    cartella = await _cartella()
    completate = errori = 0
    async with _client_visure() as client:
        for v in in_coda:
            try:
                esito = await client.esito(v.richiesta_id)
            except ErroreVisure as e:
                log.info("Esito della visura %s non disponibile: %s", v.richiesta_id, e)
                continue
            if esito.get("status") == "completed":
                adesso = datetime.now()
                contenuto = json.dumps({
                    "richiesta": {"provincia": v.provincia, "comune": v.comune, "codice_comune": (v.extra or {}).get("codice_comune"),
                                  "sezione": v.sezione, "foglio": v.foglio, "particella": v.particella,
                                  "catasto": v.catasto, "storica": v.tipo == "storica", "sede_id": v.sede_id},
                    "risposta": esito, "scaricata_il": adesso.isoformat(timespec="seconds"),
                }, ensure_ascii=False, indent=1).encode()  # fmt: skip
                relativo = archivio_catasto.nome_file(v.comune or "", v.foglio or "", v.particella or "", v.subalterno,
                                                      v.catasto, v.tipo, "json", adesso)  # fmt: skip
                percorso, impronta = archivio_catasto.salva(cartella, relativo, contenuto)
                v.percorso, v.impronta, v.formato = str(percorso.relative_to(cartella)), impronta, "json"
                v.stato, v.scaricata_il, v.data_visura = "scaricata", adesso, adesso.date()
                v.unita_lette = len(unita_da_risposta(esito))
                completate += 1
            elif esito.get("status") == "error":
                v.stato, v.errore = "errore", str(esito.get("error") or "errore di visura-api")[:2000]
                errori += 1
    await db().commit()
    restano = sum(1 for v in in_coda if v.stato == "in_coda")
    return {"completate": completate, "errori": errori, "in_coda": restano, "visure": [tabelle.riga(v) for v in in_coda]}


async def _anteprima_allineamento():
    cartella = await _cartella()
    files = allinea.leggi_cartella(cartella, _letture_visure)
    for f in files:
        if f.impronta and f.esito in ("letta", "non_riconosciuta", "senza_testo"):
            _letture_visure[f.impronta] = f
    scelte = allinea.unifica(files)
    esistenti = [tabelle.riga(u) for u in (await db().scalars(select(CatastoUnita).where(CatastoUnita.ente_id == ente_id()))).all()]
    righe_sedi = (await db().execute(
        select(Sede.id, Sede.foglio, Sede.particella, Sede.altre_particelle, Comune.codice_catastale)
        .outerjoin(Comune, Comune.id == Sede.comune_id).where(Sede.ente_id == ente_id()))).all()  # fmt: skip
    indice = allinea.indice_particelle([
        {"id": r[0], "foglio": r[1], "particella": r[2], "altre_particelle": r[3], "codice_comune": r[4]} for r in righe_sedi
    ])  # fmt: skip
    visure = (await db().scalars(select(Visura).where(Visura.ente_id == ente_id(), Visura.percorso.is_not(None)))).all()
    sede_per_file = {v.percorso: v.sede_id for v in visure if v.sede_id}
    anteprima = allinea.confronta(scelte, esistenti, indice, sede_per_file)
    return cartella, files, scelte, anteprima, visure


@bp.post("/visure/allinea/anteprima")
@scrittura
async def allinea_anteprima():
    """Legge le visure della cartella e mostra le differenze con le unità catastali."""
    cartella, files, _scelte, anteprima, _ = await _anteprima_allineamento()
    return {
        "cartella": str(cartella),
        "files": [f.vista() for f in files],
        "conteggi": {k: (len(v) if isinstance(v, list) else v) for k, v in anteprima.items()},
        **{k: (v[:MAX_ANTEPRIMA] if isinstance(v, list) else v) for k, v in anteprima.items()},
    }


@bp.post("/visure/allinea/conferma")
@scrittura
async def allinea_conferma():
    """Applica le voci scelte dell'anteprima: {"nuove": [chiavi] | "tutte", "modificate": ...,
    "da_sopprimere": ...}. L'anteprima si ricalcola: si applica solo ciò che è ancora valido."""
    corpo = request.get_json(silent=True) or {}
    _cartella_, files, scelte, anteprima, visure = await _anteprima_allineamento()

    def scelte_di(voce: str) -> set[str]:
        v = corpo.get(voce)
        if v == "tutte":
            return {x["chiave"] for x in anteprima[voce]}
        return set(v or [])

    # una riga di visure per ogni file letto (le scaricate ci sono già: si riconoscono dall'impronta)
    per_impronta = {v.impronta: v for v in visure if v.impronta}
    adesso = datetime.now()
    visura_di: dict[str, Visura] = {}
    for f in files:
        if not f.impronta or f.esito != "letta":
            continue
        v = per_impronta.get(f.impronta)
        if v is None:
            primo = f.unita[0] if f.unita else {}
            v = Visura(ente_id=ente_id(), tipo=f.tipo, catasto=primo.get("catasto"), comune=primo.get("comune"),
                       foglio=primo.get("foglio"), particella=primo.get("particella"), percorso=f.percorso,
                       formato=f.formato, impronta=f.impronta, data_visura=f.data_visura, utente_id=utente().id)  # fmt: skip
            db().add(v)
            per_impronta[f.impronta] = v
        v.stato, v.allineata_il, v.unita_lette = "allineata", adesso, len(f.unita)
        visura_di[f.percorso] = v
    await db().flush()

    applicate = {"nuove": 0, "modificate": 0, "da_sopprimere": 0}
    scelte_nuove = scelte_di("nuove")
    for n in anteprima["nuove"]:
        if n["chiave"] not in scelte_nuove:
            continue
        u, f = scelte[n["chiave"]]
        campi = {k: u[k] for k in ("catasto", "codice_comune", "sezione", "foglio", "particella", "subalterno",
                                   "data_visura", *allinea.CAMPI_CONFRONTO)}  # fmt: skip
        db().add(CatastoUnita(ente_id=ente_id(), sede_id=n["sede_id"], fonte=_fonte(f), visura_id=visura_di[f.percorso].id, **campi))
        applicate["nuove"] += 1
    scelte_mod = scelte_di("modificate")
    for m in anteprima["modificate"]:
        if m["chiave"] not in scelte_mod:
            continue
        u, f = scelte[m["chiave"]]
        o = await _oggetto("catasto", m["id"])
        for campo in m["differenze"]:
            setattr(o, campo, False if campo == "soppressa" else u[campo])
        o.data_visura, o.fonte, o.visura_id = u["data_visura"], _fonte(f), visura_di[f.percorso].id
        applicate["modificate"] += 1
    scelte_sop = scelte_di("da_sopprimere")
    for s in anteprima["da_sopprimere"]:
        if s["chiave"] in scelte_sop:
            (await _oggetto("catasto", s["id"])).soppressa = True
            applicate["da_sopprimere"] += 1
    await db().commit()
    return {"applicate": applicate, "visure_registrate": len(visura_di)}


def _fonte(f: allinea.FileLetto) -> str:
    return "visura_pdf" if f.formato == "pdf" else "visura_api"


# --------------------------------------------------------------------------- CRUD generico

async def _applica(tabella: str, o, campi: dict[str, Any], errori: list[dict], dove: dict[str, Any]) -> None:
    modificabili = tabelle.campi_modificabili(tabella)
    descr = {c["campo"]: c for c in tabelle.descrivi(tabella)}
    for campo, valore in campi.items():
        if campo not in modificabili:
            errori.append({**dove, "campo": campo, "messaggio": f"La colonna «{descr.get(campo, {}).get('etichetta', campo)}» non si modifica"})
            continue
        try:
            v = tabelle.converti(tabella, campo, valore)
        except ValoreNonValido as e:
            errori.append({**dove, "campo": campo, "messaggio": str(e)})
            continue
        if v is not None and descr[campo]["tipo"] == "rif":
            collegato = await db().get(MODELLI[descr[campo]["rif"]], v)
            if collegato is None or collegato.ente_id != ente_id():
                errori.append({**dove, "campo": campo, "messaggio": f"{descr[campo]['etichetta']}: elemento {v} inesistente"})
                continue
        colonna = MODELLI[tabella].__table__.columns[campo]
        if v is None and not colonna.nullable and colonna.default is not None:
            continue  # cella vuota in una colonna con valore predefinito (tipologia, dismesso...): resta quello
        if v is None and descr[campo]["obbligatoria"]:
            errori.append({**dove, "campo": campo, "messaggio": f"{descr[campo]['etichetta']}: obbligatorio"})
            continue
        setattr(o, campo, v)


def _mancanti(tabella: str, o) -> list[str]:
    return [c["etichetta"] for c in tabelle.descrivi(tabella) if c["obbligatoria"] and getattr(o, c["campo"]) in (None, "")]


async def _salva(errori: list[dict]):
    if errori:
        await db().rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, {
            "messaggio": "; ".join(e["messaggio"] for e in errori[:5]) + (" …" if len(errori) > 5 else ""),
            "errori": errori[:MAX_ANTEPRIMA],
        })  # fmt: skip
    try:
        await db().commit()
    except IntegrityError as e:
        await db().rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, "Dati in conflitto: codice già usato o elemento collegato ad altri") from e


@bp.get(f"/<{TABELLE}:tabella>")
@lettura
async def elenco(tabella: str):
    """Righe di una tabella: pagina, per_pagina (max 1000), ordina, verso, q, f.<campo>."""
    try:
        pagina = max(1, int(request.args.get("pagina", 1)))
        per_pagina = min(PER_PAGINA_MAX, max(1, int(request.args.get("per_pagina", 200))))
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "pagina e per_pagina devono essere numeri") from e
    q = _query(tabella)
    totale = await db().scalar(select(func.count()).select_from(q.subquery()))
    try:
        q = tabelle.ordina(q, tabella, request.args.get("ordina"), request.args.get("verso"))
    except ValoreNonValido as e:
        raise _errore_valore(e) from e
    oggetti = (await db().scalars(q.offset((pagina - 1) * per_pagina).limit(per_pagina))).all()
    return {
        "righe": [tabelle.riga(o) for o in oggetti], "totale": totale or 0, "pagina": pagina, "per_pagina": per_pagina,
        "etichette": await _etichette(tabella, oggetti),
    }  # fmt: skip


@bp.get(f"/<{TABELLE}:tabella>/voci")
@lettura
async def voci(tabella: str):
    """id ed etichetta per i selettori e "Vai a scheda…" (q, f.<campo>, limite ≤ 500)."""
    limite = min(500, max(1, int(request.args.get("limite", 200) or 200)))
    q = tabelle.ordina(_query(tabella), tabella, None, None).limit(limite)
    return {"voci": [{"id": o.id, "etichetta": tabelle.etichetta(tabella, o)} for o in (await db().scalars(q)).all()]}


async def _collegati(tabella: str, o) -> dict[str, list[dict[str, Any]]]:
    async def elenco_di(t: str, condizione) -> list[dict[str, Any]]:
        m = MODELLI[t]
        q = select(m).where(m.ente_id == ente_id(), condizione)
        q = tabelle.ordina(q, t, None, None).limit(MAX_ANTEPRIMA)
        return [{"id": x.id, "etichetta": tabelle.etichetta(t, x)} for x in (await db().scalars(q)).all()]

    if tabella == "ambiti":
        return {"comuni": await elenco_di("comuni", Comune.ambito_id == o.id), "sedi": await elenco_di("sedi", Sede.ambito_id == o.id)}
    if tabella == "comuni":
        return {"sedi": await elenco_di("sedi", Sede.comune_id == o.id)}
    if tabella == "sedi":
        return {
            "padiglioni": await elenco_di("padiglioni", Padiglione.sede_id == o.id),
            "catasto": await elenco_di("catasto", CatastoUnita.sede_id == o.id),
            "visure": await elenco_di("visure", Visura.sede_id == o.id),
        }
    if tabella == "padiglioni":
        return {"catasto": await elenco_di("catasto", CatastoUnita.padiglione_id == o.id)}
    return {}


@bp.get(f"/<{TABELLE}:tabella>/<int:id_>")
@lettura
async def scheda(tabella: str, id_: int):
    """Una riga, con i nomi dei riferimenti e gli elementi collegati (per la scheda singola)."""
    o = await _oggetto(tabella, id_)
    return {"riga": tabelle.riga(o), "etichetta": tabelle.etichetta(tabella, o),
            "etichette": await _etichette(tabella, [o]), "collegati": await _collegati(tabella, o)}  # fmt: skip


@bp.post(f"/<{TABELLE}:tabella>")
@scrittura
async def crea(tabella: str):
    campi = request.get_json(silent=True) or {}
    o = MODELLI[tabella](ente_id=ente_id())
    errori: list[dict] = []
    await _applica(tabella, o, {k: v for k, v in campi.items() if k != "id"}, errori, {})
    errori += [{"campo": None, "messaggio": f"{m}: obbligatorio"} for m in _mancanti(tabella, o) if not errori]
    db().add(o)
    await _salva(errori)
    await db().refresh(o)
    return tabelle.riga(o), HTTPStatus.CREATED


@bp.route(f"/<{TABELLE}:tabella>/<int:id_>", methods=["PATCH", "PUT"])  # PUT: ApiClient dell'app non ha patch
@scrittura
async def modifica(tabella: str, id_: int):
    o = await _oggetto(tabella, id_)
    errori: list[dict] = []
    await _applica(tabella, o, {k: v for k, v in (request.get_json(silent=True) or {}).items() if k != "id"}, errori, {"id": id_})
    await _salva(errori)
    await db().refresh(o)
    return tabelle.riga(o)


@bp.delete(f"/<{TABELLE}:tabella>/<int:id_>")
@scrittura
async def elimina(tabella: str, id_: int):
    await db().delete(await _oggetto(tabella, id_))
    await _salva([])
    return nessun_contenuto()


@bp.post(f"/<{TABELLE}:tabella>/blocco")
@scrittura
async def blocco(tabella: str):
    """Modifiche della griglia, tutte o nessuna: {"modifiche": [{"id", "campi": {...}}],
    "nuove": [{...}], "elimina": [id, ...]}. Con errori risponde 422 con l'elenco (riga, campo)."""
    corpo = request.get_json(silent=True) or {}
    errori: list[dict] = []
    modificate = eliminate = 0
    for m in corpo.get("modifiche") or []:
        try:
            o = await _oggetto(tabella, int(m.get("id")))
        except (ErroreApi, TypeError, ValueError):
            errori.append({"id": m.get("id"), "campo": None, "messaggio": f"Riga {m.get('id')} inesistente"})
            continue
        await _applica(tabella, o, m.get("campi") or {}, errori, {"id": o.id})
        modificate += 1
    nuove = []
    for i, campi in enumerate(corpo.get("nuove") or []):
        o = MODELLI[tabella](ente_id=ente_id())
        prima = len(errori)
        await _applica(tabella, o, {k: v for k, v in campi.items() if k != "id"}, errori, {"nuova": i})
        if len(errori) == prima:
            errori += [{"nuova": i, "campo": None, "messaggio": f"Nuova riga {i + 1}: {m} obbligatorio"} for m in _mancanti(tabella, o)]
        db().add(o)
        nuove.append(o)
    for id_ in corpo.get("elimina") or []:
        try:
            await db().delete(await _oggetto(tabella, int(id_)))
            eliminate += 1
        except (ErroreApi, TypeError, ValueError):
            errori.append({"id": id_, "campo": None, "messaggio": f"Riga {id_} inesistente"})
    await _salva(errori)
    return {"modificate": modificate, "create": [o.id for o in nuove], "eliminate": eliminate}


# --------------------------------------------------------------------------- fogli di calcolo

def _norma_titolo(t: str) -> str:
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", t)


_SUFFISSO_NOME = " (nome)"


@bp.get(f"/<{TABELLE}:tabella>/esporta")
@lettura
async def esporta(tabella: str):
    """La tabella (con i filtri) in .ods (predefinito), .xlsx o .csv: si apre in LibreOffice, si
    modifica e si reimporta. Per ogni riferimento c'è anche la colonna con il nome."""
    formato = request.args.get("formato", "ods")
    if formato not in fogli.FORMATI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Formato: ods, xlsx o csv")
    oggetti = (await db().scalars(tabelle.ordina(_query(tabella), tabella, request.args.get("ordina"), request.args.get("verso")))).all()
    etichette = await _etichette(tabella, oggetti)
    colonne = tabelle.descrivi(tabella)
    titoli: list[str] = []
    for c in colonne:
        titoli.append(c["etichetta"])
        if c["tipo"] == "rif":
            titoli.append(c["etichetta"] + _SUFFISSO_NOME)
    righe = []
    for o in oggetti:
        r = []
        for c in colonne:
            v = getattr(o, c["campo"])
            r.append(v)
            if c["tipo"] == "rif":
                r.append(etichette[c["campo"]].get(str(v)) if v is not None else None)
        righe.append(r)
    contenuto = fogli.scrivi(formato, titoli, righe, nome_foglio=tabella)
    nome = f"patrimonio_{tabella}_{datetime.now():%Y%m%d}.{formato}"
    return allegato(contenuto, fogli.FORMATI[formato], nome)


@bp.post(f"/<{TABELLE}:tabella>/importa")
@scrittura
async def importa(tabella: str):
    """Reimporta un foglio esportato (o modificato in LibreOffice/Excel): campo "file";
    "conferma" = 1 applica, altrimenti solo anteprima. Righe con ID: modifica; senza: nuove.
    Le colonne si riconoscono per etichetta o nome del campo; le altre si ignorano."""
    file = request.files.get("file")
    if file is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "File mancante nel campo 'file'")
    conferma = request.form.get("conferma") in ("1", "true", "si")
    try:
        titoli, righe = fogli.leggi(file.read(impostazioni().upload_max_mb * 1024 * 1024), file.filename or "")
    except fogli.FoglioNonValido as e:
        raise _errore_valore(e) from e
    colonne = tabelle.descrivi(tabella)
    per_titolo: dict[str, tuple[str, bool]] = {}
    for c in colonne:
        per_titolo[_norma_titolo(c["campo"])] = (c["campo"], False)
        per_titolo[_norma_titolo(c["etichetta"])] = (c["campo"], False)
        if c["tipo"] == "rif":
            per_titolo[_norma_titolo(c["etichetta"] + _SUFFISSO_NOME)] = (c["campo"], True)
            per_titolo[_norma_titolo(c["campo"] + "_nome")] = (c["campo"], True)
    modificabili = tabelle.campi_modificabili(tabella)
    indici: list[tuple[int, str, bool]] = []
    ignorate = []
    for i, t in enumerate(titoli):
        trovato = per_titolo.get(_norma_titolo(t))
        if trovato and (trovato[0] in modificabili or trovato[0] == "id"):
            indici.append((i, *trovato))
        elif t and not trovato:  # le colonne di sola lettura (date, ID NocoBase...) si saltano in silenzio
            ignorate.append(t)
    if not any(campo == "id" for _, campo, _ in indici) and not indici:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nessuna colonna riconosciuta: la prima riga deve avere i titoli")
    # nomi degli oggetti collegati → id (per le colonne "(nome)")
    nomi: dict[str, dict[str, int]] = {}
    for c in colonne:
        if c["tipo"] == "rif" and any(campo == c["campo"] and nome for _, campo, nome in indici):
            m = MODELLI[c["rif"]]
            nomi[c["campo"]] = {tabelle.etichetta(c["rif"], x).lower(): x.id
                                for x in (await db().scalars(select(m).where(m.ente_id == ente_id()))).all()}  # fmt: skip
    errori: list[dict] = []
    nuove, modificate, invariate = [], [], 0
    for n, r in enumerate(righe, start=2):
        valori: dict[str, Any] = {}
        nomi_rif: dict[str, Any] = {}
        for i, campo, nome in indici:
            (nomi_rif if nome else valori)[campo] = r[i] if i < len(r) else None
        for campo, testo in nomi_rif.items():
            if valori.get(campo) in (None, "") and testo not in (None, ""):
                trovato = nomi.get(campo, {}).get(str(testo).strip().lower())
                if trovato is None:
                    errori.append({"riga": n, "campo": campo, "messaggio": f"Riga {n}: «{testo}» non trovato"})
                valori[campo] = trovato
        id_ = valori.pop("id", None)
        if id_ not in (None, ""):
            try:
                o = await _oggetto(tabella, int(float(id_)))
            except (ErroreApi, ValueError):
                errori.append({"riga": n, "campo": "id", "messaggio": f"Riga {n}: ID {id_} inesistente"})
                continue
            prima = tabelle.riga(o)
            await _applica(tabella, o, valori, errori, {"riga": n})
            dopo = tabelle.riga(o)
            diff = {k: [prima[k], dopo[k]] for k in valori if prima.get(k) != dopo.get(k)}
            if diff:
                modificate.append({"riga": n, "id": o.id, "etichetta": tabelle.etichetta(tabella, o), "differenze": diff})
            else:
                invariate += 1
        else:
            o = MODELLI[tabella](ente_id=ente_id())
            prima = len(errori)
            await _applica(tabella, o, valori, errori, {"riga": n})
            if len(errori) == prima:
                errori += [{"riga": n, "campo": None, "messaggio": f"Riga {n}: {m} obbligatorio"} for m in _mancanti(tabella, o)]
            db().add(o)
            nuove.append({"riga": n, "campi": {k: tabelle.serializza(getattr(o, k)) for k in valori}})
    anteprima = {
        "nuove": nuove[:MAX_ANTEPRIMA], "modificate": modificate[:MAX_ANTEPRIMA], "invariate": invariate,
        "conteggi": {"nuove": len(nuove), "modificate": len(modificate), "errori": len(errori)},
        "errori": errori[:MAX_ANTEPRIMA], "colonne_ignorate": ignorate, "applicata": False,
    }  # fmt: skip
    if not conferma or errori:
        await db().rollback()
        return anteprima
    await _salva([])
    anteprima["applicata"] = True
    return anteprima
