"""Accesso con Keycloak (OpenID Connect): authorization code flow con PKCE.

Il flusso passa tutto dall'API, che è un client "confidential" del realm (il segreto non
arriva mai al browser):

1. `/auth/oidc/inizia`: si generano state, nonce e code_verifier, salvati in un cookie
   firmato di breve durata, e si rimanda il browser alla pagina di login di Keycloak;
2. `/auth/oidc/callback`: Keycloak torna con il codice; l'API controlla lo state, scambia il
   codice (con il code_verifier e il segreto) all'endpoint dei token, verifica la firma
   dell'id_token con le chiavi pubbliche del realm (JWKS), l'issuer, l'audience e il nonce,
   legge username, email e nome e apre la sessione come per gli altri modi di accesso.

Gli indirizzi degli endpoint si leggono dal documento di discovery dell'issuer
(`<issuer>/.well-known/openid-configuration`), tenuto in memoria per qualche minuto.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
import jwt
from pydantic import BaseModel, Field, field_validator

log = logging.getLogger("atti_api.auth")

_CACHE_SECONDI = 600
_cache: dict[str, tuple[float, dict]] = {}  # url -> (scadenza, documento)
_ALGORITMI = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512"]


class ErroreOidc(Exception):
    """Errore del collegamento a Keycloak o di un token non valido (messaggio per l'utente)."""


class ConfigKeycloakIn(BaseModel):
    """Configurazione di Keycloak scritta dall'amministratore dell'ente."""

    issuer: str = Field(min_length=1, max_length=500, pattern=r"^https?://\S+$")
    client_id: str = Field(min_length=1, max_length=255)
    # None o vuoto: resta quello salvato (il segreto non esce mai dall'API)
    client_secret: str | None = Field(default=None, max_length=500)
    scope: str = Field(default="openid profile email", max_length=255)
    etichetta: str = Field(default="Keycloak", max_length=50)  # testo del pulsante di accesso

    @field_validator("issuer")
    @classmethod
    def _senza_barra(cls, v: str) -> str:
        return v.strip().rstrip("/")

    @field_validator("scope")
    @classmethod
    def _con_openid(cls, v: str) -> str:
        parti = v.split()
        return " ".join(parti if "openid" in parti else ["openid", *parti])


@dataclass
class ConfigOidc:
    issuer: str
    client_id: str
    client_secret: str | None = None
    scope: str = "openid profile email"
    etichetta: str = "Keycloak"


@dataclass
class UtenteOidc:
    username: str
    nome_completo: str | None = None
    email: str | None = None
    gruppi: list[str] | None = None


def _b64(dati: bytes) -> str:
    return base64.urlsafe_b64encode(dati).rstrip(b"=").decode()


def nuova_richiesta() -> dict[str, str]:
    """state, nonce e code_verifier (RFC 7636: 43-128 caratteri) di un nuovo accesso."""
    return {"state": secrets.token_urlsafe(24), "nonce": secrets.token_urlsafe(24), "verifier": secrets.token_urlsafe(64)}


def challenge(verifier: str) -> str:
    return _b64(hashlib.sha256(verifier.encode()).digest())


class ClienteOidc:
    def __init__(self, http: httpx.AsyncClient, config: ConfigOidc):
        self.http = http
        self.config = config

    async def _json(self, metodo: str, url: str, **kwargs) -> dict:
        try:
            r = await self.http.request(metodo, url, **kwargs)
        except httpx.HTTPError as e:
            raise ErroreOidc(f"Keycloak non raggiungibile: {e.__class__.__name__}") from e
        if r.status_code >= 400:
            dettaglio = ""
            try:
                corpo = r.json()
                dettaglio = corpo.get("error_description") or corpo.get("error") or ""
            except ValueError:
                pass
            log.warning("Keycloak %s %s -> %d %s", metodo, url, r.status_code, dettaglio)
            raise ErroreOidc(f"Keycloak ha risposto {r.status_code}{': ' + dettaglio if dettaglio else ''}")
        try:
            return r.json()
        except ValueError as e:
            raise ErroreOidc("Risposta di Keycloak non leggibile") from e

    async def _in_cache(self, url: str) -> dict:
        adesso = time.monotonic()
        trovato = _cache.get(url)
        if trovato and trovato[0] > adesso:
            return trovato[1]
        documento = await self._json("GET", url)
        _cache[url] = (adesso + _CACHE_SECONDI, documento)
        return documento

    async def discovery(self) -> dict:
        d = await self._in_cache(f"{self.config.issuer}/.well-known/openid-configuration")
        if (d.get("issuer") or "").rstrip("/") != self.config.issuer:
            raise ErroreOidc("L'issuer dichiarato da Keycloak non corrisponde a quello configurato")
        for campo in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not d.get(campo):
                raise ErroreOidc(f"Discovery di Keycloak senza {campo}")
        return d

    async def url_autorizzazione(self, redirect_uri: str, richiesta: dict[str, str]) -> str:
        d = await self.discovery()
        parametri = {
            "response_type": "code",
            "client_id": self.config.client_id,
            "redirect_uri": redirect_uri,
            "scope": self.config.scope,
            "state": richiesta["state"],
            "nonce": richiesta["nonce"],
            "code_challenge": challenge(richiesta["verifier"]),
            "code_challenge_method": "S256",
        }
        separatore = "&" if "?" in d["authorization_endpoint"] else "?"
        return f"{d['authorization_endpoint']}{separatore}{urlencode(parametri)}"

    async def scambia_codice(self, codice: str, redirect_uri: str, verifier: str) -> dict:
        d = await self.discovery()
        dati = {
            "grant_type": "authorization_code",
            "code": codice,
            "redirect_uri": redirect_uri,
            "client_id": self.config.client_id,
            "code_verifier": verifier,
        }
        if self.config.client_secret:
            dati["client_secret"] = self.config.client_secret
        token = await self._json("POST", d["token_endpoint"], data=dati, headers={"Accept": "application/json"})
        if not token.get("id_token"):
            raise ErroreOidc("Keycloak non ha restituito l'id_token (manca lo scope openid?)")
        return token

    async def _chiave(self, id_token: str):
        d = await self.discovery()
        try:
            intestazione = jwt.get_unverified_header(id_token)
        except jwt.PyJWTError as e:
            raise ErroreOidc("id_token non valido") from e
        if intestazione.get("alg") not in _ALGORITMI:
            raise ErroreOidc(f"Algoritmo dell'id_token non ammesso: {intestazione.get('alg')}")
        for tentativo in range(2):  # le chiavi del realm possono essere cambiate: si rilegge una volta
            if tentativo:
                _cache.pop(d["jwks_uri"], None)
            jwks = await self._in_cache(d["jwks_uri"])
            for k in jwks.get("keys", []):
                if k.get("use", "sig") == "sig" and (intestazione.get("kid") is None or k.get("kid") == intestazione.get("kid")):
                    try:
                        return jwt.PyJWK.from_dict(k).key, intestazione["alg"]
                    except jwt.PyJWTError:
                        continue
        raise ErroreOidc("Chiave di firma dell'id_token non trovata tra quelle del realm")

    async def valida_id_token(self, id_token: str, nonce: str) -> dict:
        chiave, algoritmo = await self._chiave(id_token)
        try:
            claims = jwt.decode(
                id_token, chiave, algorithms=[algoritmo], audience=self.config.client_id,
                issuer=self.config.issuer, leeway=60, options={"require": ["exp", "iat", "sub"]},
            )  # fmt: skip
        except jwt.PyJWTError as e:
            raise ErroreOidc(f"id_token non valido: {e}") from e
        if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
            raise ErroreOidc("id_token non valido: nonce diverso")
        return claims

    async def userinfo(self, access_token: str) -> dict:
        """Dati dell'utente dall'endpoint userinfo (se c'è): completano quelli dell'id_token."""
        d = await self.discovery()
        if not d.get("userinfo_endpoint") or not access_token:
            return {}
        try:
            return await self._json("GET", d["userinfo_endpoint"], headers={"Authorization": f"Bearer {access_token}"})
        except ErroreOidc:
            log.info("Userinfo di Keycloak non disponibile: si usano i dati dell'id_token")
            return {}


def utente_da_claims(claims: dict) -> UtenteOidc:
    username = (claims.get("preferred_username") or claims.get("email") or "").strip().lower()
    if not username:
        raise ErroreOidc("Keycloak non ha indicato il nome utente (preferred_username)")
    nome = claims.get("name") or " ".join(x for x in (claims.get("given_name"), claims.get("family_name")) if x) or None
    gruppi = claims.get("groups")
    return UtenteOidc(
        username=username[:100],
        nome_completo=nome,
        email=claims.get("email") or None,
        gruppi=[str(x) for x in gruppi] if isinstance(gruppi, list) else None,
    )
