"""Contratto fra il cruscotto e i moduli che danno un segnale su un contratto (31/12/2026).

Ogni modulo in [FONTI] ha `async def segnali(sessione, dbd, ente_id, contratti: list[int]) -> dict[int, list[Segnale]]` (solo lettura, una
sola interrogazione per tabella, mai una per contratto). Un contratto senza dati per giudicare è «non valutabile», mai verde.
"""

from __future__ import annotations

from dataclasses import dataclass

ROSSO, GIALLO, VERDE, NON_VALUTABILE = "rosso", "giallo", "verde", "non_valutabile"
TEMPI, COSTI, DOCUMENTI = "tempi", "costi", "documenti"


@dataclass(frozen=True)
class Segnale:
    area: str  # TEMPI, COSTI, DOCUMENTI
    livello: str
    motivo: str  # frase breve per chi legge
    voce: str = ""  # scheda dove si risolve


FONTI: dict[str, str] = {
    "garanzie": "common.garanzie.segnali",
    "subappalti": "common.subappalti.segnali",
}
