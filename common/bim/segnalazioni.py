"""Nascita di una segnalazione, uguale per tutti: l'API (routers/bim.py) e i controlli automatici del worker (automazioni.py).

[crea] dà il numero (una alla volta per ente), accoda gli avvisi e, per quelle nate da un'automazione, scrive la prima riga dello
storico e tiene in `extra` l'automazione: chi la segue è avvisato di commenti e cambi di stato (common/bim/avvisi.py), come chi ha
creato una segnalazione a mano. Dello storico dei cambiamenti dopo si occupa l'evento di modelli_flussi.py."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from common.bim import avvisi as AV
from common.bim import bcf as BCF
from common.bim.modelli import BimImpostazioni, BimSegnalazione, adesso
from common.bim.modelli_flussi import BimSegnalazioneStorico
from common.models import User

AUTOMAZIONE = "automazione"  # chiave di BimSegnalazione.extra


async def blocca_numeri(db, ente_id: str) -> None:
    """Le numerazioni dell'ente si fanno una alla volta: la riga delle impostazioni resta bloccata fino al commit."""
    if await db.scalar(select(BimImpostazioni.ente_id).where(BimImpostazioni.ente_id == ente_id)) is None:
        try:
            async with db.begin_nested():
                db.add(BimImpostazioni(ente_id=ente_id, dati={}))
        except IntegrityError:  # l'ha creata un'altra richiesta
            pass
    await db.execute(select(BimImpostazioni.ente_id).where(BimImpostazioni.ente_id == ente_id).with_for_update())


async def crea(db, *, ente_id: str, origine: str, autore: User | None = None, automazione: str | None = None, **campi: Any) -> BimSegnalazione:
    """La segnalazione numerata, già nella sessione e senza commit. [autore]: chi la crea (None: un'automazione, il cui id è
    [automazione]; `creato_da` dice quale)."""
    nome = autore.username if autore else campi.get("creato_da")
    dati = {"guid": str(uuid.uuid4()), "creato_da": nome, "creato_il": adesso(), "tipo": BCF.TIPO, "stato": BCF.STATO, **campi}
    if automazione:
        dati["extra"] = {**(dati.get("extra") or {}), AUTOMAZIONE: automazione}
    s = BimSegnalazione(id=str(uuid.uuid4()), ente_id=ente_id, origine=origine, **dati)
    await blocca_numeri(db, ente_id)
    # con FOR UPDATE si leggono i dati di adesso, non quelli dell'inizio della transazione
    s.numero = (await db.scalar(select(func.max(BimSegnalazione.numero)).where(BimSegnalazione.ente_id == ente_id).with_for_update()) or 0) + 1
    db.add(s)
    await db.flush()
    if autore is not None:
        await AV.segnalazione_cambiata(db, s, autore, assegnato_prima=None, stato_prima=s.stato)
    else:
        db.add(BimSegnalazioneStorico(segnalazione_id=s.id, campo="creazione", dopo=nome, utente=nome, quando=s.creato_il))
    return s
