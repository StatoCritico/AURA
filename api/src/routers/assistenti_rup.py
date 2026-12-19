"""Contratti → Assistenti: assistenti al RUP dei contratti (decisione dell'utente del 19/12/2026,
progettazione/aura_rup.md, regole in common/contratti/assistenti.py).

- GET `/api/v1/contratti/assistenti`: le associazioni contratto-assistente dei contratti di cui
  l'utente è RUP (l'amministratore: di tutti i contratti), i contratti in cui lui stesso è
  assistente (sola lettura), i contratti e i RUP attivi per le due caselle a discesa;
- PUT `/api/v1/contratti/assistenti/<id>` {assistente_email}: crea, cambia o conferma
  l'assistente del contratto;
- DELETE `/api/v1/contratti/assistenti/<id>`: toglie l'associazione.

Permessi: scheda `contratti.assistenti` della matrice dei gruppi («Mostra» per vedere, «Usa» per
scrivere) e, lato server, solo il RUP del contratto (e-mail senza maiuscole) o l'amministratore
(ruolo ADMIN, decisione dell'utente del 19/12/2026 delle 00:10). Ogni scrittura va nell'audit
(`contratti.assistenti`) con chi l'ha fatta e se era amministratore.
"""

from __future__ import annotations

from http import HTTPStatus

from common import atti_aura as aa
from common.contratti import assistenti as A
from common.nocobase import scrittura
from common.nocobase.modelli import Contratto
from flask import Blueprint
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import DBAPIError

from deps import audit, autenticato, db, db_nocobase, richiede_ente_nocobase, utente
from web import ErroreApi, corpo

try:  # matrice dei permessi per voce del menu
    from auth.gruppi import richiede_voce as _richiede_voce
except ImportError:  # pragma: no cover
    _richiede_voce = None

bp = Blueprint("contratti_assistenti", __name__, url_prefix="/api/v1/contratti")

VOCE = "contratti.assistenti"


def protetto(livello: str):
    def decoratore(vista):
        if _richiede_voce is not None:
            vista = _richiede_voce(VOCE, livello)(vista)
        return autenticato(modulo=None)(vista)

    return decoratore


def _nb():
    richiede_ente_nocobase()
    return db_nocobase()


def _admin() -> bool:
    return utente().ha_ruolo("ADMIN")


async def _io(dbn) -> dict | None:
    """Il RUP della tabella `rup` che è l'utente (come in I miei atti), None se non c'è."""
    u = utente()
    return aa.rup_dell_utente(u.email, u.username, await aa.elenco_rup(dbn))


async def _richiede_colonna(dbn) -> None:
    if not await A.disponibile(dbn):
        raise ErroreApi(HTTPStatus.CONFLICT, A.NON_DISPONIBILE)


@bp.get("/assistenti")
@protetto("mostra")
async def elenco():
    dbn = _nb()
    admin = _admin()
    io = await _io(dbn)
    if not await A.disponibile(dbn):
        return {"disponibile": False, "messaggio": A.NON_DISPONIBILE, "admin": admin, "io": io,
                "associazioni": [], "come_assistente": [], "contratti": [], "rup": []}  # fmt: skip
    elenco_rup = await aa.elenco_rup(dbn)
    nomi = {A.norm(r["email"]): r["nome"] for r in elenco_rup}
    attivi = await A.rup_attivi(dbn)
    mia = io["email"] if io else None
    # contratti su cui l'utente può associare: i suoi (RUP) o tutti (amministratore)
    if admin:
        scelta = await A.contratti_correnti(dbn)
    elif mia:
        scelta = await A.contratti_correnti(dbn, rup_email=mia)
    else:
        scelta = []
    associazioni = [A.vista(c, attivi, nomi) for c in scelta if getattr(c, A.COLONNA, None)]
    come = [A.vista(c, attivi, nomi) for c in await A.contratti_correnti(dbn, assistente_email=mia)] if mia else []
    rup = [{"email": r["email"], "nome": r["nome"]} for r in elenco_rup
           if r["attivo"] and A.norm(r["email"]) != A.norm(mia)]  # fmt: skip
    messaggio = None
    if not admin and not mia:
        messaggio = ("La tua e-mail non è nell'elenco dei RUP: puoi associare un assistente solo ai contratti di cui sei "
                     "RUP. Chiedi all'amministratore di allinearla.")  # fmt: skip
    return {
        "disponibile": True, "admin": admin, "io": io, "messaggio": messaggio,
        "associazioni": associazioni, "come_assistente": come,
        "contratti": [{"id": c.id, "codice": c.codice, "titolo": c.titolo, "rup_email": c.rup_email,
                       "rup": nomi.get(A.norm(c.rup_email)) or c.rup_email,
                       "assistente_email": getattr(c, A.COLONNA, None)} for c in scelta],
        "rup": rup,
    }  # fmt: skip


class AssistenteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assistente_email: str = Field(min_length=3, max_length=255)


async def _contratto_da_associare(dbn, contratto_id: int) -> Contratto:
    await _richiede_colonna(dbn)
    c = await scrittura.leggi(dbn, Contratto, contratto_id, anche_chiusi=False)
    if c is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato (o chiuso)")
    io = await _io(dbn)
    if not A.puo_associare(rup_contratto=c.rup_email, rup_utente=io and io["email"], admin=_admin()):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Solo il RUP del contratto o l'amministratore associano l'assistente al RUP")
    return c


async def _salva(dbn, c: Contratto, azione: str, prima: str | None, dopo: str | None) -> dict:
    io = await _io(dbn)
    audit(db(), utente(), "contratti.assistenti", str(c.id), azione, {
        "codice": c.codice, "assistente_prima": prima, "assistente_dopo": dopo, "rup": c.rup_email,
        "da_amministratore": _admin() and not (io and A.norm(io["email"]) == A.norm(c.rup_email)),
    })  # fmt: skip
    try:
        for s in dict.fromkeys((dbn, db())):
            await s.commit()
    except DBAPIError as e:
        for s in dict.fromkeys((dbn, db())):
            await s.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il database dell'archivio ha rifiutato l'associazione") from e
    c = await scrittura.leggi(dbn, Contratto, c.id)
    await scrittura.ricarica(dbn, c)
    elenco_rup = await aa.elenco_rup(dbn)
    return A.vista(c, await A.rup_attivi(dbn), {A.norm(r["email"]): r["nome"] for r in elenco_rup})


@bp.put("/assistenti/<int:contratto_id>")
@protetto("usa")
async def associa(contratto_id: int):
    """Crea, cambia o conferma (stesso assistente) l'assistente al RUP del contratto."""
    dbn = _nb()
    c = await _contratto_da_associare(dbn, contratto_id)
    dati = corpo(AssistenteIn)
    attivi = await A.rup_attivi(dbn)
    motivi = A.motivi_assistente(rup_contratto=c.rup_email, assistente=dati.assistente_email, attivi=attivi)
    if motivi:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "; ".join(motivi))
    nuovo = attivi[A.norm(dati.assistente_email)].email.strip()  # come nella tabella rup
    prima = getattr(c, A.COLONNA, None)
    azione = "CONFERMA" if A.norm(prima) == A.norm(nuovo) else ("CAMBIA" if prima else "ASSOCIA")
    await A.imposta(dbn, c, nuovo, utente().username)
    return await _salva(dbn, c, azione, prima, nuovo)


@bp.delete("/assistenti/<int:contratto_id>")
@protetto("usa")
async def togli(contratto_id: int):
    dbn = _nb()
    c = await _contratto_da_associare(dbn, contratto_id)
    prima = getattr(c, A.COLONNA, None)
    if not prima:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il contratto non ha un assistente al RUP")
    await A.imposta(dbn, c, None, utente().username)
    return await _salva(dbn, c, "TOGLIE", prima, None)
