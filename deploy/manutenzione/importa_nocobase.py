"""Importa nel Patrimonio di AURA gli elenchi esportati da NocoBase (CSV o xlsx).

Le colonne del file si collegano ai campi con una mappa in YAML (esempio:
deploy/manutenzione/nocobase_patrimonio.yaml); quelle non mappate finiscono nel campo `extra`
della riga, così si possono mappare in un secondo momento rilanciando l'importazione. Una riga già
importata si riconosce dalla chiave della tabella (nocobase_id, predefinita, o codice) e si
aggiorna; le altre si aggiungono. Prima si importano gli ambiti, poi comuni, sedi, padiglioni e
catasto, così i riferimenti per nome trovano gli oggetti appena creati.

    python deploy/manutenzione/importa_nocobase.py --ente ausl --mappa nocobase_patrimonio.yaml \\
        ambiti=Ambiti.xlsx comuni=Comuni.csv sedi=Sedi.xlsx --dry-run
    python deploy/manutenzione/importa_nocobase.py --ente ausl --mappa nocobase_patrimonio.yaml sedi=Sedi.xlsx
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
from common.db import crea_engine, crea_sessionmaker  # noqa: E402
from common.models import Ente  # noqa: E402
from common.patrimonio import fogli, tabelle  # noqa: E402
from common.patrimonio.importa_nocobase import ORDINE, prepara  # noqa: E402
from common.patrimonio.modelli import MODELLI  # noqa: E402


async def importa(db, ente_id: str, tabella: str, file: Path, mappa: dict, prova: bool) -> tuple[int, int, list[str]]:
    titoli, righe = fogli.leggi(file.read_bytes(), file.name, (mappa.get(tabella) or {}).get("foglio"))
    pronte = prepara(tabella, titoli, righe, mappa)
    m = MODELLI[tabella]
    chiave = (mappa.get(tabella) or {}).get("chiave", "nocobase_id")
    esistenti = {str(getattr(o, chiave)): o for o in (await db.scalars(select(m).where(m.ente_id == ente_id))).all()
                 if getattr(o, chiave) is not None}  # fmt: skip
    cache_rif: dict[tuple[str, str], dict[str, int]] = {}
    errori, nuove, aggiornate = [], 0, 0
    for p in pronte:
        errori += p.errori
        for campo, (rif, per, valore) in p.riferimenti.items():
            if (rif, per) not in cache_rif:
                mr = MODELLI[rif]
                oggetti = (await db.scalars(select(mr).where(mr.ente_id == ente_id))).all()
                cache_rif[(rif, per)] = {
                    (tabelle.etichetta(rif, o) if per == "nome" else str(getattr(o, per) or "")).strip().lower(): o.id
                    for o in oggetti
                }  # anche il solo nome per sedi e padiglioni ("H01 – Ospedale" o "Ospedale")
                if per == "nome" and rif in ("sedi", "padiglioni"):
                    cache_rif[(rif, per)].update({o.denominazione.strip().lower(): o.id for o in oggetti})
            trovato = cache_rif[(rif, per)].get(str(valore).strip().lower())
            if trovato is None:
                errori.append(f"riga {p.numero}: {campo} «{valore}» non trovato in {rif}")
            p.campi[campo] = trovato
        valore_chiave = p.campi.get(chiave)
        o = esistenti.get(str(valore_chiave)) if valore_chiave is not None else None
        if o is None:
            o = m(ente_id=ente_id)
            db.add(o)
            nuove += 1
        else:
            aggiornate += 1
        for campo, v in p.campi.items():
            setattr(o, campo, v)
        if p.extra:
            o.extra = {**(o.extra or {}), **p.extra}
        mancanti = [c["etichetta"] for c in tabelle.descrivi(tabella) if c["obbligatoria"] and getattr(o, c["campo"]) in (None, "")]
        if mancanti:
            errori.append(f"riga {p.numero}: mancano {', '.join(mancanti)}")
    await db.flush()  # gli oggetti nuovi servono ai riferimenti delle tabelle successive
    return nuove, aggiornate, errori


async def principale(argomenti) -> int:
    mappa = yaml.safe_load(Path(argomenti.mappa).read_text(encoding="utf-8")) if argomenti.mappa else {}
    file = {}
    for a in argomenti.file:
        tabella, _, percorso = a.partition("=")
        if tabella not in MODELLI or tabella == "visure" or not percorso:
            print(f"Argomento non valido: {a} (tabella=file, tabelle: {', '.join(ORDINE)})")
            return 2
        file[tabella] = Path(percorso)
    engine = crea_engine(get_settings().database_url)
    try:
        async with crea_sessionmaker(engine)() as db:
            ente = await db.scalar(select(Ente).where(Ente.codice == argomenti.ente))
            if ente is None:
                print(f"Ente {argomenti.ente} inesistente")
                return 2
            tutti_errori = []
            for tabella in ORDINE:
                if tabella not in file:
                    continue
                nuove, aggiornate, errori = await importa(db, ente.id, tabella, file[tabella], mappa, argomenti.dry_run)
                print(f"{tabella}: {nuove} nuove, {aggiornate} aggiornate, {len(errori)} errori")
                tutti_errori += [f"{tabella} {e}" for e in errori]
            for e in tutti_errori[:200]:
                print("  -", e)
            if argomenti.dry_run or tutti_errori:
                await db.rollback()
                print("Nessuna modifica salvata" + (" (prova)" if argomenti.dry_run else " (correggi gli errori)"))
                return 1 if tutti_errori else 0
            await db.commit()
            print("Importazione salvata")
            return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ente", required=True, help="codice dell'ente (deploy/enti.py)")
    p.add_argument("--mappa", help="mappa delle colonne in YAML")
    p.add_argument("--dry-run", action="store_true", help="mostra cosa farebbe senza salvare")
    p.add_argument("file", nargs="+", help="tabella=file (ambiti, comuni, sedi, padiglioni, catasto)")
    sys.exit(asyncio.run(principale(p.parse_args())))
