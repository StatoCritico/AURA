"""AURA S1 – secondo fattore TOTP degli amministratori (progettazione/mikeoss_accesso.md).

Prima della sessione (solo con il token intermedio del cookie `aura_secondo_fattore`, valido 5
minuti, emesso dal login con password o dal ritorno da Keycloak, auth/secondo_fattore.py):

    GET  /api/v1/auth/secondo-fattore/stato                 c'è un accesso a metà? attivazione o codice
    POST /api/v1/auth/secondo-fattore/attivazione           segreto, codice QR, chiave da inserire a mano
    POST /api/v1/auth/secondo-fattore/attivazione/conferma  primo codice -> sessione + 10 codici di recupero
    POST /api/v1/auth/secondo-fattore/verifica              codice a 6 cifre o di recupero -> sessione
    POST /api/v1/auth/secondo-fattore/annulla               torna alla pagina di accesso

Con la sessione:

    GET  /api/v1/auth/secondo-fattore                       il mio secondo fattore (menu utente)
    POST /api/v1/auth/secondo-fattore/codici-recupero       nuovi codici di recupero (serve un codice)
    GET  /api/v1/amministrazione/secondo-fattore            chi l'ha attivato (Amministrazione → Organizzazione → Utenti)
    DELETE /api/v1/amministrazione/secondo-fattore/<id>     azzeramento per un altro amministratore

Codice sbagliato: 422; token intermedio mancante o scaduto: 401. I codici sbagliati contano nel blocco dei tentativi di accesso (audit_log, entità «login»).
Attivazione e azzeramento incrementano `token_version` (le sessioni aperte si chiudono).
"""

from __future__ import annotations

import logging
from datetime import datetime
from http import HTTPStatus

from flask import Blueprint, g, jsonify, make_response, request
from pydantic import BaseModel, Field
from sqlalchemy import select

from auth import secondo_fattore as sf
from auth.token import crea_token
from deps import amministratore_ente, audit, autenticato, db, ente, ente_richiesta, impostazioni, utente
from routers.auth import _fallito, _imposta_sessione, _troppi_tentativi, dati_utente
from web import ErroreApi, corpo, nessun_contenuto
from common import secondo_fattore as SF
from common.cifratura import ErroreCifratura, cifra, decifra
from common.models import Ente, SecondoFattore, User

log = logging.getLogger("atti_api.auth")

bp = Blueprint("secondo_fattore", __name__, url_prefix="/api/v1")

_SCADUTO = "Accesso scaduto: inserisci di nuovo nome utente e password"
_CODICE_ERRATO = "Codice non valido"
_TROPPI = "Troppi tentativi falliti: riprovare tra qualche minuto"


class CodiceIn(BaseModel):
    codice: str = Field(min_length=1, max_length=40)


def _cifra(segreto: str) -> str:
    try:
        return cifra(segreto, impostazioni().chiave_cifratura)
    except ErroreCifratura as e:
        log.error("Secondo fattore non attivabile: %s", e)
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Secondo fattore non disponibile: manca CHIAVE_CIFRATURA "
                        "nella configurazione dell'installazione") from e  # fmt: skip


def _decifra(riga: SecondoFattore) -> str:
    try:
        return decifra(riga.segreto_cifrato, impostazioni().chiave_cifratura, "Il segreto del secondo fattore")
    except ErroreCifratura as e:
        log.error("Segreto del secondo fattore di %s non decifrabile: %s", riga.user_id, e)
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Il secondo fattore salvato non si può leggere (CHIAVE_CIFRATURA "
                        "cambiata?): un amministratore deve azzerarlo") from e  # fmt: skip


async def _riga(sessione, user: User, per_aggiornare: bool = False) -> SecondoFattore | None:
    if per_aggiornare:  # una sola verifica alla volta per utente: lo stesso codice non vale due volte
        return await sessione.get(SecondoFattore, user.id, with_for_update=True, populate_existing=True)
    return await sessione.get(SecondoFattore, user.id)


# --- prima della sessione: token intermedio ------------------------------------------------


async def _intermedio() -> tuple[User, Ente, dict]:
    """Utente, ente e contenuto del token intermedio; 401 se manca, è scaduto, è di un altro
    ente o le sessioni dell'utente sono state revocate."""
    payload = sf.leggi_token_intermedio(request.cookies.get(sf.COOKIE), impostazioni())
    if payload is None:
        raise ErroreApi(HTTPStatus.UNAUTHORIZED, _SCADUTO)
    sessione = db()
    user = await sessione.get(User, payload["sub"])
    e = await ente_richiesta()
    if (user is None or not user.attivo or payload.get("tv", 0) != (user.token_version or 0) or e is None
            or user.ente_id != e.id or payload.get("ente") != e.id):  # fmt: skip
        raise ErroreApi(HTTPStatus.UNAUTHORIZED, _SCADUTO)
    g.ente = e
    return user, e, payload


async def _controlla_tentativi(sessione, e: Ente, user: User) -> None:
    if await _troppi_tentativi(sessione, e, user.username):
        raise ErroreApi(HTTPStatus.TOO_MANY_REQUESTS, _TROPPI)


async def _codice_errato(sessione, e: Ente, user: User):
    """422 (non 401, che vuol dire «accesso scaduto»): il codice si può reinserire."""
    await _fallito(sessione, e, user.username, "secondo_fattore")
    raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, _CODICE_ERRATO)


async def _completa(user: User, e: Ente, payload: dict, come: str, **extra):
    """Accesso completato: sessione con il secondo fattore verificato, cookie intermedio tolto."""
    sessione = db()
    user.ultimo_accesso = datetime.now()
    audit(sessione, user, "utente", user.id, "LOGIN", {"modo": payload.get("modo"), "secondo_fattore": come})
    await sessione.commit()
    log.info("Accesso di %s (%s) con il secondo fattore (%s)", user.username, e.codice, come)
    g.secondo_fattore = True
    settings = impostazioni()
    token = crea_token(user, settings, secondo_fattore=True)
    risposta = jsonify(token=token, scadenza_minuti=settings.jwt_scadenza_minuti, utente=await dati_utente(user, e),
                       **extra)  # fmt: skip
    _imposta_sessione(risposta, user, token)
    sf.togli_cookie(risposta, settings)
    return risposta


@bp.get("/auth/secondo-fattore/stato")
async def stato():
    """Per l'app all'avvio (anche dopo il ritorno da Keycloak): c'è un accesso a metà?"""
    try:
        user, _e, payload = await _intermedio()
    except ErroreApi:
        return {"richiesto": False}
    attivazione = await sf.attivo(db(), user) is None
    return {"richiesto": True, "attivazione": attivazione, "username": user.username, "modo": payload.get("modo"),
            "scadenza_minuti": sf.DURATA_MINUTI}  # fmt: skip


@bp.post("/auth/secondo-fattore/attivazione")
async def attivazione():
    """Inizio dell'attivazione obbligatoria: segreto nuovo (o quello già proposto e non ancora
    confermato), codice QR e chiave da inserire a mano."""
    user, e, _payload = await _intermedio()
    sessione = db()
    riga = await _riga(sessione, user)
    if riga is not None and riga.attivato_il is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il secondo fattore è già attivo: inserisci il codice")
    segreto = None
    if riga is not None:
        try:
            segreto = decifra(riga.segreto_cifrato, impostazioni().chiave_cifratura)
        except ErroreCifratura:
            segreto = None
    if segreto is None:
        segreto = SF.nuovo_segreto()
        if riga is None:
            riga = SecondoFattore(user_id=user.id, segreto_cifrato=_cifra(segreto))
            sessione.add(riga)
        else:
            riga.segreto_cifrato = _cifra(segreto)
        await sessione.commit()
    emittente = SF.emittente(e.nome)
    indirizzo = SF.uri(segreto, user.username, emittente)
    return {"emittente": emittente, "account": user.username, "segreto": SF.segreto_leggibile(segreto),
            "uri": indirizzo, "qr_png": SF.qr_png(indirizzo), "cifre": SF.CIFRE, "periodo": SF.PERIODO}  # fmt: skip


@bp.post("/auth/secondo-fattore/attivazione/conferma")
async def conferma_attivazione():
    """Primo codice dell'app: il secondo fattore si attiva, si consegnano i 10 codici di
    recupero (una sola volta) e si entra."""
    dati = corpo(CodiceIn)
    user, e, payload = await _intermedio()
    sessione = db()
    await _controlla_tentativi(sessione, e, user)
    riga = await _riga(sessione, user, per_aggiornare=True)
    if riga is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Attivazione non iniziata: ricarica la pagina")
    if riga.attivato_il is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il secondo fattore è già attivo: inserisci il codice")
    passo = SF.verifica(_decifra(riga), dati.codice, riga.ultimo_passo)
    if passo is None:
        await _codice_errato(sessione, e, user)
    codici = SF.nuovi_codici_recupero()
    adesso = datetime.now()
    riga.attivato_il = adesso
    riga.ultimo_passo = passo
    riga.codici_recupero = [SF.impronta(c) for c in codici]
    riga.codici_generati_il = adesso
    riga.ultimo_uso = adesso
    user.token_version = (user.token_version or 0) + 1  # le sessioni aperte si chiudono
    audit(sessione, user, "utente", user.id, "SECONDO_FATTORE_ATTIVATO", {"modo": payload.get("modo")})
    return await _completa(user, e, payload, "attivazione", codici_recupero=codici,
                           testo_codici=SF.testo_codici(codici, SF.emittente(e.nome), user.username, adesso))  # fmt: skip


@bp.post("/auth/secondo-fattore/verifica")
async def verifica():
    """Codice a 6 cifre dell'app di autenticazione, oppure uno dei codici di recupero (vale
    una volta sola)."""
    dati = corpo(CodiceIn)
    user, e, payload = await _intermedio()
    sessione = db()
    await _controlla_tentativi(sessione, e, user)
    riga = await _riga(sessione, user, per_aggiornare=True)
    if riga is None or riga.attivato_il is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il secondo fattore non è ancora attivo: completa l'attivazione")
    extra = {}
    if SF.sembra_totp(dati.codice):
        passo = SF.verifica(_decifra(riga), dati.codice, riga.ultimo_passo)
        if passo is None:
            await _codice_errato(sessione, e, user)
        riga.ultimo_passo = passo
        come = "codice"
    else:
        rimaste = SF.usa_codice_recupero(riga.codici_recupero, dati.codice)
        if rimaste is None:
            await _codice_errato(sessione, e, user)
        riga.codici_recupero = rimaste
        come = "recupero"
        extra["codici_recupero_rimasti"] = len(rimaste)
        audit(sessione, user, "utente", user.id, "SECONDO_FATTORE_RECUPERO", {"rimasti": len(rimaste)})
    riga.ultimo_uso = datetime.now()
    return await _completa(user, e, payload, come, **extra)


@bp.post("/auth/secondo-fattore/annulla")
async def annulla():
    """«Torna all'accesso»: il token intermedio si cancella."""
    risposta = make_response(nessun_contenuto())
    sf.togli_cookie(risposta, impostazioni())
    return risposta


# --- con la sessione ---------------------------------------------------------------------


def _descrizione(riga: SecondoFattore | None) -> dict:
    attivo = riga is not None and riga.attivato_il is not None
    return {
        "attivo": attivo,
        "attivato_il": riga.attivato_il.isoformat(timespec="seconds") if attivo else None,
        "codici_rimasti": len(riga.codici_recupero or []) if attivo else 0,
        "codici_generati_il": riga.codici_generati_il.isoformat(timespec="seconds")
        if attivo and riga.codici_generati_il else None,
        "ultimo_uso": riga.ultimo_uso.isoformat(timespec="seconds") if attivo and riga.ultimo_uso else None,
    }


@bp.get("/auth/secondo-fattore")
@autenticato(modulo=None)
async def mio():
    """Il mio secondo fattore (menu utente → Secondo fattore)."""
    user = utente()
    return {**_descrizione(await _riga(db(), user)), "obbligatorio": sf.richiesto(user, impostazioni())}


@bp.post("/auth/secondo-fattore/codici-recupero")
@autenticato(modulo=None)
async def rigenera_codici():
    """Nuovi 10 codici di recupero (quelli vecchi non valgono più); serve un codice dell'app."""
    dati = corpo(CodiceIn)
    sessione = db()
    user = await sessione.merge(utente())
    await _controlla_tentativi(sessione, ente(), user)
    riga = await _riga(sessione, user, per_aggiornare=True)
    if riga is None or riga.attivato_il is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il secondo fattore non è attivo")
    passo = SF.verifica(_decifra(riga), dati.codice, riga.ultimo_passo)
    if passo is None:  # 422: la sessione resta aperta
        await _codice_errato(sessione, ente(), user)
    codici = SF.nuovi_codici_recupero()
    adesso = datetime.now()
    riga.ultimo_passo = passo
    riga.codici_recupero = [SF.impronta(c) for c in codici]
    riga.codici_generati_il = adesso
    audit(sessione, user, "utente", user.id, "SECONDO_FATTORE_CODICI")
    await sessione.commit()
    return {**_descrizione(riga), "codici_recupero": codici,
            "testo_codici": SF.testo_codici(codici, SF.emittente(ente().nome), user.username, adesso)}  # fmt: skip


@bp.get("/amministrazione/secondo-fattore")
@amministratore_ente
async def elenco_amministrazione():
    """Utenti dell'ente con il secondo fattore attivato (id -> data di attivazione)."""
    righe = (await db().execute(
        select(SecondoFattore.user_id, SecondoFattore.attivato_il)
        .join(User, User.id == SecondoFattore.user_id)
        .where(User.ente_id == ente().id, SecondoFattore.attivato_il.is_not(None))
    )).all()  # fmt: skip
    return {
        "obbligatorio": impostazioni().secondo_fattore_amministratori,
        "utenti": {r.user_id: r.attivato_il.isoformat(timespec="seconds") for r in righe},
    }


@bp.delete("/amministrazione/secondo-fattore/<utente_id>")
@amministratore_ente
async def azzera(utente_id: str):
    """Azzera il secondo fattore di un altro utente (telefono perso o cambiato): al prossimo
    accesso, se è amministratore, lo attiva di nuovo. Le sue sessioni si chiudono."""
    sessione = db()
    io = utente()
    if utente_id == io.id:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il proprio secondo fattore lo azzera un altro amministratore "
                        "(o, se sei l'unico, deploy/enti.py azzera-secondo-fattore)")  # fmt: skip
    altro = await sessione.get(User, utente_id)
    if altro is None or altro.ente_id != ente().id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Utente non trovato")
    riga = await sessione.get(SecondoFattore, altro.id)
    if riga is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "L'utente non ha un secondo fattore da azzerare")
    await sessione.delete(riga)
    altro.token_version = (altro.token_version or 0) + 1
    audit(sessione, io, "utente", altro.id, "SECONDO_FATTORE_AZZERATO", {"username": altro.username})
    await sessione.commit()
    log.warning("Secondo fattore di %s (%s) azzerato da %s", altro.username, ente().codice, io.username)
    return nessun_contenuto()
