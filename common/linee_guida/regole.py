"""Regole di una linea guida e risposte del modello: controlli, frase ritrovata nel documento, esito."""

from __future__ import annotations

import re
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from common import letture as L
from common.linee_guida.modelli import ASSENTE, DA_CONTROLLARE, NON_CONFORME

MAX_REGOLE = 40
PEZZO_REGOLE = 8_000  # caratteri del documento di partenza per ogni richiesta
REGOLE_PER_PEZZO = 6
CAMPI = ("tema", "posizione", "accettabile", "inaccettabile", "perche")
LUNGHEZZE = {"tema": 120, "posizione": 1000, "accettabile": 1000, "inaccettabile": 1000, "perche": 1000}


class RegolaProposta(BaseModel):
    tema: str
    posizione: str
    accettabile: str | None = None
    inaccettabile: str | None = None
    perche: str | None = None
    frase: str | None = None


class RegoleProposte(BaseModel):
    regole: list[RegolaProposta] = Field(description="Vuoto se il testo non contiene regole")


class Controllo(BaseModel):
    esito: Literal["conforme", "accettabile", "non_conforme", "assente"]
    frase: str | None = None
    motivo: str = ""
    testo_proposto: str | None = None


class RegoleNonValide(ValueError):
    pass


def _spazi(v: Any) -> str:
    return " ".join(str(v or "").split())


def controlla(regole: list[dict[str, Any]], prima: list[dict[str, Any]] = ()) -> list[dict[str, Any]]:
    """Le regole scritte da una persona, ripulite. Il riferimento al documento di partenza resta quello trovato da AURA."""
    if len(regole) > MAX_REGOLE:
        raise RegoleNonValide(f"Al massimo {MAX_REGOLE} regole")
    note = {r["id"]: r for r in prima}
    pulite, visti = [], set()
    for n, r in enumerate(regole, 1):
        x = {k: _spazi(r.get(k)) for k in CAMPI}
        if not x["tema"] or not x["posizione"]:
            raise RegoleNonValide(f"Regola {n}: servono il tema e ciò che si vuole")
        for k, massimo in LUNGHEZZE.items():
            if len(x[k]) > massimo:
                raise RegoleNonValide(f"Regola {n}: «{k}» è troppo lungo (massimo {massimo} caratteri)")
        ident = r.get("id") if r.get("id") in note and r.get("id") not in visti else uuid.uuid4().hex[:12]
        visti.add(ident)
        fonte = note.get(ident) or {}
        pulite.append({"id": ident, **x, "frase": fonte.get("frase"), "pagina": fonte.get("pagina"), "trovata": fonte.get("trovata", False)})
    return pulite


def da_proposte(proposte: list[RegolaProposta], testo: str, sezioni: list[dict] | None, gia: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Le regole del modello, senza doppioni, ognuna con la frase del documento ritrovata (o segnata da controllare)."""
    temi = {(r["tema"].lower(), r["posizione"].lower()) for r in gia}
    nuove = []
    for p in proposte[:REGOLE_PER_PEZZO]:
        x = {k: _spazi(getattr(p, k))[: LUNGHEZZE[k]] for k in CAMPI}
        chiave = (x["tema"].lower(), x["posizione"].lower())
        if not x["tema"] or not x["posizione"] or chiave in temi or len(gia) + len(nuove) >= MAX_REGOLE:
            continue
        temi.add(chiave)
        t = L.trova_frase(testo, sezioni, p.frase)
        nuove.append({"id": uuid.uuid4().hex[:12], **x, "frase": t.frase if t else (_spazi(p.frase)[:500] or None), "pagina": t.pagina if t else None,
                      "trovata": t is not None})  # fmt: skip
    return nuove


def esito(regola: dict[str, Any], r: Controllo, testo: str, sezioni: list[dict] | None, completo: bool) -> dict[str, Any]:
    """L'esito di una regola. Un giudizio senza una frase ritrovata nel documento diventa «da controllare»."""
    t = L.trova_frase(testo, sezioni, r.frase)
    x = {"regola": regola, "stato": "fatta", "esito": r.esito, "frase": t.frase if t else None, "pagina": t.pagina if t else None,
         "inizio": t.inizio if t else None, "fine": t.fine if t else None, "motivo": _spazi(r.motivo)[:500], "testo_proposto": None,
         "scartata": False, "nel_word": None}  # fmt: skip
    proposto = re.sub(r"[ \t]+", " ", (r.testo_proposto or "").strip())[:3000] or None
    if r.esito == ASSENTE:
        x |= {"frase": None, "pagina": None, "inizio": None, "fine": None, "testo_proposto": proposto}
        if not completo:
            x |= {"esito": DA_CONTROLLARE, "motivo": "Non trovato nei punti letti: il documento è lungo e il modello ne ha letto una parte"}
    elif t is None:
        x |= {"esito": DA_CONTROLLARE, "testo_proposto": proposto if r.esito == NON_CONFORME else None,
              "motivo": f"Proposto «{r.esito.replace('_', ' ')}», ma la frase indicata non è nel documento. {x['motivo']}"[:500]}  # fmt: skip
    elif r.esito == NON_CONFORME:
        x["testo_proposto"] = proposto if proposto != t.frase else None
    return x


def da_fare(regola: dict[str, Any]) -> dict[str, Any]:
    return {"regola": regola, "stato": "da_fare", "esito": None, "frase": None, "pagina": None, "inizio": None, "fine": None, "motivo": None,
            "testo_proposto": None, "scartata": False, "nel_word": None}  # fmt: skip
