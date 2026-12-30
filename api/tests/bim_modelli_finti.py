"""Per i test dell'API: modelli BIM già convertiti (righe e indice.json.gz nell'archivio), senza servizio né worker."""

from __future__ import annotations

import gzip
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from common.bim.modelli import BimModello, BimVersione

PIANI = [{"id": 1, "guid": "p1", "nome": "Piano terra", "quota": 0}, {"id": 2, "guid": "p2", "nome": "Piano primo", "quota": 4}]


def elemento(n: int, classe: str, nome: str | None, codice: str | None = None, piano: int = 1, **altro) -> dict[str, Any]:
    return {"id": n, "guid": f"{n:022d}", "classe": classe, "tipo": None, "tipo_predefinito": None, "nome": nome, "codice": codice, "piano": piano,
            "materiali": [], "classificazioni": [], "pset": {}, "quantita": {}, "box": [0, 0, 0, 1, 1, 1], **altro}  # fmt: skip


def modello(db, base: Path, ente_id: str, sede_id: int | None, titolo: str, versioni: list[list[dict[str, Any]] | None], disciplina="architettonico",
            ) -> tuple[str, list[str]]:  # fmt: skip
    """Un modello con le sue versioni (None: ancora in coda), nella cartella «bim» [base]. Restituisce gli id."""
    m = BimModello(id=str(uuid.uuid4()), ente_id=ente_id, sede_id=sede_id, titolo=titolo, disciplina=disciplina)
    db.add(m)
    ids = []
    for n, elementi in enumerate(versioni, 1):
        cartella = f"prova/{m.id}/v{n:02d}"
        v = BimVersione(id=str(uuid.uuid4()), ente_id=ente_id, modello_id=m.id, numero=n, nome_file=f"{titolo}.ifc", sha256="0" * 64, dimensione=1,
                        cartella=cartella, stato="pronto" if elementi is not None else "in_coda", schema_ifc="IFC4", statistiche={"elementi": len(elementi or [])},
                        convertito_il=datetime(2026, 12, n, 10) if elementi is not None else None)  # fmt: skip
        db.add(v)
        ids.append(v.id)
        if elementi is not None:
            (base / cartella).mkdir(parents=True)
            with gzip.open(base / cartella / "indice.json.gz", "wt") as f:
                json.dump({"schema": "IFC4", "progetto": {}, "unita": {}, "piani": PIANI, "elementi": elementi, "spaziale": {}}, f)
    return m.id, ids
