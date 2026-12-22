"""Modulo assistente: chat con l'LLM configurato per il lavoro quotidiano degli utenti (email,
riassunti, riformulazioni). Le conversazioni non si salvano: l'app invia a ogni richiesta i
messaggi precedenti. Non legge atti né norme: per quello c'è il chatbot RAG (progetto esterno).

Documenti della conversazione (progettazione/assistente_documenti.md): l'utente li carica in
una sessione temporanea del RAG dell'ente, che li converte, li indicizza e ne cerca i passaggi.
A ogni domanda sui documenti selezionati il RAG restituisce i passaggi pertinenti e l'LLM
risponde solo da quelli, citandoli: nessun documento entra intero nel prompt, quindi si
lavora anche su leggi lunghe. atti-pa fa da tramite: la chiave del RAG non arriva all'app.

Azioni (Riassumi, Confronta, Estrai): leggono i documenti per intero, a blocchi, con decine di
chiamate all'LLM; le esegue il worker (coda "assistente", tabella assistente_lavori) e l'app
ne segue l'avanzamento. Il risultato diventa un messaggio dell'assistente nella conversazione.

AURA, assistente specialistico (progettazione/aura_specialistica.md): messaggi e azioni accettano
`argomento` (ambiente, edilizia...; null = l'assistente di sempre) e `fonti` ({ufficiali, rag,
internet}). Con un argomento la risposta viene da un esperto della materia che parte dalle fonti
ufficiali vigenti dell'argomento (common/specialistica/contesto.py), con i passaggi del RAG (i
documenti selezionati) e del web se richiesti, cita gli estremi e restituisce `fonti_usate`.
Normativa regionale (11/12/2026): `regione` (codice; null = la regione dell'ente, Archivi →
Argomenti) aggiunge le fonti della regione a quelle nazionali e UE; senza argomento si ignora.

La sessione non ha tabelle: l'app riceve un token (id della sessione del RAG con una firma
che lo lega a ente e utente) e lo rimanda nell'intestazione X-Assistente-Sessione. La sessione
si perde ricaricando la pagina o con "Nuova conversazione", e nel RAG scade da sola.
"""

import hashlib
import hmac
import re

import httpx
from http import HTTPStatus
from typing import Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy.orm import undefer

from deps import autenticato, db, ente, ente_id, notifica, risorse, utente
from web import ErroreApi, corpo, file_caricato
from common import coda
from common.assistente_azioni import CONFRONTO, ESTRAZIONE, RIASSUNTO
from common.assistente_azioni import citazioni_dell_azione  # A1 citazioni verificate
from common.citazioni import (citazioni_della_risposta, citazioni_delle_etichette, con_fonti_ufficiali,  # A1
                              verifica_etichette)
from common import registro_ia  # S2 registro delle attività svolte con l'IA
from common.llm import PROVIDER_ESTERNI, LlmError, neutralizza_delimitatori, testo_prompt
from common.models import AssistenteLavoro, Modulo, StatoVerifica
from common.documenti import DocumentiError
from common.rag import FORMATI_CONVERSIONE, RagClient, RagError
from common.rag_archivi import sorgente as rag_archivi  # RAG degli archivi come server MCP
from common.specialistica import contesto as spec_contesto
from common.specialistica import regioni as spec_regioni
from common.specialistica import sottoargomenti as SA
from common.specialistica.recupero import argomento as argomento_attivo

# AURA: le presentazioni (pptx, odp) il RAG non le converte: le trasforma in PDF il converter
# prima di mandarle al RAG (formati comuni in common/formati.py)
FORMATI_VIA_PDF = ("pptx", "odp")
FORMATI_DOCUMENTI = (*FORMATI_CONVERSIONE, *FORMATI_VIA_PDF)

from auth.gruppi import con_voce  # «Mostra» = sola consultazione
import istruzioni_ostili  # AURA A7: avviso sulle istruzioni per l'IA nei documenti (mikeoss/strumenti)
import ricerca_assistente as ra  # A2: ricerca nell'archivio dei documenti (ambito_ricerca)

bp = Blueprint("assistente", __name__, url_prefix="/api/v1/assistente")

# AURA: scheda Atti → Assistente. Con «Mostra» (sola consultazione, scelta prudente) si vede
# la scheda ma non si apre la sessione, non si scrive, non si caricano documenti e non si
# avviano azioni: ogni richiesta che non sia una lettura chiede «Usa»
utente_assistente = con_voce(autenticato(modulo=Modulo.ASSISTENTE), "atti.assistente")

MAX_MESSAGGI = 100
ID_RAG = re.compile(r"^[0-9a-f]{32}$")
INTESTAZIONE_SESSIONE = "X-Assistente-Sessione"
# Una domanda breve ("e la scadenza?") da sola cerca male: si cerca insieme alla precedente
DOMANDA_BREVE = 80
# Stati del documento nel RAG -> stati dell'API
STATI = {"queued": "in_coda", "converting": "conversione", "indexing": "indicizzazione",
         "ready": "pronto", "failed": "errore"}  # fmt: skip


class Messaggio(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1)


class FontiIn(BaseModel):
    """AURA, assistente specialistico: fonti da usare con un argomento (le ufficiali sempre)."""

    ufficiali: bool = True
    rag: bool = False
    internet: bool = False


class ConversazioneIn(BaseModel):
    messaggi: list[Messaggio] = Field(min_length=1)
    # Documenti della sessione su cui rispondere; vuoto = conversazione libera
    documenti: list[str] = Field(default_factory=list, max_length=20)
    # AURA: argomento dell'assistente specialistico (null = comportamento di sempre) e fonti
    argomento: str | None = Field(None, max_length=40)
    fonti: FontiIn = Field(default_factory=FontiIn)
    # AURA: regione in cui si opera (null = regione dell'ente); ignorata senza argomento
    regione: str | None = Field(None, max_length=40)
    # AURA: sottoargomento dell'argomento (null = tutto l'argomento); ignorato senza argomento
    sottoargomento: str | None = Field(None, max_length=40)

    # A2: cerca anche nell'archivio dei documenti: {"contratto_id": …}, "miei_atti" o "tutti"
    ambito_ricerca: ra.AmbitoRicerca = None


async def _regione(sessione, richiesta: str | None) -> str:
    """La regione della conversazione: quella indicata (se esiste) o quella dell'ente."""
    if not richiesta:
        return await spec_regioni.regione_ente(sessione, ente_id())
    if richiesta not in await spec_regioni.codici(sessione, ente_id()):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Regione sconosciuta: {richiesta}")
    return richiesta


def _llm():
    llm = risorse().llm
    if llm is None:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Modello linguistico non configurato")
    return llm


def _max_caratteri() -> int:
    return risorse().settings.assistente_max_caratteri


def _rag() -> RagClient | None:
    try:
        return RagClient.dell_ente(risorse().rag_http, ente().rag_json, risorse().settings.chiave_cifratura)
    except RagError:
        return None  # chiave non decifrabile: i documenti non si offrono


def _rag_obbligatorio() -> RagClient:
    try:
        client = RagClient.dell_ente(risorse().rag_http, ente().rag_json, risorse().settings.chiave_cifratura)
    except RagError as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e
    if client is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Documenti non disponibili: il collegamento al RAG non è configurato")
    return client


def _errore_rag(e: RagError) -> ErroreApi:
    if e.stato_http == 404:
        return ErroreApi(HTTPStatus.NOT_FOUND, "La sessione dei documenti è scaduta: caricali di nuovo")
    if e.stato_http in (409, 413, 415):
        return ErroreApi(e.stato_http, str(e))
    return ErroreApi(HTTPStatus.BAD_GATEWAY, str(e))


# --- Token della sessione --------------------------------------------------------------


def _firma(session_id: str) -> str:
    chiave = ("assistente-sessione:" + risorse().settings.jwt_secret).encode()
    dati = f"{session_id}:{ente_id()}:{utente().id}".encode()
    return hmac.new(chiave, dati, hashlib.sha256).hexdigest()[:32]


def _token(session_id: str) -> str:
    return f"{session_id}.{_firma(session_id)}"


def _sessione() -> str:
    """Id della sessione del RAG dal token dell'intestazione; 404 se manca o non è di questo
    utente (un token copiato da un altro utente o ente non vale)."""
    token = request.headers.get(INTESTAZIONE_SESSIONE, "")
    session_id, _, firma = token.partition(".")
    if not ID_RAG.match(session_id) or not hmac.compare_digest(firma, _firma(session_id)):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Sessione dei documenti non trovata")
    return session_id


def _owner() -> str:
    """Impronta di ente e utente per il RAG, che la conserva senza interpretarla."""
    return hashlib.sha256(f"{ente_id()}:{utente().id}".encode()).hexdigest()[:32]


def _documento(d: dict) -> dict:
    vista = {"id": d["doc_id"], "nome": d["file_name"], "stato": STATI.get(d.get("status"), "in_coda")}
    if d.get("tokens") is not None:
        vista["token"] = d["tokens"]
    if d.get("sections") is not None:
        vista["parti"] = d["sections"]
    if d.get("error"):
        vista["errore"] = d["error"]
    return vista


def _limiti(limits: dict) -> dict:
    return {"max_documenti": limits.get("max_documents"), "max_token": limits.get("max_tokens")}


# --- Rotte -------------------------------------------------------------------------------


@bp.get("")
@bp.get("/informazioni", endpoint="informazioni_alias")
@utente_assistente
async def informazioni():
    """Se il modello è esterno (l'app apre la chat con un avviso sui dati personali) e i formati
    dei documenti che si possono caricare (nessuno senza collegamento al RAG). AURA: gli
    argomenti dell'assistente specialistico (senza conteggi) e se la ricerca web è disponibile."""
    from routers.specialistica import elenco_argomenti, ricerca_web_disponibile

    return {
        "llm_esterno": _llm().provider in PROVIDER_ESTERNI,
        "formati_documenti": list(FORMATI_DOCUMENTI) if _rag() else [],
        # RAG degli archivi (server MCP attivo in Archivi → Server MCP): «Integra con il RAG» anche senza documenti
        "rag_archivi": await rag_archivi.disponibile(db()),
        "max_mb_documento": risorse().settings.upload_max_mb,
        "max_caratteri": _max_caratteri(),
        "argomenti": await elenco_argomenti(db(), ente_id(), con_conteggi=False),
        "ricerca_web_disponibile": await ricerca_web_disponibile(db(), ente_id()),
        "regioni": await spec_regioni.elenco(db(), ente_id(), con_fonti=False),
        "regione_ente": await spec_regioni.regione_ente(db(), ente_id()),
    }


@bp.post("/sessione")
@utente_assistente
async def crea_sessione():
    """Nuova sessione dei documenti nel RAG: il token da rimandare e i limiti."""
    try:
        r = await _rag_obbligatorio().crea_sessione(_owner())
    except RagError as e:
        raise _errore_rag(e) from e
    return {"sessione": _token(r["session_id"]), "scadenza": r.get("expires_at"),
            "limiti": _limiti(r.get("limits") or {})}, HTTPStatus.CREATED  # fmt: skip


@bp.get("/sessione")
@utente_assistente
async def stato_sessione():
    """Documenti con il loro stato, token usati e limiti. Rinnova la scadenza nel RAG."""
    session_id = _sessione()
    try:
        r = await _rag_obbligatorio().sessione(session_id)
    except RagError as e:
        raise _errore_rag(e) from e
    return {
        "documenti": [_documento(d) for d in r.get("documents", [])],
        "token": r.get("tokens", 0),
        "scadenza": r.get("expires_at"),
        "limiti": _limiti(r.get("limits") or {}),
    }


@bp.delete("/sessione")
@utente_assistente
async def chiudi_sessione():
    """Chiude la sessione: il RAG cancella subito documenti e passaggi."""
    session_id = _sessione()
    try:
        await _rag_obbligatorio().chiudi_sessione(session_id)
    except RagError as e:
        if e.stato_http != 404:  # già scaduta: niente da cancellare
            raise _errore_rag(e) from e
    return "", HTTPStatus.NO_CONTENT


@bp.post("/sessione/documenti")
@utente_assistente
async def carica_documento():
    """Carica un documento nella sessione: il RAG lo converte e lo indicizza (si segue lo stato)."""
    session_id = _sessione()
    client = _rag_obbligatorio()
    file = file_caricato()
    nome = file.filename or "documento"
    estensione = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if estensione not in FORMATI_DOCUMENTI:
        raise ErroreApi(
            HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
            f"Formato non ammesso: si possono caricare {', '.join(FORMATI_DOCUMENTI)}",
        )
    contenuto = file.read()
    avviso = await istruzioni_ostili.documento(nome, contenuto, estensione)  # AURA A7: {} o {"avviso": ...}
    if estensione in FORMATI_VIA_PDF:
        try:
            contenuto = await risorse().documenti.converti(contenuto, nome, "pdf")
        except DocumentiError as e:
            raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
        nome = f"{nome.rsplit('.', 1)[0]}.pdf"
    try:
        r = await client.carica_documento(session_id, contenuto, nome)
    except RagError as e:
        raise _errore_rag(e) from e
    return _documento(r) | avviso, HTTPStatus.ACCEPTED


@bp.get("/sessione/documenti/<doc_id>")
@utente_assistente
async def stato_documento(doc_id: str):
    session_id = _sessione()
    if not ID_RAG.match(doc_id):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non trovato")
    try:
        return _documento(await _rag_obbligatorio().documento(session_id, doc_id))
    except RagError as e:
        if e.stato_http == 404:
            raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non trovato o sessione scaduta") from e
        raise _errore_rag(e) from e


@bp.delete("/sessione/documenti/<doc_id>")
@utente_assistente
async def togli_documento(doc_id: str):
    session_id = _sessione()
    if not ID_RAG.match(doc_id):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non trovato")
    try:
        await _rag_obbligatorio().togli_documento(session_id, doc_id)
    except RagError as e:
        if e.stato_http != 404:
            raise _errore_rag(e) from e
    return "", HTTPStatus.NO_CONTENT


def _domanda_di_ricerca(messaggi: list[Messaggio]) -> str:
    """L'ultima domanda; se è breve, insieme alla precedente dell'utente, che ne dà il contesto."""
    domande = [m.content for m in messaggi if m.role == "user"]
    if len(domande) > 1 and len(domande[-1]) < DOMANDA_BREVE:
        return f"{domande[-2]}\n{domande[-1]}"[-2000:]
    return domande[-1][:2000]


def _passaggi(passaggi: list[dict], budget: int) -> tuple[str, list[dict]]:
    """Blocchi dei passaggi per il prompt, nell'ordine di pertinenza, fino al budget di
    caratteri; e le fonti usate, per l'app."""
    blocchi, fonti, usati = [], [], 0
    for p in passaggi:
        parte = int(p["parent_index"]) + 1
        titoli = " › ".join(str(v) for v in (p.get("headings") or {}).values() if v)
        etichetta = f"{p['file_name']}, parte {parte}"
        testo = p["content"].strip()
        resto = budget - usati
        if resto < 500:
            break
        if len(testo) > resto:
            testo = testo[:resto] + " […]"
        # il testo del documento (e il nome scelto da chi lo carica) non può chiudere il blocco
        intestazione = neutralizza_delimitatori(f"{etichetta}{' — ' + titoli if titoli else ''}")
        blocchi.append(f"<<< {intestazione} >>>\n{neutralizza_delimitatori(testo)}\n<<< fine >>>")
        fonte = {"documento": p["file_name"], "parte": parte, "id": p["doc_id"]}
        if p.get("origine") == rag_archivi.ORIGINE:  # archivio dell'ente nel RAG (server MCP)
            fonte.update(origine=rag_archivi.ORIGINE, archivio=p.get("archivio"))
        fonti.append(fonte)
        usati += len(testo)
    return "\n\n".join(blocchi), fonti


@bp.post("/messaggi")
@utente_assistente
async def messaggio():
    """Risposta del modello alla conversazione, che termina con il messaggio dell'utente. Con
    `documenti` la risposta si basa sui passaggi di quei documenti trovati dal RAG, con le fonti."""
    dati = corpo(ConversazioneIn)
    if dati.messaggi[-1].role != "user":
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "L'ultimo messaggio deve essere dell'utente")
    if len(dati.messaggi) > MAX_MESSAGGI or sum(len(m.content) for m in dati.messaggi) > _max_caratteri():
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Conversazione troppo lunga: iniziane una nuova")
    messaggi = [m.model_dump() for m in dati.messaggi]
    if dati.argomento:
        return await _messaggio_specialistico(dati, messaggi)
    fonti: list[dict] = []
    blocchi = ""  # A2
    settings = risorse().settings
    if dati.documenti:
        if not all(ID_RAG.match(d) for d in dati.documenti):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Documenti non validi")
        session_id = _sessione()
        try:
            r = await _rag_obbligatorio().cerca(
                session_id, _domanda_di_ricerca(dati.messaggi), dati.documenti, settings.assistente_passaggi
            )
        except RagError as e:
            raise _errore_rag(e) from e
    # RAG degli archivi (server MCP, «Integra con il RAG»): passaggi dopo quelli dei documenti della sessione
    archivi_rag, avvisi_rag = await _passaggi_archivi(dati) if dati.fonti.rag else ([], [])
    passaggi_sessione = r.get("passages", []) if dati.documenti else []
    if dati.documenti or archivi_rag:
        blocchi, fonti = _passaggi(passaggi_sessione + archivi_rag, settings.assistente_caratteri_passaggi)
        messaggi[-1]["content"] = testo_prompt(
            "assistente_documenti",
            passaggi=blocchi or "(nessun passaggio pertinente trovato nei documenti selezionati)",
            domanda=dati.messaggi[-1].content,
        )
    # --- A2: estratti dell'archivio dei documenti (ricerca_assistente.py) ---
    archivio = await ra.aggiungi_archivio(dati.ambito_ricerca, _domanda_di_ricerca(dati.messaggi),
                                          dati.messaggi[-1].content, messaggi, blocchi, fonti)  # fmt: skip
    # --- A2 (fine) ---
    try:
        with ra.livello(archivio, messaggi):  # A2
            testo = (await _llm().conversa(messaggi)).strip()
    except LlmError as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
    if not testo:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, "Il modello non ha restituito alcuna risposta")
    if not dati.documenti and archivio is None and not archivi_rag:
        return {"testo": testo, "avvisi": avvisi_rag} if avvisi_rag else {"testo": testo}
    passaggi_rag = passaggi_sessione + archivi_rag
    # --- AURA A7 (mikeoss/strumenti): istruzioni per l'IA nei passaggi (e negli estratti A2) → avviso e registro
    if avvisi_ostili := await istruzioni_ostili.passaggi(passaggi_rag + ra.passaggi_per_controlli(archivio)):
        testo = istruzioni_ostili.con_avvisi(testo, avvisi_ostili)
    # --- fine A7
    # A1 (progettazione/mikeoss_citazioni.md): citazioni con la frase verificate sui passaggi e,
    # se non bastano, sulle parti del documento lette dal RAG (una volta per documento);
    # A2: anche sul testo delle pagine dell'archivio da cui vengono gli estratti
    citazioni = await citazioni_della_risposta(
        testo, passaggi_sessione, _rag_obbligatorio() if dati.documenti else None, session_id if dati.documenti else None,
        altre_fonti={**ra.altre_fonti(archivio), **rag_archivi.fonti_citabili(archivi_rag)},
    )  # fmt: skip
    await registro_ia.segnala(**registro_ia.riepilogo_citazioni(citazioni), **ra.segnalazioni(archivio))  # S2: conteggi
    risposta = {"testo": testo, "fonti": fonti, "citazioni": citazioni}
    if avvisi_rag:
        risposta["avvisi"] = avvisi_rag
    return await ra.completa(risposta, archivio, fonti)  # A2


async def _passaggi_archivi(dati: ConversazioneIn) -> tuple[list[dict], list[str]]:
    """Passaggi degli archivi dell'ente dai server MCP del RAG (forma dei passaggi della sessione) e gli
    avvisi dei server che non hanno risposto; nessun server configurato: nessun passaggio e nessun avviso."""
    sessione = db()
    esito = await rag_archivi.cerca(sessione, ente_id=ente_id(), domanda=_domanda_di_ricerca(dati.messaggi),
                                    quanti=risorse().settings.rag_mcp_passaggi, settings=risorse().settings,
                                    utente=utente().username)  # fmt: skip
    await sessione.commit()  # registro delle uscite
    return [rag_archivi.forma_sessione(p) for p in esito.passaggi], esito.avvisi


async def _passaggi_documenti(dati: ConversazioneIn) -> list[dict]:
    """Passaggi dei documenti selezionati trovati dal RAG (come nella domanda sui documenti)."""
    if not all(ID_RAG.match(d) for d in dati.documenti):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Documenti non validi")
    session_id = _sessione()
    try:
        r = await _rag_obbligatorio().cerca(session_id, _domanda_di_ricerca(dati.messaggi), dati.documenti,
                                            risorse().settings.assistente_passaggi)  # fmt: skip
    except RagError as e:
        raise _errore_rag(e) from e
    return r.get("passages", [])


def _verifica_sottoargomento(a, codice: str | None) -> None:
    if codice and SA.trova(a, codice) is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Sottoargomento non trovato")


async def _messaggio_specialistico(dati: ConversazioneIn, messaggi: list[dict]):
    """Risposta dell'esperto dell'argomento: fonti ufficiali (sempre), RAG e web se richiesti."""
    settings = risorse().settings
    sessione = db()
    a = await argomento_attivo(sessione, ente_id(), dati.argomento)
    if a is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Argomento non trovato")
    _verifica_sottoargomento(a, dati.sottoargomento)
    regione = await _regione(sessione, dati.regione)
    domanda = _domanda_di_ricerca(dati.messaggi)
    # i documenti selezionati nella sessione sono il RAG della conversazione
    passaggi_rag = await _passaggi_documenti(dati) if dati.documenti else []
    fonti = spec_contesto.Fonti(ufficiali=True, rag=dati.fonti.rag or bool(dati.documenti), internet=dati.fonti.internet)
    async with httpx.AsyncClient(timeout=settings.specialistica_ricerca_web_timeout) as http:
        c = await spec_contesto.costruisci(
            sessione, ente_id=ente_id(), argomento=a.codice, domanda=domanda, fonti=fonti,
            budget=settings.assistente_caratteri_passaggi, settings=settings, embedding=risorse().embedding,
            passaggi_rag=passaggi_rag, http=http, utente=utente().username, regione=regione,
            sottoargomento=dati.sottoargomento)  # fmt: skip
    await sessione.commit()  # registro delle uscite della ricerca web
    sistema = testo_prompt("specialistica_sistema", argomento=c.nota_argomento(), descrizione=a.descrizione or a.nome,
                           regione=c.nota_regione())  # fmt: skip
    messaggi[-1]["content"] = testo_prompt(
        "specialistica_domanda", domanda=dati.messaggi[-1].content,
        fonti=c.testo or "(nessun passaggio pertinente trovato nelle fonti dell'argomento)")  # fmt: skip
    try:
        testo = (await _llm().conversa(messaggi, sistema=sistema)).strip()
    except LlmError as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
    if not testo:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, "Il modello non ha restituito alcuna risposta")
    # --- A1 (MikeOSS): etichette citate che non erano tra i passaggi ricevuti; frasi dei documenti della sessione
    etichette = verifica_etichette(testo, c.blocchi)
    testo_del_modello = testo  # prima degli avvisi A7: i pulsanti si cercano nel testo del modello
    # --- AURA A7 (MikeOSS): istruzioni per l'IA nei passaggi (soprattutto pagine web) → avviso e registro
    if avvisi_ostili := await istruzioni_ostili.blocchi(c.blocchi):
        testo = istruzioni_ostili.con_avvisi(testo, avvisi_ostili)
    avvisi = list(c.avvisi)
    if fonti.ufficiali and not con_fonti_ufficiali(c.blocchi):
        avvisi.append("Per questa domanda non è stato trovato nessun passaggio delle fonti ufficiali: le norme "
                      "eventualmente citate nella risposta non sono verificate sulle fonti.")
    if inesistenti := [e["etichetta"] for e in etichette if e["esito"] == "inesistente"]:
        avvisi.append("La risposta cita " + ", ".join(f"[{e}]" for e in inesistenti) + ", che non "
                      + ("è" if len(inesistenti) == 1 else "sono") + " tra le fonti ricevute: verificare.")
    citazioni = await citazioni_della_risposta(testo_del_modello, passaggi_rag) if passaggi_rag else []
    citazioni = citazioni_delle_etichette(testo_del_modello, c.blocchi, citazioni)  # pulsanti anche per [N1]…
    await registro_ia.segnala(**registro_ia.riepilogo_citazioni(citazioni), etichette_inesistenti=len(inesistenti))  # S2
    risposta = {"testo": testo, "argomento": a.codice, "sottoargomento": dati.sottoargomento or None, "regione": regione,
                "fonti_usate": c.fonti_usate,
                "avvisi": avvisi, "etichette": etichette, "citazioni": citazioni}  # fmt: skip
    if dati.documenti:  # come la domanda sui documenti, per l'app che le mostra già
        risposta["fonti"] = [{"documento": p["file_name"], "parte": int(p["parent_index"]) + 1, "id": p["doc_id"]}
                             for p in passaggi_rag]  # fmt: skip
    return risposta


# --- Azioni sui documenti -------------------------------------------------------------------

TIPI_AZIONE = {"riassunto": RIASSUNTO, "confronto": CONFRONTO, "estrazione": ESTRAZIONE}
STATI_AZIONE = {StatoVerifica.IN_CODA: "in_coda", StatoVerifica.IN_CORSO: "in_corso",
                StatoVerifica.COMPLETATA: "completata", StatoVerifica.ERRORE: "errore"}  # fmt: skip


class AzioneIn(BaseModel):
    tipo: Literal["riassunto", "confronto", "estrazione"]
    documenti: list[str] = Field(min_length=1, max_length=20)
    # riassunto e confronto: indicazioni facoltative; estrazione: cosa estrarre
    istruzioni: str = Field(default="", max_length=2000)
    # AURA: argomento dell'assistente specialistico e fonti (null = come sempre)
    argomento: str | None = Field(None, max_length=40)
    fonti: FontiIn = Field(default_factory=FontiIn)
    regione: str | None = Field(None, max_length=40)
    sottoargomento: str | None = Field(None, max_length=40)


def _azione(lavoro: AssistenteLavoro, con_testo: bool = False) -> dict:
    vista = {
        "id": lavoro.id,
        "tipo": next(k for k, v in TIPI_AZIONE.items() if v == lavoro.tipo),
        "stato": STATI_AZIONE.get(lavoro.stato, "in_coda"),
        "avanzamento": lavoro.avanzamento or {"fatti": 0, "totale": 0},
    }
    if lavoro.stato == StatoVerifica.ERRORE:
        vista["errore"] = lavoro.errore or "Azione non riuscita"
    if con_testo and lavoro.stato == StatoVerifica.COMPLETATA:
        vista["testo"] = lavoro.risultato or ""
    richiesta = lavoro.richiesta or {}
    if richiesta.get("argomento"):  # AURA: assistente specialistico
        vista["argomento"] = richiesta["argomento"]
        vista["regione"] = richiesta.get("regione")
        vista["sottoargomento"] = richiesta.get("sottoargomento")
        vista["fonti_usate"] = richiesta.get("fonti_usate") or []
    return vista


async def _lavoro_utente(lavoro_id: str) -> AssistenteLavoro:
    lavoro = await db().get(AssistenteLavoro, lavoro_id, options=[undefer(AssistenteLavoro.risultato)])
    if lavoro is None or lavoro.ente_id != ente_id() or lavoro.utente_id != utente().id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Azione non trovata")
    return lavoro


@bp.post("/azioni")
@utente_assistente
async def avvia_azione():
    """Avvia Riassumi, Confronta o Estrai sui documenti indicati (pronti nella sessione)."""
    dati = corpo(AzioneIn)
    session_id = _sessione()
    if not all(ID_RAG.match(d) for d in dati.documenti) or len(set(dati.documenti)) != len(dati.documenti):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Documenti non validi")
    if dati.tipo == "confronto" and len(dati.documenti) < 2:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Per confrontare servono almeno due documenti")
    if dati.tipo == "estrazione" and not dati.istruzioni.strip():
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indica cosa estrarre")
    try:
        stato = await _rag_obbligatorio().sessione(session_id)
    except RagError as e:
        raise _errore_rag(e) from e
    documenti = {d["doc_id"]: d for d in stato.get("documents", [])}
    for d in dati.documenti:
        if d not in documenti:
            raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non trovato nella sessione")
        if documenti[d].get("status") != "ready":
            raise ErroreApi(HTTPStatus.CONFLICT, f"Il documento {documenti[d]['file_name']} non è ancora pronto")
    richiesta = {"sessione": session_id, "istruzioni": dati.istruzioni.strip(),
                 "documenti": [{"id": d, "nome": documenti[d]["file_name"]} for d in dati.documenti]}
    if dati.argomento:  # AURA: le fonti ufficiali dell'argomento fanno da base all'azione (worker)
        if (a := await argomento_attivo(db(), ente_id(), dati.argomento)) is None:
            raise ErroreApi(HTTPStatus.NOT_FOUND, "Argomento non trovato")
        _verifica_sottoargomento(a, dati.sottoargomento)
        richiesta |= {"argomento": dati.argomento, "sottoargomento": dati.sottoargomento or None, "fonti": dati.fonti.model_dump(),
                      "regione": await _regione(db(), dati.regione)}  # fmt: skip
    lavoro = AssistenteLavoro(
        ente_id=ente_id(), utente_id=utente().id, tipo=TIPI_AZIONE[dati.tipo], richiesta=richiesta,
    )  # fmt: skip
    sessione = db()
    sessione.add(lavoro)
    await sessione.commit()
    await sessione.refresh(lavoro)
    await notifica(coda.ASSISTENTE, {"lavoro_id": lavoro.id})
    return _azione(lavoro), HTTPStatus.ACCEPTED


@bp.get("/azioni/<lavoro_id>")
@utente_assistente
async def stato_azione(lavoro_id: str):
    """Stato e avanzamento ({fatti, totale} chiamate all'LLM); a lavoro concluso il testo."""
    lavoro = await _lavoro_utente(lavoro_id)
    vista = _azione(lavoro, con_testo=True)
    if "testo" in vista:  # A1: citazioni del risultato verificate sulle parti dei documenti
        vista["citazioni"] = await citazioni_dell_azione(
            vista["testo"], lavoro.richiesta.get("documenti") or [], _rag(), lavoro.richiesta.get("sessione"))
    return vista


@bp.delete("/azioni/<lavoro_id>")
@utente_assistente
async def annulla_azione(lavoro_id: str):
    """Annulla l'azione: il worker si ferma al passo successivo."""
    lavoro = await _lavoro_utente(lavoro_id)
    await db().delete(lavoro)
    await db().commit()
    return "", HTTPStatus.NO_CONTENT
