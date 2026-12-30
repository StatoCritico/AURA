"""Le procedure che l'utente della richiesta può vedere: predefinite, proprie e condivise, con i permessi delle voci del menu.
Usata dal router delle macro e dall'assistente (macro_assistente.py), dentro una vista già autenticata.

Ogni voce principale ha la sua riga «Macro» nei permessi (`patrimonio.macro`, common/gruppi.py): «inattivo» = in quella voce niente procedure;
«mostra» = solo quelle di sola lettura (`permesso mostra`); «usa» = tutte. Una procedura su pagine di voci diverse si vede se una delle sue voci lo
permette. AURA-Home non ha permessi: una procedura che sta solo lì si vede con almeno una riga «Macro» attiva; se ha anche altre pagine contano le righe
delle loro voci. `strumenti.macro` vale per le procedure di Strumenti e per le macro proprie («usa» per scriverle ed eseguirle). Oltre alla riga
«Macro» serve almeno «mostra» su una delle pagine per vederla e il suo `permesso` per avviarla, con quelli delle rotte che
chiama (macro_permessi.py). `gruppi` nell'intestazione la mostra solo a chi è in quei gruppi, e ad Admin. È un aiuto per non proporre ciò che finirebbe in un rifiuto: il controllo vero lo fa ogni rotta, a ogni passo. Una predefinita senza pagine è interna: si può solo
chiamare da un'altra con `chiama`."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from flask import current_app, g
from sqlalchemy import or_, select

import macro_catalogo
from auth.gruppi import nei_gruppi
from common import gruppi as G
from common.macro import procedure as P
from common.macro.errori import ErroreSintassi
from common.macro.modelli import MacroProcedura
from common.macro.sintassi import Procedura, analizza
from common.models import Ruolo
from deps import db, ente, ente_id, utente
from macro_permessi import che_cosa_manca

VOCE = "strumenti.macro"
PREDEFINITA, MIA, CONDIVISA = "predefinita", "mia", "condivisa"
SOLO_CONSULTAZIONE = "Serve il permesso «Usa» sulla pagina: il tuo gruppo ha solo la consultazione"


@dataclass(frozen=True)
class Voce:
    procedura: Procedura
    sorgente: str
    origine: str
    eseguibile: bool
    motivo: str | None

    def dati(self, completa: bool = False) -> dict[str, Any]:
        """`Procedura` del contratto; [completa]: anche il testo e i passi raccontati."""
        catalogo = macro_catalogo.catalogo(current_app)
        d = {**_descritta(self.sorgente, catalogo), "origine": self.origine, "eseguibile": self.eseguibile, "motivo": self.motivo}
        if completa:
            d |= {"sorgente": self.sorgente, "passi": P.passi(self.procedura, catalogo), "operazioni": P.operazioni(self.procedura, catalogo)}
        return d


@lru_cache(maxsize=2000)
def _descritta(sorgente: str, catalogo: Any) -> dict[str, Any]:
    return P.descrivi(letta(sorgente), catalogo)


@lru_cache(maxsize=2000)
def letta(sorgente: str) -> Procedura:
    return analizza(sorgente)[0]


async def permessi() -> dict[str, str]:
    """Permesso dell'utente su ogni voce del menu, letto una volta per richiesta."""
    if "macro_permessi" not in g:
        if Ruolo.ADMIN in (utente().ruoli or []):
            g.macro_permessi = dict.fromkeys(G.VOCI, G.USA)
        else:
            _, g.macro_permessi = await G.voci_utente(db(), utente())
    return g.macro_permessi


def _piu_ampia(voci: dict[str, str], righe: Collection[str] = tuple(G.MACRO.values())) -> str:
    return G.piu_ampio(voci.get(k, G.INATTIVO) for k in righe)


def _accesso(p: Procedura, voci: dict[str, str]) -> tuple[bool, bool]:
    """(si vede, si avvia). La pagina e la riga «Macro» devono bastare per la stessa voce; AURA-Home è di tutti e non limita nessuno."""
    righe = [r for pagina in p.pagine if (r := P.riga_macro(pagina))]
    vede = avvia = False
    for pagina in p.pagine:
        riga = P.riga_macro(pagina)
        macro = voci.get(riga, G.INATTIVO) if riga else _piu_ampia(voci, righe) if righe else _piu_ampia(voci)
        if G.basta(macro, p.permesso):
            livello = voci.get(P.voce_di(pagina), G.INATTIVO) if riga else G.USA
            vede, avvia = vede or G.basta(livello, G.MOSTRA), avvia or G.basta(livello, p.permesso)
    return vede, avvia


async def attive_in(pagina: str | None) -> bool:
    """Nella voce di questa pagina le procedure ci sono: la sua riga «Macro» non è «Inattivo» (AURA-Home, o nessuna pagina: almeno una)."""
    voci = await permessi()
    riga = P.riga_macro(pagina) if pagina else None
    return (voci.get(riga, G.INATTIVO) if riga else _piu_ampia(voci)) != G.INATTIVO


async def _del_gruppo(p: Procedura) -> bool:
    """La regola `gruppi` dell'intestazione: vuota, o l'utente è in uno di quei gruppi (Admin sempre)."""
    if not p.gruppi:
        return True
    if "macro_gruppi" not in g:
        g.macro_gruppi = {}
    chiave = frozenset(p.gruppi)
    if chiave not in g.macro_gruppi:
        g.macro_gruppi[chiave] = await nei_gruppi(chiave)
    return g.macro_gruppi[chiave]


def prepara(app: Any) -> None:
    """Legge in anticipo catalogo e procedure predefinite (restano in memoria): la prima apertura del riquadro non aspetta."""
    c = macro_catalogo.catalogo(app)
    for x in P.predefinite().values():
        che_cosa_manca(app, c, x.sorgente, {}, [], lambda _: False)


async def visibili() -> list[Voce]:
    """Le procedure per l'utente della richiesta, in tutte le pagine: prima le predefinite, poi le condivise, poi le sue."""
    voci = await permessi()
    if _piu_ampia(voci) == G.INATTIVO:
        return []
    proprie = voci.get(VOCE, G.INATTIVO)
    uscita = []

    async def aggiungi(p: Procedura, sorgente: str, origine: str) -> None:
        vede, avvia = _accesso(p, voci)
        if origine == MIA:  # le proprie: conta solo Strumenti → Macro; le rotte chiamate controllano da sole
            vede, avvia = G.basta(proprie, G.MOSTRA), G.basta(proprie, G.USA)
        elif vede:
            vede = await _del_gruppo(p)
        if vede:
            motivo = SOLO_CONSULTAZIONE
            if avvia and origine != MIA:
                motivo = che_cosa_manca(current_app._get_current_object(), macro_catalogo.catalogo(current_app), sorgente, voci, utente().ruoli or [],
                                        ente().modulo_attivo)  # fmt: skip
                avvia = motivo is None
            uscita.append(Voce(p, sorgente, origine, avvia, None if avvia else motivo))

    for x in P.predefinite().values():
        await aggiungi(x.procedura, x.sorgente, PREDEFINITA)
    righe = (await db().scalars(
        select(MacroProcedura).where(MacroProcedura.ente_id == ente_id(), or_(MacroProcedura.user_id == utente().id, MacroProcedura.condivisa.is_(True)))
        .order_by(MacroProcedura.condivisa.desc(), MacroProcedura.titolo, MacroProcedura.codice))).all()  # fmt: skip
    for r in righe:
        try:
            p = letta(r.sorgente)
        except ErroreSintassi:  # scritta con una versione precedente del linguaggio
            continue
        await aggiungi(p, r.sorgente, CONDIVISA if r.condivisa else MIA)
    return uscita


async def trova(codice: str) -> Voce | None:
    """La procedura con questo codice (i codici non si ripetono: si controlla al salvataggio)."""
    return next((v for v in await visibili() if v.procedura.codice == codice), None)


async def sorgente_da_chiamare(codice: str) -> str | None:
    """Il testo per `chiama`: una predefinita (anche interna) o una visibile all'utente."""
    if (p := P.predefinite().get(codice)) is not None:
        return p.sorgente if await _del_gruppo(p.procedura) else None
    v = await trova(codice)
    return v.sorgente if v else None
