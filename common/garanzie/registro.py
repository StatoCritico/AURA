"""Garanzie e polizze – regole prima di salvare una riga dalla griglia (come common/affitti/registro.py)."""

from __future__ import annotations

from datetime import date
from typing import Any

from common.energia.registro import RegolaViolata
from common.garanzie import modelli as M


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    def v(campo: str):
        return valori[campo] if campo in valori else getattr(attuale, campo, None)

    if v("scadenza") and v("decorrenza") and v("scadenza") < v("decorrenza"):
        raise RegolaViolata("La scadenza viene prima della decorrenza")
    if v("svincolato") and v("importo_prestato") is not None and v("svincolato") > v("importo_prestato"):
        raise RegolaViolata("Lo svincolato supera l'importo prestato")
    if v("svincolato_il") and v("svincolato_il") > date.today():
        raise RegolaViolata("La data dello svincolo è nel futuro")
    if v("stato") == M.NON_RICHIESTA and not (v("note") or "").strip():
        raise RegolaViolata("Garanzia non richiesta: scrivi la motivazione nelle note")
    if v("controllo") in (M.CONFERMATA, M.NON_CONFERMATA) and not v("controllo_data"):
        raise RegolaViolata("Scrivi anche la data del controllo presso il garante")
    return valori


async def dopo(sessione, tabella: str, oggetto) -> None:
    """Nessun aggiornamento collegato."""
