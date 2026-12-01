"""Permessi delle voci del menu per i router dell'API (AURA).

Uso nei router degli altri moduli:

    from auth.gruppi import richiede_voce

    @bp.get("/contratti")
    @richiede_voce("contratti", "mostra")   # consultazione
    async def elenco(): ...

    @bp.post("/contratti")
    @richiede_voce("contratti", "usa")      # modifica
    async def crea(): ...

`mostra` è soddisfatto da mostra e usa; `usa` solo da usa; una voce `inattivo` non apre
nulla. Il ruolo ADMIN passa sempre. La voce può essere principale (`contratti`: vale il
permesso più ampio fra le sue schede) o una scheda (`contratti.operatori`); con [scheda] la
scheda si ricava dalla richiesta (es. dalla tabella nel percorso): se la funzione restituisce
None o una scheda che non c'è, vale la voce principale. Come `deps.autenticato`, imposta l'utente della richiesta
(`deps.utente()`) e, se indicato, controlla il modulo di atti-pa abilitato per l'ente.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import wraps
from http import HTTPStatus
from typing import Any

from flask import g

from deps import autenticato, db
from web import ErroreApi
from common import gruppi as G

log = logging.getLogger("atti_api.auth")


def richiede_voce(
    voce: str,
    livello: str = G.USA,
    modulo: str | None = None,
    scheda: Callable[[dict[str, Any]], str | None] | None = None,
):
    if voce not in G.VOCI:
        raise ValueError(f"Voce del menu sconosciuta: {voce}")
    if livello not in (G.USA, G.MOSTRA):
        raise ValueError("Il livello richiesto è 'usa' o 'mostra'")

    def decoratore(vista):
        @wraps(vista)
        async def controllata(*args, **kwargs):
            chiave = voce
            if scheda is not None and (s := scheda(kwargs)) and f"{voce}.{s}" in G.VOCI:
                chiave = f"{voce}.{s}"
            permesso = await G.permesso_utente(db(), g.utente, chiave)
            if not G.basta(permesso, livello):
                log.debug("Utente %s: voce %s %s, richiesto %s", g.utente.username, chiave, permesso, livello)
                raise ErroreApi(HTTPStatus.FORBIDDEN, "Funzione non disponibile per il tuo gruppo")
            return await vista(*args, **kwargs)

        return autenticato(modulo=modulo)(controllata)

    return decoratore


async def permesso(voce: str) -> str:
    """Permesso dell'utente della richiesta sulla voce (dentro una vista già autenticata)."""
    return await G.permesso_utente(db(), g.utente, voce)
