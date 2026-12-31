"""Incentivi alle funzioni tecniche – limiti di legge e valori di prova (art. 45 e allegato I.10 D.Lgs. 36/2023), letti il 31/12/2026.

I limiti di legge cambiano solo qui, con «dal» e «al». Aliquote, quote e riduzioni sono dell'ente e stanno nelle tabelle Regole: finché il
regolamento non c'è valgono i valori di [PROVA], che AURA segna sempre [DA_SOSTITUIRE].

Fonti (dettagli in progettazione/aura_incentivi.md): D.Lgs. 209/2024, artt. 16 e 81 (personale, anche dirigenti; «coordinamento dei flussi
informativi»); D.L. 73/2025, art. 2, commi 1 - 1-quater, conv. L. 105/2025 (deroga all'onnicomprensività, funzioni svolte dal 31/12/2024); L. 242/2026,
art. 1, comma 338 (il 2% comprende contributi dell'ente e IRAP: interpretazione autentica dell'art. 45, c. 2, e dell'art. 113, c. 2, D.Lgs. 50/2016). La
stessa norma salva gli effetti già prodotti a favore del personale e vieta di recuperare a suo carico l'IRAP già versata dall'ente: le quote nei
prospetti restano come sono, AURA non le ricalcola e non segnala recuperi.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal as D
from typing import Any

LAVORI, SERVIZI = "Lavori", "Servizi e forniture"
SETTORI = (LAVORI, SERVIZI)
DAL_CODICE = date(2023, 7, 1)  # procedure avviate prima: D.Lgs. 50/2016, art. 113, regole non calcolate
DIRIGENTI_DAL = date(2024, 12, 31)  # funzioni svolte da questa data
DA_SOSTITUIRE = "Valori di prova, da sostituire con il regolamento"


@dataclass(frozen=True)
class Limiti:
    dal: date
    al: date | None
    massimo: D  # % dell'importo a base di gara, compresi contributi dell'ente e IRAP (art. 45, c. 2)
    personale: D  # % del fondo da ripartire (c. 3)
    innovazione: D  # % del fondo per i commi 6 e 7 (c. 5): non con fondi europei o vincolati
    individuale: D  # % del trattamento economico annuo lordo (c. 4)
    individuale_bim: D  # con i metodi di gestione informativa digitale dell'art. 43: +15%


LIMITI = (Limiti(DAL_CODICE, None, D(2), D(80), D(20), D(100), D(115)),)


def limiti(giorno: date | None) -> Limiti | None:
    giorno = giorno or date.today()
    return next((x for x in LIMITI if x.dal <= giorno and (x.al is None or giorno <= x.al)), None)


# allegato I.10: elenco tassativo, nell'ordine della norma
RUP, DL, DEC, CSE = "Responsabile unico del progetto", "Direzione dei lavori", "Direzione dell'esecuzione", "Coordinamento della sicurezza in esecuzione"
FUNZIONI = (
    "Programmazione della spesa per investimenti",
    RUP,
    "Collaborazione all'attività del RUP",
    "Redazione del documento di fattibilità delle alternative progettuali",
    "Redazione del progetto di fattibilità tecnica ed economica",
    "Redazione del progetto esecutivo",
    "Coordinamento della sicurezza in progettazione",
    "Verifica del progetto per la validazione",
    "Predisposizione dei documenti di gara",
    DL,
    "Ufficio di direzione dei lavori",
    CSE,
    DEC,
    "Collaborazione al direttore dell'esecuzione",
    "Collaudo tecnico-amministrativo",
    "Regolare esecuzione",
    "Verifica di conformità",
    "Collaudo statico",
    "Coordinamento dei flussi informativi",
)

_F = FUNZIONI
# valori inventati, solo per provare il calcolo: nessuno viene da un regolamento vero
PROVA: dict[str, Any] = {
    "regolamento": {"nome": f"Prova ({DA_SOSTITUIRE.lower()})", "dal": DAL_CODICE, "provvisorio": True, "calcolo": "Per scaglioni", "quota_personale": D(80),
                    "quota_innovazione": D(20), "oneri": D("23.80"), "irap": D("8.50"), "bim": False},
    "aliquote": [(s, da, a, x) for s in SETTORI for da, a, x in ((D(0), D(1_000_000), D(2)), (D(1_000_000), D(5_000_000), D("1.8")), (D(5_000_000), None, D("1.5")))],
    "funzioni": {
        LAVORI: dict(zip((_F[0], _F[1], _F[2], _F[3], _F[4], _F[5], _F[6], _F[7], _F[8], _F[9], _F[10], _F[11], _F[14], _F[15], _F[17], _F[18]),
                         (D(x) for x in ("3", "30", "10", "2", "8", "8", "4", "5", "5", "12", "4", "5", "2", "1", "0.5", "0.5")), strict=True)),
        SERVIZI: dict(zip((_F[0], _F[1], _F[2], _F[8], _F[12], _F[13], _F[11], _F[16], _F[18]),
                          (D(x) for x in ("5", "35", "10", "15", "22", "5", "2", "5", "1")), strict=True)),
    },
    # causa, oltre %, fino a %, riduzione % della quota del personale
    "riduzioni": [("Ritardo", D(0), D(20), D(10)), ("Ritardo", D(20), D(50), D(20)), ("Ritardo", D(50), None, D(30)),
                  ("Aumento dei costi", D(0), D(10), D(10)), ("Aumento dei costi", D(10), D(20), D(20)), ("Aumento dei costi", D(20), None, D(30))],
}  # fmt: skip
