"""Le procedure guidate per l'assistente (Chat AI e bozze delle macro): quelle visibili all'utente della richiesta, lette una volta sola,
con la pagina aperta. Solo lettura: `proponi_procedura` controlla e basta, la procedura la avvia l'utente (progettazione/aura_chat_ai.md)."""

from __future__ import annotations

import re
from typing import Any

import macro_catalogo
import strumenti_mcp as S
from flask import current_app, g
from macro_procedure import Voce, attive_in, visibili

from common.macro import procedure as P
from common.macro import proposte
from common.macro import ricerca as R
from common.macro.sintassi import Procedura
from common.mcp_server.protocollo import ErroreStrumento, Strumento

MAX_TROVATE = 8
MAX_PROPOSTE = 3  # pulsanti sotto una risposta
NEL_PROMPT = (6, 5)  # della pagina aperta, adatte alla domanda


async def procedure() -> dict[str, Voce]:
    """codice -> procedura visibile all'utente. Nella Chat AI aperta in una voce con la riga «Macro» inattiva: nessuna."""
    if "macro_visibili" not in g:
        g.macro_visibili = {v.procedura.codice: v for v in await visibili()} if await attive_in(_pagina()) else {}
    return g.macro_visibili


def imposta_pagina(voce: str | None, sottopagina: str | None = None) -> str | None:
    g.macro_pagina = R.pagina_nota(voce, sottopagina)
    return g.macro_pagina


def _pagina() -> str | None:
    return g.get("macro_pagina")


async def _una(codice: Any) -> Voce:
    note = await procedure()
    codice = str(codice or "").strip().strip("`«»\"'").lower()
    if voce := note.get(codice):
        return voce
    simili = R.cerca(codice.replace(".", " ").replace("_", " "), [v.procedura for v in note.values()], _pagina(), 3)
    raise ErroreStrumento(f"Nessuna procedura con codice «{codice[:80]}»: usa solo i codici letti in AURA"
                          + (f" (forse {', '.join(p.codice for p in simili)})" if simili else ""))  # fmt: skip


async def cerca_procedure(a: dict[str, Any]) -> dict[str, Any]:
    note = await procedure()
    pagina = _pagina()
    alberi = [v.procedura for v in note.values()]
    testo = (a.get("testo") or "").strip()
    trovate = R.cerca(testo, alberi, pagina, MAX_TROVATE)
    if a.get("solo_pagina") and pagina:
        qui = {p.codice for p in P.per_pagina(alberi, pagina, lambda p: p.pagine)}
        trovate = [p for p in trovate if p.codice in qui]
    return {"pagina_aperta": P.nome_pagina(pagina) if pagina else None, "righe_trovate": len(trovate),
            "procedure": [_breve(note[p.codice], pagina) for p in trovate]}  # fmt: skip


def _breve(v: Voce, pagina: str | None) -> dict[str, Any]:
    p = v.procedura
    uscita = {"codice": p.codice, "titolo": proposte.in_riga(p.titolo), "descrizione": proposte.in_riga(p.descrizione, 300),
              "pagine": [P.nome_pagina(x) for x in p.pagine[:4]], "della_pagina_aperta": pagina in p.pagine,
              "domande": [n for n in proposte.domande(p)]}  # fmt: skip
    return uscita if v.eseguibile else {**uscita, "non_si_puo_avviare": v.motivo or "permesso mancante"}


async def procedura(a: dict[str, Any]) -> dict[str, Any]:
    v = await _una(a.get("codice"))
    uscita = proposte.descrivi(v.procedura, macro_catalogo.catalogo(current_app))
    return uscita if v.eseguibile else {**uscita, "non_si_puo_avviare": v.motivo or "permesso mancante"}


async def proponi_procedura(a: dict[str, Any]) -> dict[str, Any]:
    v = await _una(a.get("codice"))
    if not v.eseguibile:
        raise ErroreStrumento(f"«{v.procedura.titolo}» non si può proporre: {v.motivo or 'permesso mancante'}")
    valori, scartati = proposte.controlla_valori(v.procedura, a.get("valori"))
    uscita = {"proposta": proposta(v.procedura, valori), "nota": "Sotto la risposta c'è il pulsante per avviarla: la avvia l'utente, che conferma i valori."}
    return {**uscita, "valori_scartati": scartati} if scartati else uscita


def proposta(p: Procedura, valori: dict[str, Any] | None = None) -> dict[str, Any]:
    """Una voce di `procedure` nella risposta della Chat AI."""
    return {"codice": p.codice, "titolo": p.titolo, "descrizione": p.descrizione, "valori": valori or {}}


async def nominate(testo: str) -> list[dict[str, Any]]:
    """Le procedure che la risposta cita con il codice o con il titolo intero senza averle proposte: un modello piccolo a volte ne parla e si
    dimentica lo strumento. Sono comunque procedure vere, eseguibili dall'utente, e le avvia lui."""
    basso = " ".join(testo.lower().split())
    uscita = []
    for v in (await procedure()).values():
        p = v.procedura
        titolo = " ".join(p.titolo.lower().split())
        posto = min((n for n in (_parola(basso, p.codice), basso.find(titolo) if len(titolo) >= 15 else -1) if n >= 0), default=-1)
        if v.eseguibile and posto >= 0:
            uscita.append((posto, proposta(p)))
    return [x for _, x in sorted(uscita, key=lambda x: x[0])]


def _parola(testo: str, codice: str) -> int:
    """Dove sta il codice, non come pezzo di un codice più lungo."""
    m = re.search(rf"(?<![\w.]){re.escape(codice)}(?!\w|\.\w)", testo)
    return m.start() if m else -1


async def per_prompt(domanda: str) -> str:
    """Le procedure da mettere davanti al modello: quelle della pagina aperta e quelle adatte alla domanda. Così di solito può proporle
    senza cercare, anche con poco contesto."""
    alberi = [v.procedura for v in (await procedure()).values() if v.eseguibile]
    pagina = _pagina()
    qui = P.per_pagina(alberi, pagina, lambda p: p.pagine)[: NEL_PROMPT[0]] if pagina else []
    adatte = [] if R.e_generica(domanda) else [p for p in R.cerca(domanda, alberi, pagina, NEL_PROMPT[1]) if p not in qui]
    pezzi = []
    if qui:
        pezzi.append("Della pagina aperta:\n" + "\n".join(map(proposte.riga, qui)))
    if adatte:
        pezzi.append("Adatte alla domanda:\n" + "\n".join(map(proposte.riga, adatte)))
    return "\n".join(pezzi) or "(nessuna per questa pagina e questa domanda: prova cerca_procedure con altre parole)"


_CODICE = {"type": "string", "maxLength": 120, "description": "Codice della procedura, letto nell'elenco o con cerca_procedure"}
STRUMENTI: list[Strumento] = [
    Strumento("cerca_procedure", "Cerca le procedure guidate",
              "Cerca fra le procedure guidate di AURA (inserimenti, importazioni, controlli, documenti da preparare) quelle adatte a ciò che l'utente "
              "vuole fare. Senza `testo`: quelle della pagina aperta.",
              S._schema({"testo": {"type": "string", "maxLength": 300, "description": "Che cosa vuole fare l'utente, con parole sue"},
                         "solo_pagina": {"type": "boolean", "description": "Solo quelle della pagina aperta"}}), cerca_procedure),
    Strumento("procedura", "Passi di una procedura guidata",
              "I passi, le domande (nome, tipo, scelte) e le conferme di una procedura guidata.", S._schema({"codice": _CODICE}, ("codice",)), procedura),
    Strumento("proponi_procedura", "Proponi una procedura guidata",
              "Mette sotto la risposta il pulsante «Avvia» di una procedura guidata. Non la esegue: la avvia l'utente. In `valori` solo i dati che "
              "l'utente ha già scritto, con il nome della domanda; l'utente li conferma.",
              S._schema({"codice": _CODICE, "valori": {"type": "object", "description": "{nome della domanda: valore}; date AAAA-MM-GG"}}, ("codice",)),
              proponi_procedura),
]  # fmt: skip
