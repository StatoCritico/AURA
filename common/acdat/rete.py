"""Richieste HTTP verso un ACDat. L'indirizzo lo scrive l'amministratore, ma molti altri arrivano dalle risposte del servizio
(API su un altro host, scaricamento, invio delle parti, reindirizzamenti): si trattano come dati non fidati.

- https obbligatorio; http solo con l'eccezione `rete_interna` e solo verso indirizzi privati;
- solo l'host del collegamento e quelli aggiunti dall'amministratore (`host_ammessi`, anche `.dominio`);
- mai loopback, link-local, metadati del cloud, multicast; gli indirizzi privati solo con `rete_interna`. L'indirizzo IP si
  controlla nel momento in cui ci si collega (niente DNS rebinding) e ci si collega proprio a quello controllato;
- i reindirizzamenti si seguono a mano, solo per le letture, con gli stessi controlli;
- le credenziali vanno solo alle origini delle API dichiarate, mai agli host di deposito dei file;
- dimensione massima di ogni risposta. Niente proxy: l'indirizzo contattato sarebbe quello del proxy."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
import ssl
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

MAX_JSON = 32 * 1024 * 1024
MAX_REINDIRIZZAMENTI = 3
MAX_URL = 4000
TEMPI = httpx.Timeout(20.0, connect=6.0)
# indirizzi dei metadati che non sono link-local: Alibaba, Azure, Oracle, AWS su IPv6
_METADATI = {ipaddress.ip_address(x) for x in ("100.100.100.200", "168.63.129.16", "192.0.0.192", "fd00:ec2::254")}
_NOMI_VIETATI = ("localhost", "metadata", "metadata.google.internal")
_SPAZI = re.compile(r"[\s\\\x00-\x1f\x7f]")


class ErroreAcdat(Exception):
    """Messaggio per l'utente, senza segreti. `stato` = codice HTTP del servizio, se ha risposto."""

    def __init__(self, messaggio: str, stato: int | None = None):
        super().__init__(messaggio)
        self.stato = stato


class IndirizzoRifiutato(ErroreAcdat):
    """Indirizzo non ammesso: ritentare non serve, decide l'amministratore."""


class Irraggiungibile(ErroreAcdat):
    """Spento, lento o in errore: più tardi può funzionare."""


class AccessoNecessario(ErroreAcdat):
    """Manca l'accesso, o è scaduto e non si rinnova."""


class NonPermesso(ErroreAcdat):
    """403: l'account collegato non può."""


class NonOfferto(ErroreAcdat):
    """404, 405, 501: il servizio non ha questa risorsa."""


class Rifiutata(ErroreAcdat):
    """Altri 4xx: la richiesta non va bene."""


class RispostaNonValida(ErroreAcdat):
    """Risposta fuori dallo standard o troppo grande."""


# --- indirizzi ------------------------------------------------------------------------------------------


def origine(url: str) -> tuple[str, str, int]:
    u = urlsplit(url)
    return u.scheme.lower(), (u.hostname or "").lower(), u.port or (443 if u.scheme.lower() == "https" else 80)


def ip_ammesso(ip: str, rete_interna: bool) -> bool:
    i = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(i, ipaddress.IPv6Address):
        if i.ipv4_mapped:
            i = i.ipv4_mapped
        elif i.sixtofour or i.teredo or i in ipaddress.ip_network("64:ff9b::/96"):
            return False  # un indirizzo IPv4 nascosto dentro un IPv6
    if i in _METADATI or i.is_loopback or i.is_link_local or i.is_multicast or i.is_unspecified or i.is_reserved:
        return False
    return i.is_global or (rete_interna and i.is_private)


def _privato(ip: str) -> bool:
    i = ipaddress.ip_address(ip.split("%")[0])
    return not (getattr(i, "ipv4_mapped", None) or i).is_global


async def risolvi(host: str, porta: int) -> list[str]:
    try:
        r = await asyncio.get_running_loop().getaddrinfo(host, porta, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError) as e:
        raise Irraggiungibile(f"Il nome {host} non si trova nel DNS") from e
    return list(dict.fromkeys(x[4][0] for x in r))


def normalizza_host(testo: str) -> str | None:
    """«host», «host:porta» o «.dominio»; None se non è valido."""
    t = (testo or "").strip().lower().rstrip(".")
    return t if re.fullmatch(r"\.?[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*(:\d{1,5})?", t) else None


@dataclass(frozen=True)
class Politica:
    """Dove può andare un collegamento."""

    base: str
    host_ammessi: tuple[str, ...] = ()
    rete_interna: bool = False

    def _host_ok(self, url: str) -> bool:
        schema, host, porta = origine(url)
        if (host, porta) == origine(self.base)[1:]:
            return True
        solita = porta == (443 if schema == "https" else 80)
        for a in self.host_ammessi:
            nome, _, p = a.partition(":")
            if (int(p) == porta if p else solita) and (host.endswith(nome) and host != nome[1:] if nome.startswith(".") else host == nome):
                return True
        return False

    def controlla(self, url: Any, cosa: str = "Indirizzo") -> str:
        """Controlli che non hanno bisogno del DNS; restituisce l'indirizzo."""
        if not isinstance(url, str) or not url or len(url) > MAX_URL or _SPAZI.search(url):
            raise IndirizzoRifiutato(f"{cosa}: indirizzo mancante o scritto male")
        try:
            u = urlsplit(url)
            schema, host, _ = origine(url)
        except ValueError as e:
            raise IndirizzoRifiutato(f"{cosa}: indirizzo scritto male") from e
        if schema not in ("https", "http") or not host:
            raise IndirizzoRifiutato(f"{cosa}: serve un indirizzo https")
        if u.username is not None or u.password is not None:
            raise IndirizzoRifiutato(f"{cosa}: niente credenziali nell'indirizzo")
        if schema == "http" and not self.rete_interna:
            raise IndirizzoRifiutato(f"{cosa}: serve https (http solo con l'eccezione per la rete interna)")
        if host in _NOMI_VIETATI or host.endswith(".localhost"):
            raise IndirizzoRifiutato(f"{cosa}: {host} non è ammesso")
        try:
            if not ip_ammesso(host, self.rete_interna):
                raise IndirizzoRifiutato(f"{cosa}: {host} è un indirizzo non ammesso")
        except ValueError:
            pass  # è un nome
        if not self._host_ok(url):
            raise IndirizzoRifiutato(f"{cosa}: il servizio usa {host}, che non è tra gli host ammessi del collegamento")
        return url

    async def controlla_dns(self, url: str, cosa: str = "Indirizzo") -> None:
        schema, host, porta = origine(url)
        for ip in await risolvi(host, porta):
            if not ip_ammesso(ip, self.rete_interna):
                raise IndirizzoRifiutato(f"{cosa}: {host} porta a un indirizzo della rete interna o riservato"
                                         + ("" if self.rete_interna else " (serve l'eccezione per la rete interna)"))  # fmt: skip
            if schema == "http" and not _privato(ip):
                raise IndirizzoRifiutato(f"{cosa}: http è ammesso solo verso la rete interna; {host} è su Internet")


class _Rete(httpcore.AsyncNetworkBackend):
    """Risolve il nome, controlla TUTTI gli indirizzi e si collega a uno di quelli controllati."""

    def __init__(self, rete_interna: bool):
        self.rete_interna = rete_interna
        self._sotto = httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        host = host.decode() if isinstance(host, bytes) else host
        indirizzi = await risolvi(host, port)
        if not indirizzi or not all(ip_ammesso(ip, self.rete_interna) for ip in indirizzi):
            raise IndirizzoRifiutato(f"{host} porta a un indirizzo non ammesso")
        errore: Exception | None = None
        for ip in indirizzi[:4]:
            try:
                return await self._sotto.connect_tcp(ip, port, timeout=timeout, local_address=local_address, socket_options=socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as e:
                errore = e
        raise errore

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise IndirizzoRifiutato("Indirizzo non ammesso")

    async def sleep(self, seconds: float) -> None:
        await self._sotto.sleep(seconds)


class _Trasporto(httpx.AsyncHTTPTransport):
    def __init__(self, politica: Politica, ca_file: str = ""):
        contesto = ssl.create_default_context(cafile=ca_file or None)
        if ca_file:  # la CA interna si aggiunge a quelle pubbliche
            contesto.load_default_certs()
        contesto.minimum_version = ssl.TLSVersion.TLSv1_2
        super().__init__(verify=contesto, trust_env=False)
        self._pool = httpcore.AsyncConnectionPool(ssl_context=contesto, max_connections=8, network_backend=_Rete(politica.rete_interna))


def crea_http(politica: Politica, ca_file: str = "") -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=_Trasporto(politica, ca_file), timeout=TEMPI, trust_env=False, follow_redirects=False)


# --- richieste -------------------------------------------------------------------------------------------


@dataclass
class Risposta:
    stato: int
    corpo: bytes
    intestazioni: httpx.Headers = field(default_factory=httpx.Headers)
    url: str = ""

    def json(self) -> Any:
        try:
            return json.loads(self.corpo)
        except (ValueError, RecursionError) as e:
            raise RispostaNonValida("La risposta non è in JSON", self.stato) from e

    def oggetto(self) -> dict[str, Any]:
        d = self.json()
        if not isinstance(d, dict):
            raise RispostaNonValida("Risposta del servizio fuori dallo standard OpenCDE", self.stato)
        return d

    def elenco(self) -> list[dict[str, Any]]:
        d = self.json()
        if not isinstance(d, list):
            raise RispostaNonValida("Risposta del servizio fuori dallo standard OpenCDE: atteso un elenco", self.stato)
        return [x for x in d if isinstance(x, dict)]


def pulito(testo: Any, massimo: int = 200) -> str:
    """Testo arrivato da fuori, da mostrare in un messaggio."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]", " ", str(testo or "")).split())[:massimo]


def errore_http(stato: int, corpo: bytes) -> ErroreAcdat:
    """Dalla risposta di errore di OpenCDE ({message}) o di OAuth2 ({error, error_description})."""
    detto = ""
    try:
        d = json.loads(corpo[:20_000])
        if isinstance(d, dict):
            detto = pulito(d.get("message") or d.get("error_description") or d.get("error"))
    except (ValueError, RecursionError):
        pass
    dice = f": «{detto}»" if detto else ""
    if stato == 401:
        return AccessoNecessario(f"L'ACDat chiede di nuovo l'accesso (401){dice}", stato)
    if stato == 403:
        return NonPermesso(f"L'account collegato non ha il permesso (403){dice}", stato)
    if stato in (404, 405, 410, 501):
        return NonOfferto(f"L'ACDat non ha questa risorsa ({stato}){dice}", stato)
    if stato in (408, 425, 429) or stato >= 500:
        return Irraggiungibile(f"L'ACDat è in errore o occupato ({stato}){dice}", stato)
    if 300 <= stato < 400:
        return RispostaNonValida(f"L'ACDat rimanda a un altro indirizzo ({stato}) dove non è previsto", stato)
    return Rifiutata(f"L'ACDat ha rifiutato la richiesta ({stato}){dice}", stato)


class Canale:
    """Richieste di un collegamento. [credenziali]: oggetto con `async intestazione(rinnova: bool) -> str | None`."""

    def __init__(self, politica: Politica, credenziali=None, http: httpx.AsyncClient | None = None, ca_file: str = ""):
        self.politica = politica
        self.credenziali = credenziali
        self._mio = http is None
        self.http = http or crea_http(politica, ca_file)
        self.origini = {origine(politica.base)}  # dove vanno le credenziali: base e API dichiarate

    async def chiudi(self) -> None:
        if self._mio:
            await self.http.aclose()

    def fidati(self, urls: Iterable[str]) -> None:
        self.origini.update(origine(self.politica.controlla(u, "API dichiarata")) for u in urls)

    @asynccontextmanager
    async def flusso(self, metodo: str, url: str, *, cosa: str = "Indirizzo", credenziali: bool = True, intestazioni: dict[str, str] | None = None,
                     contenuto: Any = None, tempi: httpx.Timeout | None = None, _rinnova: bool = False) -> AsyncIterator[httpx.Response]:  # fmt: skip
        """La risposta finale (anche di errore), da leggere dentro il blocco."""
        attuale = url
        for _ in range(MAX_REINDIRIZZAMENTI + 1):
            self.politica.controlla(attuale, cosa)
            if self._mio and attuale.lower().startswith("http:"):
                await self.politica.controlla_dns(attuale, cosa)
            testate = {"Accept-Encoding": "identity", "User-Agent": "AURA-OpenCDE/1.0", **(intestazioni or {})}
            if credenziali and self.credenziali is not None and origine(attuale) in self.origini:
                if valore := await self.credenziali.intestazione(_rinnova):
                    testate["Authorization"] = valore
            r = await self._apri(metodo, attuale, testate, contenuto, tempi)
            try:
                if r.is_redirect and metodo == "GET":
                    attuale, cosa = urljoin(attuale, r.headers.get("Location", "")), "Reindirizzamento"
                    continue
                yield r
                return
            finally:
                await r.aclose()
        raise RispostaNonValida("Troppi reindirizzamenti")

    async def _apri(self, metodo, url, testate, contenuto, tempi) -> httpx.Response:
        try:
            richiesta = self.http.build_request(metodo, url, headers=testate, content=contenuto, timeout=tempi or TEMPI)
            return await self.http.send(richiesta, stream=True, auth=None)
        except httpx.TimeoutException as e:
            raise Irraggiungibile("L'ACDat non risponde nel tempo massimo") from e
        except httpx.HTTPError as e:
            if isinstance(e.__cause__, ssl.SSLError) or "CERTIFICATE" in str(e).upper():
                raise Irraggiungibile("Il certificato dell'ACDat non è valido per AURA (scaduto, o di una CA interna: ACDAT_CA_FILE)") from e
            raise Irraggiungibile(f"L'ACDat non è raggiungibile ({type(e).__name__})") from e
        except (httpx.InvalidURL, UnicodeError) as e:
            raise IndirizzoRifiutato("Indirizzo scritto male") from e

    @staticmethod
    async def leggi(r: httpx.Response, massimo: int) -> bytes:
        dati = bytearray()
        try:
            async for blocco in r.aiter_bytes():
                dati += blocco
                if len(dati) > massimo:
                    raise RispostaNonValida(f"Risposta dell'ACDat troppo grande (oltre {massimo // 1024 // 1024} MB)", r.status_code)
        except httpx.TimeoutException as e:
            raise Irraggiungibile("L'ACDat non risponde nel tempo massimo") from e
        except httpx.HTTPError as e:
            raise Irraggiungibile(f"Collegamento con l'ACDat interrotto ({type(e).__name__})") from e
        return bytes(dati)

    async def chiedi(self, metodo: str, url: str, *, corpo: Any = None, massimo: int = MAX_JSON, ammessi: tuple[int, ...] = (), **altro) -> Risposta:
        """Richiesta con risposta in memoria. Gli stati di errore non [ammessi] diventano eccezioni. Con un 401 il token si
        rinnova una volta sola."""
        testate = {"Accept": "application/json", **(altro.pop("intestazioni", None) or {})}
        contenuto = altro.pop("contenuto", None)
        if corpo is not None:
            contenuto = json.dumps(corpo, ensure_ascii=False).encode()
            testate["Content-Type"] = "application/json"
        for rinnova in (False, True):
            async with self.flusso(metodo, url, intestazioni=testate, contenuto=contenuto, _rinnova=rinnova, **altro) as r:
                dati = await self.leggi(r, massimo)
                risposta = Risposta(r.status_code, dati, r.headers, str(r.url))
            if risposta.stato == 401 and not rinnova and altro.get("credenziali", True) and getattr(self.credenziali, "rinnovabile", False):
                continue
            break
        if risposta.stato not in ammessi and not 200 <= risposta.stato < 300:
            raise errore_http(risposta.stato, risposta.corpo)
        return risposta
