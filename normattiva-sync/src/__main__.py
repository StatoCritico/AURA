"""Punto di avvio del CronJob: `python /app` (esegue questo file).

Codici di uscita: 0 = OK, 1 = completato con errori su singoli articoli, 2 = errore bloccante.
Un codice diverso da 0 fa risultare il Job fallito in Kubernetes.
"""

import asyncio
import logging
import sys
from datetime import datetime

from common.config import get_settings
from common.db import crea_engine, crea_sessionmaker
from common.monitoraggio.avvisi import avvisa_modifiche, lettore_nocobase
from common.nocobase.db import crea_engine_nocobase
from common.log import configura_da_ambiente
from common.normattiva import NormattivaClient, NormattivaError
from job import SyncJob
from repository import MySqlRepository

log = logging.getLogger("normattiva_sync")


async def main() -> int:
    settings = get_settings()
    engine = crea_engine(settings.database_url)
    # contratti e RUP di NocoBase per gli avvisi (senza NOCOBASE_DATABASE_URL: stesso database)
    engine_nocobase = crea_engine_nocobase(settings.nocobase_database_url)
    sessioni = crea_sessionmaker(engine)
    contratti = lettore_nocobase(crea_sessionmaker(engine_nocobase) if engine_nocobase else sessioni)

    async def avvisi() -> dict:
        async with sessioni() as s:
            return await avvisa_modifiche(s, contratti, ente_nocobase=settings.nocobase_ente or None)

    try:
        async with NormattivaClient(
            base_url=settings.normattiva_base_url,
            timeout=settings.normattiva_timeout,
            tentativi=settings.normattiva_tentativi,
        ) as client:
            job = SyncJob(
                repo=MySqlRepository(engine),
                client=client,
                oggi=datetime.now(settings.tz).date(),
                giorni_iniziali=settings.sync_giorni_iniziali,
                finestra_giorni=settings.sync_finestra_giorni,
                pausa_secondi=settings.sync_pausa_secondi,
                avvisi=avvisi,
            )
            esito = await job.esegui()
    except NormattivaError:
        log.exception("Aggiornamento interrotto")
        return 2
    finally:
        await engine.dispose()
        if engine_nocobase is not None:
            await engine_nocobase.dispose()

    log.info(
        "Esito %s: %d atti modificati, %d articoli controllati, %d aggiornati, %d errori",
        esito.stato,
        esito.atti_modificati,
        esito.articoli_controllati,
        esito.articoli_aggiornati,
        len(esito.errori),
    )
    for errore in esito.errori:
        log.warning(errore)
    return 0 if esito.stato == "OK" else 1


if __name__ == "__main__":
    configura_da_ambiente()
    sys.exit(asyncio.run(main()))
