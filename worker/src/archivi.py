"""Lavori di Archivi (coda "archivi", tabella archivi_lavori, progettazione/aura_pacchetti.md):

- AGGIORNAMENTO: "Aggiorna ora" di una fonte. Per Normattiva esegue subito lo stesso programma
  del CronJob notturno (normattiva-sync, copiato nell'immagine del worker in /app/normattiva_sync)
  in un processo separato: stessa logica, stesso registro (tabella normattiva_sync);
- MEF_SCARICA: scarica dal sito del MEF il censimento dell'anno (predefinito il file degli enti del
  Servizio sanitario), tiene le righe dell'ente (codice fiscale) e le salva in mef_immobili;
- POPOLA_SCARICA: «Popola da banche dati» (common/archivi/popola.py): scarica dalla fonte della
  tipologia e salva le righe in popola_dati, da confrontare poi con le tabelle dei dati (anteprima nell'API):
  COMUNI dall'elenco ISTAT, CATASTO dalle particelle di Zornade (server MCP configurato in Archivi),
  ANAC (contratti e operatori) dai file mensili dei CIG e dagli aggiudicatari della BDNCP,
  POSIZIONI dall'indirizzario regionale dell'ANNCSU (common/archivi/anncsu.py): abbina le sedi della
  richiesta (preparate dall'API, il worker non legge le tabelle dei dati) ai civici e salva una riga per sede.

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

from common.archivi import anac, anncsu, istat, mef, popola, zornade
from common import riservatezza
from common.archivi.modelli import FonteAggiornamento, LavoroArchivi, ServerMcp, TipoFonte, TipoLavoroArchivi
from common.patrimonio import import_mef

log = logging.getLogger("worker.archivi")

COMANDO_NORMATTIVA = os.environ.get("ARCHIVI_COMANDO_NORMATTIVA") or f"{sys.executable} /app/normattiva_sync"
TEMPO_MASSIMO = timedelta(seconds=int(os.environ.get("ARCHIVI_TEMPO_MASSIMO", str(4 * 3600))))
ESITI_SYNC = {0: "OK", 1: "PARZIALE"}  # codici di uscita di normattiva-sync; gli altri: ERRORE


def _ora() -> datetime:
    return datetime.now().replace(microsecond=0)


class LavoriArchivi:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], comando_normattiva: str | None = None,
                 http: httpx.AsyncClient | None = None, chiave_cifratura: str | None = None):
        self.sessionmaker = sessionmaker
        self._chiave_cifratura = chiave_cifratura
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
            elif tipo == TipoLavoroArchivi.POPOLA_SCARICA:
                esito, risultato = await self._popola(lavoro_id, ente_id, richiesta)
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
        cf = richiesta.get("codice_fiscale")
        if not cf:
            return "ERRORE", {"messaggio": "Codice fiscale dell'ente non indicato"}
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

    # --- Popola da banche dati ------------------------------------------------------------

    @property
    def chiave_cifratura(self) -> str:
        if self._chiave_cifratura is None:
            from common.config import get_settings

            self._chiave_cifratura = get_settings().chiave_cifratura
        return self._chiave_cifratura

    async def _avanzamento(self, lavoro_id: str, testo: str) -> None:
        """Messaggio di avanzamento visibile nella pagina mentre il lavoro è in corso."""
        async with self.sessionmaker() as db:
            lavoro = await db.get(LavoroArchivi, lavoro_id)
            if lavoro is not None:
                lavoro.risultato = {"messaggio": testo}
                await db.commit()

    async def _popola(self, lavoro_id: str, ente_id: str | None, richiesta: dict) -> tuple[str, dict]:
        if not ente_id:
            return "ERRORE", {"messaggio": "Ente non indicato"}
        tipologia = richiesta.get("tipologia")
        http = self.http or httpx.AsyncClient(timeout=httpx.Timeout(300, connect=30), follow_redirects=True)
        try:
            if tipologia == popola.COMUNI:
                return await self._popola_comuni(http, lavoro_id, ente_id, richiesta)
            if tipologia == popola.CATASTO:
                return await self._popola_catasto(http, lavoro_id, ente_id, richiesta)
            if tipologia == popola.POSIZIONI:
                return await self._popola_posizioni(http, lavoro_id, ente_id, richiesta)
            if tipologia in ("ANAC", popola.CONTRATTI, popola.OPERATORI):
                return await self._popola_anac(http, lavoro_id, ente_id, richiesta)
            return "ERRORE", {"messaggio": f"Tipologia sconosciuta: {tipologia}"}
        finally:
            if self.http is None:
                await http.aclose()

    async def _popola_comuni(self, http, lavoro_id: str, ente_id: str, richiesta: dict) -> tuple[str, dict]:
        url = richiesta.get("url") or istat.URL_ISTAT
        nome, dati = await istat.scarica(http, url)
        righe = await asyncio.to_thread(istat.leggi_elenco, nome, dati)
        per_chiave = {popola.norma_istat(r["codice_istat"]): r for r in righe}
        async with self.sessionmaker() as db:
            n = await popola.salva(db, ente_id, popola.COMUNI, per_chiave, url, lavoro_id)
            await db.commit()
        regioni = len({r["regione"] for r in righe})
        return "OK", {"messaggio": f"{n} comuni di {regioni} regioni dall'elenco ISTAT", "righe": n, "file": nome}

    async def _popola_catasto(self, http, lavoro_id: str, ente_id: str, richiesta: dict) -> tuple[str, dict]:
        async with self.sessionmaker() as db:
            server = await db.scalar(select(ServerMcp).where(ServerMcp.codice == zornade.CODICE_SERVER))
        if server is None or not server.url:
            return "ERRORE", {"messaggio": "Server MCP «zornade» non configurato (Archivi → Server MCP)"}
        if not server.segreto_cifrato:
            return "ERRORE", {"messaggio": "Manca la chiave API di Zornade (Archivi → Server MCP)"}
        intestazioni = zornade.intestazioni(server.intestazione, server.segreto_cifrato, self.chiave_cifratura)
        comune, comune_id = richiesta["comune"], int(richiesta["comune_id"])
        fogli = [f.strip() for f in str(richiesta.get("foglio") or "").split(",") if f.strip()]
        # AURA riservatezza: i parametri della ricerca escono verso il server (se esterno)
        decisione = await riservatezza.consenti_uscita(
            riservatezza.Destinazione(nome=f"Server MCP {server.nome}", tipo=riservatezza.MCP, url=server.url,
                                      interna=server.esterno is False),
            {k: richiesta.get(k) for k in ("comune", "foglio", "particella", "sezione")}, ente=ente_id,
            contesto=riservatezza.ContestoUscita(contesto="popola catasto", lavoro=True))  # fmt: skip
        if not decisione.consentita:
            return "ERRORE", {"messaggio": f"Richiesta a {server.nome} non inviata: {decisione.motivo}"}
        trovate: dict[str, dict] = {}
        meta: dict = {}
        for i, foglio in enumerate(fogli, 1):
            await self._avanzamento(lavoro_id, f"Foglio {foglio} ({i} di {len(fogli)})")
            particelle, meta = await zornade.cerca(server.url, intestazioni, comune, foglio, richiesta.get("particella"),
                                                   richiesta.get("sezione"), http=http)  # fmt: skip
            trovate |= popola.righe_catasto(particelle, comune_id, comune)
        async with self.sessionmaker() as db:
            n = await popola.salva(db, ente_id, popola.CATASTO, trovate, f"Zornade: {comune}, fogli {', '.join(fogli)}",
                                   lavoro_id)  # fmt: skip
            await db.commit()
        return "OK", {"messaggio": f"{n} particelle di {comune} (fogli {', '.join(fogli)}) da Zornade", "righe": n,
                      "licenze": meta.get("licenses")}  # fmt: skip

    async def _popola_anac(self, http, lavoro_id: str, ente_id: str, richiesta: dict) -> tuple[str, dict]:
        anno = int(richiesta.get("anno") or datetime.now().year - 1)
        cf = richiesta.get("codice_fiscale")
        if not cf:
            return "ERRORE", {"messaggio": "Codice fiscale dell'ente non indicato"}
        mesi = [int(m) for m in richiesta.get("mesi") or []] or None
        contratti, letti = await anac.scarica_anno(http, anno, cf, mesi, lambda t: self._avanzamento(lavoro_id, t),
                                                   cartella=os.environ.get("ARCHIVI_TMP") or None)  # fmt: skip
        operatori = anac.operatori_da_contratti(contratti)
        fonte = f"ANAC BDNCP {anno}, stazione appaltante {cf}"
        async with self.sessionmaker() as db:
            n = await popola.salva(db, ente_id, popola.CONTRATTI, contratti, fonte, lavoro_id)
            m = await popola.salva(db, ente_id, popola.OPERATORI, operatori, fonte, lavoro_id)
            await db.commit()
        return "OK", {"messaggio": f"{n} CIG del {anno} della stazione appaltante {cf} e {m} aggiudicatari "
                                   f"({len(letti)} file letti)", "righe": n, "operatori": m, "anno": anno}

    async def _popola_posizioni(self, http, lavoro_id: str, ente_id: str, richiesta: dict) -> tuple[str, dict]:
        sedi = richiesta.get("sedi") or []
        if not sedi:
            return "ERRORE", {"messaggio": "Nessuna sede da abbinare nella richiesta"}
        url = anncsu.url_regione(richiesta.get("url"), richiesta.get("regione"))
        esiti, indice = await anncsu.scarica_e_abbina(http, url, sedi, lambda t: self._avanzamento(lavoro_id, t),
                                                      cartella=os.environ.get("ARCHIVI_TMP") or None)  # fmt: skip
        conta = anncsu.riepilogo(esiti.values())
        fonte = f"ANNCSU {indice.file or url}"
        async with self.sessionmaker() as db:
            n = await popola.salva(db, ente_id, popola.POSIZIONI, esiti, fonte, lavoro_id)
            lavoro = await db.get(LavoroArchivi, lavoro_id)
            if lavoro is not None:  # l'elenco delle sedi non serve più: resta il numero
                lavoro.richiesta = {k: v for k, v in (lavoro.richiesta or {}).items() if k != "sedi"} | {"sedi": len(sedi)}
            await db.commit()
        comuni = len({s.get("istat") for s in sedi if s.get("istat")})
        return "OK", {
            "messaggio": f"{n} sedi abbinate all'indirizzario ANNCSU ({indice.file}): {conta[anncsu.ESATTO]} con il civico "
                         f"esatto, {conta[anncsu.VICINO]} con un civico vicino, {conta[anncsu.VIA]} solo con la via, "
                         f"{conta[anncsu.NON_TROVATA]} non trovate; {indice.civici} civici letti di {comuni} comuni",
            "righe": n, "conteggi": conta, "civici": indice.civici, "file": indice.file,
        }  # fmt: skip
