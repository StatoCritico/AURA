"""Ripartizione di una serie di consumi elettrici nelle fasce orarie ARERA F1, F2, F3.

Fasce (delibera ARERA n. 181/06 e successive):
- F1: lunedì-venerdì dalle 8 alle 19;
- F2: lunedì-venerdì dalle 7 alle 8 e dalle 19 alle 23; sabato dalle 7 alle 23;
- F3: lunedì-sabato dalle 0 alle 7 e dalle 23 alle 24; domeniche e festivi tutto il giorno.
I festivi sono quelli nazionali di common/calcoli/festivita.py (gli stessi del calcolo dei termini:
dal 2026 anche il 4 ottobre, da verificare con il calendario delle fasce pubblicato da ARERA), senza il
patrono.

Convenzione dell'ora (decisa qui e da dichiarare a chi passa i dati):
- `data_ora` ("AAAA-MM-GGTHH:MM", ora locale italiana) è l'INIZIO dell'intervallo, come nelle curve
  quartorarie di e-distribuzione (00:00 = quarto d'ora 00:00-00:15). Con `riferimento="fine"` è la
  fine dell'intervallo e si sottrae la durata (`minuti`, 15 o 60) prima di classificare;
- in alternativa `data` + `ora` numerata 1..24 (convenzione dei dati orari di Terna e del GME:
  ora 1 = 00:00-01:00, ora 24 = 23:00-24:00) oppure 0..23 (`numerazione_ore="0-23"`: ora 0 =
  00:00-01:00). Un'ora fuori dalla numerazione scelta è un errore, mai un'ora indovinata.
Nel giorno del cambio d'ora le ore restano quelle locali scritte nei dati (23 o 25 ore).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from common.calcoli import ErroreCalcolo, parametro, risultato
from common.calcoli import festivita as F

VERSIONE = f"fasce-arera-1.0 ({F.VERSIONE})"
FONTE_FASCE = "Delibera ARERA 181/06 (fasce orarie F1, F2, F3)"
MAX_RIGHE = 40_000  # un anno di dati quartorari sono 35.136 righe al massimo
FASCE = ("F1", "F2", "F3")


def fascia(momento: datetime) -> str:
    """Fascia ARERA dell'intervallo che inizia in [momento] (ora locale)."""
    giorno, ora = momento.date(), momento.hour
    if F.festivo(giorno):  # domeniche comprese
        return "F3"
    if ora < 7 or ora >= 23:
        return "F3"
    if giorno.weekday() == 5:  # sabato
        return "F2"
    return "F1" if 8 <= ora < 19 else "F2"


def _valore(v: Any, n: int) -> Decimal:
    try:
        d = Decimal(str(v).replace(",", "."))
    except (InvalidOperation, ValueError) as e:
        raise ErroreCalcolo(f"Riga {n}: valore non numerico") from e
    if not d.is_finite():
        raise ErroreCalcolo(f"Riga {n}: valore non numerico")
    return d


def _inizio(riga: dict, n: int, minuti: int, riferimento: str, numerazione: str) -> datetime:
    if riga.get("data_ora"):
        try:
            momento = datetime.fromisoformat(str(riga["data_ora"]).strip().replace(" ", "T"))
        except ValueError as e:
            raise ErroreCalcolo(f"Riga {n}: data_ora non valida (AAAA-MM-GGTHH:MM)") from e
        if momento.tzinfo is not None:
            raise ErroreCalcolo(f"Riga {n}: data_ora senza fuso orario (ora locale italiana)")
        return momento - timedelta(minutes=minuti) if riferimento == "fine" else momento
    if riga.get("data") is not None and riga.get("ora") is not None:
        try:
            giorno = date.fromisoformat(str(riga["data"]).strip())
            ora = int(riga["ora"])
        except (ValueError, TypeError) as e:
            raise ErroreCalcolo(f"Riga {n}: data (AAAA-MM-GG) o ora non valide") from e
        if numerazione == "1-24":
            if not 1 <= ora <= 24:
                raise ErroreCalcolo(f"Riga {n}: ora {ora} fuori dalla numerazione 1-24")
            ora -= 1
        elif not 0 <= ora <= 23:
            raise ErroreCalcolo(f"Riga {n}: ora {ora} fuori dalla numerazione 0-23")
        return datetime(giorno.year, giorno.month, giorno.day, ora)
    raise ErroreCalcolo(f"Riga {n}: servono data_ora, oppure data e ora")


def energia_fasce(
    serie: list[dict],
    minuti: Literal[15, 60] = 15,
    riferimento: Literal["inizio", "fine"] = "inizio",
    numerazione_ore: Literal["1-24", "0-23"] = "1-24",
    unita: str = "kWh",
) -> dict:
    if minuti not in (15, 60):
        raise ErroreCalcolo("minuti: 15 (quartorari) o 60 (orari)")
    if riferimento not in ("inizio", "fine"):
        raise ErroreCalcolo("riferimento: «inizio» o «fine» dell'intervallo")
    if numerazione_ore not in ("1-24", "0-23"):
        raise ErroreCalcolo("numerazione_ore: «1-24» o «0-23»")
    if not isinstance(serie, list) or not serie:
        raise ErroreCalcolo("serie: elenco vuoto")
    if len(serie) > MAX_RIGHE:
        raise ErroreCalcolo(f"serie: al massimo {MAX_RIGHE} righe per chiamata")
    totali = {f: Decimal(0) for f in FASCE}
    righe = {f: 0 for f in FASCE}
    visti: set[datetime] = set()
    doppi = 0
    primo = ultimo = None
    for n, riga in enumerate(serie, start=1):
        if not isinstance(riga, dict):
            raise ErroreCalcolo(f"Riga {n}: oggetto con data_ora (o data e ora) e valore")
        inizio = _inizio(riga, n, minuti, riferimento, numerazione_ore)
        if "valore" not in riga:
            raise ErroreCalcolo(f"Riga {n}: manca il valore")
        v = _valore(riga["valore"], n)
        if inizio in visti:
            doppi += 1  # cambio dell'ora legale (ora ripetuta) o dati doppi: si sommano comunque
        visti.add(inizio)
        f = fascia(inizio)
        totali[f] += v
        righe[f] += 1
        primo = inizio if primo is None or inizio < primo else primo
        ultimo = inizio if ultimo is None or inizio > ultimo else ultimo
    totale = sum(totali.values(), Decimal(0))

    def quota(f: str) -> str | None:
        return f"{(totali[f] / totale * 100).quantize(Decimal('0.01'))}%" if totale else None

    altre = ["Festivi delle fasce: festività nazionali di AURA (dal 2026 anche il 4 ottobre): verificare con "
             "il calendario ARERA dell'anno."]
    if doppi:
        altre.append(f"{doppi} intervalli ripetuti (cambio dell'ora legale o dati doppi): sommati.")
    return risultato(
        {f: f"{totali[f].normalize():f}" for f in FASCE},
        "somma dei valori per fascia; fascia = F(giorno della settimana, festivo, ora di INIZIO dell'intervallo)",
        [
            parametro("fasce", "F1 lun-ven 8-19; F2 lun-ven 7-8 e 19-23, sab 7-23; F3 altre ore, domeniche e festivi",
                      FONTE_FASCE),
            parametro("festivita", F.VERSIONE, f"{F.FONTE_FISSE}; {F.FONTE_4_OTTOBRE}"),
            parametro("minuti", minuti, "indicato da chi passa i dati"),
            parametro("riferimento", riferimento, "data_ora = inizio (predefinito) o fine dell'intervallo"),
            parametro("numerazione_ore", numerazione_ore, "solo per data + ora: 1-24 (ora 1 = 00-01) o 0-23"),
            parametro("unita", unita, "indicata da chi passa i dati"),
        ],
        VERSIONE,
        dettagli={
            "totale": f"{totale.normalize():f}",
            "percentuali": {f: quota(f) for f in FASCE},
            "righe_per_fascia": righe,
            "righe": len(serie),
            "primo_intervallo": primo.isoformat(timespec="minutes") if primo else None,
            "ultimo_intervallo": ultimo.isoformat(timespec="minutes") if ultimo else None,
            "unita": unita,
        },
        avvertenze=altre,
    )
