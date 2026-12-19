"""Adattatori: il contratto degli strumenti (common/rag_archivi/contratto.py) tradotto nelle API di un RAG.

Un adattatore è una classe con i metodi di `Adattatore`. Per collegare un RAG nuovo che non parla MCP
basta scriverne uno (un file in questa cartella, registrato in `ADATTATORI`) e sceglierlo nel servizio
mcp-rag con `RAG_MCP_ADATTATORE`. Un RAG che parla già MCP con il contratto non ha bisogno di adattatore.

Errori: `NonSupportato` se il RAG non offre la capacità (lo strumento lo dice al modello, nessun
risultato inventato), `ErroreRag` se il RAG risponde con un errore o non risponde.
"""

from __future__ import annotations

from typing import Any


class ErroreRag(Exception):
    def __init__(self, messaggio: str, stato_http: int | None = None):
        super().__init__(messaggio)
        self.stato_http = stato_http


class NonSupportato(ErroreRag):
    """Il RAG collegato non offre questa capacità (per esempio la ricerca negli archivi)."""


class Adattatore:
    """Interfaccia comune. `archivi` limita gli archivi consultabili (vuoto = tutti quelli della chiave)."""

    nome = "base"

    async def capacita(self) -> dict[str, bool | None]:
        """{ricerca_archivi, elenco_documenti, testo_documento}: True, False o None (non si sa finché non si prova)."""
        raise NotImplementedError

    async def archivi(self) -> list[dict[str, Any]]:
        """[{codice, descrizione, sottoarchivi: [{codice, descrizione}]}]"""
        raise NotImplementedError

    async def cerca(self, domanda: str, *, archivi: list[str], quanti: int, sottoarchivi: list[str] | None = None,
                    data_da: str | None = None, data_a: str | None = None) -> list[dict[str, Any]]:  # fmt: skip
        """Passaggi nella forma di contratto.passaggio(), dal più pertinente."""
        raise NotImplementedError

    async def documenti(self, archivio: str, *, sottoarchivio: str | None = None, pagina: int = 1,
                        per_pagina: int = 50) -> dict[str, Any]:  # fmt: skip
        """{totale, pagina, per_pagina, documenti: [{id, nome, sottoarchivio, metadati}]}"""
        raise NotImplementedError

    async def testo(self, archivio: str, documento_id: str) -> dict[str, Any]:
        """{id, nome, sottoarchivio, metadati, testo}"""
        raise NotImplementedError

    async def chiudi(self) -> None:
        return None


def crea(nome: str, **configurazione: Any) -> Adattatore:
    """L'adattatore `nome` con la sua configurazione (url, chiave, http, timeout...)."""
    from common.rag_archivi.adattatori import francesco74, memoria

    adattatori = {francesco74.NOME: francesco74.Francesco74, memoria.NOME: memoria.Memoria}
    classe = adattatori.get((nome or "").strip().lower())
    if classe is None:
        raise ValueError(f"Adattatore RAG sconosciuto: «{nome}» (disponibili: {', '.join(sorted(adattatori))})")
    return classe(**configurazione)


NOMI = ("francesco74", "memoria")
