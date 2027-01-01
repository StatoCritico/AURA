"""Importi del cronoprogramma nel tempo (31/12/2026): curva prevista, confronto con i SAL registrati, piano dei pagamenti.

L'importo di un'attività matura in parti uguali su ogni giorno della sua durata; quello di un'attività cardine tutto nel suo giorno. Le attività senza
durata o senza importo restano fuori e si dicono. Importi IVA esclusa, come nei SAL."""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from common.contabilita.norme import GIORNI_PAGAMENTO
from common.contabilita.numeri import ZERO, cent, somma
from common.esecuzione.cronoprogramma import Attivita

GIORNI_ANTICIPAZIONE = 15  # dalla consegna dei lavori: art. 125, comma 1, D.Lgs. 36/2023
ANTICIPAZIONE = Decimal(20)  # per cento, stesso comma; aumentabile fino al 30
RIFERIMENTO = "art. 125, commi 1 e 2, D.Lgs. 36/2023"


def con_importo(elenco: Iterable[Attivita]) -> list[Attivita]:
    return [a for a in elenco if not a.gruppo and a.importo and a.inizio and a.fine]


def esclusi(elenco: Iterable[Attivita]) -> Decimal:
    """Importi delle attività senza durata: non hanno un posto nella curva."""
    return somma(a.importo for a in elenco if not a.gruppo and a.importo and not (a.inizio and a.fine))


def maturato(attivita: list[Attivita], giorno: date) -> Decimal:
    """Importo previsto dall'inizio a tutto il [giorno], non arrotondato."""
    totale = ZERO
    for a in attivita:
        if giorno >= a.fine:
            totale += a.importo
        elif giorno >= a.inizio:
            totale += a.importo * ((giorno - a.inizio).days + 1) / ((a.fine - a.inizio).days + 1)
    return totale


def fine_mese(d: date) -> date:
    return date(d.year, d.month, monthrange(d.year, d.month)[1])


def _dopo(d: date) -> date:
    return fine_mese(d) + timedelta(1)


def curva(elenco: Iterable[Attivita]) -> list[dict[str, Any]]:
    """Punti della curva cumulata: ogni settimana fino a 4 mesi di lavori, poi a fine mese; sempre l'inizio (zero) e la fine."""
    att = con_importo(elenco)
    if not att:
        return []
    dal, al = min(a.inizio for a in att), max(a.fine for a in att)
    date_: list[date] = []
    d = dal + timedelta(6) if (al - dal).days <= 124 else fine_mese(dal)
    while d < al:
        date_.append(d)
        d = d + timedelta(7) if (al - dal).days <= 124 else fine_mese(_dopo(d))
    return [{"data": dal - timedelta(1), "importo": ZERO}, *({"data": x, "importo": cent(maturato(att, x))} for x in [*date_, al])]


def serie_sal(righe: Iterable[tuple[str | None, date | None, int, Decimal | None]]) -> tuple[list[dict[str, Any]], int]:
    """(punti dei SAL, SAL senza data o importo). [righe]: (ordine di lavoro, data, numero, progressivo). Con più ordini di lavoro a contabilità propria si
    sommano gli ultimi progressivi di ognuno."""
    buoni, fuori = [], 0
    for r in righe:
        if r[1] is None or r[3] is None:
            fuori += 1
        else:
            buoni.append(r)
    ultimi: dict[str | None, Decimal] = {}
    punti: dict[date, dict[str, Any]] = {}
    for ordine, giorno, numero, totale in sorted(buoni, key=lambda r: (r[1], r[2])):
        ultimi[ordine] = totale
        punti[giorno] = {"data": giorno, "numero": numero, "importo": somma(ultimi.values())}
    return list(punti.values()), fuori


@dataclass
class Scostamento:
    data: date
    previsto: Decimal
    eseguito: Decimal
    euro: Decimal  # eseguito meno previsto: negativo = in ritardo
    giorni: int | None  # negativo = in ritardo
    messaggio: str


def scostamento(elenco: Iterable[Attivita], giorno: date, eseguito: Decimal) -> Scostamento | None:
    """Confronto alla data del SAL. I giorni: fra la data del SAL e il giorno in cui il programma arriva allo stesso importo."""
    att = con_importo(elenco)
    if not att:
        return None
    previsto = cent(maturato(att, giorno))
    totale = somma(a.importo for a in att)
    dal, al = min(a.inizio for a in att), max(a.fine for a in att)
    diff = eseguito - previsto
    giorni: int | None
    if eseguito > totale:
        giorni = None
        messaggio = "L'importo del SAL supera quello di tutto il cronoprogramma: i giorni non si possono calcolare. Controlla che gli importi siano confrontabili"
    elif diff == 0:
        giorni, messaggio = 0, "In linea con il cronoprogramma"
    else:
        if diff < 0:  # l'ultimo giorno in cui il programma non chiedeva di più
            quando = _cerca(att, dal, giorno, lambda v: v <= eseguito)
        else:  # l'ultimo giorno in cui il programma non era ancora più avanti, o il primo in cui ci arriva
            quando = _primo(att, giorno, al, eseguito)
        giorni = (quando - giorno).days
        if giorni == 0:
            messaggio = "Meno di un giorno di differenza sul cronoprogramma"
        else:
            quanti = "un giorno" if abs(giorni) == 1 else f"{abs(giorni)} giorni"
            messaggio = f"In {'ritardo' if giorni < 0 else 'anticipo'} di {quanti} sul cronoprogramma"
    return Scostamento(giorno, previsto, eseguito, diff, giorni, messaggio)


def _cerca(att: list[Attivita], dal: date, al: date, va_bene) -> date:
    """L'ultimo giorno fino ad [al] per cui vale la condizione (vera all'inizio, falsa poi); il giorno prima dell'inizio se non vale mai."""
    basso, alto = (dal - timedelta(1)).toordinal(), al.toordinal()
    while basso < alto:
        medio = (basso + alto + 1) // 2
        if va_bene(cent(maturato(att, date.fromordinal(medio)))):
            basso = medio
        else:
            alto = medio - 1
    return date.fromordinal(basso)


def _primo(att: list[Attivita], dal: date, al: date, importo: Decimal) -> date:
    """Il primo giorno in cui il programma arriva esattamente a [importo], altrimenti l'ultimo in cui è ancora sotto."""
    sotto = _cerca(att, dal, al, lambda v: v < importo)
    dopo = sotto + timedelta(1)
    return dopo if dopo <= al and cent(maturato(att, dopo)) == importo else max(sotto, dal)


def piano(elenco: Iterable[Attivita], *, inizio: date, giorni: int = GIORNI_PAGAMENTO, iva: Decimal | None = None, anticipazione: Decimal = ZERO,
          certificati: Iterable[dict[str, Any]] = ()) -> list[dict[str, Any]]:  # fmt: skip
    """Una riga per mese: lavori previsti, pagamento previsto (i lavori di un mese si pagano [giorni] dopo la sua fine), IVA, totale; accanto i certificati
    già emessi in quel mese. `anticipazione` in percentuale: si paga entro 15 giorni dall'inizio e si recupera in proporzione ai lavori."""
    att = con_importo(elenco)
    if not att:
        return []
    dal, al, totale = min(a.inizio for a in att), max(a.fine for a in att), somma(a.importo for a in att)
    mesi: dict[tuple[int, int], dict[str, Decimal]] = {}

    def riga(d: date) -> dict[str, Decimal]:
        return mesi.setdefault((d.year, d.month), {"lavori": ZERO, "pagamento": ZERO, "certificato": ZERO})

    anticipo = cent(totale * anticipazione / 100)
    if anticipo:
        riga(inizio + timedelta(GIORNI_ANTICIPAZIONE))["pagamento"] += anticipo
    d, prima, recuperato = fine_mese(dal), ZERO, ZERO
    while True:
        cumulo = cent(maturato(att, d))
        lavori, recupero = cumulo - prima, cent(anticipo * cumulo / totale) - recuperato
        prima, recuperato = cumulo, recuperato + recupero
        riga(d)["lavori"] += lavori
        riga(d + timedelta(giorni))["pagamento"] += lavori - recupero
        if d >= al:
            break
        d = fine_mese(_dopo(d))
    for c in certificati:
        if c.get("data") and c.get("importo") is not None:
            riga(c["data"])["certificato"] += c["importo"]
    out, cumulo = [], ZERO
    primo, ultimo = min(mesi), max(mesi)
    anno, mese = primo
    while (anno, mese) <= ultimo:
        m = mesi.get((anno, mese)) or {"lavori": ZERO, "pagamento": ZERO, "certificato": ZERO}
        cumulo += m["pagamento"]
        imposta = cent(m["pagamento"] * iva / 100) if iva is not None else None
        out.append({"mese": f"{anno}-{mese:02d}", **m, "iva": imposta, "totale": m["pagamento"] + imposta if imposta is not None else None, "cumulato": cumulo})
        anno, mese = (anno + 1, 1) if mese == 12 else (anno, mese + 1)
    return out


def per_anno(righe: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in righe:
        a = out.setdefault(r["mese"][:4], {"anno": int(r["mese"][:4]), "lavori": ZERO, "pagamento": ZERO, "certificato": ZERO,
                                           "iva": ZERO if r["iva"] is not None else None, "totale": ZERO if r["totale"] is not None else None})  # fmt: skip
        for k in ("lavori", "pagamento", "certificato", "iva", "totale"):
            if r[k] is not None:
                a[k] += r[k]
    return list(out.values())
