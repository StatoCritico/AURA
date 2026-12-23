"""Affitti – calcoli deterministici su date e importi, senza database e senza IA.

Regole (verificate il 23/12/2026; dettagli e fonti in progettazione/aura_affitti.md):
- aggiornamento ISTAT: variazione annua FOI senza tabacchi × quota del contratto (L. 392/1978, art. 32);
- imposta di registro annuale: entro 30 giorni dall'inizio di ogni annualità (D.P.R. 131/1986, art. 17);
- fitti e oneri: prescrizione in 5 anni (art. 2948 c.c.);
- interessi: tasso legale dell'anno, giorni effettivi su 365.
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from common.affitti.modelli import ABITATIVA, FONDO, MESI_RATA, TACITO, USO_DIVERSO

CENT = Decimal("0.01")
PREAVVISO = {USO_DIVERSO: 12, FONDO: 12, ABITATIVA: 6}
PRESCRIZIONE_ANNI = 5
AVVISO_ASTA_GIORNI = 15  # R.D. 827/1924, art. 64: avviso almeno 15 giorni prima


def euro(v: Any) -> Decimal:
    return Decimal(str(v or 0)).quantize(CENT, ROUND_HALF_UP)


def piu_mesi(d: date, mesi: int, giorno: int | None = None) -> date:
    """La data spostata di [mesi]; il giorno resta quello di [giorno] (o di [d]) finché il mese lo ha."""
    n = d.year * 12 + d.month - 1 + mesi
    anno, mese = divmod(n, 12)
    return date(anno, mese + 1, min(giorno or d.day, calendar.monthrange(anno, mese + 1)[1]))


def ricorrenza(decorrenza: date, oggi: date) -> date:
    """L'ultima ricorrenza annuale della decorrenza non dopo [oggi] (la decorrenza stessa nel primo anno)."""
    anni = max(0, oggi.year - decorrenza.year)
    r = piu_mesi(decorrenza, 12 * anni)
    return piu_mesi(decorrenza, 12 * (anni - 1)) if r > oggi and anni else r


def scadenza_effettiva(c: Any, oggi: date) -> date | None:
    """Fine del periodo in corso: con il rinnovo tacito e gli anni indicati la scadenza passata si sposta in avanti."""
    s = c.data_scadenza
    if s is None or c.rinnovo != TACITO or not c.rinnovo_anni or c.data_disdetta or c.stato != "In corso":
        return s
    passi, fine = 0, s
    while fine < oggi:
        passi += 1
        fine = piu_mesi(s, 12 * c.rinnovo_anni * passi)
    return fine


def termine_disdetta(c: Any, oggi: date) -> date | None:
    """Ultimo giorno per la disdetta: serve solo se il contratto altrimenti si rinnova."""
    fine = scadenza_effettiva(c, oggi)
    mesi = c.preavviso_mesi if c.preavviso_mesi is not None else PREAVVISO.get(c.tipo)
    return None if fine is None or mesi is None or c.data_disdetta or c.rinnovo != TACITO else piu_mesi(fine, -mesi)


# --------------------------------------------------------------------------- rate

def importo_rata(c: Any, mesi: int) -> Decimal:
    return euro(Decimal(str(c.canone_annuo)) * mesi / 12 * (1 + Decimal(str(c.aliquota_iva or 0)) / 100))


def rate(c: Any, anno: int, oggi: date) -> list[dict[str, Any]]:
    """Rate del canone che iniziano nell'[anno]. L'ultimo periodo, se più corto, è in proporzione ai giorni."""
    if not c.canone_annuo or c.data_decorrenza is None:
        return []
    passo = MESI_RATA[c.periodicita]
    # si chiede l'anno intero: il contratto a rinnovo tacito vale fino alla sua scadenza effettiva a fine anno
    fine = scadenza_effettiva(c, max(oggi, date(anno, 12, 31)))
    uscita, n = [], 0
    while (dal := piu_mesi(c.data_decorrenza, passo * n)) <= date(anno, 12, 31) and (fine is None or dal <= fine):
        n += 1
        al = piu_mesi(c.data_decorrenza, passo * n) - timedelta(days=1)
        if dal.year < anno:
            continue
        importo = importo_rata(c, passo)
        if fine is not None and al > fine:
            importo = euro(importo * ((fine - dal).days + 1) / ((al - dal).days + 1))
            al = fine
        scadenza = date(dal.year, dal.month, c.giorno_scadenza or 5)
        uscita.append({"periodo_dal": dal, "periodo_al": al, "scadenza": max(scadenza, dal), "importo": importo})
    return uscita


def residuo(r: Any) -> Decimal:
    return euro(r.importo) - euro(r.pagato)


def interessi(capitale: Decimal, dal: date, al: date, tassi: Mapping[int, Decimal]) -> tuple[Decimal, list[int]]:
    """Interessi legali semplici dal giorno dopo [dal] fino ad [al], e gli anni di cui manca il tasso."""
    totale, mancano = Decimal(0), []
    for anno in range(dal.year, al.year + 1):
        giorni = (min(al, date(anno, 12, 31)) - max(dal, date(anno - 1, 12, 31))).days
        if giorni <= 0:
            continue
        if anno not in tassi:
            mancano.append(anno)
            continue
        totale += capitale * Decimal(str(tassi[anno])) / 100 * giorni / 365
    return euro(totale), mancano


# --------------------------------------------------------------------------- ISTAT

def mese_indice(c: Any, quando: date) -> tuple[int, int]:
    """(anno, mese) dell'indice da usare alla ricorrenza [quando]."""
    if c.istat_mese:
        return (quando.year if c.istat_mese < quando.month else quando.year - 1), c.istat_mese
    d = piu_mesi(quando.replace(day=1), -2)
    return d.year, d.month


def istat(c: Any, indici: Mapping[tuple[int, int], Decimal], oggi: date) -> dict[str, Any] | None:
    """Proposta di aggiornamento del canone; None se il contratto non lo prevede o è già aggiornato.
    `stato`: da_applicare | manca_indice | invariato (variazione nulla o negativa)."""
    if not c.istat_percentuale or not c.canone_annuo or c.data_decorrenza is None:
        return None
    fine = scadenza_effettiva(c, oggi)  # dopo la fine del contratto non maturano altre ricorrenze
    r = ricorrenza(c.data_decorrenza, min(oggi, fine) if fine else oggi)
    if r <= c.data_decorrenza or c.ultimo_aggiornamento and c.ultimo_aggiornamento >= r:
        return None
    anno, mese = mese_indice(c, r)
    variazione = indici.get((anno, mese))
    prima = euro(c.canone_annuo)
    avvisi = []
    if piu_mesi(c.ultimo_aggiornamento or c.data_decorrenza, 12) < r:
        avvisi.append("Anche ricorrenze precedenti senza aggiornamento: AURA propone solo l'ultima")
    if c.tipo == USO_DIVERSO and c.istat_percentuale > 75:
        avvisi.append("Quota oltre il 75%: ammessa solo se il contratto dura più del minimo di legge")
    base = {"ricorrenza": r, "indice": f"{anno}-{mese:02d}", "percentuale": c.istat_percentuale, "variazione": variazione,
            "canone_prima": prima, "canone_dopo": None, "aumento": None, "avvisi": avvisi}  # fmt: skip
    if variazione is None:
        return {**base, "stato": "manca_indice"}
    aumento = max(Decimal(0), Decimal(str(variazione)) * Decimal(str(c.istat_percentuale)) / 100)
    dopo = euro(prima * (1 + aumento / 100))
    return {**base, "stato": "da_applicare" if dopo > prima else "invariato", "canone_dopo": dopo, "aumento": dopo - prima}


# --------------------------------------------------------------------------- aste

def mancanze_asta(a: Any, terreno: bool, stimata: bool) -> list[str]:
    """Che cosa manca prima di pubblicare l'avviso."""
    vendita = a.scopo != "Locazione"
    prove = [
        (not a.base, "base d'asta"),
        (not stimata, "stima degli ultimi 3 anni"),
        (not a.delibera, "delibera"),
        (vendita and a.autorizzazione not in ("Non necessaria", "Ottenuta"), "autorizzazione regionale"),
        (a.interesse_culturale not in ("Non necessaria", "Senza interesse", "Vincolato, autorizzato"), "interesse culturale"),
        (a.prelazione == "Da verificare", "prelazione"),
        (not a.conformita, "conformità edilizia e catastale"),
        (not terreno and not a.ape, "APE"),
        (vendita and terreno and not a.cdu, "certificato di destinazione urbanistica"),
    ]  # fmt: skip
    return [testo for manca, testo in prove if manca]
