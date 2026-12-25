"""Assistenti al RUP (decisione dell'utente del 19/12/2026, progettazione/aura_rup.md).

«Ogni RUP può associare a ciascuno dei suoi contratti un assistente al RUP, che assume gli stessi
poteri»: colonna `contratti.assistente_rup_email` (migrazione 0116), un solo assistente per
contratto, scelto dall'elenco dei RUP (gli assistenti stanno a loro volta nella tabella `rup`).

Regole (in un solo punto, usate dall'API e da common/atti_aura.py):
- chi associa: il RUP del contratto (e-mail confrontata senza maiuscole) e, per la decisione
  dell'utente del 19/12/2026 delle 00:10, anche l'amministratore (ruolo ADMIN) su qualunque
  contratto; nessun altro (nemmeno gli Amministrativi). Nel generico elenco dei contratti la
  colonna è in sola lettura (PUT /contratti la rifiuta);
- l'assistente deve essere un RUP ATTIVO della tabella `rup` e diverso dal RUP del contratto;
- poteri: [ids_del_rup] con `anche_assistente` conta i contratti di cui l'utente è RUP oppure
  assistente; vale per tutto ciò che in AURA dipende dal «RUP del contratto» come potere (atti
  visibili, apertura, verifiche, eliminazione nelle fasi «RUP» e «Mista», Home, strumenti MCP);
- un assistente tolto o disattivato dall'elenco dei RUP perde i poteri: l'associazione resta
  scritta ma si ignora e la pagina Assistenti la segnala ([avvisi]);
- se il RUP del contratto cambia l'assistente resta (con i poteri), ma l'associazione è «da
  confermare»: `assistente_rup_conferma` conserva l'e-mail del RUP che l'ha fatta o confermata
  e la pagina la segnala finché il nuovo RUP (o l'amministratore) non la conferma o la cambia;
  se il nuovo RUP è proprio l'assistente, l'associazione si toglie (non avrebbe senso);
- NON cambiano: i segnaposto `rup_*` degli atti (sempre del RUP del contratto), l'invio del RUP a
  Bitrix24 e gli avvisi normativi (al RUP del contratto e all'autore dell'atto).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti
from common.dati_ente.modelli import Contratto, Rup

COLONNA = "assistente_rup_email"
COLONNA_CONFERMA = "assistente_rup_conferma"
MIGRAZIONE = "0116_assistenti_rup.sql"
NON_DISPONIBILE = ("La colonna dell'assistente al RUP non c'è ancora nella tabella contratti: "
                   "eseguire la migrazione 0116 (deploy/k8s/sql/0116_assistenti_rup.sql)")  # fmt: skip

AVVISO_NON_ATTIVO = "l'assistente non è un RUP attivo dell'elenco: associazione ignorata (nessun potere)"
AVVISO_DA_CONFERMARE = "il RUP del contratto è cambiato dopo l'associazione: da confermare o cambiare"


def norm(email: str | None) -> str:
    return (email or "").strip().lower()


async def colonne(dbn: AsyncSession | None) -> set[str]:
    """Le colonne dell'assistente presenti nella tabella contratti (vuoto: migrazione non eseguita)."""
    if dbn is None:
        return set()
    try:
        presenti = set(await colonne_presenti(dbn, Contratto))
    except Exception:  # noqa: BLE001 - tabella contratti assente: nessun assistente
        return set()
    return presenti & {COLONNA, COLONNA_CONFERMA}


async def disponibile(dbn: AsyncSession | None) -> bool:
    return COLONNA in await colonne(dbn)


async def rup_attivi(dbn: AsyncSession) -> dict[str, Rup]:
    """RUP attivi della tabella `rup` per e-mail (minuscole)."""
    righe = (await dbn.scalars(await scrittura.seleziona(dbn, Rup))).all()
    return {norm(r.email): r for r in righe if r.email and r.attivo is not False}


async def assistente_attivo(dbn: AsyncSession, email: str | None) -> bool:
    return bool(norm(email)) and norm(email) in await rup_attivi(dbn)


def puo_associare(*, rup_contratto: str | None, rup_utente: str | None, admin: bool) -> bool:
    """Chi crea, cambia o toglie l'assistente di un contratto: il suo RUP o l'amministratore."""
    if admin:
        return True
    return bool(norm(rup_utente)) and norm(rup_utente) == norm(rup_contratto)


def motivi_assistente(*, rup_contratto: str | None, assistente: str | None, attivi: dict[str, Any]) -> list[str]:
    """Perché [assistente] non va bene per il contratto (vuoto: va bene)."""
    motivi = []
    if not norm(assistente):
        motivi.append("scegli l'assistente dall'elenco dei RUP")
    elif norm(assistente) not in attivi:
        motivi.append("l'assistente va scelto tra i RUP attivi dell'elenco")
    elif norm(assistente) == norm(rup_contratto):
        motivi.append("l'assistente non può essere il RUP stesso del contratto")
    return motivi


def avvisi(*, rup_contratto: str | None, assistente: str | None, conferma: str | None, attivi: dict[str, Any]) -> list[str]:
    """Segnalazioni di un'associazione esistente (pagina Assistenti)."""
    if not norm(assistente):
        return []
    out = []
    if norm(assistente) not in attivi:
        out.append(AVVISO_NON_ATTIVO)
    if norm(conferma) and norm(conferma) != norm(rup_contratto):
        out.append(AVVISO_DA_CONFERMARE)
    return out


async def ids_del_rup(dbn: AsyncSession | None, email: str | None, *, anche_assistente: bool = True) -> set[str]:
    """Id (stringa, come Bozza.contratto_id) dei contratti, anche chiusi, di cui [email] è RUP e, con
    [anche_assistente], assistente al RUP (solo se è un RUP attivo: un assistente disattivato o tolto
    dall'elenco non ha poteri)."""
    if dbn is None or not norm(email):
        return set()
    e = norm(email)
    condizione = func.lower(Contratto.rup_email) == e
    if anche_assistente and await disponibile(dbn) and await assistente_attivo(dbn, e):
        condizione = or_(condizione, func.lower(Contratto.assistente_rup_email) == e)
    return {str(i) for i in (await dbn.scalars(select(Contratto.id).where(condizione))).all()}


async def ids_come_assistente(dbn: AsyncSession | None, email: str | None) -> set[str]:
    """Contratti in cui [email] ha i poteri SOLO come assistente (non ne è il RUP): per l'audit."""
    if dbn is None or not norm(email) or not await disponibile(dbn) or not await assistente_attivo(dbn, email):
        return set()
    e = norm(email)
    q = select(Contratto.id).where(func.lower(Contratto.assistente_rup_email) == e,
                                   func.lower(func.coalesce(Contratto.rup_email, "")) != e)  # fmt: skip
    return {str(i) for i in (await dbn.scalars(q)).all()}


def vista(c: Contratto, attivi: dict[str, Rup], nomi: dict[str, str]) -> dict[str, Any]:
    """Riga della pagina Assistenti: contratto, RUP, assistente, segnalazioni."""
    assistente = getattr(c, COLONNA, None)
    conferma = getattr(c, COLONNA_CONFERMA, None)
    return {
        "contratto_id": c.id, "codice": c.codice, "titolo": c.titolo, "stato": c.stato,
        "rup_email": c.rup_email, "rup": nomi.get(norm(c.rup_email)) or c.rup_email,
        "assistente_email": assistente, "assistente": (nomi.get(norm(assistente)) or assistente) if assistente else None,
        "confermato_da": conferma,
        "avvisi": avvisi(rup_contratto=c.rup_email, assistente=assistente, conferma=conferma, attivi=attivi),
    }  # fmt: skip


async def contratti_correnti(dbn: AsyncSession, *, rup_email: str | None = None, assistente_email: str | None = None,
                             solo_con_assistente: bool = False) -> list[Contratto]:  # fmt: skip
    """Contratti validi (valido_al vuoto o futuro), dal più recente: di quel RUP, di quell'assistente o
    tutti (amministratore), eventualmente solo quelli con un assistente."""
    q = await scrittura.seleziona(dbn, Contratto)
    if rup_email is not None:
        q = q.where(func.lower(Contratto.rup_email) == norm(rup_email))
    if assistente_email is not None:
        q = q.where(func.lower(Contratto.assistente_rup_email) == norm(assistente_email))
    if solo_con_assistente:
        q = q.where(Contratto.assistente_rup_email.is_not(None), Contratto.assistente_rup_email != "")
    q = q.order_by(Contratto.anno.desc(), Contratto.codice.desc(), Contratto.id.desc())
    return list((await dbn.scalars(q)).all())


async def imposta(dbn: AsyncSession, c: Contratto, assistente: str | None, utente: str | None) -> None:
    """Scrive (o toglie, con None) l'assistente del contratto e la conferma del RUP attuale; nessun
    commit. L'e-mail si scrive come nella tabella rup."""
    valori: dict[str, Any] = {COLONNA: assistente or None, COLONNA_CONFERMA: (c.rup_email if assistente else None)}
    await scrittura.aggiorna_campi(dbn, Contratto, c.id, utente, valori)


async def sposta(dbn: AsyncSession, vecchia: str | None, nuova: str | None, utente: str | None) -> int:
    """Un RUP cambia e-mail, si unisce a un altro o si elimina (common/contratti/rup_anagrafica.py):
    le associazioni seguono la persona come i contratti. Con [nuova] None (RUP eliminato senza
    riversare) l'associazione si toglie. Se la nuova e-mail è il RUP stesso del contratto,
    l'associazione si toglie. Restituisce le associazioni cambiate; nessun commit."""
    presenti = await colonne(dbn)
    v = norm(vecchia)
    if COLONNA not in presenti or not v:
        return 0
    t = Contratto.__table__
    tutte = set(await colonne_presenti(dbn, Contratto))
    extra: dict[str, Any] = {"modificato_da": scrittura.utente_db(utente)} if "modificato_da" in tutte else {}
    n = 0
    if nuova and norm(nuova) == v:
        return 0  # solo maiuscole diverse: i confronti non ne tengono conto
    if nuova:
        r = await dbn.execute(update(t).where(func.lower(t.c.assistente_rup_email) == v,
                                              func.lower(func.coalesce(t.c.rup_email, "")) != norm(nuova))
                              .values(assistente_rup_email=nuova, **extra))  # fmt: skip
        n += int(r.rowcount or 0)
    r = await dbn.execute(update(t).where(func.lower(t.c.assistente_rup_email) == v)
                          .values(**{COLONNA: None, **({COLONNA_CONFERMA: None} if COLONNA_CONFERMA in presenti else {})},
                                  **extra))  # fmt: skip
    n += int(r.rowcount or 0)
    if COLONNA_CONFERMA in presenti and nuova:
        # la conferma del RUP segue la sua e-mail (non conta come associazione cambiata)
        await dbn.execute(update(t).where(func.lower(t.c.assistente_rup_conferma) == v).values(assistente_rup_conferma=nuova))
    return n


async def dopo_cambio_rup(dbn: AsyncSession, c: Contratto, utente: str | None) -> str | None:
    """Dopo la modifica del RUP di un contratto (PUT /contratti/<id>): l'assistente resta, da
    confermare; se è diventato lui il RUP, l'associazione si toglie. Restituisce l'avviso per la
    risposta e l'audit (None: nessun assistente)."""
    if not await disponibile(dbn):
        return None
    assistente = getattr(c, COLONNA, None)
    if not norm(assistente):
        return None
    if norm(assistente) == norm(c.rup_email):
        await imposta(dbn, c, None, utente)
        return f"{assistente} è ora il RUP del contratto: l'associazione come assistente è stata tolta"
    return (f"Il contratto ha l'assistente al RUP {assistente}: resta associato, ma il nuovo RUP lo conferma "
            "o lo cambia in Contratti → Assistenti")  # fmt: skip
