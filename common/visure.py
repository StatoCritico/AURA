"""Client del servizio visure catastali (visura-api di zornade, vendor/visura-api).

visura-api pilota con Playwright il portale SISTER dell'Agenzia delle Entrate con le credenziali
dell'intestatario della convenzione SISTER (o SPID): le credenziali stanno **solo** nel servizio
`visura` (file `deploy/visura/visura.env`, fuori dal repository, o Secret Kubernetes), mai in AURA.
AURA conosce solo l'indirizzo del servizio e la sua chiave API (`X-API-Key`):

    VISURA_URL=http://visura:8000      VISURA_API_KEY=<stessa API_KEY del servizio visura>

Le richieste sono asincrone dal lato del servizio: si accodano (`POST /visura`,
`POST /visura/intestati`) e si interrogano finché non sono concluse (`GET /visura/{id}`).
Il servizio lavora una richiesta alla volta su un solo browser: le attese sono di decine di
secondi per richiesta.

Endpoint verificati sul sorgente (vendor/visura-api/main.py, commit 945ef3a):

- `GET  /health` → {"status", "authenticated", "queue_size"} (senza chiave)
- `POST /visura` {provincia, comune, foglio, particella, sezione?, subalterno?, tipo_catasto? "T"|"F",
  codice_belfiore?, fallback_other_catasto?} → {"request_ids": [...], "tipos_catasto": [...], "status": "queued"};
  senza `tipo_catasto` accoda due richieste (Terreni e Fabbricati)
- `POST /visura/intestati` {provincia, comune, foglio, particella, tipo_catasto, subalterno (obbligatorio per F,
  vietato per T), sezione?, codice_belfiore?} → {"request_id", "queue_position", ...}
- `GET  /visura/{request_id}` → {"status": "processing"|"completed"|"error", "data", "error", "timestamp"}
- 429 se la coda è piena, 403 se la chiave è sbagliata.

visura-api **non** ha (oggi) un endpoint per le visure storiche né per l'elenco immobili per soggetto: non sono
esposte qui per non promettere ciò che il servizio non fa. Gli intestati restituiti sono dati personali
(nominativi e codici fiscali): conservarli solo dove serve e con le regole dell'archivio catasto.
"""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

TipoCatasto = Literal["T", "F"]

ATTESA_PREDEFINITA = 5.0  # secondi tra due interrogazioni dello stato
TEMPO_MASSIMO_PREDEFINITO = 600.0  # una visura con login SPID e coda può durare minuti


class VisureError(Exception):
    """Errore del servizio visure (non raggiungibile, chiave errata, risposta inattesa)."""


class CodaPiena(VisureError):
    """Il servizio ha troppe richieste in attesa (HTTP 429): riprovare più tardi."""


class VisuraFallita(VisureError):
    """La richiesta è stata elaborata ma con errore (es. sessione SISTER scaduta)."""


class TempoScaduto(VisureError):
    """La richiesta non si è conclusa entro il tempo massimo."""


@dataclass
class StatoServizio:
    attivo: bool
    autenticato: bool
    in_coda: int


@dataclass
class EsitoVisura:
    request_id: str
    stato: str  # processing | completed | error
    tipo_catasto: str | None = None
    dati: dict[str, Any] | None = None
    errore: str | None = None
    timestamp: str | None = None

    @property
    def concluso(self) -> bool:
        return self.stato != "processing"

    @property
    def immobili(self) -> list[dict[str, Any]]:
        return list((self.dati or {}).get("immobili") or [])

    @property
    def intestati(self) -> list[dict[str, Any]]:
        return list((self.dati or {}).get("intestati") or [])

    @property
    def nessuna_corrispondenza(self) -> bool:
        return (self.dati or {}).get("error") == "NESSUNA CORRISPONDENZA TROVATA"


@dataclass
class Particella:
    """Identificativo catastale per le richieste. `comune` e `provincia` con i nomi di SISTER
    (es. "CESENA", "Forli'-Cesena"); con `codice_belfiore` (es. "C573") il comune si trova anche
    quando i nomi ISTAT e SISTER differiscono."""

    provincia: str
    comune: str
    foglio: str
    particella: str
    sezione: str | None = None
    codice_belfiore: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def corpo(self) -> dict[str, Any]:
        dati: dict[str, Any] = {
            "provincia": self.provincia,
            "comune": self.comune,
            "foglio": str(self.foglio),
            "particella": str(self.particella),
        }
        if self.sezione:
            dati["sezione"] = self.sezione
        if self.codice_belfiore:
            dati["codice_belfiore"] = self.codice_belfiore.upper()
        dati.update(self.extra)
        return dati


class VisureClient:
    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 30.0,
        http: httpx.AsyncClient | None = None,
    ):
        if not base_url:
            raise VisureError("Servizio visure non configurato (VISURA_URL)")
        intestazioni = {"Accept": "application/json"}
        if api_key:
            intestazioni["X-API-Key"] = api_key
        self._http = http or httpx.AsyncClient(timeout=timeout)
        self._base = base_url.rstrip("/")
        self._intestazioni = intestazioni

    @classmethod
    def da_ambiente(cls, http: httpx.AsyncClient | None = None) -> VisureClient:
        return cls(
            os.environ.get("VISURA_URL", ""),
            os.environ.get("VISURA_API_KEY") or None,
            float(os.environ.get("VISURA_TIMEOUT", "30")),
            http=http,
        )

    async def __aenter__(self) -> VisureClient:
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()

    async def close(self) -> None:
        await self._http.aclose()

    async def _richiesta(self, metodo: str, percorso: str, json: dict | None = None) -> dict[str, Any]:
        try:
            r = await self._http.request(metodo, self._base + percorso, json=json, headers=self._intestazioni)
        except httpx.TransportError as e:
            raise VisureError(f"Servizio visure non raggiungibile: {e or type(e).__name__}") from e
        if r.status_code == 429:
            raise CodaPiena(_dettaglio(r) or "Coda del servizio visure piena")
        if r.status_code in (401, 403):
            raise VisureError("Chiave del servizio visure non valida (VISURA_API_KEY)")
        if r.status_code >= 400:
            raise VisureError(f"Servizio visure: HTTP {r.status_code} {_dettaglio(r)}".strip())
        try:
            return r.json()
        except ValueError as e:
            raise VisureError("Risposta non JSON dal servizio visure") from e

    # --- stato -------------------------------------------------------------------------

    async def stato(self) -> StatoServizio:
        """Stato del servizio: `autenticato` falso vuol dire login SISTER/SPID non riuscito o in
        corso (con SPID serve approvare la notifica sull'app)."""
        dati = await self._richiesta("GET", "/health")
        return StatoServizio(
            attivo=dati.get("status") == "healthy",
            autenticato=bool(dati.get("authenticated")),
            in_coda=int(dati.get("queue_size") or 0),
        )

    async def esito(self, request_id: str) -> EsitoVisura:
        dati = await self._richiesta("GET", f"/visura/{request_id}")
        return EsitoVisura(
            request_id=dati.get("request_id") or request_id,
            stato=dati.get("status") or "processing",
            tipo_catasto=dati.get("tipo_catasto"),
            dati=dati.get("data"),
            errore=dati.get("error"),
            timestamp=dati.get("timestamp"),
        )

    # --- accodamento -------------------------------------------------------------------

    async def richiedi_immobili(
        self,
        p: Particella,
        tipo_catasto: TipoCatasto | None = None,
        subalterno: str | None = None,
        altro_catasto_se_vuoto: bool = False,
    ) -> list[str]:
        """Accoda la ricerca degli immobili della particella (Fase 1). Senza `tipo_catasto`
        il servizio accoda Terreni e Fabbricati: restituisce gli id delle richieste."""
        corpo = p.corpo()
        if tipo_catasto:
            corpo["tipo_catasto"] = tipo_catasto
            corpo["fallback_other_catasto"] = altro_catasto_se_vuoto
        if subalterno:
            corpo["subalterno"] = str(subalterno)
        dati = await self._richiesta("POST", "/visura", corpo)
        ids = dati.get("request_ids")
        if not ids:
            raise VisureError("Il servizio visure non ha restituito gli id delle richieste")
        return list(ids)

    async def richiedi_intestati(
        self, p: Particella, tipo_catasto: TipoCatasto, subalterno: str | None = None
    ) -> str:
        """Accoda la ricerca degli intestati (Fase 2): per i fabbricati serve il subalterno,
        per i terreni non va indicato."""
        if tipo_catasto == "F" and not subalterno:
            raise ValueError("Per i fabbricati serve il subalterno")
        if tipo_catasto == "T" and subalterno:
            raise ValueError("Per i terreni il subalterno non va indicato")
        corpo = p.corpo() | {"tipo_catasto": tipo_catasto}
        if subalterno:
            corpo["subalterno"] = str(subalterno)
        dati = await self._richiesta("POST", "/visura/intestati", corpo)
        rid = dati.get("request_id")
        if not rid:
            raise VisureError("Il servizio visure non ha restituito l'id della richiesta")
        return rid

    # --- attesa ------------------------------------------------------------------------

    async def attendi(
        self,
        request_id: str,
        attesa: float = ATTESA_PREDEFINITA,
        tempo_massimo: float = TEMPO_MASSIMO_PREDEFINITO,
    ) -> EsitoVisura:
        """Interroga lo stato finché la richiesta non è conclusa; solleva `VisuraFallita` se il
        servizio risponde con errore, `TempoScaduto` oltre `tempo_massimo`."""
        limite = time.monotonic() + tempo_massimo
        while True:
            e = await self.esito(request_id)
            if e.concluso:
                if e.stato == "error":
                    raise VisuraFallita(e.errore or "Visura non riuscita")
                return e
            if time.monotonic() >= limite:
                raise TempoScaduto(f"Visura {request_id} non conclusa entro {tempo_massimo:.0f} s")
            await asyncio.sleep(attesa)

    async def immobili(
        self, p: Particella, tipo_catasto: TipoCatasto | None = None, subalterno: str | None = None, **attesa
    ) -> list[EsitoVisura]:
        """Accoda e attende la ricerca degli immobili: un esito per catasto richiesto."""
        ids = await self.richiedi_immobili(p, tipo_catasto, subalterno)
        return [await self.attendi(rid, **attesa) for rid in ids]

    async def intestati(
        self, p: Particella, tipo_catasto: TipoCatasto, subalterno: str | None = None, **attesa
    ) -> EsitoVisura:
        rid = await self.richiedi_intestati(p, tipo_catasto, subalterno)
        return await self.attendi(rid, **attesa)


def _dettaglio(r: httpx.Response) -> str:
    try:
        d = r.json().get("detail")
    except (ValueError, AttributeError):
        return ""
    return d if isinstance(d, str) else str(d or "")
