"""Ricerca su internet per l'assistente specialistico (flag «Integra con ricerche su internet").

Motori configurabili in Archivi → Ricerca web (tabella spec_impostazioni, chiave cifrata con
CHIAVE_CIFRATURA):
- `brave`: Brave Search API (GET https://api.search.brave.com/res/v1/web/search, intestazione
  X-Subscription-Token);
- `tavily`: Tavily (POST https://api.tavily.com/search, Authorization: Bearer);
- `anthropic`: lo strumento web_search della Messages API di Anthropic (tipo web_search_20250305),
  solo se LLM_PROVIDER=anthropic; la chiave è quella indicata qui o, se manca, LLM_API_KEY /
  ANTHROPIC_API_KEY;
- `searxng` (20/12/2026): SearXNG, metamotore libero e gratuito in un contenitore sul server dell'ente
  (servizio `searxng` di docker compose, profilo `ricerca`): GET `<indirizzo>/search?format=json`.
  Nessuna chiave: serve l'INDIRIZZO del server (es. http://searxng:8080), che può stare nella rete
  interna di Docker perché lo imposta solo l'amministratore dell'ente (common/rete.py,
  `motivo_rifiuto_servizio`); chiave facoltativa (intestazione Authorization) se il server è protetto
  da un proxy. Niente reindirizzamenti seguiti. SearXNG gira l'interrogazione ai motori pubblici
  (Google, Bing, DuckDuckGo...): per il controllo delle uscite la destinazione resta esterna;
- `nessuno`: ricerca web non disponibile.

Prima di uscire la domanda passa dalla pseudonimizzazione (common/riservatezza: dati personali
sostituiti da segnaposto) e dal controllo delle uscite, che la registra nel registro delle uscite
(mai il contenuto). Se il controllo non la lascia uscire, la ricerca non si fa (RicercaWebNegata).
I domini preferiti (gazzettaufficiale.it, normattiva.it, ...) vengono messi in cima ai risultati;
con Tavily si cercano prima solo lì e poi, se servono altri risultati, ovunque. Risultati:
`{titolo, url, estratto}`.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

from common import riservatezza
from common.riservatezza import pseudonimi as P

log = logging.getLogger("common.specialistica")

PROVIDER = ("nessuno", "brave", "tavily", "anthropic", "searxng")
URL_BRAVE = "https://api.search.brave.com/res/v1/web/search"
URL_TAVILY = "https://api.tavily.com/search"
URL_ANTHROPIC = "https://api.anthropic.com"
STRUMENTO_ANTHROPIC = "web_search_20250305"
DOMINI_PREDEFINITI = [
    "gazzettaufficiale.it", "normattiva.it", "mit.gov.it", "gse.it", "corteconti.it", "vigilfuoco.it",
    "mase.gov.it", "italgiure.giustizia.it", "regione.emilia-romagna.it", "eur-lex.europa.eu",
    "anticorruzione.it", "serviziocontrattipubblici.it",
]  # fmt: skip
TIMEOUT = 15.0
MAX_ESTRATTO = 600


class RicercaWebErrore(Exception):
    """Il motore non ha risposto o ha risposto con un errore."""


class RicercaWebNegata(RicercaWebErrore):
    """Il controllo delle uscite non ha lasciato uscire la domanda."""


@dataclass
class Configurazione:
    provider: str = "nessuno"
    chiave: str | None = None
    domini: list[str] = field(default_factory=list)
    max_risultati: int = 5
    llm_provider: str | None = None  # LLM_PROVIDER (anthropic richiesto per il motore anthropic)
    llm_modello: str | None = None
    llm_base_url: str | None = None
    llm_chiave: str | None = None
    timeout: float = TIMEOUT
    indirizzo: str | None = None  # searxng: indirizzo del server (es. http://searxng:8080)
    chiave_searxng: str | None = None  # searxng: chiave facoltativa (server protetto)

    @property
    def disponibile(self) -> bool:
        if self.provider in ("brave", "tavily"):
            return bool(self.chiave)
        if self.provider == "searxng":
            return indirizzo_searxng(self.indirizzo) is not None
        if self.provider == "anthropic":
            return self.llm_provider == "anthropic" and bool(
                self.chiave or self.llm_chiave or os.environ.get("ANTHROPIC_API_KEY"))  # fmt: skip
        return False

    @property
    def endpoint(self) -> str:
        if self.provider == "brave":
            return URL_BRAVE
        if self.provider == "tavily":
            return URL_TAVILY
        if self.provider == "searxng":
            return (indirizzo_searxng(self.indirizzo) or "") + "/search"
        return (self.llm_base_url or URL_ANTHROPIC).rstrip("/") + "/v1/messages"


@dataclass
class Risultato:
    titolo: str
    url: str
    estratto: str = ""

    def come_dict(self) -> dict:
        return {"titolo": self.titolo, "url": self.url, "estratto": self.estratto}


@dataclass
class EsitoRicerca:
    risultati: list[Risultato]
    domanda_inviata: str

    def come_dict(self) -> dict:
        return {"risultati": [r.come_dict() for r in self.risultati], "domanda_inviata": self.domanda_inviata}


def dominio(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def normalizza_domini(domini: list[str] | None) -> list[str]:
    uscita = []
    for d in domini or []:
        d = str(d).strip().lower()
        d = d.split("//", 1)[-1].split("/", 1)[0].removeprefix("www.")
        if d and d not in uscita:
            uscita.append(d)
    return uscita[:30]


def indirizzo_searxng(indirizzo: str | None) -> str | None:
    """Indirizzo del server SearXNG normalizzato (senza «/» finale), o None se non valido
    (common/rete.py, motivo_rifiuto_servizio: http/https, un host, niente credenziali, query o
    frammento). Si ammette la rete interna: lo imposta solo l'amministratore dell'ente."""
    from common import rete

    testo = (indirizzo or "").strip()
    if not testo or rete.motivo_rifiuto_servizio(testo):
        return None
    return testo.rstrip("/")


def preferito(url: str, domini: list[str]) -> bool:
    h = dominio(url)
    return any(h == d or h.endswith("." + d) for d in domini)


def ordina(risultati: list[Risultato], domini: list[str], quanti: int) -> list[Risultato]:
    """Senza duplicati, prima i domini preferiti (stabile), al più [quanti]."""
    visti, unici = set(), []
    for r in risultati:
        if r.url and r.url not in visti:
            visti.add(r.url)
            unici.append(r)
    unici.sort(key=lambda r: not preferito(r.url, domini))
    return unici[:quanti]


def _corto(t: str | None) -> str:
    t = " ".join((t or "").split())
    return t if len(t) <= MAX_ESTRATTO else t[:MAX_ESTRATTO] + "…"


async def _brave(http: httpx.AsyncClient, c: Configurazione, q: str) -> list[Risultato]:
    r = await http.get(URL_BRAVE, params={"q": q, "count": min(20, max(c.max_risultati * 2, 5)),
                                          "search_lang": "it", "country": "IT"},
                       headers={"Accept": "application/json", "X-Subscription-Token": c.chiave or ""},
                       timeout=c.timeout)  # fmt: skip
    _controlla(r, "Brave Search")
    dati = r.json()
    return [Risultato(x.get("title") or x.get("url"), x.get("url"), _corto(x.get("description")))
            for x in ((dati.get("web") or {}).get("results") or []) if x.get("url")]  # fmt: skip


async def _tavily(http: httpx.AsyncClient, c: Configurazione, q: str) -> list[Risultato]:
    async def una(domini: list[str] | None) -> list[Risultato]:
        corpo = {"query": q, "max_results": min(20, c.max_risultati), "search_depth": "basic"}
        if domini:
            corpo["include_domains"] = domini
        r = await http.post(URL_TAVILY, json=corpo, headers={"Authorization": f"Bearer {c.chiave or ''}"},
                            timeout=c.timeout)  # fmt: skip
        _controlla(r, "Tavily")
        return [Risultato(x.get("title") or x.get("url"), x.get("url"), _corto(x.get("content")))
                for x in (r.json().get("results") or []) if x.get("url")]  # fmt: skip

    risultati = await una(c.domini) if c.domini else []
    if len(risultati) < c.max_risultati:
        risultati += await una(None)
    return risultati


async def _anthropic(http: httpx.AsyncClient, c: Configurazione, q: str) -> list[Risultato]:
    preferiti = f" Preferisci le fonti ufficiali, in particolare: {', '.join(c.domini)}." if c.domini else ""
    corpo = {
        "model": c.llm_modello or "claude-opus-5-5",
        "max_tokens": 2048,
        "tools": [{"type": STRUMENTO_ANTHROPIC, "name": "web_search", "max_uses": 3}],
        "messages": [{"role": "user", "content": (
            "Cerca sul web le fonti ufficiali italiane pertinenti a questa domanda di un ufficio tecnico "
            f"pubblico ed elencale brevemente, con le citazioni.{preferiti}\n\nDomanda: {q}")}],
    }  # fmt: skip
    chiave = c.chiave or c.llm_chiave or os.environ.get("ANTHROPIC_API_KEY") or ""
    r = await http.post(c.endpoint, json=corpo, timeout=max(c.timeout, 60.0),
                        headers={"x-api-key": chiave, "anthropic-version": "2023-06-01",
                                 "content-type": "application/json"})  # fmt: skip
    _controlla(r, "Anthropic (web_search)")
    blocchi = r.json().get("content") or []
    citati: dict[str, str] = {}
    for b in blocchi:
        if b.get("type") == "text":
            for ct in b.get("citations") or []:
                if ct.get("url") and ct.get("cited_text"):
                    citati.setdefault(ct["url"], ct["cited_text"])
    risultati = []
    for b in blocchi:
        if b.get("type") != "web_search_tool_result":
            continue
        contenuto = b.get("content")
        if isinstance(contenuto, dict):  # errore dello strumento
            raise RicercaWebErrore(f"Anthropic (web_search): {contenuto.get('error_code') or 'errore'}")
        for x in contenuto or []:
            if x.get("type") == "web_search_result" and x.get("url"):
                risultati.append(Risultato(x.get("title") or x["url"], x["url"], _corto(citati.get(x["url"], ""))))
    return risultati


async def _searxng(http: httpx.AsyncClient, c: Configurazione, q: str) -> list[Risultato]:
    """SearXNG: `results[]` con title, url, content. I domini preferiti si cercano prima con
    l'operatore `site:` (come Tavily con include_domains), poi ovunque se servono altri risultati."""
    intestazioni = {"Accept": "application/json"}
    if c.chiave_searxng:
        chiave = c.chiave_searxng.strip()
        intestazioni["Authorization"] = chiave if chiave.lower().startswith(("bearer ", "basic ")) else f"Bearer {chiave}"

    async def una(testo: str) -> list[Risultato]:
        r = await http.get(c.endpoint, params={"q": testo, "format": "json", "language": "it", "safesearch": "0",
                                               "categories": "general"},
                           headers=intestazioni, timeout=c.timeout, follow_redirects=False)  # fmt: skip
        _controlla(r, "SearXNG")
        if r.is_redirect:  # mai seguito: l'indirizzo è quello dell'amministratore
            raise RicercaWebErrore(f"SearXNG: risposta di reindirizzamento (HTTP {r.status_code}), controlla l'indirizzo")
        return [Risultato(x.get("title") or x.get("url"), x.get("url"), _corto(x.get("content")))
                for x in (r.json().get("results") or []) if isinstance(x, dict) and x.get("url")]  # fmt: skip

    risultati: list[Risultato] = []
    if c.domini:
        risultati = await una(f"{q} " + " OR ".join(f"site:{d}" for d in c.domini[:8]))
    if len(risultati) < c.max_risultati:
        risultati += await una(q)
    return risultati


def _controlla(r: httpx.Response, nome: str) -> None:
    if r.status_code == 401 or r.status_code == 403:
        raise RicercaWebErrore(f"{nome}: chiave non valida o non autorizzata (HTTP {r.status_code})")
    if r.status_code == 429:
        raise RicercaWebErrore(f"{nome}: troppe richieste o credito esaurito (HTTP 429)")
    if r.status_code >= 400:
        raise RicercaWebErrore(f"{nome}: errore HTTP {r.status_code}")


MOTORI = {"brave": _brave, "tavily": _tavily, "anthropic": _anthropic, "searxng": _searxng}


async def cerca(http: httpx.AsyncClient, c: Configurazione, domanda: str, *, ente_id: str | None = None,
                utente: str | None = None, sessione=None, contesto: str = "assistente specialistico") -> EsitoRicerca:  # fmt: skip
    """Pseudonimizza la domanda, chiede il permesso di uscita (registrato) e interroga il motore."""
    if not c.disponibile:
        raise RicercaWebErrore("Ricerca web non configurata (Archivi → Ricerca web)")
    testo = " ".join(domanda.split())[:400]
    # nomi già noti nella richiesta (es. dell'assistente) compresi; senza modello: riconoscitore e titoli
    inviata, _tabella = riservatezza.pseudonimizza(testo, rilevamenti_extra=P.nomi_noti())
    decisione = await riservatezza.consenti_uscita(
        riservatezza.Destinazione(nome=f"Ricerca web {c.provider}", tipo=riservatezza.HTTP, url=c.endpoint,
                                  interna=False),
        inviata, ente=ente_id, sessione=sessione, nota="domanda pseudonimizzata",
        contesto=riservatezza.ContestoUscita(contesto=contesto, utente=utente))  # fmt: skip
    if not decisione.consentita:
        raise RicercaWebNegata(decisione.motivo or "Uscita verso il motore di ricerca non consentita")
    try:
        risultati = await MOTORI[c.provider](http, c, inviata)
    except httpx.TimeoutException as e:
        raise RicercaWebErrore(f"Il motore di ricerca ({c.provider}) non ha risposto entro {c.timeout:g} s") from e
    except httpx.HTTPError as e:
        raise RicercaWebErrore(f"Motore di ricerca ({c.provider}) non raggiungibile: {type(e).__name__}") from e
    except (ValueError, KeyError, TypeError) as e:
        raise RicercaWebErrore(f"Risposta del motore di ricerca ({c.provider}) non leggibile") from e
    return EsitoRicerca(ordina(risultati, c.domini, c.max_risultati), inviata)


def configurazione(imp, settings) -> Configurazione:
    """Configurazione dalla riga spec_impostazioni (o None) e dalle impostazioni dell'installazione."""
    from common import cifratura

    def decifra(cifrata: str | None, nome: str) -> str | None:
        if not cifrata:
            return None
        try:
            return cifratura.decifra(cifrata, settings.chiave_cifratura, nome)
        except cifratura.ErroreCifratura as e:
            log.warning("Ricerca web: %s", e)
            return None

    chiave = decifra(imp.ricerca_chiave_cifrata if imp is not None else None, "La chiave della ricerca web")
    chiave_searxng = decifra(getattr(imp, "ricerca_searxng_chiave_cifrata", None), "La chiave del server SearXNG")
    domini = imp.ricerca_domini if imp is not None and imp.ricerca_domini is not None else DOMINI_PREDEFINITI
    return Configurazione(
        provider=(imp.ricerca_provider if imp is not None else None) or "nessuno",
        chiave=chiave,
        domini=normalizza_domini(domini),
        max_risultati=max(1, min(20, (imp.ricerca_max_risultati if imp is not None else None) or 5)),
        llm_provider=settings.llm_provider,
        llm_modello=settings.llm_model,
        llm_base_url=settings.llm_base_url if settings.llm_provider == "anthropic" else None,
        llm_chiave=settings.llm_api_key or None,
        timeout=float(getattr(settings, "specialistica_ricerca_web_timeout", TIMEOUT) or TIMEOUT),
        indirizzo=getattr(imp, "ricerca_indirizzo", None),
        chiave_searxng=chiave_searxng,
    )
