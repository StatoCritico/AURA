"""Confronto economico delle alternative del DOCFAP (31/12/2026): conti in Decimal, senza IA. Lo stesso modello, con le formule, è nel
foglio Excel di convenienza_excel.py: un test confronta i due risultati.

Modello, uguale per ogni tipo d'intervento:
- opzione zero: costo annuo attuale (energia, gestione, manutenzione, canoni);
- alternativa: lavori (IVA esclusa), costo annuo dopo l'intervento, ricavi annui (vendite, incentivi); si aggiungono spese tecniche,
  imprevisti e IVA, che per l'ente è un costo, e un rinnovo a metà vita. Costi e ricavi annui sono quelli davvero pagati o incassati;
- flusso dell'anno = costo attuale − costo nuovo + ricavi − rinnovo; anno 0 = −investimento;
- costo del ciclo di vita = investimento + valore attuale di (costi − ricavi + rinnovo);
- PPP: canone annuo IVA compresa, in parte indicizzato, al posto dell'investimento, del rinnovo e dei costi annui che il canone copre.
Prezzi costanti; nessun valore residuo; niente esternalità.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal

from common.contabilita.numeri import ZERO

CENTO = Decimal(100)


@dataclass(frozen=True)
class Parametri:
    """Percentuali in numeri: 4 = 4%."""

    tasso: Decimal
    anni: int
    iva_lavori: Decimal
    iva_servizi: Decimal
    tecniche: Decimal
    imprevisti: Decimal
    rinnovo: Decimal = ZERO  # % dei lavori
    anno_rinnovo: int = 0  # 0 = nessun rinnovo
    rischi: Decimal = ZERO  # % dei lavori, solo nel confronto con il PPP
    inflazione: Decimal = ZERO  # solo per la quota indicizzata del canone


@dataclass(frozen=True)
class Alternativa:
    codice: str
    nome: str
    lavori: Decimal
    costi: Decimal  # all'anno, dopo l'intervento
    ricavi: Decimal = ZERO  # all'anno
    mesi: Decimal | None = None


@dataclass
class Esito:
    alternativa: Alternativa
    investimento: Decimal
    rinnovo: Decimal
    ciclo_di_vita: Decimal
    annuo_equivalente: Decimal
    beneficio_annuo: Decimal | None = None  # senza il costo attuale il confronto con l'opzione zero non si fa
    van: Decimal | None = None
    tir: Decimal | None = None  # %
    ritorno: Decimal | None = None  # anni; None = non rientra nel periodo
    flussi: list[Decimal] = field(default_factory=list)


def van(flussi: Sequence[Decimal], tasso: Decimal) -> Decimal:
    q = 1 + tasso / CENTO
    return sum((f / q**t for t, f in enumerate(flussi)), ZERO)


def tir(flussi: Sequence[Decimal]) -> Decimal | None:
    """In percentuale, per bisezione fra −99% e 1.000%; None se i flussi non cambiano segno in modo utile."""
    basso, alto = Decimal(-99), Decimal(1000)
    if not flussi or van(flussi, basso) * van(flussi, alto) > 0:
        return None
    for _ in range(80):
        medio = (basso + alto) / 2
        if van(flussi, basso) * van(flussi, medio) <= 0:
            alto = medio
        else:
            basso = medio
    return (basso + alto) / 2


def ritorno(flussi: Sequence[Decimal]) -> Decimal | None:
    """Anni per recuperare la spesa (non attualizzati), con la frazione dell'ultimo anno; un rinnovo che riporta sotto zero sposta in avanti."""
    saldo, anno = ZERO, None
    for t, f in enumerate(flussi):
        prima, saldo = saldo, saldo + f
        if saldo < 0:
            anno = None
        elif prima < 0:
            anno = t - 1 + (-prima / f)
    return anno


def _rendita(p: Parametri) -> Decimal:
    """Valore attuale di 1 € all'anno per la durata."""
    return van([ZERO, *[Decimal(1)] * p.anni], p.tasso)


def investimento(lavori: Decimal, p: Parametri) -> Decimal:
    opere = lavori * (1 + p.imprevisti / CENTO) * (1 + p.iva_lavori / CENTO)
    return opere + lavori * p.tecniche / CENTO * (1 + p.iva_servizi / CENTO)


def ciclo_zero(attuale: Decimal, p: Parametri) -> Decimal:
    return attuale * _rendita(p)


def calcola(a: Alternativa, attuale: Decimal | None, p: Parametri) -> Esito:
    c0 = investimento(a.lavori, p)
    rinnovo = a.lavori * p.rinnovo / CENTO * (1 + p.iva_lavori / CENTO) if 0 < p.anno_rinnovo <= p.anni else ZERO
    uscite = [c0, *[a.costi - a.ricavi + (rinnovo if t == p.anno_rinnovo else ZERO) for t in range(1, p.anni + 1)]]
    vita = van(uscite, p.tasso)
    e = Esito(a, c0, rinnovo, vita, vita / _rendita(p))
    if attuale is not None:
        e.flussi = [-c0, *[attuale - u for u in uscite[1:]]]
        e.beneficio_annuo = attuale - a.costi + a.ricavi
        e.van, e.tir, e.ritorno = van(e.flussi, p.tasso), tir(e.flussi), ritorno(e.flussi)
    return e


def migliore(esiti: Sequence[Esito], attuale: Decimal | None, regola: str) -> tuple[str | None, str]:
    """(codice, motivo) della soluzione che i soli conti preferiscono; «0» = opzione zero. Non è la scelta, che spetta al RUP.
    regola «van»: l'opzione zero vince se nessun VAN è positivo; «costo» (intervento dovuto): minor costo del ciclo di vita."""
    if not esiti:
        return None, "Nessuna alternativa ha i dati economici."
    e = min(esiti, key=lambda x: x.ciclo_di_vita)
    if regola == "van" and attuale is None:
        return None, "Senza il costo annuo attuale non si può dire se un'alternativa conviene rispetto all'opzione zero."
    if regola == "van" and (e.van or ZERO) <= 0:
        return "0", "Nessuna alternativa ha un valore attuale netto positivo: nelle condizioni indicate l'intervento non conviene."
    if regola == "van":
        return e.alternativa.codice, "Ha il valore attuale netto più alto."
    return e.alternativa.codice, "Ha il costo più basso nel ciclo di vita."


def sensitivita(alternative: Sequence[Alternativa], attuale: Decimal | None, p: Parametri, tassi: Sequence[Decimal], scarto: Decimal) -> list[tuple[str, list[Decimal]]]:
    """[(ipotesi cambiata, valore per ogni alternativa)]: VAN se c'è il costo attuale, altrimenti costo del ciclo di vita."""

    def valori(alt: Sequence[Alternativa], q: Parametri) -> list[Decimal]:
        return [e.ciclo_di_vita if e.van is None else e.van for e in (calcola(a, attuale, q) for a in alt)]

    out = [("Caso di base", valori(alternative, p))]
    out += [(f"Tasso {t.normalize():f}%".replace(".", ","), valori(alternative, replace(p, tasso=t))) for t in tassi if t != p.tasso]
    for nome, campo in (("Lavori", "lavori"), ("Costi annui dopo l'intervento", "costi"), ("Ricavi annui", "ricavi")):
        if any(getattr(a, campo) for a in alternative):
            for segno, k in (("+", 1 + scarto / CENTO), ("−", 1 - scarto / CENTO)):
                out.append((f"{nome} {segno}{scarto.normalize():f}%", valori([replace(a, **{campo: getattr(a, campo) * k}) for a in alternative], p)))
    return out


@dataclass(frozen=True)
class EsitoPpp:
    van: Decimal  # per l'ente, rispetto all'opzione zero
    costo: Decimal  # valore attuale dei canoni e dei costi che restano, meno i ricavi
    appalto: Decimal  # costo del ciclo di vita dell'appalto con i rischi trattenuti
    canoni: Decimal  # somma dei canoni, non attualizzata
    pareggio: Decimal  # canone del primo anno che azzera il VAN


def ppp(a: Alternativa, attuale: Decimal, canone: Decimal, indicizzata: Decimal, residui: Decimal, p: Parametri) -> EsitoPpp:
    """Partenariato: [canone] del primo anno IVA compresa, [indicizzata] = % del canone che segue l'inflazione, [residui] = costi annui che
    restano all'ente. Confronto con l'appalto sullo stesso periodo (art. 175, comma 2, del D.Lgs. 36/2023)."""
    quota = indicizzata / CENTO
    fattori = [(1 - quota) + quota * (1 + p.inflazione / CENTO) ** (t - 1) for t in range(1, p.anni + 1)]
    va_fattori, rendita = van([ZERO, *fattori], p.tasso), _rendita(p)
    altri = (residui - a.ricavi) * rendita
    costo = canone * va_fattori + altri
    risparmio = attuale * rendita
    rischi = a.lavori * p.rischi / CENTO * (1 + p.iva_lavori / CENTO)
    return EsitoPpp(risparmio - costo, costo, calcola(a, attuale, p).ciclo_di_vita + rischi, canone * sum(fattori, ZERO), (risparmio - altri) / va_fattori)
