"""Il worker di AURA con i soli lavori del BIM: stesse classi di worker/src/worker.py, senza RabbitMQ e senza i giri che escono in rete."""

import asyncio
import logging
import signal
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from bim import LavoriBim  # noqa: E402
from bim_avvisi import LavoriAvvisiBim  # noqa: E402
from bim_nuvole import LavoriNuvole  # noqa: E402

from common.config import get_settings  # noqa: E402
from common.db import crea_engine, crea_sessionmaker  # noqa: E402
from common.log import configura_da_ambiente  # noqa: E402


async def main() -> None:
    impostazioni = get_settings()
    motore = crea_engine(impostazioni.database_url)
    sessioni = crea_sessionmaker(motore)
    lavori, avvisi, nuvole = LavoriBim(sessioni, impostazioni), LavoriAvvisiBim(sessioni), LavoriNuvole(sessioni, impostazioni)
    fine = asyncio.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(s, fine.set)
    while not fine.is_set():  # come Worker.manutenzione, una volta al minuto
        lavori.controlla()
        nuvole.controlla()
        try:
            await avvisi.controlla()
        except Exception:
            logging.exception("Errore negli avvisi")
        try:
            await asyncio.wait_for(fine.wait(), 60)
        except TimeoutError:
            pass
    await lavori.ferma()
    await nuvole.ferma()
    await motore.dispose()


configura_da_ambiente()
asyncio.run(main())
