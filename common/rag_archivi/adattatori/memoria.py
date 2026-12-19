"""Adattatore in memoria: un piccolo archivio di documenti cercato per parole (prove e test).

Serve a provare il servizio mcp-rag e l'assistente senza un RAG vero (`RAG_MCP_ADATTATORE=memoria` con
`RAG_MCP_FILE_MEMORIA`, un JSON con i documenti) e nei test. Non è un RAG: niente vettori né riordino,
solo il conteggio delle parole della domanda presenti in ogni sezione.

Forma dei documenti: [{"archivio", "id", "nome", "sottoarchivio"?, "metadati"?, "sezioni": [testo, ...]}]
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from common.rag_archivi import contratto as C
from common.rag_archivi.adattatori import Adattatore, ErroreRag

NOME = "memoria"
_PAROLA = re.compile(r"\w{3,}", re.UNICODE)


def _parole(testo: str) -> set[str]:
    return {p.lower()[:6] for p in _PAROLA.findall(testo or "")}  # radice grezza: le prime 6 lettere


class Memoria(Adattatore):
    nome = NOME

    def __init__(self, documenti: list[dict[str, Any]] | None = None, file: str | None = None,
                 descrizioni: dict[str, str] | None = None, **_altro: Any):  # fmt: skip
        if documenti is None and file:
            documenti = json.loads(Path(file).read_text(encoding="utf-8"))
        self._documenti = list(documenti or [])
        self.descrizioni = dict(descrizioni or {})

    async def capacita(self) -> dict[str, bool | None]:
        return {"ricerca_archivi": True, "elenco_documenti": True, "testo_documento": True}

    async def archivi(self) -> list[dict[str, Any]]:
        codici: dict[str, set[str]] = {}
        for d in self._documenti:
            codici.setdefault(d["archivio"], set())
            if d.get("sottoarchivio"):
                codici[d["archivio"]].add(d["sottoarchivio"])
        return [{"codice": c, "descrizione": self.descrizioni.get(c, c),
                 "sottoarchivi": [{"codice": s, "descrizione": s} for s in sorted(sub)]}
                for c, sub in sorted(codici.items())]  # fmt: skip

    async def cerca(self, domanda: str, *, archivi: list[str], quanti: int, sottoarchivi: list[str] | None = None,
                    data_da: str | None = None, data_a: str | None = None) -> list[dict[str, Any]]:  # fmt: skip
        cercate = _parole(domanda)
        trovati = []
        for d in self._documenti:
            if d["archivio"] not in archivi or (sottoarchivi and d.get("sottoarchivio") not in sottoarchivi):
                continue
            data = str((d.get("metadati") or {}).get("data") or "")
            if (data_da and data and data < data_da) or (data_a and data and data > data_a):
                continue
            for i, testo in enumerate(d.get("sezioni") or [], 1):
                comuni = cercate & _parole(testo)
                if comuni:
                    trovati.append(C.passaggio(
                        archivio=d["archivio"], documento_id=d["id"], documento=d["nome"], sezione=i, testo=testo,
                        punteggio=len(comuni) / max(1, len(cercate)), sottoarchivio=d.get("sottoarchivio"),
                        metadati=d.get("metadati")))  # fmt: skip
        trovati.sort(key=lambda p: -(p["punteggio"] or 0))
        return trovati[:quanti]

    def _documento(self, archivio: str, documento_id: str) -> dict[str, Any]:
        for d in self._documenti:
            if d["archivio"] == archivio and d["id"] == documento_id:
                return d
        raise ErroreRag("Documento non trovato", 404)

    async def documenti(self, archivio: str, *, sottoarchivio: str | None = None, pagina: int = 1,
                        per_pagina: int = 50) -> dict[str, Any]:  # fmt: skip
        tutti = [d for d in self._documenti if d["archivio"] == archivio
                 and (not sottoarchivio or d.get("sottoarchivio") == sottoarchivio)]  # fmt: skip
        parte = tutti[(pagina - 1) * per_pagina: pagina * per_pagina]
        return {"totale": len(tutti), "pagina": pagina, "per_pagina": per_pagina,
                "documenti": [{"id": d["id"], "nome": d["nome"], "sottoarchivio": d.get("sottoarchivio"),
                               "metadati": d.get("metadati") or {}} for d in parte]}  # fmt: skip

    async def testo(self, archivio: str, documento_id: str) -> dict[str, Any]:
        d = self._documento(archivio, documento_id)
        return {"id": d["id"], "nome": d["nome"], "sottoarchivio": d.get("sottoarchivio"),
                "metadati": d.get("metadati") or {}, "testo": "\n\n".join(d.get("sezioni") or [])}  # fmt: skip
