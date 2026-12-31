"""Subappalti – lettere: i modelli del pacchetto pacchetto/aura_subappalti e i dati con cui nascono già compilati. Il documento è un normale atto del
contratto: si completa e si corregge nell'editor di Atti. Nessun invio."""

from __future__ import annotations

from datetime import date
from typing import Any

from common.subappalti import analisi as A
from common.subappalti import norme as N

DOCUMENTI = {
    "SUBAPPALTI_INTEGRAZIONE": "Richiesta di integrazione",
    "SUBAPPALTI_AUTORIZZAZIONE": "Autorizzazione al subappalto",
    "SUBAPPALTI_DINIEGO": "Diniego motivato",
}


def _importo(v: Any) -> str | None:
    return None if v is None else f"{v:.2f}"


def compila(definizione: dict[str, Any], d: A.Dati, s: Any) -> dict[str, Any]:
    """Valori iniziali, solo per i campi che il modello ha. I dati del contratto li aggiunge la creazione dell'atto."""
    mancano, scaduti = A.mancanti(d, s, (N.AUTORIZZAZIONE,))
    v = {
        "data_documento": d.oggi, "subappaltatore": s.impresa, "subappaltatore_cf": s.impresa_cf, "importo_subappalto": _importo(s.importo),
        "lavorazioni": ", ".join(x for x in (s.lavorazioni, f"categoria {s.categoria}" if s.categoria else "") if x), "data_istanza": s.data_istanza,
        "protocollo_istanza": s.protocollo, "documenti_mancanti": [{"nome": x} for x in mancano + scaduti], "ccnl_subappaltatore": s.ccnl,
        "oneri_sicurezza_subappalto": _importo(s.sicurezza),
        "pagamento": "la stazione appaltante, direttamente" if s.pagamento_diretto or s.pagamento_diretto is None and s.dimensione == N.MICRO
                     else "l'appaltatore" if s.pagamento_diretto is False else None,
    }  # fmt: skip
    campi = definizione.get("campi") or {}
    return {k: x.isoformat() if isinstance(x, date) else x for k, x in v.items() if k in campi and x not in (None, "", [])}
