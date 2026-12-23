"""Affitti – regole prima di salvare una riga dalla griglia (come common/energia/registro.py)."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select

from common.affitti.modelli import TABELLE, IndiceFoi, TassoLegale
from common.energia.registro import RegolaViolata

_LOCAZIONI = ("affitti_attive", "affitti_passive")
_PAGAMENTI = ("affitti_incassi", "affitti_pagamenti", "affitti_spese")
_UNICHE = {"affitti_indici": (IndiceFoi, ("anno", "mese")), "affitti_tassi": (TassoLegale, ("anno",))}


def tabelle() -> dict[str, Any]:
    return TABELLE


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    def v(campo: str):
        return valori[campo] if campo in valori else getattr(attuale, campo, None)

    if tabella in _LOCAZIONI:
        if v("data_scadenza") and v("data_decorrenza") and v("data_scadenza") < v("data_decorrenza"):
            raise RegolaViolata("La scadenza viene prima della decorrenza")
        if attuale is None and valori.get("canone_iniziale") is None:
            valori["canone_iniziale"] = valori.get("canone_annuo")
    elif tabella in _PAGAMENTI:
        if v("data_pagamento") and v("pagato") is None:
            valori["pagato"] = v("importo")
        if v("pagato") and not v("data_pagamento"):
            raise RegolaViolata("Scrivi anche la data del pagamento")
        if v("data_pagamento") and v("data_pagamento") > date.today():
            raise RegolaViolata("La data del pagamento è nel futuro")
        if tabella == "affitti_spese" and v("quota_conduttore") and not v("locazione_id"):
            raise RegolaViolata("Con una quota del conduttore scegli anche la locazione attiva")
    elif tabella == "affitti_aste":
        for prima, dopo, testo in (("pubblicazione", "termine_offerte", "Il termine per le offerte viene prima della pubblicazione"),
                                   ("termine_offerte", "seduta", "La seduta viene prima del termine per le offerte")):  # fmt: skip
            if v(prima) and v(dopo) and v(dopo) < v(prima):
                raise RegolaViolata(testo)
    elif tabella in _UNICHE:
        modello, chiave = _UNICHE[tabella]
        q = select(modello.id).where(modello.valido_al.is_(None), *(getattr(modello, c) == v(c) for c in chiave))
        if attuale is not None:
            q = q.where(modello.id != attuale.id)
        if (await sessione.scalars(q.limit(1))).first() is not None:
            raise RegolaViolata("Questo periodo c'è già: correggi la riga esistente")
    return valori


async def dopo(sessione, tabella: str, oggetto) -> None:
    """Nessun aggiornamento collegato."""
