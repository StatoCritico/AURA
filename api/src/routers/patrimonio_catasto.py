"""Patrimonio → Identifica in tre schede (Mappa, Tabelle, Controlli) e Catasto dell'ente dall'Agenzia delle Entrate
(22/12/2026, migrazione 0133; common/patrimonio/catasto_agenzia.py e catasto_ricerca.py). Stesso prefisso del router
del Patrimonio (`/api/v1/patrimonio`), voce `patrimonio.identifica` («Mostra» per vedere, «Usa» per scrivere).

- `GET /identifica/dati`: sedi e unità del catasto con comune, provincia, regione e ambito (i filtri sono nell'app);
- `GET /identifica/forme`: forme delle particelle del catasto (WFS dell'Agenzia, cercate di notte o col pulsante);
- `POST /identifica/associa` / `dissocia`: unità sulla sede vera (contorno della sede, cartella dei documenti) o di
  nuovo sulla sede di ambito NXXX;
- `GET|POST /identifica/nuova_sede`: sede nuova da una particella (codice proposto), con le sue unità associate;
- `GET /identifica/controlli`: incongruenze fra sedi e catasto, con il punto per aprire la mappa;
- `GET|POST /identifica/documento/<id>`: planimetria (fabbricati) o mappa (terreni) in PDF: dall'archivio delle visure
  o chiesta al portale con la sessione Visure aperta per conto dell'ente;
- `POST /catasto/popola`: tutte le unità dell'ultimo elenco dell'ente nella tabella catasto;
- `GET|POST /catasto/ricerca`: ricerca delle forme di un comune adesso (oltre a quella notturna del worker).
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
from datetime import date, datetime
from http import HTTPStatus
from typing import Any

import httpx
from deps import audit, db, db_nocobase, ente_id, impostazioni, richiede_ente_nocobase, risorse, utente
from flask import Blueprint, request
from routers import patrimonio as P
from routers import patrimonio_visure as PV
from sqlalchemy import select
from web import ErroreApi, allegato

from common.nocobase import scrittura
from common.nocobase.db import colonne_presenti
from common.nocobase.modelli import CATEGORIE_SEDE, POSSESSI, Ambito, Catasto, Comune, Sede
from common.patrimonio import belfiore, contorni, mappa
from common.patrimonio import cartelle_visure as CV
from common.patrimonio import catasto_agenzia as CA
from common.patrimonio import catasto_ricerca as CR
from common.patrimonio import elenco_ente as EE
from common.patrimonio.modelli import CatastoMappa, CatastoParticella, VisuraDocumento, VisuraLavoro
from common.patrimonio.visure_sister import ErroreServizio

log = logging.getLogger("atti_api.patrimonio.catasto")
bp = Blueprint("patrimonio_catasto", __name__, url_prefix="/api/v1/patrimonio")

TIPI_DOCUMENTO = {"planimetria": "planimetria", "mappa": "mappa"}  # tipo chiesto → documento delle visure
_ricerche_in_corso: dict[str, asyncio.Task] = {}


mostra = P.identifica_mostra  # voce del menu `patrimonio.identifica`
usa = P.identifica_usa


# --------------------------------------------------------------------------- aiuti

async def _installata() -> bool:
    return "associata" in await colonne_presenti(db_nocobase(), Catasto)


async def _richiede_0133() -> None:
    if not await _installata():
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Manca la migrazione 0133 (catasto dell'ente): installala prima")


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _iso(v: Any) -> str | None:
    return v.isoformat() if isinstance(v, (date, datetime)) else None


async def _contesto() -> dict[str, Any]:
    """Sedi, comuni, ambiti, righe valide del catasto e codici dei comuni (una lettura per richiesta)."""
    richiede_ente_nocobase()
    s = db_nocobase()
    col_sedi = set(await colonne_presenti(s, Sede))
    col_cat = set(await colonne_presenti(s, Catasto))
    sedi = list((await s.scalars(await scrittura.seleziona(s, Sede))).all())
    comuni = await P._comuni_per_id()
    ambiti = {a.id: a for a in (await s.scalars(await scrittura.seleziona(s, Ambito, anche_chiusi=True))).all()}
    unita = await P._unita_valide()
    tab = belfiore.tabella(impostazioni().archivio_dir)
    return {"sedi": sedi, "comuni": comuni, "ambiti": ambiti, "unita": unita, "tab": tab, "col_sedi": col_sedi,
            "col_cat": col_cat}


def _c(o, nome: str, colonne: set[str]):
    return getattr(o, nome) if nome in colonne else None


def _bel_unita(u: Catasto, ctx: dict) -> str:
    bel = (_c(u, "belfiore", ctx["col_cat"]) or "").upper()
    if bel:
        return bel
    sede = next((x for x in ctx["sedi"] if x.id == u.sede_id), None)
    c = ctx["comuni"].get(u.comune_catastale_id or (sede.comune_id if sede else None) or 0)
    return (ctx["tab"].belfiore(c.codice_istat) or "") if c is not None else ""


def _luogo_comune(c: Comune | None, ctx: dict) -> dict:
    if c is None:
        return {"comune_id": None, "comune": None, "provincia": None, "regione": None, "ambito": None, "belfiore": None}
    prov, regione = CR.provincia_e_regione(c.codice_istat)
    a = ctx["ambiti"].get(c.ambito_id)
    return {"comune_id": c.id, "comune": c.denominazione, "provincia": (c.provincia or prov or None), "regione": regione,
            "ambito": a.numero if a else None, "belfiore": ctx["tab"].belfiore(c.codice_istat)}


def _comune_da_belfiore(bel: str, ctx: dict) -> Comune | None:
    istat = ctx["tab"].istat(bel)
    return next((c for c in ctx["comuni"].values() if istat and c.codice_istat == istat), None)


def _sede_json(x: Sede, ctx: dict) -> dict:
    lat, lon, _ = mappa.coordinate(x.latitudine, x.longitudine)
    a = ctx["ambiti"].get(x.ambito_id)
    luogo = _luogo_comune(ctx["comuni"].get(x.comune_id or 0), ctx)
    return {"id": x.id, "codice": x.codice, "denominazione": x.denominazione, "tipo": mappa.tipo_sede(x.tipo),
            "categoria": x.categoria, "possesso": x.possesso, "da_reddito": _c(x, "da_reddito", ctx["col_sedi"]),
            "dismessa": bool(x.dismessa), "indirizzo": " ".join(v for v in (x.indirizzo, x.localita) if v) or None,
            "lat": lat, "lon": lon, "sede_ambito": CA.e_sede_ambito(x.codice), **luogo,
            "ambito": a.numero if a else luogo["ambito"], "ambito_nome": a.nome if a else None}  # fmt: skip


def _unita_json(u: Catasto, ctx: dict, forme: dict, documenti: dict) -> dict:
    cc = ctx["col_cat"]
    bel = _bel_unita(u, ctx)
    c = ctx["comuni"].get(u.comune_catastale_id or 0) or _comune_da_belfiore(bel, ctx)
    luogo = _luogo_comune(c, ctx)
    fg, num = contorni.normalizza_foglio(u.foglio), contorni.normalizza_numero(u.particella)
    forma = forme.get((bel, fg, num))
    tipo = _c(u, "tipo_catasto", cc) or ("F" if (u.subalterno or "").strip() else None)
    dati = _c(u, "dati_agenzia", cc) or {}
    return {"id": u.id, "sede_id": u.sede_id, "associata": _c(u, "associata", cc) is not False,
            "sede_proposta_id": _c(u, "sede_proposta_id", cc), "proposta_motivo": _c(u, "proposta_motivo", cc),
            "tipo": tipo, **luogo, "belfiore": bel or luogo["belfiore"], "comune": luogo["comune"] or dati.get("_comune"),
            "sezione": _c(u, "sezione", cc), "foglio": u.foglio, "particella": u.particella, "subalterno": u.subalterno,
            "categoria": u.categoria, "classe": _c(u, "classe", cc), "consistenza": _c(u, "consistenza", cc),
            "rendita": _num(_c(u, "rendita_euro", cc)), "superficie": _num(u.superficie_catastale_mq),
            "qualita": _c(u, "qualita", cc), "superficie_terreno": _num(_c(u, "superficie_terreno_mq", cc)),
            "reddito_dominicale": _num(_c(u, "reddito_dominicale_euro", cc)),
            "indirizzo": _c(u, "indirizzo_catastale", cc), "piano": _c(u, "piano", cc), "origine": u.origine,
            "visto_il": _iso(_c(u, "agenzia_visto_il", cc)), "rif": forma.rif if forma else _c(u, "rif_particella", cc),
            "lat": forma.lat if forma else None, "lon": forma.lon if forma else None, "forma": forma is not None,
            "documenti": documenti.get(u.id, {})}  # fmt: skip


async def _forme(ctx: dict) -> dict[tuple, CatastoParticella]:
    try:
        righe = (await db().scalars(select(CatastoParticella).where(CatastoParticella.ente_id == ente_id()))).all()
    except Exception:  # noqa: BLE001 - senza la 0133 non ci sono forme
        await db().rollback()
        return {}
    return {(p.belfiore, p.foglio, p.numero): p for p in righe}


async def _documenti(ctx: dict) -> dict[int, dict[str, str]]:
    """catasto_id → {planimetria|mappa: data} dei documenti archiviati (anche quelli di un'altra unità della stessa
    particella, per la mappa)."""
    righe = (await db().execute(select(VisuraDocumento.catasto_id, VisuraDocumento.documento, VisuraDocumento.scaricato_il)
                                .where(VisuraDocumento.ente_id == ente_id(), VisuraDocumento.esito == "ok",
                                       VisuraDocumento.documento.in_(list(TIPI_DOCUMENTO.values())),
                                       VisuraDocumento.catasto_id.is_not(None)))).all()  # fmt: skip
    per_id: dict[int, dict[str, str]] = {}
    for cid, doc, quando in righe:
        per_id.setdefault(cid, {})[doc] = _iso(quando) or ""
    per_particella: dict[tuple, str] = {}
    for u in ctx["unita"]:
        d = per_id.get(u.id, {})
        if "mappa" in d:
            per_particella[(_bel_unita(u, ctx), contorni.normalizza_foglio(u.foglio), contorni.normalizza_numero(u.particella))] = d["mappa"]
    for u in ctx["unita"]:
        k = (_bel_unita(u, ctx), contorni.normalizza_foglio(u.foglio), contorni.normalizza_numero(u.particella))
        if k in per_particella and "mappa" not in per_id.get(u.id, {}):
            per_id.setdefault(u.id, {})["mappa"] = per_particella[k]
    return per_id


# --------------------------------------------------------------------------- dati

@bp.get("/identifica/dati")
@mostra
async def identifica_dati():
    """Sedi (non raggruppamenti, più le sedi di ambito NXXX) e unità valide del catasto, con luogo e stato."""
    ctx = await _contesto()
    forme = await _forme(ctx)
    documenti = await _documenti(ctx)
    sedi = [_sede_json(x, ctx) for x in ctx["sedi"] if mappa.tipo_sede(x.tipo) != "raggruppamento" or CA.e_sede_ambito(x.codice)]
    unita = [_unita_json(u, ctx, forme, documenti) for u in ctx["unita"]]
    ricerche = {}
    try:
        ricerche = await CR.stato_ricerche(db(), ente_id())
    except Exception:  # noqa: BLE001
        await db().rollback()
    return {"sedi": sedi, "unita": unita, "installata": await _installata(), "ricerche": ricerche,
            "ambiti": [{"numero": a.numero, "nome": a.nome} for a in sorted(ctx["ambiti"].values(), key=lambda a: a.numero)],
            "possessi": list(POSSESSI),
            "attribuzione": contorni.ATTRIBUZIONE}  # fmt: skip


@bp.get("/identifica/forme")
@mostra
async def identifica_forme():
    """Forme delle particelle del catasto come FeatureCollection (proprietà: rif, belfiore, foglio, numero, ids delle
    unità, stato associata | proposta | da_associare | mista); `belfiori` (separati da virgola) per limitarle."""
    ctx = await _contesto()
    forme = await _forme(ctx)
    filtro = {b.strip().upper() for b in (request.args.get("belfiori") or "").split(",") if b.strip()}
    per_forma: dict[tuple, list[Catasto]] = {}
    for u in ctx["unita"]:
        k = (_bel_unita(u, ctx), contorni.normalizza_foglio(u.foglio), contorni.normalizza_numero(u.particella))
        if k in forme and (not filtro or k[0] in filtro):
            per_forma.setdefault(k, []).append(u)
    cc = ctx["col_cat"]
    features = []
    for k, uu in per_forma.items():
        p = forme[k]
        ass = {_c(u, "associata", cc) is not False for u in uu}
        prop = any(_c(u, "associata", cc) is False and _c(u, "sede_proposta_id", cc) for u in uu)
        stato = "mista" if len(ass) > 1 else "associata" if True in ass else "proposta" if prop else "da_associare"
        features.append({"type": "Feature", "id": p.rif, "geometry": p.geometria,
                         "properties": {"rif": p.rif, "belfiore": p.belfiore, "foglio": p.foglio, "numero": p.numero,
                                        "unita": [u.id for u in uu], "sedi": sorted({u.sede_id for u in uu if u.sede_id}),
                                        "stato": stato, "lat": p.lat, "lon": p.lon}})  # fmt: skip
    return {"type": "FeatureCollection", "features": features, "attribuzione": contorni.ATTRIBUZIONE}


# --------------------------------------------------------------------------- associazioni

async def _righe(ids: Any) -> list[Catasto]:
    try:
        ids = sorted({int(x) for x in ids or []})
    except (TypeError, ValueError) as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Unità non valide") from e
    if not ids or len(ids) > 500:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare da 1 a 500 unità")
    righe = [u for u in await P._unita_valide() if u.id in set(ids)]
    if len(righe) != len(ids):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Unità non trovate (o chiuse)")
    return righe


async def _contorno_e_documenti(sede: Sede, righe: list[Catasto], ctx: dict, chi: str) -> dict:
    """Particelle delle unità nel contorno della sede (catasto_mappa, se la forma è nota) e documenti archiviati
    copiati nella cartella della sede."""
    fatto = {"contorno": 0, "documenti": 0}
    forme = await _forme(ctx)
    sa = await P._sessione_identifica()
    if sa is not None:
        for u in righe:
            bel = _bel_unita(u, ctx)
            p = forme.get((bel, contorni.normalizza_foglio(u.foglio), contorni.normalizza_numero(u.particella)))
            if p is None:
                continue
            r = (await sa.scalars(select(CatastoMappa).where(CatastoMappa.ente_id == ente_id(), CatastoMappa.sede_id == sede.id,
                                                             CatastoMappa.rif == p.rif))).first()  # fmt: skip
            if r is None:
                r = CatastoMappa(ente_id=ente_id(), sede_id=sede.id, rif=p.rif, belfiore=bel, foglio=p.foglio, numero=p.numero)
                sa.add(r)
            if r.stato != "inclusa" or r.geometria is None:
                r.stato, r.geometria, r.geometria_il = "inclusa", p.geometria, datetime.now().replace(microsecond=0)
                r.utente_id, r.utente = utente().id, chi
                fatto["contorno"] += 1
    # documenti: copia nella cartella della sede (quelli sulla sede di ambito restano anche lì)
    docs = (await db().scalars(select(VisuraDocumento).where(
        VisuraDocumento.ente_id == ente_id(), VisuraDocumento.esito == "ok",
        VisuraDocumento.catasto_id.in_([u.id for u in righe])))).all()  # fmt: skip
    if docs:
        try:
            radice = await PV._radice()
            a = ctx["ambiti"].get(sede.ambito_id)
            cartella = await asyncio.to_thread(CV.cartella_sede, radice, a.numero if a else 0, a.nome if a else None,
                                               sede.codice, sede.denominazione)  # fmt: skip
        except (CV.CartellaVisureNonValida, OSError, ErroreApi):
            cartella = None
        for d in docs:
            if cartella is None or d.sede_id == sede.id or not d.percorso:
                continue
            try:
                origine = CV.confinato(radice, d.percorso)
                if not origine.exists():
                    continue
                a2 = await asyncio.to_thread(CV.archivia, cartella, d.documento, origine.name, origine)
                nuovo = VisuraDocumento(ente_id=ente_id(), lavoro_id=d.lavoro_id, sede_id=sede.id, catasto_id=d.catasto_id,
                                        chiave=d.chiave, documento=d.documento, formato=d.formato,
                                        percorso=CV.relativo(radice, a2.percorso), sha256=d.sha256, byte=d.byte, esito="ok",
                                        scaricato_il=d.scaricato_il)  # fmt: skip
                db().add(nuovo)
                fatto["documenti"] += 1
            except (CV.CartellaVisureNonValida, OSError) as e:
                log.warning("Documento %s non copiato nella sede %s: %s", d.id, sede.codice, e)
    return fatto


async def _associa(sede: Sede, righe: list[Catasto], ctx: dict) -> dict:
    chi = utente().username
    for u in righe:
        await scrittura.aggiorna_campi(db_nocobase(), Catasto, u.id, chi, {
            "sede_id": sede.id, "associata": True, "sede_proposta_id": None, "proposta_motivo": None})  # fmt: skip
    fatto = await _contorno_e_documenti(sede, righe, ctx, chi)
    audit(db(), utente(), "identifica", f"sede:{sede.id}", "ASSOCIA",
          {"sede": sede.codice, "unita": [u.id for u in righe], **fatto})  # fmt: skip
    await P._commit(db_nocobase(), db())
    return {"associate": len(righe), **fatto}


@bp.post("/identifica/associa")
@usa
async def identifica_associa():
    """{catasto_ids, sede_id}: le unità vanno sulla sede (associate), con le particelle nel contorno e i documenti."""
    await _richiede_0133()
    corpo = request.get_json(silent=True) or {}
    sede = await P._sede_identifica(corpo.get("sede_id"))
    if CA.e_sede_ambito(sede.codice):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegli una sede vera, non la sede di ambito")
    righe = await _righe(corpo.get("catasto_ids"))
    ctx = await _contesto()
    return await _associa(sede, righe, ctx)


async def _sede_ambito(numero: int, ctx: dict, chi: str, crea: bool = True) -> int | None:
    codice = CA.codice_ambito(numero)
    s = next((x for x in ctx["sedi"] if x.codice == codice), None)
    if s is not None:
        return s.id
    if not crea:
        return None
    a = next((x for x in ctx["ambiti"].values() if x.numero == numero), None)
    if a is None:
        return None
    nuova = await scrittura.inserisci(db_nocobase(), Sede, chi, {
        "codice": codice, "denominazione": f"Ambito {a.nome} – unità catastali da associare", "tipo": "raggruppamento",
        "categoria": "ambito", "ambito_id": a.id, "dismessa": False,
        "note": "Creata da AURA (catasto dell'ente, 22/12/2026): unità dell'Agenzia delle Entrate non ancora associate"})  # fmt: skip
    s = await scrittura.leggi(db_nocobase(), Sede, nuova)
    ctx["sedi"].append(s)
    return nuova


@bp.post("/identifica/dissocia")
@usa
async def identifica_dissocia():
    """{catasto_ids}: le unità tornano sulla sede di ambito del loro comune (da associare)."""
    await _richiede_0133()
    righe = await _righe((request.get_json(silent=True) or {}).get("catasto_ids"))
    ctx = await _contesto()
    chi = utente().username
    fatte = 0
    for u in righe:
        c = ctx["comuni"].get(u.comune_catastale_id or 0) or _comune_da_belfiore(_bel_unita(u, ctx), ctx)
        a = ctx["ambiti"].get(c.ambito_id) if c else None
        sid = await _sede_ambito(a.numero, ctx, chi) if a else None
        await scrittura.aggiorna_campi(db_nocobase(), Catasto, u.id, chi, {"sede_id": sid, "associata": False})
        fatte += 1
    audit(db(), utente(), "identifica", "catasto", "DISSOCIA", {"unita": [u.id for u in righe]})
    await P._commit(db_nocobase(), db())
    return {"dissociate": fatte}


# --------------------------------------------------------------------------- nuova sede da una particella

def _proposta_sede(righe: list[Catasto], ctx: dict, forme: dict) -> dict:
    u = righe[0]
    cc = ctx["col_cat"]
    bel = _bel_unita(u, ctx)
    c = ctx["comuni"].get(u.comune_catastale_id or 0) or _comune_da_belfiore(bel, ctx)
    a = ctx["ambiti"].get(c.ambito_id) if c else None
    tipo = _c(u, "tipo_catasto", cc) or ("F" if u.subalterno else "T")
    indirizzo = _c(u, "indirizzo_catastale", cc)
    p = forme.get((bel, contorni.normalizza_foglio(u.foglio), contorni.normalizza_numero(u.particella)))
    presi = {x.codice for x in ctx["sedi"] if x.codice}
    return {"codice": CA.codice_libero(a.numero, c.denominazione if c else None, presi) if a else None,
            "denominazione": CA.nome_da_indirizzo(indirizzo, c.denominazione if c else None, tipo),
            "tipo": "terreno" if tipo == "T" else "edificio", "categoria": "terreno" if tipo == "T" else None,
            "possesso": "proprieta", "comune_id": c.id if c else None, "comune": c.denominazione if c else None,
            "ambito": a.numero if a else None, "indirizzo": indirizzo, "lat": p.lat if p else None,
            "lon": p.lon if p else None, "catasto_ids": [x.id for x in righe]}  # fmt: skip


@bp.get("/identifica/nuova_sede")
@mostra
async def identifica_nuova_sede_proposta():
    """Valori proposti per una sede nuova dalle unità `catasto_ids` (stessa particella)."""
    righe = await _righe((request.args.get("catasto_ids") or "").split(","))
    ctx = await _contesto()
    return _proposta_sede(righe, ctx, await _forme(ctx))


@bp.post("/identifica/nuova_sede")
@usa
async def identifica_nuova_sede():
    """{catasto_ids, codice, denominazione, tipo, categoria, possesso, comune_id, indirizzo, lat, lon}: crea la sede e le
    associa le unità."""
    await _richiede_0133()
    corpo = request.get_json(silent=True) or {}
    righe = await _righe(corpo.get("catasto_ids"))
    ctx = await _contesto()
    codice = str(corpo.get("codice") or "").strip().upper()
    if not CA.re.fullmatch(r"[1-6][A-Z0-9]{3}", codice) or CA.e_sede_ambito(codice):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Codice non valido: NXXX (ambito 1-6 e tre lettere o cifre)")
    if any(x.codice == codice for x in ctx["sedi"]):
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il codice {codice} è già di un'altra sede")
    a = next((x for x in ctx["ambiti"].values() if x.numero == int(codice[0])), None)
    if a is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Non c'è l'ambito {codice[0]}")
    denominazione = str(corpo.get("denominazione") or "").strip()[:200]
    if not denominazione:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scrivi la denominazione")
    tipo = corpo.get("tipo") if corpo.get("tipo") in ("edificio", "terreno") else "edificio"
    campi: dict[str, Any] = {"codice": codice, "denominazione": denominazione, "tipo": tipo, "ambito_id": a.id,
                             "dismessa": False, "indirizzo": (str(corpo.get("indirizzo") or "").strip()[:200] or None),
                             "note": "Creata da una particella del catasto (Patrimonio → Identifica)"}  # fmt: skip
    if corpo.get("categoria") in CATEGORIE_SEDE and corpo.get("categoria") != "ambito":
        campi["categoria"] = corpo["categoria"]
    if corpo.get("possesso") in POSSESSI:
        campi["possesso"] = corpo["possesso"]
    try:
        cid = int(corpo["comune_id"]) if corpo.get("comune_id") is not None else None
    except (TypeError, ValueError):
        cid = None
    if cid is not None and cid in ctx["comuni"]:
        campi["comune_id"] = cid
    lat, lon = _num(corpo.get("lat")), _num(corpo.get("lon"))
    if lat is not None and lon is not None and 35 <= lat <= 48 and 6 <= lon <= 19:
        campi["latitudine"], campi["longitudine"] = round(lat, 6), round(lon, 6)
    chi = utente().username
    nuova = await scrittura.inserisci(db_nocobase(), Sede, chi, campi)
    sede = await scrittura.leggi(db_nocobase(), Sede, nuova)
    ctx["sedi"].append(sede)
    audit(db(), utente(), "identifica", f"sede:{nuova}", "NUOVA_SEDE", {"codice": codice, "unita": [u.id for u in righe]})
    esito = await _associa(sede, righe, ctx)
    return {"sede": _sede_json(sede, ctx), **esito}, HTTPStatus.CREATED


# --------------------------------------------------------------------------- controlli

@bp.get("/identifica/controlli")
@mostra
async def identifica_controlli():
    """Incongruenze fra sedi e catasto (ognuna con tipo, testo, sede, unità e punto per la mappa)."""
    ctx = await _contesto()
    forme = await _forme(ctx)
    cc = ctx["col_cat"]
    sedi = {x.id: x for x in ctx["sedi"]}
    per_sede: dict[int, list[Catasto]] = {}
    for u in ctx["unita"]:
        per_sede.setdefault(u.sede_id or 0, []).append(u)
    controlli: list[dict] = []
    ultimo_elenco = max((_c(u, "agenzia_visto_il", cc) for u in ctx["unita"] if _c(u, "agenzia_visto_il", cc)), default=None)

    def punto_unita(u: Catasto) -> tuple[float | None, float | None]:
        p = forme.get((_bel_unita(u, ctx), contorni.normalizza_foglio(u.foglio), contorni.normalizza_numero(u.particella)))
        return (p.lat, p.lon) if p else (None, None)

    def ident(u: Catasto) -> str:
        return (f"{_bel_unita(u, ctx) or '?'} fg {u.foglio} part {u.particella}" + (f" sub {u.subalterno}" if u.subalterno else ""))

    def aggiungi(tipo: str, gravita: str, testo: str, sede: Sede | None = None, unita: list[Catasto] | None = None,
                 lat: float | None = None, lon: float | None = None) -> None:  # fmt: skip
        if lat is None and sede is not None:
            lat, lon, _ = mappa.coordinate(sede.latitudine, sede.longitudine)
        if lat is None and unita:
            lat, lon = punto_unita(unita[0])
        luogo = _luogo_comune(ctx["comuni"].get(sede.comune_id or 0) if sede else
                              (ctx["comuni"].get(unita[0].comune_catastale_id or 0) or _comune_da_belfiore(_bel_unita(unita[0], ctx), ctx)
                               if unita else None), ctx)  # fmt: skip
        controlli.append({"tipo": tipo, "gravita": gravita, "testo": testo, "sede_id": sede.id if sede else None,
                          "catasto_ids": [u.id for u in unita or []], "lat": lat, "lon": lon, **luogo,
                          "tipo_sede": mappa.tipo_sede(sede.tipo) if sede else None,
                          "possesso": sede.possesso if sede else None,
                          "da_reddito": _c(sede, "da_reddito", ctx["col_sedi"]) if sede else None,
                          "tipo_catasto": (_c(unita[0], "tipo_catasto", cc) if unita else None)})  # fmt: skip

    mappate: dict[int, set[str]] = {}
    sa = await P._sessione_identifica()
    if sa is not None:
        for r in (await sa.scalars(select(CatastoMappa).where(CatastoMappa.ente_id == ente_id(),
                                                              CatastoMappa.stato == "inclusa"))).all():  # fmt: skip
            mappate.setdefault(r.sede_id, set()).add(f"{r.belfiore}|{r.foglio}|{contorni.normalizza_numero(r.numero)}")
    for s in ctx["sedi"]:
        if CA.e_sede_ambito(s.codice) or mappa.tipo_sede(s.tipo) == "raggruppamento" or s.dismessa:
            continue
        righe = [u for u in per_sede.get(s.id, []) if _c(u, "associata", cc) is not False]
        lat, lon, _ = mappa.coordinate(s.latitudine, s.longitudine)
        if lat is None:
            aggiungi("sede_senza_punto", "media", f"{s.codice} {s.denominazione}: la sede non ha un punto sulla mappa", s)
        if not righe:
            aggiungi("sede_senza_catasto", "alta", f"{s.codice} {s.denominazione}: nessuna unità catastale associata", s)
        chiavi = {f"{_bel_unita(u, ctx)}|{contorni.normalizza_foglio(u.foglio)}|{contorni.normalizza_numero(u.particella)}"
                  for u in righe}  # fmt: skip
        for k in sorted(mappate.get(s.id, set()) - chiavi):
            b, f, n = k.split("|")
            aggiungi("area_senza_catasto", "alta", f"{s.codice} {s.denominazione}: la particella {b} fg {f} part {n} è nel "
                     "contorno della sede ma non nel suo catasto", s)  # fmt: skip
        for u in righe:
            pl, po = punto_unita(u)
            if lat is not None and pl is not None and CR.distanza_m(lat, lon, pl, po) > 1500:
                aggiungi("unita_lontana", "media", f"{s.codice}: {ident(u)} è a {CR.distanza_m(lat, lon, pl, po) / 1000:.1f} km "
                         "dal punto della sede", s, [u], pl, po)  # fmt: skip
            if ultimo_elenco and _c(u, "agenzia_visto_il", cc) and _c(u, "agenzia_visto_il", cc) < ultimo_elenco:
                aggiungi("non_piu_intestata", "alta", f"{s.codice}: {ident(u)} non è più nell'elenco dell'Agenzia "
                         f"(ultima volta il {_c(u, 'agenzia_visto_il', cc):%d/%m/%Y})", s, [u])  # fmt: skip
            elif ultimo_elenco and not _c(u, "agenzia_visto_il", cc):
                aggiungi("non_in_agenzia", "media", f"{s.codice}: {ident(u)} è nel catasto di AURA ma non nell'elenco "
                         "dell'Agenzia (altro intestatario, soppressa o identificativo cambiato)", s, [u])  # fmt: skip
    for u in ctx["unita"]:
        if _c(u, "associata", cc) is not False:
            continue
        s = sedi.get(u.sede_id or 0)
        prop = sedi.get(_c(u, "sede_proposta_id", cc) or 0)
        if u.sede_id is None:
            aggiungi("fuori_ente", "media", f"{ident(u)}: comune fuori dall'area dell'ente (senza sede)", None, [u])
        elif prop is not None:
            aggiungi("proposta", "bassa", f"{ident(u)}: da associare, proposta {prop.codice} {prop.denominazione} "
                     f"({_c(u, 'proposta_motivo', cc) or ''})", None, [u])  # fmt: skip
        else:
            aggiungi("da_associare", "media", f"{ident(u)}: da associare (ora su {s.codice if s else 'nessuna sede'})", None, [u])
    ordine = {"alta": 0, "media": 1, "bassa": 2}
    controlli.sort(key=lambda x: (ordine.get(x["gravita"], 3), x["tipo"], x["testo"]))
    conteggi: dict[str, int] = {}
    for x in controlli:
        conteggi[x["tipo"]] = conteggi.get(x["tipo"], 0) + 1
    return {"controlli": controlli, "conteggi": conteggi,
            "ultimo_elenco": ultimo_elenco.isoformat() if ultimo_elenco else None}  # fmt: skip


# --------------------------------------------------------------------------- planimetrie e mappe

async def _riga(id_: int) -> Catasto:
    u = await scrittura.leggi(db_nocobase(), Catasto, id_, anche_chiusi=False)
    if u is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Unità non trovata")
    return u


def _tipo_documento() -> str:
    tipo = request.args.get("tipo") or (request.get_json(silent=True) or {}).get("tipo") or ""
    if tipo not in TIPI_DOCUMENTO:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Tipo di documento: planimetria o mappa")
    return TIPI_DOCUMENTO[tipo]


async def _documento_archiviato(u: Catasto, documento: str, ctx: dict) -> VisuraDocumento | None:
    ids = [u.id]
    if documento == "mappa":  # la mappa è della particella: va bene quella di un'altra unità
        k = (_bel_unita(u, ctx), contorni.normalizza_foglio(u.foglio), contorni.normalizza_numero(u.particella))
        ids += [x.id for x in ctx["unita"] if x.id != u.id and
                (_bel_unita(x, ctx), contorni.normalizza_foglio(x.foglio), contorni.normalizza_numero(x.particella)) == k]  # fmt: skip
    return (await db().scalars(select(VisuraDocumento).where(
        VisuraDocumento.ente_id == ente_id(), VisuraDocumento.esito == "ok", VisuraDocumento.documento == documento,
        VisuraDocumento.catasto_id.in_(ids)).order_by(VisuraDocumento.scaricato_il.desc()).limit(1))).first()  # fmt: skip


@bp.get("/identifica/documento/<int:id_>")
@mostra
async def identifica_documento(id_: int):
    """Il PDF della planimetria (o della mappa) archiviato per l'unità; 404 con `richiedibile` se non c'è."""
    documento = _tipo_documento()
    ctx = await _contesto()
    u = await _riga(id_)
    d = await _documento_archiviato(u, documento, ctx)
    if d is None or not d.percorso:
        raise ErroreApi(HTTPStatus.NOT_FOUND, {"messaggio": f"Nessuna {'planimetria' if documento == 'planimetria' else 'mappa'} "
                                                            "in archivio per questa unità", "richiedibile": True})  # fmt: skip
    radice = await PV._radice()
    try:
        p = CV.confinato(radice, d.percorso)
        contenuto = await asyncio.to_thread(p.read_bytes)
    except (CV.CartellaVisureNonValida, OSError):
        raise ErroreApi(HTTPStatus.NOT_FOUND, {"messaggio": "Il file non si legge più nella cartella delle visure",
                                               "richiedibile": True}) from None  # fmt: skip
    return allegato(contenuto, "application/pdf" if p.suffix.lower() == ".pdf" else "application/octet-stream", p.name,
                    in_linea=True)  # fmt: skip


def _elemento(u: Catasto, ctx: dict, documenti: list[str]) -> dict | None:
    cc = ctx["col_cat"]
    bel = _bel_unita(u, ctx)
    c = ctx["comuni"].get(u.comune_catastale_id or 0) or _comune_da_belfiore(bel, ctx)
    dati = _c(u, "dati_agenzia", cc) or {}
    tipo = _c(u, "tipo_catasto", cc) or ("F" if u.subalterno else "T")
    docs = [d for d in documenti if (d == "planimetria" and tipo == "F") or (d == "mappa" and tipo == "T")]
    if not bel or not docs:
        return None
    prov = dati.get("_provincia") or (mappa_provincia(c.provincia) if c else None)
    return {"chiave": f"cat-{u.id}-{tipo}", "catasto": tipo, "provincia": prov, "belfiore": bel,
            "comune": (dati.get("_comune") or (c.denominazione if c else ctx["tab"].nome(bel)) or "").upper() or None,
            "sezione": _c(u, "sezione", cc), "foglio": str(u.foglio).strip(), "particella": str(u.particella).strip(),
            "subalterno": (u.subalterno or None) if tipo == "F" else None, "documenti": docs,
            "sede_id": u.sede_id, "catasto_id": u.id}  # fmt: skip


def mappa_provincia(sigla: str | None) -> str | None:
    from common.patrimonio.province import PROVINCE

    nome = PROVINCE.get(str(sigla or "").upper())
    return nome.upper() if nome else None


async def _lavoro_catasto(elementi: list[dict], documenti: list[str], descrizione: str) -> VisuraLavoro:
    async with PV._client() as c:
        try:
            sessione = await PV._sessione_pronta(c, "personale")
        except ErroreServizio as e:
            raise PV._errore(e) from None
        if not PV._per_conto_dell_ente(sessione):
            raise ErroreApi(HTTPStatus.CONFLICT, "Per chiedere planimetrie e mappe apri Visure → Accedi, canale "
                            "«Consultazione personale», ed entra per conto dell'ente («Cambia utenza»)")  # fmt: skip
        richiesta = {"documenti": documenti, "catasto": "", "sede_ids": sorted({e["sede_id"] for e in elementi if e.get("sede_id")}),
                     "elementi": elementi, "catasto_ente": True, "descrizione": descrizione}  # fmt: skip
        return await PV._nuovo_lavoro(c, sessione, "personale", richiesta, PV._per_servizio(elementi))


@bp.post("/identifica/documento/<int:id_>")
@usa
async def identifica_chiedi_documento(id_: int):
    """Chiede al portale la planimetria (o la mappa) dell'unità con la sessione Visure aperta per conto dell'ente;
    l'app segue il lavoro (`GET /visure/lavori/<id>`) e poi apre il documento."""
    documento = _tipo_documento()
    ctx = await _contesto()
    u = await _riga(id_)
    el = _elemento(u, ctx, [documento])
    if el is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Planimetria solo per i fabbricati, mappa solo per i terreni "
                        "(e serve il codice del comune)")  # fmt: skip
    l = await _lavoro_catasto([el], [documento], f"{documento} dell'unità {u.id}")
    return {"lavoro": PV._lavoro_json(l)}, HTTPStatus.CREATED


@bp.post("/visure/lavori/catasto_ente")
@PV.usa
async def visure_catasto_ente():
    """Scarico massivo: planimetrie dei fabbricati e mappe dei terreni di tutte le unità del catasto (`solo_mancanti`
    predefinito: solo quelle che non hanno ancora il documento in archivio)."""
    await _richiede_0133()
    corpo = request.get_json(silent=True) or {}
    documenti = [d for d in (corpo.get("documenti") or ["planimetria", "mappa"]) if d in TIPI_DOCUMENTO.values()]
    if not documenti:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Documenti: planimetria e/o mappa")
    ctx = await _contesto()
    gia = await _documenti(ctx) if corpo.get("solo_mancanti", True) else {}
    elementi, visti = [], set()
    for u in ctx["unita"]:
        mancanti = [d for d in documenti if d not in gia.get(u.id, {})]
        el = _elemento(u, ctx, mancanti)
        if el is None:
            continue
        if el["catasto"] == "T":  # una mappa per particella
            k = (el["belfiore"], contorni.normalizza_foglio(el["foglio"]), contorni.normalizza_numero(el["particella"]))
            if k in visti:
                continue
            visti.add(k)
        elementi.append(el)
    if not elementi:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nessun documento da chiedere: sono già tutti in archivio")
    if len(elementi) > PV.MAX_ELEMENTI:
        elementi = elementi[:PV.MAX_ELEMENTI]
    l = await _lavoro_catasto(elementi, documenti, "planimetrie e mappe del catasto dell'ente")
    return {**PV._lavoro_json(l), "avvisi": []}, HTTPStatus.CREATED


# --------------------------------------------------------------------------- popola

async def popola(dati: dict, chi: str) -> dict:
    """Tutte le unità dell'elenco (`abbinati` + `da_abbinare` del confronto salvato) nella tabella catasto."""
    ctx = await _contesto()
    if "associata" not in ctx["col_cat"]:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Manca la migrazione 0133 (catasto dell'ente): installala prima")
    cc = ctx["col_cat"]
    elenco = [x for x in (dati.get("abbinati") or []) + (dati.get("da_abbinare") or []) if isinstance(x, dict)]
    for x in elenco:  # provincia e comune per chiedere poi i documenti
        x["dati"] = {**(x.get("dati") or {}), "_provincia": x.get("provincia"), "_comune": x.get("comune")}
    esistenti = [CA.Esistente(u.id, u.sede_id, _bel_unita(u, ctx), u.foglio, u.particella, u.subalterno,
                              _c(u, "associata", cc) is not False) for u in ctx["unita"]]  # fmt: skip
    ambito_di: dict[str, int] = {}
    for c in ctx["comuni"].values():
        bel = ctx["tab"].belfiore(c.codice_istat)
        a = ctx["ambiti"].get(c.ambito_id)
        if bel and a is not None:
            ambito_di[bel] = a.numero
    sede_ambito = {a.numero: sid for a in ctx["ambiti"].values()
                   if (sid := next((x.id for x in ctx["sedi"] if x.codice == CA.codice_ambito(a.numero)), None))}  # fmt: skip
    oggi = date.today()
    origine_agenzia = {u.id for u in ctx["unita"] if u.origine == CA.ORIGINE}
    piano = CA.pianifica(elenco, esistenti, ambito_di, sede_ambito, CA.proposte_dal_confronto(dati.get("da_abbinare")),
                         origine_agenzia, oggi)  # fmt: skip
    for n in sorted(piano.ambiti_da_creare):
        sid = await _sede_ambito(n, ctx, chi)
        if sid is not None:
            sede_ambito[n] = sid
    for i, campi in piano.aggiorna:
        await scrittura.aggiorna_campi(db_nocobase(), Catasto, i, chi, campi)
    for r in piano.inserisci:
        campi = {k: v for k, v in r.items() if k not in ("chiave", "comune", "ambito")}
        c = _comune_da_belfiore(str(r.get("belfiore") or ""), ctx)
        campi.update({"sede_id": sede_ambito.get(r["ambito"]) if r.get("ambito") else None,
                      "comune_catastale_id": c.id if c else None, "principale": False, "associata": False})  # fmt: skip
        await scrittura.inserisci(db_nocobase(), Catasto, chi, campi, origine=CA.ORIGINE)
    audit(db(), utente(), "identifica", "catasto", "POPOLA", piano.riepilogo())
    await P._commit(db_nocobase(), db())
    return piano.riepilogo()


@bp.post("/catasto/popola")
@usa
async def catasto_popola():
    """Popola la tabella catasto con tutte le unità dell'ultimo elenco dell'ente (Visure → Leggi l'elenco)."""
    righe = (await db().scalars(select(VisuraLavoro).where(VisuraLavoro.ente_id == ente_id(), VisuraLavoro.canale == "personale")
                                .order_by(VisuraLavoro.id.desc()).limit(PV.LAVORI_ELENCO))).all()  # fmt: skip
    l = next((x for x in righe if (x.richiesta or {}).get("file_elenco")), None)
    if l is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Nessun elenco dell'ente: leggilo prima da Visure → Scarica")
    radice = await PV._radice()
    try:
        dati = json.loads(await asyncio.to_thread(CV.confinato(radice, l.richiesta["file_elenco"]).read_text, encoding="utf-8"))
    except (CV.CartellaVisureNonValida, OSError, ValueError):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file dell'ultimo elenco non si legge più nella cartella delle visure") from None
    esito = await popola(dati, utente().username)
    return {**esito, "elenco": l.richiesta["file_elenco"]}


# --------------------------------------------------------------------------- ricerca delle forme

async def _cerca(sm, smn, codice_ente: str, bel: str, cercate: set, istat: str | None, archivio_dir: str) -> None:
    """Ricerca di un comune fuori dalla richiesta (sul loop persistente dell'API, ciclo.py), con sessioni proprie."""
    async with sm() as s_aura:
        s_nb = s_aura if smn is None else smn()
        try:
            async with httpx.AsyncClient(timeout=90, follow_redirects=True, headers={"User-Agent": "AURA catasto"}) as client:
                await CR.cerca_comune(s_aura, codice_ente, bel, istat, cercate, CR.richiesta_httpx(client), pausa=1.0)
                await CR.aggiorna_unita(s_nb, s_aura, codice_ente, belfiore.tabella(archivio_dir))
        except Exception:  # noqa: BLE001 - lo stato in catasto_ricerche dice l'errore
            log.exception("Ricerca delle particelle di %s", bel)
        finally:
            if s_nb is not s_aura:
                await s_nb.close()


@bp.get("/catasto/ricerca")
@mostra
async def catasto_ricerca_stato():
    try:
        stati = await CR.stato_ricerche(db(), ente_id())
    except Exception:  # noqa: BLE001
        await db().rollback()
        stati = {}
    return {"ricerche": stati, "in_corso": sorted(k.split("|")[1] for k, t in _ricerche_in_corso.items() if not t.done())}


@bp.post("/catasto/ricerca")
@usa
async def catasto_ricerca_avvia():
    """{belfiore}: cerca adesso fogli e particelle del comune (qualche minuto); lo stato in `GET /catasto/ricerca`."""
    await _richiede_0133()
    bel = str((request.get_json(silent=True) or {}).get("belfiore") or "").strip().upper()
    if len(bel) != 4:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare il codice catastale del comune")
    if not contorni.wfs():
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "WFS delle particelle spento (PATRIMONIO_CATASTO_WFS vuota)")
    tab = belfiore.tabella(impostazioni().archivio_dir)
    cercate = (await CR.unita_da_cercare(db_nocobase(), tab)).get(bel) or set()
    if not cercate:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Nessuna unità del catasto nel comune {bel}")
    chiave = f"{ente_id()}|{bel}"
    t = _ricerche_in_corso.get(chiave)
    if t is not None and not t.done():
        raise ErroreApi(HTTPStatus.CONFLICT, "Ricerca già in corso per questo comune")
    r = risorse()
    _ricerche_in_corso[chiave] = asyncio.get_running_loop().create_task(
        _cerca(r.sessionmaker, r.nocobase_sessionmaker, ente_id(), bel, set(cercate), tab.istat(bel),
               str(impostazioni().archivio_dir)))  # fmt: skip
    return {"avviata": True, "belfiore": bel, "particelle": len(cercate)}, HTTPStatus.ACCEPTED
