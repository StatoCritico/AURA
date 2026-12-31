"""Semafori del cruscotto (progettazione/aura_cruscotto.md): funzioni pure. Ogni semaforo ha un livello e un motivo in parole. Senza dati per
giudicare è «non valutabile», mai verde.

Le soglie predefinite stanno in [SOGLIE]; l'amministratore le cambia dalla pagina (tabella cruscotto_impostazioni).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from common.contabilita.numeri import ZERO, euro
from common.cruscotto.base import COSTI, DOCUMENTI, GIALLO, NON_VALUTABILE, ROSSO, TEMPI, VERDE, Segnale

AREE = (TEMPI, COSTI, DOCUMENTI)
LIVELLI = (ROSSO, GIALLO, NON_VALUTABILE, VERDE)
_PESO = {VERDE: 0, NON_VALUTABILE: 1, GIALLO: 2, ROSSO: 3}

# nome -> (predefinito, minimo, massimo, etichetta, perché)
SOGLIE: dict[str, tuple[int, int, int, str, str]] = {
    "giorni_preavviso": (60, 1, 730, "Tempi, giallo: giorni prima della fine", "Scelta dell'ufficio, non è un termine di legge"),
    "modifiche_giallo": (10, 1, 100, "Costi, giallo: modifiche in % del contratto",
                         "Art. 120 c. 3 D.Lgs. 36/2023: modifiche minori fino al 10% per servizi e forniture e al 15% per i lavori"),
    "modifiche_rosso": (20, 1, 200, "Costi, rosso: modifiche in % del contratto",
                        "Il quinto dell'importo: art. 120 c. 9 D.Lgs. 36/2023. Per lavori supplementari e varianti impreviste il limite è il 50% (c. 2)"),
}  # fmt: skip

CHIUSI = ("chiusura", "revoca")
PRIMA_DELL_ESECUZIONE = ("pianificazione", "istruttoria", "gara", "affidamento")
FINITI = ("collaudo", "verifica", "consegna", *CHIUSI)  # le prestazioni sono finite: si aspetta l'ultimo atto


def soglie(scritte: Mapping[str, Any] | None = None) -> dict[str, int]:
    """Le soglie dell'ente; una mancante o fuori dai limiti torna a quella del programma."""
    out = {}
    for k, (predefinita, minimo, massimo, *_) in SOGLIE.items():
        v = (scritte or {}).get(k)
        out[k] = v if isinstance(v, int) and not isinstance(v, bool) and minimo <= v <= massimo else predefinita
    return out


def peggiore(livelli: Iterable[str]) -> str:
    """Vince il rosso, poi il giallo; un «non valutabile» batte il verde. Nessun segnale: non valutabile."""
    return max(livelli, key=_PESO.__getitem__, default=NON_VALUTABILE)


def fine_contratto(data_fine: date | None, *, inizio: date | None = None, durata: int | None = None, sospensione: int | None = None,
                   proroga: int | None = None) -> date | None:  # fmt: skip
    """La fine da rispettare: quella scritta nel contratto o, se è più avanti, inizio + durata + sospensioni + proroghe. La più lontana delle
    due, per non segnare in ritardo un contratto prorogato di cui non è stata aggiornata la data di fine."""
    calcolata = inizio + timedelta(days=durata + (sospensione or 0) + (proroga or 0)) if inizio and durata else None
    return max((d for d in (data_fine, calcolata) if d is not None), default=None)


def giorni(n: int) -> str:
    return f"{n} giorno" if n == 1 else f"{n} giorni"


def tempi(stato: str | None, fine: date | None, ultimazione: date | None, oggi: date, preavviso: int) -> Segnale:
    if ultimazione is not None:
        if fine is None:
            return Segnale(TEMPI, NON_VALUTABILE, f"Ultimato il {ultimazione:%d/%m/%Y}, ma manca la data di fine da confrontare")
        oltre = (ultimazione - fine).days
        if oltre > 0:
            return Segnale(TEMPI, GIALLO, f"Ultimato il {ultimazione:%d/%m/%Y}, {giorni(oltre)} dopo la fine prevista")
        return Segnale(TEMPI, VERDE, f"Ultimato in tempo il {ultimazione:%d/%m/%Y}")
    if stato in FINITI:
        return Segnale(TEMPI, NON_VALUTABILE, "Prestazioni finite, ma manca la data di ultimazione")
    if fine is None:
        return Segnale(TEMPI, NON_VALUTABILE, "Non ancora avviato" if stato in PRIMA_DELL_ESECUZIONE else "Manca la data di fine")
    manca = (fine - oggi).days
    if manca < 0:
        return Segnale(TEMPI, ROSSO, f"Fine passata da {giorni(-manca)} ({fine:%d/%m/%Y}), senza ultimazione")
    if stato == "sospensione":
        return Segnale(TEMPI, GIALLO, f"Contratto sospeso, fine prevista il {fine:%d/%m/%Y}")
    if manca <= preavviso:
        return Segnale(TEMPI, GIALLO, "Finisce oggi" if manca == 0 else f"Finisce fra {giorni(manca)} ({fine:%d/%m/%Y})")
    return Segnale(TEMPI, VERDE, f"Fine il {fine:%d/%m/%Y}")


def costi(a: Mapping[str, Any], limiti: Mapping[str, int], tolleranza: Decimal = Decimal("1.00")) -> Segnale:
    """[a]: le grandezze di common/contabilita/quadro.avanzamento."""
    affidato, aggiornato, varianti = a["affidato"], a["aggiornato"], a["varianti"] or ZERO
    if not affidato or aggiornato is None:
        return Segnale(COSTI, NON_VALUTABILE, "Manca l'importo del contratto")
    segnali: list[tuple[str, str]] = []
    for nome, dovuto in (("contabilizzato", aggiornato), ("fatturato", aggiornato + (a["revisione_prezzi"] or ZERO))):
        if a[nome] is not None and a[nome] - dovuto > tolleranza:
            segnali.append((ROSSO, f"{nome.capitalize()} {euro(a[nome])} € oltre l'importo aggiornato {euro(dovuto)} €: manca forse una variante"))
    parte = abs(varianti) * 100 / affidato
    testo = f"Modifiche pari al {euro(parte)}% del contratto"
    if parte > limiti["modifiche_rosso"]:
        segnali.append((ROSSO, f"{testo}, oltre il {limiti['modifiche_rosso']}%: verificare il caso dell'art. 120"))
    elif parte > limiti["modifiche_giallo"]:
        segnali.append((GIALLO, f"{testo}, oltre il {limiti['modifiche_giallo']}%"))
    if segnali:
        livello = peggiore(x for x, _ in segnali)
        return Segnale(COSTI, livello, "; ".join(t for x, t in segnali if x == livello))
    if all(a[k] is None for k in ("contabilizzato", "certificato", "fatturato")) and not varianti:
        return Segnale(COSTI, NON_VALUTABILE, "Nessun SAL, certificato o fattura")
    return Segnale(COSTI, VERDE, "Entro l'importo del contratto" + (f"; {testo[0].lower()}{testo[1:]}" if varianti else ""))


def documenti_di_base(c: Mapping[str, Any]) -> list[Segnale]:
    """Dati che mancano nel contratto: al massimo giallo. Da soli non danno mai un verde, che richiede garanzie o subappalti controllati."""
    if c.get("stato") in PRIMA_DELL_ESECUZIONE:
        return []
    manca = [nome for campo, nome in (("cig", "CIG"), ("rup_email", "RUP"), ("determina", "determina di affidamento")) if not c.get(campo)]
    return [Segnale(DOCUMENTI, GIALLO, f"Manca: {', '.join(manca)}", "contratti.contratti")] if manca else []


def unisci(segnali: Iterable[Segnale], area: str) -> dict[str, Any]:
    """Un semaforo solo: il livello peggiore con tutti i motivi di quel livello. Se manca tutto lo dice."""
    miei = [s for s in segnali if s.area == area]
    livello = peggiore(s.livello for s in miei)
    motivi = list(dict.fromkeys(s.motivo for s in miei if s.livello == livello))
    return {"livello": livello, "motivo": "; ".join(motivi) or "Nessun dato da controllare",
            "voce": next((s.voce for s in miei if s.livello == livello and s.voce), "")}  # fmt: skip
