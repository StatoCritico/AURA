"""Patrimonio → Visure: accesso assistito con SPID o CIE e scarico di visure e mappe da SISTER o dalla
Consultazione personale con il servizio `visure-sister` (contratto: progettazione/aura_visure_sister.md,
sezione 4; 19/12/2026). Stesso prefisso del router del Patrimonio (`/api/v1/patrimonio`).

- L'utente della sessione del servizio è SEMPRE l'utente AURA della richiesta (mai uno indicato dal client).
- Gli input verso la pagina dell'Agenzia (clic, testo, tasti) passano al servizio e non si registrano mai:
  né nei log né nel registro delle attività.
- I file arrivano nella cartella `visure` (Amministrazione → Configurazione → Percorsi) divisa per ambito e sede
  (common/patrimonio/cartelle_visure.py); `GET /visure/lavori/<id>` li copia (idempotente) e, a lavoro
  concluso e tutto copiato, chiede al servizio di cancellare i suoi temporanei.

Permessi: voce Patrimonio, scheda `visure`: «Mostra» = stato del servizio, lavori e archivio; «Usa» = accesso e lavori.
Le rotte storiche `/visure/scarica`, `/visure/aggiorna`, `/visure/allinea/*` restano in routers/patrimonio.py.
"""

from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import uuid
from datetime import datetime
from functools import wraps
from http import HTTPStatus
from pathlib import Path
from typing import Any

import httpx
from deps import (
    audit,
    autenticato,
    db,
    db_nocobase,
    ente,
    ente_id,
    impostazioni,
    richiede_ente_nocobase,
    utente,
)
from flask import Blueprint, current_app, request
from routers import patrimonio as P
from sqlalchemy import select
from web import ErroreApi, allegato, allegato_foglio, formato_foglio, nessun_contenuto

from common import percorsi
from common.nocobase import scrittura
from common.nocobase.db import colonne_presenti
from common.nocobase.modelli import Ambito, Catasto, Comune, Padiglione, Sede
from common.patrimonio import belfiore
from common.patrimonio import elenco_ente as EE
from common.patrimonio import fogli
from common.patrimonio import visura_soggetto as VS
from common.patrimonio.allinea import cf_ente
from common.patrimonio import cartelle_visure as CV
from common.patrimonio.modelli import CatastoVisura, VisuraDocumento, VisuraLavoro
from common.patrimonio.visure_sister import (
    CANALI,
    CONCLUSI,
    DOCUMENTI,
    ClientSister,
    ErroreServizio,
    configurato,
    valida_input,
)

try:  # matrice dei permessi per gruppo (agente amministrazione)
    from auth.gruppi import (
        richiede_voce as _richiede_voce,  # type: ignore[import-not-found]
    )
    from auth.gruppi import verifica_voce
except ImportError:  # pragma: no cover - modulo sempre presente dopo l'unione delle aree
    _richiede_voce = None

log = logging.getLogger("atti_api.patrimonio.visure")
bp = Blueprint("patrimonio_visure", __name__, url_prefix="/api/v1/patrimonio")

ENTITA_REGISTRO = P.ENTITA_REGISTRO  # registro delle attività (audit_log), entità "visura"
MAX_SEDI = 200
MAX_ELEMENTI = 3000
LAVORI_ELENCO = 50
PAUSA_SECONDI = 3
# trasporto httpx del client (i test mettono un servizio finto)
_trasporto: httpx.AsyncBaseTransport | None = None
# (ente, utente AURA) -> sessione del servizio: evita una ricerca a ogni schermata (per processo)
_sessioni: dict[tuple[str, str], str] = {}
# un'archiviazione alla volta per lavoro (per processo: le richieste girano sullo stesso event loop)
_blocchi: dict[int, asyncio.Lock] = {}


def _visure(livello: str):
    """Permesso `livello` sulla scheda Patrimonio → Visure."""
    base = autenticato(modulo=None)

    def decoratore(vista):
        if _richiede_voce is None:
            return wraps(vista)(base(vista))
        interna = _richiede_voce("patrimonio", livello, scheda=lambda _kw: "visure")(vista)
        return wraps(vista)(base(interna))

    return decoratore


mostra = _visure("mostra")
usa = _visure("usa")


# --------------------------------------------------------------------------- aiuti

def _client(timeout: float = 30.0) -> ClientSister:
    try:
        return ClientSister(timeout=timeout, transport=_trasporto)
    except ErroreServizio as e:
        raise ErroreApi(e.stato, e.messaggio) from None


def _errore(e: ErroreServizio) -> ErroreApi:
    return ErroreApi(e.stato, e.messaggio)


def _uid() -> str:
    return str(utente().id)


def _nome_utente() -> str:
    return utente().username


async def _radice() -> Path:
    return await percorsi.percorso_ente(db(), ente_id(), CV.CHIAVE)


def _registra(azione: str, rif: str, **dettaglio: Any) -> None:
    """Registro delle attività (entità "visura"): MAI credenziali o input verso la pagina."""
    audit(db(), utente(), ENTITA_REGISTRO, rif, azione, {k: v for k, v in dettaglio.items() if v is not None})


async def _sessione_corrente(c: ClientSister, *, aggiorna: bool = False) -> dict[str, Any] | None:
    chiave = (ente_id(), _uid())
    sid = None if aggiorna else _sessioni.get(chiave)
    if sid:
        try:
            return await c.sessione(sid)
        except ErroreServizio as e:
            if e.stato != HTTPStatus.NOT_FOUND:
                raise
    _sessioni.pop(chiave, None)
    s = await c.sessione_di(_uid())
    if s and s.get("sessione_id"):
        _sessioni[chiave] = str(s["sessione_id"])
    return s


async def _sessione_id(c: ClientSister) -> str:
    sid = _sessioni.get((ente_id(), _uid()))
    if sid:
        return sid
    s = await _sessione_corrente(c, aggiorna=True)
    if not s or s.get("stato") in ("chiusa", "scaduta"):
        raise ErroreApi(HTTPStatus.CONFLICT, "Nessun accesso aperto: scegli il canale e apri l'accesso")
    return str(s["sessione_id"])


async def _sessione_pronta(c: ClientSister, canale: str) -> dict[str, Any]:
    s = await _sessione_corrente(c)
    if not s or s.get("stato") != "pronta":
        stato = (s or {}).get("stato")
        raise ErroreApi(HTTPStatus.CONFLICT, "Prima entra con il tuo SPID o la tua CIE nella scheda Accedi"
                        + (f" (stato dell'accesso: {stato})" if stato else ""))  # fmt: skip
    if s.get("canale") != canale:
        nomi = {"sister": "SISTER dell'ente", "personale": "Consultazione personale"}
        raise ErroreApi(HTTPStatus.CONFLICT, f"Questo scarico richiede l'accesso con il canale «{nomi[canale]}»: "
                        f"esci e rientra con quel canale")  # fmt: skip
    return s


def _documenti(valore: Any) -> list[str]:
    if not isinstance(valore, list) or not valore:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegli almeno un documento")
    sconosciuti = [d for d in valore if d not in DOCUMENTI]
    if sconosciuti:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Documento sconosciuto: {sconosciuti[0]!s:.40}")
    return list(dict.fromkeys(valore))


def _iso(v: datetime | None) -> str | None:
    return v.isoformat(timespec="seconds") if v else None


def _lavoro_json(l: VisuraLavoro) -> dict[str, Any]:
    r = l.richiesta or {}
    return {
        "id": l.id, "lavoro_id": l.id, "canale": l.canale, "stato": l.stato, "messaggio": l.messaggio, "utente": l.utente,
        "totale": l.totale, "fatti": l.fatti, "ok": l.ok, "non_disponibili": l.non_disponibili, "errori": l.errori,
        "documenti": r.get("documenti") or [], "catasto": r.get("catasto") or "", "sedi": len(r.get("sede_ids") or []),
        "elementi": r.get("elementi") if isinstance(r.get("elementi"), str) else len(r.get("elementi") or []),
        "avvisi": r.get("avvisi") or [], "creato_il": _iso(l.creato_il), "aggiornato_il": _iso(l.aggiornato_il),
        "concluso_il": _iso(l.concluso_il), "concluso": l.concluso_il is not None,
        "solo_elenco": bool(r.get("solo_elenco")), "riepilogo": r.get("riepilogo"), "file_elenco": r.get("file_elenco"),
        "file_csv": r.get("file_csv"), "file_pdf": r.get("file_pdf"), "xml": r.get("xml"), "note": r.get("note") or [],
    }  # fmt: skip


def _documento_json(d: VisuraDocumento) -> dict[str, Any]:
    return {"chiave": d.chiave, "documento": d.documento, "esito": d.esito, "messaggio": d.messaggio,
            "sede_id": d.sede_id, "catasto_id": d.catasto_id, "percorso": d.percorso, "formato": d.formato,
            "byte": d.byte, "sha256": d.sha256, "scaricato_il": _iso(d.scaricato_il)}  # fmt: skip


# --------------------------------------------------------------------------- servizio e accesso

@bp.get("/visure/servizio")
@mostra
async def visure_servizio():
    """Salute del servizio visure-sister e cartella `visure` (esiste, scrivibile)."""
    servizio: dict[str, Any] = {"configurato": configurato(), "raggiungibile": False}
    if configurato():
        try:
            async with _client(timeout=5) as c:
                s = await c.salute()
            servizio.update(raggiungibile=True, stato=s.get("status"), sessioni=s.get("sessioni"),
                            browser=s.get("browser"))  # fmt: skip
        except ErroreServizio as e:
            servizio["errore"] = e.messaggio
    radice = await _radice()
    scrivibile, errore = await asyncio.to_thread(CV.scrivibile, radice)
    return {"servizio": servizio, "cartella": str(radice), "chiave": CV.CHIAVE, "scrivibile": scrivibile,
            "errore_cartella": errore}  # fmt: skip


def _cf_dell_ente() -> set[str]:
    """Codici fiscali dell'ente: quello del Profilo dell'ente e quelli di PATRIMONIO_CF_ENTE."""
    cf = (getattr(ente(), "codice_fiscale", None) or "").strip().upper()
    return ({cf} if cf else set()) | cf_ente()


def _per_conto_dell_ente(s: dict[str, Any] | None) -> bool:
    pc = (s or {}).get("per_conto_di") or {}
    return bool(pc.get("codice_fiscale")) and str(pc["codice_fiscale"]).upper() in _cf_dell_ente()


def _per_app(s: dict[str, Any] | None) -> dict[str, Any] | None:
    """La sessione per l'app (21/12/2026): di «per conto di» solo il nome e se è l'ente, mai il codice fiscale."""
    if not s:
        return s
    pc = s.get("per_conto_di")
    return {**s, "per_conto_di": {"nome": pc.get("nome"), "ente": _per_conto_dell_ente(s)} if pc else None}


@bp.get("/visure/accesso")
@usa
async def accesso_stato():
    """Sessione del servizio dell'utente corrente (o null)."""
    async with _client() as c:
        try:
            return {"sessione": _per_app(await _sessione_corrente(c))}
        except ErroreServizio as e:
            raise _errore(e) from None


@bp.post("/visure/accesso")
@usa
async def accesso_apri():
    """Apre la sessione nel servizio per l'utente corrente: {"canale": "sister" | "personale"}."""
    canale = (request.get_json(silent=True) or {}).get("canale")
    if canale not in CANALI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Canale non valido: sister (SISTER dell'ente) o personale")
    async with _client() as c:
        try:
            s = await c.apri_sessione(_uid(), canale)
        except ErroreServizio as e:
            raise _errore(e) from None
    if s.get("sessione_id"):
        _sessioni[(ente_id(), _uid())] = str(s["sessione_id"])
    _registra("ACCESSO", f"sessione:{s.get('sessione_id')}", canale=canale)
    await db().commit()
    return {"sessione": _per_app(s)}


@bp.get("/visure/accesso/schermo")
@usa
async def accesso_schermo():
    """Ultima schermata della pagina (image/jpeg, intestazione X-Schermo-N); con `dopo=n` aspetta
    fino a 10 s una schermata più nuova, altrimenti 204."""
    dopo = request.args.get("dopo", type=int)
    async with _client() as c:
        try:
            sid = await _sessione_id(c)
            try:
                schermata = await c.schermo(sid, dopo)
            except ErroreServizio as e:
                if e.stato != HTTPStatus.NOT_FOUND:
                    raise
                _sessioni.pop((ente_id(), _uid()), None)  # sessione chiusa: si cerca di nuovo
                schermata = await c.schermo(await _sessione_id(c), dopo)
        except ErroreServizio as e:
            raise _errore(e) from None
    if schermata is None:
        return nessun_contenuto()
    contenuto, n = schermata
    intestazioni = {"Cache-Control": "no-store"}
    if n is not None:
        intestazioni["X-Schermo-N"] = str(n)
    return current_app.response_class(contenuto, mimetype="image/jpeg", headers=intestazioni)


@bp.post("/visure/accesso/input")
@usa
async def accesso_input():
    """Clic, testo, tasti verso la pagina dell'Agenzia. Il corpo NON si registra mai (né log né registro)."""
    try:
        azione = valida_input(request.get_json(silent=True))
    except ErroreServizio as e:
        raise ErroreApi(e.stato, e.messaggio) from None
    async with _client() as c:
        try:
            await c.input(await _sessione_id(c), azione)
        except ErroreServizio as e:
            if e.stato == HTTPStatus.NOT_FOUND:
                _sessioni.pop((ente_id(), _uid()), None)
            raise ErroreApi(e.stato, e.messaggio) from None
    return nessun_contenuto()


@bp.post("/visure/accesso/esci")
@usa
async def accesso_esci():
    """Esce dall'area riservata dell'Agenzia e chiude la sessione del servizio."""
    async with _client() as c:
        try:
            s = await _sessione_corrente(c)
            if not s or s.get("stato") in ("chiusa",):
                _sessioni.pop((ente_id(), _uid()), None)
                return {"stato": "chiusa"}
            risposta = await c.esci(str(s["sessione_id"]))
        except ErroreServizio as e:
            raise _errore(e) from None
    _sessioni.pop((ente_id(), _uid()), None)
    _registra("USCITA", f"sessione:{s.get('sessione_id')}", canale=s.get("canale"))
    await db().commit()
    return {"stato": risposta.get("stato") or "chiusa"}


# --------------------------------------------------------------------------- elementi dalle righe catasto

def costruisci_elementi(sedi: list[Sede], unita: list[Catasto], comuni: dict[int, Comune], sezioni: dict[int, str],
                        tab: belfiore.Tabella, documenti: list[str], catasto: str) -> tuple[list[dict], list[str]]:  # fmt: skip
    """Elementi del lavoro dalle righe valide della tabella catasto delle sedi.

    - comune catastale della riga (o della sede) → codice Belfiore (elenco ISTAT) e sigla della provincia;
    - catasto "F" / "T" / "" (entrambi): una riga con subalterno è dei Fabbricati; senza subalterno vale per
      la sede di tipo terreno il catasto Terreni, per le altre entrambi;
    - planimetria ed elaborato solo nei Fabbricati; elaborato, mappa e mappa vettoriale una volta per particella;
    - la stessa unità in due sedi si chiede una volta (prima sede in ordine di codice), con un avviso.
    """
    elementi: list[dict[str, Any]] = []
    avvisi: list[str] = []
    visti: dict[tuple, str] = {}
    per_particella: set[tuple] = set()
    per_sede: dict[int, list[Catasto]] = {}
    for u in unita:
        per_sede.setdefault(u.sede_id, []).append(u)
    for s in sorted(sedi, key=lambda x: x.codice or ""):
        righe = per_sede.get(s.id) or []
        if not righe:
            avvisi.append(f"{s.codice}: nessuna unità catastale valida nella tabella catasto")
            continue
        for u in righe:
            comune = comuni.get(u.comune_catastale_id or s.comune_id)
            bel = tab.belfiore(comune.codice_istat) if comune else None
            dove = f"{s.codice} fg {u.foglio} part {u.particella}" + (f" sub {u.subalterno}" if u.subalterno else "")
            if comune is None or not bel:
                avvisi.append(f"{dove}: manca il comune catastale o il suo codice Belfiore")
                continue
            if not (u.foglio or "").strip() or not (u.particella or "").strip():
                avvisi.append(f"{dove}: foglio o particella mancanti")
                continue
            sezione = (sezioni.get(u.id) or "").strip() or None
            sub = (u.subalterno or "").strip() or None
            if catasto == "F":
                tipi = ["F"]
            elif catasto == "T":
                tipi = [] if sub else ["T"]
            else:
                tipi = ["F"] if sub else (["T"] if s.tipo == "terreno" else ["F", "T"])
            for cat in tipi:
                sub_c = sub if cat == "F" else None
                foglio, particella = str(u.foglio).strip(), str(u.particella).strip()
                k = (cat, bel, sezione, foglio, particella, sub_c)
                if k in visti:
                    if visti[k] != s.codice:
                        avvisi.append(f"{dove} ({cat}): già chiesta per la sede {visti[k]}")
                    continue
                visti[k] = s.codice
                particella_k = (bel, sezione, foglio, particella)
                docs = []
                for d in documenti:
                    if d in ("planimetria", "elaborato") and cat != "F":
                        continue
                    if d in ("elaborato", "mappa", "mappa_vettoriale"):
                        if (particella_k, d) in per_particella:
                            continue
                        per_particella.add((particella_k, d))
                    docs.append(d)
                if not docs:
                    continue
                elementi.append({
                    "chiave": f"{s.id}-{u.id}-{cat}", "catasto": cat, "provincia": (comune.provincia or "").upper() or None,
                    "comune": (comune.denominazione or "").upper(), "belfiore": bel, "sezione": sezione,
                    "foglio": foglio, "particella": particella, "subalterno": sub_c, "documenti": docs,
                    "sede_id": s.id, "catasto_id": u.id,
                })  # fmt: skip
    return elementi, avvisi


_SOLO_AURA = ("sede_id", "catasto_id")


def _per_servizio(elementi: list[dict]) -> list[dict]:
    return [{k: v for k, v in e.items() if k not in _SOLO_AURA} for e in elementi]


async def _nuovo_lavoro(c: ClientSister, sessione: dict, canale: str, richiesta: dict[str, Any],
                        elementi: list[dict] | str) -> VisuraLavoro:  # fmt: skip
    l = VisuraLavoro(ente_id=ente_id(), utente_id=_uid(), utente=_nome_utente(), canale=canale,
                     sessione_servizio=str(sessione["sessione_id"]), stato="in_coda", richiesta=richiesta)  # fmt: skip
    db().add(l)
    await db().flush()
    try:
        r = await c.crea_lavoro(str(sessione["sessione_id"]), str(l.id), elementi, PAUSA_SECONDI,
                                documenti=richiesta["documenti"] if isinstance(elementi, str) else None,
                                solo_elenco=bool(richiesta.get("solo_elenco")),
                                visure_soggetto=richiesta.get("visure_soggetto"))
    except ErroreServizio as e:
        await db().rollback()
        raise _errore(e) from None
    l.lavoro_servizio = str(r.get("lavoro_id") or "") or None
    l.stato = r.get("stato") or "in_coda"
    l.totale = int(r.get("totale") or 0)
    if not l.lavoro_servizio:
        await db().rollback()
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, "Il servizio delle visure non ha dato l'identificativo del lavoro")
    _registra("LAVORO", f"lavoro:{l.id}", canale=canale, documenti=richiesta.get("documenti"),
              sedi=len(richiesta.get("sede_ids") or []) or None,
              elementi=elementi if isinstance(elementi, str) else len(elementi), totale=l.totale)  # fmt: skip
    await db().commit()
    return l


@bp.post("/visure/lavori")
@usa
async def lavori_crea():
    """Scarico per le sedi scelte (canale SISTER): {"sede_ids": [...], "documenti": [...], "catasto": ""|"F"|"T"}."""
    corpo = request.get_json(silent=True) or {}
    documenti = _documenti(corpo.get("documenti"))
    catasto = corpo.get("catasto") or ""
    if catasto not in ("", "F", "T"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Catasto non valido: F, T o entrambi")
    try:
        ids = sorted({int(x) for x in corpo.get("sede_ids") or []})
    except (TypeError, ValueError) as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Sedi non valide") from e
    if not ids or len(ids) > MAX_SEDI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Scegli da 1 a {MAX_SEDI} sedi")
    richiede_ente_nocobase()
    async with _client() as c:
        try:
            sessione = await _sessione_pronta(c, "sister")
        except ErroreServizio as e:
            raise _errore(e) from None
        sedi = await P._per_id("sedi", set(ids))
        if not sedi:
            raise ErroreApi(HTTPStatus.NOT_FOUND, "Sedi non trovate")
        unita = await P._unita_valide({s.id for s in sedi})
        comuni = await P._comuni_per_id()
        sezioni = dict((await db().execute(select(CatastoVisura.catasto_id, CatastoVisura.sezione).where(
            CatastoVisura.ente_id == ente_id(), CatastoVisura.catasto_id.in_([u.id for u in unita] or [0])))).all())  # fmt: skip
        tab = belfiore.tabella(impostazioni().archivio_dir)
        elementi, avvisi = costruisci_elementi(sedi, unita, comuni, sezioni, tab, documenti, catasto)
        if not elementi:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, {
                "messaggio": "Nessun immobile da chiedere: " + ("; ".join(avvisi[:3]) or "nessuna unità catastale"),
                "avvisi": avvisi[:200]})  # fmt: skip
        if len(elementi) > MAX_ELEMENTI:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Troppi immobili ({len(elementi)}): al massimo {MAX_ELEMENTI} per lavoro")
        richiesta = {"documenti": documenti, "catasto": catasto, "sede_ids": [s.id for s in sedi], "elementi": elementi,
                     "avvisi": avvisi[:200]}  # fmt: skip
        l = await _nuovo_lavoro(c, sessione, "sister", richiesta, _per_servizio(elementi))
    return {**_lavoro_json(l), "avvisi": avvisi[:200]}, HTTPStatus.CREATED


@bp.post("/visure/lavori/personale")
@usa
async def lavori_crea_personale():
    """Tutti gli immobili dell'utente dalla Consultazione personale (file in _prove/<utente>): {"documenti": [...]}."""
    documenti = _documenti((request.get_json(silent=True) or {}).get("documenti"))
    async with _client() as c:
        try:
            sessione = await _sessione_pronta(c, "personale")
        except ErroreServizio as e:
            raise _errore(e) from None
        # il servizio elenca da sé gli immobili; i documenti scelti valgono per tutti e vanno nel campo
        # "documenti" del corpo (con "elementi": "tutti" non c'è un elemento che li porti)
        richiesta = {"documenti": documenti, "catasto": "", "sede_ids": [], "elementi": "tutti"}
        l = await _nuovo_lavoro(c, sessione, "personale", richiesta, "tutti")
    return {**_lavoro_json(l), "avvisi": []}, HTTPStatus.CREATED


@bp.post("/visure/lavori/elenco_ente")
@usa
async def lavori_crea_elenco_ente():
    """21/12/2026: elenco di tutti gli immobili dell'ente dalla Consultazione personale (accesso come incaricato
    dell'ente), senza documenti; a lavoro concluso il confronto con il Catasto di AURA (common/patrimonio/elenco_ente.py)
    va nella cartella `visure/_elenco_ente` (JSON e CSV)."""
    if not _cf_dell_ente():
        raise ErroreApi(HTTPStatus.CONFLICT, "Manca il codice fiscale dell'ente: scrivilo in Amministrazione → Organizzazione → Profilo "
                        "dell'ente")  # fmt: skip
    async with _client() as c:
        try:
            sessione = await _sessione_pronta(c, "personale")
        except ErroreServizio as e:
            raise _errore(e) from None
        if not _per_conto_dell_ente(sessione):
            raise ErroreApi(HTTPStatus.CONFLICT, "Non risulti entrato per conto dell'ente: nell'area riservata scegli "
                            "«Cambia utenza» e l'utenza di lavoro dell'ente, poi torna alla pagina iniziale "
                            "(«Stai operando per conto di …»)")  # fmt: skip
        # 21/12/2026: con l'elenco anche le visure per soggetto (sintetiche) di ogni denominazione × provincia, che danno
        # classamento, superfici, indirizzi e piani e finiscono nel PDF unico (`"visure_soggetto": false` per non chiederle)
        corpo = request.get_json(silent=True) or {}
        richiesta = {"documenti": [], "solo_elenco": True, "catasto": "", "sede_ids": [], "elementi": "tutti",
                     "per_conto_di": (sessione.get("per_conto_di") or {}).get("nome"),
                     "visure_soggetto": None if corpo.get("visure_soggetto") is False else "sintetica",
                     # 22/12/2026: a fine lettura tutte le unità nella tabella catasto (catasto_agenzia.py)
                     "popola": bool(corpo.get("popola"))}  # fmt: skip
        l = await _nuovo_lavoro(c, sessione, "personale", richiesta, "tutti")
    return {**_lavoro_json(l), "avvisi": []}, HTTPStatus.CREATED


ELENCO_ENTE = "_elenco_ente"  # sottocartella di `visure` con i confronti (JSON per AURA, CSV per gli operatori)


async def _confronta_elenco(elenco: list[dict]) -> EE.Confronto:
    richiede_ente_nocobase()
    s = db_nocobase()
    sedi = {x.id: x for x in (await s.scalars(await scrittura.seleziona(s, Sede))).all()}
    padiglioni = list((await s.scalars(await scrittura.seleziona(s, Padiglione))).all())
    comuni = await P._comuni_per_id()
    tab = belfiore.tabella(impostazioni().archivio_dir)
    unita_db = await P._unita_valide()
    sezioni = dict((await db().execute(select(CatastoVisura.catasto_id, CatastoVisura.sezione).where(
        CatastoVisura.ente_id == ente_id(), CatastoVisura.catasto_id.in_([u.id for u in unita_db] or [0])))).all())  # fmt: skip

    def bel(comune_id: int | None) -> str | None:
        c = comuni.get(comune_id) if comune_id else None
        return tab.belfiore(c.codice_istat) if c is not None and c.codice_istat else None

    ce = "associata" in await colonne_presenti(s, Catasto)  # 22/12/2026, migrazione 0133

    def bel_u(u: Catasto) -> str | None:
        return ((u.belfiore or "").upper() or None if ce else None) or bel(
            u.comune_catastale_id or getattr(sedi.get(u.sede_id), "comune_id", None))

    unita = [EE.UnitaAura(u.id, u.sede_id, bel_u(u), sezioni.get(u.id) or (u.sezione if ce else None), str(u.foglio or ""),
                          str(u.particella or ""), u.subalterno, u.categoria,
                          float(u.superficie_catastale_mq) if u.superficie_catastale_mq is not None else None,
                          associata=(u.associata is not False) if ce else True)
             for u in unita_db]  # fmt: skip
    nomi = {x.id: f"{x.codice} – {x.denominazione}" for x in sedi.values()}
    luoghi = [EE.Luogo(x.id, bel(x.comune_id), x.indirizzo, nomi[x.id]) for x in sedi.values() if (x.indirizzo or "").strip()]
    luoghi += [EE.Luogo(pd.sede_id, bel(pd.comune_id or getattr(sedi.get(pd.sede_id), "comune_id", None)), pd.indirizzo,
                        f"{nomi.get(pd.sede_id, '')}, padiglione {pd.codice}")
               for pd in padiglioni if (pd.indirizzo or "").strip() and pd.sede_id in sedi]  # fmt: skip
    return EE.confronta(elenco, unita, luoghi, nomi)


async def _visure_soggetto(c: ClientSister, l: VisuraLavoro, stato: dict[str, Any], radice: Path) -> list[tuple[dict, bytes]]:
    """I PDF delle visure per soggetto del lavoro, nell'ordine denominazione × provincia: (esito, byte)."""
    uscita = []
    temporanei = await asyncio.to_thread(CV.cartella_temporanei, radice)
    for r in stato.get("risultati") or []:
        if not isinstance(r, dict) or r.get("documento") != "visura_soggetto" or r.get("esito") != "ok":
            continue
        file = r.get("file") if isinstance(r.get("file"), dict) else {}
        tmp = temporanei / f"{l.id}-{uuid.uuid4().hex}.part"
        try:
            await c.scarica_file(l.lavoro_servizio or "", str(file.get("nome") or ""), tmp, str(file.get("sha256") or "") or None)
            uscita.append((r, await asyncio.to_thread(tmp.read_bytes)))
        finally:
            tmp.unlink(missing_ok=True)
    return uscita


async def _salva_elenco(c: ClientSister, l: VisuraLavoro, stato: dict[str, Any]) -> None:
    """Lavoro «solo elenco» concluso: confronto con il Catasto di AURA salvato in `visure/_elenco_ente` (JSON e CSV) e, se
    ci sono le visure per soggetto, il PDF unico di tutte e il loro contenuto letto (classamento, superfici, indirizzi)."""
    radice = await _radice()
    adesso = datetime.now()
    base = f"elenco_ente_{adesso:%Y-%m-%d_%H%M}_{l.id}"
    elenco = [e for e in stato.get("elenco") or [] if isinstance(e, dict)]
    pdf = await _visure_soggetto(c, l, stato, radice)
    visure_lette: list[dict] = []
    file_pdf = None
    if pdf:
        def leggi_e_unisci() -> tuple[list, list[dict], str]:
            tutte, riassunto, segnalibri = [], [], []
            for r, byte in pdf:
                try:
                    vv = VS.leggi(byte)
                except Exception as e:  # noqa: BLE001 - una visura illeggibile non ferma le altre
                    vv = []
                    riassunto.append({"soggetto": r["immobile"].get("soggetto"), "provincia": r["immobile"].get("provincia"),
                                      "errore": type(e).__name__})  # fmt: skip
                tutte += vv
                riassunto += [{"numero": v.numero, "provincia": v.provincia, "soggetto": v.soggetto, "unita": len(v.unita),
                               "dichiarate": v.totali.get("unita"), "avvisi": v.avvisi} for v in vv]  # fmt: skip
                segnalibri.append(VS.segnalibro(vv[0]) if vv else
                                  f"{r['immobile'].get('provincia')} – {r['immobile'].get('soggetto')}")  # fmt: skip
            cartella = radice / ELENCO_ENTE
            destinazione = cartella / f"{base}_visure_per_soggetto.pdf"
            VS.unisci_pdf([b for _r, b in pdf], destinazione, segnalibri)
            return tutte, riassunto, CV.relativo(radice, destinazione)

        tutte, visure_lette, file_pdf = await asyncio.to_thread(leggi_e_unisci)
        elenco = EE.unisci_elenchi(elenco, VS.in_elenco(tutte))
    confronto = await _confronta_elenco(elenco)
    dati = {"lavoro": l.id, "creato_il": adesso.isoformat(timespec="seconds"), "utente": l.utente,
            "per_conto_di": (l.richiesta or {}).get("per_conto_di"), "riepilogo": confronto.riepilogo(),
            "note": stato.get("note") or [], "ricognizione": stato.get("ricognizione"), "abbinati": confronto.abbinati,
            "da_abbinare": confronto.da_abbinare, "solo_aura": confronto.solo_aura, "differenze": confronto.differenze,
            "visure_per_soggetto": visure_lette, "file_pdf": file_pdf,
            "errori_visure": [{"soggetto": (r.get("immobile") or {}).get("soggetto"), "provincia": (r.get("immobile") or {}).get("provincia"),
                               "messaggio": r.get("messaggio")} for r in stato.get("risultati") or []
                              if isinstance(r, dict) and r.get("documento") == "visura_soggetto" and r.get("esito") != "ok"]}  # fmt: skip

    def scrivi() -> tuple[str, str]:
        cartella = radice / ELENCO_ENTE
        cartella.mkdir(parents=True, exist_ok=True)
        pj, pc = cartella / f"{base}.json", cartella / f"{base}.csv"
        pj.write_text(json.dumps(dati, ensure_ascii=False, indent=1), encoding="utf-8")
        pc.write_text("\ufeff" + EE.csv_confronto(confronto), encoding="utf-8")
        return CV.relativo(radice, pj), CV.relativo(radice, pc)

    file_json, file_csv = await asyncio.to_thread(scrivi)
    ric = stato.get("ricognizione") or {}
    l.richiesta = {**(l.richiesta or {}), "file_elenco": file_json, "file_csv": file_csv, "file_pdf": file_pdf,
                   "riepilogo": {**confronto.riepilogo(), "immobili": len(elenco)},
                   "xml": ric.get("xml"), "note": stato.get("note") or []}  # fmt: skip
    _registra("ELENCO_ENTE", f"lavoro:{l.id}", immobili=len(elenco), **confronto.riepilogo())
    if (l.richiesta or {}).get("popola"):
        from routers import patrimonio_catasto as PC  # import qui: patrimonio_catasto importa questo modulo

        try:
            l.richiesta = {**l.richiesta, "popolato": await PC.popola(dati, l.utente or "aura")}
        except ErroreApi as e:
            l.richiesta = {**l.richiesta, "popolato": {"errore": str(e.detail)}}


@bp.get("/visure/elenco_ente")
@mostra
async def elenco_ente_ultimo():
    """L'ultimo confronto dell'elenco dell'ente con il Catasto di AURA (o null)."""
    righe = (await db().scalars(select(VisuraLavoro).where(VisuraLavoro.ente_id == ente_id(), VisuraLavoro.canale == "personale")
                                .order_by(VisuraLavoro.id.desc()).limit(LAVORI_ELENCO))).all()  # fmt: skip
    l = next((x for x in righe if (x.richiesta or {}).get("file_elenco")), None)
    if l is None:
        return {"elenco": None}
    radice = await _radice()
    try:
        p = CV.confinato(radice, l.richiesta["file_elenco"])
        dati = json.loads(await asyncio.to_thread(p.read_text, encoding="utf-8"))
    except (CV.CartellaVisureNonValida, OSError, ValueError):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file dell'ultimo elenco non si legge più nella cartella delle visure") from None
    return {"elenco": {**dati, "file_elenco": l.richiesta["file_elenco"], "file_csv": l.richiesta.get("file_csv"),
                       "file_pdf": l.richiesta.get("file_pdf")}}


@bp.get("/visure/lavori")
@mostra
async def lavori_elenco():
    righe = (await db().scalars(select(VisuraLavoro).where(VisuraLavoro.ente_id == ente_id())
                                .order_by(VisuraLavoro.id.desc()).limit(LAVORI_ELENCO))).all()  # fmt: skip
    return {"lavori": [_lavoro_json(l) for l in righe]}


# --------------------------------------------------------------------------- archiviazione

async def _carica_lavoro(id_: int) -> VisuraLavoro:
    l = await db().get(VisuraLavoro, id_, populate_existing=True)
    if l is None or l.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Lavoro non trovato")
    return l


async def _documenti_del_lavoro(l: VisuraLavoro) -> list[VisuraDocumento]:
    return list((await db().scalars(select(VisuraDocumento).where(
        VisuraDocumento.ente_id == ente_id(), VisuraDocumento.lavoro_id == l.id).order_by(VisuraDocumento.id))).all())  # fmt: skip


async def _sedi_e_ambiti(sede_ids: set[int]) -> tuple[dict[int, Sede], dict[int, Ambito]]:
    if not sede_ids:
        return {}, {}
    richiede_ente_nocobase()
    sedi = {s.id: s for s in await P._per_id("sedi", sede_ids)}
    ambiti = {a.id: a for a in await P._per_id("ambiti", {s.ambito_id for s in sedi.values()})}
    return sedi, ambiti


def _cartella_destinazione(radice: Path, sede: Sede | None, ambito: Ambito | None, utente_lavoro: str) -> Path:
    if sede is not None and ambito is not None:
        return CV.cartella_sede(radice, ambito.numero, ambito.nome, sede.codice, sede.denominazione)
    return CV.cartella_prove(radice, utente_lavoro or "sconosciuto")


def _estensione(file: dict[str, Any]) -> str:
    e = str(file.get("estensione") or "").lower().lstrip(".")
    if not e and "." in str(file.get("nome") or ""):
        e = str(file["nome"]).rsplit(".", 1)[1].lower()
    return e


async def _archivia(c: ClientSister, l: VisuraLavoro, stato: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
    """Copia i file pronti nella cartella `visure` e registra gli esiti; idempotente (un file già
    registrato per lo stesso elemento, documento e impronta non si riscarica). Dà gli esiti con il
    percorso archiviato e se tutti i file pronti sono stati copiati."""
    radice = await _radice()
    elementi = (l.richiesta or {}).get("elementi")
    per_chiave = {e["chiave"]: e for e in elementi} if isinstance(elementi, list) else {}
    risultati = [r for r in stato.get("risultati") or [] if isinstance(r, dict)]
    gia = await _documenti_del_lavoro(l)
    fatti: dict[tuple, VisuraDocumento] = {}
    for d in gia:
        fatti[(d.chiave, d.documento, d.sha256 if d.esito == "ok" else f"esito:{d.esito}")] = d
    # 22/12/2026: anche i lavori del catasto dell'ente (planimetrie e mappe da Identifica) vanno nelle cartelle delle
    # sedi (le unità non associate nella cartella della sede di ambito NXXX)
    per_sede = l.canale == "sister" or bool((l.richiesta or {}).get("catasto_ente"))
    servono_sedi = per_sede and any(r.get("esito") == "ok" for r in risultati)
    sedi, ambiti = await _sedi_e_ambiti({e["sede_id"] for e in per_chiave.values() if e.get("sede_id")}) if servono_sedi else ({}, {})
    tutti, uscita, adesso = True, [], datetime.now()
    per_percorso: dict[str, VisuraDocumento] = {}
    for r in risultati:
        if r.get("documento") == "visura_soggetto":  # le prende _salva_elenco (PDF unico in visure/_elenco_ente)
            continue
        chiave, documento, esito = str(r.get("chiave") or "")[:100], r.get("documento"), r.get("esito")
        elemento = per_chiave.get(chiave) or {}
        immobile = {**{k: elemento.get(k) for k in ("catasto", "belfiore", "comune", "sezione", "foglio", "particella",
                                                     "subalterno")}, **(r.get("immobile") or {})}  # fmt: skip
        sede_id = elemento.get("sede_id") if per_sede else None
        out = {"chiave": chiave, "documento": documento, "esito": esito, "messaggio": r.get("messaggio"),
               "immobile": immobile, "sede_id": sede_id, "percorso": None}  # fmt: skip
        uscita.append(out)
        if documento not in CV.DOCUMENTI or esito not in ("ok", "non_disponibile", "errore"):
            out["errore_copia"] = "Esito non riconosciuto"
            continue
        if esito != "ok":
            k = (chiave, documento, f"esito:{esito}")
            if k not in fatti:
                d = VisuraDocumento(ente_id=ente_id(), lavoro_id=l.id, sede_id=sede_id, catasto_id=elemento.get("catasto_id"),
                                    chiave=chiave, documento=documento, esito=esito,
                                    messaggio=str(r.get("messaggio") or "")[:500] or None, scaricato_il=adesso)  # fmt: skip
                db().add(d)
                fatti[k] = d
            continue
        file = r.get("file") if isinstance(r.get("file"), dict) else {}
        sha = str(file.get("sha256") or "").lower() or None
        k = (chiave, documento, sha)
        if sha and k in fatti:
            out["percorso"] = fatti[k].percorso
            continue
        tmp: Path | None = None
        try:
            sede = sedi.get(sede_id) if sede_id else None
            ambito = ambiti.get(sede.ambito_id) if sede is not None else None
            cartella = await asyncio.to_thread(_cartella_destinazione, radice, sede, ambito, l.utente or "")
            nome = CV.nome_file(documento, immobile, _estensione(file), adesso)
            temporanei = await asyncio.to_thread(CV.cartella_temporanei, radice)
            tmp = temporanei / f"{l.id}-{uuid.uuid4().hex}.part"
            byte, impronta = await c.scarica_file(l.lavoro_servizio or "", str(file.get("nome") or ""), tmp, sha)
            a = await asyncio.to_thread(CV.archivia, cartella, documento, nome, tmp)
            tmp = None
            await asyncio.to_thread(CV.aggiorna_indice, cartella, CV.voce_indice(
                cartella, a, documento, immobile, utente=l.utente, lavoro=l.id, quando=adesso))  # fmt: skip
        except (ErroreServizio, CV.CartellaVisureNonValida, OSError) as e:
            tutti = False
            motivo = e.messaggio if isinstance(e, ErroreServizio) else str(e) if isinstance(e, CV.CartellaVisureNonValida) \
                else f"cartella delle visure: {type(e).__name__}"  # fmt: skip
            out["errore_copia"] = motivo
            log.warning("Lavoro visure %s: %s %s non copiato: %s", l.id, chiave, documento, motivo)
            continue
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        rel = CV.relativo(radice, a.percorso)
        d = per_percorso.get(rel) or await db().scalar(select(VisuraDocumento).where(
            VisuraDocumento.ente_id == ente_id(), VisuraDocumento.percorso == rel))  # fmt: skip
        if d is None:
            d = VisuraDocumento(ente_id=ente_id(), percorso=rel)
            db().add(d)
        d.lavoro_id, d.sede_id, d.catasto_id, d.chiave, d.documento = l.id, sede_id, elemento.get("catasto_id"), chiave, documento
        d.formato, d.sha256, d.byte, d.esito, d.messaggio, d.scaricato_il = (
            CV.formato(_estensione(file)), impronta, byte, "ok", None, adesso)  # fmt: skip
        per_percorso[rel] = d
        fatti[(chiave, documento, impronta)] = d
        out["percorso"] = rel
    await db().flush()
    return uscita, tutti


def _conta(l: VisuraLavoro, stato: dict[str, Any]) -> None:
    risultati = [r for r in stato.get("risultati") or [] if isinstance(r, dict)]
    l.stato = stato.get("stato") if stato.get("stato") in ("in_coda", "in_corso", *CONCLUSI) else l.stato
    l.totale = int(stato.get("totale") or l.totale or 0)
    l.fatti = int(stato.get("fatti") or 0)
    # come fatti/totale, si contano le coppie elemento×documento (più planimetrie = una coppia):
    # ok se almeno un file, altrimenti errore se c'è un errore, altrimenti non disponibile
    coppie: dict[tuple, set] = {}
    for r in risultati:
        coppie.setdefault((r.get("chiave"), r.get("documento")), set()).add(r.get("esito"))
    esiti = ["ok" if "ok" in e else "errore" if "errore" in e else "non_disponibile" if "non_disponibile" in e else None
             for e in coppie.values()]  # fmt: skip
    l.ok, l.non_disponibili, l.errori = esiti.count("ok"), esiti.count("non_disponibile"), esiti.count("errore")
    if stato.get("messaggio"):
        l.messaggio = str(stato["messaggio"])[:500]


async def _concludi(c: ClientSister, l: VisuraLavoro) -> None:
    """Il servizio cancella i suoi file temporanei (si chiama solo con tutti i file copiati)."""
    try:
        await c.cancella_lavoro(l.lavoro_servizio or "")
    except ErroreServizio as e:
        if e.stato != HTTPStatus.NOT_FOUND:
            log.warning("Lavoro visure %s: cancellazione nel servizio non riuscita: %s", l.id, e.messaggio)
            return
    l.concluso_il = datetime.now()


async def _risposta_conclusa(l: VisuraLavoro) -> dict[str, Any]:
    return {**_lavoro_json(l), "risultati": [_documento_json(d) for d in await _documenti_del_lavoro(l)]}


async def _aggiorna_lavoro(id_: int, ferma: bool = False) -> dict[str, Any]:
    blocco = _blocchi.setdefault(id_, asyncio.Lock())
    async with blocco:
        l = await _carica_lavoro(id_)
        if l.concluso_il is not None:
            return await _risposta_conclusa(l)
        async with _client(timeout=60) as c:
            try:
                stato = await c.lavoro(l.lavoro_servizio or "")
            except ErroreServizio as e:
                if e.stato != HTTPStatus.NOT_FOUND:
                    raise _errore(e) from None
                # il servizio non ha più il lavoro (riavviato o file oltre CONSERVA_ORE): si chiude qui
                if l.stato not in CONCLUSI:
                    l.stato = "errore"
                l.messaggio = "Il servizio delle visure non ha più questo lavoro (file conservati al massimo 24 ore)"
                l.concluso_il = datetime.now()
                await db().commit()
                return await _risposta_conclusa(l)
            risultati, tutti = await _archivia(c, l, stato)
            _conta(l, stato)
            r = l.richiesta or {}
            if r.get("solo_elenco") and l.stato == "completato" and not r.get("file_elenco"):
                try:
                    await _salva_elenco(c, l, stato)
                except (OSError, CV.CartellaVisureNonValida, ErroreServizio) as e:
                    tutti = False  # il servizio tiene l'elenco: si riprova alla prossima lettura dello stato
                    l.messaggio = f"Elenco letto ma non salvato nella cartella delle visure: {type(e).__name__}"
            if ferma:
                await _concludi(c, l)
                if l.stato not in CONCLUSI:
                    l.stato = "fermato"
                _registra("LAVORO_FERMATO", f"lavoro:{l.id}", copiati=tutti)
            elif l.stato in CONCLUSI and tutti:
                await _concludi(c, l)
        await db().commit()
        return {**_lavoro_json(l), "risultati": risultati}


@bp.get("/visure/lavori/<int:id_>")
@mostra
async def lavori_stato(id_: int):
    """Stato del lavoro nel servizio; copia i file pronti nella cartella `visure` (idempotente); a lavoro
    concluso e tutto copiato il servizio cancella i suoi temporanei."""
    return await _aggiorna_lavoro(id_)


@bp.delete("/visure/lavori/<int:id_>")
@usa
async def lavori_ferma(id_: int):
    """Ferma il lavoro: prima copia i file già pronti, poi il servizio lo ferma e cancella i temporanei."""
    return await _aggiorna_lavoro(id_, ferma=True)


# --------------------------------------------------------------------------- archivio

def _prove_mia() -> str:
    return CV.nome_prove(_nome_utente())


@bp.get("/visure/archivio")
@mostra
async def archivio():
    """File della cartella di una sede (`sede_id`) o della propria cartella di prova (`prove=1`),
    per sottocartella (aggiornata, storica, mappe), con l'indice."""
    radice = await _radice()
    if request.args.get("prove") in ("1", "true", "si"):
        cartella = await asyncio.to_thread(CV.cartella_prove, radice, _nome_utente(), False)
    else:
        sede_id = request.args.get("sede_id", type=int)
        if not sede_id:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indica la sede (sede_id) o prove=1")
        sedi, ambiti = await _sedi_e_ambiti({sede_id})
        sede = sedi.get(sede_id)
        if sede is None:
            raise ErroreApi(HTTPStatus.NOT_FOUND, "Sede non trovata")
        ambito = ambiti.get(sede.ambito_id)
        cartella = await asyncio.to_thread(CV.cartella_sede, radice, ambito.numero if ambito else "", ambito.nome if ambito else "",
                                           sede.codice, sede.denominazione, False) if ambito else None  # fmt: skip
    if cartella is None:
        return {"cartella": None, "file": [], "indice": []}
    rel = CV.relativo(radice, cartella)
    file = await asyncio.to_thread(CV.elenca, cartella)
    for f in file:
        f["percorso"] = f"{rel}/{f['sottocartella']}/{f['nome']}"
    return {"cartella": rel, "file": file, "indice": await asyncio.to_thread(CV.leggi_indice, cartella)}


_MIME = {".pdf": "application/pdf", ".xml": "application/xml", ".json": "application/json", ".zip": "application/zip",
         ".csv": "text/csv; charset=utf-8",
         ".dxf": "image/vnd.dxf", ".cxf": "text/plain"}  # fmt: skip


@bp.get("/visure/archivio/file")
@mostra
async def archivio_file():
    """Un file della cartella `visure` (percorso relativo, confinato nella cartella; le cartelle di prova
    solo al loro utente)."""
    radice = await _radice()
    testo = request.args.get("percorso") or ""
    try:
        p = CV.confinato(radice, testo)
    except CV.CartellaVisureNonValida as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from None
    parti = CV.relativo(radice, p).split("/") if p.exists() else []
    if parti[:1] == [CV.PROVE] and parti[1:2] != [_prove_mia()]:
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Cartella di prova di un altro utente")
    if not parti or not p.is_file():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "File non trovato")
    contenuto = await asyncio.to_thread(p.read_bytes)
    if p.suffix.lower() == ".csv" and request.args.get("formato"):  # una tabella (il confronto del catasto) nei tre formati
        formato = formato_foglio()
        await verifica_voce("patrimonio.visure", "usa")
        titoli, righe = fogli.leggi(contenuto, p.name)
        return allegato_foglio(titoli, righe, p.stem.replace('"', "_"), formato)
    mime = _MIME.get(p.suffix.lower()) or mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    return allegato(contenuto, mime, p.name.replace('"', "_"), in_linea=request.args.get("in_linea") == "1")


def ultimi_documenti(righe: list[tuple[int, str, datetime]]) -> dict[int, dict[str, str]]:
    """{sede_id: {documento: data dell'ultimo file}} (per GET /visure/sedi)."""
    uscita: dict[int, dict[str, str]] = {}
    for sede_id, documento, quando in righe:
        if sede_id is not None and quando is not None:
            uscita.setdefault(sede_id, {})[documento] = quando.isoformat(timespec="seconds")
    return uscita


