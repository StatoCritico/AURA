"""Client del servizio `portali-energia` (container `aura-portali-energia`): accesso assistito ai portali dell'energia
e scarico delle curve. Contratto: progettazione/aura_energia_curve.md.

    PORTALI_ENERGIA_URL=http://portali-energia:8000    PORTALI_ENERGIA_API_KEY=<API_KEY del servizio>

Come per le visure, il corpo degli input (clic, testo digitato, tasti) passa solo verso la pagina del portale: non
compare mai nei messaggi d'errore né nei log.
"""

from __future__ import annotations

import hashlib
import os
import re
from http import HTTPStatus
from typing import Any

import httpx

from common.patrimonio.visure_sister import MAX_SCHERMO, ErroreServizio, valida_input

__all__ = ["CANALI", "CONCLUSI", "GRANDEZZE_ED", "ClientPortali", "ErroreServizio", "configurato", "valida_input"]

# canale -> (etichetta, scarico automatico realizzato)
CANALI: dict[str, tuple[str, bool]] = {
    "e_distribuzione": ("e-distribuzione – Portale Clienti", True),
    "acquirente_unico": ("Acquirente Unico – Portale Consumi", False),
}
CONCLUSI = ("completato", "fermato", "errore")
# grandezze che la pagina delle curve di e-distribuzione fa scegliere (ufficio, 23/12/2026)
GRANDEZZE_ED = ("attiva_prelevata", "attiva_immessa", "reattiva_prelevata", "reattiva_induttiva_prelevata",
                "reattiva_capacitiva_prelevata", "reattiva_immessa")  # fmt: skip
MESI_INDIETRO = 18  # massimo del portale di e-distribuzione
MAX_FILE = 40 * 1024 * 1024
_ID = re.compile(r"^[A-Za-z0-9_\-]{1,100}$")
_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,99}$")


def configurato() -> bool:
    return bool(os.environ.get("PORTALI_ENERGIA_URL", "").strip() and os.environ.get("PORTALI_ENERGIA_API_KEY", "").strip())


def _parte(v: Any, regola: re.Pattern = _ID) -> str:
    if not regola.match(str(v or "")) or ".." in str(v):
        raise ErroreServizio("Identificativo non valido", HTTPStatus.UNPROCESSABLE_ENTITY)
    return str(v)


class ClientPortali:
    def __init__(self, timeout: float = 30.0, transport: httpx.AsyncBaseTransport | None = None):
        if not configurato():
            raise ErroreServizio("Servizio dei portali dell'energia non configurato (PORTALI_ENERGIA_URL e "
                                 "PORTALI_ENERGIA_API_KEY)", HTTPStatus.SERVICE_UNAVAILABLE)  # fmt: skip
        self._http = httpx.AsyncClient(base_url=os.environ["PORTALI_ENERGIA_URL"].strip().rstrip("/"), timeout=timeout,
                                       headers={"X-API-Key": os.environ["PORTALI_ENERGIA_API_KEY"].strip()},
                                       transport=transport)  # fmt: skip

    async def __aenter__(self) -> ClientPortali:
        return self

    async def __aexit__(self, *_exc) -> None:
        await self._http.aclose()

    async def _chiama(self, metodo: str, percorso: str, massimo: int = MAX_FILE, **kw) -> httpx.Response:
        """Risposta letta a blocchi con un limite; gli errori diventano [ErroreServizio] con il messaggio del servizio."""
        try:
            async with self._http.stream(metodo, percorso, **kw) as r:
                blocchi, totale = [], 0
                async for b in r.aiter_bytes():
                    totale += len(b)
                    if totale > massimo:
                        raise ErroreServizio("Risposta del servizio troppo grande")
                    blocchi.append(b)
                risposta = httpx.Response(r.status_code, headers={k: v for k, v in r.headers.items() if k.startswith("x-")},
                                          content=b"".join(blocchi))  # fmt: skip
        except httpx.TimeoutException as e:
            raise ErroreServizio("Il servizio dei portali non ha risposto in tempo", HTTPStatus.GATEWAY_TIMEOUT) from e
        except httpx.HTTPError as e:
            raise ErroreServizio("Il servizio dei portali non risponde") from e
        if risposta.status_code < 400:
            return risposta
        try:
            dettaglio = risposta.json().get("detail")
        except (ValueError, AttributeError):
            dettaglio = None
        if risposta.status_code in (401, 403):
            raise ErroreServizio("Chiave del servizio dei portali non valida (PORTALI_ENERGIA_API_KEY)")
        stato = risposta.status_code if risposta.status_code in (404, 409, 422, 429, 503) else HTTPStatus.BAD_GATEWAY
        raise ErroreServizio(dettaglio if isinstance(dettaglio, str) and dettaglio else
                             f"Il servizio dei portali ha risposto {risposta.status_code}", stato)  # fmt: skip

    async def _json(self, metodo: str, percorso: str, **kw) -> dict[str, Any]:
        try:
            d = (await self._chiama(metodo, percorso, **kw)).json()
        except ValueError as e:
            raise ErroreServizio("Risposta non leggibile dal servizio dei portali") from e
        if not isinstance(d, dict):
            raise ErroreServizio("Risposta inattesa dal servizio dei portali")
        return d

    async def salute(self) -> dict[str, Any]:
        return await self._json("GET", "/health")

    async def apri(self, utente: str, canale: str) -> dict[str, Any]:
        return await self._json("POST", "/sessioni", json={"utente": utente, "canale": canale}, timeout=60)

    async def sessione_di(self, utente: str) -> dict[str, Any] | None:
        s = (await self._json("GET", "/sessioni", params={"utente": utente})).get("sessione")
        return s if isinstance(s, dict) else None

    async def schermo(self, sessione: str, dopo: int | None) -> tuple[bytes, int | None] | None:
        r = await self._chiama("GET", f"/sessioni/{_parte(sessione)}/schermo", MAX_SCHERMO,
                               params={"dopo": dopo} if dopo is not None else None, timeout=httpx.Timeout(15, connect=5))  # fmt: skip
        n = r.headers.get("x-schermo-n", "")
        return None if r.status_code == HTTPStatus.NO_CONTENT else (r.content, int(n) if n.isdigit() else None)

    async def input(self, sessione: str, azione: dict[str, Any]) -> None:
        await self._chiama("POST", f"/sessioni/{_parte(sessione)}/input", json=azione)

    async def esci(self, sessione: str) -> dict[str, Any]:
        return await self._json("POST", f"/sessioni/{_parte(sessione)}/esci", timeout=60)

    async def crea_lavoro(self, sessione: str, corpo: dict[str, Any]) -> dict[str, Any]:
        return await self._json("POST", f"/sessioni/{_parte(sessione)}/lavori", json=corpo)

    async def lavoro(self, lavoro: str) -> dict[str, Any]:
        return await self._json("GET", f"/lavori/{_parte(lavoro)}")

    async def riprendi(self, lavoro: str) -> dict[str, Any]:
        return await self._json("POST", f"/lavori/{_parte(lavoro)}/riprendi")

    async def ferma(self, lavoro: str) -> dict[str, Any]:
        return await self._json("POST", f"/lavori/{_parte(lavoro)}/ferma", timeout=130)

    async def cancella(self, lavoro: str) -> None:
        await self._chiama("DELETE", f"/lavori/{_parte(lavoro)}")

    async def _file(self, percorso: str, sha256: str) -> bytes:
        b = (await self._chiama("GET", percorso, timeout=120)).content
        if hashlib.sha256(b).hexdigest() != sha256:
            raise ErroreServizio("File arrivato incompleto dal servizio dei portali")
        return b

    async def file_lavoro(self, lavoro: str, nome: str, sha256: str) -> bytes:
        return await self._file(f"/lavori/{_parte(lavoro)}/file/{_parte(nome, _FILE)}", sha256)

    async def raccolto(self, sessione: str, nome: str, sha256: str) -> bytes:
        return await self._file(f"/sessioni/{_parte(sessione)}/raccolti/{_parte(nome, _FILE)}", sha256)

    async def togli_raccolto(self, sessione: str, nome: str) -> None:
        await self._chiama("DELETE", f"/sessioni/{_parte(sessione)}/raccolti/{_parte(nome, _FILE)}")
