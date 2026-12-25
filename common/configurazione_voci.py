"""Configurazione delle voci del menu: quali funzioni sono pronte e che cosa manca (AURA, 8/12/2026).

Per ogni voce o scheda di `VOCI_MENU` (common/gruppi.py) che dipende da qualcosa da configurare,
il registro [REGISTRO] dice che cosa serve. L'app colora i pulsanti dei menu secondo il permesso
del gruppo (Usa blu, Mostra verde) e in arancio le funzioni «non configurate»; il «?» dice lo stato
e, all'amministratore, che cosa configurare e dove (progettazione/aura_colori_voci.md).

Due tipi di requisiti:
- **essenziali**: senza, la funzione non funziona → voce «non configurata» (arancio);
- **limitazioni**: senza, una parte della funzione non c'è ma il resto funziona → la voce resta
  del colore del permesso; l'amministratore le vede nel «?».

Ciò che è facoltativo per scelta NON è un requisito: il modello esterno (LLM_ESTERNO_*, la
scheda Riservatezza funziona anche senza), Active Directory o Keycloak (si può usare l'accesso
locale), il modello di embedding (la ricerca per parole funziona sempre), NocoBase separato.

I controlli sono veloci e **senza chiamate di rete**: impostazioni presenti, righe nel database,
cartelle montate. Che un servizio configurato risponda davvero lo dice Amministrazione → Stato
dei servizi (api/src/routers/stato_servizi.py). I requisiti dicono che cosa e dove (percorso
nell'interfaccia o variabile del file .env), mai il valore.

Per aggiungere una voce: una riga in [REGISTRO] con la chiave di VOCI_MENU e le funzioni dei
requisiti (una funzione `(Contesto) -> Requisito | None`, None = a posto); se serve un dato nuovo
dal database, aggiungilo a [Contesto] e a [leggi_contesto] (esempio: `webhook_bitrix`).
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from common import gruppi as G

log = logging.getLogger("aura.configurazione_voci")

# Tempo massimo per guardare la cartella CONTRATTI (una condivisione di rete può non rispondere)
TEMPO_CARTELLA = 2.0

ENV = "file .env del server"  # dove si configura ciò che sta solo sul server


@dataclass(frozen=True)
class Requisito:
    """Una cosa da configurare: [cosa] in parole semplici, [dove] percorso nell'interfaccia
    («Amministrazione → Configurazione → Posta in uscita») o variabile del file .env (mai il valore)."""

    cosa: str
    dove: str

    def json(self) -> dict[str, str]:
        return {"cosa": self.cosa, "dove": self.dove}


@dataclass
class Contesto:
    """Ciò che serve ai controlli, letto una volta (leggi_contesto) o costruito nei test."""

    impostazioni: Any  # common.config.Settings (o un oggetto con gli stessi attributi)
    ambiente: Mapping[str, str] = field(default_factory=dict)
    rag: dict | None = None  # Ente.rag_json
    smtp: dict | None = None  # Ente.smtp_json
    server_mcp: list[dict] = field(default_factory=list)  # {codice, attivo, url (bool), chiave (bool)}
    cartella_contratti: bool = False  # la cartella CONTRATTI esiste ed è una cartella
    webhook_bitrix: bool = False  # un webhook Bitrix24 attivo con indirizzo e mappatura completa
    dati_atti_mancanti: list[str] | None = None  # dati dell'ente chiesti dai modelli attivi e ancora vuoti (None: non letti)
    protocollo: bool = False  # collegamento al protocollo informatico attivo e con indirizzo
    ricerca_web: bool = False  # motore della ricerca web configurato (chiave, o indirizzo di SearXNG)


Controllo = Callable[[Contesto], "Requisito | None"]


@dataclass(frozen=True)
class Voce:
    essenziali: tuple[Controllo, ...] = ()
    limitazioni: tuple[Controllo, ...] = ()


# --- i requisiti ----------------------------------------------------------------------------


def modello_linguistico(c: Contesto) -> Requisito | None:
    """Il modello linguistico (LLM_*). L'API non parte con una configurazione incompleta
    (common/llm.py), quindi qui si segnala solo il caso tutto predefinito: Ollama sul server
    stesso senza indirizzo né modello indicati, che nei container non c'è."""
    s = c.impostazioni
    if getattr(s, "llm_provider", "ollama") == "ollama" and not getattr(s, "llm_base_url", None) \
            and not getattr(s, "llm_model", None):
        return Requisito("Modello linguistico (gateway aziendale)", f"{ENV}: LLM_PROVIDER, LLM_BASE_URL, LLM_MODEL")
    return None


def rag(c: Contesto) -> Requisito | None:
    if c.rag and c.rag.get("url") and c.rag.get("chiave_cifrata"):
        return None
    return Requisito("Collegamento al RAG dell'ente (indirizzo e chiave)", "Amministrazione → Configurazione → Collegamento al RAG")


def posta_in_uscita(c: Contesto) -> Requisito | None:
    from common import posta

    if posta.config_ente(c.smtp) is not None:
        return None
    return Requisito("Server di posta per le email di AURA", "Amministrazione → Configurazione → Posta in uscita")


def dati_per_atti(c: Contesto) -> Requisito | None:
    """I dati che i modelli di atto attivi prendono dall'ente (23/12/2026): basta che ne manchi uno."""
    if not c.dati_atti_mancanti:
        return None
    primi, altri = c.dati_atti_mancanti[:5], len(c.dati_atti_mancanti) - 5
    return Requisito("Dati dell'ente per gli atti: " + ", ".join(primi) + (f" e altri {altri}" if altri > 0 else ""),
                     "Amministrazione → Organizzazione → Dati per gli atti")


def servizio_visure(c: Contesto) -> Requisito | None:
    # 20/12/2026: il servizio delle visure (visure-sister, accesso assistito) si raggiunge con VISURA_URL;
    # VISURA_API_URL è il vecchio visura-api, ancora accettato
    if (c.ambiente.get("VISURA_URL") or "").strip() or (c.ambiente.get("VISURA_API_URL") or "").strip():
        return None
    return Requisito("Servizio delle visure catastali", f"{ENV}: VISURA_URL (profilo «visure» di docker compose)")


def contorni_catastali(c: Contesto) -> Requisito | None:
    # non impostata = WFS dell'Agenzia delle Entrate; vuota = contorni spenti
    if "PATRIMONIO_CATASTO_WFS" not in c.ambiente or (c.ambiente.get("PATRIMONIO_CATASTO_WFS") or "").strip():
        return None
    return Requisito("Contorni delle particelle sulla mappa (WFS)", f"{ENV}: PATRIMONIO_CATASTO_WFS")


def cartella_contratti(c: Contesto) -> Requisito | None:
    if c.cartella_contratti:
        return None
    return Requisito("Cartella CONTRATTI montata nel container",
                     f"{ENV}: AURA_ARCHIVIO_CONTRATTI (e condivisione montata); sottocartelle in Archivi → Percorsi")


def _server(c: Contesto, codice: str) -> dict | None:
    return next((s for s in c.server_mcp if s.get("codice") == codice), None)


def zornade(c: Contesto) -> Requisito | None:
    """Catasto da Zornade in «Popola da banche dati»: indirizzo e chiave del server (come
    controlla routers/archivi.py prima di accodare lo scaricamento)."""
    s = _server(c, "zornade")
    if s and s.get("url") and s.get("chiave"):
        return None
    return Requisito("Server MCP Zornade con indirizzo e chiave (catasto)", "Archivi → Server MCP: Zornade")


def webhook_bitrix(c: Contesto) -> Requisito | None:
    if c.webhook_bitrix:
        return None
    return Requisito("Webhook di Bitrix24 attivo, con indirizzo e mappatura dei campi completa",
                     "Archivi → Webhook: aggiungi il webhook, prova, mappatura e attiva")


def ricerca_web(c: Contesto) -> Requisito | None:
    """Motore della ricerca web dell'assistente (common/specialistica/ricerca_web.py,
    Configurazione.disponibile): Brave o Tavily con la chiave, Anthropic con il modello di
    Anthropic, SearXNG con l'indirizzo del server (20/12/2026)."""
    if c.ricerca_web:
        return None
    return Requisito("Motore di ricerca su internet (Tavily, Brave, Anthropic o SearXNG sul server dell'ente)",
                     "Archivi → Ricerca web: motore e chiave (per SearXNG l'indirizzo del server), Salva e Prova")


def protocollo_informatico(c: Contesto) -> Requisito | None:
    if c.protocollo:
        return None
    return Requisito("Collegamento al protocollo informatico (indirizzo del web service e accesso)",
                     "Archivi → Server MCP → Protocollo: indirizzo, utente e ruolo, Prova e attiva")


def server_mcp_attivo(c: Contesto) -> Requisito | None:
    if any(s.get("attivo") and s.get("url") for s in c.server_mcp):
        return None
    return Requisito("Almeno un server MCP attivo", "Archivi → Server MCP: aggiungi e attiva un server")


def servizio_bim(c: Contesto) -> Requisito | None:
    """Servizio `bim` (24/12/2026): converte gli IFC e serve il visualizzatore. L'API lo chiama con la chiave."""
    if (c.ambiente.get("BIM_URL") or "").strip() and (c.ambiente.get("BIM_API_KEY") or "").strip():
        return None
    return Requisito("Servizio BIM (conversione degli IFC e visualizzatore)",
                     f"{ENV}: BIM_URL e BIM_API_KEY (profilo «bim» di docker compose, o un altro server)")


# --- il registro ----------------------------------------------------------------------------

# chiave di VOCI_MENU -> requisiti. Le voci assenti non dipendono da nulla da configurare.
# Volutamente assenti: amministrazione.riservatezza (il modello esterno è facoltativo),
# amministrazione.accesso (Active Directory e Keycloak sono facoltativi: c'è l'accesso locale),
# atti.libreria e archivi.aggiornamenti per Normattiva (servizio pubblico con indirizzo
# predefinito), strumenti.da_pdf per il converter (servizio della stessa installazione).
REGISTRO: dict[str, Voce] = {
    "patrimonio.mappa": Voce(limitazioni=(contorni_catastali,)),
    "patrimonio.visure": Voce(essenziali=(servizio_visure,), limitazioni=(cartella_contratti,)),
    "contratti.contratti": Voce(limitazioni=(cartella_contratti,)),  # documenti nella cronologia
    # modulo RUP (Nuovi affidamenti, 20/12/2026): senza posta niente avviso agli attivatori; senza CONTRATTI il
    # contratto nasce lo stesso, ma senza cartella né dichiarazioni di conflitto di interessi
    "contratti.proposte": Voce(limitazioni=(posta_in_uscita,)),
    "contratti.presa_in_carico": Voce(limitazioni=(cartella_contratti, posta_in_uscita)),
    "atti.miei_atti": Voce(limitazioni=(cartella_contratti, modello_linguistico)),  # bozze anche senza CONTRATTI (utente, 8/12)
    "atti.controllo": Voce(essenziali=(modello_linguistico,)),
    "procedimento.fasi": Voce(limitazioni=(cartella_contratti,)),
    "procedimento.attivita": Voce(limitazioni=(cartella_contratti,)),
    "procedimento.corrispondenza": Voce(essenziali=(cartella_contratti,)),
    "procedimento.protocollo": Voce(essenziali=(protocollo_informatico,)),
    "atti.assistente": Voce(essenziali=(modello_linguistico,), limitazioni=(rag,)),
    "archivi.popola": Voce(limitazioni=(zornade,)),
    "archivi.aggiornamenti": Voce(limitazioni=(posta_in_uscita,)),  # avvisi normativi via email
    "archivi.monitor_convenzioni": Voce(essenziali=(posta_in_uscita,)),
    "archivi.server_mcp": Voce(essenziali=(server_mcp_attivo,)),
    "archivi.webhook": Voce(essenziali=(webhook_bitrix,)),
    "archivi.ricerca_web": Voce(essenziali=(ricerca_web,)),  # la scheda serve solo a configurarla
    "trasparenza.verifiche_anac": Voce(essenziali=(modello_linguistico,)),
    "trasparenza.anticorruzione": Voce(limitazioni=(modello_linguistico,)),
    "strumenti.da_pdf": Voce(limitazioni=(rag,)),  # i PDF scansionati li legge il RAG
    # BIM (24/12/2026): i modelli si caricano nella cartella CONTRATTI e li converte il servizio bim. Restano utilizzabili
    # senza il servizio le schede che leggono solo il database (sedi, segnalazioni, giornale, configurazione)
    "bim.modelli": Voce(essenziali=(servizio_bim, cartella_contratti)),
    "bim.visualizzatore": Voce(essenziali=(servizio_bim, cartella_contratti)),
    "bim.esplora": Voce(essenziali=(cartella_contratti,), limitazioni=(servizio_bim,)),
    "bim.verifica": Voce(essenziali=(servizio_bim, cartella_contratti)),
    "bim.cantiere": Voce(limitazioni=(servizio_bim, cartella_contratti)),
    "bim.configurazione": Voce(limitazioni=(servizio_bim, posta_in_uscita)),  # e-mail degli aggiornamenti
    "amministrazione.dati_atti": Voce(essenziali=(dati_per_atti,)),
    "amministrazione.rag": Voce(essenziali=(rag,)),
    "amministrazione.posta": Voce(essenziali=(posta_in_uscita,)),
    "amministrazione.registro_ia": Voce(limitazioni=(modello_linguistico,)),  # S2: senza modello, solo MCP
}


@dataclass
class Stato:
    configurata: bool
    mancanti: list[Requisito]
    limitazioni: list[Requisito]

    def json(self, dettagli: bool) -> dict:
        d: dict[str, Any] = {"configurata": self.configurata, "limitata": bool(self.limitazioni)}
        if dettagli:
            d["mancanti"] = [r.json() for r in self.mancanti]
            d["limitazioni"] = [r.json() for r in self.limitazioni]
        return d


def _esegui(controlli: tuple[Controllo, ...], c: Contesto, chiave: str) -> list[Requisito]:
    trovati: list[Requisito] = []
    for f in controlli:
        try:
            r = f(c)
        except Exception as e:  # noqa: BLE001 - un controllo rotto non ferma gli altri
            log.warning("Configurazione della voce %s: controllo %s non riuscito: %r", chiave, f.__name__, e)
            continue
        if r is not None and r not in trovati:
            trovati.append(r)
    return trovati


def valuta(c: Contesto, registro: Mapping[str, Voce] | None = None) -> dict[str, Stato]:
    """Stato di tutte le voci di VOCI_MENU (quelle senza requisiti: configurate)."""
    registro = REGISTRO if registro is None else registro
    stati: dict[str, Stato] = {}
    for chiave in G.VOCI:
        v = registro.get(chiave)
        if v is None:
            stati[chiave] = Stato(True, [], [])
            continue
        mancanti = _esegui(v.essenziali, c, chiave)
        stati[chiave] = Stato(not mancanti, mancanti, _esegui(v.limitazioni, c, chiave))
    return stati


def _cartella_esiste(radice: Path) -> bool:
    return radice.is_dir()


async def cartella_montata() -> bool:
    """La cartella CONTRATTI c'è (stat locale, con un tempo massimo: una condivisione di rete
    ferma non blocca la richiesta)."""
    from common import percorsi

    try:
        return await asyncio.wait_for(asyncio.to_thread(_cartella_esiste, percorsi.radice()), TEMPO_CARTELLA)
    except (asyncio.TimeoutError, OSError):
        return False


async def leggi_contesto(sessione, ente, impostazioni) -> Contesto:
    """Il contesto per l'[ente]: impostazioni, ambiente, RAG e posta dell'ente, server MCP
    (solo se ci sono indirizzo e chiave, non i valori), cartella CONTRATTI."""
    from sqlalchemy import select

    server: list[dict] = []
    try:
        from common.archivi.modelli import ServerMcp

        for m in await sessione.scalars(select(ServerMcp)):
            server.append({"codice": m.codice, "attivo": bool(m.attivo), "url": bool(m.url),
                           "chiave": bool(m.segreto_cifrato)})  # fmt: skip
    except Exception as e:  # noqa: BLE001 - tabella assente (migrazione non eseguita)
        log.warning("Configurazione delle voci: server MCP non leggibili: %r", e)
        await sessione.rollback()
    webhook = False
    try:
        from common.webhook import modelli as webhook_modelli

        webhook = await webhook_modelli.configurato(sessione, getattr(ente, "id", None))
    except Exception as e:  # noqa: BLE001 - tabella assente (migrazione 0095 non eseguita)
        log.warning("Configurazione delle voci: webhook non leggibili: %r", e)
        await sessione.rollback()
    ricerca = False
    try:
        from common.specialistica import modelli as spec_modelli
        from common.specialistica import ricerca_web as W

        imp = await spec_modelli.impostazioni(sessione, getattr(ente, "id", None))
        ricerca = W.configurazione(imp, impostazioni).disponibile
    except Exception as e:  # noqa: BLE001 - tabella assente (migrazioni 0096/0119 non eseguite)
        log.warning("Configurazione delle voci: ricerca web non leggibile: %r", e)
        await sessione.rollback()
    protocollo = False
    try:
        from common.corrispondenza import modelli as corr_modelli

        imp_protocollo = await corr_modelli.impostazioni(sessione, getattr(ente, "id", None))
        protocollo = bool(imp_protocollo and imp_protocollo.attivo and imp_protocollo.url)
    except Exception as e:  # noqa: BLE001 - tabella assente (migrazione 0153 non eseguita)
        log.warning("Configurazione delle voci: protocollo non leggibile: %r", e)
        await sessione.rollback()
    return Contesto(
        impostazioni=impostazioni,
        ambiente=dict(os.environ),
        rag=getattr(ente, "rag_json", None),
        smtp=getattr(ente, "smtp_json", None),
        server_mcp=server,
        cartella_contratti=await cartella_montata(),
        webhook_bitrix=webhook,
        ricerca_web=ricerca,
        protocollo=protocollo,
    )
