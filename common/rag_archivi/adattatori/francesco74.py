"""Adattatore per il RAG di github.com/francesco74/rag (API per i sistemi esterni, /external/v1).

Rotte usate, con la chiave in `Authorization: Bearer` (la stessa di Amministrazione → Configurazione → Collegamento al RAG):

    GET  /external/v1/info                              versione e capacità (proposta: se manca, 404)
    GET  /external/v1/topics                            archivi della chiave, con le sottocategorie
    GET  /external/v1/topics/<topic>/documents          documenti, a pagine, con i metadati
    GET  /external/v1/topics/<topic>/documents/<id>     testo del documento
    POST /external/v1/topics/<topic>/search             passaggi pertinenti (proposta: se manca, 404/405)

La ricerca negli archivi (`/topics/<topic>/search`) e `/info` sono le API proposte al progetto RAG
(progettazione/rag_proposta_api.md): finché non ci sono, `cerca` solleva NonSupportato e l'assistente lo
dice nella risposta. Le altre rotte esistono dalla v4.1 del RAG.
"""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

import httpx

from common.rag_archivi import contratto as C
from common.rag_archivi.adattatori import Adattatore, ErroreRag, NonSupportato

NOME = "francesco74"
PREFISSO = "/external/v1"
PROPOSTA = "progettazione/rag_proposta_api.md"


class Francesco74(Adattatore):
    nome = NOME

    def __init__(self, url: str, chiave: str, http: httpx.AsyncClient | None = None, timeout: float = 30.0,
                 **_altro: Any):  # fmt: skip
        if not url or not chiave:
            raise ValueError("Per il RAG servono indirizzo e chiave (Amministrazione → Configurazione → Collegamento al RAG o RAG_MCP_URL)")
        self.url = url.rstrip("/")
        if self.url.endswith(PREFISSO):
            self.url = self.url[: -len(PREFISSO)]
        self.chiave = chiave
        self._proprio = http is None
        self.http = http or httpx.AsyncClient(timeout=timeout)
        self._info: dict[str, Any] | None = None
        self._ricerca: bool | None = None  # None: non ancora provata

    async def _richiesta(self, metodo: str, percorso: str, **opzioni: Any) -> dict[str, Any]:
        try:
            r = await self.http.request(metodo, self.url + PREFISSO + percorso,
                                        headers={"Authorization": f"Bearer {self.chiave}"}, **opzioni)  # fmt: skip
        except httpx.TimeoutException as e:
            raise ErroreRag("Il RAG non ha risposto in tempo") from e
        except httpx.HTTPError as e:
            raise ErroreRag(f"RAG non raggiungibile: {e.__class__.__name__}") from e
        if r.status_code >= 400:
            try:
                messaggio = r.json().get("error")
            except ValueError:
                messaggio = None
            if r.status_code == 401:
                messaggio = "Chiave del RAG non valida o scaduta"
            elif r.status_code == 403:
                messaggio = messaggio or "Archivio non abilitato per la chiave del RAG"
            raise ErroreRag(messaggio or f"Il RAG ha risposto con l'errore HTTP {r.status_code}", r.status_code)
        try:
            return r.json() if r.content else {}
        except ValueError as e:
            raise ErroreRag("Il RAG ha risposto con un contenuto non JSON") from e

    async def _informazioni(self) -> dict[str, Any]:
        if self._info is None:
            try:
                self._info = await self._richiesta("GET", "/info")
            except ErroreRag as e:
                if e.stato_http not in (404, 405):
                    raise
                self._info = {}  # RAG senza /info (v4.1): capacità da scoprire
        return self._info

    async def capacita(self) -> dict[str, bool | None]:
        cap = (await self._informazioni()).get("capabilities") or {}
        ricerca = cap.get("topic_search")
        return {
            "ricerca_archivi": bool(ricerca) if ricerca is not None else self._ricerca,
            "elenco_documenti": True,
            "testo_documento": True,
        }

    async def archivi(self) -> list[dict[str, Any]]:
        dati = await self._richiesta("GET", "/topics")
        return [{"codice": str(t.get("id")), "descrizione": t.get("description"),
                 "sottoarchivi": [{"codice": str(s.get("id")), "descrizione": s.get("description")}
                                  for s in t.get("sub_topics") or []]}
                for t in dati.get("topics") or [] if t.get("id")]  # fmt: skip

    async def _cerca_archivio(self, archivio: str, corpo: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            dati = await self._richiesta("POST", f"/topics/{quote(archivio, safe='')}/search", json=corpo)
        except ErroreRag as e:
            if e.stato_http in (404, 405):
                self._ricerca = False
                raise NonSupportato(
                    "Il RAG collegato non offre ancora la ricerca negli archivi (POST /external/v1/topics/<topic>/"
                    f"search, proposta in {PROPOSTA})", e.stato_http) from e  # fmt: skip
            raise
        self._ricerca = True
        trovati = []
        for p in dati.get("passages") or []:
            n = C.normalizza_passaggio({**p, "topic_id": archivio})
            if n is not None:
                trovati.append(n)
        return trovati

    async def cerca(self, domanda: str, *, archivi: list[str], quanti: int, sottoarchivi: list[str] | None = None,
                    data_da: str | None = None, data_a: str | None = None) -> list[dict[str, Any]]:  # fmt: skip
        if not archivi:
            return []
        corpo: dict[str, Any] = {"query": domanda, "top_k": max(1, min(C.MAX_PASSAGGI, quanti))}
        if sottoarchivi:
            corpo["sub_topic_ids"] = list(sottoarchivi)
        if data_da:
            corpo["date_from"] = data_da
        if data_a:
            corpo["date_to"] = data_a
        esiti = await asyncio.gather(*(self._cerca_archivio(a, corpo) for a in archivi), return_exceptions=True)
        trovati: list[dict[str, Any]] = []
        errori: list[BaseException] = []
        for e in esiti:
            if isinstance(e, BaseException):
                errori.append(e)
            else:
                trovati += e
        if errori and not trovati:
            raise next((e for e in errori if isinstance(e, NonSupportato)), errori[0])
        trovati.sort(key=lambda p: -(p.get("punteggio") or 0.0))
        return trovati[:quanti]

    async def documenti(self, archivio: str, *, sottoarchivio: str | None = None, pagina: int = 1,
                        per_pagina: int = 50) -> dict[str, Any]:  # fmt: skip
        parametri: dict[str, Any] = {"page": pagina, "page_size": per_pagina}
        if sottoarchivio:
            parametri["sub_topic_id"] = sottoarchivio
        dati = await self._richiesta("GET", f"/topics/{quote(archivio, safe='')}/documents", params=parametri)
        return {"totale": dati.get("total"), "pagina": dati.get("page", pagina), "per_pagina": dati.get("page_size", per_pagina),
                "documenti": [{"id": d.get("id"), "nome": d.get("file_name"), "sottoarchivio": d.get("sub_topic_id"),
                               "metadati": d.get("metadata") or {}} for d in dati.get("items") or []]}  # fmt: skip

    async def testo(self, archivio: str, documento_id: str) -> dict[str, Any]:
        d = await self._richiesta("GET", f"/topics/{quote(archivio, safe='')}/documents/{quote(documento_id, safe='')}")
        return {"id": d.get("id", documento_id), "nome": d.get("file_name"), "sottoarchivio": d.get("sub_topic_id"),
                "metadati": d.get("metadata") or {}, "testo": d.get("content") or ""}  # fmt: skip

    async def chiudi(self) -> None:
        if self._proprio:
            await self.http.aclose()
