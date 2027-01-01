"""Registro delle attività svolte con l'IA (proposta S2, ramo mikeoss/registro,
progettazione/mikeoss_registro.md). Idea presa da MikeOSS (modulo audit: filtri, pagine da 50,
esportazione CSV), portata in Python a parole nostre.

Che cosa si registra: ogni attività svolta con un modello di IA, una riga per richiesta, con SOLI
metadati (tabella `registro_ia`, modello `RegistroIa` in common/models.py, migrazione 0104):
ente, utente, data e ora, funzione, compito (nome del prompt), oggetto collegato, modello e
provider, destinazione (interno/esterno), livello di riservatezza, pseudonimizzazione, caratteri
inviati e ricevuti, durata, esito, collegamento al registro delle uscite (riservatezza_uscite) e
segnalazioni (conteggi e codici in JSON). **Mai il contenuto dei testi né dati personali dei
documenti**; nemmeno il messaggio degli errori (può contenere pezzi della risposta del modello):
solo il tipo dell'errore.

Punti di registrazione:

- **gancio centrale** `chiamata_llm(...)`, usato da `LlmClient._chiama` (common/llm.py): ogni
  richiesta a un modello di AURA passa di lì, quindi i nuovi usi dell'IA si registrano da soli.
  Il compito si ricava dal nome del prompt (`ricorda_prompt`, chiamata da `testo_prompt`): il
  prompt di sistema e, se c'è, quello del messaggio dell'utente; la funzione dal compito, poi dal
  flusso del contesto della riservatezza (worker), poi dalla rotta dell'API. Con il client
  instradato (modello interno + esterno, common/riservatezza/instradamento.py) la riga è una
  sola per richiesta e dice a quale modello è andata, se pseudonimizzata, e il collegamento alla
  riga del controllo delle uscite;
- **eventi espliciti** `registra_ia(...)`: chiamate del server MCP di AURA dai client esterni,
  eventi dei rami in corso (richieste di scrittura MCP, istruzioni ostili rilevate: vedi il
  documento di progettazione per i nomi previsti), pulizia del registro;
- **segnalazioni a posteriori** `segnala(...)`: si aggiungono all'ultima riga registrata nella
  stessa richiesta (es. citazioni non verificate nella risposta dell'assistente).

Contesto: ente e utente vengono dal contesto della riservatezza (`imposta_contesto` dell'API,
`usa_contesto` del worker); oggetto, utente dei lavori e funzione si aggiungono con
`contesto_ia(...)` / `imposta_richiesta(...)`. La registrazione non fa mai fallire la richiesta al
modello: un errore del registro si scrive nel log.

Conservazione: giorni per ente (registro_ia_enti, predefiniti 90, 0 = mai), pulizia giornaliera nel
worker con `pulisci`, che si registra a sua volta (funzione «pulizia», con il conteggio).
"""

from __future__ import annotations

import contextvars
import hashlib
import logging
import time
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field, fields, replace
from datetime import datetime, timedelta
from typing import Any

log = logging.getLogger("common.registro_ia")

# --- costanti ------------------------------------------------------------------------------------

CONSERVAZIONE_PREDEFINITA = 184  # giorni (sei mesi, AI Act art. 26 par. 6: «almeno sei mesi»); 0 = mai
CONSERVAZIONE_MASSIMA = 3650

RIUSCITO = "riuscito"
ERRORE = "errore"
RIFIUTATO = "rifiutato"  # non inviato: fermato dal controllo delle uscite (riservatezza)
IN_ATTESA = "in_attesa"  # es. richiesta di scrittura MCP da approvare
SEGNALATO = "segnalato"  # evento di sicurezza senza chiamata al modello (es. istruzioni ostili)
ESITI = (RIUSCITO, ERRORE, RIFIUTATO, IN_ATTESA, SEGNALATO)
DESCRIZIONE_ESITI = {
    RIUSCITO: "Riuscito", ERRORE: "Errore", RIFIUTATO: "Rifiutato dal controllo delle uscite",
    IN_ATTESA: "In attesa di approvazione", SEGNALATO: "Segnalazione",
}  # fmt: skip

INTERNO = "interno"
ESTERNO = "esterno"
DESTINAZIONI = (INTERNO, ESTERNO)

# Funzioni (colonna `funzione`) con l'etichetta per l'app. Una funzione nuova non va per forza
# aggiunta qui: l'etichetta mancante si mostra con la chiave.
FUNZIONI: dict[str, str] = {
    "assistente": "Assistente (messaggi)",
    "chat_ai": "Chat AI (dati di AURA)",
    "macro": "Bozze delle macro",
    "azione": "Assistente (azioni sui documenti)",
    "verifica": "Verifica degli atti",
    "dati_personali": "Dati personali (omissis)",
    "redazione": "Redazione degli atti",
    "trasparenza": "Trasparenza",
    "anticorruzione": "Anticorruzione",
    "performance": "Performance",
    "relazione": "Relazioni",
    "monitoraggio": "Monitoraggio normativo",
    "ccnl": "Proposte di CCNL (affidamenti)",
    "stato_servizi": "Prova del modello (Stato dei servizi)",
    "mcp_server": "Server MCP di AURA (client esterni)",
    "strumento_mcp": "Strumenti dei server MCP esterni",
    "sicurezza": "Sicurezza (istruzioni ostili)",
    "cpv": "Assistenza nella scelta del CPV",
    "affidamenti": "Nuovi affidamenti (importi del preventivo e motivazione)",
    "fatture": "Fatture (dati letti dai PDF)",
    "computo": "Computo (lavorazioni di un intervento)",
    "garanzie": "Garanzie (esame di polizze e fideiussioni)",
    "tabelle": "Tabelle di estrazione",
    "linee_guida": "Linee guida di revisione",
    "controllo_firma": "Controllo dell'atto prima della firma",
    "pulizia": "Pulizia del registro",
    "altro": "Altro",
}

# Prompt di sistema (common/prompt/) -> funzione
FUNZIONE_DEL_PROMPT: dict[str, str] = {
    "verifica_sistema": "verifica",
    "coerenza_sistema": "verifica",
    "riconoscimento_sistema": "verifica",
    "dati_personali_sistema": "dati_personali",
    "assistente_sistema": "assistente",
    "chat_dati_sistema": "chat_ai",
    "macro_sistema": "macro",
    "azioni_sistema": "azione",
    "redazione_sistema": "redazione",
    "relazione_sistema": "relazione",
    "guidata_sistema": "relazione",
    "importazione_sistema": "performance",
    "valutazione_sistema": "anticorruzione",
    "monitoraggio_sistema": "monitoraggio",
    "ccnl_sistema": "ccnl",
    "cpv_sistema": "cpv",
    "motivazione_sistema": "affidamenti",
    "fattura_sistema": "fatture",
    "garanzia_sistema": "garanzie",
    "computo_sistema": "computo",
    "tabelle_sistema": "tabelle",
    "linee_sistema": "linee_guida",
    "controllofirma_sistema": "controllo_firma",
    "classifica_sistema": "computo",
    "disciplinare_sistema": "computo",
}
# Prompt che non portano il compito: la correzione dopo una risposta non valida è un nuovo
# tentativo del compito precedente, la nota della pseudonimizzazione si aggiunge al sistema.
PROMPT_DI_SERVIZIO = {"verifica_correzione", "macro_correzione", "pseudonimi_sistema"}

# Rotte dell'API (blueprint) -> funzione, quando il prompt non la dice
FUNZIONE_DELLA_ROTTA: dict[str, str] = {
    "assistente": "assistente", "chat_ai": "chat_ai", "bozze": "redazione", "verifiche": "verifica", "controllo": "verifica",
    "trasparenza": "trasparenza", "anticorruzione": "anticorruzione", "performance": "performance",
    "relazioni": "relazione", "stato_servizi": "stato_servizi", "mcp": "mcp_server",
    "monitoraggio": "monitoraggio", "cpv": "cpv", "contratti_proposte": "affidamenti",
    "macro_bozza": "macro", "redazione": "relazione",
}  # fmt: skip

MAX_SEGNALAZIONI = 30  # chiavi
MAX_TESTO_SEGNALAZIONE = 120  # caratteri di un valore di testo (codici, categorie: mai testi)


# --- contesto ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ContestoIa:
    """Ciò che la richiesta al modello non sa da sola: funzione e compito (se non bastano i
    prompt), oggetto collegato, utente (username o id da risolvere) ed ente (se il contesto
    della riservatezza non li ha)."""

    funzione: str | None = None
    compito: str | None = None
    oggetto: str | None = None
    oggetto_id: str | None = None
    utente: str | None = None
    utente_id: str | None = None
    ente_id: str | None = None
    rotta: str | None = None  # blueprint dell'API


_CONTESTO: contextvars.ContextVar[ContestoIa | None] = contextvars.ContextVar("registro_ia_contesto", default=None)
_ULTIMA_RIGA: contextvars.ContextVar[int | None] = contextvars.ContextVar("registro_ia_ultima_riga", default=None)


def contesto_corrente() -> ContestoIa:
    return _CONTESTO.get() or ContestoIa()


def _unisci(base: ContestoIa, **campi) -> ContestoIa:
    validi = {f.name for f in fields(ContestoIa)}
    return replace(base, **{k: (str(v) if v is not None else None) for k, v in campi.items()
                            if k in validi and v is not None})  # fmt: skip


def imposta_contesto(**campi) -> contextvars.Token:
    """Per il resto del task (es. l'API dopo l'autenticazione)."""
    return _CONTESTO.set(_unisci(contesto_corrente(), **campi))


@contextmanager
def contesto_ia(**campi) -> Iterator[ContestoIa]:
    """Contesto valido dentro il blocco `with` (es. un lavoro del worker: oggetto, utente_id).
    Esempio: `with contesto_ia(oggetto="lavoro", oggetto_id=lavoro.id, utente_id=lavoro.utente_id): ...`"""
    token = imposta_contesto(**campi)
    try:
        yield contesto_corrente()
    finally:
        _CONTESTO.reset(token)


def imposta_richiesta(endpoint: str | None, argomenti: dict[str, Any] | None = None, utente_id: str | None = None) -> None:
    """Dall'API (deps.utente_corrente): rotta e oggetto della richiesta. L'oggetto è il primo
    argomento della rotta che finisce con «id» (es. `bozza_id` -> oggetto «bozza»): sono
    identificativi, mai testo. Non sostituisce il contesto già impostato."""
    try:
        rotta = (endpoint or "").split(".", 1)[0] or None
        oggetto = oggetto_id = None
        for chiave, valore in (argomenti or {}).items():
            if chiave == "id" or chiave.endswith("_id"):
                oggetto = (chiave[:-3] if chiave.endswith("_id") else rotta) or rotta
                oggetto_id = str(valore)[:64]
                break
        attuale = contesto_corrente()
        imposta_contesto(rotta=rotta, utente_id=utente_id,
                         oggetto=None if attuale.oggetto else oggetto,
                         oggetto_id=None if attuale.oggetto else oggetto_id)  # fmt: skip
    except Exception:  # noqa: BLE001 - il registro non deve fermare la richiesta
        log.exception("Contesto del registro dell'IA non impostato")


# --- nomi dei prompt -----------------------------------------------------------------------------

_PROMPT: OrderedDict[str, str] = OrderedDict()  # impronta del testo -> nome del prompt
_MAX_PROMPT = 2048


def _impronta(testo: str) -> str:
    return hashlib.sha1(testo.encode("utf-8", "ignore")).hexdigest()


def ricorda_prompt(nome: str, testo: str) -> None:
    """Chiamata da `testo_prompt`: il testo composto del prompt [nome] (solo l'impronta, in memoria)
    per riconoscere il compito quando arriva al modello."""
    try:
        chiave = _impronta(testo)
        _PROMPT[chiave] = nome
        _PROMPT.move_to_end(chiave)
        while len(_PROMPT) > _MAX_PROMPT:
            _PROMPT.popitem(last=False)
    except Exception:  # noqa: BLE001
        log.debug("Prompt %s non ricordato", nome, exc_info=True)


def nome_prompt(testo: Any) -> str | None:
    """Nome del prompt di AURA da cui viene [testo] (esattamente), se noto."""
    if not isinstance(testo, str):
        return None
    return _PROMPT.get(_impronta(testo))


def _nome_sistema(sistema: str) -> str | None:
    """Nome del prompt di sistema, anche con la nota della pseudonimizzazione in fondo, e i
    prompt scritti nel codice (trasparenza)."""
    if nome := nome_prompt(sistema):
        return nome
    try:
        from common.trasparenza.analisi import SISTEMA_ESTRAZIONE

        if sistema == SISTEMA_ESTRAZIONE:
            return "trasparenza_estrazione"
    except Exception:  # noqa: BLE001 - modulo non disponibile
        pass
    return None


def compito_e_funzione(sistema: str, messaggi: list[dict]) -> tuple[str | None, str | None, bool]:
    """(compito, funzione, nuovo tentativo) di una richiesta al modello, dai nomi dei prompt."""
    nome_sis = _nome_sistema(sistema)
    ultimo = messaggi[-1].get("content") if messaggi else None
    nome_ut = nome_prompt(ultimo)
    tentativo = nome_ut == "verifica_correzione"
    if tentativo or nome_ut in PROMPT_DI_SERVIZIO:
        # il compito è quello del primo messaggio dell'utente
        nome_ut = nome_prompt(messaggi[0].get("content")) if messaggi else None
    compito = nome_ut or nome_sis
    funzione = FUNZIONE_DEL_PROMPT.get(nome_sis or "")
    if nome_sis == "trasparenza_estrazione":
        funzione = "trasparenza"
    return compito, funzione, tentativo


# --- la registrazione ----------------------------------------------------------------------------


def _sessionmaker():
    """Il database del registro: lo stesso del registro delle uscite (configurato all'avvio di API
    e worker da `common.riservatezza.configura`), o quello indicato con [configura]."""
    if _SESSIONMAKER is not None:
        return _SESSIONMAKER
    from common.riservatezza import uscite

    return uscite._CONFIGURAZIONE.sessionmaker


_SESSIONMAKER = None


def configura(sessionmaker) -> None:
    """Facoltativo: un database diverso da quello della riservatezza (per i test)."""
    global _SESSIONMAKER
    _SESSIONMAKER = sessionmaker


def _segnalazioni_pulite(valori: dict[str, Any] | None) -> dict[str, Any] | None:
    """Solo valori semplici e brevi (conteggi, codici, categorie): mai testi lunghi."""

    def pulito(v: Any, profondita: int = 0) -> Any:
        if v is None or isinstance(v, (bool, int, float)):
            return v
        if isinstance(v, str):
            return v[:MAX_TESTO_SEGNALAZIONE]
        if isinstance(v, (list, tuple, set)) and profondita < 2:
            return [pulito(x, profondita + 1) for x in list(v)[:20]]
        if isinstance(v, dict) and profondita < 2:
            return {str(k)[:40]: pulito(x, profondita + 1) for k, x in list(v.items())[:MAX_SEGNALAZIONI]}
        return str(type(v).__name__)

    if not valori:
        return None
    return {str(k)[:40]: pulito(v) for k, v in list(valori.items())[:MAX_SEGNALAZIONI]}


async def _username(sessione, utente_id: str | None) -> str | None:
    if not utente_id:
        return None
    from common.models import User

    u = await sessione.get(User, utente_id)
    return u.username if u is not None else None


async def registra_ia(
    funzione: str,
    compito: str | None = None,
    *,
    esito: str = RIUSCITO,
    ente_id: str | None = None,
    utente: str | None = None,
    utente_id: str | None = None,
    oggetto: str | None = None,
    oggetto_id: str | None = None,
    modello: str | None = None,
    provider: str | None = None,
    destinazione: str | None = None,
    livello: str | None = None,
    pseudonimizzato: bool = False,
    caratteri_inviati: int = 0,
    caratteri_ricevuti: int = 0,
    durata_ms: int = 0,
    uscita_id: int | None = None,
    segnalazioni: dict[str, Any] | None = None,
    sessione=None,
) -> int | None:
    """Scrive una riga del registro dell'IA (mai il contenuto: solo i metadati indicati) e ne
    restituisce l'id (None se non scritta o se la conferma è di chi chiama).

    Per i moduli che fanno qualcosa con l'IA senza passare da `LlmClient` (server MCP, strumenti MCP
    esterni, rilevatore delle istruzioni ostili...). Ente, utente e oggetto mancanti si prendono
    dal contesto (riservatezza e `contesto_ia`). [sessione]: la riga si aggiunge lì e la conferma
    chi chiama (stessa transazione dell'evento); altrimenti una sessione propria. Non solleva mai."""
    try:
        from common.models import RegistroIa
        from common.riservatezza.uscite import contesto_corrente as contesto_uscite

        ctx, cu = contesto_corrente(), contesto_uscite()
        valori = dict(
            ente_id=ente_id or ctx.ente_id or cu.ente_id,
            utente=(utente or ctx.utente or cu.utente or None),
            funzione=(funzione or ctx.funzione or "altro")[:40],
            compito=(compito or ctx.compito or None),
            oggetto=(oggetto or ctx.oggetto or None),
            oggetto_id=(oggetto_id or ctx.oggetto_id or None),
            modello=modello, provider=provider,
            destinazione=destinazione if destinazione in DESTINAZIONI else None,
            livello=livello, pseudonimizzato=bool(pseudonimizzato),
            caratteri_inviati=max(0, int(caratteri_inviati or 0)), caratteri_ricevuti=max(0, int(caratteri_ricevuti or 0)),
            durata_ms=max(0, int(durata_ms or 0)), esito=(esito or RIUSCITO)[:20], uscita_id=uscita_id,
            segnalazioni=_segnalazioni_pulite(segnalazioni),
        )  # fmt: skip
        for chiave, massimo in (("compito", 80), ("oggetto", 40), ("oggetto_id", 64), ("modello", 120),
                                ("provider", 40), ("livello", 20), ("utente", 255)):  # fmt: skip
            if valori[chiave] is not None:
                valori[chiave] = str(valori[chiave])[:massimo]
        da_risolvere = None if valori["utente"] else (utente_id or ctx.utente_id)
        if sessione is not None:
            if da_risolvere:
                valori["utente"] = await _username(sessione, da_risolvere)
            sessione.add(RegistroIa(**valori))
            return None
        fabbrica = _sessionmaker()
        if fabbrica is None:
            log.info("IA: %s/%s, %s, %s (registro non configurato)", valori["funzione"], valori["compito"],
                     valori["destinazione"], valori["esito"])  # fmt: skip
            return None
        async with fabbrica() as s:
            if da_risolvere:
                valori["utente"] = await _username(s, da_risolvere)
            riga = RegistroIa(**valori)
            s.add(riga)
            await s.commit()
            _ULTIMA_RIGA.set(riga.id)
            return riga.id
    except Exception:  # noqa: BLE001 - il registro non deve mai far fallire l'attività
        log.exception("Registro dell'IA non scritto (%s/%s)", funzione, compito)
        return None


async def segnala(**segnalazioni: Any) -> bool:
    """Aggiunge segnalazioni (conteggi, codici: mai testi) all'ultima riga registrata in questa
    richiesta o in questo lavoro. Esempio, dopo la verifica delle citazioni:
    `await segnala(citazioni_non_verificate=2, citazioni=5)`. False se non c'è una riga."""
    riga_id = _ULTIMA_RIGA.get()
    fabbrica = _sessionmaker()
    if riga_id is None or fabbrica is None or not segnalazioni:
        return False
    try:
        from common.models import RegistroIa

        async with fabbrica() as s:
            riga = await s.get(RegistroIa, riga_id)
            if riga is None:
                return False
            riga.segnalazioni = _segnalazioni_pulite({**(riga.segnalazioni or {}), **segnalazioni})
            await s.commit()
            return True
    except Exception:  # noqa: BLE001
        log.exception("Segnalazione del registro dell'IA non scritta")
        return False


def riepilogo_citazioni(citazioni: list[dict] | None) -> dict[str, Any]:
    """Segnalazioni dalle citazioni verificate di una risposta (A1, common/citazioni.py): quante e
    quante per esito (mai le frasi citate né i nomi dei documenti). Vuoto senza citazioni."""
    if not citazioni:
        return {}
    esiti: dict[str, int] = {}
    for c in citazioni:
        esito = str((c or {}).get("esito") or "sconosciuto")[:40]
        esiti[esito] = esiti.get(esito, 0) + 1
    verificate = ("verificata", "verificata_con_tolleranza", "fonte_presente")  # fonte_presente: specialistico
    non_verificate = sum(n for e, n in esiti.items() if e not in verificate)
    return {"citazioni": len(citazioni), "citazioni_esiti": esiti, "citazioni_non_verificate": non_verificate}


# --- gancio centrale: le richieste ai modelli ----------------------------------------------------


@dataclass
class Chiamata:
    """Richiesta al modello in corso: i client la completano (modello effettivo, destinazione,
    livello, pseudonimizzazione) mentre la eseguono."""

    modello: str | None = None
    provider: str | None = None
    destinazione: str | None = None
    livello: str | None = None
    pseudonimizzato: bool = False
    richieste: int = 0  # richieste effettive ai modelli (es. anche i nomi chiesti al modello interno)
    risposta: str | None = None
    segnalazioni: dict[str, Any] = field(default_factory=dict)

    def modello_usato(self, client: Any) -> None:
        """Il client che ha davvero risposto (l'ultimo vince)."""
        self.richieste += 1
        self.modello = getattr(client, "modello", None) or self.modello
        self.provider = getattr(client, "provider", None) or self.provider


_IN_CORSO: contextvars.ContextVar[Chiamata | None] = contextvars.ContextVar("registro_ia_chiamata", default=None)


def chiamata_in_corso() -> Chiamata | None:
    return _IN_CORSO.get()


def _caratteri(sistema: str, messaggi: list[dict]) -> int:
    totale = len(sistema or "")
    for m in messaggi:
        c = m.get("content")
        if isinstance(c, str):
            totale += len(c)
        elif isinstance(c, list):
            totale += sum(len(p.get("text") or "") for p in c if isinstance(p, dict))
    return totale


def _destinazione_del_provider(provider: str | None) -> str:
    from common.llm import PROVIDER_ESTERNI

    return ESTERNO if provider in PROVIDER_ESTERNI else INTERNO


def _livello(sistema: str, messaggi: list[dict]) -> str | None:
    """Livello del contenuto (dichiarato nel contesto o dal rilevatore, solo i messaggi: il prompt
    di sistema è un testo fisso di AURA)."""
    try:
        from common.riservatezza.uscite import contesto_corrente as contesto_uscite, livello

        testo = "\n".join(str(m.get("content") or "") for m in messaggi)
        return livello(testo[:300_000], contesto_uscite().livello)
    except Exception:  # noqa: BLE001
        return None


def _errore(e: BaseException) -> tuple[str, dict[str, Any]]:
    """Esito e segnalazioni di un errore: solo il tipo, mai il messaggio (può contenere testo)."""
    nomi = {c.__name__ for c in type(e).__mro__}
    if nomi & {"UscitaBloccata", "UscitaNegata"}:
        return RIFIUTATO, {"errore": type(e).__name__}
    return ERRORE, {"errore": type(e).__name__}


@asynccontextmanager
async def chiamata_llm(client: Any, sistema: str, messaggi: list[dict]):
    """Gancio centrale di `LlmClient._chiama`: una riga per richiesta al modello. Dentro una
    richiesta già in corso (il client instradato che chiama il modello interno o esterno) non
    apre una nuova riga: restituisce quella in corso, che il client completa."""
    in_corso = _IN_CORSO.get()
    if in_corso is not None:
        yield in_corso
        return
    from common.riservatezza import uscite

    chiamata = Chiamata()
    token = _IN_CORSO.set(chiamata)
    token_uscita = uscite._ULTIMA_USCITA.set(None)
    inizio = time.perf_counter()
    esito, extra = RIUSCITO, {}
    try:
        yield chiamata
    except BaseException as e:
        esito, extra = _errore(e)
        raise
    finally:
        _IN_CORSO.reset(token)
        uscita_id = uscite._ULTIMA_USCITA.get()
        uscite._ULTIMA_USCITA.reset(token_uscita)
        try:
            await _scrivi_chiamata(client, sistema, messaggi, chiamata, esito, extra, uscita_id,
                                   int((time.perf_counter() - inizio) * 1000))  # fmt: skip
        except Exception:  # noqa: BLE001
            log.exception("Registro dell'IA non scritto")


async def _scrivi_chiamata(client, sistema, messaggi, chiamata: Chiamata, esito, extra, uscita_id, durata_ms) -> None:
    from common.riservatezza.uscite import contesto_corrente as contesto_uscite

    compito, funzione, tentativo = compito_e_funzione(sistema, messaggi)
    ctx, cu = contesto_corrente(), contesto_uscite()
    funzione = (ctx.funzione or funzione or (cu.contesto if cu.contesto else None)
                or FUNZIONE_DELLA_ROTTA.get(ctx.rotta or "") or ctx.rotta or "altro")  # fmt: skip
    if not compito and funzione == "trasparenza":
        compito = "trasparenza_analisi"  # prompt di analisi composto nel codice (common/trasparenza/analisi.py)
    provider = chiamata.provider or getattr(client, "provider", None)
    segnalazioni = {**chiamata.segnalazioni, **extra}
    if tentativo:
        segnalazioni["nuovo_tentativo"] = True
    if chiamata.richieste > 1:
        segnalazioni["richieste_ai_modelli"] = chiamata.richieste
    await registra_ia(
        funzione, ctx.compito or compito or "non_censito", esito=esito,
        modello=chiamata.modello or getattr(client, "modello", None), provider=provider,
        destinazione=chiamata.destinazione or _destinazione_del_provider(provider),
        livello=chiamata.livello or _livello(sistema, messaggi), pseudonimizzato=chiamata.pseudonimizzato,
        caratteri_inviati=_caratteri(sistema, messaggi), caratteri_ricevuti=len(chiamata.risposta or ""),
        durata_ms=durata_ms, uscita_id=uscita_id, segnalazioni=segnalazioni or None,
    )  # fmt: skip


# --- conservazione -------------------------------------------------------------------------------


async def giorni_conservazione(sessione, ente_id: str | None) -> int:
    """Giorni di conservazione dell'ente (predefiniti 184 = sei mesi; 0 = mai)."""
    from common.models import RegistroIaEnte

    if not ente_id:
        return CONSERVAZIONE_PREDEFINITA
    riga = await sessione.get(RegistroIaEnte, ente_id)
    if riga is None or riga.conservazione_giorni is None:
        return CONSERVAZIONE_PREDEFINITA
    return max(0, int(riga.conservazione_giorni))


async def pulisci(sessione, adesso: datetime | None = None) -> dict[str | None, int]:
    """Cancella le righe più vecchie dei giorni di conservazione di ogni ente (0 = mai) e registra
    la pulizia per ogni ente (funzione «pulizia», compito «conservazione», con il conteggio);
    {ente_id: righe cancellate}. Le righe senza ente seguono i giorni predefiniti."""
    from sqlalchemy import delete, select

    from common.models import Ente, RegistroIa

    adesso = adesso or datetime.now()
    enti = list(await sessione.scalars(select(Ente.id)))
    esiti: dict[str | None, int] = {}
    giorni_di: dict[str | None, int] = {}
    for ente_id in [*enti, None]:
        giorni = await giorni_conservazione(sessione, ente_id)
        giorni_di[ente_id] = giorni
        if giorni <= 0:
            esiti[ente_id] = 0
            continue
        limite = adesso - timedelta(days=giorni)
        condizione = RegistroIa.ente_id.is_(None) if ente_id is None else RegistroIa.ente_id == ente_id
        r = await sessione.execute(delete(RegistroIa).where(condizione, RegistroIa.creato_il < limite))
        esiti[ente_id] = r.rowcount or 0
    for ente_id in enti:
        sessione.add(RegistroIa(
            ente_id=ente_id, funzione="pulizia", compito="conservazione", esito=RIUSCITO, creato_il=adesso.replace(microsecond=0),
            segnalazioni={"cancellate": esiti[ente_id], "conservazione_giorni": giorni_di[ente_id]},
        ))  # fmt: skip
    await sessione.commit()
    if esiti.get(None):
        log.info("Registro dell'IA: %d righe senza ente cancellate", esiti[None])
    return esiti
