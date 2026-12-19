"""Contratti collettivi nazionali di lavoro (CCNL) dall'Archivio del CNEL e assistenza nella scelta del CCNL
degli affidamenti (20/12/2026).

- `suggerisci(testo, natura, cpv=None, limite=5, sessione=None, *, contesto=None, llm=None)` (asincrona):
  4-5 proposte con motivo (common/ccnl/assistenza.py): CCNL indicato nel preventivo, attività ATECO
  dell'oggetto, CPV e natura, CCNL leader;
- `valida(codice) -> InfoCcnl | None` (sincrona, sulla copia in memoria; accetta anche "NA" = non
  applicabile, che restituisce None: usare `NON_APPLICABILE`);
- elenco in memoria e seme: common/ccnl/elenco.py; aggiornamento dal CNEL e dai file caricati:
  common/ccnl/aggiornamento.py (job del worker: worker/src/ccnl.py; API: api/src/routers/ccnl.py).

Natura della prestazione (modulo RUP): "lavori", "servizi", "servizi_intellettuali", "fornitura",
"fornitura_posa" o None (come common/cpv).

Unificare i motori (nota per l'integrazione): common/cpv/ricerca.py e questo pacchetto usano la stessa
normalizzazione delle parole (minuscole, senza accenti, radice leggera) e lo stesso BM25, scritti due
volte per lavorare su rami separati. Il punto comune naturale è un modulo `common/suggerimenti/` con
`testo.py` (parole, radici, bigrammi, parole vuote), un indice BM25 generico su documenti {chiave: testo}
e lo schema del riordino con il modello (rosa di candidati → scelte con motivo, codici fuori dalla rosa
scartati, contesto_ia). Restano propri del CCNL le regole (natura/CPV/parole → divisioni ATECO) e il
riconoscimento nel preventivo; del CPV l'albero, la proponibilità e la diversificazione.
"""

from __future__ import annotations

from common.ccnl.assistenza import SuggerimentoCcnl, riconosci, suggerisci
from common.ccnl.elenco import InfoCcnl, corrente
from common.ccnl.settori import ETICHETTA_NON_APPLICABILE, NATURE, NON_APPLICABILE


def valida(codice: str | None) -> InfoCcnl | None:
    """La voce del CCNL con quel codice CNEL (None se non c'è nell'elenco in memoria)."""
    return corrente().voce(codice)


def info(codice: str | None) -> InfoCcnl | None:
    return valida(codice)


__all__ = ["ETICHETTA_NON_APPLICABILE", "NATURE", "NON_APPLICABILE", "InfoCcnl", "SuggerimentoCcnl", "info",
           "riconosci", "suggerisci", "valida"]
