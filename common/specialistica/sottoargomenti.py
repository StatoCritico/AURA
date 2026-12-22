"""Sottoargomenti dell'assistente specialistico (es. Sicurezza → Cantieri, Energia → Incentivi).

L'elenco sta in `specialistica/argomenti.yaml` del pacchetto e, dopo l'importazione, in
`spec_argomenti.sottoargomenti` (migrazione 0138):

    [{"codice": "cantieri", "nome": "Cantieri", "parole": ["cantier", "ponteggi"], "sempre": ["dlgs-2008-81"]}]

Una fonte appartiene a un sottoargomento se una delle `parole` (senza accenti, all'inizio di una
parola) è negli estremi, nel titolo, nel nome breve, nelle etichette o
nelle cartelle di TecnoDB: la regola vale così anche per le
novità del giro notturno, per le fonti aggiunte a mano e per i documenti dell'ente, senza classificarle
una per una. `sempre`: chiavi delle norme di base dell'argomento, usate con ogni sottoargomento.
Una fonte può stare in più sottoargomenti o in nessuno (allora si trova con «Tutto l'argomento»)."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from common.ricerca import normalizza
from common.specialistica import modelli as M


def elenco(a: M.SpecArgomento) -> list[dict[str, Any]]:
    """I sottoargomenti dell'argomento, nell'ordine del pacchetto (vuoto: elenchi senza sottoargomenti)."""
    return [s for s in (a.sottoargomenti or []) if isinstance(s, dict) and s.get("codice")]


def trova(a: M.SpecArgomento, codice: str | None) -> dict[str, Any] | None:
    return next((s for s in elenco(a) if s["codice"] == codice), None) if codice else None


def pubblico(a: M.SpecArgomento) -> list[dict[str, str]]:
    """Codice e nome, per l'interfaccia e per gli strumenti MCP."""
    return [{"codice": s["codice"], "nome": s.get("nome") or s["codice"]} for s in elenco(a)]


@lru_cache(maxsize=500)
def _espressione(parole: tuple[str, ...]) -> re.Pattern[str] | None:
    scelte = []
    for p in (normalizza(x).strip() for x in parole):
        if p:  # le sigle (fino a 4 lettere) solo come parola intera: «aia» non deve trovare «aiazzone»
            scelte.append(re.escape(p) + (r"(?![a-z0-9])" if len(p) <= 4 else ""))
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(scelte) + ")") if scelte else None


def testo_fonte(f: Any) -> str:
    # cartelle di TecnoDB senza la prima (l'argomento) e senza il nome del file
    cartelle = " ".join(p for x in (getattr(f, "tecnodb", None) or []) for p in str(x).split("/")[1:-1])
    etichette = " ".join(f.etichette or []).replace("_", " ")
    return normalizza(" ".join(x for x in (f.estremi, f.titolo, getattr(f, "breve", None), etichette, cartelle) if x))


def appartiene(f: Any, sotto: dict[str, Any]) -> bool:
    if f.chiave in (sotto.get("sempre") or []):
        return True
    r = _espressione(tuple(sotto.get("parole") or []))
    return bool(r and r.search(testo_fonte(f)))
