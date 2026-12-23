"""Accesso: utenti locali, Active Directory o Keycloak (AURA) dell'ente del dominio,
sessione in cookie.

AURA: chi accede la prima volta con Active Directory o Keycloak viene creato e messo nel
gruppo Visitatori; i ruoli interni derivano dal gruppo (common/gruppi.py), assegnato in
Amministrazione -> Organizzazione -> Utenti. Lo stesso utente può entrare sia con AD sia con Keycloak (stesso
nome utente).

L'ente si ricava dal dominio della richiesta solo qui (e per la configurazione pubblica):
dopo l'accesso è scritto nel token. Da un dominio che non è di un ente non si accede.
"""

import asyncio
import logging
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Literal

from urllib.parse import quote

from flask import Blueprint, g, jsonify, make_response, redirect, request
from ldap3.core.exceptions import LDAPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import DateTime, func, select

from auth import password as pw
import jwt

from auth.ldap import ConfigLdap
from auth.oidc import ClienteOidc, ConfigOidc, ErroreOidc, nuova_richiesta, utente_da_claims
from auth import secondo_fattore as sf
from auth.token import ALGORITMO, COOKIE, crea_token
from deps import (
    audit,
    autenticato,
    db,
    dominio_richiesta,
    ente_richiesta,
    impostazioni,
    risorse,
    utente,
)
from schemas import UtenteOut
from web import ErroreApi, corpo, nessun_contenuto
from common import gruppi as G
from common.cifratura import ErroreCifratura, decifra
from common.models import AuditLog, Ente, OrigineUtente, Ruolo, Struttura, User

log = logging.getLogger("atti_api.auth")

bp = Blueprint("auth", __name__, url_prefix="/api/v1/auth")


def config_ldap(ente: Ente | None) -> ConfigLdap | None:
    if ente is None or not ente.ldap_json:
        return None
    try:
        return ConfigLdap.model_validate(ente.ldap_json)
    except ValidationError:
        log.error("Configurazione Active Directory dell'ente %s non valida", ente.codice)
        return None


def config_oidc(ente: Ente | None) -> ConfigOidc | None:
    """Keycloak dell'ente (Amministrazione -> Accesso) o, se non configurato, quello
    dell'installazione (KEYCLOAK_*). oidc_json = {"disattivato": true} lo spegne per l'ente."""
    if ente is None:
        return None
    o = ente.oidc_json or {}
    if o.get("disattivato"):
        return None
    if o.get("issuer") and o.get("client_id"):
        segreto = None
        if o.get("client_secret_cifrato"):
            try:
                segreto = decifra(o["client_secret_cifrato"], impostazioni().chiave_cifratura, "Il segreto di Keycloak")
            except ErroreCifratura:
                log.error("Segreto di Keycloak dell'ente %s non decifrabile", ente.codice)
                return None
        return ConfigOidc(issuer=o["issuer"].rstrip("/"), client_id=o["client_id"], client_secret=segreto,
                          scope=o.get("scope") or "openid profile email", etichetta=o.get("etichetta") or "Keycloak")  # fmt: skip
    s = impostazioni()
    if s.keycloak_issuer and s.keycloak_client_id:
        return ConfigOidc(issuer=s.keycloak_issuer.rstrip("/"), client_id=s.keycloak_client_id,
                          client_secret=s.keycloak_client_secret or None, scope=s.keycloak_scope)  # fmt: skip
    return None


@bp.get("/ente")
async def ente_pubblico():
    """Ente del dominio e modi di accesso, per la pagina di login (senza autenticazione)."""
    ente = await ente_richiesta()
    if ente is None:
        return {"ente": None, "dominio": dominio_richiesta(), "accesso_locale": False, "accesso_ldap": False,
                "accesso_keycloak": False}  # fmt: skip
    ldap = config_ldap(ente)
    oidc = config_oidc(ente)
    return {
        "ente": {"codice": ente.codice, "nome": ente.nome, "assistenza": ente.assistenza},
        "dominio": dominio_richiesta(),
        "accesso_locale": ente.accesso_locale,
        "accesso_ldap": ldap is not None,
        "dominio_ldap": ldap.dominio if ldap else None,
        "accesso_keycloak": oidc is not None,
        "etichetta_keycloak": oidc.etichetta if oidc else None,
    }


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=500)
    # ldap: account di dominio; locale: utente dell'app. Se manca, AD quando c'è.
    modo: Literal["ldap", "locale"] | None = None


async def _troppi_tentativi(sessione, ente: Ente, username: str) -> bool:
    s = impostazioni()
    # ora del database, la stessa con cui sono registrati i tentativi
    adesso = await sessione.scalar(select(func.now(type_=DateTime)))
    dal = adesso - timedelta(minutes=s.login_finestra_minuti)
    falliti = await sessione.scalar(
        select(func.count(AuditLog.id)).where(
            AuditLog.entita == "login",
            AuditLog.azione == "FALLITO",
            AuditLog.entita_id == username.lower(),
            AuditLog.ente_id == ente.id,
            AuditLog.created_at >= dal,
        )
    )
    return (falliti or 0) >= s.login_tentativi


async def _fallito(sessione, ente: Ente, username: str, motivo: str) -> None:
    sessione.add(
        AuditLog(
            ente_id=ente.id,
            entita="login",
            entita_id=username.lower(),
            azione="FALLITO",
            dettaglio={"motivo": motivo, "ip": request.remote_addr, "dominio": dominio_richiesta()},
        )
    )
    await sessione.commit()


async def _login_ldap(sessione, ente: Ente, config: ConfigLdap, dati: LoginIn) -> User | None:
    try:
        # il bind LDAP è bloccante: gira in un thread per non fermare l'event loop
        utente_ad = await asyncio.to_thread(
            risorse().authenticator(config).autentica, dati.username, dati.password
        )
    except LDAPException as e:
        raise ErroreApi(
            HTTPStatus.SERVICE_UNAVAILABLE, "Server di autenticazione non raggiungibile"
        ) from e
    if utente_ad is None:
        return None
    return await _utente_esterno(
        sessione, ente, OrigineUtente.LDAP, utente_ad.username, utente_ad.nome_completo, utente_ad.email,
        utente_ad.ufficio,
    )  # fmt: skip


async def _utente_esterno(sessione, ente: Ente, origine: str, username: str, nome: str | None,
                          email: str | None, ufficio: str | None = None) -> User:  # fmt: skip
    """Provisioning just-in-time (Active Directory o Keycloak): l'utente nuovo va in
    Visitatori; anagrafica aggiornata a ogni accesso, ruoli riallineati al gruppo."""
    user = await sessione.scalar(select(User).where(User.ente_id == ente.id, User.username == username))
    if user is None:
        user = User(ente_id=ente.id, username=username, origine=origine, ruoli=[])
        sessione.add(user)
        await G.nuovo_utente_esterno(sessione, user)
        log.info("Nuovo utente %s (%s, %s) in Visitatori", username, origine, ente.codice)
    elif user.origine == OrigineUtente.LOCALE:
        log.warning("%s esiste come utente locale dell'ente %s", username, ente.codice)
        raise ErroreApi(HTTPStatus.CONFLICT, "Esiste già un utente locale con questo nome")
    elif not user.attivo:
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Utente disattivato")
    else:
        await G.allinea_ruoli(sessione, user)
    if nome:
        user.nome_completo = nome
    if email:
        user.email = email
    if ufficio:  # senza Reparto in Active Directory resta quello indicato nel profilo
        user.ufficio = ufficio
    return user


async def _login_locale(sessione, ente: Ente, dati: LoginIn) -> User | None:
    if not ente.accesso_locale:
        return None
    user = await sessione.scalar(
        select(User).where(
            User.ente_id == ente.id,
            User.username == dati.username.strip().lower(),
            User.origine == OrigineUtente.LOCALE,
        )
    )
    if user is None:
        return None
    ok, da_rigenerare = pw.verifica(user.password_hash, dati.password)
    if not ok:
        return None
    if not user.attivo:
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Utente disattivato")
    if da_rigenerare:  # hash ereditato (Werkzeug o bcrypt): si porta al formato attuale
        user.password_hash = pw.calcola(dati.password)
    await G.allinea_ruoli(sessione, user)
    return user


async def dati_utente(user: User, ente: Ente) -> dict:
    """Utente con l'ente su cui lavora, i moduli abilitati, il gruppo AURA e il permesso di
    ogni voce del menu principale (`voci`: chiave -> usa | mostra | inattivo)."""
    sessione = db()
    gruppo, voci = await G.voci_utente(sessione, user)
    if sessione.new:  # gruppi predefiniti appena creati per l'ente
        await sessione.commit()
    if Ruolo.ADMIN in (user.ruoli or []):
        voci = {v: G.USA for v in G.VOCI}
    return {
        **UtenteOut.model_validate(user).model_dump(mode="json"),
        "cambio_password": user.cambio_password,
        "gruppo": {"id": gruppo.id, "codice": gruppo.codice, "nome": gruppo.nome},
        "voci": voci,
        "ente": {
            "id": ente.id,
            "codice": ente.codice,
            "nome": ente.nome,
            "moduli": ente.moduli_json or [],
            "logo": ente.logo_mime is not None,  # l'app lo usa come icona e come sfondo
            "assistenza": ente.assistenza,  # testo per l'assistenza agli utenti
        },
    }


def _imposta_sessione(risposta, user: User, token: str | None = None) -> None:
    settings = impostazioni()
    token = token or crea_token(user, settings, secondo_fattore=g.get("secondo_fattore", False))
    risposta.set_cookie(
        COOKIE,
        token,
        max_age=settings.jwt_scadenza_minuti * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="Strict",
        path="/api",
    )


async def _risposta_con_sessione(user: User, ente: Ente, stato=HTTPStatus.OK):
    settings = impostazioni()
    token = crea_token(user, settings, secondo_fattore=g.get("secondo_fattore", False))
    risposta = jsonify(token=token, scadenza_minuti=settings.jwt_scadenza_minuti, utente=await dati_utente(user, ente))
    risposta.status_code = stato
    _imposta_sessione(risposta, user, token)
    return risposta


@bp.post("/login")
async def login():
    dati = corpo(LoginIn)
    sessione = db()
    ente = await ente_richiesta()
    if ente is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Questo indirizzo non è associato a un ente")
    if await _troppi_tentativi(sessione, ente, dati.username):
        raise ErroreApi(
            HTTPStatus.TOO_MANY_REQUESTS,
            "Troppi tentativi falliti: riprovare tra qualche minuto",
        )
    config = config_ldap(ente)
    usa_ldap = dati.modo == "ldap" or (dati.modo is None and config is not None)
    if usa_ldap:
        if config is None:
            raise ErroreApi(HTTPStatus.BAD_REQUEST, "Accesso con Active Directory non configurato")
        user = await _login_ldap(sessione, ente, config, dati)
    else:
        user = await _login_locale(sessione, ente, dati)
    if user is None:
        await _fallito(sessione, ente, dati.username, "credenziali")
        raise ErroreApi(HTTPStatus.UNAUTHORIZED, "Credenziali non valide")
    if sf.richiesto(user, impostazioni()):  # AURA S1: amministratore, secondo fattore
        await sessione.commit()
        return await sf.risposta_login(sessione, user, impostazioni(), "ldap" if usa_ldap else "locale")
    user.ultimo_accesso = datetime.now()
    await sessione.flush()
    audit(sessione, user, "utente", user.id, "LOGIN", {"modo": "ldap" if usa_ldap else "locale"})
    await sessione.commit()
    log.info("Accesso di %s (%s) con ruoli %s", user.username, ente.codice, ", ".join(user.ruoli or []))
    return await _risposta_con_sessione(user, ente)


@bp.post("/logout")
def logout():
    risposta = make_response(nessun_contenuto())
    # stessi attributi del cookie di accesso (Secure, SameSite, HttpOnly): alcuni browser non
    # sostituiscono un cookie Secure con uno che non lo è, e l'utente resterebbe dentro
    risposta.set_cookie(COOKIE, "", max_age=0, expires=0, path="/api", httponly=True,
                        secure=impostazioni().cookie_secure, samesite="Strict")  # fmt: skip
    sf.togli_cookie(risposta, impostazioni())  # AURA S1: anche un accesso a metà
    return risposta


# --- Keycloak (OpenID Connect) ---------------------------------------------------------

COOKIE_OIDC = "aura_oidc"
_PERCORSO_OIDC = "/api/v1/auth/oidc"
_DURATA_OIDC = 600  # secondi per completare il login su Keycloak


def _redirect_uri() -> str:
    """Indirizzo di ritorno registrato nel client di Keycloak: dominio della richiesta (dopo
    X-Forwarded-* dell'Ingress), così ogni ente usa il proprio."""
    return f"{request.scheme}://{request.host}{_PERCORSO_OIDC}/callback"


def _torna_all_app(errore: str | None = None):
    """Rimanda il browser all'app; con un errore, la pagina di login lo mostra."""
    destinazione = "/" if errore is None else f"/?accesso_errore={quote(errore)}"
    risposta = redirect(destinazione, code=HTTPStatus.FOUND)
    risposta.delete_cookie(COOKIE_OIDC, path=_PERCORSO_OIDC)
    return risposta


@bp.get("/oidc/inizia")
async def oidc_inizia():
    """Avvia l'accesso con Keycloak: rimanda alla pagina di login del realm (PKCE S256)."""
    ente = await ente_richiesta()
    config = config_oidc(ente)
    if config is None:
        return _torna_all_app("Accesso con Keycloak non configurato per questo ente")
    richiesta = nuova_richiesta()
    try:
        url = await ClienteOidc(risorse().oidc_http, config).url_autorizzazione(_redirect_uri(), richiesta)
    except ErroreOidc as e:
        log.warning("Keycloak non disponibile per %s: %s", ente.codice, e)
        return _torna_all_app(str(e))
    settings = impostazioni()
    stato = jwt.encode(
        {**richiesta, "ente": ente.id, "exp": datetime.now().astimezone() + timedelta(seconds=_DURATA_OIDC)},
        settings.jwt_secret, algorithm=ALGORITMO,
    )  # fmt: skip
    risposta = redirect(url, code=HTTPStatus.FOUND)
    # Lax: il cookie deve tornare con il redirect da Keycloak (navigazione da un altro sito)
    risposta.set_cookie(COOKIE_OIDC, stato, max_age=_DURATA_OIDC, httponly=True, secure=settings.cookie_secure,
                        samesite="Lax", path=_PERCORSO_OIDC)  # fmt: skip
    return risposta


@bp.get("/oidc/callback")
async def oidc_callback():
    """Ritorno da Keycloak: verifica, scambio del codice, utente, sessione, ritorno all'app."""
    settings = impostazioni()
    ente = await ente_richiesta()
    if ente is None:
        return _torna_all_app("Questo indirizzo non è associato a un ente")
    if request.args.get("error"):
        motivo = request.args.get("error_description") or request.args.get("error")
        return _torna_all_app(f"Accesso con Keycloak non riuscito: {motivo}")
    try:
        stato = jwt.decode(request.cookies.get(COOKIE_OIDC, ""), settings.jwt_secret, algorithms=[ALGORITMO])
    except jwt.PyJWTError:
        return _torna_all_app("Accesso scaduto o non valido: riprova")
    if stato.get("ente") != ente.id or stato.get("state") != request.args.get("state") or not request.args.get("code"):
        return _torna_all_app("Accesso non valido (state diverso): riprova")
    config = config_oidc(ente)
    if config is None:
        return _torna_all_app("Accesso con Keycloak non configurato per questo ente")
    cliente = ClienteOidc(risorse().oidc_http, config)
    try:
        token = await cliente.scambia_codice(request.args["code"], _redirect_uri(), stato["verifier"])
        claims = await cliente.valida_id_token(token["id_token"], stato["nonce"])
        claims = {**await cliente.userinfo(token.get("access_token", "")), **claims}
        dati = utente_da_claims(claims)
    except ErroreOidc as e:
        log.warning("Accesso con Keycloak non riuscito (%s): %s", ente.codice, e)
        return _torna_all_app(str(e))
    sessione = db()
    try:
        user = await _utente_esterno(sessione, ente, OrigineUtente.OIDC, dati.username, dati.nome_completo, dati.email)
    except ErroreApi as e:
        await sessione.rollback()
        return _torna_all_app(e.detail)
    if sf.richiesto(user, settings):  # AURA S1: amministratore, secondo fattore nell'app
        await sessione.commit()
        risposta = _torna_all_app()
        sf.imposta_cookie(risposta, sf.crea_token_intermedio(user, settings, "keycloak"), settings)
        return risposta
    user.ultimo_accesso = datetime.now()
    await sessione.flush()
    audit(sessione, user, "utente", user.id, "LOGIN", {"modo": "keycloak"})
    await sessione.commit()
    log.info("Accesso di %s (%s) con Keycloak, gruppo %s", user.username, ente.codice, user.gruppo_id)
    risposta = _torna_all_app()
    _imposta_sessione(risposta, user)
    return risposta


@bp.get("/me")
@autenticato(modulo=None)
async def me():
    return await dati_utente(utente(), g.ente)


class ProfiloIn(BaseModel):
    ufficio: str | None = Field(default=None, max_length=255)
    decreto_incarico: str | None = Field(default=None, max_length=255)
    struttura_id: str | None = None  # solo se l'utente non ne ha ancora una


@bp.put("/profilo")
@autenticato(modulo=None)
async def profilo():
    """Settore (se Active Directory non lo dà) e decreto di incarico dell'utente, usati per
    precompilare gli atti. La struttura organizzativa l'utente la sceglie una sola volta, se
    non ce l'ha: da lei dipendono proposte e monitoraggio dell'anticorruzione, quindi poi la
    cambia solo l'amministratore (Amministrazione → Organizzazione → Utenti)."""
    dati = corpo(ProfiloIn)
    sessione = db()
    user = await sessione.merge(utente())
    user.ufficio = (dati.ufficio or "").strip() or None
    user.decreto_incarico = (dati.decreto_incarico or "").strip() or None
    if dati.struttura_id and dati.struttura_id != user.struttura_id:
        if user.struttura_id is not None:
            raise ErroreApi(HTTPStatus.CONFLICT, "La struttura è già assegnata: per cambiarla rivolgiti all'amministratore")
        s = await sessione.get(Struttura, dati.struttura_id)
        if s is None or s.ente_id != g.ente.id or not s.attiva:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Struttura non trovata")
        user.struttura_id = s.id
    audit(
        sessione, user, "utente", user.id, "PROFILO",
        {"ufficio": user.ufficio, "decreto_incarico": user.decreto_incarico, "struttura_id": user.struttura_id},
    )  # fmt: skip
    await sessione.commit()
    return await dati_utente(user, g.ente)


class PasswordIn(BaseModel):
    attuale: str = Field(min_length=1, max_length=500)
    nuova: str = Field(min_length=1, max_length=500)


@bp.put("/password")
@autenticato(modulo=None)
async def cambia_password():
    """Cambio della propria password (solo utenti locali): le altre sessioni si chiudono.
    È l'unica operazione ammessa con la password iniziale ancora da cambiare."""
    dati = corpo(PasswordIn)
    sessione = db()
    user = await sessione.merge(utente())
    if user.origine != OrigineUtente.LOCALE:
        raise ErroreApi(HTTPStatus.BAD_REQUEST, "La password di dominio si cambia in Active Directory")
    ok, _ = pw.verifica(user.password_hash, dati.attuale)
    if not ok:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Password attuale non corretta")
    if errore := pw.controlla_nuova(dati.nuova, user.ruoli):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, errore)
    if dati.nuova == dati.attuale:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La nuova password deve essere diversa")
    user.password_hash = pw.calcola(dati.nuova)
    user.cambio_password = False
    user.token_version = (user.token_version or 0) + 1
    audit(sessione, user, "utente", user.id, "PASSWORD")
    await sessione.commit()
    return await _risposta_con_sessione(user, g.ente)
