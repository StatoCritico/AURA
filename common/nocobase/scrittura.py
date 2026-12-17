"""Regole di lettura e scrittura sulle tabelle di NocoBase (progettazione/aura_nocobase.md).

- non si cancella mai una riga: "elimina" chiude la validità (`valido_al` = oggi);
- le righe create da AURA hanno `origine` = "aura", `creato_da` e `modificato_da` = utente AURA
  (il trigger dello storico dei contratti usa `modificato_da` quando non c'è l'utente NocoBase);
- AURA non scrive mai i codici assegnati dai trigger (codice e progressivo dei contratti), né le
  colonne di sistema (uuid, valido_dal, creato_il, bitrix_id...): li lascia al database;
- le colonne facoltative si leggono e si scrivono solo se esistono nello schema reale;
- le colonne di sistema di NocoBase con la data (createdAt/updatedAt o created_at/updated_at),
  quando esistono, le valorizza AURA: NocoBase le riempie dal suo codice, non dal database, e
  possono essere NOT NULL senza valore predefinito.
"""


from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only
from sqlalchemy.sql import Select

from common.nocobase.db import colonne_presenti
from common.nocobase.modelli import ORIGINE_AURA

COLONNE_CREAZIONE_NOCOBASE = ("createdAt", "created_at")
COLONNE_MODIFICA_NOCOBASE = ("updatedAt", "updated_at")


def utente_db(username: str | None) -> str:
    """Nome dell'utente AURA per creato_da/modificato_da (VARCHAR(60))."""
    return (username or "aura")[:60]


async def seleziona(sessione: AsyncSession, modello, *, anche_chiusi: bool = False) -> Select:
    """SELECT del modello con le sole colonne presenti; senza `anche_chiusi`, solo le righe
    valide (valido_al vuoto o futuro)."""
    colonne = await colonne_presenti(sessione, modello)
    q = select(modello).options(load_only(*[getattr(modello, c) for c in colonne], raiseload=True))
    if not anche_chiusi and hasattr(modello, "valido_al"):
        q = q.where((modello.valido_al.is_(None)) | (modello.valido_al > date.today()))
    return q


async def leggi(sessione: AsyncSession, modello, id_: int, *, anche_chiusi: bool = True):
    q = (await seleziona(sessione, modello, anche_chiusi=anche_chiusi)).where(modello.id == id_)
    return (await sessione.scalars(q)).first()


async def inserisci(sessione: AsyncSession, modello, utente: str | None, campi: dict[str, Any], *,
                    origine: str | None = ORIGINE_AURA) -> int:
    """Nuova riga creata da AURA; restituisce l'id. INSERT con le sole colonne date che esistono
    nello schema reale (l'ORM manderebbe NULL anche per le colonne facoltative assenti) e con i
    valori predefiniti dei modelli; codice e progressivo dei contratti li assegna il trigger."""
    presenti = set(await colonne_presenti(sessione, modello))
    valori = {k: v for k, v in campi.items() if k in presenti}
    adesso = datetime.now().replace(microsecond=0)
    for c in COLONNE_CREAZIONE_NOCOBASE + COLONNE_MODIFICA_NOCOBASE:
        if c in presenti:
            valori.setdefault(c, adesso)
    if hasattr(modello, "origine") and origine is not None:
        valori.setdefault("origine", origine)
        valori.setdefault("creato_da", utente_db(utente))
        valori.setdefault("modificato_da", utente_db(utente))
    risultato = await sessione.execute(insert(modello.__table__).values(**valori))
    return risultato.inserted_primary_key[0]


async def aggiorna_campi(sessione: AsyncSession, modello, id_: int, utente: str | None, campi: dict[str, Any]) -> bool:
    """UPDATE di alcuni campi di una riga (es. latitudine e longitudine delle sedi) senza leggerla con
    l'ORM: solo le colonne presenti nello schema reale, più `modificato_da` (e `modificato_il`, che il
    modello aggiorna da sé). Nessuna cancellazione; True se la riga c'era."""
    presenti = set(await colonne_presenti(sessione, modello))
    valori = {k: v for k, v in campi.items() if k in presenti}
    if not valori:
        return False
    if "modificato_da" in presenti:
        valori["modificato_da"] = utente_db(utente)
    for c in COLONNE_MODIFICA_NOCOBASE:
        if c in presenti:
            valori.setdefault(c, datetime.now().replace(microsecond=0))
    tabella = modello.__table__
    risultato = await sessione.execute(update(tabella).where(tabella.c.id == id_).values(**valori))
    return bool(risultato.rowcount)


def segna_modifica(o, utente: str | None) -> None:
    if hasattr(type(o), "modificato_da"):
        o.modificato_da = utente_db(utente)


def chiudi(o, utente: str | None, giorno: date | None = None) -> None:
    """"Elimina" senza cancellare: la riga resta con la validità chiusa."""
    o.valido_al = giorno or date.today()
    segna_modifica(o, utente)


async def ricarica(sessione: AsyncSession, o) -> None:
    """Rilegge le colonne presenti (codice del contratto assegnato dal trigger, valori
    predefiniti del database)."""
    await sessione.refresh(o, attribute_names=await colonne_presenti(sessione, type(o)))


async def conta(sessione: AsyncSession, q: Select) -> int:
    """Righe di una SELECT di `seleziona` (con i suoi filtri), senza nominare le colonne: una
    sottoquery dell'entità elencherebbe anche le colonne facoltative assenti."""
    entita = q.column_descriptions[0]["entity"]
    return await sessione.scalar(q.with_only_columns(func.count(entita.id)).order_by(None)) or 0
