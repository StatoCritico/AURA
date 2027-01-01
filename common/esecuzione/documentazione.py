"""Documenti di un materiale o di un'impresa del cantiere: che cosa manca, che cosa è scaduto. Modulo puro.

Una data di scadenza vale fino a tutto quel giorno. Un documento registrato senza file c'è, ma si segnala: AURA non l'ha visto."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import Any

PREAVVISO = 30  # giorni: quando una scadenza vicina si mette in evidenza (solo un avviso)

PRESENTE, MANCA, SCADUTO, IN_SCADENZA, SENZA_FILE = "presente", "manca", "scaduto", "in_scadenza", "senza_file"
STATI = {PRESENTE: "Presente", MANCA: "Manca", SCADUTO: "Scaduto", IN_SCADENZA: "In scadenza", SENZA_FILE: "Registrato senza file"}


def _campo(d: Any, nome: str) -> Any:
    return d.get(nome) if isinstance(d, Mapping) else getattr(d, nome, None)


def stato(d: Any, giorno: date, preavviso: int = PREAVVISO) -> str:
    scadenza = _campo(d, "scadenza")
    if scadenza is not None and scadenza < giorno:
        return SCADUTO
    if not _campo(d, "percorso"):
        return SENZA_FILE
    if scadenza is not None and scadenza <= giorno + timedelta(days=preavviso):
        return IN_SCADENZA
    return PRESENTE


def migliore(documenti: Iterable[Any], giorno: date) -> Any | None:
    """Il documento che vale fra più dello stesso tipo: uno non scaduto, poi la scadenza più lontana, poi il più recente."""

    def chiave(d: Any) -> tuple:
        scadenza, creato = _campo(d, "scadenza"), _campo(d, "created_at") or datetime.min
        return (scadenza is None or scadenza >= giorno, scadenza or date.max, _campo(d, "data") or creato.date(), creato)

    return max(documenti, key=chiave, default=None)


def controlla(richiesti: Iterable[str], documenti: Iterable[Any], nomi: Mapping[str, str], giorno: date, *, uno_per_tipo: bool = False,
              preavviso: int = PREAVVISO) -> list[dict[str, Any]]:  # fmt: skip
    """Una riga per ogni documento richiesto che manca e per ogni documento presente. [uno_per_tipo]: conta solo il migliore di ogni tipo
    (il DURC nuovo sostituisce il vecchio); altrimenti ogni documento ha la sua scadenza (due certificati di due prodotti)."""
    documenti, richiesti = list(documenti), list(dict.fromkeys(richiesti))
    per_tipo: dict[str, list[Any]] = {}
    for d in documenti:
        per_tipo.setdefault(_campo(d, "tipo"), []).append(d)
    righe = []
    for tipo in dict.fromkeys([*richiesti, *per_tipo]):
        suoi = per_tipo.get(tipo) or []
        if not suoi:
            righe.append({"tipo": tipo, "nome": nomi.get(tipo, tipo), "stato": MANCA, "scadenza": None, "documento_id": None, "richiesto": True})
            continue
        for d in [migliore(suoi, giorno)] if uno_per_tipo else suoi:
            righe.append({"tipo": tipo, "nome": nomi.get(tipo, tipo), "stato": stato(d, giorno, preavviso), "scadenza": _campo(d, "scadenza"),
                          "documento_id": _campo(d, "id"), "richiesto": tipo in richiesti})  # fmt: skip
    return righe
