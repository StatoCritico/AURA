"""Riferimenti normativi stampati nei documenti della Contabilità, con la data da cui valgono (letti su Normattiva il
23/12/2026). Dal 1/1/2027 le norme fiscali passano ai testi unici: D.Lgs. 10/2026 (IVA) e D.Lgs. 33/2025 (riscossione)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

_2027 = date(2027, 1, 1)
# chiave: [(in vigore dal, riferimento)], dal più recente
NORME: dict[str, list[tuple[date, str]]] = {
    "certificato": [(date.min, "art. 125, comma 5, D.Lgs. 36/2023")],
    "saldo": [(date.min, "art. 125, comma 7, D.Lgs. 36/2023")],
    "ritenuta": [(date.min, "art. 11, comma 6, D.Lgs. 36/2023")],
    "anticipazione": [(date.min, "art. 125, comma 1, D.Lgs. 36/2023")],
    "subappalto": [(date.min, "art. 119, comma 11, D.Lgs. 36/2023")],
    "ribasso": [(date.min, "art. 41, comma 14, D.Lgs. 36/2023")],
    "documenti": [(date.min, "art. 12 dell'allegato II.14 al D.Lgs. 36/2023")],
    "scissione": [(_2027, "art. 65 D.Lgs. 10/2026 (già art. 17-ter D.P.R. 633/1972)"), (date.min, "art. 17-ter D.P.R. 633/1972")],
    "inversione": [(_2027, "art. 64 D.Lgs. 10/2026 (già art. 17, comma 6, D.P.R. 633/1972)"), (date.min, "art. 17, comma 6, D.P.R. 633/1972")],
    "verifica": [(_2027, "art. 144 D.Lgs. 33/2025 (già art. 48-bis D.P.R. 602/1973)"), (date.min, "art. 48-bis D.P.R. 602/1973")],
    "tracciabilita": [(date.min, "art. 3 L. 136/2010")],
}
SOGLIA_VERIFICA = Decimal("5000")
SOGLIA_SEMPLIFICATA = Decimal("40000")  # contabilità semplificata, art. 12, comma 11-bis, allegato II.14
FINE_SOSPENSIONE = date(2026, 12, 31)  # sospensione del recupero dell'anticipazione, art. 1-bis D.L. 107/2026
GIORNI_CERTIFICATO, GIORNI_PAGAMENTO, GIORNI_PAGAMENTO_MASSIMI = 7, 30, 60


def norma(chiave: str, giorno: date | None = None) -> str:
    giorno = giorno or date.today()
    return next(t for dal, t in NORME[chiave] if giorno >= dal)


def termini(riferimento: date | None, giorni_pagamento: int = GIORNI_PAGAMENTO) -> dict[str, date] | None:
    """Date entro cui emettere il certificato e pagare: dall'adozione del SAL o, per il saldo, dal collaudo o CRE."""
    if riferimento is None:
        return None
    return {"certificato": riferimento + timedelta(GIORNI_CERTIFICATO), "pagamento": riferimento + timedelta(giorni_pagamento)}
