"""Contratto degli strumenti MCP del RAG degli archivi (versione 1, progettazione/aura_rag_mcp.md).

Un server MCP «RAG per AURA» espone questi strumenti, tutti di sola lettura. AURA chiama sempre
`cerca_passaggi`; gli altri servono a chi consulta il server da un client MCP (Claude Desktop, la prova
in Archivi → Server MCP) e a un'evoluzione futura dell'assistente.

    descrivi          ente, adattatore, versione del contratto, capacità del RAG collegato
    elenca_archivi    archivi (topic) consultabili con la chiave, con le sottocategorie
    cerca_passaggi    passaggi pertinenti a una domanda negli archivi scelti (nessuna risposta generata)
    elenca_documenti  documenti di un archivio, a pagine, con i dati di catalogo
    testo_documento   testo di un documento, a sezioni

Ogni risultato porta `ente` (codice dell'ente servito, se il server ne serve uno), `contratto` e
`data_ora`. Un passaggio di `cerca_passaggi` ha la forma di `passaggio()`. Un RAG che non offre una
capacità risponde con un errore dello strumento (isError) che lo dice: AURA non inventa risultati.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

VERSIONE = "1"
PREFISSO_CODICE = "rag"  # codici dei server in Archivi → Server MCP: «rag» o «rag-<nome>»

DESCRIVI = "descrivi"
ELENCA_ARCHIVI = "elenca_archivi"
CERCA_PASSAGGI = "cerca_passaggi"
ELENCA_DOCUMENTI = "elenca_documenti"
TESTO_DOCUMENTO = "testo_documento"
NOMI = (DESCRIVI, ELENCA_ARCHIVI, CERCA_PASSAGGI, ELENCA_DOCUMENTI, TESTO_DOCUMENTO)

MAX_PASSAGGI = 20
MAX_DOMANDA = 2000


def codice_rag(codice: str | None) -> bool:
    """Il server di Archivi → Server MCP è un RAG degli archivi (codice «rag» o «rag-…»)."""
    c = (codice or "").strip().lower()
    return c == PREFISSO_CODICE or c.startswith(PREFISSO_CODICE + "-")


@dataclass(frozen=True)
class Definizione:
    nome: str
    titolo: str
    descrizione: str
    schema: dict[str, Any]


_ARCHIVI = {"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 100}, "maxItems": 50,
            "description": "Codici degli archivi (topic) in cui cercare; vuoto = tutti quelli consultabili"}  # fmt: skip

DEFINIZIONI: tuple[Definizione, ...] = (
    Definizione(
        DESCRIVI, "Descrizione del RAG",
        "Ente servito, adattatore e capacità del RAG collegato (ricerca negli archivi, elenco e testo dei "
        "documenti). Da chiamare per sapere che cosa il server sa fare.",
        {"type": "object", "properties": {}, "additionalProperties": False},
    ),
    Definizione(
        ELENCA_ARCHIVI, "Archivi consultabili",
        "Archivi documentali (topic) del RAG consultabili con la chiave del server, con le sottocategorie.",
        {"type": "object", "properties": {}, "additionalProperties": False},
    ),
    Definizione(
        CERCA_PASSAGGI, "Cerca negli archivi",
        "Passaggi dei documenti degli archivi pertinenti alla domanda (testo della sezione, documento, dati di "
        "catalogo, punteggio). Non scrive risposte: cita sempre il documento e la parte dei passaggi usati.",
        {"type": "object", "required": ["domanda"], "additionalProperties": False, "properties": {
            "domanda": {"type": "string", "minLength": 1, "maxLength": MAX_DOMANDA},
            "archivi": _ARCHIVI,
            "sottoarchivi": {"type": "array", "items": {"type": "string", "maxLength": 100}, "maxItems": 50},
            "quanti": {"type": "integer", "minimum": 1, "maximum": MAX_PASSAGGI},
            "data_da": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
            "data_a": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
        }},
    ),
    Definizione(
        ELENCA_DOCUMENTI, "Documenti di un archivio",
        "Documenti di un archivio, a pagine, con id, nome del file, sottocategoria e dati di catalogo.",
        {"type": "object", "required": ["archivio"], "additionalProperties": False, "properties": {
            "archivio": {"type": "string", "minLength": 1, "maxLength": 100},
            "sottoarchivio": {"type": "string", "maxLength": 100},
            "pagina": {"type": "integer", "minimum": 1},
            "per_pagina": {"type": "integer", "minimum": 1, "maximum": 200},
        }},
    ),
    Definizione(
        TESTO_DOCUMENTO, "Testo di un documento",
        "Testo di un documento di un archivio (l'id viene da cerca_passaggi o elenca_documenti), a sezioni.",
        {"type": "object", "required": ["archivio", "documento_id"], "additionalProperties": False, "properties": {
            "archivio": {"type": "string", "minLength": 1, "maxLength": 100},
            "documento_id": {"type": "string", "minLength": 1, "maxLength": 1000},
            "da": {"type": "integer", "minimum": 0},
            "max_caratteri": {"type": "integer", "minimum": 1000, "maximum": 60000},
        }},
    ),
)  # fmt: skip


def definizione(nome: str) -> Definizione:
    for d in DEFINIZIONI:
        if d.nome == nome:
            return d
    raise KeyError(nome)


def passaggio(*, archivio: str, documento_id: str, documento: str, sezione: int, testo: str,
              punteggio: float | None = None, titoli: list[str] | None = None, sottoarchivio: str | None = None,
              metadati: dict[str, Any] | None = None, url: str | None = None) -> dict[str, Any]:  # fmt: skip
    """Un passaggio del contratto. `sezione` conta da 1 (come «parte N» nei prompt di AURA)."""
    return {
        "archivio": archivio, "sottoarchivio": sottoarchivio or None, "documento_id": documento_id,
        "documento": documento, "sezione": max(1, int(sezione)), "titoli": [t for t in (titoli or []) if t],
        "testo": testo, "punteggio": None if punteggio is None else round(float(punteggio), 4),
        "metadati": dict(metadati or {}), "url": url or None,
    }  # fmt: skip


def base(ente: str | None, **dati: Any) -> dict[str, Any]:
    return {"ente": ente or None, "contratto": VERSIONE, "data_ora": datetime.now().replace(microsecond=0).isoformat(),
            **dati}  # fmt: skip


def normalizza_passaggio(p: Any) -> dict[str, Any] | None:
    """Un passaggio ricevuto da un server (anche di terze parti) nella forma del contratto; None se
    manca l'essenziale (testo e documento). Tollera i nomi del RAG di francesco74 (content, file_name,
    parent_index da 0, headings, score)."""
    if not isinstance(p, dict):
        return None
    testo = str(p.get("testo") or p.get("content") or "").strip()
    documento = str(p.get("documento") or p.get("file_name") or "").strip()
    if not testo or not documento:
        return None
    if p.get("sezione") is not None:
        sezione = p.get("sezione")
    elif p.get("parent_index") is not None:
        sezione = int(p.get("parent_index") or 0) + 1
    else:
        sezione = 1
    try:
        sezione = int(sezione)
    except (TypeError, ValueError):
        sezione = 1
    titoli = p.get("titoli") if p.get("titoli") is not None else p.get("headings")
    if isinstance(titoli, dict):
        titoli = [str(v) for v in titoli.values() if v]
    elif not isinstance(titoli, list):
        titoli = []
    punteggio = p.get("punteggio", p.get("score"))
    try:
        punteggio = None if punteggio is None else float(punteggio)
    except (TypeError, ValueError):
        punteggio = None
    metadati = p.get("metadati") if p.get("metadati") is not None else p.get("metadata")
    return passaggio(
        archivio=str(p.get("archivio") or p.get("topic_id") or ""), documento=documento,
        documento_id=str(p.get("documento_id") or p.get("document_id") or p.get("doc_id") or documento),
        sezione=sezione, testo=testo, punteggio=punteggio, titoli=[str(t) for t in titoli],
        sottoarchivio=p.get("sottoarchivio") or p.get("sub_topic_id"),
        metadati=metadati if isinstance(metadati, dict) else None, url=p.get("url"),
    )  # fmt: skip
