"""Revisione dei prezzi di un periodo: SAL revisionale (D.Lgs. 36/2023, art. 60 e allegato II.2-bis, tabella B).

    ogni indice vale 100 nel mese di aggiudicazione: Is = Σ peso × indice del periodo / indice di base
    V = (Is − 100) / 100, alla 4ª cifra decimale
    V oltre la soglia  → importo del periodo × quota × (V − soglia)   (con il segno: vale anche in diminuzione)

Importo del periodo (non il progressivo), a prezzi contrattuali, con la sicurezza e al lordo di recuperi e trattenute.
Soglia, quota e base sono parametri del contratto: il testo dell'art. 60 è cambiato nel tempo e conta la clausola. Gli
indici li scrive l'utente dalla fonte ufficiale (ISTAT): AURA non li conosce e non li stima.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from common.contabilita.numeri import ZERO, cent, d, somma, testo

CENTO = Decimal(100)
# proposte da confermare: (nome, soglia %, quota %, sulla sola eccedenza)
REGOLE = {
    "lavori": ("Lavori: oltre il 3%, 90% dell'eccedenza", Decimal(3), Decimal(90), True),
    "servizi_forniture": ("Servizi e forniture: oltre il 5%, 80% dell'eccedenza", Decimal(5), Decimal(80), True),
    "originario": ("Testo originario dell'art. 60: oltre il 5%, 80% dell'intera variazione", Decimal(5), Decimal(80), False),
}


class DatiNonValidi(ValueError):
    pass


def _numero(v: Any, nome: str) -> Decimal:
    try:
        n = d(v)
    except ValueError as e:
        raise DatiNonValidi(f"{nome}: {e}") from e
    if n is None:
        raise DatiNonValidi(f"Manca: {nome}")
    return n


def _media(valori: Any, nome: str) -> Decimal:
    """Un indice o la media degli indici dei mesi del periodo."""
    elenco = valori if isinstance(valori, list) else [valori]
    numeri = [_numero(v, nome) for v in elenco if v not in (None, "")]
    if not numeri:
        raise DatiNonValidi(f"Manca: {nome}")
    if any(n <= 0 for n in numeri):
        raise DatiNonValidi(f"{nome}: un indice è sempre maggiore di zero")
    return somma(numeri) / len(numeri)


def calcola(dati: Mapping[str, Any]) -> dict[str, Any]:
    """`dati`: importo_periodo, soglia e quota in %, solo_eccedenza, indici = [{nome, peso (%), base, periodo: [..]}].
    Restituisce i passaggi con gli importi come testo. DatiNonValidi se manca un dato."""
    importo = _numero(dati.get("importo_periodo"), "importo del periodo")
    soglia, quota = _numero(dati.get("soglia"), "soglia %"), _numero(dati.get("quota"), "quota %")
    if importo < 0:
        raise DatiNonValidi("L'importo del periodo non può essere negativo")
    if not (ZERO <= soglia < CENTO and ZERO < quota <= CENTO):
        raise DatiNonValidi("Soglia e quota: percentuali fra 0 e 100")
    solo_eccedenza = dati.get("solo_eccedenza")
    if not isinstance(solo_eccedenza, bool):
        raise DatiNonValidi("Indica se la quota si applica alla sola eccedenza o all'intera variazione")
    voci = dati.get("indici") or []
    if not voci:
        raise DatiNonValidi("Serve almeno un indice")
    righe, pesi, periodo = [], ZERO, ZERO
    for i, v in enumerate(voci, 1):
        nome = str(v.get("nome") or f"indice {i}").strip()
        peso = CENTO if len(voci) == 1 and v.get("peso") in (None, "") else _numero(v.get("peso"), f"peso di «{nome}»")
        if peso <= 0:
            raise DatiNonValidi(f"Peso di «{nome}»: deve essere maggiore di zero")
        b, p = _media(v.get("base"), f"indice di base di «{nome}»"), _media(v.get("periodo"), f"indice del periodo di «{nome}»")
        pesi, periodo = pesi + peso, periodo + p / b * peso
        righe.append({"nome": nome, "peso": testo(peso), "base": testo(_tre(b)), "periodo": testo(_tre(p)),
                      "variazione": testo(_quattro((p - b) / b))})  # fmt: skip
    if pesi != CENTO:
        raise DatiNonValidi(f"I pesi degli indici sommano {testo(pesi)}%: devono fare 100%")
    variazione = _quattro((periodo - CENTO) / CENTO)
    limite = soglia / CENTO
    supera = abs(variazione) > limite
    segno = 1 if variazione > 0 else -1
    applicata = ZERO if not supera else (variazione - segno * limite if solo_eccedenza else variazione)
    revisione = cent(importo * quota / CENTO * applicata)
    return {"righe": righe, "indice_base": testo(_tre(CENTO)), "indice_periodo": testo(_tre(periodo)),
            "variazione": testo(variazione), "soglia": testo(soglia), "quota": testo(quota), "supera": supera,
            "solo_eccedenza": solo_eccedenza, "variazione_applicata": testo(applicata), "importo_periodo": testo(cent(importo)),
            "revisione": testo(revisione),
            "messaggio": "Variazione entro la soglia: nessuna revisione" if not supera
            else ("Importo in più a favore dell'impresa" if revisione > 0 else "Importo in meno: recupero a favore dell'ente")}  # fmt: skip


def _quattro(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.0001"), ROUND_HALF_UP)


def _tre(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.001"), ROUND_HALF_UP)
