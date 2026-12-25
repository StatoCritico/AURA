"""AURA – Contabilità → Gestionale contabile (23/12/2026, progettazione/aura_contabilita.md, common/contabilita/gestionale).

Configurazione (i segreti si scrivono e non si rileggono), WSDL da indirizzo o da file, mappatura assistita, prova con la
risposta ripulita dalle credenziali, sincronizzazione con anteprima e conferma, registro. Indirizzi, credenziali e mappatura li
cambia solo l'amministratore; con «Usa» si prova e si sincronizza.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from auth.gruppi import permesso, richiede_voce
from deps import audit, db, db_nocobase, ente_id, impostazioni, richiede_ente_nocobase, utente
from routers.contabilita_comune import contratto
from web import ErroreApi, allegato, corpo, limite_righe
from common import gruppi as G
from common.cifratura import ErroreCifratura
from common.contabilita.gestionale import adattatore as A
from common.contabilita.gestionale import collegamento as CO
from common.contabilita.gestionale import mappatura as MA
from common.contabilita.gestionale import sincronizza as SI
from common.contabilita.gestionale import soap as S
from common.contabilita.gestionale import wsdl as W
from common.contabilita.gestionale.modelli import SOAP, CollegamentoContabile, Sincronizzazione
from common.contabilita.numeri import testo
from common.models import Ruolo

log = logging.getLogger("atti_api.contabilita")
bp = Blueprint("contabilita_collegamento", __name__, url_prefix="/api/v1/contabilita")
VOCE = "contabilita.collegamento"

_HTTP = None  # i test sostituiscono il client HTTP


class ConfigurazioneIn(BaseModel):
    nome: str | None = Field(None, max_length=100)
    tipo: str | None = None
    cartella: str | None = Field(None, max_length=400)
    url_wsdl: str | None = Field(None, max_length=500)
    endpoint: str | None = Field(None, max_length=500)
    autenticazione: str | None = None
    utente: str | None = Field(None, max_length=200)
    intestazione: str | None = Field(None, max_length=60, pattern=r"^[A-Za-z0-9-]*$")
    segreto: str | None = Field(None, max_length=4000)  # "" = toglie quello salvato
    attivo: bool | None = None
    intervallo_ore: int | None = Field(None, ge=1, le=720)
    ora: int | None = Field(None, ge=0, le=23)
    automatico: bool | None = None
    note: str | None = Field(None, max_length=4000)

    @field_validator("nome", "cartella", "url_wsdl", "endpoint", "utente", "intestazione", "note", mode="before")
    @classmethod
    def _senza_spazi(cls, v):
        return v.strip() if isinstance(v, str) else v


class MappaturaIn(BaseModel):
    mappatura: dict[str, Any]


class PropostaIn(BaseModel):
    funzione: str
    operazione: str | None = Field(None, max_length=400)


class ProvaIn(BaseModel):
    funzione: str | None = None
    parametri: dict[str, str] = Field(default_factory=dict)
    mappa: dict[str, Any] | None = None  # funzione non ancora salvata, da provare prima di salvarla


class EsitoIn(BaseModel):
    avvenuta: bool
    numero: str | None = Field(None, max_length=60)


class SincronizzaIn(BaseModel):
    conferma: bool = False
    contratto_id: int | None = None
    dal: date | None = None
    al: date | None = None
    righe: dict[str, str] = Field(default_factory=dict, max_length=20000)  # {chiave: impronta} viste in anteprima


def _solo_admin() -> None:
    if not utente().ha_ruolo(Ruolo.ADMIN):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Il collegamento al gestionale lo configura l'amministratore")


def _vista(c: CollegamentoContabile) -> dict[str, Any]:
    return {**CO.vista(c), "cifratura": bool(impostazioni().chiave_cifratura), "modificabile": utente().ha_ruolo(Ruolo.ADMIN),
            "host_interni": bool(impostazioni().contabilita_host_interni.strip())}  # fmt: skip


async def _salva(c: CollegamentoContabile, azione: str, dettaglio: dict[str, Any]) -> None:
    c.aggiornato_da = utente().username
    db().add(c)
    await db().flush()
    audit(db(), utente(), "contab_collegamento", c.id, azione, dettaglio)  # mai valori né segreti
    await db().commit()
    await db().refresh(c)


class _Http:
    """Client HTTP del collegamento, chiuso alla fine (non quello dei test)."""

    async def __aenter__(self):
        self.http = _HTTP or S.crea_http_da(impostazioni())
        return self.http

    async def __aexit__(self, *_):
        if self.http is not _HTTP:
            await self.http.aclose()


@bp.get("/collegamento")
@richiede_voce(VOCE, "mostra")
async def leggi():
    return _vista(await CO.dell_ente(db(), ente_id()))


@bp.put("/collegamento")
@richiede_voce(VOCE, "usa")
async def configura():
    _solo_admin()
    dati = corpo(ConfigurazioneIn).model_dump(exclude_unset=True)
    dati = {k: None if v == "" and k != "segreto" else v for k, v in dati.items()}
    for campo in ("tipo", "autenticazione", "attivo", "automatico"):
        if dati.get(campo, "") is None:
            del dati[campo]
    c = await CO.dell_ente(db(), ente_id())
    try:
        campi = await asyncio.to_thread(CO.cambia, c, dati, chiave_cifratura=impostazioni().chiave_cifratura, host_interni=impostazioni().contabilita_host_interni)
    except CO.ConfigurazioneNonValida as e:
        await db().rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    except ErroreCifratura as e:
        await db().rollback()
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e
    if campi:
        await _salva(c, "MODIFICATO", {"campi": campi})
    tolti = [x for x, y in (("la password salvata", "segreto tolto"), ("il WSDL letto", "wsdl tolto")) if any(k.startswith(y) for k in campi)]
    avviso = f"Indirizzo cambiato: {' e '.join(tolti)} non valgono più, vanno rimessi" if tolti else None
    return {**_vista(c), "avviso": avviso}


@bp.post("/collegamento/wsdl")
@richiede_voce(VOCE, "usa")
async def wsdl():
    """Legge il WSDL dall'indirizzo salvato o dai file caricati (`file`: WSDL, XSD o uno zip)."""
    _solo_admin()
    c, massimo = await CO.dell_ente(db(), ente_id()), impostazioni().upload_max_mb * 1024 * 1024
    file, totale = [], 0
    for f in request.files.getlist("file")[: W.MAX_DOCUMENTI]:
        dati = f.read(massimo + 1)
        totale += len(dati)
        if totale > massimo:
            raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"File oltre {impostazioni().upload_max_mb} MB in tutto")
        file.append((f.filename or "servizio.wsdl", dati))
    segreto = bool(c.segreto_cifrato)
    try:
        async with _Http() as http:
            await CO.leggi_wsdl(c, http, file or None, chiave_cifratura=impostazioni().chiave_cifratura, host_interni=impostazioni().contabilita_host_interni)
    except (S.ErroreSoap, ErroreCifratura) as e:
        await db().rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    c.tipo = SOAP
    await _salva(c, "WSDL_LETTO", {"operazioni": len(c.struttura["operazioni"]), "da_file": bool(file)})
    return {**_vista(c), "avviso": "Il servizio è su un altro sito: riscrivi la password" if segreto and not c.segreto_cifrato else None}


async def _con_wsdl() -> CollegamentoContabile:
    c = await CO.dell_ente(db(), ente_id())
    if not c.struttura:
        raise ErroreApi(HTTPStatus.CONFLICT, "Riferimenti non ancora disponibili: leggi prima il WSDL del gestionale")
    return c


@bp.get("/collegamento/operazioni")
@richiede_voce(VOCE, "mostra")
async def operazioni():
    """Operazioni del WSDL letto; con `chiave` i campi di quella."""
    c = await _con_wsdl()
    if chiave := request.args.get("chiave"):
        try:
            o = W.operazione(c.struttura, chiave)
        except S.ErroreSoap as e:
            raise ErroreApi(HTTPStatus.NOT_FOUND, str(e)) from e
        return {"chiave": chiave, "ingresso": W.piatti(o["ingresso"]["campi"]), "uscita": W.piatti(o["uscita"]["campi"])}
    return {"operazioni": [{k: o[k] for k in ("chiave", "servizio", "porta", "nome", "testo", "soap", "stile", "uso")} | {"scrive": MA.sembra_scrittura(o["nome"])}
                           for o in c.struttura["operazioni"]]}  # fmt: skip


@bp.post("/collegamento/proposta")
@richiede_voce(VOCE, "usa")
async def proposta():
    """Operazioni che somigliano a una funzione; con `operazione`, l'abbinamento dei campi proposto."""
    dati = corpo(PropostaIn)
    if dati.funzione not in MA.FUNZIONI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Funzione non prevista")
    c = await _con_wsdl()
    if not dati.operazione:
        return {"probabili": MA.operazioni_probabili(dati.funzione, c.struttura)}
    try:
        return MA.proponi(dati.funzione, W.operazione(c.struttura, dati.operazione))
    except S.ErroreSoap as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, str(e)) from e


@bp.put("/collegamento/mappatura")
@richiede_voce(VOCE, "usa")
async def scrivi_mappatura():
    """Salva la mappatura (anche importata da un file JSON). Quella incompleta si salva, ma la funzione resta ferma."""
    _solo_admin()
    dati = corpo(MappaturaIn).mappatura
    if len(json.dumps(dati)) > 500_000:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Mappatura troppo grande")
    c = await CO.dell_ente(db(), ente_id())
    era_attivo = bool(c.attivo)
    try:
        m = CO.imposta_mappatura(c, dati)
    except CO.ConfigurazioneNonValida as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    await _salva(c, "MAPPATURA", {"funzioni": sorted(m.funzioni), "sessione": m.sessione is not None, "verificata": m.verificata})
    return {**_vista(c), "avviso": "La mappatura non è completa: il collegamento è stato disattivato" if era_attivo and not c.attivo else None}


@bp.get("/collegamento/mappatura/esporta")
@richiede_voce(VOCE, "mostra")
async def esporta_mappatura():
    """La mappatura in JSON, da conservare o portare in un'altra installazione. Non contiene credenziali."""
    c = await CO.dell_ente(db(), ente_id())
    return allegato(json.dumps(CO.mappa(c).model_dump(exclude_defaults=True) | {"versione": 1}, ensure_ascii=False, indent=2), "application/json", "mappatura_gestionale.json")


def _json(v: Any) -> Any:
    if isinstance(v, Decimal):
        return testo(v)
    if isinstance(v, bytes):
        return f"[file di {len(v)} byte]"
    return v.isoformat() if isinstance(v, date) else v


def _parametri(funzione: str, dati: dict[str, str]) -> dict[str, Any]:
    uscita: dict[str, Any] = {}
    noti = {d.nome: d for d in MA.FUNZIONI[funzione].parametri}
    for k, v in dati.items():
        if not v.strip():
            continue
        if k not in noti:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Parametro non previsto: {k}")
        try:
            uscita[k] = MA.leggi_data(v) if noti[k].tipo == "data" else v.strip()[:200]
        except ValueError as e:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{noti[k].etichetta}: {e}") from e
    return uscita


@bp.post("/collegamento/prova")
@richiede_voce(VOCE, "usa")
async def prova():
    """Senza `funzione`: accesso e stato generale. Con `funzione`: una chiamata vera (una pagina), con i dati estratti e i messaggi
    scambiati, ripuliti dalle credenziali."""
    dati = corpo(ProvaIn)
    c, imp = await CO.dell_ente(db(), ente_id()), impostazioni()
    if not dati.funzione:
        try:
            async with _Http() as http:
                esito = await CO.prova_generale(c, imp, http)
        except (S.ErroreSoap, ErroreCifratura) as e:
            esito = "ERRORE", str(e)
        CO.segna_controllo(c, *esito)
        await _salva(c, "PROVATO", {"esito": c.ultimo_esito})
        return _vista(c)
    if dati.funzione not in MA.FUNZIONI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Funzione non prevista")
    if dati.mappa is not None:
        _solo_admin()
    valori, uscita, ad = _parametri(dati.funzione, dati.parametri), {"funzione": dati.funzione}, None
    try:
        async with _Http() as http:
            ad = CO.crea_adattatore(c, imp, http)
            if dati.mappa is not None and isinstance(ad, A.AdattatoreSoap):
                ad.mappa = MA.leggi(ad.mappa.model_dump() | {"funzioni": {dati.funzione: dati.mappa}})
            if isinstance(ad, A.AdattatoreSoap) and ad.cliente:
                r = await MA.esegui(dati.funzione, ad.mappa, ad.struttura, ad.cliente, valori, una_pagina=True)
            else:
                r = await ad.esegui(dati.funzione, **valori)
        uscita |= {"esito": "OK" if r.righe else "PARZIALE", "righe": [{k: _json(v) for k, v in x.items()} for x in r.righe[:20]], "quante": len(r.righe),
                   "messaggio": None if r.righe else "Il gestionale ha risposto, ma la mappatura non ha trovato dati: controlla i percorsi nella risposta",
                   "avvisi": r.avvisi}  # fmt: skip
    except (S.ErroreSoap, ErroreCifratura, ValueError) as e:
        uscita |= {"esito": "ERRORE", "messaggio": str(e), "righe": [], "quante": 0, "avvisi": []}
    cliente = getattr(ad, "cliente", None)
    if cliente is not None:
        segreti = cliente.segreti()
        uscita |= {"messaggio": S.ripulisci(uscita["messaggio"], segreti) if uscita["messaggio"] else None,
                   "richiesta": S.ripulisci(cliente.ultima_richiesta, segreti), "risposta": S.ripulisci(cliente.ultima_risposta, segreti)}  # fmt: skip
    audit(db(), utente(), "contab_collegamento", c.id or "nuovo", "PROVATO", {"funzione": dati.funzione, "esito": uscita["esito"]})
    await db().commit()
    return uscita


@bp.post("/collegamento/sincronizza")
@richiede_voce(VOCE, "usa")
async def sincronizza():
    """Anteprima; con `conferma` rilegge la fonte e registra le sole righe scelte rimaste uguali."""
    richiede_ente_nocobase()
    dati, imp, avviata = corpo(SincronizzaIn), impostazioni(), datetime.now().replace(microsecond=0)
    if dati.conferma and not G.basta(await permesso("contabilita.fatture"), G.USA):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Per registrare le fatture serve «Usa» su Contabilità → Fatture")
    if dati.dal and dati.al and dati.dal > dati.al:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il periodo finisce prima di cominciare")
    if dati.contratto_id:
        await contratto(dati.contratto_id)
    c = await CO.dell_ente(db(), ente_id())
    if not c.attivo:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il collegamento non è attivo" if CO.pronto(c) else A.MANCANO)
    s, sd = db(), db_nocobase()
    registro = {"origine": "manuale", "utente": utente().username, "contratto_id": dati.contratto_id, "dal": dati.dal, "al": dati.al}
    try:
        async with _Http() as http:
            ad = CO.crea_adattatore(c, imp, http)
            piano = await SI.prepara(s, sd, ente_id(), ad, contratto_id=dati.contratto_id, dal=dati.dal, al=dati.al)
            uscita = {"righe": [v.come_dict() for v in piano.voci if v.esito != SI.INVARIATA][:2000], "conteggi": piano.conteggi(), "avvisi": piano.avvisi,
                      "errori": piano.errori, "applicata": dati.conferma}  # fmt: skip
            if dati.conferma:
                esito = await SI.applica(s, sd, ente_id(), ad, piano, dati.righe, utente().username, archivio_dir=imp.archivio_dir, massimo=imp.upload_max_mb * 1024 * 1024)
                giro = SI.annota(s, c, piano, esito, avviata, **registro)
                c.ultimo_giro = giro.conclusa_il
                await _salva(c, "SINCRONIZZATO", {k: esito[k] for k in ("registrate", "aggiornate")} | {"non_salvate": len(esito["non_salvate"])})
                uscita |= esito
    except (S.ErroreSoap, ErroreCifratura) as e:
        await db().rollback()
        if dati.conferma:
            c = await CO.dell_ente(db(), ente_id())
            SI.annota(db(), c, None, None, avviata, errore=str(e), **registro)
            await db().commit()
        raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e
    return uscita


@bp.get("/collegamento/sincronizzazioni")
@richiede_voce(VOCE, "mostra")
async def registro():
    righe = (await db().scalars(select(Sincronizzazione).where(Sincronizzazione.ente_id == ente_id()).order_by(Sincronizzazione.avviata_il.desc()).limit(limite_righe(50)))).all()
    return {"giri": [SI.vista_giro(r) for r in righe]}

