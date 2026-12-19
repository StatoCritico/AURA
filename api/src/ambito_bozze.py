"""AURA - Chi vede, apre ed elimina un atto (bozza): l'ambito di "I miei atti" applicato alla
richiesta corrente. Un solo punto per l'elenco e l'apertura delle bozze (routers/bozze.py), le
verifiche (routers/verifiche.py) e il contatore della Home (routers/home.py).

Le regole sono quelle di common/atti_aura (ambito_atti, puo_eliminare; decisione del 30/11/2026):
- Admin e Amministrativi vedono tutti gli atti dell'ente;
- un RUP vede gli atti dei contratti di cui è RUP oggi (contratti.rup_email) o assistente al RUP
  (contratti.assistente_rup_email, dal 19/12/2026: stessi poteri del RUP) più i propri senza
  contratto; se non è nella tabella dei RUP, solo i propri;
- gli altri gruppi vedono solo i propri.
"""

from __future__ import annotations

from common import atti_aura as aa
from common.models import Bozza, Fase, User
from sqlalchemy import and_, false, or_

from deps import db_nocobase_ente, segna_come_assistente, utente


async def ambito(sessione) -> aa.AmbitoAtti:
    return await aa.ambito_atti(sessione, db_nocobase_ente(), utente())


async def filtro_visibili(sessione, amb: aa.AmbitoAtti | None = None):
    """Condizione SQL sulle bozze visibili all'utente (None: tutte quelle dell'ente) e gli id
    dei contratti di cui è RUP oggi (vuoto se non è un RUP)."""
    amb = amb or await ambito(sessione)
    io = utente().id
    if amb.modalita == aa.AMBITO_TUTTI:
        return None, set()
    if amb.modalita == aa.AMBITO_RUP and amb.rup_email:
        del_rup = await aa.contratti_del_rup(db_nocobase_ente(), amb.rup_email)
        propri_liberi = and_(Bozza.owner_id == io, Bozza.contratto_id.is_(None))
        dei_contratti = Bozza.contratto_id.in_(sorted(del_rup)) if del_rup else false()
        return or_(dei_contratti, propri_liberi), del_rup
    # RUP non trovato nella tabella o altri gruppi: solo i propri
    return Bozza.owner_id == io, set()


async def accessibile(sessione, bozza: Bozza, *, elimina: bool = False) -> bool:
    """La bozza (già controllata per ente) è nell'ambito dell'utente; con `elimina`, può anche
    eliminarla (common/atti_aura.puo_eliminare)."""
    u = utente()
    amb = await ambito(sessione)
    autore = bozza.owner_id == u.id
    del_rup = False
    if amb.modalita == aa.AMBITO_RUP and bozza.contratto_id:
        del_rup = bozza.contratto_id in await aa.contratti_del_rup(db_nocobase_ente(), amb.rup_email)
    if amb.modalita == aa.AMBITO_TUTTI:
        visibile = True
    elif amb.modalita == aa.AMBITO_RUP and amb.rup_email:
        # i contratti di cui è RUP oggi, più i propri atti senza contratto
        visibile = del_rup or (autore and not bozza.contratto_id)
    else:
        visibile = autore
    if not visibile:
        return False
    if del_rup and not autore:
        # assistente al RUP (19/12/2026): l'audit della richiesta lo dice (deps.audit)
        if bozza.contratto_id in await aa.contratti_come_assistente(db_nocobase_ente(), amb.rup_email):
            segna_come_assistente(bozza.contratto_id)
    if elimina:
        return aa.puo_eliminare(amb, autore=autore, del_rup=del_rup, gestione=await gestione_fase(sessione, bozza))
    return True


async def gestione_fase(sessione, bozza: Bozza) -> str | None:
    """Colonna «Gestione» della fase dell'atto (Amministrativi, RUP, Mista), None se senza fase."""
    if not bozza.fase_id:
        return None
    fase = await sessione.get(Fase, bozza.fase_id)
    return aa.gestione_fase(fase.codice) if fase else None


def profilo(bozza: Bozza) -> User | None:
    """Profilo con cui si compone l'atto: sempre quello dell'autore, anche se lo apre o lo
    verifica un altro utente (None: lo carica composizione.valuta dall'owner_id)."""
    return utente() if bozza.owner_id == utente().id else None
