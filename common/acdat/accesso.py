"""Credenziali di un collegamento: OAuth2 authorization code con PKCE (la via dello standard, con l'account della persona),
client credentials, token fisso (Bearer) e HTTP Basic dove il servizio li ammette.

I token stanno cifrati in `acdat_accessi`. Quello di rinnovo vale di solito una volta sola (Foundation API, OAuth2Examples):
il rinnovo si fa bloccando la riga, così API e worker non lo usano in due, e il nuovo si salva subito."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from datetime import timedelta
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

import httpx
from sqlalchemy import select

from common.acdat.cliente import ClienteAcdat
from common.acdat.modelli import BASIC, BEARER, CLIENT_CREDENTIALS, OAUTH2, AcdatAccesso, AcdatCollegamento
from common.acdat.rete import AccessoNecessario, ErroreAcdat, NonOfferto, NonPermesso, Politica, Rifiutata, RispostaNonValida, pulito
from common.bim.modelli import adesso
from common.cifratura import ErroreCifratura, cifra, decifra

MARGINE = timedelta(seconds=60)
RICOLLEGA = "L'accesso all'ACDat è scaduto o è stato tolto: collega di nuovo l'account"


def politica(c: AcdatCollegamento) -> Politica:
    return Politica(c.url_base, tuple(c.host_ammessi or ()), bool(c.rete_interna))


def apri(testo: str | None, chiave: str) -> str:
    if not testo:
        raise AccessoNecessario("Mancano le credenziali del collegamento")
    try:
        return decifra(testo, chiave, "Il segreto dell'ACDat")
    except ErroreCifratura as e:
        raise AccessoNecessario(str(e)) from e


def _basic(utente: str, segreto: str, codifica: bool = False) -> str:
    if codifica:  # RFC 6749, 2.3.1: per il client OAuth2 i valori sono codificati
        utente, segreto = quote(utente, safe=""), quote(segreto, safe="")
    return "Basic " + base64.b64encode(f"{utente}:{segreto}".encode()).decode()


# --- OAuth2 ----------------------------------------------------------------------------------------------


def nuovo_verificatore() -> tuple[str, str]:
    """(code_verifier, code_challenge S256) di PKCE (RFC 7636)."""
    v = secrets.token_urlsafe(48)
    return v, base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).decode().rstrip("=")


async def indirizzo_autorizzazione(cliente: ClienteAcdat, c: AcdatCollegamento, ritorno: str, stato: str, sfida: str) -> str:
    info = await cliente.informazioni_accesso()
    if not info["auth_url"] or not info["token_url"]:
        raise NonOfferto("L'ACDat non offre l'accesso OAuth2 con autorizzazione della persona")
    url = cliente.politica.controlla(info["auth_url"], "Pagina di accesso")
    parametri = {"response_type": "code", "client_id": c.client_id or "", "redirect_uri": ritorno, "state": stato, "code_challenge": sfida,
                 "code_challenge_method": "S256"}  # fmt: skip
    if c.ambito:
        parametri["scope"] = c.ambito
    return f"{url}{'&' if urlsplit(url).query else '?'}{urlencode(parametri)}"


async def _chiedi_token(cliente: ClienteAcdat, c: AcdatCollegamento, chiave: str, parametri: dict[str, str]) -> dict[str, Any]:
    info = await cliente.informazioni_accesso()
    if not info["token_url"]:
        raise NonOfferto("L'ACDat non dichiara dove si chiedono i token")
    testate = {"Content-Type": "application/x-www-form-urlencoded"}
    if c.segreto_cifrato:
        segreto = apri(c.segreto_cifrato, chiave)
        if c.segreto_nel_corpo:
            parametri = {**parametri, "client_id": c.client_id or "", "client_secret": segreto}
        else:
            testate["Authorization"] = _basic(c.client_id or "", segreto, True)
    else:
        parametri = {**parametri, "client_id": c.client_id or ""}
    r = (await cliente.canale.chiedi("POST", info["token_url"], cosa="Indirizzo dei token", credenziali=False, intestazioni=testate,
                                     contenuto=urlencode(parametri).encode(), massimo=1024 * 1024)).oggetto()  # fmt: skip
    if not isinstance(r.get("access_token"), str) or not r["access_token"]:
        raise RispostaNonValida("L'ACDat non ha dato un token di accesso")
    if str(r.get("token_type") or "bearer").lower() != "bearer":
        raise RispostaNonValida("L'ACDat usa un tipo di token che AURA non conosce")
    return r


async def token_da_codice(cliente: ClienteAcdat, c: AcdatCollegamento, chiave: str, codice: str, verificatore: str, ritorno: str) -> dict[str, Any]:
    return await _chiedi_token(cliente, c, chiave, {"grant_type": "authorization_code", "code": codice, "redirect_uri": ritorno,
                                                    "code_verifier": verificatore})  # fmt: skip


def conserva(a: AcdatAccesso, r: dict[str, Any], chiave: str, precedente: str | None = None) -> None:
    """Il token nuovo nella riga. Senza un nuovo token di rinnovo resta quello di prima (RFC 6749, 6)."""
    rinnovo = r.get("refresh_token") if isinstance(r.get("refresh_token"), str) else precedente
    a.token_cifrato = cifra(json.dumps({"accesso": r["access_token"], "rinnovo": rinnovo}), chiave)
    try:
        durata = int(r.get("expires_in") or 0)
    except (TypeError, ValueError):
        durata = 0
    a.scade_il = adesso() + timedelta(seconds=min(durata, 10 * 365 * 86400)) if durata > 0 else None
    if r.get("scope"):
        a.ambito = pulito(r["scope"], 500)
    a.valido, a.rinnovato_il = True, adesso()


class CredenzialiFisse:
    rinnovabile = False

    def __init__(self, valore: str):
        self._valore = valore

    async def intestazione(self, _rinnova: bool = False) -> str:
        return self._valore


class CredenzialiToken:
    """Token di `acdat_accessi`, rinnovato quando serve con una sessione propria."""

    rinnovabile = True

    def __init__(self, sessioni, c: AcdatCollegamento, chiave: str, user_id: str):
        self.sessioni, self.c, self.chiave, self.user_id = sessioni, c, chiave, user_id
        self.cliente: ClienteAcdat | None = None
        self._token: str | None = None
        self._scade = None

    async def intestazione(self, rinnova: bool = False) -> str:
        if self._token is None or rinnova or (self._scade is not None and self._scade - MARGINE < adesso()):
            await self._leggi(rinnova)
        return f"Bearer {self._token}"

    async def _leggi(self, rinnova: bool) -> None:
        async with self.sessioni() as db:
            a = await db.scalar(select(AcdatAccesso).where(AcdatAccesso.collegamento_id == self.c.id, AcdatAccesso.user_id == self.user_id)
                                .with_for_update())  # fmt: skip
            servizio = self.c.tipo_accesso == CLIENT_CREDENTIALS
            if a is None and servizio:
                a = AcdatAccesso(collegamento_id=self.c.id, user_id="", username=None)
                db.add(a)
            if a is None or (not servizio and (not a.valido or not a.token_cifrato)):
                raise AccessoNecessario("Collega prima il tuo account dell'ACDat" if a is None else RICOLLEGA)
            dati = json.loads(apri(a.token_cifrato, self.chiave)) if a.token_cifrato else {}
            scaduto = a.scade_il is not None and a.scade_il - MARGINE < adesso()
            # con un 401: se nel frattempo un altro processo l'ha rinnovato si usa il suo
            if not dati or scaduto or (rinnova and dati.get("accesso") == self._token):
                dati = await self._rinnova(db, a, dati, servizio)
            self._token, self._scade = dati["accesso"], a.scade_il

    async def _rinnova(self, db, a: AcdatAccesso, dati: dict[str, Any], servizio: bool) -> dict[str, Any]:
        if not servizio and not dati.get("rinnovo"):
            a.valido = False
            await db.commit()
            raise AccessoNecessario(RICOLLEGA)
        parametri = {"grant_type": "client_credentials"} if servizio else {"grant_type": "refresh_token", "refresh_token": dati["rinnovo"]}
        if servizio and self.c.ambito:
            parametri["scope"] = self.c.ambito
        try:
            r = await _chiedi_token(self.cliente, self.c, self.chiave, parametri)
        except (Rifiutata, AccessoNecessario, NonPermesso) as e:
            a.valido = False
            await db.commit()
            raise AccessoNecessario(f"{'Le credenziali del servizio sono state rifiutate' if servizio else RICOLLEGA} ({e})") from e
        conserva(a, r, self.chiave, dati.get("rinnovo"))
        await db.commit()
        return json.loads(apri(a.token_cifrato, self.chiave))


# --- cliente pronto -----------------------------------------------------------------------------------------


async def utente_da_usare(db, c: AcdatCollegamento, user_id: str | None, scrive: bool = False) -> str:
    """Con OAuth2 ognuno usa il proprio account. Le letture di chi non l'ha collegato, e i lavori automatici, usano quello
    scelto dall'amministratore (`accesso_servizio`); le scritture mai."""
    if c.tipo_accesso != OAUTH2:
        return ""
    if user_id and await db.scalar(select(AcdatAccesso.id).where(AcdatAccesso.collegamento_id == c.id, AcdatAccesso.user_id == user_id,
                                                                 AcdatAccesso.valido.is_(True))):  # fmt: skip
        return user_id
    if scrive:
        raise AccessoNecessario("Per scrivere nell'ACDat collega prima il tuo account")
    a = await db.get(AcdatAccesso, c.accesso_servizio) if c.accesso_servizio else None
    if a is None or a.collegamento_id != c.id:
        raise AccessoNecessario("Nessun account collegato: usa «Collega il mio account»"
                                + (" oppure scegli quello dei lavori automatici" if user_id is None else ""))  # fmt: skip
    if not a.valido:
        raise AccessoNecessario(RICOLLEGA)
    return a.user_id


def crea_cliente(sessioni, settings, c: AcdatCollegamento, user_id: str | None = None, *, anonimo: bool = False,
                 http: httpx.AsyncClient | None = None) -> ClienteAcdat:  # fmt: skip
    """Cliente di [c]. [user_id]: da `utente_da_usare`. [anonimo]: solo le risorse pubbliche."""
    chiave, credenziali = settings.chiave_cifratura, None
    if not anonimo:
        if c.tipo_accesso == BEARER:
            credenziali = CredenzialiFisse(f"Bearer {apri(c.segreto_cifrato, chiave)}")
        elif c.tipo_accesso == BASIC:
            credenziali = CredenzialiFisse(_basic(c.client_id or "", apri(c.segreto_cifrato, chiave)))
        else:
            credenziali = CredenzialiToken(sessioni, c, chiave, user_id or "")
    cliente = ClienteAcdat(politica(c), credenziali, http, getattr(settings, "acdat_ca_file", "") or "")
    if isinstance(credenziali, CredenzialiToken):
        credenziali.cliente = cliente
    if api := (c.capacita or {}).get("api"):
        try:
            cliente.usa(api)
        except ErroreAcdat:
            cliente.api = {}  # indirizzo non più ammesso: si riscopre
    return cliente
