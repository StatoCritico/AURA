"""Client minimo delle API REST di Bitrix24 con un webhook in ingresso (progettazione/aura_bitrix.md).

- `chiama(metodo, parametri)`: POST JSON a `<webhook>/<metodo>`; errori in [ErroreBitrix] con un
  messaggio leggibile e MAI l'indirizzo del webhook (contiene il codice segreto);
- limite di velocità: Bitrix24 ammette circa 2 richieste al secondo per webhook. Fra due chiamate
  passano almeno [intervallo] secondi (0,5); su QUERY_LIMIT_EXCEEDED si aspetta e si riprova.
  Orologio e attesa si possono sostituire (i test non aspettano davvero);
- `batch(comandi)`: fino a 50 comandi per chiamata (metodo `batch`, halt=0): un errore su un
  comando non ferma gli altri.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote

import httpx

log = logging.getLogger("common.webhook.bitrix24")

LOTTO = 50  # comandi per batch (limite di Bitrix24)
INTERVALLO = 0.5  # secondi fra due richieste (circa 2 al secondo)
ATTESA_LIMITE = 2.0  # dopo QUERY_LIMIT_EXCEEDED

_MESSAGGI = {
    "NO_AUTH_FOUND": "Webhook non valido o revocato: controlla l'indirizzo in Bitrix24",
    "INVALID_CREDENTIALS": "Webhook non valido o revocato: controlla l'indirizzo in Bitrix24",
    "insufficient_scope": "Il webhook non ha il permesso per questa operazione (permessi del webhook in Bitrix24)",
    "INSUFFICIENT_SCOPE": "Il webhook non ha il permesso per questa operazione (permessi del webhook in Bitrix24)",
    "ACCESS_DENIED": "Accesso negato dall'utente del webhook in Bitrix24",
    "ERROR_METHOD_NOT_FOUND": "Metodo non disponibile su questo portale Bitrix24",
    "QUERY_LIMIT_EXCEEDED": "Troppe richieste a Bitrix24: riprova fra poco",
}

# tipi dei campi che contengono un utente: «user» (campi di sistema) ed «employee» (campi personalizzati
# di tipo Dipendente, come il RUP dei processi intelligenti: 20/12/2026)
TIPI_UTENTE = frozenset({"user", "employee"})


class ErroreBitrix(Exception):
    def __init__(self, messaggio: str, codice: str | None = None):
        super().__init__(messaggio)
        self.codice = codice


def messaggio_errore(errore: Any, descrizione: Any = None) -> str:
    codice = str(errore or "")
    testo = _MESSAGGI.get(codice)
    dettaglio = str(descrizione or "").strip()
    if testo:
        return testo + (f" ({dettaglio[:200]})" if dettaglio and codice not in ("NO_AUTH_FOUND", "INVALID_CREDENTIALS") else "")
    return (dettaglio or codice or "Errore di Bitrix24")[:300]


def query(parametri: dict[str, Any], prefisso: str | None = None) -> str:
    """Parametri nella forma di http_build_query di PHP (`fields[assignedById]=7`, `select[0]=id`),
    per i comandi di `batch`."""
    parti: list[str] = []
    for chiave, valore in parametri.items():
        nome = f"{prefisso}[{chiave}]" if prefisso else str(chiave)
        if isinstance(valore, dict):
            parti.append(query(valore, nome))
        elif isinstance(valore, (list, tuple)):
            parti.append(query({i: v for i, v in enumerate(valore)}, nome) if valore else f"{quote(nome)}=")
        else:
            if isinstance(valore, bool):
                valore = "Y" if valore else "N"
            parti.append(f"{quote(nome)}={quote('' if valore is None else str(valore), safe='')}")
    return "&".join(p for p in parti if p)


class ClientBitrix24:
    def __init__(self, url: str, *, http: httpx.AsyncClient | None = None, intervallo: float = INTERVALLO,
                 orologio: Callable[[], float] = time.monotonic,
                 attesa: Callable[[float], Awaitable[Any]] = asyncio.sleep, tentativi: int = 3,
                 timeout: float = 30.0):  # fmt: skip
        self._url = url if url.endswith("/") else url + "/"
        self._http = http
        self._proprio = http is None
        self.intervallo = intervallo
        self._orologio = orologio
        self._attesa = attesa
        self.tentativi = tentativi
        self.timeout = timeout
        self._ultima: float | None = None
        self.chiamate = 0  # richieste HTTP fatte (per il riepilogo e i test)
        self.atteso = 0.0  # secondi di attesa per il limite di velocità

    async def __aenter__(self) -> ClientBitrix24:
        return self

    async def __aexit__(self, *_):
        await self.chiudi()

    async def chiudi(self) -> None:
        if self._proprio and self._http is not None:
            await self._http.aclose()
            self._http = None

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=self.timeout, follow_redirects=False)
        return self._http

    async def _rispetta_limite(self) -> None:
        if self._ultima is not None:
            resta = self._ultima + self.intervallo - self._orologio()
            if resta > 0:
                self.atteso += resta
                await self._attesa(resta)
        self._ultima = self._orologio()

    async def chiama(self, metodo: str, parametri: dict[str, Any] | None = None) -> dict[str, Any]:
        """Risposta completa (result, total, next...) o ErroreBitrix."""
        for tentativo in range(1, self.tentativi + 1):
            await self._rispetta_limite()
            self.chiamate += 1
            try:
                r = await self._client().post(self._url + metodo, json=parametri or {})
            except httpx.TimeoutException as e:
                raise ErroreBitrix("Bitrix24 non ha risposto in tempo") from e
            except httpx.HTTPError as e:
                # il testo dell'eccezione può contenere l'indirizzo: solo il tipo
                raise ErroreBitrix(f"Bitrix24 non raggiungibile ({type(e).__name__})") from e
            try:
                dati = r.json()
            except ValueError:
                dati = None
            errore = dati.get("error") if isinstance(dati, dict) else None
            if errore == "QUERY_LIMIT_EXCEEDED" or r.status_code == 503:
                if tentativo < self.tentativi:
                    self.atteso += ATTESA_LIMITE
                    await self._attesa(ATTESA_LIMITE)
                    continue
                raise ErroreBitrix(_MESSAGGI["QUERY_LIMIT_EXCEEDED"], "QUERY_LIMIT_EXCEEDED")
            if errore:
                raise ErroreBitrix(messaggio_errore(errore, dati.get("error_description")), str(errore))
            if r.status_code >= 400 or not isinstance(dati, dict):
                if r.status_code in (401, 403):
                    raise ErroreBitrix(_MESSAGGI["NO_AUTH_FOUND"], str(r.status_code))
                if r.status_code == 404:
                    raise ErroreBitrix("Indirizzo del webhook o metodo non trovato (404)", "404")
                raise ErroreBitrix(f"Risposta inattesa di Bitrix24 (HTTP {r.status_code})", str(r.status_code))
            return dati
        raise ErroreBitrix(_MESSAGGI["QUERY_LIMIT_EXCEEDED"], "QUERY_LIMIT_EXCEEDED")  # pragma: no cover

    async def risultato(self, metodo: str, parametri: dict[str, Any] | None = None) -> Any:
        return (await self.chiama(metodo, parametri)).get("result")

    async def batch(self, comandi: dict[str, tuple[str, dict[str, Any]]]) -> tuple[dict[str, Any], dict[str, str]]:
        """Esegue i comandi a lotti di 50: (risultati per nome, errori leggibili per nome)."""
        risultati: dict[str, Any] = {}
        errori: dict[str, str] = {}
        nomi = list(comandi)
        for inizio in range(0, len(nomi), LOTTO):
            lotto = nomi[inizio:inizio + LOTTO]
            cmd = {n: f"{comandi[n][0]}?{query(comandi[n][1])}" for n in lotto}
            try:
                r = await self.risultato("batch", {"halt": 0, "cmd": cmd})
            except ErroreBitrix as e:
                for n in lotto:
                    errori[n] = str(e)
                continue
            r = r if isinstance(r, dict) else {}
            ok = r.get("result") if isinstance(r.get("result"), dict) else {}  # [] se vuoto (PHP)
            ko = r.get("result_error") if isinstance(r.get("result_error"), dict) else {}
            for n in lotto:
                if n in ko:
                    e = ko[n]
                    errori[n] = (messaggio_errore(e.get("error"), e.get("error_description"))
                                 if isinstance(e, dict) else messaggio_errore(None, e))  # fmt: skip
                elif n in ok:
                    risultati[n] = ok[n]
                else:
                    errori[n] = "Nessuna risposta da Bitrix24 per questo comando"
        return risultati, errori


# --- prova di connessione ----------------------------------------------------------------------


def _nome_utente(u: dict[str, Any]) -> str:
    return " ".join(str(x) for x in (u.get("NAME"), u.get("LAST_NAME")) if x).strip()


async def prova(client: ClientBitrix24, portale: str | None, entity_type_id: int | None = None) -> dict[str, Any]:
    """Sola lettura: profilo dell'utente del webhook, permessi (scope), processi intelligenti,
    numero di utenti attivi, campi dell'entità indicata. Un permesso mancante è un avviso, non
    un errore; un webhook non valido sì (ErroreBitrix)."""
    profilo = await client.risultato("profile") or {}
    esito: dict[str, Any] = {
        "portale": portale, "utente": _nome_utente(profilo) or None, "utente_id": profilo.get("ID"),
        "amministratore": bool(profilo.get("ADMIN")), "permessi": None, "entita": [], "utenti_attivi": None,
        "campi": None, "avvisi": [],
    }  # fmt: skip
    try:
        scope = await client.risultato("scope")
        esito["permessi"] = sorted(str(s) for s in scope) if isinstance(scope, list) else None
    except ErroreBitrix as e:
        esito["avvisi"].append(f"Permessi del webhook non leggibili: {e}")
    if esito["permessi"] is not None:
        for p in ("crm", "user"):
            if p not in esito["permessi"] and not any(x.startswith(p + "_") for x in esito["permessi"]):
                esito["avvisi"].append(f"Il webhook non ha il permesso «{p}»: aggiungilo in Bitrix24")
    entita = [{"entity_type_id": 2, "titolo": "Trattative"}]
    try:
        tipi = await client.risultato("crm.type.list", {"order": {"title": "ASC"}})
        for t in (tipi or {}).get("types", []) if isinstance(tipi, dict) else []:
            if isinstance(t, dict) and t.get("entityTypeId"):
                entita.append({"entity_type_id": int(t["entityTypeId"]), "titolo": str(t.get("title") or "")})
    except ErroreBitrix as e:
        esito["avvisi"].append(f"Processi intelligenti non leggibili: {e}")
    esito["entita"] = entita
    try:
        utenti = await client.chiama("user.get", {"FILTER": {"ACTIVE": True}, "sort": "ID", "order": "ASC"})
        esito["utenti_attivi"] = utenti.get("total", len(utenti.get("result") or []))
    except ErroreBitrix as e:
        esito["avvisi"].append(f"Utenti non leggibili: {e}")
    if entity_type_id:
        try:
            esito["campi"] = await campi(client, entity_type_id)
        except ErroreBitrix as e:
            esito["avvisi"].append(f"Campi dell'entità {entity_type_id} non leggibili: {e}")
    return esito


async def campi(client: ClientBitrix24, entity_type_id: int) -> list[dict[str, Any]]:
    """Campi dell'entità (crm.item.fields): nome, titolo, tipo, multiplo, sola lettura."""
    r = await client.risultato("crm.item.fields", {"entityTypeId": entity_type_id})
    campi_ = (r or {}).get("fields", {}) if isinstance(r, dict) else {}
    out = []
    for nome, d in campi_.items():
        d = d if isinstance(d, dict) else {}
        out.append({"nome": nome, "titolo": str(d.get("title") or d.get("formLabel") or nome), "tipo": d.get("type"),
                    "multiplo": bool(d.get("isMultiple")), "sola_lettura": bool(d.get("isReadOnly"))})  # fmt: skip
    return sorted(out, key=lambda c: (c["tipo"] not in TIPI_UTENTE, c["nome"]))
