"""Applicazione Flask dell'API atti-pa.

In produzione: `gunicorn -c python:atti_api.gunicorn_conf "atti_api.main:create_app()"`.
In sviluppo: `flask --app "atti_api.main:create_app()" run --port 8000`.
"""

from __future__ import annotations

import atexit
import logging
import time
from http import HTTPStatus

from routers import (
    anticorruzione, assistente, auth, bozze, catalogo, checklists, controllo, ente, home, modelli, norme, norme_manuali, performance,
    pubblico, relazioni, ricerche, strumenti, trasparenza,
)  # fmt: skip
from routers import gruppi  # AURA: gruppi, permessi delle voci, percorsi
import httpx
from flask import g, request
from flask_cors import CORS
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from auth.ldap import LdapAuthenticator
from ciclo import CicloAsync
from deps import Risorse, chiudi_db, db
from common.documenti import DocumentiClient
from routers import editor, pacchetti, verifiche
from routers import contratti  # AURA: area contratti
from routers import assistenti_rup  # AURA: Contratti → Assistenti (assistenti al RUP, 19/12/2026)
from routers import proposte  # AURA: proposte dei RUP e presa in carico
from routers import archivi  # AURA: Archivi (aggiornamenti, censimento MEF)
from routers import atti  # AURA: fasi e I miei atti
from routers import patrimonio  # AURA
from routers import patrimonio_visure  # AURA: Patrimonio → Visure da SISTER (accesso SPID/CIE, scarico)
from routers import patrimonio_cantieri  # AURA: promemoria della fine lavori dei cantieri (30/12/2026)
from routers import patrimonio_catasto  # AURA: Identifica in tre schede e catasto dell'ente (22/12/2026)
from routers import trasparenza_sito  # AURA: Trasparenza → Obblighi e Contratti pubblicati (22/12/2026)
from routers import affitti  # AURA: Affitti (23/12/2026)
from routers import (  # AURA: funzioni del 31/12/2026
    accesso_atti,
    controllo_firma,
    finanziamenti,
    garanzie,
    incentivi,
    linee_guida,
    programmazione_cruscotto,
    redazione,
    scadenzario,
    subappalti,
    tabelle_estrazione,
)
from routers import energia, energia_arera, energia_collegamenti, energia_forniture, energia_gse, energia_portali  # AURA: Energia (23/12/2026)
from routers import energia_da_associare  # AURA: Energia, impianti senza sede da associare
from routers import energia_edifici, energia_impianti  # AURA: Energia, copertura di APE e diagnosi, disegno degli impianti
from routers import prevenzione_strategia  # AURA: Prev. incendi (strategia antincendio, 23/12/2026)
from routers import prevenzione_documento  # AURA: Prev. incendi, documento di strategia (23/12/2026)
from routers import prevenzione_albero  # AURA: Prev. incendi, albero dell'adeguamento
from routers import prevenzione_sgsa  # AURA: Prev. incendi → SGSA, programma e riferimenti (23/12/2026)
from routers import contabilita_collegamento, contabilita_comune, contabilita_computi, contabilita_fatture, contabilita_firmati, contabilita_fonti, contabilita_liquidazione, contabilita_prezzari, contabilita_revisione  # AURA: Contabilità
from routers import procedimento_prezzi  # AURA: Procedimento → Prezzi (adeguamento, revisione, indici TOL)
from routers import prevenzione_incendi  # AURA: Prev. incendi (attività soggette, squadra, 21/12/2026)
from routers import manutenzione_legionella  # AURA: Manutenzione, rapporti di prova e registro degli eventi (25/12/2026)
from routers import manutenzione_ambiente  # AURA: Manutenzione, riepilogo delle emissioni (23/12/2026)
from routers import manutenzione  # AURA: Manutenzione (documenti, stato, fascicolo, nuovi impianti, 23/12/2026)
from routers import stato_servizi  # AURA: Amministrazione → Configurazione → Stato dei servizi
from routers import mcp  # AURA: server MCP (strumenti per i client esterni)
from routers import monitoraggio  # AURA: monitoraggio normativo (Archivi → Aggiornamenti)
from routers import riservatezza  # AURA: Amministrazione → Riservatezza
from routers import configurazione  # AURA: configurazione delle voci del menu (colori e «?»)
from routers import webhook  # AURA: Archivi → Webhook (Bitrix24)
from routers import specialistica  # AURA: assistente specialistico per argomenti
from routers import chat_ai  # AURA: Chat AI sui dati, su ogni pagina
from routers import macro_bozza  # AURA: bozze delle macro scritte dal modello interno
from routers import ricerca_documenti  # A2: ricerca nel testo dei documenti
from routers import versioni  # R2 (MikeOSS): cronologia delle versioni dei documenti
from routers import strumenti_mcp as strumenti_mcp_esterni  # AURA A5: strumenti MCP e approvazioni
from routers import registro_ia  # S2: Amministrazione → Registro IA
from routers import ccnl  # AURA: CCNL dell'Archivio del CNEL e proposte per gli affidamenti
from routers import secondo_fattore  # AURA S1: secondo fattore degli amministratori
from routers import procedimento  # AURA: fasi e attività di un affidamento
from routers import corrispondenza  # AURA: corrispondenza dei contratti e protocollo (server MCP mcp-protocollo)
from routers import anac  # AURA: contratti pubblici da ANAC (server MCP mcp-anac)
from routers import siseps  # AURA: dati ospedalieri SISEPS (server MCP mcp-siseps)
from routers import tabelle  # AURA: scaricamento di ogni tabella in xlsx, ods, csv (23/12/2026)
from routers import cpv  # AURA: vocabolario CPV e assistenza nella scelta del codice
from routers import bim  # AURA: BIM (modelli IFC, segnalazioni BCF, verifiche, giornale dei lavori)
from routers import acdat  # AURA: BIM, collegamenti con ACDat esterni (OpenCDE)
from routers import macro  # AURA: macro e procedure guidate (common/macro)
from routers import bim_ontologia  # AURA: BIM, classi openBIM e ontologia dell\'ente
from routers import bim_coordinamento  # AURA: BIM, gruppi di elementi, matrici, raggruppamento e ricontrollo delle interferenze
from routers import bim_automazioni  # AURA: BIM, controlli automatici a ogni nuova versione, archivio degli IDS
from routers import bim_flussi  # AURA: BIM, cronologia delle versioni, avvisi delle segnalazioni, revisione e approvazione
from routers import bim_lenti  # AURA: BIM, lenti: regole di colore salvate e condivise
from routers import bim_tavole  # AURA: BIM, tavole: spazio carta, serie, cartigli, revisioni, stampe in PDF
from routers import bim_codici  # AURA: BIM, codici di locali e asset, confronto con il gestionale tecnico
from routers import bim_nuvole  # AURA: BIM, rilievi: nuvole di punti
from routers import esecuzione_verbali  # AURA: Procedimento → Esecuzione → Verbali e ordini
from routers import esecuzione_cronoprogramma  # AURA: Procedimento → Esecuzione → Cronoprogramma
from routers import esecuzione_varianti  # AURA: Procedimento → Esecuzione → Varianti
from routers import esecuzione_materiali  # AURA: Procedimento → Esecuzione → Materiali e CAM
from routers import esecuzione_sicurezza  # AURA: Procedimento → Esecuzione → Sicurezza di cantiere
from routers import fascicolo_opera  # AURA: Procedimento → Fascicolo dell'opera
from routers import calendario  # AURA: Scadenze nel calendario (.ics)
from routers import bim_informativa  # AURA: BIM → Gestione informativa
from routers import bim_consegna  # AURA: BIM → Consegna as built
from routers import bim_correzioni  # AURA: BIM: correzione dei dati IFC da Excel
from routers import bim_qualita  # AURA: BIM: qualità dei modelli per sede
from routers import bim_simulazione  # AURA: BIM: simulazione 4D e 5D
from routers import bim_piante  # AURA: BIM: piante DXF sotto il modello
from routers import computi_verifiche  # AURA: Computi: prezzi del prezzario, categorie SOA, manodopera, altro prezzario
from routers import computi_tol  # AURA: Computi: TOL delle voci
from routers import computi_pdf  # AURA: Computi: lettura da PDF
from routers import computi_disciplinare  # AURA: Computi: disciplinare tecnico
from routers import computi_offerta  # AURA: Computi: congruità dell'offerta
from routers import computi_ifc  # AURA: Computi: quantità dal modello IFC
from routers import computi_piante  # AURA: Computi: legame con la pianta DXF
from web import AttiFlask, ErroreApi
from common.config import Settings, get_settings
from common.db import crea_engine, crea_sessionmaker
from common.coda import Coda
from common.embedding import crea_embedding
from common.llm import crea_llm
from common.log import configura_da_ambiente
from common.models import Ente, EnteDominio
from common.normattiva import NormattivaClient
from common import riservatezza as riservatezza_contenuti

log = logging.getLogger("atti_api")

# Messaggi degli errori generati da Flask/Werkzeug (rotta inesistente, file troppo grande...)
_MESSAGGI = {
    404: "Risorsa non trovata",
    405: "Metodo non consentito",
    413: "File troppo grande",
}


def _verifica_keycloak(settings: Settings):
    """CA del server Keycloak (KEYCLOAK_CA_FILE) se indicata, altrimenti quelle di sistema."""
    if not settings.keycloak_ca_file:
        return True
    import ssl

    return ssl.create_default_context(cafile=settings.keycloak_ca_file)


def create_app(
    settings: Settings | None = None,
    engine: AsyncEngine | None = None,
    authenticator: type[LdapAuthenticator] | None = None,
    normattiva: NormattivaClient | None = None,
    ciclo: CicloAsync | None = None,
) -> AttiFlask:
    if settings is not None and not isinstance(settings, Settings):
        # gunicorn "main:create_app" (senza parentesi) passa l'environ WSGI come primo argomento
        raise TypeError(
            'create_app va chiamata: avviare con gunicorn "main:create_app()" (con le parentesi)'
        )
    if settings is None:
        configura_da_ambiente()
        settings = get_settings()
    if len(settings.jwt_secret) < 32:
        raise RuntimeError("Serve JWT_SECRET di almeno 32 caratteri (es. openssl rand -hex 32)")

    app = AttiFlask("atti_api", ciclo=ciclo)
    # margine di 1 MB per gli altri campi del form multipart
    app.config["MAX_CONTENT_LENGTH"] = (settings.upload_max_mb + 1) * 1024 * 1024

    motore = engine or crea_engine(settings.database_url)
    client_normattiva = normattiva or NormattivaClient(
        base_url=settings.normattiva_base_url,
        timeout=settings.normattiva_timeout,
        tentativi=settings.normattiva_tentativi,
    )
    llm = crea_llm(settings)
    sessionmaker = crea_sessionmaker(motore)
    # AURA: controllo delle uscite verso l'esterno (registro, modalità degli enti, host interni)
    riservatezza_contenuti.configura(sessionmaker, settings, lavoro=False)
    app.state = Risorse(
        settings=settings,
        authenticator=authenticator or LdapAuthenticator,
        engine=motore,
        sessionmaker=sessionmaker,
        normattiva=client_normattiva,
        llm=llm,
        documenti=DocumentiClient(settings.documenti_url, timeout=settings.documenti_timeout),
        # connessione a RabbitMQ al primo invio: l'API parte anche se il broker non risponde
        coda=Coda(settings.rabbitmq_url, settings.rabbitmq_prefisso),
        rag_http=httpx.AsyncClient(timeout=settings.rag_timeout),
        oidc_http=httpx.AsyncClient(timeout=settings.keycloak_timeout, verify=_verifica_keycloak(settings)),
        embedding=crea_embedding(settings),
    )

    async def chiudi_risorse() -> None:
        stato = app.state
        for client in (stato.llm, stato.documenti, stato.coda, stato.embedding):
            if client is not None:
                await client.close()
        await stato.rag_http.aclose()
        await stato.oidc_http.aclose()
        if normattiva is None:
            await client_normattiva.close()
        if engine is None:
            await motore.dispose()

    def alla_chiusura() -> None:
        try:
            app.ciclo.esegui(chiudi_risorse())
        except RuntimeError:
            pass  # loop già fermato (es. nei test)
        finally:
            app.ciclo.chiudi()

    atexit.register(alla_chiusura)

    # Intestazioni X-Forwarded-* impostate dall'Ingress (indirizzo del client, https)
    if settings.proxy_hops:
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=settings.proxy_hops,
            x_proto=settings.proxy_hops,
            x_host=settings.proxy_hops,
        )
    if settings.cors_origini:
        CORS(app, origins=settings.cors_origini, supports_credentials=True)

    @app.before_request
    def inizio_richiesta() -> None:
        g.inizio = time.perf_counter()

    @app.after_request
    def registra_richiesta(risposta):
        log.debug(
            "%s %s -> %d (%.0f ms)",
            request.method,
            request.path,
            risposta.status_code,
            (time.perf_counter() - g.get("inizio", time.perf_counter())) * 1000,
        )
        return risposta

    app.teardown_request(chiudi_db)

    @app.errorhandler(ErroreApi)
    def errore_api(e: ErroreApi):
        # Gli errori dei servizi esterni (LLM, Normattiva, documenti, LDAP) diventano 5xx:
        # si registra la causa, che nella risposta al client non compare.
        causa = f" (causa: {e.__cause__!r})" if e.__cause__ else ""
        livello = logging.WARNING if e.stato >= 500 else logging.DEBUG
        log.log(livello, "%s %s -> %d %s%s", request.method, request.path, e.stato, e.detail, causa)
        return {"detail": e.detail}, e.stato, e.headers

    @app.errorhandler(HTTPException)
    def errore_http(e: HTTPException):
        log.debug("%s %s -> %d %s", request.method, request.path, e.code, e.name)
        return {"detail": _MESSAGGI.get(e.code, e.name)}, e.code

    @app.errorhandler(Exception)
    def errore_imprevisto(e: Exception):
        log.exception("Errore non gestito in %s %s", request.method, request.path)
        return {"detail": "Errore interno del server"}, HTTPStatus.INTERNAL_SERVER_ERROR

    @app.get("/api/v1/health")
    def health() -> dict:
        """Liveness probe: il processo risponde."""
        return {"status": "ok"}

    @app.get("/api/v1/ready")
    async def ready() -> dict:
        """Readiness probe: il database è raggiungibile."""
        async with app.state.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.get("/api/v1/tls/consenti")
    async def tls_consenti():
        """Per il TLS "on demand" di Caddy (installazione Docker): 200 solo se il dominio è di
        un ente attivo, così Caddy chiede a Let's Encrypt i certificati solo per quelli. Caddy
        lo chiama dall'interno; dall'esterno il percorso è bloccato (deploy/docker/Caddyfile)."""
        dominio = (request.args.get("domain") or "").strip().lower()
        if dominio:
            sessione = db()
            d = await sessione.get(EnteDominio, dominio)
            e = await sessione.get(Ente, d.ente_id) if d is not None else None
            if e is not None and e.attivo:
                return {"dominio": dominio}
        return {"detail": "Dominio non registrato"}, HTTPStatus.NOT_FOUND

    for modulo in (
        auth, ente, norme, norme_manuali, checklists, modelli, pacchetti, editor, bozze,
        verifiche, controllo, trasparenza, anticorruzione, catalogo, performance, assistente, pubblico, relazioni, ricerche, home,
        strumenti,
        archivi, atti, patrimonio,  # AURA
    ):  # fmt: skip
        app.register_blueprint(modulo.bp)
    app.register_blueprint(contratti.bp)  # AURA: area contratti
    app.register_blueprint(assistenti_rup.bp)  # AURA: Contratti → Assistenti
    app.register_blueprint(proposte.bp)  # AURA: proposte dei RUP e presa in carico
    for modulo in (gruppi, stato_servizi, riservatezza):  # AURA
        app.register_blueprint(modulo.bp)
    app.register_blueprint(mcp.bp)  # AURA: server MCP
    app.register_blueprint(monitoraggio.bp)  # AURA: monitoraggio normativo
    app.register_blueprint(configurazione.bp)  # AURA: configurazione delle voci del menu
    app.register_blueprint(webhook.bp)  # AURA: Archivi → Webhook
    app.register_blueprint(specialistica.bp)  # AURA: assistente specialistico per argomenti
    app.register_blueprint(chat_ai.bp)  # AURA: Chat AI sui dati
    app.register_blueprint(macro_bozza.bp)  # AURA: bozze delle macro
    app.register_blueprint(ricerca_documenti.bp)  # A2: ricerca nel testo dei documenti
    app.register_blueprint(versioni.bp)  # R2 (MikeOSS): cronologia delle versioni
    app.register_blueprint(strumenti_mcp_esterni.bp)  # AURA A5: strumenti MCP e approvazioni
    app.register_blueprint(registro_ia.bp)  # S2: Amministrazione → Registro IA
    app.register_blueprint(ccnl.bp)  # AURA: CCNL (Archivio del CNEL) e proposte per gli affidamenti
    app.register_blueprint(secondo_fattore.bp)  # AURA S1: secondo fattore degli amministratori
    app.register_blueprint(patrimonio_visure.bp)  # AURA: Patrimonio → Visure da SISTER
    app.register_blueprint(patrimonio_cantieri.bp)  # AURA: fine lavori dei cantieri
    app.register_blueprint(patrimonio_catasto.bp)  # AURA: Identifica e catasto dell'ente
    app.register_blueprint(tabelle.bp)  # AURA: scaricamento delle tabelle
    app.register_blueprint(cpv.bp)  # AURA: vocabolario CPV (common/cpv/)
    if not settings.secondo_fattore_amministratori:  # AURA S1
        log.warning("SECONDO_FATTORE_AMMINISTRATORI=false: gli amministratori entrano senza il secondo fattore "
                    "(solo per emergenza o sviluppo)")  # fmt: skip
    elif not settings.chiave_cifratura:
        log.error("Manca CHIAVE_CIFRATURA: gli amministratori non possono attivare il secondo fattore e non entrano")
    app.register_blueprint(procedimento.bp)  # AURA: procedimento
    app.register_blueprint(corrispondenza.bp)  # AURA: corrispondenza dei contratti
    app.register_blueprint(corrispondenza.bp_protocollo)  # AURA: protocollo informatico
    app.register_blueprint(anac.bp)  # AURA: contratti pubblici da ANAC (server MCP mcp-anac)
    app.register_blueprint(siseps.bp)  # AURA: dati ospedalieri SISEPS (server MCP mcp-siseps)
    app.register_blueprint(trasparenza_sito.bp)  # AURA: obblighi di pubblicazione (common/trasparenza_sito)
    app.register_blueprint(affitti.bp)  # AURA: Affitti (common/affitti)
    for area in (  # AURA: funzioni del 31/12/2026
        accesso_atti,
        controllo_firma,
        finanziamenti,
        garanzie,
        incentivi,
        linee_guida,
        programmazione_cruscotto,
        redazione,
        scadenzario,
        subappalti,
        tabelle_estrazione,
    ):
        app.register_blueprint(area.bp)
    for area in (energia, energia_forniture, energia_gse, energia_arera, energia_collegamenti, energia_portali):
        app.register_blueprint(area.bp)  # AURA: Energia (common/energia)
    app.register_blueprint(energia_impianti.bp)
    app.register_blueprint(energia_da_associare.bp)
    app.register_blueprint(energia_edifici.bp)
    app.register_blueprint(prevenzione_documento.bp)  # AURA: documento di strategia (common/prevenzione_incendi/documento.py)
    app.register_blueprint(prevenzione_strategia.bp)  # AURA: Prev. incendi, fabbisogno e importazione della strategia
    app.register_blueprint(prevenzione_albero.bp)  # AURA: Prev. incendi, albero dell'adeguamento
    app.register_blueprint(prevenzione_sgsa.bp)
    for area in (contabilita_comune, contabilita_computi, contabilita_prezzari, contabilita_fonti, contabilita_fatture, contabilita_liquidazione, contabilita_revisione, contabilita_firmati, contabilita_collegamento, procedimento_prezzi):
        app.register_blueprint(area.bp)  # AURA: Contabilità (common/contabilita)
    app.register_blueprint(prevenzione_incendi.bp)  # AURA: Prev. incendi (common/prevenzione_incendi)
    app.register_blueprint(manutenzione_legionella.bp)  # AURA: legionella
    app.register_blueprint(manutenzione_ambiente.bp)  # AURA: Manutenzione, riepiloghi per sede
    app.register_blueprint(manutenzione.bp)  # AURA: Manutenzione (common/manutenzione)
    app.register_blueprint(bim.bp)  # AURA: BIM (common/bim)
    app.register_blueprint(bim_ontologia.bp)  # AURA: BIM (common/bim/ontologia.py)
    app.register_blueprint(bim_coordinamento.bp)  # AURA: BIM (gruppi di elementi)
    app.register_blueprint(bim_automazioni.bp)  # AURA: BIM (controlli automatici a ogni nuova versione)
    app.register_blueprint(bim_flussi.bp)  # AURA: BIM (cronologia delle versioni)
    app.register_blueprint(bim_lenti.bp)  # AURA: BIM (lenti)
    app.register_blueprint(bim_tavole.bp)  # AURA: BIM (tavole)
    app.register_blueprint(bim_codici.bp)  # AURA: BIM (codici di locali e asset)
    app.register_blueprint(bim_nuvole.bp)  # AURA: BIM (rilievi)
    app.register_blueprint(acdat.bp)  # AURA: BIM → ACDat (common/acdat)
    app.register_blueprint(esecuzione_verbali.bp)
    app.register_blueprint(esecuzione_cronoprogramma.bp)
    app.register_blueprint(esecuzione_varianti.bp)
    app.register_blueprint(esecuzione_materiali.bp)
    app.register_blueprint(esecuzione_sicurezza.bp)
    app.register_blueprint(fascicolo_opera.bp)
    app.register_blueprint(calendario.bp)
    app.register_blueprint(bim_informativa.bp)
    app.register_blueprint(bim_consegna.bp)
    app.register_blueprint(bim_correzioni.bp)
    app.register_blueprint(bim_qualita.bp)
    app.register_blueprint(bim_simulazione.bp)
    app.register_blueprint(bim_piante.bp)
    app.register_blueprint(computi_verifiche.bp)
    app.register_blueprint(computi_tol.bp)
    app.register_blueprint(computi_pdf.bp)
    app.register_blueprint(computi_disciplinare.bp)
    app.register_blueprint(computi_offerta.bp)
    app.register_blueprint(computi_ifc.bp)
    app.register_blueprint(computi_piante.bp)

    app.register_blueprint(macro.bp)  # AURA: macro e procedure guidate

    log.info(
        "API avviata: LLM %s (%s), documenti %s, log %s",
        llm.modello,
        llm.provider,
        settings.documenti_url,
        settings.log_level,
    )
    return app
