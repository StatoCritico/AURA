"""Verifica di compatibilità fra i modelli di AURA (common/nocobase/modelli.py) e lo schema reale
del database NocoBase in produzione: confronta le colonne attese con information_schema.

Sola lettura (basta SELECT su information_schema, che ogni utente ha per le tabelle su cui ha
permessi): non crea né altera nulla. Da lanciare dopo ogni migrazione dell'IT (v8, script del
servizio di documenti, nuove colonne) e prima di aggiornare AURA.

    python deploy/manutenzione/verifica_schema_nocobase.py            # NOCOBASE_DATABASE_URL dall'ambiente
    python deploy/manutenzione/verifica_schema_nocobase.py --url mysql+aiomysql://aura:...@server:3307/nocobase
    python deploy/manutenzione/verifica_schema_nocobase.py --json     # esito in JSON

Dalla fusione del 29/11/2026 le tabelle stanno nel database di AURA: --url con quello (anche
un'installazione nuova, dove le crea la migrazione 0029_tabelle_dati_base.sql: esito atteso 0).

Esito: 0 se compatibile (tutte le tabelle e le colonne obbligatorie ci sono; le facoltative, come
quelle della v8, possono mancare), 1 se mancano tabelle o colonne, 2 se il database non risponde.
Elenca anche le colonne reali che AURA non conosce (nuovi campi creati in NocoBase): non sono un
errore, ma vanno aggiunte ai modelli per vederle nella griglia.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from common.config import get_settings  # noqa: E402
from common.nocobase.db import confronta_schema  # noqa: E402
from common.nocobase.modelli import MODELLI  # noqa: E402

# trigger attesi nello schema v7/v8 (07_migrazione_v7.sql e 08_migrazione_v8.sql: 29 in tutto)
TRIGGER_ATTESI = 29


async def leggi_schema(url: str) -> tuple[dict[str, set[str] | None], int | None, str | None]:
    """{tabella: colonne o None} per le tabelle dei modelli, numero di trigger, versione di MySQL."""
    motore = create_async_engine(url)
    try:
        async with motore.connect() as c:
            if c.dialect.name == "mysql":
                righe = (await c.execute(text(
                    "SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()"
                ))).all()  # fmt: skip
                trigger = (await c.execute(text(
                    "SELECT COUNT(*) FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = DATABASE()"))).scalar()  # fmt: skip
                versione = (await c.execute(text("SELECT VERSION()"))).scalar()
            else:  # SQLite (prove)
                righe = []
                for t in MODELLI:
                    righe += [(t, r[1]) for r in (await c.execute(text(f"PRAGMA table_info('{t}')"))).all()]
                trigger, versione = None, c.dialect.name
    finally:
        await motore.dispose()
    reali: dict[str, set[str]] = {}
    for tabella, colonna in righe:
        reali.setdefault(tabella, set()).add(colonna)
    return {t: reali.get(t) for t in MODELLI}, trigger, versione


def rapporto(esito: dict, trigger: int | None, versione: str | None) -> str:
    righe = [f"Database: {versione}"]
    righe.append("Compatibile con AURA: " + ("sì" if esito["compatibile"] else "NO"))
    if esito["tabelle_mancanti"]:
        righe.append("Tabelle mancanti: " + ", ".join(esito["tabelle_mancanti"]))
    for t, c in esito["colonne_mancanti"].items():
        righe.append(f"Colonne mancanti in {t}: {', '.join(c)}")
    for t, c in esito["facoltative_assenti"].items():
        righe.append(f"Facoltative assenti in {t} (AURA le ignora): " + ", ".join(f"{k} ({v})" for k, v in c.items()))
    for t, c in esito["colonne_in_piu"].items():
        righe.append(f"Colonne di {t} non note ad AURA: {', '.join(c)}")
    if trigger is not None:
        if trigger == 0:
            # MySQL mostra in information_schema solo i trigger delle tabelle su cui l'utente ha il
            # privilegio TRIGGER, che l'utente `aura` (permessi_nocobase.sql) volutamente non ha
            righe.append("Trigger: non visibili all'utente di AURA (manca il privilegio TRIGGER, è voluto): "
                         "contarli con root")
        else:
            righe.append(f"Trigger: {trigger}" + ("" if trigger >= TRIGGER_ATTESI else f" (attesi almeno {TRIGGER_ATTESI})"))
    return "\n".join(righe)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", help="indirizzo del database (predefinito: NOCOBASE_DATABASE_URL)")
    parser.add_argument("--json", action="store_true", help="esito in JSON")
    args = parser.parse_args()
    url = args.url or get_settings().nocobase_database_url
    if not url:
        print("Manca l'indirizzo: --url o NOCOBASE_DATABASE_URL", file=sys.stderr)
        return 2
    try:
        reali, trigger, versione = asyncio.run(leggi_schema(url))
    except Exception as e:  # noqa: BLE001 - qualunque errore di connessione
        print(f"Database non raggiungibile: {e}", file=sys.stderr)
        return 2
    esito = confronta_schema(reali)
    if args.json:
        print(json.dumps(esito | {"trigger": trigger, "versione": versione}, ensure_ascii=False, indent=1, default=list))
    else:
        print(rapporto(esito, trigger, versione))
    return 0 if esito["compatibile"] else 1


if __name__ == "__main__":
    sys.exit(main())
