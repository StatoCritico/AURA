"""AURA – Energia → Collegamenti: Elyx ed Ento (common/energia/collegamenti.py).

Configurazione per fonte (i segreti si scrivono e non si rileggono), prova del collegamento e sincronizzazione di
siti e contatori con anteprima e conferma. Lettura di consumi, curve e produzione (common/energia/letture.py). Fonte che
prevale: la cambia solo l'amministratore (common/energia/fonti.py). Codici delle sedi e degli impianti: griglie di
Patrimonio (energia_codici_sede, energia_codici_impianto).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
from http import HTTPStatus

from flask import Blueprint
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from auth.gruppi import permesso, richiede_voce
from deps import audit, db, db_nocobase, ente_id, impostazioni, nocobase_separato, richiede_ente_nocobase, utente
from web import ErroreApi, corpo
from common import gruppi as G
from common import percorsi, riservatezza
from common.cifratura import ErroreCifratura
from common.energia import cliente as C
from common.energia import collegamenti as E
from common.energia import curve as CU
from common.energia import fonti as FO
from common.energia import letture as L
from common.energia.registro import RegolaViolata
from common.models import Ruolo
from common.nocobase import scrittura

log = logging.getLogger("atti_api.energia")
bp = Blueprint("energia_collegamenti", __name__, url_prefix="/api/v1/energia/collegamenti")

_HTTP = None  # i test sostituiscono il client HTTP


class CollegamentoIn(BaseModel):
    url: str | None = Field(None, max_length=500)
    autenticazione: str | None = None
    intestazione: str | None = Field(None, max_length=60, pattern=r"^[A-Za-z0-9-]*$")
    utente: str | None = Field(None, max_length=200)
    url_token: str | None = Field(None, max_length=500)
    segreto: str | None = Field(None, max_length=4000)  # "" = toglie quello salvato
    url_mcp: str | None = Field(None, max_length=500)
    segreto_mcp: str | None = Field(None, max_length=4000)
    attivo: bool | None = None
    note: str | None = Field(None, max_length=4000)

    @field_validator("*", mode="before")
    @classmethod
    def _senza_spazi(cls, v):
        return v.strip() if isinstance(v, str) else v


class ProvaIn(BaseModel):
    cosa: str = Field("api", pattern="^(api|mcp)$")


class SincronizzaIn(BaseModel):
    conferma: bool = False
    siti: dict[str, int] = Field(default_factory=dict)  # sedi scelte dall'utente {riferimento del sito: id della sede}
    righe: dict[str, str] = Field(default_factory=dict)  # conferma: {chiave: impronta} viste in anteprima


class ImpostazioniIn(BaseModel):
    ordine: dict[str, list[str]]  # {ambito: fonti, prima quella che prevale}


class LeggiIn(BaseModel):
    cosa: str
    conferma: bool = False
    anni: list[int] = Field(default_factory=list, max_length=10)  # consumi
    dal: date | None = None  # curve e produzione
    al: date | None = None
    grandezze: list[str] = Field(default_factory=lambda: ["attiva_prelevata"], max_length=10)
    codici: list[str] = Field(default_factory=list, max_length=300)  # POD; vuoto = tutti
    impianti: dict[str, int] = Field(default_factory=dict)  # impianti scelti dall'utente {riferimento della fonte: id}


async def _collegamento(fonte: str, crea: bool = False) -> E.Collegamento:
    if fonte not in E.NOMI:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Fonte non prevista")
    s = db_nocobase()
    c = await s.scalar(select(E.Collegamento).where(E.Collegamento.fonte == fonte))
    if c is None:
        c = E.Collegamento(fonte=fonte, autenticazione="nessuna", attivo=False, origine="aura")
        if crea:
            c.creato_da = scrittura.utente_db(utente().username)
            s.add(c)
            await s.flush()
    return c


async def _salva(c: E.Collegamento, azione: str, dettaglio: dict) -> None:
    """Salva i dati e la traccia (mai valori né segreti), anche se sono in due database."""
    scrittura.segna_modifica(c, utente().username)
    audit(db(), utente(), "energia_collegamento", c.fonte, azione, dettaglio)
    await db_nocobase().commit()
    if nocobase_separato():
        await db().commit()


@bp.get("")
@richiede_voce("energia.collegamenti", "mostra")
async def elenco():
    richiede_ente_nocobase()
    return {"collegamenti": [E.vista(await _collegamento(f)) for f in E.NOMI],
            "cifratura": bool(impostazioni().chiave_cifratura)}  # fmt: skip


async def _impostazioni() -> dict:
    return {"ordini": await FO.vista(db_nocobase()), "modificabile": utente().ha_ruolo(Ruolo.ADMIN)}


@bp.get("/impostazioni")
@richiede_voce("energia.collegamenti", "mostra")
async def impostazioni_leggi():
    """Fonte che prevale per ogni ambito."""
    richiede_ente_nocobase()
    return await _impostazioni()


@bp.put("/impostazioni")
@richiede_voce("energia.collegamenti", "usa")
async def impostazioni_scrivi():
    richiede_ente_nocobase()
    if not utente().ha_ruolo(Ruolo.ADMIN):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "La fonte che prevale la sceglie l'amministratore")
    cambiati = {}
    try:
        for ambito, scelte in corpo(ImpostazioniIn).ordine.items():
            if await FO.imposta(db_nocobase(), ambito, scelte, utente().username):
                cambiati[ambito] = scelte
    except RegolaViolata as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    if cambiati:
        audit(db(), utente(), "energia_fonti_ordine", "ente", "MODIFICATO", cambiati)
        await db_nocobase().commit()
        if nocobase_separato():
            await db().commit()
    return await _impostazioni()


@bp.put("/<fonte>")
@richiede_voce("energia.collegamenti", "usa")
async def configura(fonte: str):
    richiede_ente_nocobase()
    dati = corpo(CollegamentoIn).model_dump(exclude_unset=True)
    for campo in ("autenticazione", "attivo"):
        if dati.get(campo, "") is None:
            del dati[campo]
    dati = {k: (v if v != "" or k in ("segreto", "segreto_mcp") else None) for k, v in dati.items()}
    if dati.get("url_mcp") and fonte != "ento":
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Questa fonte non ha un server MCP noto")
    c = await _collegamento(fonte, crea=True)
    try:
        campi = await asyncio.to_thread(E.cambia, c, dati, chiave_cifratura=impostazioni().chiave_cifratura,
                                        host_interni=impostazioni().energia_host_interni)  # fmt: skip
    except RegolaViolata as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    except ErroreCifratura as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e
    if campi:
        await _salva(c, "MODIFICATO", {"campi": campi})
    return {**E.vista(c), "avviso": next((f"Indirizzo cambiato: il {x.split()[0].replace('_', ' ')} salvato è stato tolto, riscrivilo"
                                          for x in campi if "tolto" in x), None)}  # fmt: skip


@bp.post("/<fonte>/prova")
@richiede_voce("energia.collegamenti", "usa")
async def prova(fonte: str):
    richiede_ente_nocobase()
    cosa = corpo(ProvaIn).cosa
    c = await _collegamento(fonte, crea=True)
    imp = impostazioni()
    if cosa == "mcp":  # come Archivi → Server MCP: un server esterno passa dal controllo e dal registro delle uscite
        decisione = await riservatezza.consenti_uscita(
            riservatezza.Destinazione(nome=f"Server MCP {E.NOMI[fonte]}", tipo=riservatezza.MCP, url=c.url_mcp),
            "", sessione=db(), contesto=riservatezza.ContestoUscita(contesto="prova server MCP"))  # fmt: skip
        if not decisione.consentita:
            E.segna_controllo(c, "ERRORE", decisione.motivo or "Uscita non consentita")
            await _salva(c, "PROVATO", {"cosa": cosa, "esito": c.ultimo_esito})
            return E.vista(c)
    http = _HTTP or C.crea_http(imp.energia_host_interni)
    try:
        esito = await (E.prova_mcp if cosa == "mcp" else E.prova_api)(c, chiave_cifratura=imp.chiave_cifratura, http=http)
    except ErroreCifratura as e:
        esito = "ERRORE", str(e)
    finally:
        if http is not _HTTP:
            await http.aclose()
    E.segna_controllo(c, *esito)
    await _salva(c, "PROVATO", {"cosa": cosa, "esito": c.ultimo_esito})
    return E.vista(c)


async def _attivo(fonte: str) -> E.Collegamento:
    c = await _collegamento(fonte)
    if not c.attivo:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il collegamento a {E.NOMI[fonte]} non è attivo")
    return c


@bp.post("/<fonte>/sincronizza")
@richiede_voce("energia.collegamenti", "usa")
async def sincronizza(fonte: str):
    """Anteprima delle differenze; con `conferma` rilegge la fonte e salva le sole righe scelte rimaste uguali."""
    richiede_ente_nocobase()
    dati = corpo(SincronizzaIn)
    if any(k.startswith("punto:") for k in dati.righe) and not G.basta(await permesso("energia.contatori"), G.USA):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Per aggiornare i contatori serve «Usa» su Energia → Contatori")
    c = await _attivo(fonte)
    cliente = C.CLIENTI[fonte](c)
    try:
        siti, punti = await cliente.siti(), await cliente.punti()
    except C.ErroreCollegamento as e:
        raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e
    s = db_nocobase()
    righe = await E.prepara_piano(s, fonte, siti, punti, dati.siti)
    uscita = {"righe": [r.come_dict() for r in righe], "applicata": dati.conferma}
    if dati.conferma:
        esito = await E.applica(s, fonte, righe, dati.righe, utente().username)
        c.ultima_sincronizzazione = datetime.now().replace(microsecond=0)
        await _salva(c, "SINCRONIZZATO", {"salvate": esito["salvate"], "non_salvate": len(esito["non_salvate"])})
        uscita |= esito
    return uscita


@bp.post("/<fonte>/leggi")
@richiede_voce("energia.collegamenti", "usa")
async def leggi(fonte: str):
    """Consumi mensili, curve o produzione degli impianti dalla fonte: anteprima, con `conferma` salva."""
    richiede_ente_nocobase()
    dati = corpo(LeggiIn)
    if dati.cosa not in L.COSE:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Dato non previsto (ammessi: {', '.join(L.COSE)})")
    voce, nome = ("energia.contatori", "Contatori") if dati.cosa == "consumi" else ("energia.curve", "Curve di carico")
    if not G.basta(await permesso(voce), G.USA):
        raise ErroreApi(HTTPStatus.FORBIDDEN, f"Serve «Usa» su Energia → {nome}")
    if (not dati.anni) if dati.cosa == "consumi" else (dati.dal is None or dati.al is None):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indica gli anni" if dati.cosa == "consumi" else "Indica il periodo: dal e al")
    c = await _attivo(fonte)
    cliente, s, nome_utente = C.CLIENTI[fonte](c), db_nocobase(), utente().username
    try:
        if dati.cosa == "consumi":
            esito = await L.consumi(s, fonte, cliente, dati.anni, nome_utente, dati.conferma)
        else:
            radice = await percorsi.percorso_ente(db(), ente_id(), "energia")
            async with CU.SCRITTURA:  # i file dei mesi si leggono e riscrivono: uno alla volta
                if dati.cosa == "curve":
                    esito = await L.curve(s, fonte, cliente, radice, dati.grandezze, dati.dal, dati.al, nome_utente, dati.conferma, dati.codici)
                else:
                    esito = await L.produzione(s, fonte, cliente, radice, dati.dal, dati.al, nome_utente, dati.conferma, dati.impianti)
                if dati.conferma:
                    await s.commit()
    except C.ErroreCollegamento as e:
        raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e
    except RegolaViolata as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    except OSError as e:
        log.error("Archivio delle curve non scrivibile: %s", type(e).__name__)
        raise ErroreApi(HTTPStatus.CONFLICT, "La cartella «energia» non è scrivibile: controlla Amministrazione → Configurazione → Percorsi") from e
    if dati.conferma:
        audit(db(), utente(), "energia_collegamento", fonte, "LETTO", {"cosa": dati.cosa})
        await db().commit()
    return {"cosa": dati.cosa, "applicata": dati.conferma, **esito}
