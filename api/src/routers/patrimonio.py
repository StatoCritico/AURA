"""Patrimonio (AURA, progettazione/aura_patrimonio.md e aura_dati_ente.md): ambiti, comuni, sedi,
padiglioni e unità catastali delle tabelle REALI dei dati (database in produzione, fonte
autorevole), visure e dati di visura nel database di AURA.

- CRUD generico per tabella (`/api/v1/patrimonio/<tabella>`), con paginazione, filtri
  (`f.<campo>=valore`, più valori separati da "|", `_vuoto` = nullo), ricerca (`q`),
  ordinamento, righe chiuse (`storico=1`), modifica a blocchi (tutto o niente), selettori,
  esportazione e reimportazione in .ods/.xlsx/.csv con anteprima delle differenze;
- regole: nessuna riga si cancella ("elimina" chiude valido_al), origine "aura",
  modificato_da = utente AURA, colonne di sistema in sola lettura, colonne facoltative (v7/v8)
  solo se presenti; i rifiuti dei trigger tornano come errori leggibili (422);
- mappa: configurazione e sedi con le coordinate per la pagina web/mappa3d (MapLibre, ripresa da
  EuGEnio) e proxy delle tessere (ripiego quando il browser non le riceve; catasto sempre);
- visure: scaricamento con visura-api, archivio dei file nella cartella del catasto e
  allineamento della tabella `catasto` (con anteprima) e di catasto_visure.

Permessi: voce "patrimonio" della matrice dei gruppi (`richiede_voce`): "mostra" per leggere,
"usa" per modificare. Le rotte della mappa (`/mappa/...`) si aprono anche con le voci Manutenzione
ed Energia (elenco degli edifici con la mappa 3D, 11/12/2026). I dati dell\'ente sono dell'ente ENTE_DATI (se indicato).
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import math
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from functools import wraps
from http import HTTPStatus
from pathlib import Path
from typing import Any

import httpx
from common import gruppi as GR
from common.bim.modelli import BimModello
from common.models import Ruolo, Struttura, User
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti, messaggio_errore
from common.dati_ente.modelli import Catasto, Cig, Comune, Operatore, Padiglione, Rup, Sede
from common.patrimonio import allinea, archivio_catasto, belfiore, contorni, fogli, identifica, mappa, tabelle
from common.patrimonio import in_costruzione as IC
from common.patrimonio import suggerimenti as SUG
from common.patrimonio import superfici as SUP
from common.patrimonio import tetti as falde_tetti
from common.patrimonio import province as _province
from common.patrimonio.modelli import (
    AFFITTI,
    GESTIONE,
    ENERGIA,
    STRATEGIA,
    MODELLI,
    REGISTRI,
    SOLO_RIFERIMENTI,
    TABELLE_SOLA_LETTURA,
    FORME_TETTO,
    CatastoMappa,
    CatastoVisura,
    TettoScelto,
    Visura,
    VisuraDocumento,
    tabella_dei_dati,
)
from common.patrimonio.tabelle import ValoreNonValido
from common.patrimonio import contorni_notte  # 17/12/2026: giro notturno dei contorni (riepilogo)
from common.patrimonio.visura_client import (
    ClientVisure,
    ErroreVisure,
    NonSupportato,
    configurato,
    unita_da_risposta,
)
from common.manutenzione.base import RegolaViolata as RegolaRegistro
from common.manutenzione import documenti as documenti_mt
from common.manutenzione.registri import REGISTRI as REGISTRI_MT
from common import gestione as GE
from common.affitti import registro as AF
from common.energia import registro as EN
from common.prevenzione_incendi import regole as PIR
from common.prevenzione_incendi import strategia as PIS
from common.prevenzione_incendi import attivita as PIA
from flask import Blueprint, current_app, request
from sqlalchemy import String, delete, func, insert, or_, select, type_coerce, update
from sqlalchemy.exc import DBAPIError

from deps import (
    audit,
    autenticato,
    db,
    db_dati,
    ente,
    ente_id,
    impostazioni,
    richiede_ente_dati,
    utente,
)
from web import ErroreApi, allegato, nessun_contenuto

from auth.gruppi import permesso as _permesso

try:  # matrice dei permessi per gruppo (agente amministrazione)
    from auth.gruppi import (
        controlla_voce as _controlla_voce,  # type: ignore[import-not-found]
    )
    from auth.gruppi import (
        richiede_voce as _richiede_voce,  # type: ignore[import-not-found]
    )
except ImportError:  # pragma: no cover - modulo sempre presente dopo l'unione delle aree
    _richiede_voce = _controlla_voce = None

log = logging.getLogger("atti_api.patrimonio")
bp = Blueprint("patrimonio", __name__, url_prefix="/api/v1/patrimonio")

TABELLE = "any(" + ",".join(MODELLI) + ")"
PER_PAGINA_MAX = 1000
MAX_ANTEPRIMA = 500  # voci elencate nelle anteprime (i conteggi sono sempre completi)
_copia_tessere = mappa.Copia()
_avvisi_tessere: dict[str, float] = {}  # fonte → ultimo avviso nel log (per processo)
_letture_visure: dict[str, allinea.FileLetto] = {}  # impronta → file già letto (per processo)
# PNG 1×1 trasparente: tessera di una fonte che non risponde (la mappa resta usabile)
_VUOTA = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
# sigla della provincia (comuni.provincia) -> nome per visura-api: tutte le province italiane
PROVINCE = _province.PROVINCE


# Prevenzione incendi (21/12/2026): le sue tabelle si scrivono con «Usa» sulle schede di Prev. incendi
_SCHEDE_PI = {"sedi_attivita_pi": "prevenzione_incendi.attivita", "pi_pratiche": "prevenzione_incendi.attivita",
              "pi_attivita": "prevenzione_incendi.elenco", "pi_fasi_2015": "prevenzione_incendi.elenco",
              **{nome: f"prevenzione_incendi.{t.scheda}" for nome, t in STRATEGIA.items()}}  # fmt: skip
# Manutenzione (23/12/2026): ogni registro si scrive con «Usa» sulla sua scheda (common/manutenzione/registri.py)
_SCHEDE_MT = {t.nome: t.scheda for t in REGISTRI_MT.values()}
# Energia (23/12/2026): scheda di Energia che modifica ogni sua tabella
_SCHEDE_ENERGIA = {nome: f"energia.{t.scheda}" for nome, t in ENERGIA.items()}
# Affitti (23/12/2026): scheda di Affitti che modifica ogni sua tabella
_SCHEDE_AFFITTI = {nome: f"affitti.{t.scheda}" for nome, t in AFFITTI.items()}
# Finanziamenti, Garanzie, Subappalti, Incentivi (31/12/2026): la chiave intera della scheda è nel registro (common/gestione.py)
_SCHEDE_GESTIONE = {nome: t.scheda for nome, t in GESTIONE.items()}
# le tabelle di base (sedi, padiglioni, comuni, ambiti) si leggono anche dalle voci che le usano
_LETTURE_ANCHE = ("prevenzione_incendi", "manutenzione", "energia", "affitti")


def _registro(tabella: str):
    """Regole della voce a cui appartiene la tabella (prepara, dopo)."""
    if tabella in GESTIONE:
        return GE.registro(tabella)
    return AF if tabella in AFFITTI else EN


def _scheda_della_richiesta(kwargs: dict) -> str | None:
    """Scheda di Patrimonio toccata dalla richiesta (chiavi di common/gruppi.py VOCI_MENU)."""
    if tabella := kwargs.get("tabella"):
        if tabella in _SCHEDE_PI:
            return _SCHEDE_PI[tabella]
        if tabella in _SCHEDE_MT:
            return _SCHEDE_MT[tabella]
        if tabella in _SCHEDE_ENERGIA:
            return _SCHEDE_ENERGIA[tabella]
        if tabella in _SCHEDE_AFFITTI:
            return _SCHEDE_AFFITTI[tabella]
        if tabella in _SCHEDE_GESTIONE:
            return _SCHEDE_GESTIONE[tabella]
        return {"catasto_visure": "visure"}.get(tabella, tabella)
    return {"visure": "visure", "mappa": "mappa"}.get(request.path.split("/api/v1/patrimonio/", 1)[-1].split("/")[0])


def _voci_lettura(kwargs: dict) -> tuple[str, ...] | None:
    """Voci che bastano per leggere: le tabelle della prevenzione incendi con Prev. incendi (o Patrimonio), le
    tabelle di base anche con Prev. incendi o Manutenzione (selettori, padiglioni); il resto con Patrimonio."""
    tabella = kwargs.get("tabella")
    if tabella in _SCHEDE_PI:
        return ("prevenzione_incendi", "patrimonio")
    if tabella in _SCHEDE_MT:
        return (_SCHEDE_MT[tabella].split(".", 1)[0], "patrimonio")
    if tabella in _SCHEDE_ENERGIA and request.path.rstrip("/").endswith("/voci"):
        return ("energia",)  # selettori (id e nome) fra le schede di Energia: es. l'impianto di una convenzione GSE
    if tabella in _SCHEDE_ENERGIA:  # ogni dato segue il permesso della sua scheda
        return (_SCHEDE_ENERGIA[tabella],)
    if tabella in _SCHEDE_AFFITTI:  # dati dei conduttori: anche nei selettori solo le schede che servono
        altre = AFFITTI[tabella].voci_da if request.path.rstrip("/").endswith("/voci") else ()
        return (_SCHEDE_AFFITTI[tabella], *(f"affitti.{x}" for x in altre))
    if tabella in _SCHEDE_GESTIONE:
        altre = GESTIONE[tabella].voci_da if request.path.rstrip("/").endswith("/voci") else ()
        return (_SCHEDE_GESTIONE[tabella], *altre)
    if tabella in ("sedi", "padiglioni", "comuni", "ambiti") or request.path.rstrip("/").endswith("/patrimonio/tabelle"):
        return ("patrimonio", *_LETTURE_ANCHE)
    return None


def _accesso(livello: str):
    base = autenticato(modulo=None)

    def decoratore(vista):
        # le modifiche e le esportazioni di una tabella chiedono `usa` sulla sua scheda
        # (patrimonio.sedi...; le visure e il loro catasto: patrimonio.visure); le letture la
        # voce Patrimonio (servono anche alle altre schede: selettori, mappa). «Mostra» è la
        # sola consultazione: niente modifiche, esportazioni, scarico o allineamento visure.
        scheda = _scheda_della_richiesta if livello == "usa" else _voci_lettura
        interna = _richiede_voce("patrimonio", livello, scheda=scheda)(vista) if _richiede_voce is not None else vista
        return wraps(vista)(base(interna))

    return decoratore


lettura = _accesso("mostra")
scrittura_ = _accesso("usa")

# La mappa serve anche a Manutenzione ed Energia (elenco degli edifici con la mappa 3D, 11/12/2026):
# basta «Mostra» su una delle tre voci.
VOCI_MAPPA = ("patrimonio", "manutenzione", "energia", "prevenzione_incendi")


def lettura_mappa(vista):
    interna = _controlla_voce(VOCI_MAPPA, "mostra")(vista) if _controlla_voce is not None else vista
    return wraps(vista)(autenticato(modulo=None)(interna))


def lettura_dintorni(vista):
    """Fonti, tetti e tessere: servono anche al «Contesto» del visualizzatore BIM (bim/src/web/adattatore/contesto3d.ts)."""
    interna = _controlla_voce((*VOCI_MAPPA, "bim"), "mostra")(vista) if _controlla_voce is not None else vista
    return wraps(vista)(autenticato(modulo=None)(interna))


def _controlla_lettura_contratti(vista):
    voci = ("prevenzione_incendi", "contratti")
    interna = _controlla_voce(voci, "mostra")(vista) if _controlla_voce is not None else vista
    return wraps(vista)(autenticato(modulo=None)(interna))


def _errore_valore(e: Exception) -> ErroreApi:
    return ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e))


def _filtri() -> dict[str, str]:
    return {k[2:]: v for k, v in request.args.items() if k.startswith("f.") and v != ""}


def _sessione(tabella: str):
    return db_dati() if tabella_dei_dati(tabella) else db()


async def _presenti(tabella: str) -> set[str] | None:
    """Colonne reali delle tabelle dei dati (None per le tabelle di AURA: tutte)."""
    if not tabella_dei_dati(tabella):
        return None
    richiede_ente_dati()
    if "strutture" in tabelle.elenchi_di(tabella):
        righe = (await db().scalars(select(Struttura).where(Struttura.ente_id == ente_id()).order_by(Struttura.ordine, Struttura.codice))).all()
        tabelle.ELENCHI.set({"strutture": {s.id: f"{s.codice} – {s.descrizione}" + ("" if s.attiva else " (non attiva)") for s in righe}})
    return set(await colonne_presenti(db_dati(), MODELLI[tabella]))


def _storico() -> bool:
    return request.args.get("storico") in ("1", "true", "si")


async def _query(tabella: str, con_filtri: bool = True, presenti: set[str] | None = None):
    m = MODELLI[tabella]
    if tabella_dei_dati(tabella):
        richiede_ente_dati()
        q = await scrittura.seleziona(db_dati(), m, anche_chiusi=_storico())
    else:
        q = select(m).where(m.ente_id == ente_id())
    if con_filtri:
        try:
            q = tabelle.applica_filtri(q, tabella, _filtri(), request.args.get("q") or None, presenti)
        except ValoreNonValido as e:
            raise _errore_valore(e) from e
    return q


async def _oggetto(tabella: str, id_: int):
    m = MODELLI[tabella]
    if tabella_dei_dati(tabella):
        richiede_ente_dati()
        o = await scrittura.leggi(db_dati(), m, id_)
    else:
        o = await db().get(m, id_)
        if o is not None and o.ente_id != ente_id():
            o = None
    if o is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Elemento non trovato")
    return o


async def _per_id(tabella: str, ids: set) -> list:
    if not ids:
        return []
    m = MODELLI.get(tabella) or SOLO_RIFERIMENTI[tabella]
    if tabella_dei_dati(tabella):  # anche le righe chiuse: un riferimento resta leggibile
        q = await scrittura.seleziona(db_dati(), m, anche_chiusi=True)
    else:
        q = select(m).where(m.ente_id == ente_id())
    return list((await _sessione(tabella).scalars(q.where(m.id.in_(ids)))).all())


async def _nomi(tabella: str, oggetti: list) -> list[str]:
    """Nomi degli oggetti per selettori e riferimenti. Quello di un'attività soggetta comincia con il codice della sua
    sede (letti tutti con una query sola): «att. 74» da solo non dice di quale edificio."""
    nomi = [tabelle.etichetta(tabella, o) for o in oggetti]
    if tabella != "sedi_attivita_pi" or not oggetti:
        return nomi
    codici = dict((await db_dati().execute(select(Sede.id, Sede.codice).where(Sede.id.in_({o.sede_id for o in oggetti})))).all())
    return [f"{codici.get(o.sede_id, '?')} – {n}" for o, n in zip(oggetti, nomi, strict=True)]


async def _etichette(tabella: str, oggetti: list, presenti: set[str] | None = None) -> dict[str, dict[str, str]]:
    """Per ogni colonna di riferimento: id → nome dell'oggetto collegato."""
    uscita: dict[str, dict[str, str]] = {}
    for c in tabelle.descrivi(tabella, presenti):
        if c["tipo"] != "rif":
            continue
        ids = {getattr(o, c["campo"]) for o in oggetti} - {None}
        collegati = await _per_id(c["rif"], ids)
        uscita[c["campo"]] = {str(x.id): n for x, n in zip(collegati, await _nomi(c["rif"], collegati), strict=True)}
    return uscita


async def _commit(*sessioni) -> None:
    """Salva; i rifiuti del database (trigger, vincoli) diventano errori leggibili."""
    try:
        for s in dict.fromkeys(sessioni):  # stessa sessione una volta sola
            await s.commit()
    except DBAPIError as e:
        for s in dict.fromkeys(sessioni):
            await s.rollback()
        testo = messaggio_errore(e)
        stato = HTTPStatus.CONFLICT if "già usato" in testo or "collegato" in testo else HTTPStatus.UNPROCESSABLE_ENTITY
        raise ErroreApi(stato, f"Il database ha rifiutato la modifica: {testo}") from e


# --------------------------------------------------------------------------- descrizione

@bp.get("/tabelle")
@lettura
async def descrizione():
    """Colonne di tutte le tabelle (per la griglia, la scheda singola e i selettori)."""
    uscita = {}
    for t in MODELLI:
        presenti = await _presenti(t)
        uscita[t] = {"colonne": tabelle.descrivi(t, presenti), "dei_dati": tabella_dei_dati(t),
                     "sola_lettura": t in TABELLE_SOLA_LETTURA}  # fmt: skip
    return uscita


@bp.get("/in-costruzione")
@lettura
async def sedi_in_costruzione():
    """Sedi e padiglioni in costruzione (fuori dalle rendicontazioni) e, per ogni rendicontazione conosciuta, se le esclude e perché."""
    richiede_ente_dati()
    s = db_dati()
    es = await IC.esclusioni(s)
    aperte, aperti = [set((await s.scalars((await scrittura.seleziona(s, m)).with_only_columns(m.id))).all()) if quali else set()
                      for m, quali in ((Sede, es.sedi), (Padiglione, es.padiglioni))]  # fmt: skip
    for i in es.sedi:
        if i in aperte:
            es.tiene(i)
    for i, p in es.padiglioni.items():
        if i in aperti:
            es.tiene(p["sede_id"], i)
    return {**es.come_dict(), "nota": IC.NOTA, "nota_padiglioni": IC.NOTA_PADIGLIONE, "attiva": await IC.presente(s),
            "rendicontazioni": [{"nome": r.nome, "decisione": r.decisione, "motivo": r.motivo} for r in IC.RENDICONTAZIONI]}  # fmt: skip


# --------------------------------------------------------------------------- mappa

@bp.get("/mappa/config")
@lettura_dintorni
async def mappa_config():
    # vista d'apertura e nome del territorio dal profilo dell'ente (migrazione 0118), altrimenti l'Italia
    e = ente()
    r = mappa.riquadro_ente(e)
    return {
        "fonti": [f.pubblica() for f in mappa.fonti().values()],
        "riquadro": r,
        "territorio": mappa.territorio_ente(e),
        "centro": [round((r[0][0] + r[1][0]) / 2, 5), round((r[0][1] + r[1][1]) / 2, 5)],
        "zoom": 5 if r == mappa.RIQUADRO_ITALIA else 9,
        "zoom_dettaglio": mappa.ZOOM_DETTAGLIO,
        # archivi degli edifici 3D di EuGEnio (DBTR e altri, PMTiles con CORS aperto); "" = 3D senza edifici
        "edifici3d": mappa.edifici3d(),
    }


async def _modelli_bim() -> dict[int, int] | None:
    """Quanti modelli BIM ha ogni sede; None a chi non vede il BIM: il dato non esce nemmeno come zero."""
    if not GR.basta(await _permesso("bim"), GR.MOSTRA):
        return None
    try:
        async with db().begin_nested():
            return dict((await db().execute(select(BimModello.sede_id, func.count()).where(
                BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None), BimModello.sede_id.is_not(None))
                .group_by(BimModello.sede_id))).all())  # fmt: skip
    except DBAPIError as e:  # tabelle del BIM non ancora create: la mappa si vede lo stesso
        log.warning("Modelli BIM sulla mappa non leggibili: %s", e.orig)
        return None


@bp.get("/mappa/sedi")
@lettura_mappa
async def mappa_sedi():
    """Sedi con le coordinate (con i filtri della query string) per i segnaposto, e il riepilogo
    di quelle che non si possono mettere sulla mappa (`diagnosi`).

    Le coordinate si leggono come testo (type_coerce): una colonna reale VARCHAR con la virgola
    non deve far fallire la richiesta; mappa.coordinate() le interpreta e corregge lat/lon scambiate.

    Con `anche_senza_posizione=1` (elenco degli edifici di Manutenzione ed Energia) ci sono anche le
    sedi senza coordinate utilizzabili, con lat e lon nulli (la mappa le salta).

    `modelli_bim` (31/12/2026): i modelli della sede, solo per chi vede la voce BIM."""
    tutte = (request.args.get("anche_senza_posizione") or "").lower() in ("1", "true", "si", "sì")
    presenti = await _presenti("sedi")
    q = await _query("sedi", presenti=presenti)
    # i raggruppamenti territoriali sono entità di area, senza luogo fisico: fuori dalla mappa e dal conteggio
    sedi = [s for s in (await db_dati().scalars(q.order_by(Sede.codice))).all() if mappa.ha_posizione(s.tipo)]
    grezze = {}
    if sedi:
        righe = await db_dati().execute(select(
            Sede.id, type_coerce(Sede.latitudine, String), type_coerce(Sede.longitudine, String),
        ).where(Sede.id.in_([s.id for s in sedi])))  # fmt: skip
        grezze = {r[0]: (r[1], r[2]) for r in righe}
    esiti: dict[str, int] = {}
    tipi_ignoti = 0
    con_coordinate = []
    for s in sedi:
        lat, lon, esito = mappa.coordinate(*grezze.get(s.id, (None, None)))
        esiti[esito] = esiti.get(esito, 0) + 1
        if lat is None and not tutte:
            continue
        tipo = mappa.tipo_sede(s.tipo)
        tipi_ignoti += tipo == "altro"
        con_coordinate.append((s, lat, lon, tipo, esito))
    etichette = await _etichette("sedi", [x[0] for x in con_coordinate], presenti)
    modelli = await _modelli_bim()
    diagnosi = mappa.diagnosi(esiti, len(sedi))
    diagnosi["tipi_ignoti"] = tipi_ignoti
    if any(e != "ok" for e in esiti) or tipi_ignoti:
        log.info("Mappa del patrimonio: %s; tipi non riconosciuti: %d", diagnosi["messaggio"], tipi_ignoti)
    return {"sedi": [{
        "id": s.id, "codice": s.codice, "denominazione": s.denominazione, "lat": lat, "lon": lon,
        "tipo": tipo, "tipo_originale": s.tipo, "invertite": esito == "invertite",
        "categoria": s.categoria, "possesso": s.possesso, "dismessa": bool(s.dismessa), "in_costruzione": IC.segnata(s),
        "superficie_interna_mq": None if s.superficie_interna_mq is None else float(s.superficie_interna_mq),
        # nomi della versione precedente della mappa
        "tipologia": tipo, "dismesso": bool(s.dismessa),
        "indirizzo": " ".join(x for x in (s.indirizzo, s.localita) if x) or None,
        "comune": etichette["comune_id"].get(str(s.comune_id)), "ambito": etichette["ambito_id"].get(str(s.ambito_id)),
        **({} if modelli is None else {"modelli_bim": modelli.get(s.id, 0)}),
    } for s, lat, lon, tipo, esito in con_coordinate], "diagnosi": diagnosi}  # fmt: skip


async def _scarica_tessera(f: mappa.Fonte, z: int, x: int, y: int, anno: int | None = None) -> tuple[bytes, str]:
    async with httpx.AsyncClient(timeout=15, headers={"User-Agent": mappa.AGENTE},
                                 follow_redirects=True) as c:  # fmt: skip
        r = await c.get(mappa.url_tessera(f, z, x, y, anno))
    tipo = r.headers.get("Content-Type", "")
    if r.status_code != 200 or not tipo.startswith("image/"):
        raise ValueError(f"risposta {r.status_code} {tipo or 'senza tipo'}")
    return r.content, tipo.split(";")[0]


def _motivo(e: Exception) -> str:
    return f"{type(e).__name__}: {e}"[:300] or type(e).__name__


@bp.get("/mappa/tessere/<fonte>/<int:z>/<int:x>/<int:y>.png")
@lettura_dintorni
async def tessera(fonte: str, z: int, x: int, y: int):
    f = mappa.fonti().get(fonte)
    if f is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Fonte sconosciuta")
    if not (0 <= x < 2**z and 0 <= y < 2**z) or z > 22:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Tessera non valida")
    anno = request.args.get("anno", type=int)
    if f.anni:  # fonti con più anni (ortofoto AGEA): la pagina chiede ogni anno a parte
        if anno is not None and anno not in f.anni:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Anno non disponibile")
        anno = anno or f.anni[0]
    else:
        anno = None
    intestazioni = {"Cache-Control": "private, max-age=86400"}
    if z < f.zoom_min or z > f.zoom_max:
        return current_app.response_class(_VUOTA, mimetype="image/png", headers=intestazioni)
    chiave = f"{fonte}/{anno or ''}/{z}/{x}/{y}"
    copia = _copia_tessere.get(chiave)
    if copia is None:
        try:
            copia = await _scarica_tessera(f, z, x, y, anno)
            _copia_tessere.put(chiave, copia)
        except (httpx.HTTPError, ValueError) as e:
            # 502 e non più una tessera trasparente: la pagina se ne accorge e lo dice (sfondo grigio
            # in produzione, 30/11/2026)
            ora = time.monotonic()
            if ora - _avvisi_tessere.get(fonte, -1e9) > 300:  # un avviso ogni 5 minuti per fonte
                _avvisi_tessere[fonte] = ora
                log.warning("Tessera %s non disponibile da %s: %s", chiave, f.url.split("?")[0], _motivo(e))
            return current_app.response_class(
                f"Tessera non disponibile: {_motivo(e)}", status=HTTPStatus.BAD_GATEWAY, mimetype="text/plain",
                headers={"Cache-Control": "no-store"})  # fmt: skip
    return current_app.response_class(copia[0], mimetype=copia[1], headers=intestazioni)


@bp.get("/mappa/contorni")
@lettura_mappa
async def mappa_contorni():
    """Contorni catastali delle sedi `ids` (fino a 200) per il retino della mappa da vicino e per il
    doppio clic (common/patrimonio/contorni.py). Quelli già pronti (giro notturno del worker,
    contorni_notte.py, o richieste precedenti) si leggono dai file; di quelli che mancano se ne
    chiedono al WFS dell'AdE al più 6 per richiesta, in parallelo (5-20 secondi), gli altri tornano in
    `in_attesa` e la pagina li richiede. Risposta: {"contorni": {id: {esito, geometria, particelle}},
    "errori": {id: motivo}, "in_attesa": [id]}."""
    ids = list(dict.fromkeys(int(x) for x in re.findall(r"\d+", request.args.get("ids", ""))))[:200]
    if not ids:
        return {"contorni": {}, "errori": {}}
    if not contorni.wfs():
        return {"contorni": {}, "errori": {}, "spento": True}
    richiede_ente_dati()
    q = await scrittura.seleziona(db_dati(), Sede)
    sedi = [s for s in (await db_dati().scalars(q.where(Sede.id.in_(ids)))).all() if mappa.ha_posizione(s.tipo)]
    dati = await identifica.ingressi(db_dati(), await _sessione_identifica(), [s.id for s in sedi],
                                     impostazioni().archivio_dir, ente_id(), sedi) if sedi else {}  # fmt: skip
    cartella = contorni.cartella(impostazioni().archivio_dir)
    uscita: dict[str, dict] = {}
    errori: dict[str, str] = {}
    da_fare = []
    in_attesa: list[int] = []
    for s in sedi:
        x = dati.get(s.id)
        if x is None or x.lat is None:
            continue
        chiave = x.chiave
        conservato = contorni.leggi_cache(cartella, s.id, chiave)
        if conservato is not None:
            uscita[str(s.id)] = conservato
        else:
            da_fare.append((s.id, x.lat, x.lon, x.rif, chiave, x.identificate))
    in_attesa = [x[0] for x in da_fare[6:]]
    da_fare = da_fare[:6]
    if da_fare:
        async with httpx.AsyncClient(timeout=40, follow_redirects=True,
                                     headers={"User-Agent": mappa.AGENTE}) as c:  # fmt: skip
            limite = asyncio.Semaphore(6)

            async def una(sid, lat, lon, rif, chiave, identificate):
                async with limite:
                    try:
                        r = await contorni.contorno(c, lat, lon, rif, identificate)
                    except (httpx.HTTPError, ValueError, ET.ParseError) as e:
                        errori[str(sid)] = _motivo(e)
                        return
                contorni.scrivi_cache(cartella, sid, chiave, r)
                uscita[str(sid)] = r

            await asyncio.gather(*(una(*x) for x in da_fare))
        if errori:
            log.warning("Contorni catastali non disponibili per %d sedi: %s", len(errori), next(iter(errori.values())))
    return {"contorni": uscita, "errori": errori, "in_attesa": in_attesa, "attribuzione": contorni.ATTRIBUZIONE}


@bp.get("/mappa/contorni/riepilogo")
@lettura
async def mappa_contorni_riepilogo():
    """Esito dell'ultimo giro notturno dei contorni (common/patrimonio/contorni_notte.py), la
    finestra impostata e il numero di file pronti."""
    richiede_ente_dati()
    cartella = contorni.cartella(impostazioni().archivio_dir)
    f = contorni_notte.finestra()
    try:
        pronti = sum(1 for p in cartella.glob("*.json") if p.stem.isdigit())
    except OSError:
        pronti = 0
    return {"ultimo_giro": contorni_notte.riepilogo(cartella) or None, "file_pronti": pronti,
            "finestra": f"{f[0]:%H:%M}-{f[1]:%H:%M}" if f else None,
            "errori": contorni_notte._leggi_json(cartella / "errori.json")}


@bp.get("/mappa/prova-tessere")
@lettura_mappa
async def prova_tessere():
    """Diagnosi: il server raggiunge le fonti delle tessere? Una tessera per fonte al centro della vista
    d'apertura dell'ente."""
    esito = {}
    r = mappa.riquadro_ente(ente())
    centro = ((r[0][0] + r[1][0]) / 2, (r[0][1] + r[1][1]) / 2)
    for f in mappa.fonti().values():
        z = max(f.zoom_min, min(f.zoom_max, 17 if f.sovrapposta else 10))
        n = 2**z
        lat, lon = centro
        x = int((lon + 180) / 360 * n)
        y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
        try:
            await _scarica_tessera(f, z, x, y)
            esito[f.id] = {"ok": True, "nome": f.nome}
        except (httpx.HTTPError, ValueError) as e:
            esito[f.id] = {"ok": False, "nome": f.nome, "motivo": _motivo(e), "indirizzo": f.url.split("?")[0]}
    return {"fonti": esito}


# --------------------------------------------------------------------------- tetti scelti (18/12/2026 sera)
# Vista «Modello» della mappa (web/mappa3d/aura_modello.js): con la tegola l'utente dà a un corpo degli archivi di EuGEnio
# un tetto a falde (forma e inclinazione) o lo riporta piano; AURA lo ricorda per tutti gli utenti dell'ente (tabella
# tetti_scelti, migrazione 0111). Dal 23/12/2026 (0149) anche il lato di discesa, la quota di gronda e le falde disegnate
# a mano (common/patrimonio/tetti.py, progettazione/aura_tetti_falde.md). Leggere: chi apre la mappa; scrivere: «Usa» su Mappa, Identifica, Manutenzione o Energia.
VOCI_TETTI = ("patrimonio.mappa", "patrimonio.identifica", "manutenzione", "energia", "prevenzione_incendi")
_CHIAVE_TETTO = re.compile(r"^([A-Za-z0-9_./-]{1,200})\|([A-Za-z0-9_.:-]{1,80})$")


def scrittura_tetti(vista):
    interna = _controlla_voce(VOCI_TETTI, "usa")(vista) if _controlla_voce is not None else vista
    return wraps(vista)(autenticato(modulo=None)(interna))


def _tetto_valido(chiave: Any, dati: dict | None = None) -> tuple[str, str, dict]:
    """(archivio, corpo, valori delle colonne) controllati; ValueError con il motivo. Dati con i nomi di _tetto_json."""
    m = _CHIAVE_TETTO.match(str(chiave or ""))
    if not m or ".." in m.group(1):
        raise ValueError(f"corpo non valido: {str(chiave)[:120]}")
    dati = dati or {}
    f, inclinazione = str(dati.get("f") or "auto").lower(), dati.get("i")
    if f not in FORME_TETTO:
        raise ValueError(f"forma del tetto non valida: {f[:40]} ({', '.join(FORME_TETTO)})")
    v = {"forma": f, "inclinazione": None, "giro": 0, "gronda": falde_tetti.gronda_valida(dati.get("q")), "falde": None}
    if f == "falde":
        v["falde"] = falde_tetti.valida_falde(dati.get("a"))
        v["inclinazione"] = falde_tetti.pendenza_media(v["falde"])
    elif f != "piano":
        v["giro"] = falde_tetti.giro_valido(dati.get("g"))
        try:
            v["inclinazione"] = round(min(60.0, max(5.0, float(inclinazione if inclinazione not in (None, "") else 22))), 1)
        except (TypeError, ValueError) as e:
            raise ValueError(f"inclinazione non valida: {inclinazione}") from e
    return m.group(1), m.group(2), v


async def _sessione_tetti():
    s = await _sessione_identifica()
    if s is None:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Tetti scelti non ancora installati: manca la migrazione 0111")
    return s


async def _colonne_tetti(s) -> list:
    """Colonne di tetti_scelti che esistono: giro, gronda e falde arrivano con la migrazione 0149."""
    return [TettoScelto.__table__.c[n] for n in await colonne_presenti(s, TettoScelto)]


def _tetto_json(t) -> dict:
    """f forma, i inclinazione, g quarti di giro, q quota di gronda, a falde disegnate, u utente, t data e ora."""
    il = t["updated_at"] or t["created_at"]
    d = {"f": t["forma"], "i": t["inclinazione"], "g": t.get("giro") or 0, "q": t.get("gronda"), "u": t["utente"],
         "t": il.isoformat(timespec="seconds") if il else None}  # fmt: skip
    return {**d, "a": t["falde"]} if t.get("falde") else d


@bp.get("/mappa/tetti")
@lettura_dintorni
async def mappa_tetti():
    """Tetti scelti dagli utenti dell'ente: {"tetti": {"archivio|corpo": {f, i, g, q, a, u, t}}, "modificabile": bool}.
    `falde`: si possono salvare anche giro, gronda e falde disegnate (migrazione 0149)."""
    s = await _sessione_identifica()
    tetti, falde = {}, False
    if s is not None:
        colonne = await _colonne_tetti(s)
        falde = any(c.name == "falde" for c in colonne)
        for t in (await s.execute(select(*colonne).where(TettoScelto.ente_id == ente_id()))).mappings():
            tetti[f"{t['archivio']}|{t['corpo_id']}"] = _tetto_json(t)
    modificabile = False
    if _controlla_voce is not None and s is not None:
        from auth.gruppi import verifica_voce

        try:
            await verifica_voce(VOCI_TETTI, "usa")
            modificabile = True
        except ErroreApi:
            modificabile = False
    elif s is not None:
        modificabile = True
    return {"tetti": tetti, "modificabile": modificabile, "installata": s is not None, "falde": falde}


def _dove_tetto(archivio: str, corpo: str):
    return (TettoScelto.ente_id == ente_id(), TettoScelto.archivio == archivio, TettoScelto.corpo_id == corpo)


async def _salva_tetto(s, archivio: str, corpo: str, valori: dict, colonne: list) -> None:
    """Scrive solo le colonne presenti; senza la 0149 rifiuta (ValueError) giro, gronda e falde."""
    nomi, tabella = {c.name for c in colonne}, TettoScelto.__table__
    if any(valori[k] and k not in nomi for k in ("giro", "gronda", "falde")):
        raise ValueError("lato, quota di gronda e falde disegnate non sono ancora installati: manca la migrazione 0149")
    v = {**{k: x for k, x in valori.items() if k in nomi}, "utente_id": utente().id, "utente": utente().username}
    dove = _dove_tetto(archivio, corpo)
    if (await s.scalar(select(tabella.c.id).where(*dove))) is None:
        await s.execute(insert(tabella).values(ente_id=ente_id(), archivio=archivio, corpo_id=corpo, **v))
    else:
        await s.execute(update(tabella).where(*dove).values(**v))


@bp.put("/mappa/tetti")
@scrittura_tetti
async def mappa_tetti_salva():
    """Un tetto: {chiave: "archivio|corpo", forma, inclinazione, giro, gronda, falde: [{anello, lato, pendenza, gronda}]}."""
    s = await _sessione_tetti()
    c = request.get_json(silent=True) or {}
    dati = {"f": c.get("forma"), "i": c.get("inclinazione"), "g": c.get("giro"), "q": c.get("gronda"), "a": c.get("falde")}
    colonne = await _colonne_tetti(s)
    try:
        archivio, cid, valori = _tetto_valido(c.get("chiave"), dati)
        await _salva_tetto(s, archivio, cid, valori, colonne)
    except ValueError as e:
        raise _errore_valore(e) from e
    audit(db(), utente(), "tetto", f"{archivio}|{cid}", "SCELTO", {
        **{k: valori[k] for k in ("forma", "inclinazione", "giro", "gronda")}, "falde": len(valori["falde"] or [])})
    await _commit(s)
    t = (await s.execute(select(*colonne).where(*_dove_tetto(archivio, cid)))).mappings().one()
    return {"chiave": f"{archivio}|{cid}", "tetto": _tetto_json(t)}


@bp.delete("/mappa/tetti")
@scrittura_tetti
async def mappa_tetti_togli():
    """Toglie la scelta di un tetto (?chiave=archivio|corpo): il corpo torna alla stima."""
    s = await _sessione_tetti()
    try:
        archivio, cid, _ = _tetto_valido(request.args.get("chiave"))
    except ValueError as e:
        raise _errore_valore(e) from e
    tolti = await s.execute(delete(TettoScelto.__table__).where(*_dove_tetto(archivio, cid)))
    if tolti.rowcount:
        audit(db(), utente(), "tetto", f"{archivio}|{cid}", "TOLTO", {})
        await _commit(s)
    return nessun_contenuto()


@bp.post("/mappa/tetti/importa")
@scrittura_tetti
async def mappa_tetti_importa():
    """Tetti da un file esportato da AURA o da EuGEnio («eugenio-tetti»: {tetti: {archivio|corpo: {i} | {f, i} | {f, i, g, q, a}}}), al più
    20.000; uniti a quelli che ci sono (stessa chiave: vince il file)."""
    s = await _sessione_tetti()
    tetti = (request.get_json(silent=True) or {}).get("tetti")
    if not isinstance(tetti, dict) or not tetti:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nessun tetto nel file")
    if len(tetti) > 20000:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Al più 20.000 tetti per file")
    fatti, scartati, colonne = 0, [], await _colonne_tetti(s)
    for k, v in tetti.items():
        try:
            archivio, cid, valori = _tetto_valido(k, v if isinstance(v, dict) else {"i": v})
            await _salva_tetto(s, archivio, cid, valori, colonne)
        except ValueError as e:
            scartati.append(f"{str(k)[:120]}: {e}")
            continue
        fatti += 1
    audit(db(), utente(), "tetto", "importa", "IMPORTATI", {"tetti": fatti, "scartati": len(scartati)})
    await _commit(s)
    return {"importati": fatti, "scartati": scartati[:20], "n_scartati": len(scartati)}


# --------------------------------------------------------------------------- Identifica (18/12/2026)
# Patrimonio → Identifica (common/patrimonio/identifica.py): particelle della sede scelte sulla mappa,
# scritte nella tabella catasto e in catasto_mappa. Voce del menu propria, `patrimonio.identifica`:
# «Mostra» per vedere sede, particelle e anteprima, «Usa» per confermare.

def _voce_identifica(livello: str):
    def decoratore(vista):
        interna = _controlla_voce("patrimonio.identifica", livello)(vista) if _controlla_voce is not None else vista
        return wraps(vista)(autenticato(modulo=None)(interna))

    return decoratore


identifica_mostra = _voce_identifica("mostra")
identifica_usa = _voce_identifica("usa")
_tabella_identifica: dict[str, float] = {}  # "si"/"no" → quando si è controllato (per processo)


async def _sessione_identifica():
    """Sessione del database di AURA se ha la tabella catasto_mappa (migrazione 0111), altrimenti None:
    senza la migrazione la mappa funziona come prima."""
    adesso = time.monotonic()
    if _tabella_identifica.get("si"):
        return db()
    if adesso - _tabella_identifica.get("no", -1e9) < 60:
        return None
    from sqlalchemy import inspect

    try:
        c = await db().connection()
        ha = await c.run_sync(lambda x: inspect(x).has_table(CatastoMappa.__tablename__))
    except DBAPIError:
        ha = False
    _tabella_identifica["si" if ha else "no"] = adesso
    return db() if ha else None


async def _sessione_identifica_obbligatoria():
    s = await _sessione_identifica()
    if s is None:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE,
                        "Identifica non è ancora installata: manca la migrazione 0111 (tabella catasto_mappa)")
    return s


async def _sede_identifica(sede_id) -> Sede:
    richiede_ente_dati()
    try:
        sid = int(sede_id)
    except (TypeError, ValueError) as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare la sede") from e
    s = await scrittura.leggi(db_dati(), Sede, sid, anche_chiusi=False)
    if s is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Sede non trovata")
    return s


def _testo_particella(bel: str, foglio, numero, tab: belfiore.Tabella) -> str:
    return f"{tab.nome(bel) or bel or 'comune ?'} fg {foglio} part {numero}"


async def _proprietari(tab: belfiore.Tabella, comuni: dict[int, Comune]) -> dict[tuple, list[dict]]:
    """(belfiore, foglio, numero) → sedi che hanno la particella (tabella catasto o Identifica)."""
    unita = await _unita_valide()
    sedi = {x.id: x for x in await _per_id("sedi", {u.sede_id for u in unita})}
    uscita: dict[tuple, list[dict]] = {}

    def aggiungi(k, sid):
        s = sedi.get(sid)
        if s is not None and all(x["id"] != sid for x in uscita.setdefault(k, [])):
            uscita[k].append({"id": sid, "codice": s.codice, "denominazione": s.denominazione})

    for u in unita:
        s = sedi.get(u.sede_id)
        c = comuni.get(u.comune_catastale_id or (s.comune_id if s else None) or 0)
        aggiungi(identifica.chiave_particella((tab.belfiore(c.codice_istat) if c else "") or "", u.foglio, u.particella), u.sede_id)
    if (sa := await _sessione_identifica()) is not None:
        righe = (await sa.scalars(select(CatastoMappa).where(CatastoMappa.ente_id == ente_id(),
                                                             CatastoMappa.stato == "inclusa"))).all()  # fmt: skip
        mancanti = {r.sede_id for r in righe} - set(sedi)
        sedi |= {x.id: x for x in await _per_id("sedi", mancanti)}
        for r in righe:
            aggiungi(identifica.chiave_particella(r.belfiore, r.foglio, r.numero), r.sede_id)
    return uscita


@bp.get("/identifica/stato")
@identifica_mostra
async def identifica_stato():
    """Sede da correggere: punto, righe della tabella catasto raggruppate per particella (con il codice
    Belfiore del comune catastale), particelle di Identifica, contorno attuale e codici dei comuni."""
    s = await _sede_identifica(request.args.get("sede_id"))
    comuni = await identifica.comuni_istat(db_dati())
    tab = belfiore.tabella(impostazioni().archivio_dir)
    grezze = (await db_dati().execute(select(type_coerce(Sede.latitudine, String), type_coerce(Sede.longitudine, String))
                                          .where(Sede.id == s.id))).first() or (None, None)  # fmt: skip
    lat, lon, esito_punto = mappa.coordinate(*grezze)
    unita = await _unita_valide({s.id})
    particelle: dict[tuple, dict] = {}
    for u in unita:
        c = comuni.get(u.comune_catastale_id or s.comune_id or 0)
        bel = (tab.belfiore(c.codice_istat) if c else "") or ""
        k = identifica.chiave_particella(bel, u.foglio, u.particella)
        p = particelle.setdefault(k, {"belfiore": bel, "comune": c.denominazione if c else None, "foglio": k[1],
                                      "numero": k[2], "righe": [], "subalterni": []})  # fmt: skip
        p["righe"].append({"id": u.id, "subalterno": u.subalterno, "categoria": u.categoria, "principale": bool(u.principale)})
        if u.subalterno:
            p["subalterni"].append(u.subalterno)
    identificate = []
    if (sa := await _sessione_identifica()) is not None:
        identificate = [identifica.riga_mappa(r) for r in (await sa.scalars(select(CatastoMappa).where(
            CatastoMappa.ente_id == ente_id(), CatastoMappa.sede_id == s.id).order_by(CatastoMappa.id))).all()]  # fmt: skip
    for d in identificate:
        k = identifica.chiave_particella(d["belfiore"], d["foglio"], d["numero"])
        if k in particelle:
            particelle[k]["identifica"] = {"stato": d["stato"], "rif": d["rif"]}
    contorno = None
    if lat is not None:
        dati = await identifica.ingressi(db_dati(), await _sessione_identifica(), [s.id], impostazioni().archivio_dir,
                                         ente_id(), [s])  # fmt: skip
        contorno = contorni.leggi_cache(contorni.cartella(impostazioni().archivio_dir), s.id, dati[s.id].chiave)
    comune = comuni.get(s.comune_id or 0)
    return {
        "sede": {"id": s.id, "codice": s.codice, "denominazione": s.denominazione, "tipo": mappa.tipo_sede(s.tipo),
                 "categoria": s.categoria, "lat": lat, "lon": lon, "esito_punto": esito_punto,
                 "indirizzo": " ".join(x for x in (s.indirizzo, s.localita) if x) or None,
                 "comune": comune.denominazione if comune else None,
                 "belfiore": (tab.belfiore(comune.codice_istat) if comune else None)},
        "particelle": [p | {"testo": _testo_particella(p["belfiore"], p["foglio"], p["numero"], tab)} for p in particelle.values()],
        "identificate": [{k: v for k, v in d.items() if k != "geometria"} for d in identificate],
        "contorno": contorno,
        "codici_comuni": tab.info(),
        "installata": await _sessione_identifica() is not None,
    }  # fmt: skip


@bp.get("/identifica/particelle")
@identifica_mostra
async def identifica_particelle():
    """Particelle del WFS dell'AdE attorno a un punto (lat, lon, raggio in metri fino a 600) come
    FeatureCollection, con le sedi che già le hanno (tabella catasto o Identifica)."""
    richiede_ente_dati()
    try:
        lat, lon = float(request.args["lat"]), float(request.args["lon"])
        raggio = float(request.args.get("raggio") or identifica.RAGGIO_PREDEFINITO)
    except (KeyError, ValueError) as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare lat, lon e raggio") from e
    if not (35 <= lat <= 48 and 6 <= lon <= 19):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Punto fuori dall'Italia")
    if not contorni.wfs():
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "WFS delle particelle spento (PATRIMONIO_CATASTO_WFS vuota)")
    tab = belfiore.tabella(impostazioni().archivio_dir)
    async with httpx.AsyncClient(timeout=60, follow_redirects=True,
                                 headers={"User-Agent": f"{mappa.AGENTE} Identifica"}) as c:  # fmt: skip
        try:
            particelle = await identifica.particelle_attorno(c, lat, lon, raggio)
        except (httpx.HTTPError, ValueError, ET.ParseError) as e:
            raise ErroreApi(HTTPStatus.BAD_GATEWAY, f"Particelle non disponibili dal WFS dell'AdE: {_motivo(e)}") from e
    proprietari = await _proprietari(tab, await identifica.comuni_istat(db_dati()))
    features = []
    for p in particelle:
        f = identifica.feature(p, tab)
        f["properties"]["sedi"] = proprietari.get(identifica.chiave_particella(p.comune, p.foglio, p.numero), [])
        features.append(f)
    return {"type": "FeatureCollection", "features": features, "centro": [lon, lat],
            "raggio": max(20.0, min(raggio, identifica.RAGGIO_MASSIMO)), "attribuzione": contorni.ATTRIBUZIONE}


async def _operazioni_identifica(corpo: dict) -> tuple[Sede, list[dict], list[str]]:
    """Operazioni proposte dalle scelte della pagina: {sede_id, aggiungi: [{rif, geometria, subalterni}],
    togli: [{rif} | {belfiore, foglio, numero}], punto: {lat, lon} | null}. Ogni operazione ha un id
    stabile (le caselle dell'anteprima) e i dati per eseguirla."""
    s = await _sede_identifica(corpo.get("sede_id"))
    comuni = await identifica.comuni_istat(db_dati())
    tab = belfiore.tabella(impostazioni().archivio_dir)
    unita = await _unita_valide({s.id})
    proprietari = await _proprietari(tab, comuni)
    ops: list[dict] = []
    avvisi: list[str] = []
    aggiungi = corpo.get("aggiungi") or []
    togli = corpo.get("togli") or []
    if len(aggiungi) + len(togli) > 300:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Al più 300 particelle per volta")
    for voce in aggiungi:
        try:
            bel, sez, fg, num = identifica.valida_rif(voce.get("rif"))
            subs = identifica.subalterni(voce.get("subalterni"))
            geo = identifica.geometria_valida(voce.get("geometria"))
        except (ValueError, TypeError, IndexError) as e:
            avvisi.append(f"{voce.get('rif')}: {e}")
            continue
        testo = _testo_particella(bel, fg, num, tab)
        comune = identifica.comune_da_belfiore(bel, comuni, tab)
        if comune is None:
            avvisi.append(f"{testo}: il comune {bel} non è nella tabella comuni (Patrimonio → Comuni): aggiungilo prima")
            continue
        altre = [x for x in proprietari.get(identifica.chiave_particella(bel, fg, num), []) if x["id"] != s.id]
        if altre:
            avvisi.append(f"{testo} è anche di: " + ", ".join(f"{x['codice']} {x['denominazione']}" for x in altre))
        esistenti = identifica.righe_della_particella(unita, s, comuni, tab, bel, fg, num)
        gia = {(u.subalterno or "").lstrip("0").upper() for u in esistenti}
        nuovi = [x for x in subs if x not in gia] if subs else ([] if esistenti else [None])
        rif = voce["rif"].strip()
        if nuovi:
            ops.append({"id": f"catasto+{rif}", "tipo": "aggiungi_catasto", "rif": rif, "belfiore": bel, "comune_id": comune.id,
                        "foglio": str(fg), "particella": num, "subalterni": nuovi,
                        "testo": f"Catasto: nuov{'a riga' if len(nuovi) == 1 else 'e righe'} {testo}"
                                 + (f" sub {', '.join(nuovi)}" if nuovi != [None] else " (senza subalterno)")})  # fmt: skip
        elif esistenti:
            avvisi.append(f"{testo}: già nella tabella catasto della sede")
        if geo is None:
            avvisi.append(f"{testo}: geometria mancante, la particella non si disegna finché il giro notturno non la legge")
        ops.append({"id": f"mappa+{rif}", "tipo": "includi", "rif": rif, "belfiore": bel, "sezione": sez, "foglio": fg,
                    "numero": num, "geometria": geo, "testo": f"Mappa: {testo} nel contorno della sede"})  # fmt: skip
    for voce in togli:
        try:
            if voce.get("rif"):
                bel, sez, fg, num = identifica.valida_rif(voce["rif"])
                rif = voce["rif"].strip()
            else:
                bel = str(voce.get("belfiore") or "").upper()
                fg, num, sez = contorni.normalizza_foglio(voce.get("foglio")), contorni.normalizza_numero(voce.get("numero")), ""
                if fg is None or not num:
                    raise ValueError("foglio e numero mancanti")
                rif = f"{bel}_{fg:04d}__.{num}" if len(bel) == 4 else ""
        except (ValueError, TypeError) as e:
            avvisi.append(f"{voce}: {e}")
            continue
        testo = _testo_particella(bel, fg, num, tab)
        righe = identifica.righe_della_particella(unita, s, comuni, tab, bel, fg, num)
        if righe:
            subs = ", ".join(sorted({u.subalterno for u in righe if u.subalterno})) or "senza subalterno"
            ops.append({"id": f"chiudi-{rif or f'{fg}/{num}'}", "tipo": "chiudi_catasto", "righe": [u.id for u in righe],
                        "testo": f"Catasto: chiudi {len(righe)} {'riga' if len(righe) == 1 else 'righe'} di {testo} ({subs})"})  # fmt: skip
        if rif:
            ops.append({"id": f"mappa-{rif}", "tipo": "escludi", "rif": rif, "belfiore": bel, "sezione": sez, "foglio": fg,
                        "numero": num, "testo": f"Mappa: {testo} fuori dal contorno della sede"})  # fmt: skip
    p = corpo.get("punto")
    if isinstance(p, dict) and p.get("lat") is not None:
        try:
            plat, plon = round(float(p["lat"]), 6), round(float(p["lon"]), 6)
            if not (35 <= plat <= 48 and 6 <= plon <= 19):
                raise ValueError("punto fuori dall'Italia")
            ops.append({"id": "punto", "tipo": "punto", "lat": plat, "lon": plon,
                        "testo": f"Sede: punto spostato a {plat:.6f}, {plon:.6f}"})
        except (ValueError, TypeError, KeyError) as e:
            avvisi.append(f"Punto della sede: {e}")
    return s, ops, avvisi


def _pubblica_operazione(o: dict) -> dict:
    return {k: v for k, v in o.items() if k in ("id", "tipo", "testo")}


@bp.post("/identifica/anteprima")
@identifica_mostra
async def identifica_anteprima():
    """Operazioni che la conferma farebbe (con le caselle) e avvisi; non scrive nulla."""
    s, ops, avvisi = await _operazioni_identifica(request.get_json(silent=True) or {})
    return {"sede": {"id": s.id, "codice": s.codice, "denominazione": s.denominazione},
            "operazioni": [_pubblica_operazione(o) for o in ops], "avvisi": avvisi}


@bp.post("/identifica/conferma")
@identifica_usa
async def identifica_conferma():
    """Esegue le operazioni scelte nell'anteprima (`scelte`: id; senza: tutte), con le visure delle
    particelle aggiunte se `visure` è vero, e ricalcola subito il contorno della sede."""
    corpo = request.get_json(silent=True) or {}
    sa = await _sessione_identifica_obbligatoria()
    s, ops, avvisi = await _operazioni_identifica(corpo)
    scelte = corpo.get("scelte")
    if scelte is not None:
        ops = [o for o in ops if o["id"] in set(scelte)]
    if not ops:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nessuna operazione scelta")
    chi = utente().username
    fatto = {"righe_create": 0, "righe_chiuse": 0, "incluse": 0, "escluse": 0, "punto": False}
    uuid_per_rif: dict[str, list[str]] = {}
    aggiunte: list[tuple[int, str, str]] = []  # (comune_id, foglio, particella) per le visure
    adesso = datetime.now().replace(microsecond=0)
    for o in ops:
        if o["tipo"] == "aggiungi_catasto":
            for sub in o["subalterni"]:
                nuovo = await scrittura.inserisci(db_dati(), Catasto, chi, {
                    "sede_id": s.id, "comune_catastale_id": o["comune_id"], "foglio": o["foglio"],
                    "particella": o["particella"], "subalterno": sub, "principale": False})  # fmt: skip
                u = await scrittura.leggi(db_dati(), Catasto, nuovo)
                if u is not None and getattr(u, "uuid", None):
                    uuid_per_rif.setdefault(o["rif"], []).append(u.uuid)
                fatto["righe_create"] += 1
            aggiunte.append((o["comune_id"], o["foglio"], o["particella"]))
        elif o["tipo"] == "chiudi_catasto":
            for u in await _per_id("catasto", set(o["righe"])):
                if u.sede_id == s.id and u.valido_al is None:
                    scrittura.chiudi(u, chi)
                    fatto["righe_chiuse"] += 1
        elif o["tipo"] == "punto":
            await scrittura.aggiorna_campi(db_dati(), Sede, s.id, chi, {"latitudine": o["lat"], "longitudine": o["lon"]})
            fatto["punto"] = True
    for o in ops:
        if o["tipo"] not in ("includi", "escludi"):
            continue
        r = (await sa.scalars(select(CatastoMappa).where(CatastoMappa.ente_id == ente_id(), CatastoMappa.sede_id == s.id,
                                                         CatastoMappa.rif == o["rif"]))).first()  # fmt: skip
        if r is None:
            r = CatastoMappa(ente_id=ente_id(), sede_id=s.id, rif=o["rif"])
            sa.add(r)
        r.belfiore, r.sezione, r.foglio, r.numero = o["belfiore"], o.get("sezione") or None, int(o["foglio"]), str(o["numero"])
        r.stato = "inclusa" if o["tipo"] == "includi" else "esclusa"
        if o["tipo"] == "includi" and o.get("geometria"):
            r.geometria, r.geometria_il = o["geometria"], adesso
        if o["rif"] in uuid_per_rif:
            r.catasto_uuid = list(dict.fromkeys((r.catasto_uuid or []) + uuid_per_rif[o["rif"]]))
        r.utente_id, r.utente = utente().id, chi
        fatto["incluse" if o["tipo"] == "includi" else "escluse"] += 1
    audit(db(), utente(), "identifica", f"sede:{s.id}", "CONFERMA",
          {"sede": s.codice, "operazioni": [o["id"] for o in ops], **fatto})  # fmt: skip
    await _commit(db_dati(), sa)
    # visure delle particelle aggiunte (con il permesso «Usa» su Visure)
    visure: dict[str, Any] = {"richieste": 0, "errori": []}
    if corpo.get("visure") and aggiunte:
        try:
            from auth.gruppi import verifica_voce

            await verifica_voce("patrimonio.visure", "usa")
            client = _client_visure()
        except ErroreApi as e:
            visure["errori"].append(f"Visure non richieste: {e.detail}")
        else:
            create: list = []
            comuni = await _comuni_per_id()
            try:
                for cid, fg, pt in dict.fromkeys(aggiunte):
                    await _accoda_visura(client, s, comuni.get(cid), fg, pt, "attuale", None, create, visure["errori"])
            finally:
                await client.chiudi()
            await db().commit()
            visure["richieste"] = len(create)
    # contorno ricalcolato subito (niente attesa del giro notturno)
    contorno, errore_contorno = None, None
    dati = await identifica.ingressi(db_dati(), sa, [s.id], impostazioni().archivio_dir, ente_id())
    x = dati.get(s.id)
    if x is not None and x.lat is not None and contorni.wfs():
        try:
            async with httpx.AsyncClient(timeout=40, follow_redirects=True,
                                         headers={"User-Agent": mappa.AGENTE}) as c:  # fmt: skip
                contorno = await contorni.contorno(c, x.lat, x.lon, x.rif, x.identificate)
            contorni.scrivi_cache(contorni.cartella(impostazioni().archivio_dir), s.id, x.chiave, contorno)
        except (httpx.HTTPError, ValueError, ET.ParseError) as e:
            errore_contorno = _motivo(e)
    return {"fatto": fatto, "visure": visure, "avvisi": avvisi, "contorno": contorno, "errore_contorno": errore_contorno}


# --------------------------------------------------------------------------- visure

def _client_visure() -> ClientVisure:
    try:
        return ClientVisure()
    except ErroreVisure as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e


async def _cartella():
    return await archivio_catasto.cartella_catasto(db(), ente_id(), impostazioni().archivio_dir)


async def _comuni_per_id() -> dict[int, Comune]:
    q = await scrittura.seleziona(db_dati(), Comune, anche_chiusi=True)
    return {c.id: c for c in (await db_dati().scalars(q)).all()}


async def _unita_valide(sede_ids: set[int] | None = None) -> list[Catasto]:
    q = await scrittura.seleziona(db_dati(), Catasto)
    if sede_ids is not None:
        q = q.where(Catasto.sede_id.in_(sede_ids))
    return list((await db_dati().scalars(q.order_by(Catasto.id))).all())


def _particelle(unita: list[Catasto], sede: Sede) -> list[tuple[int | None, str, str]]:
    """(comune catastale, foglio, particella) delle unità di una sede, senza doppioni."""
    coppie: list[tuple[int | None, str, str]] = []
    for u in unita:
        if u.sede_id == sede.id:
            k = (u.comune_catastale_id or sede.comune_id, u.foglio, u.particella)
            if k not in coppie:
                coppie.append(k)
    return coppie


# Registro delle visure (06/12/2026, progettazione/aura_sicurezza.md): ogni richiesta al servizio
# visure (che accede a SISTER con l'utenza dell'ente) lascia una riga nel registro delle attività
# (audit_log, entita "visura"): chi, quando, quale immobile, esito. A differenza della tabella
# `visure`, modificabile dalla griglia, il registro non si cambia dall'applicazione.
ENTITA_REGISTRO = "visura"


def _registra_visura(azione: str, rif: str, v: Visura | None = None, **altro: Any) -> None:
    """azione: RICHIESTA (accodata a visura-api), RIFIUTATA (non accodata), COMPLETATA, ERRORE."""
    dettaglio = {k: getattr(v, k) for k in ("sede_id", "tipo", "catasto", "provincia", "comune", "sezione", "foglio",
                                            "particella", "subalterno", "richiesta_id")} if v is not None else {}  # fmt: skip
    dettaglio |= {k: x for k, x in altro.items() if x is not None}
    audit(db(), utente(), ENTITA_REGISTRO, rif, azione, dettaglio)


@bp.get("/visure/registro")
@scrittura_
async def visure_registro():
    """Registro delle visure richieste (più recenti prima): chi, quando, immobile, esito.
    Filtri: `dal` (AAAA-MM-GG), `limite` (massimo 1000)."""
    from common.models import AuditLog, User

    limite = min(max(int(request.args.get("limite") or 200), 1), 1000)
    q = (select(AuditLog, User.username, User.nome_completo)
         .outerjoin(User, User.id == AuditLog.user_id)
         .where(AuditLog.ente_id == ente_id(), AuditLog.entita == ENTITA_REGISTRO))  # fmt: skip
    if dal := request.args.get("dal"):
        try:
            q = q.where(AuditLog.created_at >= datetime.fromisoformat(dal))
        except ValueError as e:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Data non valida: AAAA-MM-GG") from e
    righe = (await db().execute(q.order_by(AuditLog.id.desc()).limit(limite))).all()
    return {"registro": [{
        "quando": a.created_at.isoformat(timespec="seconds") if a.created_at else None,
        "utente": username, "nome": nome, "esito": a.azione, "richiesta": a.entita_id, **(a.dettaglio or {}),
    } for a, username, nome in righe]}  # fmt: skip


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
    """Sedi da visurare (filtri: f.ambito_id, f.comune_id, f.dismessa, f.tipo), con le particelle
    della tabella catasto e la data dell'ultima visura scaricata; dal 19/12/2026 (visure da SISTER,
    aura_visure_sister.md) anche ambito (id e numero), righe catasto valide e data dell'ultimo file
    archiviato per tipo di documento (`visure_documenti`)."""
    from routers.patrimonio_visure import ultimi_documenti

    presenti = await _presenti("sedi")
    sedi = (await db_dati().scalars((await _query("sedi", presenti=presenti)).order_by(Sede.codice))).all()
    etichette = await _etichette("sedi", sedi, presenti)
    unita = await _unita_valide({s.id for s in sedi})
    ambiti = {a.id: a for a in await _per_id("ambiti", {s.ambito_id for s in sedi})}
    ultime = dict((await db().execute(
        select(Visura.sede_id, func.max(Visura.scaricata_il)).where(Visura.ente_id == ente_id(), Visura.sede_id.is_not(None))
        .group_by(Visura.sede_id))).all())  # fmt: skip
    documenti = ultimi_documenti((await db().execute(
        select(VisuraDocumento.sede_id, VisuraDocumento.documento, func.max(VisuraDocumento.scaricato_il))
        .where(VisuraDocumento.ente_id == ente_id(), VisuraDocumento.sede_id.is_not(None), VisuraDocumento.esito == "ok")
        .group_by(VisuraDocumento.sede_id, VisuraDocumento.documento))).all())  # fmt: skip
    righe: dict[int, int] = {}
    for u in unita:
        righe[u.sede_id] = righe.get(u.sede_id, 0) + 1
    return {"sedi": [{
        "id": s.id, "codice": s.codice, "etichetta": tabelle.etichetta("sedi", s), "dismessa": s.dismessa, "in_costruzione": IC.segnata(s),
        "dismesso": s.dismessa, "tipo": s.tipo, "tipologia": s.tipo,
        "comune": etichette["comune_id"].get(str(s.comune_id)), "ambito": etichette["ambito_id"].get(str(s.ambito_id)),
        "ambito_id": s.ambito_id, "ambito_numero": ambiti[s.ambito_id].numero if s.ambito_id in ambiti else None,
        "particelle": [f"{fg}/{pt}" for _c, fg, pt in _particelle(unita, s)],
        "righe_catasto": righe.get(s.id, 0),
        "ultima_visura": tabelle.serializza(ultime.get(s.id)),
        "ultimi_documenti": documenti.get(s.id, {}),
    } for s in sedi]}  # fmt: skip


@bp.post("/visure/scarica")
@scrittura_
async def visure_scarica():
    """Accoda a visura-api le visure delle sedi scelte: {"tipo": "attuale"|"storica",
    "sede_ids": [...], "catasto": "F"|"T"|null}. Una richiesta per particella della tabella
    catasto (e per catasto)."""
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
    richiede_ente_dati()
    sedi = await _per_id("sedi", set(ids))
    comuni = await _comuni_per_id()
    unita = await _unita_valide({s.id for s in sedi})
    create, errori = [], []
    client = _client_visure()
    try:
        for s in sedi:
            nome = tabelle.etichetta("sedi", s)
            particelle = _particelle(unita, s)
            if not particelle:
                errori.append(f"{nome}: nessuna unità catastale (foglio e particella) nella tabella catasto")
                continue
            for comune_id, foglio, particella in particelle:
                await _accoda_visura(client, s, comuni.get(comune_id), foglio, particella, tipo, catasto, create, errori)
    finally:
        await client.chiudi()
    await db().commit()
    return {"richieste": [tabelle.riga(v) for v in create], "errori": errori}


async def _accoda_visura(client: ClientVisure, s: Sede, comune: Comune | None, foglio: str, particella: str, tipo: str,
                         catasto: str | None, create: list, errori: list) -> None:
    """Una particella a visura-api (una richiesta per catasto), con la riga in `visure` e il registro."""
    nome = tabelle.etichetta("sedi", s)
    provincia = PROVINCE.get((comune.provincia or "").upper()) if comune else None
    if comune is None or not provincia:
        errori.append(f"{nome} fg {foglio} part {particella}: manca il comune catastale o la sua provincia")
        return
    try:
        richieste = await client.richiedi(
            provincia=provincia, comune=comune.denominazione, foglio=foglio, particella=particella,
            sezione=None, tipo_catasto=catasto or ("T" if s.tipo == "terreno" else None),
            storica=tipo == "storica",
        )  # fmt: skip
    except NonSupportato as e:
        raise ErroreApi(HTTPStatus.NOT_IMPLEMENTED, str(e)) from e
    except ErroreVisure as e:
        errori.append(f"{nome} fg {foglio} part {particella}: {e}")
        _registra_visura("RIFIUTATA", f"sede:{s.id}", None, sede_id=s.id, tipo=tipo, catasto=catasto,
                         provincia=provincia, comune=comune.denominazione, foglio=foglio,
                         particella=particella, errore=str(e)[:500])  # fmt: skip
        return
    for rid in richieste:
        cat = catasto or ("T" if "_T_" in rid else "F" if "_F_" in rid else None)
        v = Visura(ente_id=ente_id(), sede_id=s.id, tipo=tipo, catasto=cat, provincia=provincia,
                   comune=comune.denominazione, foglio=foglio, particella=particella,
                   stato="in_coda", richiesta_id=rid, utente_id=utente().id,
                   extra={"comune_id": comune.id, "codice_istat": comune.codice_istat})  # fmt: skip
        db().add(v)
        create.append(v)
        _registra_visura("RICHIESTA", rid, v)


@bp.post("/visure/aggiorna")
@scrittura_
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
                    "richiesta": {"provincia": v.provincia, "comune": v.comune, "sezione": v.sezione, "foglio": v.foglio,
                                  "particella": v.particella, "catasto": v.catasto, "storica": v.tipo == "storica",
                                  "sede_id": v.sede_id, **(v.extra or {})},
                    "risposta": esito, "scaricata_il": adesso.isoformat(timespec="seconds"),
                }, ensure_ascii=False, indent=1).encode()  # fmt: skip
                relativo = archivio_catasto.nome_file(v.comune or "", v.foglio or "", v.particella or "", v.subalterno,
                                                      v.catasto, v.tipo, "json", adesso)  # fmt: skip
                percorso, impronta = archivio_catasto.salva(cartella, relativo, contenuto)
                v.percorso, v.impronta, v.formato = str(percorso.relative_to(cartella)), impronta, "json"
                v.stato, v.scaricata_il, v.data_visura = "scaricata", adesso, adesso.date()
                v.unita_lette = len(unita_da_risposta(esito))
                completate += 1
                _registra_visura("COMPLETATA", v.richiesta_id, v, unita_lette=v.unita_lette, file=v.percorso)
            elif esito.get("status") == "error":
                v.stato, v.errore = "errore", str(esito.get("error") or "errore di visura-api")[:2000]
                errori += 1
                _registra_visura("ERRORE", v.richiesta_id, v, errore=v.errore[:500])
    await db().commit()
    restano = sum(1 for v in in_coda if v.stato == "in_coda")
    return {"completate": completate, "errori": errori, "in_coda": restano, "visure": [tabelle.riga(v) for v in in_coda]}


async def _esistenti_catasto() -> tuple[list[dict[str, Any]], dict[int, CatastoVisura], dict[str, int]]:
    """Unità valide della tabella catasto con i dati dell'ultima visura (catasto_visure), in
    forma confrontabile; dettagli per id dell'unità; {comune normalizzato: id del comune}."""
    comuni = await _comuni_per_id()
    unita = await _unita_valide()
    sedi = {s.id: s for s in await _per_id("sedi", {u.sede_id for u in unita})}
    dettagli = {d.catasto_id: d for d in (await db().scalars(
        select(CatastoVisura).where(CatastoVisura.ente_id == ente_id()))).all()}  # fmt: skip
    esistenti = []
    for u in unita:
        d = dettagli.get(u.id)
        sede = sedi.get(u.sede_id)
        comune = comuni.get(u.comune_catastale_id or (sede.comune_id if sede else None))
        e = {"id": u.id, "uuid": u.uuid, "sede_id": u.sede_id,
             "comune": (d.comune if d and d.comune else None) or (comune.denominazione if comune else None),
             "sezione": (d.sezione if d else None) or "", "foglio": u.foglio, "particella": u.particella,
             "subalterno": u.subalterno or "", "categoria": u.categoria,
             "superficie_catastale": float(u.superficie_catastale_mq) if u.superficie_catastale_mq is not None else None,
             "fonte": d.fonte if d else None, "soppressa": bool(d and d.soppressa)}  # fmt: skip
        for c in allinea.CAMPI_DETTAGLIO:
            e[c] = getattr(d, "tipo_catasto" if c == "catasto" else c) if d else None
        esistenti.append(e)
    per_nome = {tabelle.norma_comune(c.denominazione): c.id for c in comuni.values()}
    return esistenti, dettagli, per_nome


async def _anteprima_allineamento():
    richiede_ente_dati()
    cartella = await _cartella()
    files = allinea.leggi_cartella(cartella, _letture_visure)
    for f in files:
        if f.impronta and f.esito in ("letta", "non_riconosciuta", "senza_testo"):
            _letture_visure[f.impronta] = f
    scelte = allinea.unifica(files)
    esistenti, dettagli, comuni = await _esistenti_catasto()
    indice = allinea.indice_particelle(esistenti)
    visure = (await db().scalars(select(Visura).where(Visura.ente_id == ente_id(), Visura.percorso.is_not(None)))).all()
    sede_per_file = {v.percorso: v.sede_id for v in visure if v.sede_id}
    anteprima = allinea.confronta(scelte, esistenti, indice, sede_per_file)
    return cartella, files, scelte, anteprima, visure, dettagli, comuni


@bp.post("/visure/allinea/anteprima")
@scrittura_
async def allinea_anteprima():
    """Legge le visure della cartella e mostra le differenze con la tabella catasto."""
    cartella, files, _scelte, anteprima, *_ = await _anteprima_allineamento()
    senza_sede = sum(1 for n in anteprima["nuove"] if not n["sede_id"])
    return {
        "cartella": str(cartella),
        "files": [f.vista() for f in files],
        "conteggi": {k: (len(v) if isinstance(v, list) else v) for k, v in anteprima.items()} | {"senza_sede": senza_sede},
        **{k: (v[:MAX_ANTEPRIMA] if isinstance(v, list) else v) for k, v in anteprima.items()},
    }


def _dettaglio_da_unita(d: CatastoVisura, u: dict[str, Any], f: allinea.FileLetto, visura_id: int | None) -> None:
    for c in allinea.CAMPI_DETTAGLIO:
        if c == "catasto":
            d.tipo_catasto = u.get("catasto")
        else:
            setattr(d, c, u.get(c))
    d.comune, d.sezione = u.get("comune"), u.get("sezione") or None
    d.fonte, d.visura_id, d.data_visura, d.soppressa = _fonte(f), visura_id, u.get("data_visura"), False


@bp.post("/visure/allinea/conferma")
@scrittura_
async def allinea_conferma():
    """Applica le voci scelte dell'anteprima: {"nuove": [chiavi] | "tutte", "modificate": ...,
    "da_sopprimere": ...}. L'anteprima si ricalcola: si applica solo ciò che è ancora valido.
    Nuove unità: righe della tabella catasto (origine "aura"); modificate: categoria e superficie
    nella tabella reale, il resto in catasto_visure; da sopprimere: valido_al chiuso."""
    corpo = request.get_json(silent=True) or {}
    _cartella_, files, scelte, anteprima, visure, dettagli, comuni = await _anteprima_allineamento()
    nb, aura, chi = db_dati(), db(), utente().username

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
            aura.add(v)
            per_impronta[f.impronta] = v
        v.stato, v.allineata_il, v.unita_lette = "allineata", adesso, len(f.unita)
        visura_di[f.percorso] = v
    await aura.flush()

    applicate = {"nuove": 0, "modificate": 0, "da_sopprimere": 0}
    saltate: list[str] = []
    scelte_nuove = scelte_di("nuove")
    for n in anteprima["nuove"]:
        if n["chiave"] not in scelte_nuove:
            continue
        u, f = scelte[n["chiave"]]
        if not n["sede_id"]:
            saltate.append(f"{u.get('comune')} fg {u['foglio']} part {u['particella']}: sede non riconosciuta")
            continue
        campi = {"sede_id": n["sede_id"], "comune_catastale_id": comuni.get(tabelle.norma_comune(u.get("comune"))),
                 "foglio": str(u["foglio"])[:10], "particella": str(u["particella"])[:10],
                 "subalterno": (str(u["subalterno"])[:10] or None) if u.get("subalterno") else None,
                 "categoria": (u.get("categoria") or None) and str(u["categoria"])[:10],
                 "superficie_catastale_mq": tabelle.converti("catasto", "superficie_catastale_mq", u.get("superficie_catastale")),
                 "principale": False, "note": f"Da visura: {f.percorso}"}  # fmt: skip
        nuovo_id = await scrittura.inserisci(nb, Catasto, chi, campi)
        riga = await scrittura.leggi(nb, Catasto, nuovo_id)
        d = CatastoVisura(ente_id=ente_id(), catasto_id=nuovo_id, catasto_uuid=riga.uuid)
        _dettaglio_da_unita(d, u, f, visura_di[f.percorso].id)
        aura.add(d)
        applicate["nuove"] += 1
    scelte_mod = scelte_di("modificate")
    for m in anteprima["modificate"]:
        if m["chiave"] not in scelte_mod:
            continue
        u, f = scelte[m["chiave"]]
        o = await _oggetto("catasto", m["id"])
        cambiate = False
        for campo, colonna in allinea.CAMPI_REALI.items():
            if campo in m["differenze"]:
                setattr(o, colonna, tabelle.converti("catasto", colonna, u.get(campo)))
                cambiate = True
        if cambiate:
            scrittura.segna_modifica(o, chi)
        d = dettagli.get(o.id) or CatastoVisura(ente_id=ente_id(), catasto_id=o.id, catasto_uuid=o.uuid)
        if d.id is None:
            aura.add(d)
        _dettaglio_da_unita(d, u, f, visura_di[f.percorso].id)
        applicate["modificate"] += 1
    scelte_sop = scelte_di("da_sopprimere")
    for s in anteprima["da_sopprimere"]:
        if s["chiave"] in scelte_sop:
            o = await _oggetto("catasto", s["id"])
            scrittura.chiudi(o, chi)
            if (d := dettagli.get(o.id)) is not None:
                d.soppressa = True
            applicate["da_sopprimere"] += 1
    await _commit(nb, aura)
    return {"applicate": applicate, "visure_registrate": len(visura_di), "saltate": saltate}


def _fonte(f: allinea.FileLetto) -> str:
    return "visura_pdf" if f.formato == "pdf" else "visura_api"


# --------------------------------------------------------------------------- CRUD generico

def _non_modificabile(tabella: str) -> None:
    if tabella in TABELLE_SOLA_LETTURA:
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Tabella di sola lettura: la scrive l'allineamento delle visure")


async def _valida(tabella: str, campi: dict[str, Any], errori: list[dict], dove: dict[str, Any],
                  presenti: set[str] | None, *, nuova: bool) -> dict[str, Any]:  # fmt: skip
    """Valori convertiti e controllati (colonne modificabili, tipi, vincoli CHECK, riferimenti
    esistenti); gli errori si aggiungono a `errori` con riga e colonna."""
    modificabili = tabelle.campi_modificabili(tabella, presenti, nuova=nuova)
    descr = {c["campo"]: c for c in tabelle.descrivi(tabella, presenti)}
    valori: dict[str, Any] = {}
    for campo, valore in campi.items():
        if campo not in modificabili:
            etichetta = descr.get(campo, {}).get("etichetta", campo)
            errori.append({**dove, "campo": campo, "messaggio": f"La colonna «{etichetta}» non si modifica"})
            continue
        try:
            v = tabelle.converti(tabella, campo, valore)
        except ValoreNonValido as e:
            errori.append({**dove, "campo": campo, "messaggio": str(e)})
            continue
        if v is not None and descr[campo]["tipo"] == "rif":
            if not await _per_id(descr[campo]["rif"], {v}):
                errori.append({**dove, "campo": campo, "messaggio": f"{descr[campo]['etichetta']}: elemento {v} inesistente"})
                continue
        colonna = MODELLI[tabella].__table__.columns[campo]
        if v is None and not colonna.nullable and colonna.default is not None:
            continue  # cella vuota in una colonna con valore predefinito (dismessa...): resta quello
        if v is None and descr[campo]["obbligatoria"]:
            errori.append({**dove, "campo": campo, "messaggio": f"{descr[campo]['etichetta']}: obbligatorio"})
            continue
        valori[campo] = v
    if nuova:
        mancanti = [c["etichetta"] for c in descr.values() if c["obbligatoria"] and valori.get(c["campo"]) in (None, "")]
        if not any(e for e in errori if {k: e.get(k) for k in dove} == dove):
            errori += [{**dove, "campo": None, "messaggio": f"{m}: obbligatorio"} for m in mancanti]
    return valori


async def _utente_esistente(valore: str | None, o) -> None:
    """L'utente di un ruolo si sceglie fra quelli di AURA: con un nome sbagliato il RTA non potrebbe firmare. Un valore già
    scritto prima resta valido finché non cambia."""
    if not valore or (o is not None and o.utente == valore):
        return
    cercato = valore.strip().lower()
    if await db().scalar(select(User.id).where(User.ente_id == ente_id(), or_(func.lower(User.username) == cercato, func.lower(User.email) == cercato)).limit(1)) is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                        f"«{valore}» non è un utente di AURA: scegli dall'elenco. Chi non c'è deve prima entrare una volta in AURA")  # fmt: skip


async def _regole_pi(tabella: str, valori: dict[str, Any], o) -> dict[str, Any]:
    """Prevenzione incendi (21/12/2026): numero e prossimo rinnovo dell'attività della sede, una sola attività per
    tipo nella sede, sottoclasse e categoria della pratica (common/prevenzione_incendi/attivita.py)."""
    try:
        if tabella in ("sedi", "padiglioni"):
            return IC.controlla(valori, o)
        if tabella == "sedi_attivita_pi":
            return await PIA.prepara_attivita_sede(db_dati(), valori, o)
        if tabella == "pi_pratiche" and o is None:
            return await PIA.prepara_pratica(db_dati(), valori)
        if tabella in STRATEGIA:
            if PIR.riservato(tabella, valori, o) and not utente().ha_ruolo(Ruolo.ADMIN):
                raise ErroreApi(HTTPStatus.FORBIDDEN, PIR.RISERVATO)
            if tabella == "pi_gruppo":
                await _utente_esistente(valori.get("utente"), o)
            return await PIS.prepara(db_dati(), tabella, valori, o)
        if tabella in REGISTRI_MT and REGISTRI_MT[tabella].prepara is not None:
            return await REGISTRI_MT[tabella].prepara(db_dati(), valori, o)
        if tabella in REGISTRI:
            return await _registro(tabella).prepara(db_dati(), tabella, valori, o)
    except (PIA.RegolaViolata, RegolaRegistro, EN.RegolaViolata, IC.RegolaViolata) as e:
        raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e
    return valori


def _registra_costruzione(tabella: str, id_: int, prima: bool, dopo: bool, fine: Any = None) -> None:
    """Il segno «in costruzione» messo o tolto resta nel registro delle attività: da quel momento la sede (o il padiglione) esce dalle
    rendicontazioni o ci rientra."""
    if prima != dopo:
        audit(db(), utente(), tabella, str(id_), "IN_COSTRUZIONE" if dopo else "FINE_COSTRUZIONE",
              {"in_costruzione": dopo, **({IC.FINE: tabelle.serializza(fine)} if fine else {})})  # fmt: skip


def _sessioni(tabella: str) -> tuple:
    """Sessioni da salvare insieme: per sedi e padiglioni anche quella di AURA, che ha il registro delle attività."""
    return (_sessione(tabella), db()) if tabella in ("sedi", "padiglioni") else (_sessione(tabella),)


async def _dopo_registro(tabella: str, id_: int, eliminata: Any = None) -> None:
    """Registri della manutenzione: dopo il salvataggio (o l'eliminazione) aggiorna la riga padre, es. la prossima
    verifica dell'impianto (Tabella.dopo, Tabella.dopo_elimina)."""
    t = REGISTRI_MT.get(tabella)
    if t is None:
        return
    await db_dati().flush()
    try:
        if eliminata is not None:
            if t.dopo_elimina is not None:
                await t.dopo_elimina(db_dati(), eliminata)
        else:
            if t.dopo is not None:
                await t.dopo(db_dati(), await _oggetto(tabella, id_))
            if t.attesi:
                await documenti_mt.aggiorna_documenti(db_dati(), t, await _oggetto(tabella, id_))
    except RegolaRegistro as e:
        raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e


async def _dopo(tabella: str, o, prima: dict[str, Any] | None = None) -> None:
    """Effetti di una riga salvata o eliminata ([prima]: la pratica com'era): regole di Energia e Affitti, attività soggetta."""
    if tabella in REGISTRI:
        await _registro(tabella).dopo(db_dati(), tabella, o)
    elif tabella == "pi_pratiche":
        try:
            if prima is not None:
                await db_dati().flush()
                await PIA.ricalcola_da_pratiche(db_dati(), prima)
            if o.valido_al is None and (prima is None or prima["sede_attivita_id"] != o.sede_attivita_id):
                await PIA.dopo_pratica(db_dati(), PIA.foto_pratica(o))
        except PIA.RegolaViolata as e:
            await db_dati().rollback()
            raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e


async def _crea_con_regole(tabella: str, valori: dict[str, Any]) -> int:
    """Riga nuova (scheda, griglia o foglio) con le regole della sua area. I registri della manutenzione: poi [_dopo_registro]."""
    valori = await _regole_pi(tabella, valori, None)
    nuovo_id = await _crea(tabella, valori)
    if tabella in ("sedi", "padiglioni"):
        _registra_costruzione(tabella, nuovo_id, False, IC.segnata(valori), valori.get(IC.FINE))
    if tabella in REGISTRI or tabella == "pi_pratiche":
        await _dopo(tabella, await _oggetto(tabella, nuovo_id))
    return nuovo_id


async def _modifica_con_regole(tabella: str, o, valori: dict[str, Any]) -> None:
    prima = PIA.foto_pratica(o) if tabella == "pi_pratiche" else None
    era = tabella in ("sedi", "padiglioni") and IC.segnata(o)
    _modifica(tabella, o, await _regole_pi(tabella, valori, o))
    if tabella in ("sedi", "padiglioni"):
        _registra_costruzione(tabella, o.id, era, IC.segnata(o), valori.get(IC.FINE))
    await _dopo(tabella, o, prima)


async def _crea(tabella: str, valori: dict[str, Any]):
    """Nuova riga: nelle tabelle dei dati con origine "aura" e le sole colonne presenti; in AURA con l'ente."""
    m = MODELLI[tabella]
    if tabella_dei_dati(tabella):
        nuovo_id = await scrittura.inserisci(db_dati(), m, utente().username, valori)
        return nuovo_id
    o = m(ente_id=ente_id(), **valori)
    db().add(o)
    await db().flush()
    return o.id


def _modifica(tabella: str, o, valori: dict[str, Any]) -> None:
    for campo, v in valori.items():
        setattr(o, campo, v)
    if tabella_dei_dati(tabella) and valori:
        scrittura.segna_modifica(o, utente().username)


async def _elimina(tabella: str, o) -> None:
    """Tabelle dei dati: non si cancella mai una riga, si chiude la validità. Tabelle di AURA: si cancella."""
    if tabella_dei_dati(tabella):
        scrittura.chiudi(o, utente().username)
    else:
        await db().delete(o)


async def _elimina_con_regole(tabella: str, o) -> None:
    if tabella in STRATEGIA:
        try:
            await PIR.prima_di_eliminare(db_dati(), tabella, o)
        except PIA.RegolaViolata as e:
            await db_dati().rollback()
            raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e
    if tabella in GESTIONE and (controlla := getattr(_registro(tabella), "prima_di_eliminare", None)) is not None:
        try:
            await controlla(db_dati(), tabella, o)
        except EN.RegolaViolata as e:
            await db_dati().rollback()
            raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e
    prima = PIA.foto_pratica(o) if tabella == "pi_pratiche" else None
    await _elimina(tabella, o)
    if prima is not None:
        await _dopo(tabella, o, prima)


def _rifiuta(errori: list[dict]) -> None:
    if errori:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, {
            "messaggio": "; ".join(e["messaggio"] for e in errori[:5]) + (" …" if len(errori) > 5 else ""),
            "errori": errori[:MAX_ANTEPRIMA],
        })  # fmt: skip


async def _rileggi(tabella: str, id_: int, presenti: set[str] | None):
    o = await _oggetto(tabella, id_)
    if tabella_dei_dati(tabella):
        await scrittura.ricarica(db_dati(), o)
    return tabelle.riga(o, presenti)


@bp.get(f"/<{TABELLE}:tabella>")
@lettura
async def elenco(tabella: str):
    """Righe di una tabella: pagina, per_pagina (max 1000), ordina, verso, q, f.<campo>,
    storico=1 (anche le righe chiuse con valido_al)."""
    try:
        pagina = max(1, int(request.args.get("pagina", 1)))
        per_pagina = min(PER_PAGINA_MAX, max(1, int(request.args.get("per_pagina", 200))))
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "pagina e per_pagina devono essere numeri") from e
    presenti = await _presenti(tabella)
    q = await _query(tabella, presenti=presenti)
    sessione = _sessione(tabella)
    totale = await scrittura.conta(sessione, q)
    try:
        q = tabelle.ordina(q, tabella, request.args.get("ordina"), request.args.get("verso"), presenti)
    except ValoreNonValido as e:
        raise _errore_valore(e) from e
    oggetti = (await sessione.scalars(q.offset((pagina - 1) * per_pagina).limit(per_pagina))).all()
    return {
        "righe": [tabelle.riga(o, presenti) for o in oggetti], "totale": totale or 0, "pagina": pagina,
        "per_pagina": per_pagina, "etichette": await _etichette(tabella, oggetti, presenti),
    }  # fmt: skip


@bp.get(f"/<{TABELLE}:tabella>/voci")
@lettura
async def voci(tabella: str):
    """id ed etichetta per i selettori e "Vai a scheda…" (q, f.<campo>, limite ≤ 5000)."""
    limite = min(5000, max(1, int(request.args.get("limite", 200) or 200)))
    presenti = await _presenti(tabella)
    q = tabelle.ordina(await _query(tabella, presenti=presenti), tabella, None, None, presenti).limit(limite)
    oggetti = (await _sessione(tabella).scalars(q)).all()
    if tabella == "pi_attivita":  # quelle in evidenza ripetute in cima (★), poi tutte
        return {"voci": tabelle.in_evidenza_prima(list(oggetti))}
    nomi = await _nomi(tabella, oggetti)
    return {"voci": [{"id": o.id, "etichetta": n} for o, n in zip(oggetti, nomi, strict=True)]}


async def _persone(elenco: str) -> list[tuple[str | None, str | None, str | None]]:
    """(valore da scrivere, nome, e-mail): il nome utente per gli utenti di AURA, il nome per le persone (RUP compresi)."""
    utenti = (await db().execute(select(User.username, User.nome_completo, User.email).where(
        User.ente_id == ente_id(), User.attivo.is_(True)))).all()  # fmt: skip
    if elenco == SUG.UTENTI:
        return [(u.username, u.nome_completo, u.email) for u in utenti]
    rup = (await db_dati().execute(select(Rup.nome, Rup.email).where(Rup.nome.is_not(None)))).all()
    return [*((r.nome, r.nome, r.email) for r in rup), *((u.nome_completo, u.nome_completo, u.email) for u in utenti)]


async def _noti(elenco: str | None, q: str) -> list[str]:
    """I nomi dell'elenco che contengono [q]."""
    def scelta(sessione, colonna, *condizioni):
        return sessione.scalars(select(colonna).where(colonna.contains(q, autoescape=True), *condizioni).order_by(colonna).limit(SUG.MASSIMO))

    if elenco == SUG.OPERATORI:
        return list(await scelta(db_dati(), Operatore.denominazione))
    if elenco == SUG.COMUNI:
        return list(await scelta(db_dati(), Comune.denominazione))
    if elenco == SUG.PROVINCE:
        return list(set(await scelta(db_dati(), Comune.provincia)))
    if elenco == SUG.STRUTTURE:
        return list(await scelta(db(), Struttura.descrizione, Struttura.ente_id == ente_id(), Struttura.attiva.is_(True)))
    return []


@bp.get(f"/<{TABELLE}:tabella>/suggerimenti/<campo>")
@scrittura_
async def suggerimenti(tabella: str, campo: str):
    """Completamento di una colonna di testo mentre si scrive ([q]): i nomi che AURA conosce e i valori già usati nella colonna."""
    q = (request.args.get("q") or "").strip()[:100]
    presenti = await _presenti(tabella)
    if campo not in {c["campo"] for c in tabelle.descrivi(tabella, presenti) if c["tipo"] == "testo" and not c["sola_lettura"]}:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Colonna senza completamento")
    elenco = SUG.elenco_di(tabella, campo)
    if elenco in SUG.DI_PERSONE:  # tutte anche senza testo, dal cognome; `etichette` è il nome da mostrare
        voci_, nomi = SUG.scegli_persone(q, await _persone(elenco))
        return {"voci": voci_, "etichette": {v: f"{n} ({v})" if elenco == SUG.UTENTI and n != v else n for v, n in nomi.items()}}
    if not q:
        return {"voci": []}
    colonna = MODELLI[tabella].__table__.columns[campo]
    usati = (await _query(tabella, con_filtri=False, presenti=presenti)).with_only_columns(colonna, maintain_column_froms=True)
    usati = usati.where(colonna.contains(q, autoescape=True)).order_by(None).distinct().limit(SUG.MASSIMO)
    return {"voci": SUG.unisci(q, await _noti(elenco, q), await _sessione(tabella).scalars(usati))}


MAX_CONTRATTI = 3000  # voci del selettore: i più recenti; la griglia cerca solo fra quelle ricevute


@bp.get("/contratti/voci")
@_controlla_lettura_contratti
async def voci_contratti():
    """id e nome dei contratti per la colonna «Contratto» delle tabelle di Prev. incendi: i contratti si vedono e si
    modificano nella loro voce, qui c'è solo la scelta."""
    richiede_ente_dati()
    m = SOLO_RIFERIMENTI["contratti"]
    q = (await scrittura.seleziona(db_dati(), m)).order_by(m.anno.desc(), m.codice.desc(), m.id.desc())
    for parola in (request.args.get("q") or "").split():
        q = q.where(m.codice.ilike(f"%{parola}%") | m.titolo.ilike(f"%{parola}%"))
    oggetti = (await db_dati().scalars(q.limit(MAX_CONTRATTI))).all()
    return {"voci": [{"id": o.id, "etichetta": tabelle.etichetta("contratti", o)} for o in oggetti]}


async def _collegati(tabella: str, o) -> dict[str, list[dict[str, Any]]]:
    async def elenco_di(t: str, campo: str, valore) -> list[dict[str, Any]]:
        m = MODELLI[t]
        if tabella_dei_dati(t):
            q = await scrittura.seleziona(db_dati(), m)
        else:
            q = select(m).where(m.ente_id == ente_id())
        q = tabelle.ordina(q.where(getattr(m, campo) == valore), t, None, None).limit(MAX_ANTEPRIMA)
        return [{"id": x.id, "etichetta": tabelle.etichetta(t, x)} for x in (await _sessione(t).scalars(q)).all()]

    if tabella == "ambiti":
        return {"comuni": await elenco_di("comuni", "ambito_id", o.id), "sedi": await elenco_di("sedi", "ambito_id", o.id)}
    if tabella == "comuni":
        return {"sedi": await elenco_di("sedi", "comune_id", o.id)}
    if tabella == "sedi":
        return {
            "padiglioni": await elenco_di("padiglioni", "sede_id", o.id),
            "catasto": await elenco_di("catasto", "sede_id", o.id),
            "visure": await elenco_di("visure", "sede_id", o.id),
        }
    if tabella == "catasto":
        return {"catasto_visure": await elenco_di("catasto_visure", "catasto_id", o.id)}
    return {}


@bp.get("/sedi/<int:id_>/superfici")
@lettura
async def superfici_sede(id_: int):
    """Tutte le superfici della sede presenti nel database, ciascuna con la definizione (scheda «Superfici»)."""
    await _presenti("sedi")
    o = await _oggetto("sedi", id_)

    async def vede(voce: str) -> bool:
        return await _permesso(voce) in ("mostra", "usa")

    return await SUP.leggi(db_dati(), o, vede)


@bp.get(f"/<{TABELLE}:tabella>/<int:id_>")
@lettura
async def scheda(tabella: str, id_: int):
    """Una riga, con i nomi dei riferimenti e gli elementi collegati (per la scheda singola)."""
    presenti = await _presenti(tabella)
    o = await _oggetto(tabella, id_)
    return {"riga": tabelle.riga(o, presenti), "etichetta": (await _nomi(tabella, [o]))[0],
            "etichette": await _etichette(tabella, [o], presenti), "collegati": await _collegati(tabella, o)}  # fmt: skip


@bp.post(f"/<{TABELLE}:tabella>")
@scrittura_
async def crea(tabella: str):
    _non_modificabile(tabella)
    presenti = await _presenti(tabella)
    campi = {k: v for k, v in (request.get_json(silent=True) or {}).items() if k != "id"}
    errori: list[dict] = []
    valori = await _valida(tabella, campi, errori, {}, presenti, nuova=True)
    _rifiuta(errori)
    try:
        nuovo_id = await _crea_con_regole(tabella, valori)
        await _dopo_registro(tabella, nuovo_id)
    except DBAPIError as e:
        await _sessione(tabella).rollback()
        raise ErroreApi(HTTPStatus.CONFLICT if "già usato" in messaggio_errore(e) else HTTPStatus.UNPROCESSABLE_ENTITY,
                        f"Il database ha rifiutato la riga: {messaggio_errore(e)}") from e  # fmt: skip
    await _commit(*_sessioni(tabella))
    return await _rileggi(tabella, nuovo_id, presenti), HTTPStatus.CREATED


@bp.route(f"/<{TABELLE}:tabella>/<int:id_>", methods=["PATCH", "PUT"])  # PUT: ApiClient dell'app non ha patch
@scrittura_
async def modifica(tabella: str, id_: int):
    _non_modificabile(tabella)
    presenti = await _presenti(tabella)
    o = await _oggetto(tabella, id_)
    errori: list[dict] = []
    campi = {k: v for k, v in (request.get_json(silent=True) or {}).items() if k != "id"}
    valori = await _valida(tabella, campi, errori, {"id": id_}, presenti, nuova=False)
    _rifiuta(errori)
    await _modifica_con_regole(tabella, o, valori)
    await _dopo_registro(tabella, id_)
    await _commit(*_sessioni(tabella))
    return await _rileggi(tabella, id_, presenti)


@bp.delete(f"/<{TABELLE}:tabella>/<int:id_>")
@scrittura_
async def elimina(tabella: str, id_: int):
    """Nelle tabelle dei dati la riga non si cancella: si chiude la validità (valido_al)."""
    _non_modificabile(tabella)
    o = await _oggetto(tabella, id_)
    await _elimina_con_regole(tabella, o)
    await _dopo_registro(tabella, id_, eliminata=o)
    await _commit(_sessione(tabella))
    return nessun_contenuto()


@bp.post(f"/<{TABELLE}:tabella>/blocco")
@scrittura_
async def blocco(tabella: str):
    """Modifiche della griglia, tutte o nessuna: {"modifiche": [{"id", "campi": {...}}],
    "nuove": [{...}], "elimina": [id, ...]}. Con errori risponde 422 con l'elenco (riga, campo)."""
    _non_modificabile(tabella)
    presenti = await _presenti(tabella)
    corpo = request.get_json(silent=True) or {}
    errori: list[dict] = []
    da_modificare: list[tuple[Any, dict]] = []
    for m in corpo.get("modifiche") or []:
        try:
            o = await _oggetto(tabella, int(m.get("id")))
        except (ErroreApi, TypeError, ValueError):
            errori.append({"id": m.get("id"), "campo": None, "messaggio": f"Riga {m.get('id')} inesistente"})
            continue
        da_modificare.append((o, await _valida(tabella, m.get("campi") or {}, errori, {"id": o.id}, presenti, nuova=False)))
    nuove = []
    for i, campi in enumerate(corpo.get("nuove") or []):
        nuove.append(await _valida(tabella, {k: v for k, v in campi.items() if k != "id"}, errori, {"nuova": i},
                                   presenti, nuova=True))  # fmt: skip
    da_eliminare = []
    for id_ in corpo.get("elimina") or []:
        try:
            da_eliminare.append(await _oggetto(tabella, int(id_)))
        except (ErroreApi, TypeError, ValueError):
            errori.append({"id": id_, "campo": None, "messaggio": f"Riga {id_} inesistente"})
    _rifiuta(errori)
    sessione = _sessione(tabella)
    create = []
    # con le regole «una sola riga per…» prima si elimina la vecchia, poi si scrive la nuova
    prima_elimina = tabella in STRATEGIA or tabella == "sedi_attivita_pi"
    try:
        for o in da_eliminare if prima_elimina else ():
            await _elimina_con_regole(tabella, o)
        for o, valori in da_modificare:
            await _modifica_con_regole(tabella, o, valori)
        await sessione.flush()
        for valori in nuove:
            create.append(await _crea_con_regole(tabella, valori))
        for o in () if prima_elimina else da_eliminare:
            await _elimina_con_regole(tabella, o)
        for id_ in [o.id for o, _ in da_modificare] + create:
            await _dopo_registro(tabella, id_)
        for o in da_eliminare:
            await _dopo_registro(tabella, o.id, eliminata=o)
    except DBAPIError as e:
        await sessione.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database ha rifiutato le modifiche: {messaggio_errore(e)}") from e
    await _commit(*_sessioni(tabella))
    return {"modificate": len(da_modificare), "create": create, "eliminate": len(da_eliminare)}


# --------------------------------------------------------------------------- fogli di calcolo

def _norma_titolo(t: str) -> str:
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", t)


_SUFFISSO_NOME = " (nome)"


@bp.get(f"/<{TABELLE}:tabella>/esporta")
@scrittura_  # un'esportazione: con «Mostra» (sola consultazione) no
async def esporta(tabella: str):
    """La tabella (con i filtri) in .ods (predefinito), .xlsx o .csv: si apre in LibreOffice, si
    modifica e si reimporta. Per ogni riferimento c'è anche la colonna con il nome."""
    formato = request.args.get("formato", "ods")
    if formato not in fogli.FORMATI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Formato: ods, xlsx o csv")
    presenti = await _presenti(tabella)
    q = tabelle.ordina(await _query(tabella, presenti=presenti), tabella, request.args.get("ordina"),
                       request.args.get("verso"), presenti)  # fmt: skip
    oggetti = (await _sessione(tabella).scalars(q)).all()
    etichette = await _etichette(tabella, oggetti, presenti)
    colonne = tabelle.descrivi(tabella, presenti)
    titoli: list[str] = []
    for c in colonne:
        titoli.append(c["etichetta"])
        if c["tipo"] == "rif":
            titoli.append(c["etichetta"] + _SUFFISSO_NOME)
    righe = []
    for o in oggetti:
        r = []
        for c in colonne:
            v = tabelle.leggibile(tabella, c["campo"], getattr(o, c["campo"]))
            r.append(v)
            if c["tipo"] == "rif":
                r.append(etichette[c["campo"]].get(str(v)) if v is not None else None)
        righe.append(r)
    contenuto = fogli.scrivi(formato, titoli, righe, nome_foglio=tabella)
    nome = f"patrimonio_{tabella}_{datetime.now():%Y%m%d}.{formato}"
    return allegato(contenuto, fogli.FORMATI[formato], nome)


@bp.post(f"/<{TABELLE}:tabella>/importa")
@scrittura_
async def importa(tabella: str):
    """Reimporta un foglio esportato (o modificato in LibreOffice/Excel): campo "file";
    "conferma" = 1 applica, altrimenti solo anteprima. Righe con ID: modifica; senza: nuove.
    Le colonne si riconoscono per etichetta o nome del campo; le altre (anche quelle di sistema
   ) si ignorano."""
    _non_modificabile(tabella)
    presenti = await _presenti(tabella)
    file = request.files.get("file")
    if file is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "File mancante nel campo 'file'")
    conferma = request.form.get("conferma") in ("1", "true", "si")
    try:
        titoli, righe = fogli.leggi(file.read(impostazioni().upload_max_mb * 1024 * 1024), file.filename or "")
    except fogli.FoglioNonValido as e:
        raise _errore_valore(e) from e
    colonne = tabelle.descrivi(tabella, presenti)
    per_titolo: dict[str, tuple[str, bool]] = {}
    for c in colonne:
        per_titolo[_norma_titolo(c["campo"])] = (c["campo"], False)
        per_titolo[_norma_titolo(c["etichetta"])] = (c["campo"], False)
        if c["tipo"] == "rif":
            per_titolo[_norma_titolo(c["etichetta"] + _SUFFISSO_NOME)] = (c["campo"], True)
            per_titolo[_norma_titolo(c["campo"] + "_nome")] = (c["campo"], True)
    if tabella in GESTIONE and any(c["campo"] == "contratto_id" for c in colonne):  # i fogli dell'ufficio: il contratto per codice o CIG
        # dove c'è la colonna di testo (Subappalti) la scrive lì: un codice sconosciuto non blocca il foglio, la riga resta da abbinare
        dove = ("contratto", False) if any(c["campo"] == "contratto" for c in colonne) else ("contratto_id", True)
        for t in ("cig", "codicecontratto", "contrattocodice"):
            per_titolo.setdefault(t, dove)
    for c in colonne if tabella in GESTIONE else ():  # altri titoli dei fogli dell'ufficio (info `sinonimi` della colonna)
        for t in (MODELLI[tabella].__table__.columns[c["campo"]].info or {}).get("sinonimi", ()):
            per_titolo.setdefault(_norma_titolo(t), (c["campo"], c["tipo"] == "rif"))
    modificabili = tabelle.campi_modificabili(tabella, presenti, nuova=True)
    indici: list[tuple[int, str, bool]] = []
    ignorate = []
    for i, t in enumerate(titoli):
        trovato = per_titolo.get(_norma_titolo(t))
        if trovato and (trovato[0] in modificabili or trovato[0] == "id"):
            indici.append((i, *trovato))
        elif t and not trovato:  # le colonne di sola lettura (date, identificativi...) si saltano in silenzio
            ignorate.append(t)
    if not any(campo == "id" for _, campo, _ in indici) and not indici:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nessuna colonna riconosciuta: la prima riga deve avere i titoli")
    # nomi degli oggetti collegati → id (per le colonne "(nome)")
    nomi: dict[str, dict[str, int]] = {}
    for c in colonne:
        if c["tipo"] == "rif" and any(campo == c["campo"] and (nome or tabella in GESTIONE) for _, campo, nome in indici):
            rif = c["rif"]
            m = MODELLI.get(rif) or SOLO_RIFERIMENTI[rif]
            q = (await scrittura.seleziona(db_dati(), m)) if tabella_dei_dati(rif) else select(m).where(m.ente_id == ente_id())
            oggetti = (await _sessione(rif).scalars(q)).all()
            # il nome vale con e senza «(in costruzione)»: il segno può cambiare fra l'esportazione e l'importazione
            nomi[c["campo"]] = {n.lower().removesuffix(IC.SUFFISSO): x.id for x, n in zip(oggetti, await _nomi(rif, oggetti), strict=True)}
            if rif in ("sedi", "padiglioni"):  # basta anche il solo codice
                nomi[c["campo"]] |= {x.codice.lower(): x.id for x in oggetti if x.codice}
            elif rif == "contratti" and tabella in GESTIONE:
                validi = {x.id for x in oggetti}  # anche i CIG oltre a quello principale
                nomi[c["campo"]] |= {cig.lower(): i for i, cig in (await db_dati().execute(select(Cig.contratto_id, Cig.cig).where(Cig.valido_al.is_(None)))).all() if i in validi}
                nomi[c["campo"]] |= {x.cig.lower(): x.id for x in oggetti if x.cig} | {x.codice.lower(): x.id for x in oggetti if x.codice}
            elif tabella in GESTIONE:  # anche il solo codice o il solo nome (finanziamenti, persone...)
                for campo_ in ("nome", "codice"):
                    letti = [(v.lower(), x.id) for x in oggetti if isinstance(v := getattr(x, campo_, None), str) and v]
                    doppi = Counter(v for v, _ in letti)
                    nomi[c["campo"]] = {k: i for k, i in {**nomi[c["campo"]], **dict(letti)}.items() if doppi[k] < 2}  # omonimi: si scrive il numero
    errori: list[dict] = []
    nuove, modificate, invariate = [], [], 0
    da_creare: list[dict[str, Any]] = []
    da_modificare: list[tuple[Any, dict[str, Any]]] = []
    for n, r in enumerate(righe, start=2):
        valori: dict[str, Any] = {}
        nomi_rif: dict[str, Any] = {}
        for i, campo, nome in indici:
            cella = r[i] if i < len(r) else None
            if not nome and campo in nomi and tabella in GESTIONE and isinstance(cella, str) and cella.strip() and not cella.strip().isdigit():
                nome = True  # «Contratto» con il codice al posto del numero di AURA
            if nome and nomi_rif.get(campo) not in (None, "") or campo == "contratto" and valori.get(campo) not in (None, ""):
                continue
            (nomi_rif if nome else valori)[campo] = cella
        for campo, testo in nomi_rif.items():
            if valori.get(campo) in (None, "") and testo not in (None, ""):
                trovato = nomi.get(campo, {}).get(str(testo).strip().lower().removesuffix(IC.SUFFISSO))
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
            prima = tabelle.riga(o, presenti)
            fissi = tabelle.campi_modificabili(tabella, presenti, nuova=True) - tabelle.campi_modificabili(tabella, presenti)
            # le colonne fisse dalla creazione si possono rileggere uguali, non cambiare
            valori = {k: v for k, v in valori.items() if k not in fissi or str(v or "") != str(prima.get(k) or "")}
            convertiti = await _valida(tabella, valori, errori, {"riga": n}, presenti, nuova=False)
            diff = {k: [prima.get(k), tabelle.leggibile(tabella, k, v)] for k, v in convertiti.items()
                    if tabelle.leggibile(tabella, k, v) != prima.get(k)}  # fmt: skip
            if diff:
                modificate.append({"riga": n, "id": o.id, "etichetta": tabelle.etichetta(tabella, o), "differenze": diff})
                da_modificare.append((o, {k: convertiti[k] for k in diff}))
            else:
                invariate += 1
        else:
            convertiti = await _valida(tabella, valori, errori, {"riga": n}, presenti, nuova=True)
            nuove.append({"riga": n, "campi": {k: tabelle.serializza(v) for k, v in convertiti.items()}})
            da_creare.append(convertiti)
    anteprima = {
        "nuove": nuove[:MAX_ANTEPRIMA], "modificate": modificate[:MAX_ANTEPRIMA], "invariate": invariate,
        "conteggi": {"nuove": len(nuove), "modificate": len(modificate), "errori": len(errori)},
        "errori": errori[:MAX_ANTEPRIMA], "colonne_ignorate": ignorate, "applicata": False,
    }  # fmt: skip
    if not conferma or errori:
        return anteprima
    sessione = _sessione(tabella)
    try:
        toccate = []
        for o, valori in da_modificare:
            await _modifica_con_regole(tabella, o, valori)
            toccate.append(o.id)
        for valori in da_creare:
            toccate.append(await _crea_con_regole(tabella, valori))
        for id_ in toccate:
            await _dopo_registro(tabella, id_)
    except DBAPIError as e:
        await sessione.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database ha rifiutato le modifiche: {messaggio_errore(e)}") from e
    await _commit(*_sessioni(tabella))
    anteprima["applicata"] = True
    return anteprima
