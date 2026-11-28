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
nulla. Il ruolo ADMIN passa sempre. Come `deps.autenticato`, imposta l'utente della richiesta
(`deps.utente()`) e, se indicato, controlla il modulo di atti-pa abilitato per l'ente.
"""

from __future__ import annotations

import logging
from functools import wraps
from http import HTTPStatus

from flask import g

from deps import autenticato, db
from web import ErroreApi
from common import gruppi as G

log = logging.getLogger("atti_api.auth")


def richiede_voce(voce: str, livello: str = G.USA, modulo: str | None = None):
    if voce not in G.VOCI:
        raise ValueError(f"Voce del menu sconosciuta: {voce}")
    if livello not in (G.USA, G.MOSTRA):
        raise ValueError("Il livello richiesto è 'usa' o 'mostra'")

    def decoratore(vista):
        @wraps(vista)
        async def controllata(*args, **kwargs):
            permesso = await G.permesso_utente(db(), g.utente, voce)
            if not G.basta(permesso, livello):
                log.debug("Utente %s: voce %s %s, richiesto %s", g.utente.username, voce, permesso, livello)
                raise ErroreApi(HTTPStatus.FORBIDDEN, "Funzione non disponibile per il tuo gruppo")
            return await vista(*args, **kwargs)

        return autenticato(modulo=modulo)(controllata)

    return decoratore


async def permesso(voce: str) -> str:
    """Permesso dell'utente della richiesta sulla voce (dentro una vista già autenticata)."""
    return await G.permesso_utente(db(), g.utente, voce)
