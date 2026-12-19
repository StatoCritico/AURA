"""Seconda sorgente dati: il database NocoBase in produzione (NOCOBASE_DATABASE_URL).

- `crea_engine_nocobase(settings)`: motore dedicato, oppure None se la variabile manca (sviluppo e
  test: le tabelle di NocoBase si cercano nel database di AURA e si usa la stessa sessione);
- `colonne_presenti(sessione, modello)`: colonne che esistono davvero (information_schema in
  MySQL, PRAGMA in SQLite), per usare le colonne facoltative solo dove ci sono (v7/v8...);
- `colonne_mancanti_obbligatorie`: colonne del modello non facoltative assenti nello schema
  reale (verifica di compatibilità, deploy/manutenzione/verifica_schema_nocobase.py);
- `messaggio_errore(e)`: testo leggibile dei rifiuti del database (trigger SIGNAL 45000, CHECK,
  chiavi uniche).
"""

from __future__ import annotations

import re
import time
from typing import Any

from sqlalchemy import inspect as sa_inspect
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from common.db import crea_engine
from common.nocobase.modelli import MODELLI, facoltativa

# (url del motore, tabella) -> (istante, colonne): lo schema reale cambia di rado (migrazioni dell'IT)
_CACHE: dict[tuple[str, str], tuple[float, frozenset[str]]] = {}
DURATA_CACHE = 600.0


def crea_engine_nocobase(url: str | None) -> AsyncEngine | None:
    """Motore verso NocoBase; None se l'indirizzo non è configurato."""
    url = (url or "").strip()
    return crea_engine(url) if url else None


def azzera_cache() -> None:
    _CACHE.clear()


def _leggi_colonne(conn, tabella: str) -> frozenset[str] | None:
    ispettore = sa_inspect(conn)
    if not ispettore.has_table(tabella):
        return None
    return frozenset(c["name"] for c in ispettore.get_columns(tabella))


async def colonne_tabella(sessione: AsyncSession, tabella: str) -> frozenset[str] | None:
    """Colonne reali della tabella (None se non esiste), con una copia per 10 minuti."""
    conn = await sessione.connection()
    chiave = (f"{id(conn.engine.sync_engine)}:{conn.engine.url}", tabella)
    adesso = time.monotonic()
    trovato = _CACHE.get(chiave)
    if trovato and adesso - trovato[0] < DURATA_CACHE:
        return trovato[1]
    colonne = await conn.run_sync(_leggi_colonne, tabella)
    if colonne is not None:
        _CACHE[chiave] = (adesso, colonne)
    return colonne


async def colonne_presenti(sessione: AsyncSession, modello) -> list[str]:
    """Colonne del modello da usare: tutte quelle obbligatorie e le facoltative presenti."""
    reali = await colonne_tabella(sessione, modello.__tablename__) or frozenset()
    return [c.name for c in modello.__table__.columns if not facoltativa(c) or c.name in reali]


async def ha_colonna(sessione: AsyncSession, modello, colonna: str) -> bool:
    return colonna in await colonne_presenti(sessione, modello)


def confronta_schema(reali: dict[str, set[str] | None]) -> dict[str, Any]:
    """Confronto fra le colonne attese dai modelli e quelle reali ({tabella: colonne o None}):
    tabelle mancanti, colonne obbligatorie mancanti, facoltative assenti, colonne in più."""
    esito: dict[str, Any] = {"tabelle_mancanti": [], "colonne_mancanti": {}, "facoltative_assenti": {},
                             "colonne_in_piu": {}}  # fmt: skip
    for tabella, modello in MODELLI.items():
        colonne = reali.get(tabella)
        if colonne is None:
            esito["tabelle_mancanti"].append(tabella)
            continue
        attese = {c.name: c for c in modello.__table__.columns}
        mancanti = [n for n, c in attese.items() if n not in colonne and not facoltativa(c)]
        assenti = {n: facoltativa(c) for n, c in attese.items() if n not in colonne and facoltativa(c)}
        in_piu = sorted(set(colonne) - set(attese))
        if mancanti:
            esito["colonne_mancanti"][tabella] = mancanti
        if assenti:
            esito["facoltative_assenti"][tabella] = assenti
        if in_piu:
            esito["colonne_in_piu"][tabella] = in_piu
    esito["compatibile"] = not esito["tabelle_mancanti"] and not esito["colonne_mancanti"]
    return esito


_SIGNAL = re.compile(r"\(\d+, ['\"](.+?)['\"]\)", re.S)


def messaggio_errore(e: Exception) -> str:
    """Il motivo del rifiuto del database, in italiano quando viene da un trigger."""
    originale = getattr(e, "orig", None) or e
    testo = str(originale)
    if isinstance(originale, BaseException) and getattr(originale, "args", None):
        args = originale.args
        # pymysql/aiomysql: (codice, messaggio)
        if len(args) >= 2 and isinstance(args[0], int):
            testo = str(args[1])
        elif args:
            testo = str(args[0])
    m = _SIGNAL.search(testo)
    if m:
        testo = m.group(1)
    if "Duplicate entry" in testo or "UNIQUE constraint failed" in testo:
        return "Valore già usato da un'altra riga (codice, partita IVA o progressivo)"
    if "Check constraint" in testo or "CHECK constraint failed" in testo:
        return f"Valore non ammesso dal database: {testo}"
    if "foreign key" in testo.lower():
        return "Elemento collegato inesistente o usato da altre righe"
    return testo


def errore_database(e: Exception) -> bool:
    """Vero per i rifiuti del database (trigger, vincoli), non per i guasti di connessione."""
    return isinstance(e, DBAPIError) and not getattr(e, "connection_invalidated", False)
