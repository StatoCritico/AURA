"""Pacchetti di modelli di atto, specificità, checklist e contenuti anticorruzione
(common/pacchetti.py).

Uso, dalla radice del repository (il database è quello di DATABASE_URL, anche dal .env):

    python deploy/pacchetto.py prova                    # controlla il pacchetto in pacchetto/
    python deploy/pacchetto.py crea                     # crea lo zip standard da distribuire
    python deploy/pacchetto.py crea --cartella pacchetto/aura   # zip del pacchetto AURA
    python deploy/pacchetto.py crea --specialistica     # AURA: zip dei soli elenchi dell'assistente
                                                        # specialistico (server di distribuzione),
                                                        # con regioni.yaml e gli elenchi regionali
    python deploy/pacchetto.py analizza ENTE FILE.zip   # cosa cambierebbe per l'ente
    python deploy/pacchetto.py importa ENTE FILE.zip    # importa con le azioni proposte
    python deploy/pacchetto.py esporta ENTE FILE.zip    # esporta la configurazione dell'ente

ENTE è il codice dell'ente (es. provincialucca): ogni ente ha i propri modelli.

Il sistema parte vuoto: il primo pacchetto (lo zip standard creato con "crea") si importa
come i successivi. Al posto di FILE.zip si può indicare una cartella con la struttura del
pacchetto (es. pacchetto/). Di norma i pacchetti si importano da Amministrazione, dove si
sceglie oggetto per oggetto; da qui si applicano le azioni proposte dall'analisi (nei
conflitti si mantiene la versione dell'ente).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RADICE))

from common.config import get_settings  # noqa: E402
from sqlalchemy import select  # noqa: E402

from common.db import crea_engine, crea_sessionmaker  # noqa: E402
from common.models import Ente  # noqa: E402
from common.pacchetti import (  # noqa: E402
    PacchettoNonValido,
    analizza,
    da_cartella,
    da_zip,
    esporta,
    importa,
    in_zip,
    leggi_pacchetto,
)

CARTELLA = RADICE / "pacchetto"  # sorgenti del pacchetto standard


async def _ente(db, codice: str) -> Ente:
    ente = await db.scalar(select(Ente).where(Ente.codice == codice))
    if ente is None:
        raise LookupError(f"Ente inesistente: {codice} (vedi python deploy/enti.py elenco)")
    return ente


def _file(origine: Path) -> dict[str, str]:
    return da_cartella(origine) if origine.is_dir() else da_zip(origine.read_bytes())


async def _con_database(funzione):
    engine = crea_engine(get_settings().database_url)
    try:
        async with crea_sessionmaker(engine)() as db:
            return await funzione(db)
    finally:
        await engine.dispose()


def _solo_specialistica(file: dict[str, str]) -> dict[str, str]:
    """Pacchetto dei soli elenchi (server di distribuzione): manifesto `tipo: specialistica` con la
    versione di specialistica/argomenti.yaml, specialistica/*.yaml (anche regioni.yaml) e gli elenchi
    regionali specialistica/regioni/<regione>/*.yaml."""
    import yaml

    from common.specialistica.formato import FILE_ARGOMENTI, file_specialistica

    if FILE_ARGOMENTI not in file:
        raise PacchettoNonValido([f"manca {FILE_ARGOMENTI}"])
    versione = str(yaml.safe_load(file[FILE_ARGOMENTI]).get("versione"))
    manifesto = {"nome": "Elenchi dell'assistente specialistico AURA", "versione": versione, "tipo": "specialistica",
                 "descrizione": "Argomenti, norme, documenti e fonti da sorvegliare dell'assistente specialistico"}
    return {"pacchetto.yaml": yaml.safe_dump(manifesto, allow_unicode=True, sort_keys=False),
            **{k: v for k, v in file.items() if file_specialistica(k)}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    comandi = parser.add_subparsers(dest="comando", required=True)
    prova = comandi.add_parser("prova", help="controlla il pacchetto in pacchetto/")
    crea = comandi.add_parser("crea", help="crea lo zip del pacchetto in pacchetto/")
    crea.add_argument("file", nargs="?", type=Path, help="zip da creare (predefinito: nel cwd)")
    for c in (prova, crea):  # AURA: anche altri pacchetti (es. pacchetto/aura)
        c.add_argument("--cartella", type=Path, default=CARTELLA, help="sorgenti del pacchetto (predefinito: pacchetto/)")
    crea.add_argument("--specialistica", action="store_true",
                      help="solo specialistica/*.yaml, con manifesto «tipo: specialistica» (server di distribuzione)")
    for nome in ("analizza", "importa"):
        c = comandi.add_parser(nome)
        c.add_argument("ente", help="codice dell'ente")
        c.add_argument("origine", type=Path, help="zip o cartella del pacchetto")
    esp = comandi.add_parser("esporta", help="esporta la configurazione dell'ente")
    esp.add_argument("ente", help="codice dell'ente")
    esp.add_argument("file", type=Path)
    args = parser.parse_args()

    try:
        if args.comando in ("prova", "crea"):
            file = da_cartella(args.cartella)
            if getattr(args, "specialistica", False):
                file = _solo_specialistica(file)
            p = leggi_pacchetto(file)
            conteggi = {t: len(p.di_tipo(t)) for t in ("modello", "modulo", "checklist", "processo")}
            print(
                f"{p.manifesto.etichetta}: {conteggi['modello']} modelli, "
                f"{conteggi['modulo']} specificità, {conteggi['checklist']} checklist, "
                f"{len(p.aree)} aree di rischio, {conteggi['processo']} processi standard, "
                f"{len(p.catalogo.voci()) if p.catalogo else 0} voci del catalogo, "
                f"{len(p.procedimenti)} procedimenti standard"
            )
            if p.specialistica is not None:  # AURA: elenchi dell'assistente specialistico
                conti = p.specialistica.conteggi()
                print(f"Assistente specialistico {p.specialistica.versione}: " + ", ".join(
                    f"{c} {n['norme']} norme e {n['documenti']} documenti" for c, n in conti.items()))
                if p.specialistica.regioni is not None:
                    con = [r.codice for r in p.specialistica.regioni.regioni if r.elenchi]
                    print(f"Regioni: {len(p.specialistica.regioni.regioni)} (con elenchi: {', '.join(con) or 'nessuna'})")
                if p.specialistica.regionali:
                    print("Elenchi regionali: " + ", ".join(
                        f"{c} {n['norme']} norme e {n['documenti']} documenti"
                        for c, n in p.specialistica.conteggi_regionali().items()))
                for avviso in p.specialistica.avvisi:
                    print(f"  avviso: {avviso}")
            if args.comando == "crea":
                prefisso = "atti-pa-modelli" if args.cartella.resolve() == CARTELLA else f"{args.cartella.name}-modelli"
                if args.specialistica:
                    prefisso = "aura-specialistica"
                nome = f"{prefisso}-{p.manifesto.versione}.zip"
                destinazione = args.file or Path(nome)
                destinazione.write_bytes(in_zip(file))
                print(f"Creato {destinazione}")
            return 0

        if args.comando == "esporta":

            async def esp_(db):
                ente = await _ente(db, args.ente)
                return await esporta(db, ente.id, f"Configurazione di {ente.nome}", "esportazione")

            args.file.write_bytes(in_zip(asyncio.run(_con_database(esp_))))
            print(f"Esportato in {args.file}")
            return 0

        p = leggi_pacchetto(_file(args.origine))

        async def esegui(db):
            ente = await _ente(db, args.ente)
            for v in await analizza(db, ente.id, p):
                print(f"{v.stato:13} {v.chiave:45} -> {v.azione}")
            if args.comando == "importa":
                r = await importa(db, ente.id, p)
                await db.commit()
                print(r)
                for riga in r.errori + r.avvisi:
                    print(f"  {riga}")

        asyncio.run(_con_database(esegui))
        return 0
    except (PacchettoNonValido, LookupError) as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
