"""Richieste HTTP in uscita verso indirizzi indicati dagli utenti, protette da SSRF: solo
http/https verso indirizzi pubblici, ogni reindirizzamento verificato, IP effettivamente
contattato controllato (difesa dal DNS rebinding), dimensione massima. Impediscono di usare
l'API o il worker per raggiungere la rete interna (database, servizi Docker, metadata del cloud).
Su httpx asincrono.

Usata da: trasparenza (pagine e documenti da analizzare), Monitor convenzioni, Archivi → Popola
(elenco ISTAT, indirizzario ANNCSU, file ANAC). NON va usata per i server MCP, per il servizio
visure e per il server SearXNG della ricerca web: li configura l'amministratore e stanno di solito
nella rete interna di Docker. Per questi ultimi `motivo_rifiuto_servizio` controlla solo la forma
dell'indirizzo (le funzioni sopra restano invariate per tutti gli altri usi).

Il client httpx passato alle funzioni non deve usare un proxy: con un proxy l'indirizzo
contattato sarebbe quello del proxy (interno) e le richieste verrebbero rifiutate.
(Spostato da common/trasparenza/rete.py il 06/12/2026; quello resta come alias.)
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import urljoin, urlparse

import httpx

MAX_BYTE = 25 * 1024 * 1024
MAX_REDIRECT = 5
INTESTAZIONI = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
}


class UrlNonConsentito(ValueError):
    """URL con schema non ammesso, verso un indirizzo non pubblico, o risorsa troppo grande."""


def _ip_pubblico(ip: str) -> bool:
    indirizzo = ipaddress.ip_address(ip)
    if isinstance(indirizzo, ipaddress.IPv6Address) and indirizzo.ipv4_mapped:
        indirizzo = indirizzo.ipv4_mapped
    return indirizzo.is_global and not indirizzo.is_multicast


@lru_cache(maxsize=512)
def _host_pubblico(host: str, porta: int) -> bool:
    try:
        risultati = socket.getaddrinfo(host, porta, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return False
    indirizzi = {r[4][0] for r in risultati}
    return bool(indirizzi) and all(_ip_pubblico(ip) for ip in indirizzi)


def verifica_url(url: str) -> str:
    """Solleva UrlNonConsentito se l'URL non è http/https o se l'host risolve (anche solo
    in parte) su indirizzi privati, di loopback, link-local... Bloccante (risoluzione DNS)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise UrlNonConsentito(f"Schema non ammesso: {parsed.scheme or 'assente'}")
    if not parsed.hostname:
        raise UrlNonConsentito("URL senza host")
    porta = parsed.port or (443 if parsed.scheme == "https" else 80)
    if not _host_pubblico(parsed.hostname.lower(), porta):
        raise UrlNonConsentito(f"Host non consentito: {parsed.hostname}")
    return url


def elenco_host(testo: str | None) -> frozenset[str]:
    """Nomi separati da virgole, come nelle variabili ..._HOST_INTERNI."""
    return frozenset(h.strip().lower() for h in (testo or "").split(",") if h.strip())


def host_ammesso(url: str, host_interni: frozenset[str]) -> bool:
    """True se l'amministratore ha elencato questo host (nome esatto) fra quelli che possono rispondere dalla rete
    interna: di solito il sito dell'ente, pubblico ma con un indirizzo interno visto dal server. Solo https sulla porta
    443, così l'eccezione non apre altri servizi della stessa macchina."""
    if not host_interni:
        return False
    try:
        p = urlparse(url)
        return p.scheme == "https" and (p.port or 443) == 443 and (p.hostname or "").lower() in host_interni
    except ValueError:
        return False


def motivo_rifiuto(url: str) -> str | None:
    """Per la validazione di un indirizzo inserito dall'utente (API): il motivo per cui va
    rifiutato, o None. Rifiuta schema diverso da http/https e host che risolvono (anche solo in
    parte) su indirizzi interni; un host che oggi non si risolve è accettato, perché il controllo
    si ripete a ogni scaricamento. Bloccante (risoluzione DNS): chiamarla con asyncio.to_thread."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return "L'indirizzo deve iniziare con http:// o https://"
    host = (parsed.hostname or "").lower()
    if not host:
        return "L'indirizzo non indica il sito"
    try:
        porta = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return "Porta non valida nell'indirizzo"
    try:
        indirizzi = {r[4][0] for r in socket.getaddrinfo(host, porta, proto=socket.IPPROTO_TCP)}
    except (socket.gaierror, UnicodeError):
        return None
    if any(not _ip_pubblico(ip) for ip in indirizzi):
        return (f"Indirizzo non consentito: {host} è un indirizzo della rete interna "
                "(sono ammessi solo siti pubblici su Internet)")
    return None


def motivo_rifiuto_servizio(url: str) -> str | None:
    """Per l'indirizzo di un servizio della stessa installazione impostato SOLO dall'amministratore
    dell'ente (oggi il server SearXNG della ricerca web, es. http://searxng:8080): la rete interna è
    ammessa, quindi si controlla solo la forma. Rifiuta schema diverso da http/https, indirizzo senza
    host, porta non valida, credenziali nell'indirizzo, query e frammento (il percorso di ricerca lo
    aggiunge AURA). Nessuna risoluzione DNS. Non usarla per indirizzi scelti dagli utenti: per quelli
    c'è motivo_rifiuto."""
    testo = (url or "").strip()
    if not testo or len(testo) > 500 or any(c.isspace() for c in testo):
        return "Indirizzo vuoto, troppo lungo o con spazi"
    parsed = urlparse(testo)
    if parsed.scheme not in ("http", "https"):
        return "L'indirizzo deve iniziare con http:// o https://"
    if not parsed.hostname:
        return "L'indirizzo non indica il server"
    try:
        parsed.port  # noqa: B018 - solleva ValueError se la porta non è valida
    except ValueError:
        return "Porta non valida nell'indirizzo"
    if parsed.username is not None or parsed.password is not None:
        return "Niente credenziali nell'indirizzo: usa il campo della chiave"
    if parsed.query or parsed.fragment or "?" in testo or "#" in testo:
        return "Indica solo l'indirizzo del server, senza parametri (es. http://searxng:8080)"
    return None


def url_consentito(url: str) -> bool:
    try:
        verifica_url(url)
        return True
    except UrlNonConsentito:
        return False


@dataclass
class Scaricato:
    url: str  # dopo i redirect
    stato: int
    tipo: str  # Content-Type senza parametri
    contenuto: bytes
    disposizione: str = ""  # Content-Disposition (nome del file scaricato)
    codifica: str | None = None  # charset del Content-Type, se indicato

    def testo(self) -> str:
        return self.contenuto.decode(self.codifica or "utf-8", errors="replace")


def _ip_connesso(risposta: httpx.Response) -> str | None:
    flusso = risposta.extensions.get("network_stream")
    try:
        return flusso.get_extra_info("server_addr")[0] if flusso else None
    except Exception:  # noqa: BLE001 - informazione non disponibile
        return None


@asynccontextmanager
async def _flusso(
    client: httpx.AsyncClient,
    url: str,
    *,
    timeout=httpx.USE_CLIENT_DEFAULT,
    intestazioni: dict[str, str] | None = None,
    host_interni: frozenset[str] = frozenset(),
) -> AsyncIterator[tuple[str, httpx.Response]]:
    """GET in streaming con la protezione SSRF: i reindirizzamenti si seguono a mano,
    verificandoli uno per uno; restituisce la risposta finale (non un reindirizzamento), da
    leggere con `aiter_bytes()` dentro il blocco `async with`, insieme all'URL finale.
    `host_interni`: vedi host_ammesso; vale anche per i reindirizzamenti, sempre uno per uno."""
    attuale = url
    for _ in range(MAX_REDIRECT + 1):
        ammesso = host_ammesso(attuale, host_interni)
        if not ammesso:
            await asyncio.to_thread(verifica_url, attuale)
        async with client.stream(
            "GET", attuale, headers={**INTESTAZIONI, **(intestazioni or {})}, timeout=timeout, follow_redirects=False
        ) as risposta:
            ip = _ip_connesso(risposta)
            if ip and not ammesso and not _ip_pubblico(ip):
                raise UrlNonConsentito(f"Connessione a un indirizzo non pubblico: {ip}")
            if risposta.is_redirect:
                attuale = urljoin(attuale, risposta.headers.get("Location", ""))
                continue
            yield attuale, risposta
            return
    raise UrlNonConsentito("Troppi redirect")


@asynccontextmanager
async def flusso(
    client: httpx.AsyncClient,
    url: str,
    *,
    timeout=httpx.USE_CLIENT_DEFAULT,
    intestazioni: dict[str, str] | None = None,
) -> AsyncIterator[httpx.Response]:
    """GET in streaming con la protezione SSRF (reindirizzamenti seguiti a mano e verificati):
    la risposta finale, da leggere con `aiter_bytes()` dentro il blocco `async with`. Per i file
    grandi (indirizzario ANNCSU, file ANAC) che non si tengono in memoria."""
    async with _flusso(client, url, timeout=timeout, intestazioni=intestazioni) as (_, risposta):
        yield risposta


async def scarica(
    client: httpx.AsyncClient,
    url: str,
    *,
    timeout=15,
    max_byte: int = MAX_BYTE,
    intestazioni: dict[str, str] | None = None,
    host_interni: frozenset[str] = frozenset(),
) -> Scaricato:
    """GET con la protezione SSRF; i redirect si seguono a mano, verificandoli uno per uno."""
    async with _flusso(client, url, timeout=timeout, intestazioni=intestazioni,
                       host_interni=host_interni) as (finale, risposta):
        lunghezza = risposta.headers.get("Content-Length", "")
        if lunghezza.isdigit() and int(lunghezza) > max_byte:
            raise UrlNonConsentito(f"Risorsa troppo grande ({lunghezza} byte)")
        contenuto = bytearray()
        async for blocco in risposta.aiter_bytes():
            contenuto.extend(blocco)
            if len(contenuto) > max_byte:
                raise UrlNonConsentito(f"Risorsa oltre il limite di {max_byte} byte")
        tipo = risposta.headers.get("Content-Type", "").split(";")[0].strip().lower()
        disposizione = risposta.headers.get("Content-Disposition", "")
        return Scaricato(finale, risposta.status_code, tipo, bytes(contenuto), disposizione,
                         risposta.charset_encoding)
