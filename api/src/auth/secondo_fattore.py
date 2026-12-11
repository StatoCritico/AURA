"""AURA S1 – secondo fattore degli amministratori: token intermedio e regole dell'accesso.

Dopo la prima verifica (password locale, Active Directory o ritorno da Keycloak) un
amministratore NON riceve la sessione ma un token intermedio breve (5 minuti), in un cookie
HttpOnly separato limitato alle API del secondo fattore, con scopo «secondo_fattore» e legato
all'utente e alla sua `token_version`. Il token intermedio è firmato con una chiave derivata
da JWT_SECRET diversa da quella della sessione: non vale come sessione per nessun'altra API.

La sessione completa di un amministratore porta l'indicazione `sf` (secondo fattore
verificato): una sessione senza (aperta prima dell'aggiornamento, o di un utente diventato
amministratore nel frattempo) non vale più e l'utente rientra con il secondo fattore
(deps.utente_corrente).

Le viste sono in routers/secondo_fattore.py; questo modulo non dipende dai router.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

import jwt
from flask import jsonify

from common import secondo_fattore as SF
from common.config import Settings
from common.models import SecondoFattore, User

ALGORITMO = "HS256"
COOKIE = "aura_secondo_fattore"
PERCORSO = "/api/v1/auth/secondo-fattore"
SCOPO = "secondo_fattore"
DURATA_MINUTI = 5


def richiesto(user: User, settings: Settings) -> bool:
    """L'utente deve passare dal secondo fattore: amministratore, con la funzione accesa."""
    return settings.secondo_fattore_amministratori and SF.amministratore(user)


def _chiave(settings: Settings) -> str:
    # chiave diversa da quella della sessione: il token intermedio non apre le altre API
    return hashlib.sha256(f"aura-secondo-fattore:{settings.jwt_secret}".encode()).hexdigest()


def crea_token_intermedio(user: User, settings: Settings, modo: str) -> str:
    ora = datetime.now(UTC)
    payload = {
        "sub": user.id,
        "ente": user.ente_id,
        "tv": user.token_version or 0,
        "scopo": SCOPO,
        "modo": modo,  # locale, ldap, keycloak: per il registro dell'accesso completato
        "iat": ora,
        "exp": ora + timedelta(minutes=DURATA_MINUTI),
    }
    return jwt.encode(payload, _chiave(settings), algorithm=ALGORITMO)


def leggi_token_intermedio(token: str | None, settings: Settings) -> dict | None:
    """Contenuto del token intermedio se valido, non scaduto e con lo scopo giusto."""
    if not token:
        return None
    try:
        payload = jwt.decode(token, _chiave(settings), algorithms=[ALGORITMO],
                             options={"require": ["exp", "sub", "scopo"]})  # fmt: skip
    except jwt.PyJWTError:
        return None
    return payload if payload.get("scopo") == SCOPO else None


def imposta_cookie(risposta, token: str, settings: Settings) -> None:
    risposta.set_cookie(COOKIE, token, max_age=DURATA_MINUTI * 60, httponly=True, secure=settings.cookie_secure,
                        samesite="Strict", path=PERCORSO)  # fmt: skip


def togli_cookie(risposta, settings: Settings) -> None:
    risposta.set_cookie(COOKIE, "", max_age=0, expires=0, httponly=True, secure=settings.cookie_secure,
                        samesite="Strict", path=PERCORSO)  # fmt: skip


def sessione_senza_secondo_fattore(user: User, payload: dict, settings: Settings) -> bool:
    """Vero se il token di sessione è di un amministratore che non è passato dal secondo
    fattore (deps.utente_corrente lo rifiuta)."""
    return richiesto(user, settings) and not payload.get("sf")


async def attivo(sessione, user: User) -> SecondoFattore | None:
    """Il secondo fattore attivato dell'utente (None se non c'è o non è confermato)."""
    riga = await sessione.get(SecondoFattore, user.id)
    return riga if riga is not None and riga.attivato_il is not None else None


async def risposta_login(sessione, user: User, settings: Settings, modo: str):
    """Risposta del login con password di un amministratore: niente sessione, solo il token
    intermedio nel suo cookie; l'app mostra l'attivazione (se il secondo fattore manca) o la
    richiesta del codice."""
    attivazione = await attivo(sessione, user) is None
    risposta = jsonify(secondo_fattore={"richiesto": True, "attivazione": attivazione, "username": user.username,
                                        "scadenza_minuti": DURATA_MINUTI})  # fmt: skip
    imposta_cookie(risposta, crea_token_intermedio(user, settings, modo), settings)
    return risposta
