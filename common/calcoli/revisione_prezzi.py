"""Revisione prezzi dei contratti pubblici (art. 60 del D.Lgs. 36/2023), calcolo di supporto.

variazione = (indice_corrente − indice_base) / indice_base
se |variazione| > soglia:  importo riconosciuto = segno(variazione) × quota × (|variazione| − soglia) × importo
altrimenti:                 importo riconosciuto = 0

Valori predefiniti di soglia e quota ([PREDEFINITI]): art. 60, comma 2, del D.Lgs. 31 marzo 2023,
n. 36 come modificato dal D.Lgs. 31 dicembre 2024, n. 209 (correttivo): lavori 3% e 90%; servizi e
forniture 5% e 80%. Si possono cambiare con i parametri `soglia` e `quota` (es. per un contratto
nato con regole diverse). L'indice da usare e le modalità di calcolo sono nell'Allegato II.2-bis del
codice e li sceglie il RUP: qui si fa solo l'aritmetica con gli indici passati.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal

from common.calcoli import ErroreCalcolo, parametro, risultato

VERSIONE = "revisione-prezzi-1.0 (art. 60 D.Lgs. 36/2023, testo dopo il D.Lgs. 209/2024)"
FONTE = ("Art. 60, comma 2, D.Lgs. 31 marzo 2023, n. 36, come modificato dal D.Lgs. 31 dicembre 2024, n. 209; "
         "indici e modalità: Allegato II.2-bis")
# tipo → (soglia, quota), in frazioni
PREDEFINITI: dict[str, tuple[Decimal, Decimal]] = {
    "lavori": (Decimal("0.03"), Decimal("0.90")),
    "servizi_forniture": (Decimal("0.05"), Decimal("0.80")),
}
CENTESIMO = Decimal("0.01")


def _decimale(nome: str, valore) -> Decimal:
    try:
        d = Decimal(str(valore).replace(",", ".")) if not isinstance(valore, Decimal) else valore
    except (InvalidOperation, ValueError) as e:
        raise ErroreCalcolo(f"{nome}: numero non valido") from e
    if not d.is_finite():
        raise ErroreCalcolo(f"{nome}: numero non valido")
    return d


def _frazione(nome: str, valore) -> Decimal:
    """Percentuale come frazione: 0.03, oppure 3 (= 3%); fra 0 e 1."""
    d = _decimale(nome, valore)
    if d > 1:
        d = d / 100
    if not Decimal(0) <= d <= Decimal(1):
        raise ErroreCalcolo(f"{nome}: va da 0 a 1 (o da 0 a 100 in percentuale)")
    return d


def _percento(d: Decimal) -> str:
    return f"{(d * 100).quantize(Decimal('0.0001')).normalize():f}%"


def revisione_prezzi(
    importo,
    indice_base,
    indice_corrente,
    tipo: Literal["lavori", "servizi_forniture"] = "lavori",
    soglia=None,
    quota=None,
) -> dict:
    if tipo not in PREDEFINITI:
        raise ErroreCalcolo("Il tipo è «lavori» o «servizi_forniture»")
    importo_d = _decimale("importo", importo)
    base = _decimale("indice_base", indice_base)
    corrente = _decimale("indice_corrente", indice_corrente)
    if importo_d < 0:
        raise ErroreCalcolo("importo: non può essere negativo")
    if base <= 0:
        raise ErroreCalcolo("indice_base: deve essere maggiore di zero")
    if corrente < 0:
        raise ErroreCalcolo("indice_corrente: non può essere negativo")
    soglia_pred, quota_pred = PREDEFINITI[tipo]
    soglia_d = _frazione("soglia", soglia) if soglia is not None else soglia_pred
    quota_d = _frazione("quota", quota) if quota is not None else quota_pred

    variazione = (corrente - base) / base
    eccedenza = abs(variazione) - soglia_d
    if eccedenza > 0:
        segno = 1 if variazione > 0 else -1
        riconosciuto = (segno * quota_d * eccedenza * importo_d).quantize(CENTESIMO, ROUND_HALF_UP)
    else:
        riconosciuto = Decimal("0.00")
    parametri = [
        parametro("importo", f"{importo_d:f}", "indicato da chi chiede il calcolo (importo su cui si applica)"),
        parametro("indice_base", f"{base:f}", "indicato dal RUP (Allegato II.2-bis)"),
        parametro("indice_corrente", f"{corrente:f}", "indicato dal RUP (Allegato II.2-bis)"),
        parametro("tipo", tipo, "indicato da chi chiede il calcolo"),
        parametro("soglia", _percento(soglia_d), "parametro indicato" if soglia is not None else FONTE),
        parametro("quota", _percento(quota_d), "parametro indicato" if quota is not None else FONTE),
    ]
    supera = eccedenza > 0
    return risultato(
        f"{riconosciuto:f}",
        "variazione = (indice_corrente − indice_base) / indice_base; se |variazione| > soglia: "
        "importo riconosciuto = segno(variazione) × quota × (|variazione| − soglia) × importo, altrimenti 0 "
        "(arrotondato al centesimo)",
        parametri, VERSIONE,
        dettagli={
            "variazione_percentuale": _percento(variazione),
            "supera_la_soglia": supera,
            "eccedenza_percentuale": _percento(eccedenza) if supera else "0%",
            "importo_riconosciuto": f"{riconosciuto:f}",
            "in_aumento": variazione > 0,
        },
        avvertenze=["L'indice da usare e le modalità (periodo, importo di riferimento, compensazioni) sono "
                    "nell'Allegato II.2-bis del D.Lgs. 36/2023 e nel contratto: li sceglie il RUP."],
    )
