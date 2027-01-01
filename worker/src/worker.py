"""Worker delle verifiche: riceve il lavoro dalle code RabbitMQ (common/coda.py).

- coda "convertiti": il converter ha trasformato in Markdown il file di un atto; il
  worker salva il testo e avvia la verifica (o registra l'errore di conversione). Lo
  stesso per il testo di una norma inserita manualmente, che resta da confermare. Se il
  file ha pagine scansionate il converter non lo legge (non ha un OCR): il worker lo manda
  alla conversione del RAG dell'ente (common/scansioni.py), senza fermare la coda;
- coda "verifica": rianalisi di un atto o verifica di una bozza;
- coda "trasparenza": analisi ed estrazioni del modulo trasparenza (trasparenza.py);
- coda "assistente": azioni dell'assistente sui documenti (assistente.py), con un turno
  proprio: l'utente le aspetta, non devono restare dietro alle verifiche;
- coda "strumenti": PDF da rendere modificabili (strumenti.py), fatti dal converter, con un
  turno proprio: possono durare minuti e non devono fermare il resto.

Lo stato resta nel database: la presa in carico usa SELECT ... FOR UPDATE SKIP LOCKED,
quindi un messaggio duplicato o più repliche del worker non elaborano due volte la stessa
verifica. Ogni minuto il worker:
- rimette in coda le verifiche "IN_CORSO" abbandonate (worker terminato);
- reinvia sulle code i lavori fermi da più di WORKER_REINVIO_MINUTI (messaggio perso o
  RabbitMQ non raggiungibile quando l'API ha provato a inviarlo);
- invia le email in coda (notifiche_email, common/posta.py) con l'SMTP di ogni ente;
- fa il giro dei temi sorvegliati dovuti (common/monitoraggio/temi.py: novità da Normattiva,
  classificazione con il modello interno, riepilogo agli iscritti);
- cancella ricerche registrate e feedback scaduti (common/registro_ricerche.py);
- esegue i giri dei webhook rimasti in coda (Archivi → Webhook, webhook.py);
- di notte prepara i contorni catastali delle sedi per la mappa del Patrimonio (contorni.py);
- ogni 7 giorni aggiorna i codici Belfiore dei comuni dall'elenco dell'ISTAT (belfiore.py);
- tiene accesa la coda del BIM: conversioni degli IFC, clash, confronti, IDS (bim.py), controlli automatici a ogni versione nuova
  (bim_automazioni.py), e ogni notte confronta le versioni
  della libreria con il registro npm (bim_aggiornamenti.py, e-mail il lunedì solo se ce n'è una nuova);
- segna scadute le convenzioni di fornitura dell'energia finite (energia.py);
- raggruppa per persona gli avvisi del BIM (segnalazioni, approvazioni, scadenze) in una sola e-mail (bim_avvisi.py);
- verifica i collegamenti con gli ACDat esterni all'avvio e ogni giorno, prende segnalazioni e documenti (acdat.py);
- copia i contratti dell'ente dagli open data di ANAC (anac.py, server MCP mcp-anac);
- ricostruisce la corrispondenza dei contratti e la incrocia con il protocollo (corrispondenza.py, server MCP mcp-protocollo);
- ogni notte controlla se i dati SISEPS (posti letto, degenze) sono variati e li scarica se variati e
  almeno ogni settimana (siseps.py, server MCP mcp-siseps);
- prova ogni 5 minuti il modello di IA interno e avvisa gli amministratori se è fermo (modello_ia.py);
- controlla le pagine degli obblighi di pubblicazione (ogni notte e con «Controlla ora») e il lunedì manda le
  scadenze (trasparenza_sito.py, Trasparenza → Obblighi);
- legge il gestionale contabile (contabilita.py, Contabilità → Gestionale contabile) se il collegamento è attivo e ha un intervallo;
- controlla ogni giorno i siti ufficiali dei prezzari regionali accesi (prezzari_fonti.py, Contabilità → Prezzari → Aggiornamenti);
- scarica i CCNL dall'Archivio del CNEL (ccnl.py): ogni CCNL_AGGIORNA_GIORNI giorni e con «Aggiorna ora»;
- vocabolario CPV: carica il seme se la tabella è vuota, esegue «Controlla ora» e il controllo mensile
  della versione pubblicata nel repository di AURA (cpv.py, common/cpv/aggiornamento.py);
- avvia il giro dell'assistente specialistico (specialistica.py): quello notturno dopo
  SPECIALISTICA_ORA_NOTTURNA e quelli chiesti con «Aggiorna ora» (anche dalla coda «archivi»);
- una volta al giorno elimina le copie delle versioni dei documenti più vecchie di
  AURA_VERSIONI_ANNI anni (R2, common/versioni.pulisci_copie; mai i file della cartella CONTRATTI);
- ogni ora toglie i file delle macro dopo 7 giorni e le esecuzioni ferme da 90 (common/macro/modelli.py).
"""

from __future__ import annotations

import asyncio
import logging
import socket
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import undefer

from common import archivio, coda, posta, registro_ricerche, riservatezza, scansioni
from common import registro_ia  # S2: registro delle attività svolte con l'IA
from common import versioni  # R2: cronologia delle versioni
from common.coda import Coda
from common.config import Settings
from common.documenti import PAGINE_SCANSIONATE
from common.archivi import monitor
from common.macro.modelli import pulisci as pulisci_macro
from common.monitoraggio import temi as temi_sorvegliati
from common.llm import LlmClient
from common.models import (
    AssistenteLavoro,
    AttoControllato,
    Bozza,
    Checklist,
    Ente,
    NormaTestoCaricato,
    StatoTestoNorma,
    StatoVerifica,
    StrumentoLavoro,
    TrasparenzaLavoro,
    User,
    Verifica,
)
from common.normattiva import NormattivaClient
from common.verifica import analizza
from archivi import LavoriArchivi
from webhook import LavoriWebhook
from belfiore import LavoriBelfiore
from anac import LavoriAnac
from prezzari_fonti import LavoriPrezzari  # prezzari regionali dai siti ufficiali (23/12/2026)
from corrispondenza import LavoriCorrispondenza
from computi_pdf import LavoriComputiPdf  # computi letti da PDF lunghi o scansionati (31/12/2026)
from contabilita import LavoriContabilita  # gestionale contabile (23/12/2026)
from siseps import LavoriSiseps
from ccnl import LavoriCcnl
from trasparenza_sito import LavoriTrasparenzaSito  # Trasparenza → Obblighi (22/12/2026)
from modello_ia import ControlloModello  # avviso se il modello interno è fermo (22/12/2026)
from affitti import LavoriAffitti  # Affitti (23/12/2026)
from prevenzione_incendi import LavoriPrevenzioneIncendi  # Prev. incendi (21/12/2026)
from scadenzario import LavoriScadenzario  # AURA-Home, scadenzario unico (31/12/2026)
from sottoscrizioni import LavoriSottoscrizioni  # Manutenzione, Referenti (25/12/2026)
from energia import LavoriEnergia  # Energia, convenzioni di fornitura finite (30/12/2026)
from bim_aggiornamenti import LavoriAggiornamentiBim  # versioni della libreria BIM (24/12/2026)
from cpv import LavoriCpv
from contorni import LavoriContorni
from bim_avvisi import LavoriAvvisiBim  # avvisi per e-mail del BIM (25/12/2026)
from bim import LavoriBim  # conversioni IFC, clash e confronti (24/12/2026)
from bim_correzioni import LavoriCorrezioni  # BIM: dati degli IFC corretti da Excel (31/12/2026)
from bim_nuvole import LavoriNuvole  # BIM, rilievi: preparazione delle nuvole di punti (25/12/2026)
from bim_piante import LavoriPiante  # BIM: lettura delle piante DXF (31/12/2026)
from acdat import LavoriAcdat  # collegamenti con ACDat esterni (24/12/2026)
from specialistica import LavoriSpecialistica
from common.embedding import crea_embedding
from assistente import LavoriAssistente
from documentali import LavoriDocumentali  # tabelle di estrazione, linee guida, controllo prima della firma (31/12/2026)
from strumenti import LavoriStrumenti
from garanzie import LavoriGaranzie  # Contratti → Garanzie, esame delle polizze (31/12/2026)
from trasparenza import LavoriTrasparenza
from ricerca_documenti import LavoriRicercaDocumenti  # A2: testi dei documenti per la ricerca

log = logging.getLogger("worker")


def _ora() -> datetime:
    return datetime.now().replace(microsecond=0)


class _Contesti:
    """S2: più contesti (`with`) come uno solo, per `with await self._contesto(...)`."""

    def __init__(self, *contesti):
        self._contesti = contesti
        self._pila = None

    def __enter__(self):
        from contextlib import ExitStack

        self._pila = ExitStack()
        for c in self._contesti:
            self._pila.enter_context(c)
        return self

    def __exit__(self, *errore):
        return self._pila.__exit__(*errore)


class Worker:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        normattiva: NormattivaClient,
        llm: LlmClient | None,
        settings: Settings,
        coda: Coda,
        heartbeat: Path | None = None,
        documenti=None,
        rag_http=None,
    ):
        self.sessionmaker = sessionmaker
        self.rag_http = rag_http
        self.normattiva = normattiva
        self.llm = llm
        self.settings = settings
        self.coda = coda
        self.heartbeat = heartbeat
        self.nome = socket.gethostname()
        self._stop = asyncio.Event()
        # una verifica alla volta per processo (chiamate all'LLM, memoria)
        self._in_lavorazione = asyncio.Lock()
        self._reinviati: dict[str, datetime] = {}
        self._ritardati: set[asyncio.Task] = set()  # nuovi tentativi in attesa
        # file con pagine scansionate in lettura dal RAG ("conversione:<atto>", "norma:<id>"):
        # non si reinviano né si leggono due volte
        self._in_scansione: set[str] = set()
        self.trasparenza = LavoriTrasparenza(sessionmaker, llm, documenti, settings, rag_http)
        self.assistente = LavoriAssistente(sessionmaker, llm, rag_http, settings)
        self.documentali = LavoriDocumentali(sessionmaker, settings, llm, documenti, rag_http, normattiva)
        # un'azione dell'assistente alla volta, indipendente dalle verifiche
        self._in_lavorazione_assistente = asyncio.Lock()
        self.strumenti = LavoriStrumenti(sessionmaker, documenti, settings, rag_http)
        self._in_lavorazione_strumenti = asyncio.Lock()
        # Garanzie (31/12/2026): esame di polizze e fideiussioni, sulla stessa coda «strumenti»
        self.garanzie = LavoriGaranzie(sessionmaker, llm, settings, rag_http)
        # Archivi (AURA): aggiornamento immediato delle fonti, censimento MEF
        self.archivi = LavoriArchivi(sessionmaker)
        # Archivi → Webhook (AURA): RUP dei contratti verso Bitrix24, stessa coda «archivi»
        self.webhook = LavoriWebhook(sessionmaker, settings)
        self.contorni = LavoriContorni(sessionmaker, settings, getattr(self.webhook, "sessionmaker_dati", None))
        self.garanzie.sessionmaker_dati = getattr(self.contorni, "sessionmaker_dati", None) or sessionmaker
        # Patrimonio → Identifica (18/12/2026): codici Belfiore dei comuni dall'elenco dell'ISTAT, ogni 7 giorni
        self.belfiore = LavoriBelfiore(settings)
        # SISEPS (19/12/2026): controllo notturno e copia di posti letto e degenze per il server MCP mcp-siseps
        self.siseps = LavoriSiseps(sessionmaker, settings, getattr(self.contorni, "sessionmaker_dati", None))
        # Contratti ANAC (22/12/2026): copia locale per mcp-anac e Popola da banche dati
        self.anac = LavoriAnac(sessionmaker, settings, getattr(self.contorni, "sessionmaker_dati", None))
        # Prezzari regionali (23/12/2026): controllo quotidiano dei siti ufficiali, solo per le fonti accese
        self.prezzari = LavoriPrezzari(sessionmaker, settings)
        # Corrispondenza dei contratti e protocollo (23/12/2026)
        self.corrispondenza = LavoriCorrispondenza(sessionmaker, settings, getattr(self.contorni, "sessionmaker_dati", None))
        # Contabilità (23/12/2026): giro periodico del gestionale contabile, solo se attivo
        self.contabilita = LavoriContabilita(sessionmaker, settings, getattr(self.contorni, "sessionmaker_dati", None))
        self.computi_pdf = LavoriComputiPdf(sessionmaker, settings)
        # Prev. incendi (21/12/2026): e-mail settimanale dei rinnovi antincendio in scadenza
        self.prevenzione = LavoriPrevenzioneIncendi(sessionmaker, settings, getattr(self.contorni, "sessionmaker_dati", None))
        # Manutenzione (25/12/2026): richieste programmate di sottoscrizione dei locali medici
        self.sottoscrizioni = LavoriSottoscrizioni(sessionmaker, settings, documenti, getattr(self.contorni, "sessionmaker_dati", None))
        # Energia (30/12/2026): le convenzioni di fornitura finite passano a «scaduta»
        self.energia = LavoriEnergia(getattr(self.contorni, "sessionmaker_dati", None) or sessionmaker)
        # Affitti (23/12/2026): e-mail del lunedì con le scadenze di locazioni, condomini e aste
        self.affitti = LavoriAffitti(sessionmaker, settings, getattr(self.contorni, "sessionmaker_dati", None))
        # Trasparenza (22/12/2026): controllo delle pagine degli obblighi di pubblicazione ed e-mail del lunedì
        self.trasparenza_sito = LavoriTrasparenzaSito(sessionmaker, settings, getattr(self.contorni, "sessionmaker_dati", None))
        # Scadenzario unico (31/12/2026): e-mail del lunedì al posto delle tre qui sopra e solleciti, solo se accesi dall'amministratore
        self.scadenzario = LavoriScadenzario(sessionmaker, settings, getattr(self.contorni, "sessionmaker_dati", None),
                                             moduli=(self.prevenzione, self.affitti, self.trasparenza_sito))  # fmt: skip
        # Modello di IA interno (22/12/2026): e-mail agli amministratori se non risponde da più di 60 minuti
        self.modello_ia = ControlloModello(sessionmaker, llm, settings)
        # BIM (24/12/2026): ogni notte le versioni della libreria, e-mail il lunedì se ce n'è una nuova
        self.bim_aggiornamenti = LavoriAggiornamentiBim(sessionmaker)
        # Contratti → affidamenti (20/12/2026): CCNL dall'Archivio del CNEL
        self.ccnl = LavoriCcnl(sessionmaker)
        # vocabolario CPV (20/12/2026): seme, «Aggiorna ora», controllo mensile dall'Ufficio delle pubblicazioni UE
        self.cpv = LavoriCpv(sessionmaker)
        # BIM (24/12/2026): conversioni degli IFC, clash e confronti con il servizio `bim`
        self.bim = LavoriBim(sessionmaker, settings, sessionmaker_dati=getattr(self.contorni, "sessionmaker_dati", None))
        # BIM (25/12/2026): avvisi di segnalazioni e approvazioni, raggruppati per persona
        self.bim_avvisi = LavoriAvvisiBim(sessionmaker)
        self.bim_nuvole = LavoriNuvole(sessionmaker, settings)  # rilievi, uno per volta (25/12/2026)
        self.bim_correzioni = LavoriCorrezioni(sessionmaker, settings)
        self.bim_piante = LavoriPiante(sessionmaker, settings)
        # ACDat esterni (24/12/2026): verifica delle capacità all'avvio e ogni giorno, allineamento, documenti
        self.acdat = LavoriAcdat(sessionmaker, settings, getattr(self.contorni, "sessionmaker_dati", None))
        # Assistente specialistico (AURA): giro notturno e «Aggiorna ora»
        try:
            embedding = crea_embedding(settings)
        except ValueError:
            embedding = None
        self.specialistica = LavoriSpecialistica(sessionmaker, normattiva, settings, embedding)
        # A2: testo dei file della cartella CONTRATTI e degli atti, per la ricerca nei documenti
        self.ricerca_documenti = LavoriRicercaDocumenti(sessionmaker, settings, documenti, rag_http)
        self._ultima_pulizia_ricerche = datetime.min
        self._ultima_pulizia_versioni = datetime.min  # R2

    def ferma(self) -> None:
        self._stop.set()

    def _battito(self) -> None:
        if self.heartbeat:
            self.heartbeat.touch()

    # --- messaggi ------------------------------------------------------------------------

    async def gestisci_convertito(self, dati: dict[str, Any]) -> None:
        """Esito del converter: salva il Markdown e avvia la verifica."""
        if dati.get("codice") == PAGINE_SCANSIONATE:
            # lettura dal RAG in un task: può durare minuti e non deve fermare la coda
            chiave = f"norma:{dati['testo_norma_id']}" if dati.get("testo_norma_id") else f"conversione:{dati['atto_id']}"
            if chiave in self._in_scansione:
                log.debug("%s già in lettura dal RAG: ignorato", chiave)
                return
            self._in_scansione.add(chiave)
            task = asyncio.create_task(self._leggi_scansionato(dati, chiave))
            self._ritardati.add(task)
            task.add_done_callback(self._ritardati.discard)
            return
        if dati.get("testo_norma_id"):
            await self.gestisci_norma_convertita(dati)
            return
        async with self.sessionmaker() as db:
            atto = await db.get(AttoControllato, dati["atto_id"])
            if atto is None or atto.stato != "IN_CONVERSIONE":
                log.debug("Conversione di %s già registrata: ignorata", dati["atto_id"])
                return
            verifica = (
                await db.get(Verifica, dati["verifica_id"]) if dati.get("verifica_id") else None
            )
            if dati.get("errore"):
                atto.stato = "ERRORE_CONVERSIONE"
                if verifica is not None and verifica.stato == StatoVerifica.IN_CODA:
                    verifica.stato = StatoVerifica.ERRORE
                    verifica.errore = f"Conversione del file non riuscita: {dati['errore']}"
                await db.commit()
                log.warning("Atto %s non convertito: %s", atto.id, dati["errore"])
                return
            atto.contenuto_testo = dati["markdown"]
            atto.stato = "IN_ANALISI"
            await db.commit()
            log.info(
                "Atto %s convertito in Markdown (%d caratteri)", atto.id, len(dati["markdown"])
            )
        if dati.get("verifica_id"):
            await self.gestisci_verifica({"verifica_id": dati["verifica_id"]})

    async def _leggi_scansionato(self, dati: dict[str, Any], chiave: str) -> None:
        """File con pagine scansionate: il testo dalla conversione del RAG dell'ente, poi come
        un file convertito (o in errore, con il motivo)."""
        try:
            markdown, errore = None, None
            try:
                markdown = await self._testo_dal_rag(dati)
            except scansioni.ScansioneNonLetta as e:
                errore = str(e)
            except archivio.FileNonInArchivio:
                errore = "File non presente nell'archivio"
            await self.gestisci_convertito({**dati, "codice": None, "markdown": markdown, "errore": errore})
        except Exception:
            log.exception("Lettura dal RAG di %s non riuscita", chiave)
        finally:
            self._in_scansione.discard(chiave)

    async def _testo_dal_rag(self, dati: dict[str, Any]) -> str:
        async with self.sessionmaker() as db:
            if dati.get("testo_norma_id"):  # le norme sono di tutti: il RAG dell'ente di chi l'ha caricata
                testo = await db.get(NormaTestoCaricato, dati["testo_norma_id"])
                utente = await db.get(User, testo.caricato_da) if testo and testo.caricato_da else None
                ente_id = utente.ente_id if utente else None
            else:
                atto = await db.get(AttoControllato, dati["atto_id"])
                ente_id = atto.ente_id if atto else None
            ente = await db.get(Ente, ente_id) if ente_id else None
        rag = scansioni.rag_dell_ente(self.rag_http, ente, self.settings.chiave_cifratura)
        contenuto = await asyncio.to_thread(archivio.leggi, self.settings.archivio_dir, dati["percorso"])
        return await scansioni.testo_dal_rag(
            rag, contenuto, dati["nome_file"], timeout=self.settings.rag_conversione_timeout
        )

    async def gestisci_norma_convertita(self, dati: dict[str, Any]) -> None:
        """Testo di una norma manuale convertito: resta da rivedere e confermare nell'app."""
        async with self.sessionmaker() as db:
            testo = await db.get(NormaTestoCaricato, dati["testo_norma_id"])
            if testo is None or testo.stato != StatoTestoNorma.IN_CONVERSIONE:
                log.debug("Conversione del testo %s già registrata: ignorata", dati["testo_norma_id"])
                return
            if dati.get("errore"):
                testo.stato = StatoTestoNorma.ERRORE_CONVERSIONE
                testo.errore = dati["errore"]
                log.warning("Testo della norma %s non convertito: %s", testo.urn_atto, dati["errore"])
            else:
                testo.testo = dati["markdown"]
                testo.stato = StatoTestoNorma.DA_CONFERMARE
                log.info(
                    "Testo della norma %s convertito (%d caratteri): da confermare",
                    testo.urn_atto,
                    len(dati["markdown"]),
                )
            await db.commit()

    async def gestisci_verifica(self, dati: dict[str, Any]) -> None:
        async with self._in_lavorazione:
            if not await self.prendi_in_carico(dati["verifica_id"]):
                return
            battito = asyncio.create_task(self._battito_continuo())
            try:
                attesa = await self.elabora(dati["verifica_id"])
            finally:
                battito.cancel()
        if attesa is not None:  # errore temporaneo: nuovo tentativo dopo un'attesa crescente
            log.info("Nuovo tentativo della verifica %s tra %d s", dati["verifica_id"], attesa)
            task = asyncio.create_task(self._ripubblica(dati["verifica_id"], attesa))
            self._ritardati.add(task)
            task.add_done_callback(self._ritardati.discard)

    async def _contesto(self, modello, lavoro_id: str, nome: str):
        """Contesto delle uscite verso l'esterno (common/riservatezza) per il lavoro: il suo ente,
        con la sua modalità. Se il lavoro non si legge vale la modalità predefinita."""
        try:
            async with self.sessionmaker() as db:
                ente_id = await db.scalar(select(modello.ente_id).where(modello.id == lavoro_id))
                utente_id = await db.scalar(select(modello.utente_id).where(modello.id == lavoro_id))  # S2
        except Exception:  # noqa: BLE001 - il contesto non deve fermare il lavoro
            log.exception("Ente del lavoro %s non letto", lavoro_id)
            ente_id = utente_id = None
        # S2: anche il registro dell'IA (lavoro e utente che l'ha chiesto, common/registro_ia.py)
        return _Contesti(riservatezza.usa_contesto(ente_id=ente_id, contesto=nome, lavoro=True),
                         registro_ia.contesto_ia(oggetto=f"lavoro_{nome}", oggetto_id=lavoro_id, utente_id=utente_id))

    async def _ripubblica(self, verifica_id: str, attesa: int) -> None:
        await asyncio.sleep(attesa)
        await self.coda.pubblica(coda.VERIFICA, {"verifica_id": verifica_id})

    async def gestisci_trasparenza(self, dati: dict[str, Any]) -> None:
        """Analisi o estrazione del modulo trasparenza (una alla volta, come le verifiche)."""
        lavoro_id = dati["lavoro_id"]
        async with self._in_lavorazione:
            if not await self.trasparenza.prendi_in_carico(lavoro_id):
                return
            battito = asyncio.create_task(self._battito_continuo())
            try:
                with await self._contesto(TrasparenzaLavoro, lavoro_id, "trasparenza"):
                    attesa = await self.trasparenza.elabora(lavoro_id)
            finally:
                battito.cancel()
        if attesa is not None:
            log.info("Nuovo tentativo del lavoro %s tra %d s", lavoro_id, attesa)
            task = asyncio.create_task(self._ripubblica_lavoro(lavoro_id, attesa))
            self._ritardati.add(task)
            task.add_done_callback(self._ritardati.discard)

    async def _ripubblica_lavoro(self, lavoro_id: str, attesa: int, nome_coda: str = coda.TRASPARENZA) -> None:
        await asyncio.sleep(attesa)
        await self.coda.pubblica(nome_coda, {"lavoro_id": lavoro_id})

    async def gestisci_assistente(self, dati: dict[str, Any]) -> None:
        """Azione dell'assistente sui documenti (Riassumi, Confronta, Estrai)."""
        if "documentale" in dati:
            return await self._gestisci_documentale(dati)
        lavoro_id = dati["lavoro_id"]
        async with self._in_lavorazione_assistente:
            if not await self.assistente.prendi_in_carico(lavoro_id):
                return
            battito = asyncio.create_task(self._battito_continuo())
            try:
                with await self._contesto(AssistenteLavoro, lavoro_id, "assistente"):
                    attesa = await self.assistente.elabora(lavoro_id)
            finally:
                battito.cancel()
        if attesa is not None:
            log.info("Nuovo tentativo dell'azione %s tra %d s", lavoro_id, attesa)
            task = asyncio.create_task(self._ripubblica_lavoro(lavoro_id, attesa, coda.ASSISTENTE))
            self._ritardati.add(task)
            task.add_done_callback(self._ritardati.discard)

    async def _gestisci_documentale(self, dati: dict[str, Any]) -> None:
        """Un passo di una tabella, di una linea guida o di un controllo prima della firma (documentali.py); il resto torna in coda."""
        async with self._in_lavorazione_assistente:
            battito = asyncio.create_task(self._battito_continuo())
            try:
                attesa = await self.documentali.gestisci(dati)
            finally:
                battito.cancel()
        if attesa == 0:
            await self.coda.pubblica(coda.ASSISTENTE, dati)
        elif attesa is not None:
            task = asyncio.create_task(self._ripubblica_documentale(dati, attesa))
            self._ritardati.add(task)
            task.add_done_callback(self._ritardati.discard)

    async def _ripubblica_documentale(self, dati: dict[str, Any], attesa: int) -> None:
        await asyncio.sleep(attesa)
        await self.coda.pubblica(coda.ASSISTENTE, dati)

    async def gestisci_strumento(self, dati: dict[str, Any]) -> None:
        """Lavoro degli strumenti (PDF da rendere modificabile), uno alla volta; {"esame_garanzia_id"}: esame di una polizza."""
        if "esame_garanzia_id" in dati:
            async with self._in_lavorazione_strumenti:
                battito = asyncio.create_task(self._battito_continuo())
                try:
                    await self.garanzie.elabora(dati["esame_garanzia_id"])
                finally:
                    battito.cancel()
            return
        lavoro_id = dati["lavoro_id"]
        async with self._in_lavorazione_strumenti:
            if not await self.strumenti.prendi_in_carico(lavoro_id):
                return
            battito = asyncio.create_task(self._battito_continuo())
            try:
                with await self._contesto(StrumentoLavoro, lavoro_id, "strumenti"):
                    attesa = await self.strumenti.elabora(lavoro_id)
            finally:
                battito.cancel()
        if attesa is not None:
            log.info("Nuovo tentativo del lavoro %s tra %d s", lavoro_id, attesa)
            task = asyncio.create_task(self._ripubblica_lavoro(lavoro_id, attesa, coda.STRUMENTI))
            self._ritardati.add(task)
            task.add_done_callback(self._ritardati.discard)

    # --- verifica --------------------------------------------------------------------------

    async def _battito_continuo(self) -> None:
        """Durante una verifica lunga il processo è vivo: la liveness probe non deve fermarlo."""
        while True:
            self._battito()
            await asyncio.sleep(30)

    async def prendi_in_carico(self, verifica_id: str) -> bool:
        async with self.sessionmaker() as db:
            query = select(Verifica).where(
                Verifica.id == verifica_id, Verifica.stato == StatoVerifica.IN_CODA
            )
            if db.bind.dialect.name != "sqlite":
                query = query.with_for_update(skip_locked=True)
            verifica = await db.scalar(query)
            if verifica is None:
                log.debug("Verifica %s non in coda (già presa o conclusa): ignorata", verifica_id)
                return False
            verifica.stato = StatoVerifica.IN_CORSO
            verifica.worker = self.nome
            verifica.avviata_il = _ora()
            verifica.tentativi += 1
            await db.commit()
            log.info("Verifica %s presa in carico (tentativo %d)", verifica.id, verifica.tentativi)
            return True

    async def _testo(self, db: AsyncSession, verifica: Verifica) -> str:
        if verifica.bozza_id:
            bozza = await db.get(Bozza, verifica.bozza_id)
            return (bozza.contenuto_testo or "") if bozza else ""
        atto = await db.scalar(
            select(AttoControllato)
            .where(AttoControllato.id == verifica.atto_controllato_id)
            .options(undefer(AttoControllato.contenuto_testo))
        )
        return (atto.contenuto_testo or "") if atto else ""

    async def elabora(self, verifica_id: str) -> int | None:
        """Esegue la verifica; se fallisce e va ritentata restituisce i secondi di attesa."""
        async with self.sessionmaker() as db:
            verifica = await db.get(Verifica, verifica_id)
            try:
                testo = await self._testo(db, verifica)
                if not testo.strip():
                    raise ValueError("L'atto non contiene testo analizzabile")
                log.debug(
                    "Verifica %s: %s, schede %s, data di riferimento %s",
                    verifica_id,
                    f"bozza {verifica.bozza_id}"
                    if verifica.bozza_id
                    else f"atto {verifica.atto_controllato_id}",
                    ", ".join(verifica.checklist_ids or []) or "nessuna",
                    verifica.data_riferimento,
                )
                schede = [
                    c
                    for c in [await db.get(Checklist, i) for i in verifica.checklist_ids or []]
                    if c is not None
                ]
                with riservatezza.usa_contesto(ente_id=verifica.ente_id, contesto="verifica", lavoro=True), \
                        registro_ia.contesto_ia(oggetto="verifica", oggetto_id=verifica.id,
                                                utente_id=verifica.richiesta_da):  # S2: registro dell'IA
                    risultato = await analizza(
                        db,
                        self.normattiva,
                        self.llm,
                        testo,
                        verifica.data_riferimento,
                        schede,
                        self.settings,
                        ente_id=verifica.ente_id,
                    )
                verifica.esito_riferimenti = risultato.esito_riferimenti()
                verifica.esito_automatico = risultato.checklist
                verifica.modello_llm = risultato.modello_llm
                verifica.stato = StatoVerifica.COMPLETATA
                verifica.errore = None
                verifica.completata_il = _ora()
                if verifica.atto_controllato_id:
                    await db.execute(
                        update(AttoControllato)
                        .where(
                            AttoControllato.id == verifica.atto_controllato_id,
                            or_(
                                AttoControllato.stato == "DA_ANALIZZARE",
                                AttoControllato.stato == "IN_ANALISI",
                            ),
                        )
                        .values(stato="ANALIZZATO")
                    )
                log.info(
                    "Verifica %s completata: %d riferimenti, %d elementi di checklist",
                    verifica_id,
                    len(risultato.riferimenti),
                    len(risultato.checklist),
                )
                attesa = None
            except Exception as e:
                log.exception("Verifica %s fallita", verifica_id)
                await db.rollback()
                verifica = await db.get(Verifica, verifica_id)
                ultimo = verifica.tentativi >= self.settings.worker_max_tentativi
                verifica.stato = StatoVerifica.ERRORE if ultimo else StatoVerifica.IN_CODA
                verifica.errore = str(e)[:2000]
                attesa = None if ultimo else 30 * verifica.tentativi
            await db.commit()
            return attesa

    async def gestisci_archivi(self, dati: dict[str, Any]) -> None:
        """Coda «archivi»: lavori di Archivi o giri dei webhook ({"giro_webhook_id"})."""
        if "giro_webhook_id" in dati:
            await self.webhook.gestisci(dati)
        elif "giro_specialistica_id" in dati:
            await self.specialistica.gestisci(dati)
        elif "computo_pdf_id" in dati:
            self.computi_pdf.controlla()
        else:
            await self.archivi.gestisci(dati)

    # --- manutenzione ---------------------------------------------------------------------

    async def recupera_bloccate(self) -> int:
        """Rimette in coda le verifiche abbandonate da un worker terminato."""
        limite = _ora() - timedelta(minutes=self.settings.worker_timeout_minuti)
        async with self.sessionmaker() as db:
            in_errore = await db.execute(
                update(Verifica)
                .where(
                    Verifica.stato == StatoVerifica.IN_CORSO,
                    Verifica.avviata_il < limite,
                    Verifica.tentativi >= self.settings.worker_max_tentativi,
                )
                .values(stato=StatoVerifica.ERRORE, errore="Tempo massimo superato")
            )
            in_coda = await db.execute(
                update(Verifica)
                .where(Verifica.stato == StatoVerifica.IN_CORSO, Verifica.avviata_il < limite)
                .values(stato=StatoVerifica.IN_CODA, worker=None)
            )
            await db.commit()
            return in_errore.rowcount + in_coda.rowcount

    def _da_reinviare(self, chiave: str, adesso: datetime, attesa: timedelta) -> bool:
        if chiave in self._in_scansione:  # non è fermo: lo sta leggendo il RAG
            return False
        ultimo = self._reinviati.get(chiave)
        if ultimo is not None and adesso - ultimo < attesa:
            return False
        self._reinviati[chiave] = adesso
        return True

    async def reinvia_fermi(self) -> int:
        """Reinvia sulle code i lavori fermi: conversioni (atti e norme manuali), verifiche,
        lavori della trasparenza, azioni dell'assistente e lavori degli strumenti."""
        attesa = timedelta(minutes=self.settings.worker_reinvio_minuti)
        adesso = _ora()
        reinviati = 0
        async with self.sessionmaker() as db:
            # created_at è scritto dal database (CURRENT_TIMESTAMP): il confronto usa il suo
            # orologio, che può avere un fuso diverso da quello del worker
            limite = await db.scalar(select(func.now(type_=DateTime))) - attesa
            righe = await db.execute(
                select(Verifica, AttoControllato)
                .outerjoin(AttoControllato, AttoControllato.id == Verifica.atto_controllato_id)
                .where(Verifica.stato == StatoVerifica.IN_CODA, Verifica.created_at < limite)
            )
            lavori = righe.all()
            testi_norme = (
                await db.scalars(
                    select(NormaTestoCaricato).where(
                        NormaTestoCaricato.stato == StatoTestoNorma.IN_CONVERSIONE,
                        NormaTestoCaricato.created_at < limite,
                    )
                )
            ).all()
        for testo in testi_norme:
            if self._da_reinviare(f"norma:{testo.id}", adesso, attesa):
                await self.coda.pubblica(
                    coda.CONVERSIONE,
                    {
                        "testo_norma_id": testo.id,
                        "percorso": testo.file_percorso,
                        "nome_file": testo.file_nome,
                    },
                )
                reinviati += 1
        for verifica, atto in lavori:
            if atto is not None and atto.stato == "IN_CONVERSIONE":
                if self._da_reinviare(f"conversione:{atto.id}", adesso, attesa):
                    await self.coda.pubblica(
                        coda.CONVERSIONE,
                        {
                            "atto_id": atto.id,
                            "verifica_id": verifica.id,
                            "percorso": atto.file_percorso,
                            "nome_file": atto.file_nome,
                        },
                    )
                    reinviati += 1
            elif self._da_reinviare(f"verifica:{verifica.id}", adesso, attesa):
                await self.coda.pubblica(coda.VERIFICA, {"verifica_id": verifica.id})
                reinviati += 1
        for lavoro_id in await self.trasparenza.fermi(attesa):
            if self._da_reinviare(f"trasparenza:{lavoro_id}", adesso, attesa):
                await self.coda.pubblica(coda.TRASPARENZA, {"lavoro_id": lavoro_id})
                reinviati += 1
        for lavoro_id in await self.assistente.fermi(attesa):
            if self._da_reinviare(f"assistente:{lavoro_id}", adesso, attesa):
                await self.coda.pubblica(coda.ASSISTENTE, {"lavoro_id": lavoro_id})
                reinviati += 1
        for dati in await self.documentali.fermi(attesa):
            if self._da_reinviare(f"{dati['documentale']}:{dati['id']}", adesso, attesa):
                await self.coda.pubblica(coda.ASSISTENTE, dati)
                reinviati += 1
        for lavoro_id in await self.strumenti.fermi(attesa):
            if self._da_reinviare(f"strumenti:{lavoro_id}", adesso, attesa):
                await self.coda.pubblica(coda.STRUMENTI, {"lavoro_id": lavoro_id})
                reinviati += 1
        for esame_id in await self.garanzie.fermi(attesa):
            if self._da_reinviare(f"garanzie:{esame_id}", adesso, attesa):
                await self.coda.pubblica(coda.STRUMENTI, {"esame_garanzia_id": esame_id})
                reinviati += 1
        return reinviati

    async def manutenzione(self) -> None:
        try:
            if recuperate := await self.recupera_bloccate():
                log.warning("%d verifiche bloccate rimesse in coda", recuperate)
            if recuperati := await self.trasparenza.recupera_bloccati():
                log.warning("%d lavori della trasparenza bloccati rimessi in coda", recuperati)
            if puliti := await self.trasparenza.pulisci_falliti():
                log.info("%d lavori della trasparenza non riusciti e scaduti eliminati", puliti)
            if recuperati := await self.assistente.recupera_bloccati():
                log.warning("%d azioni dell'assistente ferme rimesse in coda", recuperati)
            if puliti := await self.assistente.pulisci():
                log.info("%d azioni dell'assistente di più di un giorno eliminate", puliti)
            if recuperati := await self.strumenti.recupera_bloccati():
                log.warning("%d lavori degli strumenti fermi rimessi in coda", recuperati)
            if puliti := await self.strumenti.pulisci():
                log.info("%d lavori degli strumenti di più di un giorno eliminati, con i file", puliti)
            if reinviati := await self.reinvia_fermi():
                log.warning("%d lavori fermi reinviati sulle code", reinviati)
        except Exception:
            log.exception("Errore nella manutenzione della coda")
        await self.controlla_monitor()
        self.modello_ia.manutenzione()
        self.bim_aggiornamenti.manutenzione()
        await self.webhook.manutenzione()
        try:
            await self.prevenzione.controlla()
        except Exception:
            log.exception("Errore nel controllo delle scadenze antincendio")
        try:
            await self.energia.controlla()
        except Exception:
            log.exception("Errore nella scadenza delle convenzioni di fornitura")
        try:
            await self.sottoscrizioni.controlla()
        except Exception:
            log.exception("Errore nelle richieste di sottoscrizione")
        try:
            await self.affitti.controlla()
        except Exception:
            log.exception("Errore nel controllo delle scadenze degli affitti")
        self.affitti.avvia_foi()  # indice FOI dal server MCP dell'ISTAT (24/12/2026)
        try:
            await self.trasparenza_sito.manutenzione()
        except Exception:
            log.exception("Errore nel controllo degli obblighi di pubblicazione")
        try:
            await self.scadenzario.controlla()
        except Exception:
            log.exception("Errore nell'e-mail dello scadenzario")
        try:
            if self.contorni.controlla():
                log.info("Contorni catastali: avviato il giro notturno")
        except Exception:
            log.exception("Errore nell'avvio del giro notturno dei contorni")
        try:
            if self.belfiore.controlla():
                log.info("Codici Belfiore dei comuni: avviato l'aggiornamento dall'ISTAT")
        except Exception:
            log.exception("Errore nell'avvio dell'aggiornamento dei codici Belfiore")
        try:
            self.siseps.controlla()
        except Exception:
            log.exception("Errore nell'avvio del giro dei dati SISEPS")
        self.bim.controlla()
        try:
            await self.bim_avvisi.controlla()
        except Exception:
            log.exception("Errore negli avvisi del BIM")
        self.bim_nuvole.controlla()
        self.bim_correzioni.controlla()
        self.bim_piante.controlla()
        self.acdat.controlla()
        try:
            self.anac.controlla()
        except Exception:
            log.exception("Errore nell'avvio del giro dei dati ANAC")
        try:
            self.prezzari.controlla()
        except Exception:
            log.exception("Errore nell'avvio del controllo dei prezzari")
        try:
            await self.corrispondenza.controlla()
        except Exception:
            log.exception("Errore nell'avvio del giro della corrispondenza")
        try:
            self.contabilita.controlla()
        except Exception:
            log.exception("Errore nell'avvio del giro del gestionale contabile")
        self.computi_pdf.controlla()
        try:
            if await self.ccnl.manutenzione():
                log.info("CCNL: avviato l'aggiornamento dall'Archivio del CNEL")
        except Exception:
            log.exception("Errore nell'avvio dell'aggiornamento dei CCNL")
        try:
            if await self.cpv.controlla():
                log.info("Vocabolario CPV: avviato un aggiornamento")
        except Exception:
            log.exception("Errore nell'avvio dell'aggiornamento del vocabolario CPV")
        await self.specialistica.manutenzione()
        await self.controlla_temi()
        await self.invia_email()
        await self.pulisci_ricerche()
        await self.ricerca_documenti.manutenzione()  # A2: avvia il giro periodico, non lo aspetta
        await self.pulisci_versioni()  # R2
        await self.pulisci_macro()

    async def controlla_monitor(self) -> None:
        """Monitor convenzioni (Archivi): pagine segnate ("Controlla ora") e controllo notturno."""
        try:
            esiti = await monitor.controlla_dovute(self.sessionmaker)
            if esiti:
                log.info("Monitor convenzioni: %s", ", ".join(f"{n} {e.lower()}" for e, n in sorted(esiti.items())))
        except Exception:
            log.exception("Errore nel monitor delle convenzioni")

    async def controlla_temi(self) -> None:
        """Temi sorvegliati (Archivi → Aggiornamenti): giro periodico e «Controlla ora». Classifica
        le novità solo con il modello interno (mai un provider esterno)."""
        try:
            esiti = await temi_sorvegliati.giro(
                self.sessionmaker, self.normattiva, temi_sorvegliati.llm_interno(self.llm, self.settings)
            )
            if esiti["temi"]:
                log.info("Temi sorvegliati: %s", ", ".join(f"{n} {k}" for k, n in esiti.items()))
        except Exception:
            log.exception("Errore nel giro dei temi sorvegliati")

    async def pulisci_ricerche(self) -> None:
        """Una volta all'ora: ricerche registrate e feedback oltre RICERCHE_CONSERVAZIONE_MESI."""
        if datetime.now() - self._ultima_pulizia_ricerche < timedelta(hours=1):
            return
        self._ultima_pulizia_ricerche = datetime.now()
        try:
            async with self.sessionmaker() as db:
                if cancellate := await registro_ricerche.pulisci(db, self.settings.ricerche_conservazione_mesi):
                    log.info("%d ricerche registrate e feedback scaduti eliminati", cancellate)
        except Exception:
            log.exception("Errore nella pulizia delle ricerche registrate")
        # AURA: registro delle uscite verso l'esterno oltre RISERVATEZZA_CONSERVAZIONE_MESI
        try:
            async with self.sessionmaker() as db:
                if cancellate := await riservatezza.pulisci(db, self.settings.riservatezza_conservazione_mesi):
                    log.info("%d righe scadute del registro delle uscite eliminate", cancellate)
        except Exception:
            log.exception("Errore nella pulizia del registro delle uscite")
        await self.pulisci_registro_ia()  # S2

    _ultima_pulizia_registro_ia = datetime.min  # S2: per istanza dopo la prima pulizia

    async def pulisci_registro_ia(self, adesso: datetime | None = None) -> dict | None:
        """S2: una volta al giorno, le righe del registro dell'IA oltre i giorni di conservazione
        di ogni ente (predefiniti 90, 0 = mai); la pulizia si registra nel registro stesso."""
        adesso = adesso or datetime.now()
        if adesso - self._ultima_pulizia_registro_ia < timedelta(days=1):
            return None
        self._ultima_pulizia_registro_ia = adesso
        try:
            async with self.sessionmaker() as db:
                esiti = await registro_ia.pulisci(db, adesso)
            if cancellate := sum(esiti.values()):
                log.info("%d righe scadute del registro dell'IA eliminate", cancellate)
            return esiti
        except Exception:
            log.exception("Errore nella pulizia del registro dell'IA")
            return None

    _ultima_pulizia_macro = datetime.min

    async def pulisci_macro(self) -> None:
        """Una volta l'ora: file delle macro oltre 7 giorni, esecuzioni ferme da più di 90 (common/macro/modelli.py)."""
        if datetime.now() - self._ultima_pulizia_macro < timedelta(hours=1):
            return
        self._ultima_pulizia_macro = datetime.now()
        try:
            async with self.sessionmaker() as db:
                file, esecuzioni = await pulisci_macro(db, self.settings.archivio_dir)
            if file or esecuzioni:
                log.info("Macro: eliminati %d file e %d esecuzioni scadute", file, esecuzioni)
        except Exception:
            log.exception("Errore nella pulizia delle macro")

    async def pulisci_versioni(self) -> None:
        """R2 - Una volta al giorno: copie delle versioni dei documenti oltre AURA_VERSIONI_ANNI
        anni (predefinito 10, 0 = per sempre), solo se nessuna versione più recente le usa."""
        if datetime.now() - self._ultima_pulizia_versioni < timedelta(days=1):
            return
        self._ultima_pulizia_versioni = datetime.now()
        try:
            async with self.sessionmaker() as db:
                cartella = versioni.cartella_versioni(self.settings.archivio_dir)
                if eliminate := await versioni.pulisci_copie(db, cartella):
                    log.info("%d copie di versioni dei documenti scadute eliminate", eliminate)
        except Exception:
            log.exception("Errore nella pulizia delle copie delle versioni")

    async def invia_email(self) -> None:
        """Email in coda (notifiche_email) il cui momento è arrivato, con l'SMTP dell'ente."""
        try:
            inviate, fallite = await posta.invia_in_sospeso(
                self.sessionmaker, self.settings.chiave_cifratura, tentativi=self.settings.posta_tentativi,
                lotto=self.settings.posta_lotto, timeout=self.settings.posta_timeout,
            )  # fmt: skip
            if inviate or fallite:
                log.info("Email: %d inviate, %d non riuscite", inviate, fallite)
        except Exception:
            log.exception("Errore nell'invio delle email in coda")

    # --- ciclo principale -------------------------------------------------------------------

    async def esegui(self) -> None:
        # all'avvio aspetta RabbitMQ invece di fallire (es. avvio contemporaneo dei servizi)
        await self.coda.connetti(attendi=True)
        await self.coda.consuma(coda.CONVERTITI, self.gestisci_convertito)
        await self.coda.consuma(coda.VERIFICA, self.gestisci_verifica)
        await self.coda.consuma(coda.TRASPARENZA, self.gestisci_trasparenza)
        await self.coda.consuma(coda.ASSISTENTE, self.gestisci_assistente)
        await self.coda.consuma(coda.STRUMENTI, self.gestisci_strumento)
        await self.coda.consuma(coda.ARCHIVI, self.gestisci_archivi)
        log.info(
            "Worker %s avviato: code %s, %s, %s, %s e %s, modello %s",
            self.nome,
            self.coda.nome(coda.CONVERTITI),
            self.coda.nome(coda.VERIFICA),
            self.coda.nome(coda.TRASPARENZA),
            self.coda.nome(coda.ASSISTENTE),
            self.coda.nome(coda.STRUMENTI),
            self.llm.modello if self.llm else "nessuno",
        )
        ultima_manutenzione = datetime.min
        while not self._stop.is_set():
            self._battito()
            if datetime.now() - ultima_manutenzione > timedelta(minutes=1):
                await self.manutenzione()
                ultima_manutenzione = datetime.now()
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=30)
            except TimeoutError:
                pass
        # arresto: nessun nuovo messaggio, si attende la verifica in corso
        await self.coda.smetti_di_consumare()
        for task in self._ritardati:  # restano IN_CODA: li reinvierà la manutenzione
            task.cancel()
        async with self._in_lavorazione, self._in_lavorazione_assistente, self._in_lavorazione_strumenti:
            pass
        await self.archivi.attendi_tutti()
        await self.webhook.attendi_tutti()
        await self.contorni.ferma()
        await self.belfiore.ferma()
        await self.trasparenza_sito.ferma()
        await self.modello_ia.ferma()
        await self.bim_aggiornamenti.ferma()
        await self.bim.ferma()
        await self.bim_nuvole.ferma()
        await self.bim_correzioni.ferma()
        await self.bim_piante.ferma()
        await self.acdat.ferma()
        await self.siseps.ferma()
        await self.anac.ferma()
        await self.contabilita.ferma()
        await self.affitti.ferma()
        await self.prezzari.ferma()
        await self.corrispondenza.ferma()
        await self.ccnl.ferma()
        await self.cpv.ferma()
        await self.specialistica.attendi()
        await self.ricerca_documenti.ferma()  # A2
        log.info("Worker %s fermato", self.nome)
