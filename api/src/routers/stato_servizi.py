"""Amministrazione → Configurazione → Stato dei servizi (AURA, funzione B5 della relazione BCC rev. 2).

Ispirata al comando `/doctor` di BetterCallClaude Italia (commands/doctor.md): verifica in un
colpo solo i servizi da cui dipende AURA e, per ciascuno, dice in linguaggio semplice com'è
(ok / avviso / errore / non configurato), quanto ha impiegato, che cosa non funziona se manca
(impatto) e che cosa fare. Le prove riusano quelle già presenti: `prova` del RAG
(routers/ente.py), `mcp_client.prova` dei server MCP (routers/archivi.py), `salute()` del
client delle visure (common/patrimonio/visura_client.py), `/health` del converter.

Ogni controllo ha un tempo massimo breve e i controlli girano in parallelo: uno lento o
fermo non blocca gli altri. Le letture dal database (ente, server MCP, ultima esecuzione di
normattiva-sync) si fanno prima, con la sessione della richiesta, perché una sessione non si
usa da più operazioni insieme. Il risultato resta in memoria 30 secondi per ente (per non
interrogare i servizi a ogni clic); `?forza=1` («Controlla di nuovo») lo rifà subito.

Niente segreti nella risposta: delle chiavi si dice solo se ci sono, dagli indirizzi si tolgono
utente e password, i messaggi sono accorciati. Non si invia nessuna email e il modello esterno
facoltativo (LLM_ESTERNO_*) non si chiama: si dice solo se è configurato.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx
from flask import Blueprint, request
from sqlalchemy import select, text

from auth.gruppi import richiede_voce
from deps import db, ente, impostazioni, risorse
from common import mcp_client, percorsi, posta
from common.archivi.modelli import ServerMcp
from common.cifratura import ErroreCifratura
from common.models import Ente, NormattivaSync
from common.normattiva import NormattivaClient
from common.patrimonio import contorni
from common.patrimonio.visura_client import ClientVisure, configurato as visure_configurato
from common.patrimonio.visure_sister import ClientSister, configurato as sister_configurato
from common.rag import RagClient

log = logging.getLogger("atti_api.stato_servizi")

bp = Blueprint("stato_servizi", __name__, url_prefix="/api/v1/stato-servizi")

VOCE = "amministrazione.stato_servizi"

OK, AVVISO, ERRORE, NON_CONFIGURATO = "ok", "avviso", "errore", "non_configurato"

# Tempi massimi (secondi) di ogni controllo; il modello linguistico può essere più lento
TEMPO_MASSIMO = 8.0
TEMPO_MASSIMO_LLM = 20.0
DURATA_CACHE = 30.0  # secondi in cui si riusa il risultato dell'ultimo controllo

# Soglie (scelte di buon senso, modificabili qui)
MESSAGGI_IN_CODA_AVVISO = 50  # messaggi in attesa oltre i quali il worker sembra fermo o lento
NORMATTIVA_GIORNI_AVVISO = 3  # l'aggiornamento è notturno: oltre 3 giorni senza esito OK è un avviso
SPAZIO_MINIMO_ERRORE = 1 * 1024**3  # sotto 1 GB liberi: errore
SPAZIO_MINIMO_AVVISO = 5 * 1024**3  # sotto 5 GB …
QUOTA_MINIMA_AVVISO = 0.10  # … o sotto il 10% libero: avviso

# Code principali di cui si contano i messaggi in attesa (common/coda.py)
CODE_PRINCIPALI = ("conversione", "convertiti", "verifica", "trasparenza", "assistente", "strumenti", "archivi")

# I test sostituiscono il trasporto HTTP (httpx.MockTransport) e la connessione a RabbitMQ
_TRASPORTO: httpx.AsyncBaseTransport | None = None
_CACHE: dict[str, tuple[float, dict]] = {}


class Avviso(Exception):
    """Il servizio risponde ma con qualcosa da sistemare (stato «avviso»)."""


class NonConfigurato(Exception):
    """Il servizio non è configurato (stato «non configurato», non è un errore)."""


@dataclass
class Esito:
    stato: str
    dettaglio: str
    rimedio: str | None = None  # se diverso da quello generico del controllo


@dataclass
class Controllo:
    codice: str
    nome: str
    gruppo: str
    impatto: str  # che cosa non funziona se il servizio manca, in una frase
    rimedio: str  # che cosa fare se non è a posto
    funzione: Callable[[], Awaitable[Esito | str]]
    tempo_massimo: float | None = None  # None: TEMPO_MASSIMO
    come_attivare: str | None = None  # cosa fare se non è configurato (se diverso da rimedio)


# --- utilità --------------------------------------------------------------------------------

_CREDENZIALI_URL = re.compile(r"(?P<schema>[a-z][a-z0-9+.-]*://)[^/@\s:]+(:[^/@\s]*)?@", re.IGNORECASE)
_PARAMETRI_SEGRETI = re.compile(r"((?:key|token|password|secret|chiave)=)[^&\s]+", re.IGNORECASE)


def pulisci(testo: object, massimo: int = 300) -> str:
    """Testo sicuro da mostrare: senza utente e password negli indirizzi, senza chiavi nei
    parametri, accorciato."""
    t = str(testo or "").strip()
    t = _CREDENZIALI_URL.sub(r"\g<schema>***@", t)
    t = _PARAMETRI_SEGRETI.sub(r"\1***", t)
    return t if len(t) <= massimo else t[: massimo - 1] + "…"


def _indirizzo(url: str | None) -> str:
    """Solo schema, host e porta di un indirizzo (niente percorso, utente, password)."""
    if not url:
        return ""
    try:
        u = httpx.URL(url)
    except Exception:  # noqa: BLE001 - indirizzo malformato
        return pulisci(url, 80)
    porta = f":{u.port}" if u.port else ""
    return f"{u.scheme}://{u.host}{porta}" if u.host else pulisci(url, 80)


def _indirizzo_amqp(url: str) -> str:
    """Host e porta di RabbitMQ, senza credenziali."""
    resto = url.split("://", 1)[-1].rsplit("@", 1)[-1]
    return resto.split("/", 1)[0]


def _http(timeout: float | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout or TEMPO_MASSIMO, follow_redirects=True, transport=_TRASPORTO)


def _dimensione(byte: float) -> str:
    for unita in ("byte", "KB", "MB", "GB", "TB"):
        if byte < 1024 or unita == "TB":
            return f"{byte:.0f} {unita}" if unita == "byte" else f"{byte:.1f} {unita}".replace(".", ",")
        byte /= 1024
    return ""


async def _esegui(c: Controllo) -> dict:
    """Esegue un controllo con il suo tempo massimo; non solleva mai eccezioni."""
    inizio = time.perf_counter()
    rimedio: str | None = None
    limite = c.tempo_massimo or TEMPO_MASSIMO
    try:
        risultato = await asyncio.wait_for(c.funzione(), timeout=limite)
        esito = risultato if isinstance(risultato, Esito) else Esito(OK, risultato)
    except (asyncio.TimeoutError, httpx.TimeoutException):
        esito = Esito(ERRORE, f"Nessuna risposta entro {limite:g} secondi")
    except NonConfigurato as e:
        esito = Esito(NON_CONFIGURATO, pulisci(e))
    except Avviso as e:
        esito = Esito(AVVISO, pulisci(e))
    except Exception as e:  # noqa: BLE001 - qualunque errore del servizio diventa «errore»
        log.info("Stato dei servizi: %s non a posto: %r", c.codice, e)
        esito = Esito(ERRORE, pulisci(str(e) or type(e).__name__))
    if esito.stato != OK:
        rimedio = esito.rimedio or (c.come_attivare if esito.stato == NON_CONFIGURATO and c.come_attivare else c.rimedio)
    return {
        "codice": c.codice, "nome": c.nome, "gruppo": c.gruppo, "stato": esito.stato,
        "durata_ms": round((time.perf_counter() - inizio) * 1000), "dettaglio": pulisci(esito.dettaglio, 500),
        "impatto": c.impatto, "rimedio": rimedio,
    }  # fmt: skip


# --- i controlli ----------------------------------------------------------------------------


async def _database() -> str:
    async with risorse().engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return "Il database risponde"


async def _nocobase() -> str:
    motore = risorse().nocobase_engine
    if motore is None:
        raise NonConfigurato("NOCOBASE_DATABASE_URL vuota: le tabelle di patrimonio e contratti si cercano "
                             "nel database di AURA")
    async with motore.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return "Il database NocoBase risponde"


async def _coda() -> Esito:
    """Connessione a RabbitMQ e messaggi in attesa nelle code principali (dichiarazione passiva:
    una coda che non esiste ancora non si crea)."""
    import aio_pika

    impostazioni_ = impostazioni()
    try:
        connessione = await aio_pika.connect(impostazioni_.rabbitmq_url, timeout=TEMPO_MASSIMO)
    except (OSError, aio_pika.exceptions.AMQPError) as e:
        raise RuntimeError(f"RabbitMQ non raggiungibile ({_indirizzo_amqp(impostazioni_.rabbitmq_url)}): "
                           f"{e or type(e).__name__}") from e
    try:
        conteggi: dict[str, int] = {}
        for coda in CODE_PRINCIPALI:
            canale = await connessione.channel()
            try:
                q = await canale.declare_queue(f"{impostazioni_.rabbitmq_prefisso}.{coda}", passive=True)
                conteggi[coda] = int(q.declaration_result.message_count or 0)
            except aio_pika.exceptions.ChannelClosed:
                continue  # coda non ancora creata (nessun componente l'ha usata)
            finally:
                if not canale.is_closed:
                    await canale.close()
    finally:
        await connessione.close()
    totale = sum(conteggi.values())
    elenco = ", ".join(f"{k} {v}" for k, v in conteggi.items() if v)
    dettaglio = f"Connessa; {totale} messaggi in attesa" + (f" ({elenco})" if elenco else "")
    if totale > MESSAGGI_IN_CODA_AVVISO:
        return Esito(AVVISO, dettaglio, "Molti lavori in attesa: controlla che il worker sia acceso e non in errore "
                                        "(docker compose ps; docker compose logs worker).")
    return Esito(OK, dettaglio)


async def _llm() -> Esito:
    llm = risorse().llm
    inizio = time.perf_counter()
    risposta = await llm.scrivi("Rispondi soltanto con la parola OK.", "Prova di funzionamento: rispondi OK.")
    secondi = time.perf_counter() - inizio
    descrizione = f"{llm.provider}, modello {llm.modello}"
    if not (risposta or "").strip():
        raise Avviso(f"{descrizione}: risposta vuota")
    return Esito(OK, f"{descrizione}: risposta in {secondi:.1f} s".replace(".", ","))


async def _embedding() -> str:
    client = risorse().embedding
    if client is None:
        raise NonConfigurato("EMBEDDING_BASE_URL vuota: la ricerca è solo per parole")
    vettori = await client.vettori(["prova"], domanda=True)
    return f"Modello {client.modello}: vettore di {len(vettori[0]) if vettori else 0} dimensioni"


def impostazioni_llm_esterno() -> dict[str, str]:
    """Impostazioni LLM_ESTERNO_* (dalla configurazione, se esistono, o dall'ambiente), senza
    i valori segreti. Tollera che le impostazioni non esistano ancora."""
    trovate: dict[str, str] = {}
    for nome, valore in impostazioni().model_dump().items():
        if nome.lower().startswith("llm_esterno_") and valore not in (None, "", [], {}):
            trovate[nome.lower().removeprefix("llm_esterno_")] = str(valore)
    for nome, valore in os.environ.items():
        if nome.upper().startswith("LLM_ESTERNO_") and valore.strip():
            trovate.setdefault(nome.lower().removeprefix("llm_esterno_"), valore.strip())
    return {k: v for k, v in trovate.items()
            if not any(s in k for s in ("key", "chiave", "segreto", "secret", "token", "password"))}  # fmt: skip


async def _llm_esterno() -> str:
    valori = impostazioni_llm_esterno()
    if not any(valori.get(k) for k in ("provider", "base_url", "url", "model", "modello")):
        raise NonConfigurato("Modello esterno facoltativo non configurato (LLM_ESTERNO_*)")
    parti = [valori.get("provider"), valori.get("model") or valori.get("modello"),
             _indirizzo(valori.get("base_url") or valori.get("url"))]  # fmt: skip
    return "Configurato (" + ", ".join(p for p in parti if p) + "); non viene chiamato da questo controllo"


async def _converter() -> Esito:
    url = impostazioni().documenti_url.rstrip("/")
    async with _http() as http:
        r = await http.get(f"{url}/health")
    if r.status_code >= 400:
        raise RuntimeError(f"Il converter ha risposto HTTP {r.status_code}")
    try:
        dati = r.json()
    except ValueError:
        dati = {}
    if dati.get("libreoffice") is False:
        return Esito(ERRORE, "Il converter risponde ma LibreOffice non è installato",
                     "Ricostruisci l'immagine del converter (docker compose build converter) e riavvialo.")
    return Esito(OK, "Il converter risponde" + (" (LibreOffice presente)" if dati.get("libreoffice") else ""))


def _rag(rag_json: dict | None) -> Callable[[], Awaitable[str]]:
    async def controllo() -> str:
        if not rag_json or not rag_json.get("url"):
            raise NonConfigurato("L'ente non ha un collegamento al RAG")
        async with _http() as http:
            client = RagClient.dell_ente(http, rag_json, impostazioni().chiave_cifratura)
            if client is None:
                raise NonConfigurato("Manca la chiave del RAG")
            topics = await client.topics()
        return f"{_indirizzo(rag_json.get('url'))}: {len(topics)} topic consultabili"

    return controllo


def _normattiva_sync(ultima: dict | None, errore_lettura: str | None) -> Callable[[], Awaitable[Esito]]:
    async def controllo() -> Esito:
        if errore_lettura:
            raise RuntimeError(errore_lettura)
        if ultima is None:
            raise Avviso("normattiva-sync non è mai stato eseguito")
        quando = ultima["eseguito_il"]
        data = quando.strftime("%d/%m/%Y %H:%M") if quando else "data sconosciuta"
        dettaglio = (f"Ultima esecuzione {data}: esito {ultima['esito']}, {ultima['atti_modificati']} atti modificati, "
                     f"{ultima['articoli_aggiornati']} articoli aggiornati")  # fmt: skip
        if ultima["esito"] != "OK":
            extra = f" ({pulisci(ultima['dettaglio'], 150)})" if ultima.get("dettaglio") else ""
            return Esito(AVVISO, dettaglio + extra)
        if quando and datetime.now() - quando > timedelta(days=NORMATTIVA_GIORNI_AVVISO):
            return Esito(AVVISO, dettaglio + f"; nessuna esecuzione negli ultimi {NORMATTIVA_GIORNI_AVVISO} giorni")
        return Esito(OK, dettaglio)

    return controllo


async def _normattiva_api() -> str:
    impostazioni_ = impostazioni()
    async with _http() as http:
        client = NormattivaClient(base_url=impostazioni_.normattiva_base_url, tentativi=1, http=http)
        await client.ricerca("contratti pubblici", per_pagina=1)
    return f"Le API OpenData rispondono ({_indirizzo(impostazioni_.normattiva_base_url)})"


def _mcp(server: dict) -> Callable[[], Awaitable[str]]:
    async def controllo() -> str:
        if not server["attivo"]:
            raise NonConfigurato("Server disattivato in Archivi → Server MCP")
        if not server["url"]:
            raise NonConfigurato("Manca l'indirizzo del server")
        if server["errore_chiave"]:
            raise RuntimeError(server["errore_chiave"])
        async with _http() as http:
            esito = await mcp_client.prova(server["url"], server["intestazioni"], http=http)
        nome = " ".join(str(x) for x in (esito.server.get("name"), esito.server.get("version")) if x)
        return f"{nome or 'Server'}: {len(esito.strumenti)} strumenti" + (" (senza sessione)" if esito.senza_sessione else "")

    return controllo


async def _visure() -> Esito:
    if sister_configurato():  # 20/12/2026: servizio visure-sister (VISURA_URL)
        async with ClientSister(timeout=TEMPO_MASSIMO, transport=_TRASPORTO) as c:
            s = await c.salute()
        if not s.get("browser"):
            return Esito(AVVISO, "Il servizio risponde ma il browser non è partito",
                         "Riavvia il servizio visure (docker compose --profile visure up -d visure) e guarda il suo log.")
        return Esito(OK, f"Il servizio risponde; sessioni di accesso aperte: {s.get('sessioni', 0)}")
    if not visure_configurato():
        raise NonConfigurato("Servizio visure non attivo (VISURA_URL vuota)")
    async with ClientVisure(timeout=TEMPO_MASSIMO, transport=_TRASPORTO) as c:
        s = await c.salute()
    coda = s.get("queue_size")
    dettaglio = f"Il servizio risponde; richieste in coda: {coda if coda is not None else '—'}"
    if not s.get("authenticated"):
        return Esito(AVVISO, dettaglio + "; non autenticato su SISTER",
                     "Controlla le credenziali SISTER del servizio visure e riavvialo.")
    return Esito(OK, dettaglio + "; autenticato su SISTER")


async def _bim() -> Esito:
    """Servizio `bim`: risponde, dichiara le versioni e accetta la chiave di AURA (una richiesta vuota, che il
    servizio respinge per il contenuto: solo 401 e 403 dicono che la chiave è un'altra)."""
    url = (os.environ.get("BIM_URL") or "").strip().rstrip("/")
    if not url:
        raise NonConfigurato("Servizio BIM non attivo (BIM_URL vuota)")
    # servizio della rete interna: niente proxy aziendale
    async with httpx.AsyncClient(timeout=TEMPO_MASSIMO, transport=_TRASPORTO, trust_env=False) as http:
        r = await http.get(f"{url}/healthz")
        if r.status_code >= 400:
            raise RuntimeError(f"Il servizio BIM ha risposto HTTP {r.status_code} ({_indirizzo(url)})")
        r = await http.get(f"{url}/versione")
        r.raise_for_status()
        dati = r.json()
        chiave = (os.environ.get("BIM_API_KEY") or "").strip()
        rifiutata = chiave and (await http.post(f"{url}/api/confronta", json={}, headers={"X-API-Key": chiave})
                                ).status_code in (401, 403)
    versione = (dati.get("componenti") or {}).get("@thatopen/fragments")
    dettaglio = f"Il servizio risponde ({_indirizzo(url)}, {url_dove(url)}" + (f", Fragments {versione})" if versione else ")")
    if rifiutata:
        return Esito(ERRORE, dettaglio + "; ma rifiuta la chiave di AURA",
                     "BIM_API_KEY dev'essere uguale nel file .env di AURA e in quello del servizio; poi riavvia entrambi.")
    if not chiave:
        return Esito(AVVISO, dettaglio + "; manca la chiave: i modelli non si convertono",
                     "Imposta BIM_API_KEY nel file .env, la stessa del servizio, e riavvia api e worker.")
    return Esito(OK, dettaglio)


def url_dove(url: str) -> str:
    """Il nome del servizio di compose («bim») sta su questo server, il resto su un altro."""
    return "su questo server" if httpx.URL(url).host == "bim" else "su un altro server"


async def _wfs() -> str:
    url = contorni.wfs()
    if not url:
        raise NonConfigurato("Spento (PATRIMONIO_CATASTO_WFS vuota)")
    async with _http() as http:
        async with http.stream("GET", url, params={"SERVICE": "WFS", "REQUEST": "GetCapabilities"}) as r:
            if r.status_code >= 400:
                raise RuntimeError(f"Il WFS ha risposto HTTP {r.status_code}")
    return f"Il WFS risponde ({_indirizzo(url)})"


async def _cartella_contratti() -> str:
    radice = percorsi.radice()
    configurata = bool(os.environ.get(percorsi.AMBIENTE_RADICE))

    def leggi() -> int:
        if not radice.exists():
            if not configurata:
                raise NonConfigurato(f"Cartella non montata ({radice}; {percorsi.AMBIENTE_RADICE} vuota)")
            raise RuntimeError(f"La cartella {radice} non esiste: la condivisione non è montata")
        if not radice.is_dir():
            raise RuntimeError(f"{radice} non è una cartella")
        return sum(1 for _ in zip(range(10_000), os.scandir(radice)))

    voci = await asyncio.to_thread(leggi)
    return f"{radice} leggibile ({voci}{'+' if voci >= 10_000 else ''} elementi nella radice)"


async def _archivio() -> Esito:
    cartella = impostazioni().archivio_dir
    uso = await asyncio.to_thread(shutil.disk_usage, cartella)
    quota = uso.free / uso.total if uso.total else 0
    dettaglio = f"{_dimensione(uso.free)} liberi su {_dimensione(uso.total)} ({quota:.0%})".replace(".", ",")
    if uso.free < SPAZIO_MINIMO_ERRORE:
        return Esito(ERRORE, dettaglio)
    if uso.free < SPAZIO_MINIMO_AVVISO or quota < QUOTA_MINIMA_AVVISO:
        return Esito(AVVISO, dettaglio)
    return Esito(OK, dettaglio)


def _posta(smtp_json: dict | None) -> Callable[[], Awaitable[str]]:
    async def controllo() -> str:
        config = posta.config_ente(smtp_json)
        if config is None:
            raise NonConfigurato("Posta in uscita non configurata")
        return f"Configurata ({config.host}:{config.porta}); nessuna email inviata dal controllo"

    return controllo


# --- elenco dei controlli -------------------------------------------------------------------

BASE, MODELLI, DOCUMENTI, NORMATIVA, PATRIMONIO, MCP = (
    "Servizi di base", "Modelli linguistici", "Documenti", "Normativa", "Patrimonio e archivi", "Server MCP",
)  # fmt: skip


async def _letture_database() -> dict[str, Any]:
    """Quello che serve ai controlli e sta nel database, letto una volta con la sessione della
    richiesta (prima dei controlli paralleli)."""
    sessione = db()
    dati: dict[str, Any] = {"rag": None, "smtp": None, "mcp": [], "sync": None, "errore_sync": None}
    e = await sessione.get(Ente, ente().id)
    dati["rag"], dati["smtp"] = e.rag_json, e.smtp_json
    chiave = impostazioni().chiave_cifratura
    try:
        from routers.archivi import intestazioni_mcp

        for m in await sessione.scalars(select(ServerMcp).order_by(ServerMcp.predefinito.desc(), ServerMcp.nome)):
            errore, intestazioni = None, {}
            if m.attivo and m.url:
                try:
                    intestazioni = intestazioni_mcp(m, chiave)
                except ErroreCifratura as err:
                    errore = str(err)
            dati["mcp"].append({"codice": m.codice, "nome": m.nome, "attivo": m.attivo, "url": m.url,
                                "intestazioni": intestazioni, "errore_chiave": errore})  # fmt: skip
    except Exception as err:  # noqa: BLE001 - tabella assente (migrazione non eseguita)
        log.warning("Stato dei servizi: server MCP non leggibili: %r", err)
        await sessione.rollback()
    try:
        s = await sessione.scalar(select(NormattivaSync).order_by(NormattivaSync.eseguito_il.desc(),
                                                                  NormattivaSync.id.desc()).limit(1))  # fmt: skip
        if s is not None:
            dati["sync"] = {"eseguito_il": s.eseguito_il, "esito": s.esito, "atti_modificati": s.atti_modificati,
                            "articoli_aggiornati": s.articoli_aggiornati, "dettaglio": s.dettaglio}  # fmt: skip
    except Exception as err:  # noqa: BLE001
        dati["errore_sync"] = f"Registro di normattiva-sync non leggibile: {err}"
        await sessione.rollback()
    return dati


def controlli(dati: dict[str, Any]) -> list[Controllo]:
    """I controlli da eseguire, nell'ordine in cui si mostrano."""
    elenco = [
        Controllo("database", "Database di AURA", BASE,
                  "Senza database AURA non funziona: non si accede e non si salva nulla.",
                  "Controlla che MySQL sia acceso e raggiungibile e che DATABASE_URL sia corretta "
                  "(docker compose logs api).", _database),
        # solo dove sedi e contratti stanno in un database a parte: con la variabile vuota sono nel database di AURA
        *([] if risorse().nocobase_engine is None else [Controllo("nocobase", "Database NocoBase", BASE,
                  "Senza NocoBase non si vedono né si modificano sedi, catasto, contratti e operatori.",
                  "Controlla che il MySQL di NocoBase sia acceso, che NOCOBASE_DATABASE_URL sia corretta e che "
                  "l'utente di AURA abbia i permessi.", _nocobase,
                  come_attivare="Imposta NOCOBASE_DATABASE_URL nel file .env e riavvia l'API.")]),
        Controllo("coda", "Coda dei lavori (RabbitMQ)", BASE,
                  "Senza coda i lavori in background (conversioni, verifiche, azioni dell'assistente, "
                  "aggiornamenti degli archivi) restano in attesa.",
                  "Controlla che il container rabbitmq sia acceso (docker compose ps) e che RABBITMQ_URL sia "
                  "corretta; i lavori ripartono da soli quando torna.", _coda),
        Controllo("llm", "Modello linguistico (gateway)", MODELLI,
                  "Senza modello linguistico non funzionano assistente, verifiche e redazione degli atti, "
                  "analisi della trasparenza.",
                  "Controlla che il gateway sia raggiungibile e che LLM_BASE_URL, LLM_MODEL e LLM_API_KEY siano "
                  "corretti; se il gateway è lento, riprova tra poco.", _llm, TEMPO_MASSIMO_LLM),
        Controllo("embedding", "Modello di embedding", MODELLI,
                  "Senza modello di embedding la ricerca per significato non funziona: si cerca solo per parole.",
                  "Controlla che il servizio di embedding risponda e che EMBEDDING_BASE_URL ed EMBEDDING_MODEL "
                  "siano corretti.", _embedding,
                  come_attivare="Facoltativo: per la ricerca per significato imposta EMBEDDING_BASE_URL ed "
                                "EMBEDDING_MODEL."),
        Controllo("llm_esterno", "Modello esterno (facoltativo)", MODELLI,
                  "È facoltativo: senza, AURA usa solo il modello aziendale e nessun testo esce dall'azienda.",
                  "Controlla le impostazioni LLM_ESTERNO_* nel file .env.", _llm_esterno,
                  come_attivare="Nessuna azione necessaria. Per usarlo imposta le variabili LLM_ESTERNO_*."),
        Controllo("converter", "Conversione dei documenti (converter)", DOCUMENTI,
                  "Senza converter non si caricano gli atti, non si producono PDF e ODT e non funziona "
                  "«Da PDF a documento modificabile».",
                  "Controlla che il container converter sia acceso (docker compose ps) e che DOCUMENTI_URL sia "
                  "corretta.", _converter),
        Controllo("rag", "RAG dell'ente", DOCUMENTI,
                  "Senza RAG l'assistente non accetta documenti e le scansioni non si leggono.",
                  "Controlla in Amministrazione → Configurazione → Collegamento al RAG indirizzo e chiave (pulsante «Prova»); "
                  "se la chiave è scaduta chiedine una nuova a chi gestisce il RAG.", _rag(dati["rag"]),
                  come_attivare="Collega il RAG in Amministrazione → Configurazione → Collegamento al RAG."),
        Controllo("normattiva_sync", "Normattiva: aggiornamento notturno", NORMATIVA,
                  "Senza l'aggiornamento notturno i testi delle norme in archivio possono non essere quelli "
                  "vigenti.",
                  "Controlla il servizio normattiva-sync (docker compose logs normattiva-sync) oppure avvialo da "
                  "Archivi → Aggiornamenti con «Aggiorna ora».", _normattiva_sync(dati["sync"], dati["errore_sync"])),
        Controllo("normattiva_api", "Normattiva: API OpenData", NORMATIVA,
                  "Senza Normattiva le norme citate negli atti non si verificano sul testo vigente e la libreria "
                  "non si aggiorna.",
                  "Controlla che il server raggiunga Internet (proxy aziendale) e che NORMATTIVA_BASE_URL sia "
                  "corretta; se il servizio pubblico è fermo, riprova più tardi.", _normattiva_api),
        Controllo("visure", "Servizio visure catastali", PATRIMONIO,
                  "Senza il servizio visure le visure catastali si scaricano a mano da SISTER.",
                  "Controlla che il container delle visure sia acceso e che VISURA_URL sia corretta.", _visure,
                  come_attivare="Facoltativo: per le visure automatiche avvia il servizio visure e imposta "
                                "VISURA_URL."),
        Controllo("bim", "Servizio BIM", PATRIMONIO,
                  "Senza il servizio BIM i modelli caricati restano in coda, il visualizzatore non si apre e non si "
                  "cercano le interferenze; segnalazioni e giornale dei lavori funzionano.",
                  "Controlla che il contenitore del servizio sia acceso (docker compose --profile bim ps, sul server in cui "
                  "sta), che la porta sia raggiungibile e che BIM_URL sia corretta.", _bim,
                  come_attivare="Facoltativo: avvia il servizio bim e imposta BIM_URL e BIM_API_KEY nel file .env."),
        Controllo("wfs", "Contorni catastali (WFS)", PATRIMONIO,
                  "Senza WFS la mappa non mostra i contorni delle particelle delle sedi.",
                  "Controlla che il server raggiunga il WFS dell'Agenzia delle Entrate e che "
                  "PATRIMONIO_CATASTO_WFS sia corretta; se il servizio pubblico è fermo, riprova più tardi.", _wfs,
                  come_attivare="Facoltativo: per i contorni imposta PATRIMONIO_CATASTO_WFS (o lasciala non "
                                "impostata per usare il WFS dell'Agenzia delle Entrate)."),
        Controllo("cartella_contratti", "Cartella CONTRATTI", PATRIMONIO,
                  "Senza la cartella CONTRATTI non si aprono né si archiviano i documenti dei contratti, delle "
                  "visure e dell'energia.",
                  "Controlla che la condivisione di rete sia montata sul server e nel container (volume in "
                  "docker-compose) e che AURA_ARCHIVIO_CONTRATTI indichi la cartella giusta.", _cartella_contratti,
                  come_attivare="Monta la condivisione CONTRATTI e imposta AURA_ARCHIVIO_CONTRATTI."),
        Controllo("archivio", "Spazio dell'archivio", PATRIMONIO,
                  "Con l'archivio pieno non si caricano atti, documenti e allegati.",
                  "Libera spazio sul disco dell'archivio (ARCHIVIO_DIR) o ampliane il volume.", _archivio),
        Controllo("posta", "Posta in uscita", BASE,
                  "Senza posta in uscita le notifiche email non partono.",
                  "Controlla la configurazione in Amministrazione → Configurazione → Posta in uscita (pulsante «Prova»).",
                  _posta(dati["smtp"]),
                  come_attivare="Configura il server di posta in Amministrazione → Configurazione → Posta in uscita."),
    ]  # fmt: skip
    for s in dati["mcp"]:
        elenco.append(Controllo(
            f"mcp_{s['codice']}", f"Server MCP: {s['nome']}", MCP,
            "Senza questo server non funzionano le funzioni che usano i suoi strumenti (es. Archivi → Popola da "
            "banche dati).",
            "Controlla indirizzo e chiave in Archivi → Server MCP (pulsante «Prova»); se il servizio è esterno, "
            "che il server raggiunga Internet.", _mcp(s),
            come_attivare="Facoltativo: attivalo in Archivi → Server MCP se serve.",
        ))  # fmt: skip
    return elenco


async def verifica(forza: bool = False) -> dict:
    """Esegue (o riprende dalla memoria, se recente) tutti i controlli per l'ente della richiesta."""
    chiave = ente().id
    adesso = time.monotonic()
    if not forza and (in_memoria := _CACHE.get(chiave)) and adesso - in_memoria[0] < DURATA_CACHE:
        return {**in_memoria[1], "dalla_cache": True}
    inizio = time.perf_counter()
    elenco = controlli(await _letture_database())
    risultati = await asyncio.gather(*(_esegui(c) for c in elenco))
    riepilogo = {s: sum(1 for r in risultati if r["stato"] == s) for s in (OK, AVVISO, ERRORE, NON_CONFIGURATO)}
    risposta = {
        "controllato_il": datetime.now().astimezone().replace(microsecond=0).isoformat(),
        "durata_ms": round((time.perf_counter() - inizio) * 1000),
        "riepilogo": riepilogo,
        "servizi": list(risultati),
        "dalla_cache": False,
        "validita_secondi": int(DURATA_CACHE),
    }
    _CACHE[chiave] = (time.monotonic(), risposta)
    return risposta


@bp.get("")
@richiede_voce(VOCE, "mostra")
async def stato_servizi():
    """Stato dei servizi da cui dipende AURA. `?forza=1`: rifà i controlli anche se l'ultimo ha
    meno di 30 secondi."""
    forza = (request.args.get("forza") or "").lower() in ("1", "true", "si", "sì")
    return await verifica(forza)
