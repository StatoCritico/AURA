"""Subappalti – limiti e termini di legge, in un punto solo (progettazione/aura_subappalti.md).

Art. 119 del D.Lgs. 36/2023, testo vigente dopo il D.Lgs. 209/2024 (letto il 31/12/2026). Se un limite cambia si aggiunge una riga a [REGOLE] con
la nuova data e si chiude la precedente: vale la riga in vigore alla data dell'istanza. Per le procedure avviate prima dell'1/7/2023 (D.Lgs. 50/2016)
AURA non calcola niente."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

CODICE_2023 = date(2023, 7, 1)  # avvio della procedura da cui vale il D.Lgs. 36/2023


@dataclass(frozen=True)
class Regole:
    dal: date
    al: date | None
    giorni: int = 30  # c. 16
    giorni_ridotti: int = 15  # c. 16: istanze sotto una delle due soglie
    soglia_percentuale: Decimal = Decimal(2)  # c. 2 e c. 16, del valore delle prestazioni affidate
    soglia_importo: Decimal = Decimal(100_000)
    soglia_manodopera: Decimal = Decimal(50)  # c. 2, percentuale dell'importo del subcontratto
    quota_pmi: Decimal = Decimal(20)  # c. 2, delle prestazioni subappaltabili (D.Lgs. 209/2024)
    giorni_deposito: int = 20  # c. 5: contratto trasmesso prima dell'inizio delle prestazioni
    sospensione_massima: int = 30  # L. 241/1990, art. 2 c. 7
    norma: str = "D.Lgs. 36/2023, art. 119"


REGOLE = (Regole(CODICE_2023, None),)

SUBAPPALTO, SUBAFFIDAMENTO, CASCATA = "Subappalto", "Subaffidamento comunicato", "Subappalto a cascata"
TIPI = (SUBAPPALTO, SUBAFFIDAMENTO, CASCATA)
PRESTAZIONI, POSA_NOLO, ESCLUSA, ALTRO = "Lavorazioni o prestazioni", "Fornitura con posa o nolo a caldo", "Attività esclusa (c. 3)", "Altro subcontratto"
NATURE = (PRESTAZIONI, POSA_NOLO, ESCLUSA, ALTRO)
DA_ISTRUIRE, AUTORIZZATO, SILENZIO, NEGATO, COMUNICATO, RITIRATO, CONCLUSO = (
    "Da istruire", "Autorizzato", "Silenzio-assenso", "Negato", "Comunicato", "Ritirato", "Concluso")  # fmt: skip
STATI = (DA_ISTRUIRE, AUTORIZZATO, SILENZIO, NEGATO, COMUNICATO, CONCLUSO, RITIRATO)
IN_CORSO = (AUTORIZZATO, SILENZIO, COMUNICATO)  # l'impresa può essere in cantiere
VALIDI = (*IN_CORSO, CONCLUSO)  # contano nelle somme
MICRO, MEDIA, GRANDE = "Micro o piccola", "Media", "Grande"
DIMENSIONI = (MICRO, MEDIA, GRANDE)

AUTORIZZAZIONE, INIZIO, PAGAMENTO = "Autorizzazione", "Inizio delle prestazioni", "Pagamento"
MOMENTI = (AUTORIZZAZIONE, INIZIO, PAGAMENTO)
TUTTI, SOLO_SUBAPPALTI, SOLO_SUBAFFIDAMENTI = "Tutti", "Solo subappalti", "Solo subaffidamenti"
PER_TIPO = (TUTTI, SOLO_SUBAPPALTI, SOLO_SUBAFFIDAMENTI)

# (nome, momento, per, obbligatorio, norma): elenco di partenza della tabella `subappalti_tipi_documento`, poi lo cambia l'ufficio.
# È lo stesso della migrazione 0242 (common/tests/test_subappalti.py li confronta).
DOCUMENTI_INIZIALI = (
    ("Istanza di autorizzazione", AUTORIZZAZIONE, SOLO_SUBAPPALTI, True, "Art. 119 c. 4 e 16"),
    ("Contratto di subappalto", AUTORIZZAZIONE, SOLO_SUBAPPALTI, True, "Art. 119 c. 5: almeno 20 giorni prima dell'inizio"),
    ("Dichiarazione sui requisiti del subappaltatore", AUTORIZZAZIONE, SOLO_SUBAPPALTI, True, "Art. 119 c. 5"),
    ("Dichiarazione su controllo o collegamento", AUTORIZZAZIONE, SOLO_SUBAPPALTI, True, "Art. 119 c. 16 (art. 2359 c.c.)"),
    ("CCNL applicato dal subappaltatore", AUTORIZZAZIONE, SOLO_SUBAPPALTI, True, "Art. 119 c. 12 e art. 11"),
    ("Comunicazione con nome, importo e oggetto", INIZIO, SOLO_SUBAFFIDAMENTI, True, "Art. 119 c. 2"),
    ("Denuncia agli enti previdenziali, assicurativi e antinfortunistici", INIZIO, SOLO_SUBAPPALTI, True, "Art. 119 c. 7"),
    ("Piano di sicurezza", INIZIO, SOLO_SUBAPPALTI, True, "Art. 119 c. 7 e 15"),
    ("Tracciabilità dei flussi finanziari", INIZIO, TUTTI, True, "L. 136/2010, art. 3"),
    ("DURC del subappaltatore", PAGAMENTO, SOLO_SUBAPPALTI, True, "Art. 119 c. 7: lo chiede d'ufficio la stazione appaltante"),
)


def regole(giorno: date | None) -> Regole | None:
    return next((r for r in REGOLE if giorno is None and r.al is None or giorno is not None and r.dal <= giorno and (r.al is None or giorno <= r.al)), None)
