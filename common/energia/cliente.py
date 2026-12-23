"""Energia – interfaccia verso i gestionali dell'energia dell'ente (Elyx, Ento) e richieste protette (23/12/2026).

Le API di Elyx e di Ento NON sono ancora state consegnate all'ente e non hanno documentazione pubblica (ricerca del
23/12/2026: progettazione/aura_energia_collegamenti.md). Qui c'è solo ciò che AURA chiederà a una fonte
([ClienteEnergia]); [ClienteElyx] e [ClienteEnto] rispondono [ApiNonDisponibile] a ogni lettura: nessun indirizzo,
parametro o formato inventato. Quando arrivano le specifiche si riempiono i loro metodi e `DOCUMENTATO` diventa True;
sincronizzazione, salvataggio delle letture (common/energia/letture.py), rotte e pagina non cambiano. La produzione
degli impianti arriverà da Ento (ufficio, 23/12/2026).
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

import httpx

from common import rete


class ErroreCollegamento(Exception):
    """Collegamento non riuscito (messaggio per l'utente, senza segreti)."""


class ApiNonDisponibile(ErroreCollegamento):
    """La fonte non è ancora collegabile: mancano le specifiche delle API o la configurazione."""


# --------------------------------------------------------------------------- dati scambiati


@dataclass(frozen=True)
class Sito:
    """Edificio o sito nella fonte. `riferimento` = identificativo stabile della fonte."""

    riferimento: str
    nome: str = ""
    codice_ente: str | None = None  # codice della sede, se la fonte lo conserva
    indirizzo: str | None = None
    comune: str | None = None

    def descrizione(self) -> str:
        return " ".join(x for x in (self.codice_ente, self.nome, self.indirizzo, self.comune) if x) or self.riferimento


@dataclass(frozen=True)
class Punto:
    """Punto di misura: `riferimento` della fonte, `codice` del punto (POD, PDR, contratto acqua, punto TLR).
    `dati`: altre colonne di energia_contatori (stessi nomi); quelle sconosciute ad AURA si ignorano."""

    riferimento: str
    vettore: str
    codice: str
    sito: str | None = None
    dati: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Impianto:
    """Impianto di produzione nella fonte. I codici servono ad abbinarlo a `energia_impianti`."""

    riferimento: str
    nome: str = ""
    pod: str | None = None
    gaudi: str | None = None  # codice GAUDÌ dell'impianto o dell'unità di produzione
    censimp: str | None = None
    sito: str | None = None  # riferimento del sito nella fonte

    def descrizione(self) -> str:
        return " ".join(x for x in (self.nome, self.pod) if x) or self.riferimento


@dataclass(frozen=True)
class ConsumoMensile:
    """Consumo di un punto (`punto` = riferimento della fonte) in un mese; `mese` 0 = anno intero. `unita` è quella della
    fonte: AURA accetta la propria (kWh, Smc, m³) e, per l'energia, MWh. `costo` IVA compresa."""

    punto: str
    anno: int
    mese: int
    consumo: Decimal
    unita: str
    costo: Decimal | None = None
    f1: Decimal | None = None
    f2: Decimal | None = None
    f3: Decimal | None = None
    reattiva: Decimal | None = None
    potenza_max: Decimal | None = None


@dataclass(frozen=True)
class ValoreCurva:
    """Energia di un intervallo di 15 minuti in kWh (kvarh per la reattiva), NON potenza media in kW. `inizio` con il
    fuso orario: senza, le due ore 02 del cambio dell'ora di ottobre non si distinguono."""

    inizio: datetime
    valore: Decimal


class ClienteEnergia(ABC):
    """Sola lettura: AURA non scrive mai nella fonte."""

    fonte: str
    nome: str
    DOCUMENTATO = False

    @abstractmethod
    async def siti(self) -> list[Sito]: ...

    @abstractmethod
    async def punti(self) -> list[Punto]: ...

    @abstractmethod
    async def consumi_mensili(self, anno: int) -> list[ConsumoMensile]: ...

    @abstractmethod
    async def curve(self, punto: str, grandezza: str, dal: date, al: date) -> list[ValoreCurva]:
        """`grandezza`: chiave di curve_dati.GRANDEZZE; giorni da `dal` ad `al` compresi. Nessuna misura = elenco vuoto."""

    @abstractmethod
    async def impianti(self) -> list[Impianto]: ...

    @abstractmethod
    async def produzione(self, impianto: str, dal: date, al: date) -> list[ValoreCurva]: ...


class _InAttesa(ClienteEnergia):
    """Cliente predisposto, senza specifiche."""

    def __init__(self, configurazione: Any = None):
        self.configurazione = configurazione

    def _manca(self) -> ApiNonDisponibile:
        return ApiNonDisponibile(f"Le API di {self.nome} non sono ancora configurate in AURA: il fornitore non ha consegnato "
                                 "la documentazione (indirizzi, accesso, formato dei dati)")  # fmt: skip

    async def siti(self) -> list[Sito]:
        raise self._manca()

    async def punti(self) -> list[Punto]:
        raise self._manca()

    async def consumi_mensili(self, anno: int) -> list[ConsumoMensile]:
        raise self._manca()

    async def curve(self, punto: str, grandezza: str, dal: date, al: date) -> list[ValoreCurva]:
        raise self._manca()

    async def impianti(self) -> list[Impianto]:
        raise self._manca()

    async def produzione(self, impianto: str, dal: date, al: date) -> list[ValoreCurva]:
        raise self._manca()


class ClienteElyx(_InAttesa):
    fonte, nome = "elyx", "Elyx"


class ClienteEnto(_InAttesa):
    fonte, nome = "ento", "Ento"


CLIENTI: dict[str, type[ClienteEnergia]] = {"elyx": ClienteElyx, "ento": ClienteEnto}


# --------------------------------------------------------------------------- richieste protette


def _ammessi(testo: str) -> frozenset[str]:
    return frozenset(h.strip().lower() for h in (testo or "").split(",") if h.strip())


def motivo_rifiuto(url: str, host_interni: str = "") -> str | None:
    """Motivo per cui un indirizzo non è ammesso, o None. Solo https verso siti pubblici (common/rete.py); gli host
    elencati dall'amministratore in ENERGIA_HOST_INTERNI (nome esatto) anche in http e nella rete interna.
    Niente credenziali né parametri nell'indirizzo. Bloccante (DNS): chiamarla con asyncio.to_thread."""
    testo = (url or "").strip()
    if not testo or len(testo) > 500 or any(c.isspace() for c in testo):
        return "Indirizzo vuoto, troppo lungo o con spazi"
    try:
        p = urlparse(testo)
        p.port  # noqa: B018 - solleva ValueError se la porta non è valida
    except ValueError:
        return "Indirizzo o porta non validi"
    if p.scheme not in ("http", "https") or not p.hostname:
        return "L'indirizzo deve iniziare con https:// e indicare il sito"
    if p.username is not None or p.password is not None:
        return "Niente credenziali nell'indirizzo: usa i campi dell'accesso"
    if p.query or p.fragment:
        return "Indica l'indirizzo senza parametri"
    if p.hostname.lower() in _ammessi(host_interni):
        return None
    if p.scheme != "https":
        return "Verso l'esterno è ammesso solo https://"
    return rete.motivo_rifiuto(testo)


class TrasportoProtetto(httpx.AsyncBaseTransport):
    """Trasporto httpx che ripete il controllo di [motivo_rifiuto] a ogni richiesta e verifica l'indirizzo IP
    contattato (DNS rebinding), come common/rete.py. I reindirizzamenti non si seguono: le credenziali non
    passano a un altro sito. Nessun proxy dell'ambiente (vedi common/rete.py)."""

    def __init__(self, host_interni: str = "", interno: httpx.AsyncBaseTransport | None = None):
        self.host_interni = host_interni
        self._t = interno or httpx.AsyncHTTPTransport()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url.copy_with(query=None, fragment=None))
        if motivo := await asyncio.to_thread(motivo_rifiuto, url, self.host_interni):
            raise httpx.UnsupportedProtocol(motivo, request=request)
        if request.url.host.lower() not in _ammessi(self.host_interni):
            # un nome che non si risolve non passa: rete.motivo_rifiuto lo accetta in configurazione, qui no
            try:
                await asyncio.to_thread(rete.verifica_url, url)
            except rete.UrlNonConsentito as e:
                raise httpx.ConnectError("indirizzo non trovato o non pubblico", request=request) from e
        r = await self._t.handle_async_request(request)
        ip = rete._ip_connesso(r)
        if ip and request.url.host.lower() not in _ammessi(self.host_interni) and not rete._ip_pubblico(ip):
            await r.aclose()
            raise httpx.ConnectError("indirizzo della rete interna", request=request)
        return r

    async def aclose(self) -> None:
        await self._t.aclose()


def crea_http(host_interni: str = "", timeout: float = 20.0) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=TrasportoProtetto(host_interni), timeout=timeout, follow_redirects=False)
