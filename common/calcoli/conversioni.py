"""Conversioni con il coefficiente passato come parametro: nessun valore predefinito inventato.

- [converti_gas]: Smc ↔ kWh con il potere calorifico (PCS, kWh/Smc) indicato da chi chiede, di solito
  quello della bolletta o del distributore per il periodo e l'area di prelievo;
- [converti]: conversione generica valore × coefficiente, con le unità e la fonte del coefficiente
  scritte da chi chiede (es. tep da kWh con il fattore della circolare in uso).
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from common.calcoli import ErroreCalcolo, parametro, risultato

VERSIONE = "conversioni-1.0"


def _numero(nome: str, valore, positivo: bool = False) -> Decimal:
    try:
        d = Decimal(str(valore).replace(",", "."))
    except (InvalidOperation, ValueError) as e:
        raise ErroreCalcolo(f"{nome}: numero non valido") from e
    if not d.is_finite():
        raise ErroreCalcolo(f"{nome}: numero non valido")
    if positivo and d <= 0:
        raise ErroreCalcolo(f"{nome}: deve essere maggiore di zero")
    return d


def _testo(d: Decimal, cifre: int = 6) -> str:
    return f"{d.quantize(Decimal(1).scaleb(-cifre)).normalize():f}"


def converti_gas(pcs_kwh_per_smc, smc=None, kwh=None, fonte_coefficiente: str | None = None) -> dict:
    """Smc → kWh (smc indicato) o kWh → Smc (kwh indicato), con il PCS passato."""
    if (smc is None) == (kwh is None):
        raise ErroreCalcolo("Indicare smc oppure kwh (uno solo)")
    pcs = _numero("pcs_kwh_per_smc", pcs_kwh_per_smc, positivo=True)
    fonte = (fonte_coefficiente or "").strip() or "indicato da chi chiede il calcolo (fonte non dichiarata)"
    if smc is not None:
        s = _numero("smc", smc)
        valore, formula = s * pcs, "kWh = Smc × PCS (kWh/Smc)"
        dati = [parametro("smc", _testo(s), "indicato da chi chiede il calcolo")]
        unita = "kWh"
    else:
        k = _numero("kwh", kwh)
        valore, formula = k / pcs, "Smc = kWh ÷ PCS (kWh/Smc)"
        dati = [parametro("kwh", _testo(k), "indicato da chi chiede il calcolo")]
        unita = "Smc"
    return risultato(
        _testo(valore), formula,
        [*dati, parametro("pcs_kwh_per_smc", _testo(pcs), fonte)],
        VERSIONE, dettagli={"unita": unita},
        avvertenze=["Il potere calorifico cambia per periodo e area di prelievo: usare quello della bolletta o "
                    "del distributore per il periodo considerato."],
    )


def converti(valore, coefficiente, unita_da: str, unita_a: str, fonte_coefficiente: str | None = None) -> dict:
    """valore × coefficiente, con le unità e la fonte del coefficiente indicate."""
    v = _numero("valore", valore)
    c = _numero("coefficiente", coefficiente, positivo=True)
    if not (unita_da or "").strip() or not (unita_a or "").strip():
        raise ErroreCalcolo("Indicare le unità di partenza e di arrivo")
    fonte = (fonte_coefficiente or "").strip() or "indicato da chi chiede il calcolo (fonte non dichiarata)"
    return risultato(
        _testo(v * c), f"{unita_a} = {unita_da} × coefficiente ({unita_a}/{unita_da})",
        [parametro("valore", _testo(v), "indicato da chi chiede il calcolo"),
         parametro("coefficiente", _testo(c), fonte)],
        VERSIONE, dettagli={"unita": unita_a.strip()},
    )
