"""Mappatura fra le funzioni neutre di AURA e le operazioni del web service: un JSON che scrive l'amministratore.

AURA non conosce i nomi delle operazioni del gestionale: [proponi] li cerca per somiglianza nel WSDL letto e l'amministratore
sceglie e prova. Nessuna mappatura è predefinita; [PRESET] contiene solo la parte di sessione ricavata da un manuale
pubblico, segnata come non verificata. Le funzioni di lettura rifiutano le operazioni che dal nome sembrano
scrivere: AURA nel gestionale non scrive mai.
"""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from common.contabilita import numeri as N
from common.contabilita.gestionale import wsdl as W
from common.contabilita.gestionale.soap import ClienteSoap, ErroreSoap, Risposta, Sessione, valida_percorso

# --------------------------------------------------------------------------- funzioni neutre


@dataclass(frozen=True)
class Dato:
    nome: str
    etichetta: str
    tipo: str = "testo"  # testo | data | importo | intero | file
    simili: str = ""  # altri nomi usati nei gestionali, per la proposta
    necessario: bool = False


@dataclass(frozen=True)
class Funzione:
    nome: str
    titolo: str
    a_cosa_serve: str
    parole: str  # parole che ci si aspetta nel nome dell'operazione
    parametri: tuple[Dato, ...]
    campi: tuple[Dato, ...]
    elenco: bool = True


_ID = Dato("id", "Identificativo della fattura", simili="idfattura idfatt iddocumento iddoc chiave progressivo protocollo idfile invoiceid", necessario=True)
_CIG = Dato("cig", "CIG", simili="codicecig cigcode")
_PIVA = Dato("partita_iva", "Partita IVA del fornitore", simili="piva partitaiva codicefiscalefornitore pivafornitore vatnumber idfiscale")
_DAL = Dato("dal", "Dal giorno", "data", "datada datainizio dadata dtda dtinizio datefrom periododa")
_AL = Dato("al", "Al giorno", "data", "dataa datafine adata dta dtfine dateto periodoa")
_PAGINA = Dato("pagina", "Pagina", "intero", "numeropagina numpagina page pagenumber paginacorrente")
_PER_PAGINA = Dato("per_pagina", "Righe per pagina", "intero", "righeperpagina dimensionepagina pagesize maxrighe maxrows numrighe")
_STATO = Dato("stato", "Stato", simili="statofattura codstato status statodocumento")
_FORNITORE = Dato("fornitore", "Fornitore", simili="ragionesociale denominazione nomefornitore descfornitore supplier")

FUNZIONI: dict[str, Funzione] = {f.nome: f for f in (
    Funzione("elenco_fatture", "Elenco delle fatture", "Trova le fatture nuove per CIG, partita IVA o periodo", "elenco lista ricerca cerca get fatture fattura "
             "documenti invoice invoices search list", (_CIG, _PIVA, _DAL, _AL, _STATO, _PAGINA, _PER_PAGINA), (
                 _ID, Dato("numero", "Numero", simili="numerofattura numfattura nrfattura numdoc numerodocumento", necessario=True),
                 Dato("data", "Data", "data", "datafattura datadocumento dtfattura datadoc", necessario=True), _FORNITORE, _PIVA, _CIG,
                 Dato("cup", "CUP", simili="codicecup"), Dato("imponibile", "Imponibile", "importo", "importoimponibile impimponibile"),
                 Dato("iva", "IVA", "importo", "imposta importoiva"),
                 Dato("totale", "Totale", "importo", "importototale importo totaledocumento importofattura totalefattura"), _STATO,
                 Dato("tipo_documento", "Tipo di documento", simili="tipodoc tipodocumento tipofattura"),
                 Dato("identificativo_sdi", "Identificativo SdI", simili="idsdi identificativosdi progressivosdi"),
                 Dato("data_ricezione", "Data di ricezione", "data", "dataricezione dataarrivo dataregistrazione"),
                 Dato("data_scadenza", "Scadenza", "data", "datascadenza scadenza"), Dato("nome_file", "Nome del file", simili="nomefile filename"))),
    Funzione("fattura_xml", "File XML della fattura", "Scarica il file originale (XML o p7m)", "fattura xml file documento allegato scarica download get "
             "contenuto invoice", (_ID, _CIG, _PIVA), (
                 Dato("contenuto", "File", "file", "xml file filexml contenutofile documento allegato fatturaxml content data base64", necessario=True),
                 Dato("nome_file", "Nome del file", simili="nomefile filename nome")), elenco=False),
    Funzione("stato_fattura", "Stato della fattura", "Liquidazione e mandato di una fattura", "stato fattura liquidazione iter get status", (_ID, _CIG, _PIVA), (
        Dato("stato", "Stato", simili="statofattura codstato status descstato", necessario=True),
        Dato("liquidazione_numero", "Numero della liquidazione", simili="numliquidazione numeroliquidazione idliquidazione"),
        Dato("liquidazione_data", "Data della liquidazione", "data", "dataliquidazione dtliquidazione"),
        Dato("importo_liquidato", "Importo liquidato", "importo", "liquidato impliquidato importoliquidazione"),
        Dato("mandato_numero", "Numero del mandato", simili="nummandato numeromandato nrmandato mandato"),
        Dato("mandato_data", "Data del mandato", "data", "datamandato datapagamento dtmandato"),
        Dato("importo_pagato", "Importo pagato", "importo", "pagato importomandato impmandato importopagamento")), elenco=False),
    Funzione("pagamenti", "Pagamenti", "Mandati di una fattura, di un CIG o di un periodo", "pagamenti pagamento mandati mandato elenco lista payments",
             (_ID, _CIG, _PIVA, _DAL, _AL, _PAGINA, _PER_PAGINA), (
                 Dato("fattura_id", "Identificativo della fattura", simili="idfattura iddocumento idfatt"),
                 Dato("mandato_numero", "Numero del mandato", simili="nummandato numeromandato nrmandato mandato numero", necessario=True),
                 Dato("data", "Data", "data", "datamandato datapagamento dtmandato", necessario=True),
                 Dato("importo", "Importo", "importo", "importomandato importopagato impmandato pagato", necessario=True))),
    Funzione("ordini", "Ordini", "Ordini emessi su un CIG", "ordini ordine elenco lista ricerca orders order", (_CIG, _PIVA, _DAL, _AL, _PAGINA, _PER_PAGINA), (
        Dato("id", "Identificativo", simili="idordine chiave"), Dato("numero", "Numero", simili="numeroordine numordine nrordine", necessario=True),
        Dato("data", "Data", "data", "dataordine dtordine"), _CIG, _FORNITORE, Dato("importo", "Importo", "importo", "importoordine totale importototale"),
        Dato("fatturato", "Già fatturato", "importo", "importofatturato evaso importoevaso"),
        Dato("residuo", "Residuo", "importo", "importoresiduo daevadere"), Dato("stato", "Stato", simili="statoordine"))),
    Funzione("autorizzazioni_spesa", "Autorizzazioni di spesa (budget)", "Importo autorizzato, utilizzato e residuo", "autorizzazioni autorizzazione budget "
             "impegni impegno subautorizzazione spesa disponibilita residuo", (
                 Dato("codice", "Codice dell'autorizzazione", simili="codautorizzazione codicebudget numeroautorizzazione codbudget progetto"),
                 Dato("anno", "Anno", "intero", "esercizio annocompetenza"), _CIG, _PAGINA, _PER_PAGINA), (
                 Dato("codice", "Codice", simili="codautorizzazione codicebudget numeroautorizzazione codbudget progetto", necessario=True),
                 Dato("descrizione", "Descrizione", simili="descr desc"), Dato("conto", "Conto", simili="codiceconto contoeconomico pdc"),
                 Dato("anno", "Anno", "intero", "esercizio annocompetenza"), Dato("importo", "Autorizzato", "importo", "importoautorizzato stanziato budget assegnato"),
                 Dato("utilizzato", "Utilizzato", "importo", "importoutilizzato impegnato consumato speso"),
                 Dato("residuo", "Residuo", "importo", "importoresiduo disponibile disponibilita"))),
)}  # fmt: skip

FORMATI_DATA = {"aaaa-mm-gg": "%Y-%m-%d", "gg/mm/aaaa": "%d/%m/%Y", "gg-mm-aaaa": "%d-%m-%Y", "gg.mm.aaaa": "%d.%m.%Y", "aaaammgg": "%Y%m%d",
                "ggmmaaaa": "%d%m%Y", "aaaa-mm-ggThh:mm:ss": "%Y-%m-%dT%H:%M:%S"}  # fmt: skip
FORMATI_NUMERO = ("punto", "virgola", "centesimi")
FORMATI_FILE = ("base64", "testo")
_SCRIVE = re.compile(r"^(?:ws|do|set|crea\w*|ins\w*|inserisc\w*|agg\w*|upd\w*|del\w*|canc\w*|elimin\w*|modif\w*|registra|salva|save|put|post|add|insert|"
                     r"create|remove|annulla|approva|liquida|contabilizza|invia|send|store|write|varia|chiudi|apri|storna|emett\w*)$")  # fmt: skip


# --------------------------------------------------------------------------- modello della mappatura


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_max_length=1000)


def _percorso(v: str | None) -> str | None:
    return valida_percorso(v) if v else None


class Regola(_M):
    percorso: str = Field(max_length=500)
    formato: str | None = Field(None, max_length=30)  # vuoto = riconosciuto dal valore
    valori: dict[str, str] = Field(default_factory=dict, max_length=60)  # traduzione dei codici {gestionale: AURA}, o viceversa per i parametri

    _p = field_validator("percorso")(classmethod(lambda _c, v: valida_percorso(v)))

    @field_validator("formato")
    @classmethod
    def _formato(cls, v):
        if v and v not in FORMATI_DATA and v not in FORMATI_NUMERO and v not in FORMATI_FILE:
            raise ValueError(f"formato non previsto: {v}")
        return v or None


class Esito(_M):
    """Esito scritto dal servizio dentro la risposta (stato di ritorno), oltre ai Fault."""

    percorso: str = Field(max_length=500)
    buoni: list[str] = Field(default_factory=lambda: ["0", "OK", "true"], min_length=1, max_length=20)
    messaggio: str | None = Field(None, max_length=500)

    _p = field_validator("percorso", "messaggio")(classmethod(lambda _c, v: _percorso(v)))


class Pagine(_M):
    prima: int = Field(1, ge=0, le=1)  # numero della prima pagina
    righe: int = Field(100, ge=1, le=1000)
    altre: str | None = Field(None, max_length=500)  # percorso di «ci sono altre pagine» (vero/falso)
    totale: str | None = Field(None, max_length=500)  # percorso del numero totale di righe o di pagine
    totale_di: Literal["righe", "pagine"] = "righe"

    _p = field_validator("altre", "totale")(classmethod(lambda _c, v: _percorso(v)))


class FunzioneMappa(_M):
    operazione: str = Field(max_length=400)
    parametri: dict[str, Regola] = Field(default_factory=dict)
    fissi: dict[str, str] = Field(default_factory=dict, max_length=40)  # {percorso: valore} uguali per ogni chiamata
    elenco: str | None = Field(None, max_length=500)  # percorso dell'elemento ripetuto
    campi: dict[str, Regola] = Field(default_factory=dict)
    esito: Esito | None = None
    pagine: Pagine | None = None
    conferma_lettura: bool = False  # l'amministratore dichiara che l'operazione non scrive

    _p = field_validator("elenco")(classmethod(lambda _c, v: _percorso(v)))

    @field_validator("fissi")
    @classmethod
    def _fissi(cls, v):
        return {valida_percorso(k): x for k, x in v.items()}


class SessioneMappa(_M):
    """Operazione di accesso. `utente` e `password`: percorsi dei parametri; i valori vengono dalla configurazione, cifrati."""

    operazione: str = Field("", max_length=400)
    utente: str | None = Field(None, max_length=500)
    password: str | None = Field(None, max_length=500)
    fissi: dict[str, str] = Field(default_factory=dict, max_length=40)
    identificativo: str | None = Field(None, max_length=500)  # percorso nella risposta
    posizione: Literal["parametro", "intestazione_soap", "intestazione_http"] = "parametro"
    nome: str = Field("", max_length=500)  # percorso del parametro o nome dell'intestazione
    ns: str = Field("", max_length=300)
    durata_minuti: int = Field(20, ge=1, le=1440)
    scaduta: list[str] = Field(default_factory=lambda: ["sessione scaduta", "sessione non valida"], max_length=20)

    _p = field_validator("utente", "password", "identificativo")(classmethod(lambda _c, v: _percorso(v)))
    _f = field_validator("fissi")(classmethod(lambda _c, v: {valida_percorso(k): x for k, x in v.items()}))


class Mappatura(_M):
    versione: Literal[1] = 1
    nome: str = Field("", max_length=150)
    verificata: bool = False  # provata dall'amministratore sul servizio vero
    avvertenza: str = Field("", max_length=1000)
    data: str | None = Field(None, max_length=30)  # formato delle date nelle richieste e nelle risposte, se non indicato nel campo
    numero: str | None = Field(None, max_length=30)
    sessione: SessioneMappa | None = None
    funzioni: dict[str, FunzioneMappa] = Field(default_factory=dict)

    @field_validator("data")
    @classmethod
    def _data(cls, v):
        if v and v not in FORMATI_DATA:
            raise ValueError(f"formato della data non previsto: {v}")
        return v or None

    @field_validator("numero")
    @classmethod
    def _numero(cls, v):
        if v and v not in FORMATI_NUMERO:
            raise ValueError(f"formato dei numeri non previsto: {v}")
        return v or None

    @field_validator("funzioni")
    @classmethod
    def _funzioni(cls, v):
        for nome, f in v.items():
            d = FUNZIONI.get(nome)
            if d is None:
                raise ValueError(f"funzione non prevista: {nome}")
            for chi, ammessi, scritti in (("parametro", d.parametri, f.parametri), ("campo", d.campi, f.campi)):
                if strani := set(scritti) - {x.nome for x in ammessi}:
                    raise ValueError(f"{d.titolo}: {chi} non previsto «{sorted(strani)[0]}»")
        return v


PRESET: dict[str, dict[str, Any]] = {
    "nfs": {
        "titolo": "NFS: solo l'accesso a sessione (non verificato)",
        "mappatura": Mappatura(
            nome="NFS – accesso a sessione", data="gg/mm/aaaa",
            avvertenza="Non verificato. Da un manuale pubblico di un'altra azienda sanitaria: SOAP 1.1 rpc/encoded, l'operazione GETUTENTE "
                       "restituisce un IdSessione da passare a ogni chiamata. La versione in uso può essere diversa. Nessuna operazione per "
                       "leggere fatture, liquidazioni o mandati è nota: vanno chieste al fornitore.",
            sessione=SessioneMappa(operazione="GETUTENTE", identificativo="IdSessione", nome="IdSessione"),
        ).model_dump(),
    },
}  # fmt: skip


def leggi(dati: Any) -> Mappatura:
    """Mappatura dal JSON; ValueError con un messaggio leggibile."""
    try:
        return Mappatura.model_validate(dati or {})
    except ValidationError as e:
        x = e.errors()[0]
        dove = " → ".join(str(p) for p in x["loc"])
        raise ValueError(f"Mappatura non valida{f' ({dove})' if dove else ''}: {str(x['msg']).removeprefix('Value error, ')}") from e


def _parole(nome: str) -> list[str]:
    t = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    t = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", t)
    t = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", t)
    return [p for p in re.split(r"[^a-z0-9]+", t.lower()) if p]


def sembra_scrittura(nome: str) -> bool:
    """Il nome dell'operazione comincia con un verbo che scrive (CREARIGABOLLA, insertInvoice, SalvaFattura)."""
    p = _parole(nome)
    while p and p[0] in ("ws", "do", "nfs"):
        p = p[1:]
    if not p:
        return False
    return bool(_SCRIVE.match(p[0])) or (len(p) == 1 and bool(re.match(
        r"(crea|insert|inser|update|delete|cancella|elimina|modifica|salva|annulla|registra|aggiorna|invia)", p[0])))  # fmt: skip


def _risolvi(struttura: dict[str, Any] | None, nome: str) -> str:
    """Chiave completa di un'operazione scritta anche solo con il nome (preset, importazioni da un'altra installazione)."""
    ops = (struttura or {}).get("operazioni", [])
    if any(o["chiave"] == nome for o in ops):
        return nome
    breve = nome.rsplit("/", 1)[-1].lower()
    trovate = [o["chiave"] for o in ops if o["nome"].lower() == breve]
    return trovate[0] if len(trovate) == 1 or (trovate and "/" not in nome) else nome


def aggancia(m: Mappatura, struttura: dict[str, Any] | None) -> Mappatura:
    """Completa le chiavi delle operazioni con il WSDL letto."""
    if struttura:
        if m.sessione and m.sessione.operazione:
            m.sessione.operazione = _risolvi(struttura, m.sessione.operazione)
        for f in m.funzioni.values():
            f.operazione = _risolvi(struttura, f.operazione)
    return m


def problemi(m: Mappatura, struttura: dict[str, Any] | None, con_sessione: bool = False) -> dict[str, list[str]]:
    """Ciò che manca o non torna, per funzione («sessione» compresa): una funzione con problemi non si usa."""
    uscita: dict[str, list[str]] = {}

    def controlla(op: dict, percorsi: dict[str, str], verso: str, cosa: str) -> list[str]:
        noti = {x["percorso"]: x for x in W.piatti(op[verso]["campi"])}
        # contenuto non descritto (xs:any, tipi troppo profondi): sotto quei punti il percorso non si può controllare
        aperto = tuple(p[:-1] if x["nome"] == "*" else f"{p}/" for p, x in noti.items() if x["tipo"] == "any")
        return [f"{cosa} «{nome}»: «{p}» non c'è nel WSDL" for nome, p in percorsi.items()
                if p != "." and "xml()" not in p and p.lstrip("/") not in noti and not p.lstrip("/").startswith(aperto)
                and "*" not in p]  # fmt: skip

    if con_sessione:
        s, elenco = m.sessione, []
        if s is None or not s.operazione:
            elenco.append("Manca l'operazione di accesso")
        else:
            elenco += [f"Manca {t}" for t, v in (("il percorso dell'identificativo di sessione", s.identificativo), ("il nome del parametro che lo "
                       "riceve", s.nome), ("il parametro dell'utente", s.utente), ("il parametro della password", s.password)) if not v]  # fmt: skip
            try:
                op = W.operazione(struttura, s.operazione)
                elenco += controlla(op, {k: v for k, v in (("utente", s.utente), ("password", s.password)) if v}, "ingresso", "Parametro")
                elenco += controlla(op, {"identificativo": s.identificativo} if s.identificativo else {}, "uscita", "Campo")
            except ErroreSoap as e:
                elenco.append(str(e))
        if elenco:
            uscita["sessione"] = elenco
    for nome, f in m.funzioni.items():
        d, elenco = FUNZIONI[nome], []
        try:
            op = W.operazione(struttura, f.operazione)
            if sembra_scrittura(op["nome"]) and not f.conferma_lettura:
                elenco.append(f"«{op['nome']}» dal nome sembra scrivere nel gestionale: AURA usa solo operazioni di lettura")
            elenco += controlla(op, {k: r.percorso for k, r in f.parametri.items()} | {k: k for k in f.fissi}, "ingresso", "Parametro")
            prima = f"{f.elenco.strip('/')}/" if f.elenco and f.elenco != "." else ""
            elenco += controlla(op, {k: r.percorso if r.percorso.startswith("/") else ("." if r.percorso == "." else prima + r.percorso)
                                     for k, r in f.campi.items()}, "uscita", "Campo")  # fmt: skip
        except ErroreSoap as e:
            elenco.append(str(e))
        elenco += [f"Manca il campo «{c.etichetta}»" for c in d.campi if c.necessario and c.nome not in f.campi]
        if d.elenco and not f.elenco:
            elenco.append("Manca l'elemento che si ripete per ogni riga")
        if f.pagine and "pagina" not in f.parametri:
            elenco.append("Per leggere più pagine serve il parametro «Pagina»")
        if nome in ("fattura_xml", "stato_fattura") and not f.parametri:
            elenco.append("Manca il parametro che identifica la fattura")
        if elenco:
            uscita[nome] = elenco
    return uscita


# --------------------------------------------------------------------------- proposte per somiglianza


def _compatto(nome: str) -> str:
    return "".join(_parole(nome))


def _somiglianza(d: Dato, nome: str) -> float:
    n = _compatto(nome)
    candidati = [_compatto(d.nome), *d.simili.split()]
    if n in candidati:
        return 1.0 - candidati.index(n) * 0.005
    voto = max(SequenceMatcher(None, n, c).ratio() for c in candidati)
    if any(len(c) > 3 and (n.endswith(c) or n.startswith(c)) for c in candidati):
        voto = max(voto, 0.8)
    return voto


def _abbina(dati: tuple[Dato, ...], campi: list[dict], soglia: float = 0.75) -> dict[str, tuple[str, float]]:
    """Un campo del WSDL per ogni dato, prima le somiglianze migliori; un campo si usa una volta sola."""
    tipi = {"data": ("date", "dateTime"), "importo": ("decimal", "double", "float"), "intero": ("int", "integer", "long", "short"), "file": ("base64Binary",)}
    voti = []
    for d in dati:
        for i, c in enumerate(campi):
            if (v := _somiglianza(d, c["nome"])) >= soglia or (d.tipo == "file" and c["tipo"] == "base64Binary"):
                voti.append((max(v, soglia) + (0.05 if c["tipo"] in tipi.get(d.tipo, ()) else 0), -i, d.nome, c["percorso"]))
    uscita: dict[str, tuple[str, float]] = {}
    usati: set[str] = set()
    for v, _, nome, p in sorted(voti, reverse=True):
        if nome not in uscita and p not in usati:
            uscita[nome] = (p, round(min(v, 1.0), 2))
            usati.add(p)
    return uscita


def operazioni_probabili(funzione: str, struttura: dict[str, Any]) -> list[dict[str, Any]]:
    """Operazioni in ordine di somiglianza con la funzione: suggerimento, non una conferma."""
    parole = FUNZIONI[funzione].parole.split()
    voti = []
    for o in struttura["operazioni"]:
        mie = _parole(o["nome"])
        intero = "".join(mie)
        v = sum(1.0 if p in mie else 0.6 if len(p) > 4 and p in intero else 0 for p in parole)
        if sembra_scrittura(o["nome"]):
            v = -1
        voti.append((v, o))
    return [{"chiave": o["chiave"], "voto": round(v, 2)} for v, o in sorted(voti, key=lambda x: -x[0]) if v > 0][:10]


def proponi(funzione: str, op: dict[str, Any]) -> dict[str, Any]:
    """Mappatura proposta per un'operazione scelta, con la somiglianza di ogni campo. Da controllare e provare."""
    d = FUNZIONI[funzione]
    ingresso = [c for c in W.piatti(op["ingresso"]["campi"]) if c["foglia"]]
    parametri = _abbina(d.parametri, ingresso)
    uscita = [c for c in W.piatti(op["uscita"]["campi"]) if c["foglia"]]
    elenco, campi = None, _abbina(d.campi, uscita)
    if d.elenco:
        gruppi = {c["elenco"] for c in uscita if c["elenco"]}
        voti = {g: _abbina(d.campi, [c for c in uscita if c["percorso"].startswith(g + "/")]) for g in gruppi}
        if voti:
            elenco = max(voti, key=lambda g: (len(voti[g]), -len(g)))
            campi = {k: (p[len(elenco) + 1:], v) for k, (p, v) in voti[elenco].items()}
    return {"funzione": FunzioneMappa(operazione=op["chiave"], elenco=elenco, parametri={k: Regola(percorso=p) for k, (p, _) in parametri.items()},
                                      campi={k: Regola(percorso=p) for k, (p, _) in campi.items()}).model_dump(),
            "somiglianza": {"parametri": {k: v for k, (_, v) in parametri.items()}, "campi": {k: v for k, (_, v) in campi.items()}},
            "testo_xml": [c["percorso"] for c in uscita if c["tipo"] in ("string", "") and re.search(r"xml|out|risposta|result|return", c["nome"], re.I)][:5]
            if not campi else []}  # fmt: skip


# --------------------------------------------------------------------------- conversioni


def scrivi_valore(d: Dato, v: Any, r: Regola, m: Mappatura) -> str:
    if d.tipo == "data" and isinstance(v, date):
        t = v.strftime(FORMATI_DATA[r.formato if r.formato in FORMATI_DATA else m.data or "aaaa-mm-gg"])
    elif isinstance(v, Decimal):
        f = r.formato or m.numero
        t = str(int(v * 100)) if f == "centesimi" else format(v, "f").replace(".", ",") if f == "virgola" else format(v, "f")
    else:
        t = str(v)
    return r.valori.get(t, t)


def leggi_data(t: str, formato: str | None = None) -> date:
    t = t.strip()
    if formato:
        try:
            return datetime.strptime(t[:19] if "T" in formato else t, FORMATI_DATA[formato]).date()
        except ValueError:
            pass  # il servizio non sempre rispetta il formato dichiarato: si riconosce dal valore
    if x := re.match(r"(\d{4})-(\d{2})-(\d{2})(?:$|[T +Z])", t):
        return date(*map(int, x.groups()))
    if x := re.match(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})(?:$|\s)", t):  # all'italiana: prima il giorno
        g, me, a = map(int, x.groups())
        return date(a, me, g)
    if re.fullmatch(r"\d{8}", t):
        return date(int(t[:4]), int(t[4:6]), int(t[6:])) if t[:2] in ("19", "20") else date(int(t[4:]), int(t[2:4]), int(t[:2]))
    raise ValueError(f"«{t[:40]}» non è una data riconosciuta")


def leggi_numero(t: str, formato: str | None = None) -> Decimal:
    t = t.strip()
    if formato == "centesimi":
        n = N.d(t)
        return n / 100
    if formato == "virgola":
        t = t.replace(".", "").replace(",", ".")
    elif formato == "punto":
        t = t.replace(",", "")
    n = N.d(t)
    if n is None:
        raise ValueError("importo vuoto")
    return n


def leggi_file(t: str, formato: str | None = None) -> bytes:
    """File da base64 o scritto come testo XML."""
    if formato == "testo" or (formato is None and t.lstrip("\ufeff \r\n\t").startswith("<")):
        return t.encode()
    try:
        return base64.b64decode(re.sub(r"\s+", "", t), validate=True)
    except (binascii.Error, ValueError) as e:
        raise ValueError("il file non è in base64") from e


def leggi_valore(d: Dato, t: str, r: Regola, m: Mappatura) -> Any:
    t = r.valori.get(t, t)
    if d.tipo == "data":
        return leggi_data(t, r.formato or m.data)
    if d.tipo == "importo":
        return leggi_numero(t, r.formato or m.numero)
    if d.tipo == "intero":
        return int(re.sub(r"\D", "", t) or 0)
    if d.tipo == "file":
        return leggi_file(t, r.formato)
    return t


# --------------------------------------------------------------------------- esecuzione

MAX_PAGINE = 200
MAX_RIGHE = 10000


@dataclass
class Letto:
    righe: list[dict[str, Any]] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)


def sessione(m: Mappatura, struttura: dict[str, Any], utente: str, segreto: str) -> Sessione:
    s = m.sessione
    if p := problemi(Mappatura(sessione=s), struttura, True).get("sessione"):
        raise ErroreSoap(f"Accesso a sessione non completo: {'; '.join(p)}")
    return Sessione(W.operazione(struttura, s.operazione), {**s.fissi, s.utente: utente, s.password: segreto}, s.identificativo, s.posizione, s.nome, s.ns,
                    s.durata_minuti, s.scaduta)  # fmt: skip


def _controlla(f: FunzioneMappa) -> Callable[[Risposta], None] | None:
    if (e := f.esito) is None:
        return None

    def esito(r: Risposta) -> None:
        v = r.corpo.testo(e.percorso)
        if v is None or v.lower() not in {x.lower() for x in e.buoni}:
            testo = r.corpo.testo(e.messaggio) if e.messaggio else None
            raise ErroreSoap(f"Il gestionale segnala: {(testo or 'operazione non riuscita')[:500]} (esito {v if v is not None else 'assente'})")

    return esito


def estrai(funzione: str, f: FunzioneMappa, m: Mappatura, r: Risposta, uscita: Letto) -> int:
    """Righe della risposta secondo la mappatura; un valore illeggibile non ferma la riga: si segnala."""
    d = FUNZIONI[funzione]
    nodi = r.corpo.trova(f.elenco) if f.elenco else [r.corpo.radice]
    for n in nodi[: MAX_RIGHE - len(uscita.righe)]:
        riga: dict[str, Any] = {}
        for c in d.campi:
            if (reg := f.campi.get(c.nome)) is None:
                continue
            t = r.corpo.testo(reg.percorso, None if isinstance(n, str) else n) if not isinstance(n, str) else n
            if t is None:
                continue
            try:
                riga[c.nome] = leggi_valore(c, t, reg, m)
            except (ValueError, OverflowError) as e:
                avviso = f"{c.etichetta}: {str(e)[:120]}"
                if avviso not in uscita.avvisi and len(uscita.avvisi) < 30:
                    uscita.avvisi.append(avviso)
        if riga:
            uscita.righe.append(riga)
    return len(nodi)


async def esegui(funzione: str, m: Mappatura, struttura: dict[str, Any], cliente: ClienteSoap, valori: dict[str, Any], *,
                 una_pagina: bool = False, pausa: Callable[[], Awaitable[None]] | None = None) -> Letto:  # fmt: skip
    """Chiama l'operazione abbinata alla funzione, con tutte le pagine. I parametri che la mappatura non prevede si segnalano: il
    risultato può essere più ampio di quanto chiesto e chi chiama deve filtrarlo."""
    d, f = FUNZIONI[funzione], m.funzioni.get(funzione)
    if f is None:
        raise ErroreSoap(f"«{d.titolo}» non è ancora abbinata a un'operazione del gestionale")
    if p := problemi(Mappatura(funzioni={funzione: f}), struttura).get(funzione):
        raise ErroreSoap(f"«{d.titolo}» non è completa: {'; '.join(p[:3])}")
    op, uscita = W.operazione(struttura, f.operazione), Letto()
    noti = {x.nome: x for x in d.parametri}
    fissi: dict[str, Any] = dict(f.fissi)
    for k, v in valori.items():
        if v is None or v == "":
            continue
        if k not in noti:
            raise ErroreSoap(f"Parametro non previsto: {k}")
        if (reg := f.parametri.get(k)) is None:
            uscita.avvisi.append(f"Il gestionale non filtra per «{noti[k].etichetta}»")
            continue
        fissi[reg.percorso] = scrivi_valore(noti[k], v, reg, m)
    pagine, precedente = f.pagine, None
    for giro in range(MAX_PAGINE if pagine and not una_pagina and "pagina" not in valori else 1):
        if pagine:
            if "pagina" not in valori:
                fissi[f.parametri["pagina"].percorso] = str(pagine.prima + giro)
            if "per_pagina" in f.parametri and not valori.get("per_pagina"):
                fissi[f.parametri["per_pagina"].percorso] = str(pagine.righe)
        r = await cliente.chiama(op, fissi, _controlla(f))
        prima = len(uscita.righe)
        lette = estrai(funzione, f, m, r, uscita)
        nuove = uscita.righe[prima:]
        if not pagine or not lette or (nuove and nuove == precedente):  # la stessa pagina due volte: il servizio ignora il numero
            if nuove and nuove == precedente:
                del uscita.righe[prima:]
                uscita.avvisi.append("Il gestionale restituisce sempre la stessa pagina: controlla il parametro «Pagina»")
            break
        precedente = nuove
        if len(uscita.righe) >= MAX_RIGHE:
            uscita.avvisi.append(f"Lette solo le prime {MAX_RIGHE} righe: restringi il periodo")
            break
        if pagine.altre:
            if (r.corpo.testo(pagine.altre) or "").lower() not in ("true", "1", "s", "si", "sì", "y"):
                break
        elif pagine.totale and (t := r.corpo.testo(pagine.totale)) and t.isdigit():
            if (giro + 1 if pagine.totale_di == "pagine" else len(uscita.righe)) >= int(t):
                break
        elif lette < pagine.righe and "per_pagina" in f.parametri:
            break
        if pausa:
            await pausa()
    else:
        if pagine and not una_pagina and "pagina" not in valori:
            uscita.avvisi.append(f"Lette solo le prime {MAX_PAGINE} pagine")
    return uscita
