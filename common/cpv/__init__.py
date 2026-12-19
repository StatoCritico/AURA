"""Vocabolario comune per gli appalti pubblici (CPV) e assistenza nella scelta del codice (20/12/2026).

- `suggerisci(testo, natura, limite=5, sessione=None, *, contesto=None, llm=None)` (asincrona): 4-5
  codici proponibili con percorso, punteggio, motivo e parole trovate (common/cpv/assistenza.py);
- `valida(codice) -> InfoCpv | None`, `proponibile(codice) -> bool`, `info(codice)` (sincrone, sulla
  copia in memoria del vocabolario: common/cpv/vocabolario.py);
- struttura dei codici, natura, cifra di controllo: common/cpv/codici.py;
- aggiornamento dal seme incluso, dal seme pubblicato nel repository di AURA (controllo mensile) e dal
  file di TED (lo SPARQL dell'Ufficio delle pubblicazioni UE serve solo a rigenerare il seme):
  common/cpv/aggiornamento.py (job del worker: worker/src/cpv.py; API: api/src/routers/cpv.py).

Natura della prestazione (modulo RUP): "lavori", "servizi", "servizi_intellettuali", "fornitura",
"fornitura_posa" o None.
"""

from __future__ import annotations

from common.cpv.assistenza import NATURE, SuggerimentoCpv, suggerisci
from common.cpv.vocabolario import InfoCpv, corrente


def valida(codice: str | None) -> InfoCpv | None:
    """Il codice del vocabolario principale (con o senza cifra di controllo), None se non esiste.
    Un codice ritirato da una versione nuova esiste ancora, con `valido` falso."""
    return corrente().info(codice)


def info(codice: str | None) -> InfoCpv | None:
    return valida(codice)


def proponibile(codice: str | None) -> bool:
    """Vero per un codice valido di livello categoria o sottocategoria (comunicato ANAC 9/5/2023)."""
    i = valida(codice)
    return bool(i and i.proponibile)


__all__ = ["NATURE", "InfoCpv", "SuggerimentoCpv", "info", "proponibile", "suggerisci", "valida"]
