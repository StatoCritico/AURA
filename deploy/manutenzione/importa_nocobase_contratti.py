"""Importa nell'area contratti di AURA le tabelle esportate da NocoBase (CSV o xlsx).

Le tabelle NocoBase (Tipi di contratto, Codici, Tipi di ruolo, Classificazione interventi,
Categorie, Operatori, Contratti, ruoli, ordini di lavoro) si esportano in una cartella, un file
per tabella; la mappa YAML (predefinita: nocobase_contratti_mappa.yaml accanto allo script)
dice per ogni tabella il file e quale colonna va in quale campo. Si può rilanciare: le righe
già importate si riconoscono dall'id NocoBase e si aggiornano. Le righe sbagliate si scartano
con il motivo; le colonne non mappate finiscono in dati_extra (operatori e contratti). Il codice
degli appalti dei contratti senza codice si assegna dalla data di nascita (o di stipula).

    python deploy/manutenzione/importa_nocobase_contratti.py CARTELLA --ente ausl --prova
    python deploy/manutenzione/importa_nocobase_contratti.py CARTELLA --ente ausl
    python deploy/manutenzione/importa_nocobase_contratti.py CARTELLA --ente ausl --solo operatori,contratti

Con --prova importa in una transazione annullata alla fine: mostra cosa farebbe, le colonne
dei file e quelle della mappa che nei file non ci sono.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import yaml  # noqa: E402
from sqlalchemy import select  # noqa: E402

from common.config import get_settings  # noqa: E402
from common.contratti.importazione import ORDINE_ENTITA, importa_entita, leggi_tabella  # noqa: E402
from common.db import crea_engine, crea_sessionmaker  # noqa: E402
from common.models import Ente  # noqa: E402

MAPPA_PREDEFINITA = Path(__file__).with_name("nocobase_contratti_mappa.yaml")


def carica_mappa(percorso: Path) -> dict:
    mappa = yaml.safe_load(percorso.read_text(encoding="utf-8")) or {}
    sconosciute = set(mappa) - set(ORDINE_ENTITA)
    if sconosciute:
        raise SystemExit(f"Entità sconosciute nella mappa: {', '.join(sorted(sconosciute))} "
                         f"(ammesse: {', '.join(ORDINE_ENTITA)})")  # fmt: skip
    return mappa


def colonne_mancanti(sezione: dict, intestazioni: set[str]) -> list[str]:
    """Colonne citate dalla mappa che nel file non ci sono."""
    citate = {sezione.get("id"), *(sezione.get("colonne") or {}).values(),
              *(r["colonna"] for r in (sezione.get("riferimenti") or {}).values())}  # fmt: skip
    return sorted(c for c in citate if c and c not in intestazioni)


async def importa(cartella: Path, codice_ente: str, mappa: dict, solo: set[str] | None, prova: bool) -> int:
    engine = crea_engine(get_settings().database_url)
    scarti_totali = 0
    try:
        async with crea_sessionmaker(engine)() as db:
            ente = await db.scalar(select(Ente).where(Ente.codice == codice_ente))
            if ente is None:
                raise SystemExit(f"Ente {codice_ente} inesistente")
            for entita in ORDINE_ENTITA:
                sezione = mappa.get(entita)
                if not sezione or (solo and entita not in solo):
                    continue
                file = cartella / sezione["file"]
                if not file.exists():
                    print(f"- {entita}: {file.name} non trovato, saltato")
                    continue
                righe = leggi_tabella(file.read_bytes(), file.name, sezione.get("foglio"))
                intestazioni = set(righe[0]) if righe else set()
                print(f"- {entita}: {file.name}, {len(righe)} righe")
                if prova:
                    print(f"    colonne del file: {', '.join(sorted(intestazioni)) or '(nessuna)'}")
                mancanti = colonne_mancanti(sezione, intestazioni)
                if mancanti and righe:
                    print(f"    ATTENZIONE colonne della mappa assenti nel file: {', '.join(mancanti)}")
                esito = await importa_entita(db, ente.id, entita, righe, sezione)
                print(f"    creati {esito.creati}, aggiornati {esito.aggiornati}, scartati {len(esito.scartati)}")
                for s in esito.scartati[:50]:
                    print(f"      riga {s['riga']}: {s['motivo']}")
                if len(esito.scartati) > 50:
                    print(f"      ... e altri {len(esito.scartati) - 50}")
                scarti_totali += len(esito.scartati)
            if prova:
                await db.rollback()
                print("Prova: nessuna modifica salvata.")
            else:
                await db.commit()
                print("Importazione salvata.")
    finally:
        await engine.dispose()
    return scarti_totali


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cartella", type=Path, help="cartella con i file esportati da NocoBase")
    p.add_argument("--ente", required=True, help="codice dell'ente (deploy/enti.py)")
    p.add_argument("--mappa", type=Path, default=MAPPA_PREDEFINITA, help="mappa YAML delle colonne")
    p.add_argument("--solo", help="entità da importare, separate da virgole (es. operatori,contratti)")
    p.add_argument("--prova", action="store_true", help="non salva: mostra cosa farebbe")
    a = p.parse_args()
    solo = {s.strip() for s in a.solo.split(",")} if a.solo else None
    scarti = asyncio.run(importa(a.cartella, a.ente, carica_mappa(a.mappa), solo, a.prova))
    sys.exit(1 if scarti else 0)


if __name__ == "__main__":
    main()
