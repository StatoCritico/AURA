"""Controllo delle uscite verso destinazioni esterne (C1) e registro delle uscite (C8).

Prima di mandare testo fuori dall'ente (modello esterno, server MCP esterni, altri servizi HTTP)
si chiama [consenti_uscita], che risponde con una [Decisione]:

- `consenti`: si può inviare;
- `chiedi`: serve la conferma di una persona (nei lavori del worker, dove nessuno può
  confermare, diventa `blocca` con il motivo);
- `blocca`: non si invia.

La decisione dipende dai dati rilevati nel contenuto (common/riservatezza/rilevatore.py) e dalla
**modalità** dell'ente, scelta in Amministrazione → Riservatezza (solo ADMIN):

- `rigida`: blocca se c'è qualunque rilevamento, forte o debole;
- `bilanciata` (predefinita): blocca i rilevamenti forti, chiede per i deboli;
- `aperta`: blocca solo le marcature di riservatezza, i codici fiscali e gli IBAN.

Come il file `.privacy-mode` dell'hook `privacy-check.js` di BetterCallClaude Italia, un
contesto (un flusso, un lavoro) può solo rendere la modalità più rigida, mai più permissiva.

Le destinazioni interne (il gateway LLM configurato come interno, i servizi della rete Docker,
gli indirizzi privati e gli host in RISERVATEZZA_HOST_INTERNI) sono sempre consentite e non si
registrano. Ogni uscita esterna, ogni blocco e ogni richiesta di conferma si scrive nel registro
(riservatezza_uscite) SENZA il contenuto. Un errore del controllo blocca l'uscita (fail-closed).
"""

from __future__ import annotations

import contextvars
import ipaddress
import logging
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import delete

from common.riservatezza.rilevatore import (
    CODICE_FISCALE,
    FORTE,
    IBAN,
    MARCATURA_RISERVATO,
    Rilevamento,
    categorie,
    rileva,
)

log = logging.getLogger("common.riservatezza")

# --- modalità e livelli ------------------------------------------------------------------------

RIGIDA = "rigida"
BILANCIATA = "bilanciata"
APERTA = "aperta"
MODALITA = (RIGIDA, BILANCIATA, APERTA)
_SEVERITA = {APERTA: 0, BILANCIATA: 1, RIGIDA: 2}
DESCRIZIONE_MODALITA = {
    RIGIDA: "Rigida: non esce nessun testo con dati rilevati, forti o deboli.",
    BILANCIATA: "Bilanciata: i dati forti (codici fiscali, IBAN, marcature «riservato») non escono; per quelli "
    "deboli (email, telefoni, POD, termini sanitari...) serve una conferma, che nei lavori automatici non c'è.",
    APERTA: "Aperta: non escono solo i testi marcati come riservati e quelli con codici fiscali o IBAN.",
}

PUBBLICO = "PUBBLICO"
INTERNO = "INTERNO"
RISERVATO = "RISERVATO"
LIVELLI = (PUBBLICO, INTERNO, RISERVATO)

CONSENTI = "consenti"
CHIEDI = "chiedi"
BLOCCA = "blocca"
CONFERMATO = "confermato"  # «chiedi» confermato da una persona: registrato a parte
ESITI = (CONSENTI, CHIEDI, BLOCCA, CONFERMATO)

LLM = "LLM"
MCP = "MCP"
HTTP = "HTTP"

NOMI_CATEGORIE = {
    "CODICE_FISCALE": "codice fiscale",
    "IBAN": "IBAN",
    "POD": "POD",
    "PDR": "PDR",
    "PARTITA_IVA": "partita IVA",
    "EMAIL": "email",
    "TELEFONO": "telefono",
    "MARCATURA_RISERVATO": "marcatura di riservatezza",
    "SALUTE": "dati sanitari",
    "NUMERO": "numero",
}


def piu_rigida(*modalita: str | None) -> str:
    """La più rigida fra le modalità valide indicate (bilanciata se nessuna è valida)."""
    valide = [m for m in modalita if m in _SEVERITA]
    return max(valide, key=_SEVERITA.__getitem__) if valide else BILANCIATA


def livello_da_rilevamenti(rilevamenti: Iterable[Rilevamento]) -> str:
    """forte → RISERVATO, debole → INTERNO, nessuno → PUBBLICO."""
    forze = {r.forza for r in rilevamenti}
    return RISERVATO if FORTE in forze else INTERNO if forze else PUBBLICO


def livello(testo: str | None, dichiarato: str | None = None) -> str:
    """Livello di riservatezza di un testo: quello dichiarato, se c'è, altrimenti dal rilevatore."""
    if dichiarato in LIVELLI:
        return dichiarato
    return livello_da_rilevamenti(rileva(testo or ""))


# --- configurazione e contesto -------------------------------------------------------------------


@dataclass
class _Configurazione:
    sessionmaker: Any = None  # async_sessionmaker per il registro e la modalità degli enti
    modalita_predefinita: str = BILANCIATA
    host_interni: frozenset[str] = frozenset()  # "host" esatto o ".dominio"
    lavoro: bool = False  # processo del worker: «chiedi» = blocca
    pseudonimi: bool = True  # C4: pseudonimizzazione degli invii al modello esterno (predefinita)
    pseudonimi_modello: bool = False  # C4: nomi di persona cercati anche con il modello interno


_CONFIGURAZIONE = _Configurazione()


def _host(url: str | None) -> str:
    if not url:
        return ""
    try:
        return (urlsplit(url if "//" in url else f"//{url}").hostname or "").lower()
    except ValueError:
        return ""


def configura(sessionmaker=None, settings=None, *, lavoro: bool | None = None) -> None:
    """All'avvio dell'API e del worker: database del registro, modalità predefinita, host interni
    (RISERVATEZZA_HOST_INTERNI e l'host del modello principale, se è interno)."""
    from common.llm import PROVIDER_ESTERNI

    c = _CONFIGURAZIONE
    if sessionmaker is not None:
        c.sessionmaker = sessionmaker
    if lavoro is not None:
        c.lavoro = lavoro
    if settings is not None:
        c.modalita_predefinita = piu_rigida(getattr(settings, "riservatezza_modalita", BILANCIATA))
        c.pseudonimi = bool(getattr(settings, "riservatezza_pseudonimi", True))
        c.pseudonimi_modello = bool(getattr(settings, "riservatezza_pseudonimi_modello", False))
        host = {h.strip().lower() for h in (getattr(settings, "riservatezza_host_interni", "") or "").split(",")}
        if settings.llm_provider not in PROVIDER_ESTERNI and (h := _host(settings.llm_base_url)):
            host.add(h)  # il gateway del modello principale, interno
        c.host_interni = frozenset(h for h in host if h)


def reimposta_configurazione() -> None:
    """Per i test."""
    global _CONFIGURAZIONE
    _CONFIGURAZIONE = _Configurazione()


@dataclass(frozen=True)
class ContestoUscita:
    """Chi sta facendo uscire il contenuto: ente, utente, flusso. [modalita] può solo rendere più
    rigida quella dell'ente; [livello] è il livello dichiarato del contenuto (C3)."""

    ente_id: str | None = None
    utente: str | None = None
    lavoro: bool | None = None  # None: quello del processo (worker = True)
    contesto: str | None = None  # nome del flusso: verifica, assistente, catasto, ricerca...
    modalita: str | None = None
    livello: str | None = None


_CONTESTO: contextvars.ContextVar[ContestoUscita | None] = contextvars.ContextVar("riservatezza_contesto", default=None)


def contesto_corrente() -> ContestoUscita:
    return _CONTESTO.get() or ContestoUscita()


def _unisci(base: ContestoUscita, altro: ContestoUscita | None) -> ContestoUscita:
    if altro is None:
        return base
    valori = {k: v for k, v in altro.__dict__.items() if v is not None}
    if "modalita" in valori:
        valori["modalita"] = piu_rigida(base.modalita, valori["modalita"]) if base.modalita else valori["modalita"]
    return replace(base, **valori)


def imposta_contesto(**campi) -> contextvars.Token:
    """Imposta il contesto per il resto del task (es. l'API dopo l'autenticazione)."""
    return _CONTESTO.set(_unisci(contesto_corrente(), ContestoUscita(**campi)))


@contextmanager
def usa_contesto(**campi) -> Iterator[ContestoUscita]:
    """Contesto valido dentro il blocco `with` (es. un lavoro del worker per un ente)."""
    token = imposta_contesto(**campi)
    try:
        yield contesto_corrente()
    finally:
        _CONTESTO.reset(token)


# --- destinazioni --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Destinazione:
    nome: str
    tipo: str = HTTP  # LLM, MCP, HTTP
    url: str | None = None
    interna: bool | None = None  # None: si ricava dall'indirizzo

    def descrizione(self) -> str:
        """Nome e host, senza percorso né parametri (che potrebbero contenere testo dell'utente)."""
        host = _host(self.url)
        return (f"{self.nome} ({host})" if host and host not in self.nome else self.nome)[:300]


def host_interno(host: str) -> bool:
    """Servizi della rete Docker (nomi senza punto), localhost, indirizzi privati e host configurati."""
    host = host.lower().strip("[]")
    if not host:
        return True  # percorso relativo: stesso servizio
    for h in _CONFIGURAZIONE.host_interni:
        if host == h or (h.startswith(".") and host.endswith(h)):
            return True
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return "." not in host  # nome di un servizio della rete Docker


def destinazione_interna(destinazione: Destinazione | str) -> bool:
    if isinstance(destinazione, str):
        return host_interno(_host(destinazione))
    if destinazione.interna is not None:
        return destinazione.interna
    return host_interno(_host(destinazione.url)) if destinazione.url else False


# --- decisione -----------------------------------------------------------------------------------


@dataclass
class Decisione:
    esito: str  # consenti | chiedi | blocca (confermato si registra, ma qui è consenti)
    motivo: str | None = None
    rilevamenti: list[Rilevamento] = field(default_factory=list)
    interna: bool = False

    @property
    def consentita(self) -> bool:
        return self.esito == CONSENTI


class UscitaNegata(Exception):
    """Uscita non consentita (blocca o chiedi): il messaggio è il motivo, leggibile."""

    def __init__(self, decisione: Decisione):
        super().__init__(decisione.motivo or "Uscita verso l'esterno non consentita")
        self.decisione = decisione


def _elenco(rilevamenti: Iterable[Rilevamento]) -> str:
    return ", ".join(NOMI_CATEGORIE.get(c, c.lower()) for c in categorie(rilevamenti))


def valuta(rilevamenti: list[Rilevamento], modalita: str, *, lavoro: bool = False,
           livello_dichiarato: str | None = None) -> tuple[str, str | None]:  # fmt: skip
    """Esito e motivo (senza i dati, solo le categorie) per la modalità indicata. Un contenuto di
    livello RISERVATO (dichiarato o ricavato) non esce in nessuna modalità."""
    esito, motivo = _valuta(rilevamenti, piu_rigida(modalita), lavoro)
    if livello_dichiarato == RISERVATO and esito != BLOCCA:
        return BLOCCA, "Contenuto di livello riservato: non esce verso destinazioni esterne"
    return esito, motivo


def _valuta(rilevamenti: list[Rilevamento], modalita: str, lavoro: bool) -> tuple[str, str | None]:
    if not rilevamenti:
        return CONSENTI, None
    forti = [r for r in rilevamenti if r.forza == FORTE]
    deboli = [r for r in rilevamenti if r.forza != FORTE]
    if modalita == RIGIDA:
        return BLOCCA, f"Dati rilevati ({_elenco(rilevamenti)}): modalità rigida, uscita bloccata"
    if modalita == APERTA:
        bloccanti = [r for r in rilevamenti if r.categoria in (MARCATURA_RISERVATO, CODICE_FISCALE, IBAN)]
        if bloccanti:
            return BLOCCA, f"Dati rilevati ({_elenco(bloccanti)}): bloccati anche in modalità aperta"
        return CONSENTI, f"Dati rilevati ({_elenco(rilevamenti)}) ammessi in modalità aperta"
    if forti:
        return BLOCCA, f"Dati riservati rilevati ({_elenco(forti)}): modalità bilanciata, uscita bloccata"
    if lavoro:
        return BLOCCA, (f"Dati da confermare ({_elenco(deboli)}): serve la conferma di una persona, che nei lavori "
                        "automatici non c'è, quindi l'uscita è bloccata")  # fmt: skip
    return CHIEDI, f"Dati da confermare ({_elenco(deboli)}): serve la conferma prima dell'invio"


def testo_da_inviare(contenuto: Any, profondita: int = 0) -> str:
    """Tutte le stringhe di un contenuto (testo, dizionario, elenco), come walkStrings di BCC."""
    if contenuto is None or profondita > 8:
        return ""
    if isinstance(contenuto, str):
        return contenuto
    if isinstance(contenuto, bytes):
        return contenuto.decode("utf-8", errors="ignore")
    if isinstance(contenuto, dict):
        return "\n".join(testo_da_inviare(v, profondita + 1) for v in contenuto.values())
    if isinstance(contenuto, (list, tuple, set)):
        return "\n".join(testo_da_inviare(v, profondita + 1) for v in contenuto)
    return str(contenuto)


async def modalita_ente(ente_id: str | None, sessione=None) -> str:
    """Modalità dell'ente (la riga di riservatezza_enti o quella predefinita)."""
    from common.riservatezza.modelli import RiservatezzaEnte

    predefinita = _CONFIGURAZIONE.modalita_predefinita
    if not ente_id:
        return predefinita
    if sessione is not None:
        riga = await sessione.get(RiservatezzaEnte, ente_id)
    elif _CONFIGURAZIONE.sessionmaker is not None:
        async with _CONFIGURAZIONE.sessionmaker() as s:
            riga = await s.get(RiservatezzaEnte, ente_id)
    else:
        return predefinita
    return riga.modalita if riga is not None and riga.modalita in MODALITA else predefinita


async def pseudonimi_ente(ente_id: str | None, sessione=None) -> bool:
    """Pseudonimizzazione degli invii al modello esterno (C4) attiva per l'ente: la scelta
    dell'ente (riservatezza_enti.pseudonimi) se c'è, altrimenti RISERVATEZZA_PSEUDONIMI."""
    from common.riservatezza.modelli import RiservatezzaEnte

    predefinita = _CONFIGURAZIONE.pseudonimi
    if not ente_id:
        return predefinita
    if sessione is not None:
        riga = await sessione.get(RiservatezzaEnte, ente_id)
    elif _CONFIGURAZIONE.sessionmaker is not None:
        async with _CONFIGURAZIONE.sessionmaker() as s:
            riga = await s.get(RiservatezzaEnte, ente_id)
    else:
        return predefinita
    return riga.pseudonimi if riga is not None and riga.pseudonimi is not None else predefinita


def pseudonimi_con_modello() -> bool:
    """RISERVATEZZA_PSEUDONIMI_MODELLO: i nomi di persona si chiedono anche al modello interno."""
    return _CONFIGURAZIONE.pseudonimi_modello


async def _registra(sessione, **valori) -> None:
    from common.riservatezza.modelli import UscitaRegistrata

    riga = UscitaRegistrata(**valori)
    if sessione is not None:
        sessione.add(riga)  # la conferma (commit) è di chi chiama
        return
    if _CONFIGURAZIONE.sessionmaker is None:
        log.info("Uscita %s verso %s: %s (%s)", valori["tipo"], valori["destinazione"], valori["esito"],
                 valori.get("motivo") or "nessun dato rilevato")  # fmt: skip
        return
    async with _CONFIGURAZIONE.sessionmaker() as s:
        s.add(riga)
        await s.commit()
        _ULTIMA_USCITA.set(riga.id)  # S2: collegamento dal registro dell'IA (common/registro_ia.py)


# S2 (common/registro_ia.py): id dell'ultima riga del registro delle uscite scritta in questo task
_ULTIMA_USCITA: contextvars.ContextVar[int | None] = contextvars.ContextVar("riservatezza_ultima_uscita", default=None)


async def consenti_uscita(
    destinazione: Destinazione | str,
    contenuto: Any,
    *,
    ente: Any = None,
    contesto: ContestoUscita | None = None,
    sessione=None,
    livello: str | None = None,
    confermato: bool = False,
    alternativa_interna: bool = False,
    nota: str | None = None,
) -> Decisione:
    """Decide se [contenuto] può andare a [destinazione] e lo registra (mai il contenuto).

    [ente]: oggetto Ente o id (altrimenti quello del contesto); [contesto]: si aggiunge a quello
    corrente; [sessione]: la riga del registro si aggiunge lì e la conferma chi chiama (altrimenti
    una sessione propria); [livello]: livello dichiarato del contenuto; [confermato]: una persona
    ha confermato un «chiedi»; [alternativa_interna]: se l'uscita non è consentita il contenuto va
    a un servizio interno (es. il modello interno) e il diniego non si registra; [nota]: si
    aggiunge al motivo di un'uscita consentita (es. «testo pseudonimizzato», mai dati).
    Qualunque errore del controllo blocca l'uscita."""
    try:
        if isinstance(destinazione, str):
            destinazione = Destinazione(nome=_host(destinazione) or destinazione, url=destinazione)
        ctx = _unisci(contesto_corrente(), contesto)
        if destinazione_interna(destinazione):
            return Decisione(CONSENTI, "Destinazione interna", interna=True)
        ente_id = (ente if isinstance(ente, str) else getattr(ente, "id", None)) or ctx.ente_id
        lavoro = _CONFIGURAZIONE.lavoro if ctx.lavoro is None else ctx.lavoro
        rilevamenti = rileva(testo_da_inviare(contenuto))
        modalita = piu_rigida(await modalita_ente(ente_id, sessione), ctx.modalita)
        dichiarato = livello or ctx.livello
        esito, motivo = valuta(rilevamenti, modalita, lavoro=lavoro, livello_dichiarato=dichiarato)
        registrato = esito
        if esito == CHIEDI and confermato:
            esito, registrato = CONSENTI, CONFERMATO
            motivo = f"{motivo.split(':')[0]}: confermato da {ctx.utente or 'utente'}" if motivo else None
        decisione = Decisione(esito, motivo, rilevamenti)
        if esito == CONSENTI and nota:
            motivo = f"{motivo}; {nota}" if motivo else nota
        if esito == CONSENTI or not alternativa_interna:
            await _registra(
                sessione, ente_id=ente_id, utente=ctx.utente, tipo=destinazione.tipo,
                destinazione=destinazione.descrizione(), contesto=(ctx.contesto or "")[:100] or None,
                livello=dichiarato if dichiarato in LIVELLI else livello_da_rilevamenti(rilevamenti),
                modalita=modalita, categorie=categorie(rilevamenti), esito=registrato,
                motivo=(motivo or "")[:500] or None,
            )  # fmt: skip
        if esito != CONSENTI:
            log.info("Uscita %s verso %s: %s (%s)", destinazione.tipo, destinazione.descrizione(), esito, motivo)
        return decisione
    except Exception:  # noqa: BLE001 - fail-closed: qualunque errore blocca
        log.exception("Controllo della riservatezza non riuscito: uscita bloccata")
        return Decisione(BLOCCA, "Controllo della riservatezza non riuscito: uscita bloccata per prudenza")


async def richiedi_uscita(destinazione: Destinazione | str, contenuto: Any, **opzioni) -> Decisione:
    """Come [consenti_uscita], ma solleva UscitaNegata se l'uscita non è consentita."""
    decisione = await consenti_uscita(destinazione, contenuto, **opzioni)
    if not decisione.consentita:
        raise UscitaNegata(decisione)
    return decisione


async def pulisci(sessione, mesi: int, adesso: datetime | None = None) -> int:
    """Cancella le righe del registro più vecchie di [mesi] (30 giorni l'uno); quante."""
    from common.riservatezza.modelli import UscitaRegistrata

    limite = (adesso or datetime.now()) - timedelta(days=30 * mesi)
    r = await sessione.execute(delete(UscitaRegistrata).where(UscitaRegistrata.created_at < limite))
    await sessione.commit()
    return r.rowcount or 0
