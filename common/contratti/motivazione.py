"""Bozza della motivazione dell'affidamento dal preventivo, con il modello linguistico (23/12/2026).

Nel modulo del RUP (Contratti → Nuovi affidamenti) «Proponi la motivazione dal preventivo» manda al modello i dati
già scritti, gli appunti del RUP e il testo dei preventivi, e mostra una bozza che il RUP corregge e accetta: AURA
non scrive mai da sola nel campo e non salva la bozza.

Il preventivo dice che cosa si compra, di rado perché serve: ciò che non risulta resta nel testo come
«[DA COMPLETARE: …]» e il modulo non si invia finché c'è (common/contratti/proposte.py, errori_invio).

La richiesta passa dal client di AURA (common/llm.py): instradamento della riservatezza, pseudonimi verso il
modello esterno, difesa dalle istruzioni ostili e Registro IA (funzione «affidamenti»).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

SEGNAPOSTO = re.compile(r"\[\s*DA COMPLETARE\b[^\]]*\]?", re.IGNORECASE)
MAX_APPUNTI = 3000
MAX_DA_COMPLETARE = 6

SCHEMA = {
    "type": "object",
    "properties": {
        "motivazione": {"type": "string", "description": "La bozza della motivazione"},
        "da_completare": {"type": "array", "items": {"type": "string"},
                          "description": "Le informazioni che mancano e che solo il RUP conosce"},
    },
    "required": ["motivazione", "da_completare"],
}  # fmt: skip


def da_completare(testo: str | None) -> bool:
    """True se nel testo resta un «[DA COMPLETARE: …]»."""
    return bool(SEGNAPOSTO.search(testo or ""))


def dati_modulo(d: Mapping[str, Any]) -> str:
    """I dati del modulo utili alla motivazione, senza persone né importi."""
    from common.contratti import proposte as P

    natura = d.get("natura")
    righe = [("Oggetto", d.get("oggetto_rup") or d.get("oggetto_esteso")),
             ("Natura della prestazione", P.NATURE.get(natura) if natura else None)]  # fmt: skip
    if natura == P.LAVORI:
        righe.append(("Tipo di intervento", P.TIPI_INTERVENTO.get(d.get("tipo_intervento") or "")))
    if d.get("piu_preventivi") is True:
        numero = d.get("numero_preventivi")
        righe.append(("Preventivi richiesti", f"più di uno ({numero})" if numero else "più di uno"))
    elif d.get("piu_preventivi") is False:
        righe.append(("Preventivi richiesti", "uno solo"))
    return "\n".join(f"{k}: {str(v).strip()}" for k, v in righe if v and str(v).strip()) or "(nessuno)"


def _accorcia(testo: str, massimo: int) -> str:
    """Il testo entro [massimo] caratteri, tagliato alla fine di una frase (o di una parola)."""
    if len(testo) <= massimo:
        return testo
    taglio = testo[:massimo]
    fine = max(taglio.rfind(". "), taglio.rfind(".] "), taglio.rfind("; "))
    if taglio.endswith("."):
        fine = massimo - 1
    return taglio[: fine + 1].strip() if fine > massimo // 2 else taglio[: massimo - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def pulisci(risposta: Mapping[str, Any], massimo: int) -> dict[str, Any]:
    """{testo, da_completare} dalla risposta del modello: spazi normalizzati, lunghezza entro il limite del
    campo, elenco di ciò che manca senza ripetizioni. ValueError se la bozza è vuota."""
    testo = " ".join(str(risposta.get("motivazione") or "").split())
    if not testo:
        raise ValueError("Il modello non ha scritto la motivazione")
    elenco = risposta.get("da_completare")
    voci: list[str] = []
    for x in elenco if isinstance(elenco, list) else []:
        x = " ".join(str(x or "").split())[:200]
        if x and x.casefold() not in {v.casefold() for v in voci}:
            voci.append(x)
    return {"testo": _accorcia(testo, massimo), "da_completare": voci[:MAX_DA_COMPLETARE]}


async def proponi(llm: Any, dati: Mapping[str, Any], preventivo: str, appunti: str | None = None) -> dict[str, Any]:
    """La bozza della motivazione: {testo, da_completare}. [dati] del modulo, [preventivo] il testo dei
    preventivi allegati, [appunti] quello che il RUP ha già scritto nella casella."""
    from common.contratti import proposte as P
    from common.llm import testo_prompt
    from common.registro_ia import contesto_ia

    sistema = testo_prompt("motivazione_sistema", massimo=str(P.MAX_MOTIVAZIONE - 100))
    messaggio = testo_prompt("motivazione_utente", dati=dati_modulo(dati),
                             appunti=(appunti or "").strip()[:MAX_APPUNTI] or "(nessuno)",
                             preventivo=P.testo_per_importi(preventivo))  # fmt: skip
    with contesto_ia(funzione="affidamenti"):
        risposta = await llm.dati_json(sistema, messaggio, SCHEMA, interattiva=True)
    return pulisci(risposta, P.MAX_MOTIVAZIONE)
