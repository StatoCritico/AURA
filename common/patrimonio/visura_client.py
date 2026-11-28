"""Client minimale del servizio REST visura-api (zornade/visura-api, AGPL-3.0, SISTER).

Interfaccia del servizio (README di visura-api):
  GET  /health                         {"status", "authenticated", "queue_size"}
  POST /visura                         {provincia, comune, foglio, particella, sezione?, tipo_catasto?}
                                       -> {"request_ids": [...], "tipos_catasto": [...], "status": "queued"}
  GET  /visura/{request_id}            {"status": "processing|completed|error", "data": {...}, "error"}
visura-api restituisce i dati in JSON (immobili e, per i terreni, intestati), non il PDF della
visura, e non offre le visure storiche: per quelle serve un'estensione del servizio
(VISURA_API_STORICHE=1 invia `"tipo_visura": "storica"`), altrimenti `NonSupportato`.

TODO(coordinamento): l'agente "integrazioni" fornisce common/visure.py; quando c'è, questo
client va sostituito con quello (stessi metodi o un adattatore), vedi DOMANDE_patrimonio.md.
"""

from __future__ import annotations

import os
from typing import Any

import httpx


class ErroreVisure(Exception):
    """visura-api non raggiungibile o risposta inattesa (messaggio per l'utente)."""


class NonSupportato(ErroreVisure):
    pass


def configurato() -> bool:
    return bool(os.environ.get("VISURA_API_URL"))


class ClientVisure:
    def __init__(self, base_url: str | None = None, timeout: float = 30.0, transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = (base_url or os.environ.get("VISURA_API_URL") or "").rstrip("/")
        if not self.base_url:
            raise ErroreVisure("visura-api non configurato: impostare VISURA_API_URL (es. http://visura-api:8000)")
        self.storiche = os.environ.get("VISURA_API_STORICHE", "") == "1"
        self._http = httpx.AsyncClient(base_url=self.base_url, timeout=timeout, transport=transport)

    async def chiudi(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> ClientVisure:
        return self

    async def __aexit__(self, *_exc) -> None:
        await self.chiudi()

    async def _chiama(self, metodo: str, percorso: str, **kw) -> dict[str, Any]:
        try:
            r = await self._http.request(metodo, percorso, **kw)
        except httpx.HTTPError as e:
            raise ErroreVisure(f"visura-api non risponde ({self.base_url}): {e}") from e
        if r.status_code >= 400:
            try:
                dettaglio = r.json().get("detail")
            except ValueError:
                dettaglio = r.text[:200]
            raise ErroreVisure(f"visura-api ha risposto {r.status_code}: {dettaglio}")
        try:
            return r.json()
        except ValueError as e:
            raise ErroreVisure("visura-api: risposta non JSON") from e

    async def salute(self) -> dict[str, Any]:
        return await self._chiama("GET", "/health")

    async def richiedi(
        self, *, provincia: str, comune: str, foglio: str, particella: str,
        sezione: str | None = None, tipo_catasto: str | None = None, storica: bool = False,
    ) -> list[str]:  # fmt: skip
        """Accoda la visura (senza tipo_catasto: fabbricati e terreni) e dà gli id delle richieste."""
        if storica and not self.storiche:
            raise NonSupportato(
                "visura-api non offre le visure storiche: scaricale da SISTER in PDF nella cartella del "
                "catasto (poi «Allinea dati»), oppure attiva un servizio che le supporti (VISURA_API_STORICHE=1)"
            )
        corpo: dict[str, Any] = {
            "provincia": provincia, "comune": comune.upper(), "foglio": str(foglio), "particella": str(particella),
        }  # fmt: skip
        if sezione:
            corpo["sezione"] = sezione
        if tipo_catasto:
            corpo["tipo_catasto"] = tipo_catasto
        if storica:
            corpo["tipo_visura"] = "storica"
        risposta = await self._chiama("POST", "/visura", json=corpo)
        ids = risposta.get("request_ids") or ([risposta["request_id"]] if risposta.get("request_id") else [])
        if not ids:
            raise ErroreVisure("visura-api non ha restituito l'id della richiesta")
        return [str(x) for x in ids]

    async def esito(self, request_id: str) -> dict[str, Any]:
        """{"status": "processing|completed|error", "data", "error", "tipo_catasto"}"""
        return await self._chiama("GET", f"/visura/{request_id}")


def unita_da_risposta(risposta: dict[str, Any]) -> list[dict[str, Any]]:
    """Unità (nel formato del lettore dei PDF) dal JSON di una richiesta completata. Gli
    intestati non si copiano: solo la titolarità dei terreni, senza nomi né codici fiscali."""
    from common.patrimonio.lettore_visure.lettore import norma_categoria, numero

    dati = risposta.get("data") or {}
    tipo = (risposta.get("tipo_catasto") or "").upper()[:1] or None
    immobili = dati.get("immobili") or [r.get("immobile") for r in dati.get("results") or [] if r.get("immobile")]
    uscita = []
    for im in immobili or []:
        k = {_chiave(a): v for a, v in (im or {}).items()}
        u: dict[str, Any] = {
            "catasto": tipo or ("T" if k.get("qualita") or k.get("reddito_dominicale") else "F"),
            "sezione": k.get("sezione") or None,
            "foglio": _testo(k.get("foglio")),
            "particella": _testo(k.get("particella")),
            "subalterno": _testo(k.get("sub") or k.get("subalterno")),
            "categoria": norma_categoria(k.get("categoria")),
            "classe": _testo(k.get("classe") or k.get("classe_terreno")),
            "consistenza": numero(k.get("consistenza")),
            "superficie_catastale": numero(k.get("superficie_catastale") or k.get("superficie_totale")),
            "rendita_euro": numero(k.get("rendita")),
            "indirizzo": _testo(k.get("indirizzo")),
            "zona_censuaria": _testo(k.get("zona") or k.get("zona_censuaria")),
            "microzona": _testo(k.get("micro_zona") or k.get("microzona")),
            "qualita": _testo(k.get("qualita") or k.get("qualita_classe")),
            "superficie_m2": numero(k.get("superficie") or k.get("superficie_m2")),
            "reddito_dominicale_euro": numero(k.get("reddito_dominicale")),
            "reddito_agrario_euro": numero(k.get("reddito_agrario")),
        }
        if u["foglio"] and u["particella"]:
            uscita.append(u)
    return uscita


def titolarita_da_risposta(risposta: dict[str, Any]) -> list[tuple[str, str]]:
    """(diritto, codice fiscale) degli intestati: servono solo a ricavare la titolarità e se
    l'immobile è intestato all'ente, poi si scartano."""
    dati = risposta.get("data") or {}
    uscita = []
    for i in dati.get("intestati") or []:
        k = {_chiave(a): v for a, v in i.items()}
        uscita.append((_testo(k.get("titolarita") or k.get("diritto")) or "", _testo(k.get("codice_fiscale")) or ""))
    return uscita


def _chiave(nome: str) -> str:
    import re
    import unicodedata

    t = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def _testo(v) -> str | None:
    if v is None:
        return None
    t = str(v).strip()
    return t or None
