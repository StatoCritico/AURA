"""Avvio del worker (verifiche degli atti, lavori della trasparenza, azioni dell'assistente,
strumenti): `python /app`
(esegue questo file; `src` è piatto).

Gestisce SIGTERM (arresto del pod): termina la verifica in corso e poi esce.
Il file di heartbeat è usato dalla liveness probe di Kubernetes.
"""

import asyncio
import signal

import httpx
from pathlib import Path

from common.coda import Coda
from common.config import get_settings
from common.documenti import DocumentiClient
from common.db import crea_engine, crea_sessionmaker
from common.llm import crea_llm
from common.log import configura_da_ambiente
from common.normattiva import NormattivaClient
from common import riservatezza
from worker import Worker


async def main() -> None:
    settings = get_settings()
    engine = crea_engine(settings.database_url)
    normattiva = NormattivaClient(
        base_url=settings.normattiva_base_url,
        timeout=settings.normattiva_timeout,
        tentativi=settings.normattiva_tentativi,
    )
    llm = crea_llm(settings)
    # AURA: controllo delle uscite verso l'esterno; nei lavori «chiedi» = blocca (nessuno conferma)
    riservatezza.configura(crea_sessionmaker(engine), settings, lavoro=True)
    coda = Coda(settings.rabbitmq_url, settings.rabbitmq_prefisso)
    documenti = DocumentiClient(settings.documenti_url, timeout=settings.documenti_timeout)
    # azioni dell'assistente e pagine scansionate lette dal RAG dell'ente
    rag_http = httpx.AsyncClient(timeout=settings.rag_timeout)
    worker = Worker(
        crea_sessionmaker(engine),
        normattiva,
        llm,
        settings,
        coda,
        heartbeat=Path(settings.worker_heartbeat),
        documenti=documenti,
        rag_http=rag_http,
    )

    loop = asyncio.get_running_loop()
    for segnale in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(segnale, worker.ferma)
    try:
        await worker.esegui()
    finally:
        await coda.chiudi()
        await documenti.close()
        await rag_http.aclose()
        await llm.close()
        await normattiva.close()
        await engine.dispose()


if __name__ == "__main__":
    configura_da_ambiente()
    asyncio.run(main())
