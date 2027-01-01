"""Copia di una bozza di computo (`contab_bozze.dati`): funzione pura, senza database.

La usano «Duplica» e il passaggio a un altro prezzario; anche chi prepara una bozza da un'altra passa di qui. Le misure restano
uguali, compresa l'`origine` di una riga (elemento IFC o poligono della pianta): i suoi identificativi indicano oggetti fuori dalla
bozza e non si toccano. Voci e righe che hanno un `id` proprio ne ricevono uno nuovo e i rimandi fra loro lo seguono.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from common.models import nuovo_id


def copia(dati: dict[str, Any]) -> dict[str, Any]:
    out = deepcopy(dati or {})
    out["voci"] = out.get("voci") or []
    righe = [x for v in out["voci"] for x in (v, *(v.get("misure") or []))]
    nuovi = {x["id"]: nuovo_id() for x in righe if isinstance(x.get("id"), str) and x["id"]}
    if nuovi:
        for x in righe:
            for k, valore in x.items():
                if k != "origine" and isinstance(valore, str) and valore in nuovi:
                    x[k] = nuovi[valore]
    return out
