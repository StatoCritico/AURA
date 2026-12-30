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

«Mostra» è la sola consultazione (decisione dell'utente dell'1/12/2026, in tutte le schede):
si legge, si filtra e si cerca, ma non si modifica né si esporta niente. Per i router che hanno
già un loro decoratore di accesso (ruoli interni di atti-pa, moduli dell'ente) c'è
[controlla_voce], da mettere SOTTO quel decoratore (l'utente è già impostato), o [con_voce] che
li compone:

    redattore_atti = con_voce(redattore, "atti.miei_atti")   # GET come prima, il resto `usa`

    @bp.get("/<id>/documento")
    @redattore
    @controlla_voce("atti.miei_atti", "usa")                   # un'esportazione: `usa`
    async def documento(id): ...
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection
from functools import wraps
from http import HTTPStatus
from typing import Any

from flask import g, request

from deps import autenticato, db
from web import ErroreApi
from common import gruppi as G
from common.models import Gruppo, Ruolo

log = logging.getLogger("atti_api.auth")


# messaggio delle scritture e delle esportazioni rifiutate a chi ha solo «Mostra» (lo stesso
# suggerimento dei pulsanti disattivati nell'app)
SOLO_CONSULTAZIONE = "Solo consultazione: permesso Mostra"
NON_DISPONIBILE = "Funzione non disponibile per il tuo gruppo"
# metodi di sola lettura: con [controlla_voce] senza livello restano come prima
LETTURE = ("GET", "HEAD", "OPTIONS")


async def verifica_voce(chiavi: str | tuple[str, ...], livello: str) -> None:
    """Errore 403 se l'utente della richiesta non ha [livello] su nessuna delle [chiavi]."""
    chiavi = (chiavi,) if isinstance(chiavi, str) else chiavi
    permessi = []
    # con più alternative i permessi si leggono una volta sola
    voci = (await G.voci_utente(db(), g.utente))[1] if len(chiavi) > 1 and Ruolo.ADMIN not in (g.utente.ruoli or []) else None
    for chiave in chiavi:
        permesso = voci.get(chiave, G.INATTIVO) if voci is not None else await G.permesso_utente(db(), g.utente, chiave)
        if G.basta(permesso, livello):
            return
        permessi.append(permesso)
    log.debug("Utente %s: voci %s %s, richiesto %s", g.utente.username, chiavi, permessi, livello)
    sola_lettura = livello == G.USA and G.MOSTRA in permessi
    raise ErroreApi(HTTPStatus.FORBIDDEN, SOLO_CONSULTAZIONE if sola_lettura else NON_DISPONIBILE)


async def nei_gruppi(codici: Collection[str]) -> bool:
    """L'utente della richiesta è Admin o in uno dei gruppi con questi codici: per ciò che spetta a un gruppo e non a un permesso."""
    if Ruolo.ADMIN in (g.utente.ruoli or []):
        return True
    gruppo = await db().get(Gruppo, g.utente.gruppo_id) if g.utente.gruppo_id else None
    return gruppo is not None and gruppo.codice in codici


def _chiavi(voce: str | tuple[str, ...], scheda, kwargs: dict[str, Any]) -> tuple[str, ...]:
    """Le voci da controllare: [voce] (una o più alternative) o, con [scheda], la scheda della
    richiesta (suffisso della voce, es. "operatori", o chiave intera, es. "atti.controllo")."""
    if scheda is not None and (s := scheda(kwargs)):
        if isinstance(s, tuple):
            return tuple(k for k in s if k in G.VOCI) or ((voce,) if isinstance(voce, str) else voce)
        chiave = s if "." in s else f"{voce}.{s}" if isinstance(voce, str) else s
        if chiave in G.VOCI:
            return (chiave,)
    return (voce,) if isinstance(voce, str) else voce


def controlla_voce(
    voce: str | tuple[str, ...],
    livello: str | None = None,
    scheda: Callable[[dict[str, Any]], str | tuple[str, ...] | None] | None = None,
):
    """Controllo del permesso del gruppo su [voce] dentro una vista già autenticata (va sotto il
    decoratore di accesso del router). [livello] None: le letture (GET) restano come prima, gli
    altri metodi chiedono `usa`; "usa" anche per le letture che sono esportazioni o scaricamenti.
    [voce] può essere una tupla di alternative (basta una). Il ruolo ADMIN passa sempre."""
    for v in (voce,) if isinstance(voce, str) else voce:
        if v not in G.VOCI:
            raise ValueError(f"Voce del menu sconosciuta: {v}")
    if livello not in (None, G.USA, G.MOSTRA):
        raise ValueError("Il livello richiesto è 'usa', 'mostra' o None")

    def decoratore(vista):
        @wraps(vista)
        async def controllata(*args, **kwargs):
            richiesto = livello or (None if request.method in LETTURE else G.USA)
            if richiesto is not None:
                await verifica_voce(_chiavi(voce, scheda, kwargs), richiesto)
            return await vista(*args, **kwargs)

        return controllata

    return decoratore


def con_voce(
    accesso: Callable,
    voce: str | tuple[str, ...],
    livello: str | None = None,
    scheda: Callable[[dict[str, Any]], str | tuple[str, ...] | None] | None = None,
):
    """Il decoratore di accesso [accesso] (es. `deps.redattore`) seguito da [controlla_voce]."""
    controllo = controlla_voce(voce, livello, scheda)
    return lambda vista: accesso(controllo(vista))


def richiede_voce(
    voce: str | tuple[str, ...],
    livello: str = G.USA,
    modulo: str | None = None,
    scheda: Callable[[dict[str, Any]], str | None] | None = None,
):
    for v in (voce,) if isinstance(voce, str) else voce:  # una tupla: basta il permesso su una delle voci
        if v not in G.VOCI:
            raise ValueError(f"Voce del menu sconosciuta: {v}")
    if livello not in (G.USA, G.MOSTRA):
        raise ValueError("Il livello richiesto è 'usa' o 'mostra'")

    def decoratore(vista):
        @wraps(vista)
        async def controllata(*args, **kwargs):
            await verifica_voce(_chiavi(voce, scheda, kwargs), livello)
            return await vista(*args, **kwargs)

        return autenticato(modulo=modulo)(controllata)

    return decoratore


async def permesso(voce: str) -> str:
    """Permesso dell'utente della richiesta sulla voce (dentro una vista già autenticata)."""
    return await G.permesso_utente(db(), g.utente, voce)
