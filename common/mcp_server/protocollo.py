"""Protocollo MCP (JSON-RPC 2.0) del server di AURA, senza SDK.

Perché senza l'SDK ufficiale `mcp`: il suo trasporto Streamable HTTP è un'applicazione ASGI
(Starlette/anyio), mentre l'API di AURA è Flask (WSGI) con le viste asincrone sul ciclo del processo
(api/src/web.py). Per stare DENTRO l'API (stessa autenticazione, stessi permessi dei gruppi, stesso
database) servirebbe un secondo server ASGI o un contenitore in più; il sottoinsieme che serve
(richieste JSON, risposte JSON, nessuno stream) sono poche decine di righe, nello stesso stile del
client minimo common/mcp_client.py.

Metodi: `initialize`, `notifications/initialized` (e le altre notifiche: nessuna risposta), `ping`,
`tools/list`, `tools/call`. Senza sessione (nessuna intestazione Mcp-Session-Id): ogni richiesta
porta la chiave e vale da sola. Gli errori di uno strumento tornano come risultato con
`isError: true` (si vedono nel modello), quelli di protocollo come errori JSON-RPC.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

VERSIONI = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
VERSIONE_PREDEFINITA = "2025-06-18"

ERRORE_SINTASSI = -32700
RICHIESTA_NON_VALIDA = -32600
METODO_SCONOSCIUTO = -32601
PARAMETRI_NON_VALIDI = -32602
ERRORE_INTERNO = -32603


class ErroreStrumento(Exception):
    """Errore da mostrare al modello come risultato con isError (parametri sbagliati, dato assente...)."""

    esito = "ERRORE"


class StrumentoNegato(ErroreStrumento):
    """L'utente della chiave non ha il permesso per lo strumento."""

    esito = "NEGATO"


class FonteNonDisponibile(ErroreStrumento):
    """La fonte esterna non ha risposto: lo si dice, senza inventare risultati."""

    esito = "NON_RAGGIUNTA"


@dataclass
class Strumento:
    nome: str
    titolo: str
    descrizione: str
    schema: dict[str, Any]  # inputSchema (JSON Schema, type object)
    esegui: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]
    voci: tuple[str, ...] = ()  # voci del menu: basta il permesso «mostra» su una di esse
    esterno: bool = False  # interroga una fonte fuori da AURA (openWorldHint)
    ruoli: tuple[str, ...] = ()  # ruoli interni richiesti (uno basta; ADMIN passa sempre)
    modulo: str | None = None  # modulo di atti-pa che l'ente deve avere
    extra: dict[str, Any] = field(default_factory=dict)
    scrive: bool = False  # modifica dati: readOnlyHint falso, il client chiede l'approvazione

    def descrittore(self) -> dict[str, Any]:
        return {
            "name": self.nome,
            "title": self.titolo,
            "description": self.descrizione,
            "inputSchema": self.schema,
            "annotations": {"title": self.titolo, "readOnlyHint": not self.scrive, "destructiveHint": self.scrive,
                            "idempotentHint": not self.scrive, "openWorldHint": self.esterno},
        }


# --- validazione minima degli argomenti (sottoinsieme di JSON Schema usato dagli strumenti) -----------

_TIPI = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
    "null": lambda v: v is None,
}


def _controlla(valore: Any, schema: dict[str, Any], percorso: str) -> str | None:
    tipo = schema.get("type")
    if tipo is not None:
        tipi = tipo if isinstance(tipo, list) else [tipo]
        if not any(_TIPI[t](valore) for t in tipi):
            return f"{percorso}: tipo {' o '.join(tipi)} atteso"
    if "enum" in schema and valore not in schema["enum"]:
        return f"{percorso}: valore non ammesso (ammessi: {', '.join(map(str, schema['enum']))})"
    if isinstance(valore, str) and "maxLength" in schema and len(valore) > schema["maxLength"]:
        return f"{percorso}: al massimo {schema['maxLength']} caratteri"
    if isinstance(valore, int | float) and not isinstance(valore, bool):
        if "minimum" in schema and valore < schema["minimum"]:
            return f"{percorso}: almeno {schema['minimum']}"
        if "maximum" in schema and valore > schema["maximum"]:
            return f"{percorso}: al massimo {schema['maximum']}"
    if isinstance(valore, list):
        if "maxItems" in schema and len(valore) > schema["maxItems"]:
            return f"{percorso}: al massimo {schema['maxItems']} elementi"
    if isinstance(valore, dict) and schema.get("type") == "object":
        return valida_argomenti(valore, schema, percorso)
    return None


def valida_argomenti(argomenti: Any, schema: dict[str, Any], percorso: str = "argomenti") -> str | None:
    """Messaggio d'errore se gli argomenti non rispettano lo schema (None se vanno bene)."""
    if not isinstance(argomenti, dict):
        return f"{percorso}: oggetto atteso"
    proprieta = schema.get("properties") or {}
    for nome in schema.get("required") or []:
        if argomenti.get(nome) is None:
            return f"{percorso}: manca «{nome}»"
    if schema.get("additionalProperties") is False:
        for nome in argomenti:
            if nome not in proprieta:
                return f"{percorso}: parametro sconosciuto «{nome}»"
    for nome, valore in argomenti.items():
        if nome in proprieta and valore is not None:
            if errore := _controlla(valore, proprieta[nome], f"{percorso}.{nome}"):
                return errore
    return None


# --- JSON-RPC ---------------------------------------------------------------------------------------


def errore(id_: Any, codice: int, messaggio: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": codice, "message": messaggio}}


def _risposta(id_: Any, risultato: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": id_, "result": risultato}


def risultato_strumento(dati: dict[str, Any], errore_: bool = False) -> dict[str, Any]:
    testo = json.dumps(dati, ensure_ascii=False, indent=1, default=str)
    return {"content": [{"type": "text", "text": testo}], "structuredContent": dati, "isError": errore_}


@dataclass
class Server:
    nome: str
    versione: str
    strumenti: list[Strumento]
    istruzioni: str = ""
    titolo: str = "AURA – Ufficio tecnico"

    def versione_protocollo(self, chiesta: Any) -> str:
        return chiesta if chiesta in VERSIONI else VERSIONE_PREDEFINITA

    async def gestisci(
        self,
        messaggio: Any,
        visibili: Callable[[], Awaitable[list[Strumento]]],
        chiama: Callable[[Strumento, dict[str, Any]], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any] | None:
        """Risposta a un messaggio JSON-RPC (None per notifiche e risposte del client).
        [visibili] dà gli strumenti che l'utente può usare (tools/list); [chiama] controlla il
        permesso, esegue (con registro e limiti) e restituisce il risultato di tools/call già pronto
        (risultato_strumento): anche la chiamata a uno strumento non permesso si registra."""
        if not isinstance(messaggio, dict) or messaggio.get("jsonrpc") != "2.0":
            return errore(None, RICHIESTA_NON_VALIDA, "Richiesta JSON-RPC 2.0 non valida")
        metodo = messaggio.get("method")
        id_ = messaggio.get("id")
        if metodo is None:
            return None  # risposta del client a una nostra richiesta: non ne facciamo
        if not isinstance(metodo, str):
            return errore(id_, RICHIESTA_NON_VALIDA, "Metodo non valido")
        if "id" not in messaggio:
            return None  # notifica (notifications/initialized, cancelled...): nessuna risposta
        parametri = messaggio.get("params") or {}
        if not isinstance(parametri, dict):
            return errore(id_, PARAMETRI_NON_VALIDI, "params deve essere un oggetto")
        if metodo == "initialize":
            return _risposta(id_, {
                "protocolVersion": self.versione_protocollo(parametri.get("protocolVersion")),
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": self.nome, "title": self.titolo, "version": self.versione},
                "instructions": self.istruzioni,
            })  # fmt: skip
        if metodo == "ping":
            return _risposta(id_, {})
        if metodo == "tools/list":
            return _risposta(id_, {"tools": [s.descrittore() for s in await visibili()]})
        if metodo == "tools/call":
            nome = parametri.get("name")
            argomenti = parametri.get("arguments") or {}
            scelto = next((s for s in self.strumenti if s.nome == nome), None)
            if scelto is None:
                return errore(id_, PARAMETRI_NON_VALIDI, f"Strumento sconosciuto: {nome}")
            if not isinstance(argomenti, dict):
                return errore(id_, PARAMETRI_NON_VALIDI, "arguments deve essere un oggetto")
            # permesso, validazione degli argomenti (valida_argomenti), esecuzione e registro: in [chiama]
            return _risposta(id_, await chiama(scelto, argomenti))
        if metodo in ("resources/list", "prompts/list"):
            chiave = metodo.split("/")[0]
            return _risposta(id_, {chiave: []})
        return errore(id_, METODO_SCONOSCIUTO, f"Metodo non supportato: {metodo}")
