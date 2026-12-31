"""Incentivi tecnici – conti (funzioni pure, in Decimal): fondo, riduzioni, quote per funzione, lordo della persona, limite individuale."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_DOWN, Decimal
from typing import Any

from common.contabilita.numeri import CENT, ZERO, cent, euro, somma
from common.incentivi import modelli as M
from common.incentivi import norme as N

CENTO = Decimal(100)


@dataclass
class Fondo:
    """I passaggi del conto, da mostrare. `motivo`: perché non si calcola."""

    base: Decimal | None = None
    aliquota: Decimal | None = None  # effettiva, sul totale
    fondo: Decimal | None = None
    personale: Decimal | None = None  # quota da ripartire, prima delle riduzioni
    riduzione: Decimal = ZERO  # %
    ripartibile: Decimal | None = None  # dopo le riduzioni
    innovazione: Decimal | None = None
    motivo: str = ""
    note: list[str] = field(default_factory=list)


def fondo_lordo(base: Decimal, aliquote: Iterable[Any], calcolo: str) -> Decimal | None:
    """Il fondo dalle fasce (oltre, fino, aliquota). None se nessuna fascia comprende l'importo."""
    fasce = sorted(aliquote, key=lambda a: a.oltre)
    if calcolo == M.INTERO:
        a = next((x for x in fasce if base > x.oltre and (x.fino is None or base <= x.fino)), None)
        return None if a is None else cent(base * a.aliquota / CENTO)
    totale, coperto = ZERO, ZERO
    for a in fasce:
        if base <= a.oltre:
            break
        parte = (base if a.fino is None else min(base, a.fino)) - a.oltre
        totale += parte * a.aliquota / CENTO
        coperto += parte
    return cent(totale) if coperto == base else None


def riduzione(righe: Iterable[Any], ritardo: Decimal | None, aumento: Decimal | None) -> Decimal:
    """La percentuale tolta alla parte del personale: ritardo e costi si sommano, al massimo 100."""
    righe, tolto = list(righe), ZERO
    for causa, valore in ((M.RITARDO, ritardo), (M.COSTI, aumento)):
        if valore:
            tolto += next((r.riduzione for r in righe if r.causa == causa and valore > r.oltre and (r.fino is None or valore <= r.fino)), ZERO)
    return min(tolto, CENTO)


def calcola(base: Decimal | None, regolamento: Any, aliquote: Iterable[Any], riduzioni: Iterable[Any], *, avvio: date, vincolato: bool = False,
            ritardo: Decimal | None = None, aumento: Decimal | None = None) -> Fondo:  # fmt: skip
    if not base or base <= 0:
        return Fondo(motivo="manca l'importo a base di gara")
    if regolamento.soglia_minima is not None and base < regolamento.soglia_minima:
        return Fondo(base=base, motivo=f"sotto la soglia di {euro(regolamento.soglia_minima)} € del regolamento")
    lordo = fondo_lordo(base, aliquote, regolamento.calcolo)
    if lordo is None:
        return Fondo(base=base, motivo="le aliquote del regolamento non coprono questo importo")
    f = Fondo(base=base)
    legge = N.limiti(avvio)
    if legge is not None and lordo > (tetto := cent(base * legge.massimo / CENTO)):
        f.note.append(f"Fondo riportato al {euro(legge.massimo)}% di legge")
        lordo = tetto
    f.fondo, f.aliquota = lordo, (lordo * CENTO / base).quantize(Decimal("0.001"))
    f.personale = cent(lordo * regolamento.quota_personale / CENTO)
    f.innovazione = ZERO if vincolato else lordo - f.personale if regolamento.quota_personale + regolamento.quota_innovazione == CENTO else cent(lordo * regolamento.quota_innovazione / CENTO)
    if vincolato:
        f.note.append("Fondi europei o vincolati: la parte per innovazione e formazione non si accantona")
    f.riduzione = riduzione(riduzioni, ritardo, aumento)
    f.ripartibile = f.personale - cent(f.personale * f.riduzione / CENTO)
    return f


def quota(ripartibile: Decimal, funzione: Decimal, parte: Decimal, svolta: Decimal = CENTO) -> Decimal:
    """La quota di una persona, per difetto: la somma non supera mai la parte da ripartire."""
    return (ripartibile * funzione * parte * svolta / 1_000_000).quantize(CENT, ROUND_DOWN)


def scomponi(costo: Decimal, oneri: Decimal, irap: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """(lordo della persona, contributi dell'ente, IRAP) dentro il [costo]: il fondo li comprende tutti."""
    lordo = (costo * CENTO / (CENTO + oneri + irap)).quantize(CENT, ROUND_DOWN)
    while lordo > 0 and lordo + cent(lordo * oneri / CENTO) + cent(lordo * irap / CENTO) > costo:
        lordo -= CENT
    return lordo, cent(lordo * oneri / CENTO), cent(lordo * irap / CENTO)


OK, VICINO, OLTRE, DA_VERIFICARE = "entro il limite", "vicino al limite", "oltre il limite", "da verificare dal personale"
SOGLIA_VICINO = Decimal(80)  # % del limite da cui avvisare


def limite(totale: Decimal, riga: Any | None, *, bim: bool, anno: int) -> tuple[str, Decimal | None]:
    """(esito, limite in euro se noto) per il [totale] lordo maturato nell'anno, compresi gli incentivi di altri enti."""
    legge = N.limiti(date(anno, 12, 31))
    if riga is not None and riga.importo is not None and legge is not None:
        tetto = cent(riga.importo * (legge.individuale_bim if bim else legge.individuale) / CENTO)
        tutto = totale + (riga.altri_incentivi or ZERO)
        return (OLTRE if tutto > tetto else VICINO if tutto * CENTO >= tetto * SOGLIA_VICINO else OK), tetto
    if riga is not None and riga.dichiara_verificato is not None:
        return (OK if riga.dichiara_verificato else OLTRE), None
    return DA_VERIFICARE, None


def somme(righe: Iterable[dict[str, Any]], *campi: str) -> dict[str, Decimal]:
    righe = list(righe)
    return {c: somma(r[c] for r in righe) for c in campi}
