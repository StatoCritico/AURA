"""Lettura delle pagine di «Amministrazione trasparente» del sito dell'ente, senza IA e senza credenziali.

Tre forme, riconosciute dalla pagina:
- **tabella**: elenchi del componente Fabrik di Joomla (righe `tr id="list_<n>_com_fabrik_<n>_row_<id>"`, colonne con la
  classe `<tabella>___<campo>`), letti a pagine di 100 righe;
- **portale**: JCityGov (`dettaglio-trasparenza?...current-page=<voce>`): la pagina della voce dà l'indirizzo della lista
  (`data-mainurl`), da leggere SUBITO DOPO e con gli stessi cookie. Il portale ricorda nella sessione l'ultima lista
  aperta: due letture insieme si scambiano i contenuti, quindi ogni lettura ha il suo client e le richieste sono in
  sequenza;
- **pagina**: qualunque altra; se ne ricava solo la data («Ultimo aggiornamento: …»).

Tutte le richieste passano da common/rete.py (solo indirizzi pubblici, dimensione massima). Il sito dell'ente che, visto dal
server, risponde con un indirizzo interno si ammette con TRASPARENZA_HOST_INTERNI (nomi esatti, solo https).
"""

from __future__ import annotations

import asyncio
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup

from common import rete

RIGHE_PAGINA = 100
MAX_PAGINE = 200  # 20.000 righe
PAUSA = 0.3  # secondi fra due pagine dello stesso sito
TIMEOUT = 40

_RIGA_FABRIK = re.compile(r"^list_(\d+)_com_fabrik_\d+_row_(\d+)$")
_VOCE_PORTALE = re.compile(r"_current-page=(\d+)")
_MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
         "novembre", "dicembre")  # fmt: skip
_GMA = re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?!\d)")
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})(?!\d)")
_ESTESA = re.compile(r"\b(\d{1,2})°?\s+(" + "|".join(_MESI) + r")\s+(\d{4})\b", re.IGNORECASE)
_AGGIORNATO = re.compile(r"(?:ultim[oa]\s+(?:aggiornamento|modifica)|aggiornat[oa]\s+al|data\s+di\s+pubblicazione)", re.IGNORECASE)


class PaginaNonLetta(Exception):
    """La pagina non risponde o non ha la forma attesa (messaggio per l'utente)."""


@dataclass
class Riga:
    riga: str
    oggetto: str
    data: date | None = None
    cig: str | None = None
    tipo: str | None = None
    link_bdncp: str | None = None
    link_documento: str | None = None
    link_dettaglio: str | None = None


@dataclass
class Lettura:
    forma: str  # tabella | portale | pagina
    righe: list[Riga] = field(default_factory=list)
    totale: int | None = None  # elementi della lista (più delle righe lette, se il portale li divide in pagine)
    ultima: date | None = None
    titolo_ultima: str | None = None
    messaggio: str | None = None

    @property
    def vuota(self) -> bool:
        return self.forma != "pagina" and not self.righe

    def riepilogo(self) -> dict:
        return {"esito": "vuota" if self.vuota else "ok", "forma": self.forma, "elementi": self.totale,
                "ultima": self.ultima.isoformat() if self.ultima else None, "titolo_ultima": (self.titolo_ultima or "")[:300] or None,
                "messaggio": self.messaggio}  # fmt: skip


def testo(nodo) -> str:
    return re.sub(r"\s+", " ", nodo.get_text(" ", strip=True)).strip() if nodo is not None else ""


def _crea_data(a: str, m: str | int, g: str) -> date | None:
    try:
        return date(int(a), int(m), int(g))
    except ValueError:
        return None


def leggi_date(s: str) -> list[date]:
    """Le date scritte in [s] (16-12-2026, 16/12/2026, 2026-12-16, 16 dicembre 2026), nell'ordine del testo."""
    trovate: list[tuple[int, date | None]] = []
    trovate += [(x.start(), _crea_data(x[3], x[2], x[1])) for x in _GMA.finditer(s)]
    trovate += [(x.start(), _crea_data(x[1], x[2], x[3])) for x in _ISO.finditer(s)]
    trovate += [(x.start(), _crea_data(x[3], _MESI.index(x[2].lower()) + 1, x[1])) for x in _ESTESA.finditer(s)]
    return [d for _, d in sorted(trovate, key=lambda t: t[0]) if d is not None]


def piatto(s: str | None) -> str:
    """Minuscole senza accenti, apostrofi e segni: per cercare le parole del filtro."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def passa_filtro(oggetto: str, filtro: str | None) -> bool:
    parole = [p for p in (piatto(x) for x in (filtro or "").split("|")) if p]
    return not parole or any(p in piatto(oggetto) for p in parole)


def _corpo(soup: BeautifulSoup):
    for x in soup(["script", "style", "nav", "header", "footer"]):
        x.decompose()
    return soup.find("main") or soup.body or soup


# --- tabelle Fabrik ----------------------------------------------------------------------------


def righe_fabrik(html: str | bytes, base: str) -> tuple[str | None, list[Riga]]:
    """Numero della lista e righe di dati di una pagina (le righe dei filtri non hanno identificativo)."""
    soup = BeautifulSoup(html, "html.parser")
    lista, righe = None, []
    for tr in soup.find_all("tr", id=_RIGA_FABRIK):
        m = _RIGA_FABRIK.match(tr["id"])
        lista = m[1]
        r = Riga(riga=f"{m[1]}-{m[2]}", oggetto="")
        for td in tr.find_all("td"):
            campo = next((c.split("___", 1)[1].lower() for c in td.get("class", []) if "___" in c), "")
            valore = testo(td)
            a = td.find("a", href=True)
            href = urljoin(base, a["href"]) if a else None
            if campo == "cig" or campo.startswith("cig_"):
                r.cig = valore or None
            elif campo in ("oggetto", "titolo"):
                r.oggetto = valore
            elif campo.startswith("data"):
                r.data = r.data or next(iter(leggi_date(valore)), None)
            elif campo.startswith("tipo"):
                r.tipo = valore or None
            elif href and ("anticorruzione.it" in href or "bdncp" in valore.lower()):
                r.link_bdncp = href
            elif href and "download" in campo:
                r.link_documento = href
            elif href and "/details/" in href:
                r.link_dettaglio = href
        righe.append(r)
    return lista, righe


def _con_parametri(url: str, **parametri: str) -> str:
    p = urlparse(url)
    resto = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not k.startswith(("limit", "limitstart"))]
    return urlunparse(p._replace(query=urlencode([*resto, *parametri.items()]), fragment=""))


def host_interni() -> frozenset[str]:
    return rete.elenco_host(os.environ.get("TRASPARENZA_HOST_INTERNI"))


def motivo_rifiuto(url: str) -> str | None:
    """Come rete.motivo_rifiuto, ma i siti elencati in TRASPARENZA_HOST_INTERNI passano. Bloccante (DNS)."""
    return None if rete.host_ammesso(url, host_interni()) else rete.motivo_rifiuto(url)


async def _scarica(client: httpx.AsyncClient, url: str) -> bytes:
    try:
        r = await rete.scarica(client, url, timeout=TIMEOUT, host_interni=host_interni())
    except rete.UrlNonConsentito as e:
        raise PaginaNonLetta(f"{e}. Se è il sito dell'ente, chi gestisce il server controlla che il nome si risolva "
                             "e lo aggiunge a TRASPARENZA_HOST_INTERNI") from e  # fmt: skip
    except httpx.HTTPError as e:
        raise PaginaNonLetta(f"Il sito non risponde ({type(e).__name__})") from e
    if r.stato >= 400:
        raise PaginaNonLetta(f"La pagina risponde con l'errore {r.stato}")
    return r.contenuto


async def _tabella(client: httpx.AsyncClient, url: str, lista: str) -> list[Riga]:
    viste: dict[str, Riga] = {}
    for pagina in range(MAX_PAGINE):
        if pagina:
            await asyncio.sleep(PAUSA)
        indirizzo = _con_parametri(url, **{f"limit{lista}": str(RIGHE_PAGINA), f"limitstart{lista}": str(pagina * RIGHE_PAGINA)})
        _, righe = righe_fabrik(await _scarica(client, indirizzo), url)
        nuove = [r for r in righe if r.riga not in viste]
        viste.update({r.riga: r for r in nuove})
        if len(righe) < RIGHE_PAGINA or not nuove:
            return list(viste.values())
    raise PaginaNonLetta(f"Tabella troppo lunga (oltre {MAX_PAGINE * RIGHE_PAGINA} righe)")


# --- portale JCityGov --------------------------------------------------------------------------


def voce_portale(url: str) -> str | None:
    m = _VOCE_PORTALE.search(url or "")
    return m[1] if m else None


def indirizzo_lista(html: str | bytes, voce: str, base: str) -> str | None:
    a = BeautifulSoup(html, "html.parser").find("a", attrs={"data-idmenuitem": voce, "data-mainurl": True})
    if a is None or not a["data-mainurl"].strip():
        return None
    principale = a["data-mainurl"].strip()
    if urlparse(principale).scheme:  # la voce porta a un altro sito (es. la banca dati ANAC)
        return principale
    return urljoin(base, f"{principale.rstrip('/')}/{voce}")


def righe_portale(html: str | bytes, base: str) -> tuple[int | None, list[Riga]]:
    """Totale dichiarato e righe della lista del portale (le più recenti prima)."""
    soup = BeautifulSoup(html, "html.parser")
    righe = []
    for tr in soup.select("tr[data-id]"):
        celle = tr.find_all("td")
        oggetto = testo(tr.select_one("td.oggetto")) or max((testo(c) for c in celle), key=len, default="")
        periodo = leggi_date(testo(tr.select_one("td.periodo-pubblicazione")) or testo(tr))
        a = tr.find("a", href=True)
        righe.append(Riga(riga=str(tr["data-id"]), oggetto=oggetto, data=periodo[0] if periodo else None,
                          tipo=testo(tr.select_one("td.categoria")) or None,
                          link_dettaglio=urljoin(base, a["href"]) if a else None))  # fmt: skip
    m = re.search(r"(?:sono stati trovati|\()\s*([\d.]+)\s+risultati", testo(soup), re.IGNORECASE)
    return (int(m[1].replace(".", "")) if m else None), righe


async def _portale(client: httpx.AsyncClient, url: str, voce: str) -> tuple[int | None, list[Riga]]:
    lista = indirizzo_lista(await _scarica(client, url), voce, url)
    if lista is None:
        raise PaginaNonLetta("La voce del portale non ha più una lista: controlla l'indirizzo")
    if (urlparse(lista).hostname or "") != (urlparse(url).hostname or ""):
        raise PaginaNonLetta("La voce del portale porta a un altro sito: scrivi quell'indirizzo")
    contenuto = await _scarica(client, lista)
    totale, righe = righe_portale(contenuto, url)
    if not righe and totale is None and not re.search(rb"[Nn]essun", contenuto):
        raise PaginaNonLetta("La lista del portale ha una forma che AURA non riconosce")
    return totale if totale is not None else len(righe), righe


# --- tutte -------------------------------------------------------------------------------------


def data_pagina(html: str | bytes) -> date | None:
    """Data dell'ultimo aggiornamento dichiarato dalla pagina (la più recente, mai futura)."""
    t = testo(_corpo(BeautifulSoup(html, "html.parser")))
    date_ = [d for m in _AGGIORNATO.finditer(t) for d in leggi_date(t[m.end(): m.end() + 60])[:1]]
    return max((d for d in date_ if d <= date.today()), default=None)


async def leggi(url: str, filtro: str | None = None, client: httpx.AsyncClient | None = None) -> Lettura:
    """Legge la pagina [url]. Solleva PaginaNonLetta con il motivo."""
    proprio = client is None
    client = client or httpx.AsyncClient()  # cookie propri: una sessione per lettura
    try:
        if voce := voce_portale(url):
            totale, righe = await _portale(client, url, voce)
            lettura = Lettura("portale", righe, totale)
        else:
            html = await _scarica(client, url)
            lista, prime = righe_fabrik(html, url)
            # una tabella senza righe si riconosce dal modulo della lista
            if lista is None and re.search(rb'id="listform_\d+_com_fabrik_\d+"', html):
                return Lettura("tabella", [], 0)
            if lista is None:
                d = data_pagina(html)
                return Lettura("pagina", ultima=d, messaggio=None if d else "La pagina non dichiara una data di aggiornamento")
            righe = await _tabella(client, url, lista) or prime
            lettura = Lettura("tabella", righe, len(righe))
    finally:
        if proprio:
            await client.aclose()
    if filtro and lettura.righe:
        lette, lettura.righe = len(lettura.righe), [r for r in lettura.righe if passa_filtro(r.oggetto, filtro)]
        if not lettura.righe:
            oltre = (lettura.totale or 0) > lette
            lettura.messaggio = (f"Nessuna riga con «{filtro}»" + (f" fra le {lette} più recenti di {lettura.totale}: "
                                 "controlla a mano le altre" if oltre else ""))  # fmt: skip
        lettura.totale = len(lettura.righe)
    datate = [r for r in lettura.righe if r.data is not None]
    if datate:
        recente = max(datate, key=lambda r: r.data)
        lettura.ultima, lettura.titolo_ultima = recente.data, recente.oggetto
    return lettura
