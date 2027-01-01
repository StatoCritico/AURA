"""Contratto fra lo scadenzario e i moduli che hanno scadenze (31/12/2026).

Ogni modulo in [FONTI] ha una funzione asincrona `scadenze(sessione, dbd, ente_id, entro) -> list[Scadenza]`: legge e basta, senza IA e
senza chiamate di rete; comprende le scadenze già passate e non ancora risolte. `sessione` è il database di AURA, `dbd` quello
dei dati dell'ente (db_dati). Il permesso lo applica lo scadenzario: una riga si vede con «Mostra» sulla sua [Scadenza.voce].
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Scadenza:
    fonte: str  # modulo: "garanzie", "subappalti", ...
    chiave: str  # stabile fra una lettura e l'altra e unica nella fonte: "garanzia:12:scadenza"
    data: date
    titolo: str  # "Polizza definitiva in scadenza"
    voce: str  # scheda che la risolve e che dà il permesso: "contratti.garanzie"
    oggetto: str = ""  # contratto, sede, richiesta...
    dettaglio: str = ""
    percorso: tuple[str, ...] = ()  # etichette delle schede per common.collegamenti.pagina
    id: int | str | None = None  # riga da aprire
    contratto_id: int | None = None
    sede_id: int | None = None
    responsabile: str | None = None  # e-mail, se il modulo la conosce (es. il RUP)
    peso: str = "normale"  # "alto" se passata la data scatta un effetto di legge o si perde una tutela


FONTI: dict[str, str] = {
    "garanzie": "common.garanzie.scadenze",
    "subappalti": "common.subappalti.scadenze",
    "finanziamenti": "common.finanziamenti.scadenze",
    "accesso_atti": "common.accesso_atti.scadenze",
    "esecuzione": "common.esecuzione.scadenzario",
    # i moduli che c'erano già si leggono da common/scadenzario/esistenti.py
}
