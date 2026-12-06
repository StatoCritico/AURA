"""Calcoli deterministici di supporto (AURA, progettazione/aura_mcp.md, funzione B4 della relazione
«Funzioni di BetterCallClaude Italia utili ad AURA – rev. 2»).

Nessun LLM, regole fisse e dichiarate. Ogni risultato ha la stessa forma ([risultato]):
valore, formula, parametri usati con la loro fonte, versione del modello di calcolo e l'avvertenza
sempre presente («calcolo di supporto: verificare»). L'idea viene da
`legal-persona-ita_compute_deadlines` di BetterCallClaude Italia (AGPL-3.0): qui il codice è
scritto da capo, per i termini amministrativi e i calcoli dell'Ufficio tecnico.

- [festivita]: festività nazionali italiane (con Pasquetta e, dal 2026, il 4 ottobre);
- [termini]: scadenza di un termine a giorni naturali o lavorativi;
- [revisione_prezzi]: revisione prezzi dell'art. 60 del D.Lgs. 36/2023;
- [energia]: ripartizione di una serie di consumi nelle fasce ARERA F1, F2, F3;
- [conversioni]: conversioni con il coefficiente passato come parametro (gas: Smc → kWh).
"""

from __future__ import annotations

from typing import Any

AVVERTENZA = ("Calcolo di supporto: verificare. Il risultato applica regole fisse e i parametri indicati; "
              "non sostituisce la valutazione del responsabile del procedimento.")


class ErroreCalcolo(ValueError):
    """Parametri non validi: il messaggio dice quale e perché."""


def parametro(nome: str, valore: Any, fonte: str) -> dict[str, Any]:
    return {"nome": nome, "valore": valore, "fonte": fonte}


def risultato(valore: Any, formula: str, parametri: list[dict[str, Any]], versione: str,
              dettagli: dict[str, Any] | None = None, avvertenze: list[str] | None = None) -> dict[str, Any]:
    """Forma comune dei risultati: l'avvertenza c'è sempre, le altre si aggiungono."""
    uscita: dict[str, Any] = {
        "valore": valore,
        "formula": formula,
        "parametri": parametri,
        "versione_modello": versione,
        "avvertenza": AVVERTENZA,
    }
    if dettagli:
        uscita["dettagli"] = dettagli
    if avvertenze:
        uscita["altre_avvertenze"] = avvertenze
    return uscita
