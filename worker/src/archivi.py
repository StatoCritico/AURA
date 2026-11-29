"""Lavori di Archivi (coda "archivi", tabella archivi_lavori, progettazione/aura_pacchetti.md):

- AGGIORNAMENTO: "Aggiorna ora" di una fonte. Per Normattiva esegue subito lo stesso programma
  del CronJob notturno (normattiva-sync, copiato nell'immagine del worker in /app/normattiva_sync)
  in un processo separato: stessa logica, stesso registro (tabella normattiva_sync);
- MEF_SCARICA: scarica dal sito del MEF il censimento dell'anno (predefinito il file degli enti del
  Servizio sanitario), tiene le righe dell'ente (codice fiscale) e le salva in mef_immobili.

Un lavoro può durare più del consumer_timeout di RabbitMQ (30 minuti): il messaggio si conferma
subito dopo la presa in carico e il lavoro prosegue in un task; lo stato resta nel database.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shlex
import socket
import sys
from datetime import datetime, timedelta

import httpx
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.archivi import mef
from common.archivi.modelli import FonteAggiornamento, LavoroArchivi, TipoFonte, TipoLavoroArchivi
from common.patrimonio import import_mef

log = logging.getLogger("worker.archivi")

COMANDO_NORMATTIVA = os.environ.get("ARCHIVI_COMANDO_NORMATTIVA") or f"{sys.executable} /app/normattiva_sync"
TEMPO_MASSIMO = timedelta(seconds=int(os.environ.get("ARCHIVI_TEMPO_MASSIMO", str(4 * 3600))))
ESITI_SYNC = {0: "OK", 1: "PARZIALE"}  # codici di uscita di normattiva-sync; gli altri: ERRORE


def _ora() -> datetime:
    return datetime.now().replace(microsecond=0)


class LavoriArchivi:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], comando_normattiva: str | None = None,
                 http: httpx.AsyncClient | None = None):
        self.sessionmaker = sessionmaker
        self.comando_normattiva = comando_normattiva or COMANDO_NORMATTIVA
        self.http = http
        self.nome = socket.gethostname()
        self._in_corso: set[asyncio.Task] = set()

    async def gestisci(self, dati: dict) -> None:
        """Messaggio della coda: presa in carico e lavoro in un task (vedi docstring del modulo)."""
        lavoro_id = dati["lavoro_id"]
        if not await self.prendi_in_carico(lavoro_id):
            return
        task = asyncio.create_task(self.elabora(lavoro_id))
        self._in_corso.add(task)
        task.add_done_callback(self._in_corso.discard)

    async def attendi_tutti(self) -> None:
        if self._in_corso:
            await asyncio.gather(*self._in_corso, return_exceptions=True)

    async def prendi_in_carico(self, lavoro_id: str) -> bool:
        """IN_CODA → IN_CORSO; anche un IN_CORSO oltre il tempo massimo (worker terminato)."""
        limite = _ora() - TEMPO_MASSIMO
        async with self.sessionmaker() as db:
            q = select(LavoroArchivi).where(
                LavoroArchivi.id == lavoro_id,
                or_(LavoroArchivi.stato == "IN_CODA",
                    (LavoroArchivi.stato == "IN_CORSO") & (LavoroArchivi.avviato_il < limite)),
            )
            if db.bind.dialect.name != "sqlite":
                q = q.with_for_update(skip_locked=True)
            lavoro = await db.scalar(q)
            if lavoro is None:
                log.debug("Lavoro di Archivi %s non in coda: ignorato", lavoro_id)
                return False
            lavoro.stato, lavoro.worker, lavoro.avviato_il = "IN_CORSO", self.nome, _ora()
            lavoro.tentativi += 1
            await db.commit()
            log.info("Lavoro di Archivi %s (%s) preso in carico", lavoro.id, lavoro.tipo)
            return True

    async def elabora(self, lavoro_id: str) -> None:
        async with self.sessionmaker() as db:
            lavoro = await db.get(LavoroArchivi, lavoro_id)
            if lavoro is None:
                return
            tipo, richiesta, fonte_id, ente_id = lavoro.tipo, dict(lavoro.richiesta or {}), lavoro.fonte_id, lavoro.ente_id
        try:
            if tipo == TipoLavoroArchivi.AGGIORNAMENTO:
                esito, risultato = await self._aggiorna_fonte(fonte_id)
            elif tipo == TipoLavoroArchivi.MEF_SCARICA:
                esito, risultato = await self._scarica_mef(ente_id, richiesta)
            else:
                esito, risultato = "ERRORE", {"messaggio": f"Tipo di lavoro sconosciuto: {tipo}"}
        except Exception as e:  # noqa: BLE001 - qualunque errore chiude il lavoro con il motivo
            log.exception("Lavoro di Archivi %s fallito", lavoro_id)
            esito, risultato = "ERRORE", {"messaggio": str(e) or type(e).__name__}
        async with self.sessionmaker() as db:
            lavoro = await db.get(LavoroArchivi, lavoro_id)
            if lavoro is None:
                return
            lavoro.stato = "ERRORE" if esito == "ERRORE" else "COMPLETATA"
            lavoro.risultato = risultato | {"esito": esito}
            lavoro.errore = risultato.get("messaggio") if esito == "ERRORE" else None
            lavoro.completato_il = _ora()
            if fonte_id:
                fonte = await db.get(FonteAggiornamento, fonte_id)
                if fonte is not None:
                    fonte.ultimo_esito = esito
                    fonte.ultimo_messaggio = (risultato.get("messaggio") or "")[:4000] or None
            await db.commit()
        log.info("Lavoro di Archivi %s concluso: %s", lavoro_id, esito)

    async def _aggiorna_fonte(self, fonte_id: str | None) -> tuple[str, dict]:
        async with self.sessionmaker() as db:
            fonte = await db.get(FonteAggiornamento, fonte_id) if fonte_id else None
            if fonte is None:
                return "ERRORE", {"messaggio": "Fonte non trovata"}
            fonte.ultimo_avvio = _ora()
            tipo = fonte.tipo
            await db.commit()
        if tipo != TipoFonte.NORMATTIVA:
            return "ERRORE", {"messaggio": f"Nessun aggiornamento disponibile per le fonti di tipo {tipo}"}
        return await self._esegui_comando(self.comando_normattiva)

    async def _esegui_comando(self, comando: str) -> tuple[str, dict]:
        """Esegue il comando (normattiva-sync) e ne riporta codice di uscita e ultime righe."""
        log.info("Avvio di %s", comando)
        proc = await asyncio.create_subprocess_exec(
            *shlex.split(comando), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        try:
            uscita, _ = await asyncio.wait_for(proc.communicate(), timeout=TEMPO_MASSIMO.total_seconds())
        except TimeoutError:
            proc.kill()
            await proc.wait()
            return "ERRORE", {"messaggio": f"Aggiornamento interrotto dopo {TEMPO_MASSIMO}"}
        righe = uscita.decode("utf-8", errors="replace").strip().splitlines()
        esito = ESITI_SYNC.get(proc.returncode, "ERRORE")
        return esito, {"codice_uscita": proc.returncode, "messaggio": "\n".join(righe[-15:])}

    async def _scarica_mef(self, ente_id: str | None, richiesta: dict) -> tuple[str, dict]:
        if not ente_id:
            return "ERRORE", {"messaggio": "Ente non indicato"}
        anno = int(richiesta.get("anno") or import_mef.ANNO_PREDEFINITO)
        cf = richiesta.get("codice_fiscale") or import_mef.CF_AUSL_ROMAGNA
        http = self.http or httpx.AsyncClient(timeout=300, follow_redirects=True)
        try:
            nome, dati = await import_mef.scarica(http, anno, richiesta.get("file"))
        finally:
            if self.http is None:
                await http.aclose()
        righe = await asyncio.to_thread(import_mef.leggi_file, nome, dati)
        dell_ente = import_mef.filtra_ente(righe, cf=cf)
        if not dell_ente:
            return "ERRORE", {"messaggio": f"Nessuna riga per il codice fiscale {cf} in {nome} ({len(righe)} righe)"}
        async with self.sessionmaker() as db:
            n = await mef.salva_censimento(db, ente_id, anno, dell_ente)
            await db.commit()
        return "OK", {"messaggio": f"{n} righe dell'ente da {nome}", "file": nome, "righe": n,
                      "righe_file": len(righe), "anno": anno}
