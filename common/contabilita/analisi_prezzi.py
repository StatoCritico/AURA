"""Analisi di un nuovo prezzo (23/12/2026): costi elementari, spese generali, utile, prezzo arrotondato, incidenza della manodopera.

Regole (allegato I.14 al d.lgs. 36/2023, art. 5, commi 2-4 e 9, letto il 23/12/2026): costo tecnico = lavoro + prodotti + attrezzature;
spese generali fra il 13 e il 17% del costo tecnico; utile del 10% sul costo tecnico più le spese generali; per i costi della sicurezza
l'utile è escluso. L'utile parte quindi da 10; per le spese generali la norma dà un intervallo e non un valore: la percentuale la
sceglie l'utente (quella del prezzario di riferimento). Allegato II.14, art. 5, commi 7 e 8: se il prezzo non è nei prezzari si
ricava da nuove analisi con i prezzi elementari alla data dell'offerta, in contraddittorio fra direttore dei lavori ed esecutore, con
l'approvazione del RUP.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from common.contabilita.numeri import ZERO, somma

MANODOPERA, MATERIALI, NOLI, TRASPORTI = "manodopera", "materiali", "noli", "trasporti"
TIPI = {MANODOPERA: "Manodopera", MATERIALI: "Materiali", NOLI: "Noli e attrezzature", TRASPORTI: "Trasporti"}
UTILE = Decimal(10)
SPESE_MINIME, SPESE_MASSIME = Decimal(13), Decimal(17)
SPESE_PREDEFINITE = Decimal(16)  # proposta di partenza, sempre modificabile
FONTE = "D.lgs. 36/2023, allegato I.14, art. 5: spese generali fra il 13 e il 17% del costo tecnico; utile del 10% sul costo tecnico più le spese generali"
FONTE_NUOVI_PREZZI = "D.lgs. 36/2023, allegato II.14, art. 5, commi 7 e 8"
_FINO = Decimal("0.00001")


class AnalisiNonValida(ValueError):
    """Messaggio per l'utente."""


@dataclass
class Riga:
    tipo: str
    descrizione: str
    um: str
    quantita: Decimal
    prezzo: Decimal
    codice: str = ""
    fonte: str = ""

    @property
    def importo(self) -> Decimal:
        """Cinque decimali: si arrotonda al centesimo solo il prezzo finale."""
        p = self.prezzo / 100 if self.um.strip() == "%" else self.prezzo
        return (self.quantita * p).quantize(_FINO, ROUND_HALF_UP)


def calcola(righe: list[Riga], spese: Decimal | None, utile: Decimal | None, decimali: int = 2, sicurezza: bool = False) -> dict[str, Any]:
    """Tutti i passaggi del prezzo. `sicurezza`: voce dei costi della sicurezza, senza utile."""
    if not righe:
        raise AnalisiNonValida("Aggiungi almeno una riga di costo")
    if spese is None:
        raise AnalisiNonValida("Indica la percentuale delle spese generali: è quella del prezzario di riferimento (fra 13 e 17%)")
    if utile is None and not sicurezza:
        raise AnalisiNonValida("Indica la percentuale dell'utile d'impresa")
    utile = ZERO if sicurezza else utile
    for nome, v in (("spese generali", spese), ("utile", utile)):
        if not 0 <= v <= 100:
            raise AnalisiNonValida(f"La percentuale di {nome} deve stare fra 0 e 100")
    for n, r in enumerate(righe, 1):
        if r.tipo not in TIPI:
            raise AnalisiNonValida(f"Riga {n}: tipo di costo non previsto")
        if abs(r.quantita) >= 10**9 or abs(r.prezzo) >= 10**9:
            raise AnalisiNonValida(f"Riga {n}: valore fuori misura")
    parti = {t: somma(r.importo for r in righe if r.tipo == t) for t in TIPI}
    costo = somma(parti.values())
    if costo <= 0:
        raise AnalisiNonValida("Il costo tecnico deve essere maggiore di zero")
    sg = (costo * spese / 100).quantize(_FINO, ROUND_HALF_UP)
    ut = ((costo + sg) * utile / 100).quantize(_FINO, ROUND_HALF_UP)
    intero = costo + sg + ut
    prezzo = intero.quantize(Decimal(1).scaleb(-decimali), ROUND_HALF_UP)
    if prezzo <= 0:
        raise AnalisiNonValida("Il prezzo arrotondato è zero: usa più decimali")

    def quota(v: Decimal, base: Decimal) -> Decimal:
        return (v * 100 / base).quantize(Decimal("0.001"), ROUND_HALF_UP)

    avvisi = []
    if not SPESE_MINIME <= spese <= SPESE_MASSIME:
        avvisi.append("Spese generali fuori dall'intervallo 13-17% dell'allegato I.14")
    if not sicurezza and utile != UTILE:
        avvisi.append("Utile diverso dal 10% dell'allegato I.14")
    if not parti[MANODOPERA]:
        avvisi.append("Nessuna riga di manodopera: l'incidenza della manodopera è zero")
    return {
        "parti": parti, "costo": costo, "spese_percento": spese, "spese": sg, "utile_percento": utile, "utile": ut, "intero": intero,
        "prezzo": prezzo, "arrotondamento": prezzo - intero, "decimali": decimali, "di_sicurezza": sicurezza,
        # quota del prezzo finale: per l'importo × incidenza = costo della manodopera
        "manodopera": quota(parti[MANODOPERA], prezzo), "materiali": quota(parti[MATERIALI], prezzo),
        "attrezzature": quota(parti[NOLI] + parti[TRASPORTI], prezzo), "manodopera_su_costo": quota(parti[MANODOPERA], costo), "avvisi": avvisi,
    }  # fmt: skip
