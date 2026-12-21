"""Client del servizio `visure-sister` (container `aura-visure`): accesso assistito con SPID o CIE
all'area riservata dell'Agenzia delle Entrate e scarico delle visure e delle mappe.

Contratto: progettazione/aura_visure_sister.md, sezione 1 (19/12/2026). Configurazione:

    VISURA_URL=http://aura-visure:8000    VISURA_API_KEY=<API_KEY del servizio>   (intestazione X-API-Key)

Gli errori (`ErroreServizio`) hanno un messaggio in italiano da mostrare all'utente e lo stato
HTTP da restituire. Il corpo degli input (clic, testo digitato, tasti) non compare MAI nei
messaggi d'errore né nei log: passa solo verso la pagina dell'Agenzia.
"""

from __future__ import annotations

import hashlib
import os
import re
from http import HTTPStatus
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

CANALI = ("sister", "personale")
DOCUMENTI = ("attuale_pdf", "attuale_xml", "storica_pdf", "storica_xml", "planimetria", "elaborato", "mappa",
             "mappa_vettoriale")  # fmt: skip
STATI_SESSIONE = ("accesso", "pronta", "occupata", "scaduta", "chiusa", "errore")
STATI_LAVORO = ("in_coda", "in_corso", "completato", "fermato", "errore")
CONCLUSI = ("completato", "fermato", "errore")
TIPI_INPUT = ("clic", "doppio_clic", "testo", "tasto", "rotella", "indietro", "ricarica")
# nomi dei tasti di Playwright (Enter, Tab, Backspace, ArrowDown, F5...), anche con i modificatori (Shift+Tab)
_TASTO = re.compile(r"^(?:(?:Shift|Control|Alt|Meta)\+){0,3}[A-Za-z0-9]{1,12}$")
LARGHEZZA, ALTEZZA = 1280, 800
MAX_TESTO = 500  # caratteri di un input di testo
MAX_SCHERMO = 5 * 1024 * 1024  # byte di una schermata
MAX_FILE = 200 * 1024 * 1024  # byte di un documento
ATTESA_SCHERMO = 15.0  # secondi: il servizio aspetta fino a 10 s una schermata nuova
_ID = re.compile(r"^[A-Za-z0-9_.\-]{1,100}$")
_NOME_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,199}$")


class ErroreServizio(Exception):
    """Errore del servizio visure, con il messaggio per l'utente e lo stato HTTP da restituire."""

    def __init__(self, messaggio: str, stato: int = HTTPStatus.BAD_GATEWAY):
        super().__init__(messaggio)
        self.messaggio = messaggio
        self.stato = int(stato)


class InputNonValido(ErroreServizio):
    def __init__(self, messaggio: str):
        super().__init__(messaggio, HTTPStatus.UNPROCESSABLE_ENTITY)


def configurato() -> bool:
    return bool(os.environ.get("VISURA_URL", "").strip())


def _id(valore: Any, cosa: str) -> str:
    v = str(valore or "")
    if not _ID.match(v):
        raise ErroreServizio(f"Identificativo {cosa} non valido", HTTPStatus.UNPROCESSABLE_ENTITY)
    return v


def _intero(v: Any, minimo: int, massimo: int, nome: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int | float):
        raise InputNonValido(f"«{nome}» deve essere un numero")
    n = int(v)
    if not minimo <= n <= massimo:
        raise InputNonValido(f"«{nome}» fuori dalla pagina ({minimo}-{massimo})")
    return n


def valida_input(corpo: Any) -> dict[str, Any]:
    """Azione verso la pagina, ripulita: solo i campi del contratto. I messaggi d'errore non
    ripetono MAI il testo digitato."""
    if not isinstance(corpo, dict):
        raise InputNonValido("Azione non valida")
    tipo = corpo.get("tipo")
    if tipo not in TIPI_INPUT:
        raise InputNonValido("Tipo di azione non valido")
    if tipo in ("clic", "doppio_clic"):
        return {"tipo": tipo, "x": _intero(corpo.get("x"), 0, LARGHEZZA - 1, "x"),
                "y": _intero(corpo.get("y"), 0, ALTEZZA - 1, "y")}  # fmt: skip
    if tipo == "rotella":
        return {"tipo": tipo, "x": _intero(corpo.get("x"), 0, LARGHEZZA - 1, "x"),
                "y": _intero(corpo.get("y"), 0, ALTEZZA - 1, "y"), "dy": _intero(corpo.get("dy"), -5000, 5000, "dy")}  # fmt: skip
    if tipo == "testo":
        testo = corpo.get("testo")
        if not isinstance(testo, str) or not testo or len(testo) > MAX_TESTO:
            raise InputNonValido(f"Testo mancante o più lungo di {MAX_TESTO} caratteri")
        return {"tipo": tipo, "testo": testo}
    if tipo == "tasto":
        if not isinstance(corpo.get("tasto"), str) or not _TASTO.match(corpo["tasto"]):
            raise InputNonValido("Tasto non ammesso")
        return {"tipo": tipo, "tasto": corpo["tasto"]}
    return {"tipo": tipo}


class ClientSister:
    """Client asincrono del servizio (un'istanza per richiesta; chiuderlo con `async with`)."""

    def __init__(self, base_url: str | None = None, chiave: str | None = None, timeout: float = 30.0,
                 transport: httpx.AsyncBaseTransport | None = None):  # fmt: skip
        self.base_url = (base_url if base_url is not None else os.environ.get("VISURA_URL", "")).strip().rstrip("/")
        if not self.base_url:
            raise ErroreServizio("Servizio delle visure non configurato (VISURA_URL)", HTTPStatus.SERVICE_UNAVAILABLE)
        chiave = chiave if chiave is not None else os.environ.get("VISURA_API_KEY", "")
        intestazioni = {"X-API-Key": chiave} if chiave else {}
        self._http = httpx.AsyncClient(base_url=self.base_url, timeout=timeout, headers=intestazioni, transport=transport)

    async def chiudi(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> ClientSister:
        return self

    async def __aexit__(self, *_exc) -> None:
        await self.chiudi()

    # ------------------------------------------------------------------ chiamate

    @staticmethod
    def _dettaglio(r: httpx.Response) -> str | None:
        try:
            d = r.json().get("detail")
        except (ValueError, AttributeError):
            return None
        return d if isinstance(d, str) and d.strip() else None

    def _errore(self, r: httpx.Response, cosa: str) -> ErroreServizio:
        dettaglio = self._dettaglio(r)
        if r.status_code in (401, 403):
            return ErroreServizio("Chiave del servizio delle visure non valida (VISURA_API_KEY)", HTTPStatus.BAD_GATEWAY)
        if r.status_code == 404:
            return ErroreServizio(dettaglio or f"{cosa}: non trovato nel servizio delle visure", HTTPStatus.NOT_FOUND)
        if r.status_code == 409:  # stato della sessione o del lavoro che non permette l'operazione
            return ErroreServizio(dettaglio or f"{cosa}: non possibile in questo stato dell'accesso", HTTPStatus.CONFLICT)
        if r.status_code == 422:
            return ErroreServizio(dettaglio or f"{cosa}: richiesta rifiutata dal servizio", HTTPStatus.UNPROCESSABLE_ENTITY)
        if r.status_code == 429:  # oltre SESSIONI_MASSIME del servizio
            return ErroreServizio("Troppi accessi aperti nel servizio delle visure: riprova tra qualche minuto "
                                  "o chiedi a un collega di uscire", HTTPStatus.TOO_MANY_REQUESTS)  # fmt: skip
        if r.status_code == 503:
            return ErroreServizio(dettaglio or "Il servizio delle visure è occupato: riprova tra poco",
                                  HTTPStatus.SERVICE_UNAVAILABLE)  # fmt: skip
        if r.status_code == 502:  # comando non riuscito sulla pagina dell'Agenzia
            return ErroreServizio("Il comando non è riuscito sulla pagina dell'Agenzia"
                                  + (f": {dettaglio}" if dettaglio else ": riprova"), HTTPStatus.BAD_GATEWAY)  # fmt: skip
        return ErroreServizio(f"{cosa}: il servizio delle visure ha risposto {r.status_code}", HTTPStatus.BAD_GATEWAY)

    async def _chiama(self, metodo: str, percorso: str, cosa: str, **kw) -> httpx.Response:
        try:
            r = await self._http.request(metodo, percorso, **kw)
        except httpx.TimeoutException as e:
            raise ErroreServizio("Il servizio delle visure non ha risposto in tempo", HTTPStatus.GATEWAY_TIMEOUT) from e
        except httpx.HTTPError as e:
            raise ErroreServizio("Il servizio delle visure non risponde", HTTPStatus.BAD_GATEWAY) from e
        if r.status_code >= 400:
            raise self._errore(r, cosa)
        return r

    async def _json(self, metodo: str, percorso: str, cosa: str, **kw) -> dict[str, Any]:
        r = await self._chiama(metodo, percorso, cosa, **kw)
        try:
            d = r.json()
        except ValueError as e:
            raise ErroreServizio(f"{cosa}: risposta non leggibile dal servizio delle visure") from e
        if not isinstance(d, dict):
            raise ErroreServizio(f"{cosa}: risposta inattesa dal servizio delle visure")
        return d

    # ------------------------------------------------------------------ salute e sessioni

    async def salute(self) -> dict[str, Any]:
        return await self._json("GET", "/health", "Stato del servizio")

    async def apri_sessione(self, utente: str, canale: str) -> dict[str, Any]:
        if canale not in CANALI:
            raise ErroreServizio("Canale non valido: sister o personale", HTTPStatus.UNPROCESSABLE_ENTITY)
        return await self._json("POST", "/sessioni", "Apertura dell'accesso", json={"utente": str(utente), "canale": canale})

    async def sessione_di(self, utente: str) -> dict[str, Any] | None:
        d = await self._json("GET", "/sessioni", "Sessione", params={"utente": str(utente)})
        s = d.get("sessione")
        return s if isinstance(s, dict) else None

    async def sessione(self, sessione_id: str) -> dict[str, Any]:
        return await self._json("GET", f"/sessioni/{quote(_id(sessione_id, 'della sessione'))}", "Sessione")

    async def schermo(self, sessione_id: str, dopo: int | None = None) -> tuple[bytes, int | None] | None:
        """Ultima schermata (JPEG) e il suo numero; None se non ce n'è una più nuova di `dopo`.
        La risposta si legge a blocchi, con un limite di dimensione."""
        params = {"dopo": int(dopo)} if dopo is not None else None
        percorso = f"/sessioni/{quote(_id(sessione_id, 'della sessione'))}/schermo"
        try:
            async with self._http.stream("GET", percorso, params=params,
                                         timeout=httpx.Timeout(ATTESA_SCHERMO, connect=5.0)) as r:  # fmt: skip
                if r.status_code == HTTPStatus.NO_CONTENT:
                    return None
                if r.status_code >= 400:
                    await r.aread()
                    raise self._errore(r, "Schermata")
                blocchi, totale = [], 0
                async for b in r.aiter_bytes():
                    totale += len(b)
                    if totale > MAX_SCHERMO:
                        raise ErroreServizio("Schermata troppo grande")
                    blocchi.append(b)
                n = r.headers.get("X-Schermo-N")
        except httpx.TimeoutException as e:
            raise ErroreServizio("Il servizio delle visure non ha risposto in tempo", HTTPStatus.GATEWAY_TIMEOUT) from e
        except httpx.HTTPError as e:
            raise ErroreServizio("Il servizio delle visure non risponde", HTTPStatus.BAD_GATEWAY) from e
        return b"".join(blocchi), int(n) if n and n.isdigit() else None

    async def input(self, sessione_id: str, azione: dict[str, Any]) -> None:
        """Inoltra un'azione già validata (`valida_input`). Il corpo non si registra mai."""
        await self._chiama("POST", f"/sessioni/{quote(_id(sessione_id, 'della sessione'))}/input", "Azione sulla pagina",
                           json=azione)  # fmt: skip

    async def esci(self, sessione_id: str) -> dict[str, Any]:
        return await self._json("POST", f"/sessioni/{quote(_id(sessione_id, 'della sessione'))}/esci", "Uscita")

    # ------------------------------------------------------------------ lavori

    async def crea_lavoro(self, sessione_id: str, riferimento: str, elementi: list[dict[str, Any]] | str,
                          pausa_secondi: float = 3, documenti: list[str] | None = None,
                          solo_elenco: bool = False, visure_soggetto: str | None = None) -> dict[str, Any]:  # fmt: skip
        """`elementi` = elenco del contratto o "tutti" (canale personale); con "tutti" i documenti
        chiesti vanno in `documenti` (campo in più del corpo, vedi aura_visure_sister.md)."""
        corpo: dict[str, Any] = {"riferimento": str(riferimento), "elementi": elementi, "pausa_secondi": pausa_secondi}
        if documenti:
            corpo["documenti"] = list(documenti)
        if solo_elenco:  # 21/12/2026: solo l'elenco degli immobili (canale personale), nessun documento
            corpo["solo_elenco"] = True
        if visure_soggetto:  # «sintetica» o «analitica»: dopo l'elenco, una per denominazione × provincia
            corpo["visure_soggetto"] = visure_soggetto
        return await self._json("POST", f"/sessioni/{quote(_id(sessione_id, 'della sessione'))}/lavori", "Lavoro",
                                json=corpo)  # fmt: skip

    async def lavoro(self, lavoro_id: str) -> dict[str, Any]:
        return await self._json("GET", f"/lavori/{quote(_id(lavoro_id, 'del lavoro'))}", "Lavoro")

    async def cancella_lavoro(self, lavoro_id: str) -> None:
        await self._chiama("DELETE", f"/lavori/{quote(_id(lavoro_id, 'del lavoro'))}", "Lavoro")

    async def scarica_file(self, lavoro_id: str, nome: str, destinazione: Path, sha256_atteso: str | None = None) -> tuple[int, str]:
        """Scrive il file del lavoro in `destinazione` a blocchi; dà byte e impronta. Con
        `sha256_atteso` controlla che il file sia arrivato intero."""
        if not _NOME_FILE.match(nome or "") or ".." in nome:
            raise ErroreServizio("Nome di file del servizio non valido")
        percorso = f"/lavori/{quote(_id(lavoro_id, 'del lavoro'))}/file/{quote(nome)}"
        h, totale = hashlib.sha256(), 0
        try:
            async with self._http.stream("GET", percorso, timeout=httpx.Timeout(120.0, connect=5.0)) as r:
                if r.status_code >= 400:
                    await r.aread()
                    raise self._errore(r, f"File {nome}")
                with destinazione.open("wb") as f:
                    async for b in r.aiter_bytes():
                        totale += len(b)
                        if totale > MAX_FILE:
                            raise ErroreServizio(f"File {nome} troppo grande")
                        h.update(b)
                        f.write(b)
        except httpx.TimeoutException as e:
            raise ErroreServizio("Il servizio delle visure non ha risposto in tempo", HTTPStatus.GATEWAY_TIMEOUT) from e
        except httpx.HTTPError as e:
            raise ErroreServizio("Il servizio delle visure non risponde", HTTPStatus.BAD_GATEWAY) from e
        impronta = h.hexdigest()
        if sha256_atteso and impronta != sha256_atteso.lower():
            raise ErroreServizio(f"File {nome} arrivato incompleto (impronta diversa)")
        return totale, impronta
