"""Garanzie: misure di legge, in un punto solo. Quando una norma cambia si aggiorna qui (e si aggiunge la riga con la data).

Testi letti il 31/12/2026 (D.Lgs. 36/2023 dopo il D.Lgs. 209/2024 e la L. 105/2025; fonti in progettazione/aura_garanzie.md). Le regole valgono per le procedure
avviate dal 1/7/2023: per quelle con il D.Lgs. 50/2016 AURA non calcola niente."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal as D

DAL = date(2023, 7, 1)
CODICE = "D.Lgs. 36/2023"


@dataclass(frozen=True)
class Misura:
    valore: D
    norma: str
    dal: date = DAL
    al: date | None = None


# percentuali
DEFINITIVA_SOPRA = Misura(D(10), f"{CODICE}, art. 117 c. 1")
DEFINITIVA_SOTTO = Misura(D(5), f"{CODICE}, art. 53 cc. 4 e 4-bis")
ACCORDO_QUADRO = Misura(D(2), f"{CODICE}, art. 117 c. 1")  # misura massima
RIBASSO_PRIMA, RIBASSO_SECONDA = D(10), D(20)  # soglie dell'aumento
NORMA_RIBASSO = f"{CODICE}, art. 117 c. 2"
PROVVISORIA_SOPRA = Misura(D(2), f"{CODICE}, art. 106 c. 1")
PROVVISORIA_SOTTO = Misura(D(1), f"{CODICE}, art. 53 cc. 1 e 2")  # misura massima
BUON_ADEMPIMENTO = Misura(D(5), f"{CODICE}, art. 118 c. 3")
RISOLUZIONE = Misura(D(10), f"{CODICE}, art. 118 c. 4")
RISOLUZIONE_MASSIMO = D(100_000_000)
SVINCOLO_MASSIMO = Misura(D(80), f"{CODICE}, art. 117 c. 8")
# riduzioni, una dopo l'altra sull'importo già ridotto (art. 106 c. 8, richiamato dall'art. 117 c. 3)
NORMA_RIDUZIONI = f"{CODICE}, artt. 106 c. 8 e 117 c. 3"
RIDUZIONE_ISO, RIDUZIONE_PMI, RIDUZIONE_DIGITALE, RIDUZIONE_ALTRE = D(30), D(50), D(10), D(20)
# anticipazione e rata di saldo
ANTICIPAZIONE = Misura(D(20), f"{CODICE}, art. 125 c. 1")
NORMA_RATA = f"{CODICE}, art. 117 c. 9"
MESI_RATA = 24  # dal collaudo provvisorio a quello definitivo (art. 116 c. 2)
# polizze dei lavori
CAR = f"{CODICE}, art. 117 c. 10"
GIORNI_CAR = 10  # prima della consegna dei lavori
RCT = Misura(D(5), CAR)
RCT_MINIMO, RCT_MASSIMO = D(500_000), D(5_000_000)
DECENNALE = f"{CODICE}, art. 117 c. 11"
DECENNALE_MINIMO, DECENNALE_MASSIMO = D(20), D(40)  # % del valore dell'opera
DECENNALE_SOGLIE = 2  # volte la soglia europea
MESI_DOPO_ULTIMAZIONE = 12  # la definitiva resta fino al collaudo o al CRE, al più 12 mesi dall'ultimazione (art. 117 c. 8)
# clausole
NORMA_CLAUSOLE = f"{CODICE}, art. 117 c. 7"
NORMA_CLAUSOLE_118 = f"{CODICE}, art. 118 cc. 7 e 8"
GIORNI_PAGAMENTO, GIORNI_PAGAMENTO_118 = 15, 30
NORMA_FIRMA = f"{CODICE}, art. 106 c. 3"
NORMA_ESONERO = f"{CODICE}, art. 53 c. 4"

# schemi tipo delle garanzie e delle polizze (art. 117 c. 12): (nome, numero, anno, vigente). Nessun decreto successivo al 193/2022 trovato il 31/12/2026
SCHEMI = (("D.M. 16 settembre 2022, n. 193", 193, 2022, True), ("D.M. 19 gennaio 2018, n. 31", 31, 2018, False), ("D.M. 12 marzo 2004, n. 123", 123, 2004, False))
NORMA_SCHEMA = f"{CODICE}, art. 117 c. 12; {SCHEMI[0][0]}"

# interessi legali (art. 1284 c.c.) se mancano in Affitti → Indici → Interesse legale
TASSI = {2023: D("5.00"), 2024: D("2.50"), 2025: D("2.00"), 2026: D("1.60"), 2027: D("3.40")}
