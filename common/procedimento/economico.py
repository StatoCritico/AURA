"""Riepilogo economico di un contratto (importi al netto dell'IVA). Modulo puro.

Regole:
- importo aggiornato = contratto + varianti + modifiche + opzioni attivate + revisione prezzi;
- contabilizzato = importo progressivo più alto fra gli stati di avanzamento (atti di AURA e voci scritte a mano), mai la somma;
- pagato = somma dei pagamenti e dell'anticipazione. Lo stesso pagamento scritto a mano e presente come atto di AURA (stesso numero
  o stesso importo e data) si conta una volta;
- una quantità che manca resta vuota, non zero.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from common.contratti.contabilita_odl import CAMPO_PAGAMENTO, CAMPO_PROGRESSIVO, importo

CENT = Decimal("0.01")
AGGIUNTE = ("variante", "modifica", "opzione", "revisione_prezzi")


def _d(v: Any) -> Decimal | None:
    return None if v is None else Decimal(str(v))


def _f(v: Decimal | None) -> float | None:
    return None if v is None else float(v.quantize(CENT, ROUND_HALF_UP))


def _perc(parte: Decimal | None, tutto: Decimal | None) -> float | None:
    return None if parte is None or not tutto else float((parte / tutto * 100).quantize(CENT, ROUND_HALF_UP))


def _numero(v: Any) -> str:
    return str(v or "").strip().lower().lstrip("0")


def voci_da_atti(atti: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """SAL e pagamenti scritti negli atti di AURA: [{id, oggetto, valori}] (valori = risposte e campi insieme)."""
    voci = []
    for a in atti:
        v = a["valori"]
        if (x := importo(v.get(CAMPO_PROGRESSIVO))) is not None:
            voci.append({"tipo": "sal", "numero": v.get("numero_sal"), "data": v.get("data_sal"), "importo": x, "descrizione": a["oggetto"], "bozza_id": a["id"]})
        if (x := importo(v.get(CAMPO_PAGAMENTO))) is not None:
            voci.append({"tipo": "pagamento", "numero": v.get("numero_certificato"), "data": v.get("data_certificato"), "importo": x, "descrizione": a["oggetto"], "bozza_id": a["id"]})
    return voci


def senza_doppioni(manuali: list[dict[str, Any]], da_atti: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Le voci a mano segnate `doppia` se dicono la stessa cosa di un atto di AURA."""
    for m in manuali:
        m["doppia"] = m["tipo"] in ("sal", "pagamento") and any(
            m["tipo"] == a["tipo"] and _d(m["importo"]) == a["importo"]
            and ((_numero(m["numero"]) and _numero(m["numero"]) == _numero(a["numero"])) or (m["data"] and str(m["data"]) == str(a["data"])))
            for a in da_atti)  # fmt: skip
    return manuali


def riepilogo(c: Mapping[str, Any], voci: list[dict[str, Any]], *, ordinato: Decimal | None = None, incarichi: list[Decimal | None] = (),
              importo_finale: Decimal | None = None) -> dict[str, Any]:  # fmt: skip
    """[c]: importi del contratto; [voci]: manuali e da atti (le doppie si saltano); [incarichi]: compensi degli incarichi collegati."""
    buone = [v for v in voci if not v.get("doppia")]

    def somma(*tipi: str) -> Decimal | None:
        x = [_d(v["importo"]) for v in buone if v["tipo"] in tipi]
        return sum(x, Decimal(0)) if x else None

    base, contratto = _d(c.get("importo_base")), _d(c.get("importo"))
    aggiunte = somma(*AGGIUNTE)
    aggiornato = contratto + (aggiunte or 0) if contratto is not None else None
    sal = [_d(v["importo"]) for v in buone if v["tipo"] == "sal"]
    contabilizzato = max(sal) if sal else None
    pagato = somma("pagamento", "anticipazione")
    riferimento = importo_finale if importo_finale is not None else aggiornato
    iva = _d(c.get("iva_percentuale"))
    noti = [x for x in incarichi if x is not None]
    totale_incarichi = sum(noti, Decimal(0)) if noti else None
    varianti = somma("variante", "modifica")
    avvisi = []
    if contratto and varianti and abs(varianti) > contratto / 5:
        avvisi.append("Varianti e modifiche superano il quinto dell'importo del contratto (D.Lgs. 36/2023, art. 120 c. 9).")
    if aggiornato is not None and contabilizzato is not None and contabilizzato > aggiornato:
        avvisi.append("Il contabilizzato supera l'importo aggiornato del contratto: manca forse una variante.")
    if riferimento is not None and pagato is not None and pagato > riferimento:
        avvisi.append("Il pagato supera l'importo del contratto: controllare le voci.")
    if incarichi and len(noti) < len(incarichi):
        avvisi.append(f"{len(incarichi) - len(noti)} incarichi collegati sono senza importo: il costo complessivo è parziale.")
    return {
        "importo_base": _f(base), "importo_contratto": _f(contratto), "ribasso": _perc(base - contratto, base) if base and contratto is not None else None,
        "oneri_sicurezza": _f(_d(c.get("importo_sicurezza"))), "manodopera": _f(_d(c.get("importo_manodopera"))),
        "opzioni_previste": _f(_d(c.get("importo_opzioni"))), "opzioni_attivate": _f(somma("opzione")),
        "varianti": _f(varianti), "varianti_percentuale": _perc(varianti, contratto), "revisione_prezzi": _f(somma("revisione_prezzi")),
        "importo_aggiornato": _f(aggiornato), "importo_finale": _f(importo_finale), "ordinato": _f(ordinato),
        "contabilizzato": _f(contabilizzato), "contabilizzato_percentuale": _perc(contabilizzato, aggiornato),
        "pagato": _f(pagato), "da_pagare": _f(riferimento - (pagato or 0)) if riferimento is not None else None,
        "penali": _f(somma("penale")), "altre_spese": _f(somma("altro")), "incentivi": _f(_d(c.get("importo_incentivi"))),
        "iva_percentuale": _f(iva), "importo_con_iva": _f(riferimento * (1 + iva / 100)) if riferimento is not None and iva is not None else None,
        "incarichi": _f(totale_incarichi), "numero_incarichi": len(incarichi),
        "costo_complessivo": _f(riferimento + (totale_incarichi or 0) + (somma("altro") or 0)) if riferimento is not None else None, "avvisi": avvisi,
    }  # fmt: skip
