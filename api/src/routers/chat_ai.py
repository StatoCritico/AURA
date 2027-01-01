"""Chat AI (25/12/2026, progettazione/aura_chat_ai.md): il riquadro con il walkie-talkie, su ogni pagina di AURA.

- `GET /api/v1/chat-ai?pagina=`: se si può usare (modello interno configurato) e perché no;
- `POST /api/v1/chat-ai/messaggi` {messaggi, pagina, sottopagina?}: la risposta alla conversazione. Il modello sceglie gli strumenti
  di sola lettura (strumenti_chat.py), AURA li esegue con i permessi dell'utente e gli restituisce i risultati, per
  al più MAX_PASSI passi e SECONDI_MASSIMI secondi; poi deve rispondere con ciò che ha;
- `POST /api/v1/chat-ai/computo` {proposta, firma}: l'utente ha confermato la modifica di un computo proposta in `modifica` (strumenti_chat_computo.py).

Chi vuole FARE qualcosa riceve anche `procedure` [{codice, titolo, descrizione, valori}]: le procedure guidate proposte (macro_assistente.py),
con un pulsante per avviarle. Il modello non le esegue mai; i `valori` riconosciuti nella domanda li conferma l'utente.

La risposta porta `dati` (tabelle e strumenti usati, con quante righe) perché l'utente possa controllare. Permesso
(decisione dell'utente del 25/12/2026): «Usa» su Atti → Assistente oppure sulla voce del menu aperta (`pagina`); con
il solo «Mostra» su Atti → Assistente il riquadro si vede ma non si scrive. I dati letti seguono comunque i permessi
delle singole schede: `pagina` apre la chat, non i dati. Solo con il modello interno: i dati non escono dall'ente. Le
conversazioni non si salvano. Prima di aspettare il modello si chiudono le transazioni: una lettura rimasta aperta
bloccherebbe le migrazioni.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from http import HTTPStatus
from typing import Any, Literal

from flask import Blueprint, g, request
from pydantic import BaseModel, Field

import istruzioni_ostili
import macro_assistente as MA
import strumenti_chat as SC
import strumenti_chat_bim as SB
import strumenti_chat_computo as SCO
from auth.gruppi import verifica_voce
from common import gruppi as G
from common import registro_ia
from common.chat_dati import CATALOGO, descrivi_catalogo
from common.contabilita import computo_chat as CC
from common.llm import PROVIDER_ESTERNI, LlmError, neutralizza_delimitatori, testo_prompt
from common.macro.procedure import nome_pagina
from common.mcp_server import protocollo as P
from common.models import Modulo
from deps import autenticato, db, impostazioni, risorse
from routers.mcp import _permesso
from web import ErroreApi, corpo

log = logging.getLogger("atti_api.chat_ai")
bp = Blueprint("chat_ai", __name__, url_prefix="/api/v1/chat-ai")
accesso = autenticato(modulo=Modulo.ASSISTENTE)
VOCE = "atti.assistente"

MAX_PASSI = 8  # richieste al modello con gli strumenti, prima della risposta finale
SECONDI_MASSIMI = 100  # poi si risponde con i dati già letti: nginx chiude la richiesta a 180 secondi
MAX_STORIA = 12  # messaggi precedenti mandati al modello
MAX_CARATTERI_STORIA = 24_000
MAX_RISULTATO = 16_000  # caratteri di un risultato dato al modello
GIORNI = ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica")
SENZA_MODELLO = "Il modello linguistico non è configurato"
SOLO_INTERNO = "La Chat AI legge i dati di AURA e funziona solo con un modello linguistico interno all'ente"
# solo a chi vede i modelli: le istruzioni lunghe pesano su un modello interno piccolo
ISTRUZIONI_BIM = """
- Per i modelli BIM (elementi, locali, porte, impianti di un edificio 3D) usa gli strumenti bim_ e non interroga_dati. Scrivi sempre modello, versione e \
data di modelli_letti, e la sede. Se lo strumento chiede la sede e l'utente non l'ha detta, chiedila."""


class Messaggio(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=40_000)


class DomandaIn(BaseModel):
    messaggi: list[Messaggio] = Field(min_length=1, max_length=200)
    pagina: str | None = Field(None, max_length=60)  # chiave della voce del menu aperta
    sottopagina: str | None = Field(None, max_length=200)  # chiave completa, con le sottoschede: energia.arera#Indagini


class ModificaIn(BaseModel):
    proposta: dict[str, Any]
    firma: str = Field(min_length=64, max_length=64)


async def _controlla(pagina: str | None, livello: str) -> None:
    """403 se l'utente non ha [livello] su Atti → Assistente né «Usa» sulla voce del menu aperta."""
    if pagina in G.PRINCIPALI and G.basta(await G.permesso_utente(db(), g.utente, pagina), G.USA):
        return
    await verifica_voce(VOCE, livello)


def _motivo() -> str | None:
    """Perché la Chat AI non si può usare; None se si può."""
    llm = risorse().llm
    if llm is None:
        return SENZA_MODELLO
    interno = getattr(llm, "interno", llm)  # ClientInstradato: modello interno ed esterno insieme
    return SOLO_INTERNO if interno is None or interno.provider in PROVIDER_ESTERNI else None


@bp.get("")
@accesso
async def informazioni():
    await _controlla(request.args.get("pagina"), G.MOSTRA)
    motivo = _motivo()
    return {"attiva": motivo is None, "motivo": motivo}


def _storia(messaggi: list[Messaggio]) -> list[dict[str, Any]]:
    """Gli ultimi messaggi, dal primo dell'utente: una chat aperta tutto il giorno non diventa troppo lunga."""
    scelti: list[Messaggio] = []
    caratteri = 0
    for m in reversed(messaggi[-MAX_STORIA:]):
        caratteri += len(m.content)
        if scelti and caratteri > MAX_CARATTERI_STORIA:
            break
        scelti.insert(0, m)
    while scelti[0].role != "user":
        scelti.pop(0)
    uscita: list[dict[str, Any]] = []
    for m in scelti:  # ruoli alternati: due domande di fila (la prima senza risposta) diventano una
        if uscita and uscita[-1]["role"] == m.role:
            uscita[-1]["content"] += "\n\n" + m.content
        else:
            uscita.append(m.model_dump())
    return uscita


def _descrittore(s: P.Strumento) -> dict[str, Any]:
    return {"type": "function", "function": {"name": s.nome, "description": s.descrizione, "parameters": s.schema}}


def _elenco(valore: Any, schema: dict[str, Any] | None) -> Any:
    """Alcuni modelli scrivono un elenco o un oggetto come testo JSON («"[{…}]"»)."""
    if isinstance(valore, str) and valore.lstrip().startswith({"array": "[", "object": "{"}.get((schema or {}).get("type"), "\0")):
        return json.loads(valore)
    return valore


async def _esegui(s: P.Strumento | None, chiamata: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], bool]:
    """(argomenti, risultato, riuscito) di una chiamata del modello. Un errore torna al modello, che può correggersi."""
    funzione = chiamata.get("function") or {}
    argomenti: Any = funzione.get("arguments") or {}
    try:
        if isinstance(argomenti, str):
            argomenti = json.loads(argomenti)
        if s is None:
            raise P.ErroreStrumento(f"Strumento sconosciuto: {funzione.get('name')}")
        if isinstance(argomenti, dict):
            argomenti = {k: _elenco(v, s.schema["properties"].get(k)) for k, v in argomenti.items() if v not in (None, "", [])}
        if problema := P.valida_argomenti(argomenti, s.schema):
            raise P.ErroreStrumento(problema)
        return argomenti, await s.esegui(argomenti), True
    except ValueError as e:
        if not isinstance(e, json.JSONDecodeError):
            log.exception("Strumento %s della Chat AI non riuscito", funzione.get("name"))
        errore = "Argomenti non validi: serve un oggetto JSON"
    except P.ErroreStrumento as e:
        errore = str(e)
    except ErroreApi as e:
        errore = str(e.detail)
    except Exception:  # noqa: BLE001 - un errore imprevisto non deve far perdere la conversazione
        log.exception("Strumento %s della Chat AI non riuscito", funzione.get("name"))
        await _ripristina()
        errore = "Errore interno: dato non letto"
    return argomenti if isinstance(argomenti, dict) else {}, {"errore": errore}, False


async def _ripristina() -> None:
    """Dopo un errore imprevisto: transazioni annullate, utente ed ente ricaricati (il rollback li fa scadere)."""
    await db().rollback()
    for oggetto in (g.utente, g.ente):
        await db().refresh(oggetto)


def _usato(s: P.Strumento, argomenti: dict[str, Any], r: dict[str, Any], app: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Che cosa si è letto, per l'utente. La struttura di una tabella e le procedure guidate non sono dati. [app]: modelli BIM letti ed elementi da aprire."""
    if app is not None:
        return {"titolo": s.titolo, "voci": list(s.voci), **app}
    if s.nome in ("struttura_dati", "computo_proponi") or s in MA.STRUMENTI:
        return None
    if s.nome == "interroga_dati":
        v = CATALOGO[r["tabella"]]
        filtri = [f"{f.get('campo')} {f.get('operatore')} {f.get('valore') or ''}".strip().replace("_", " ") for f in argomenti.get("filtri") or []]
        if argomenti.get("testo"):
            filtri.append(f"testo «{argomenti['testo']}»")
        return {"titolo": v.titolo, "voci": list(v.voci), "righe": r["righe_trovate"], "filtri": filtri}
    di_che = (r.get("titolo") if r.get("computo") else None) or argomenti.get("codice") or argomenti.get("contratto") or argomenti.get("estremi") or argomenti.get("testo")
    righe = r.get("righe_trovate", r.get("documenti_trovati", len(r["atti"]) if "atti" in r else None))
    return {"titolo": s.titolo, "voci": list(s.voci), "righe": righe, "filtri": [str(di_che)[:80]] if di_che else []}


@bp.post("/messaggi")
@accesso
async def messaggio():
    dati = corpo(DomandaIn)
    await _controlla(dati.pagina, G.USA)
    if dati.messaggi[-1].role != "user":
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "L'ultimo messaggio deve essere dell'utente")
    if motivo := _motivo():
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, motivo)
    llm = risorse().llm
    c = await SC.contesto()
    permessi = {s.nome: s for s in SC.STRUMENTI if await _permesso(s) is None}
    pagina = MA.imposta_pagina(dati.pagina, dati.sottopagina)
    adatte = neutralizza_delimitatori(await MA.per_prompt(dati.messaggi[-1].content))
    oggi = datetime.now(impostazioni().tz)
    sistema = testo_prompt(
        "chat_dati_sistema", tabelle=descrivi_catalogo(c) or "(nessuna: il gruppo dell'utente non vede dati)",
        oggi=f"{GIORNI[oggi.weekday()]} {oggi:%d/%m/%Y}", pagina=nome_pagina(pagina) if pagina else "non indicata", procedure=adatte,
        bim=(ISTRUZIONI_BIM if any(n in permessi for n in ("bim_elementi", "bim_verifiche", "bim_segnalazioni")) else "")
        + (SCO.ISTRUZIONI if "computo_elenco" in permessi else ""))  # fmt: skip
    descrittori = [_descrittore(s) for s in permessi.values()]
    conversazione = _storia(dati.messaggi)
    # da qui possono venire i numeri delle misure: solo i messaggi dell'utente, anche quelli fuori dalla storia mandata al modello
    computo = g.turno_computo = SCO.Turno([m.content for m in dati.messaggi if m.role == "user"], [m.content for m in dati.messaggi if m.role == "assistant"])
    usati: list[dict[str, Any]] = []
    proposte: dict[str, dict[str, Any]] = {}  # codice -> procedura proposta
    letti: list[dict[str, str]] = []  # risultati, per il controllo delle istruzioni ostili
    fine = time.monotonic() + SECONDI_MASSIMI
    errori = passi = 0
    corretta = False
    while True:
        await c.libera()
        ultimo = passi >= MAX_PASSI or time.monotonic() > fine
        try:
            r = await llm.passo_con_strumenti(sistema, conversazione, descrittori, solo_testo=ultimo)
        except LlmError as e:
            raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
        passi += 1
        chiamate = [] if ultimo else r.get("tool_calls") or []
        if not chiamate:
            testo = _testo(r.get("content"))
            # importi e quantità di un computo vengono dai dati: se non ci sono il modello si corregge una volta, poi non si mostrano
            inventati = CC.non_letti(testo, computo.letti, [*computo.messaggi, *computo.precedenti]) if computo.letti else []
            if inventati and not corretta and time.monotonic() < fine:
                corretta = True
                conversazione += [{"role": "assistant", "content": testo}, {"role": "user", "content":
                                  f"Questi numeri non sono nei dati letti: {', '.join(inventati)}. Riscrivi la risposta usando solo i numeri letti con gli strumenti."}]  # fmt: skip
                passi = MAX_PASSI
                continue
            testo = CC.nascondi(testo, inventati)
            break
        conversazione.append({"role": "assistant", "content": r.get("content") or "", "tool_calls": chiamate})
        for chiamata in chiamate:
            s = permessi.get((chiamata.get("function") or {}).get("name"))
            argomenti, risultato, riuscito = await _esegui(s, chiamata)
            app = risultato.pop(SB.PER_APP, None)  # per l'interfaccia, non per il modello
            risultato.pop(SCO.PER_APP, None)
            contenuto = json.dumps(risultato, ensure_ascii=False, default=str)
            if len(contenuto) > MAX_RISULTATO:
                contenuto = contenuto[:MAX_RISULTATO] + " […] (risultato troncato: restringi la richiesta)"
            if riuscito and (u := _usato(s, argomenti, risultato, app)) is not None:
                letti.append({"file_name": u["titolo"], "content": contenuto})
                if u not in usati:
                    usati.append(u)
            elif riuscito and s in MA.STRUMENTI:  # una macro condivisa può contenere testo scritto per il modello
                letti.append({"file_name": "Procedure guidate", "content": contenuto})
                if s.nome == "proponi_procedura":
                    p = risultato["proposta"]
                    proposte.pop(p["codice"], None)
                    proposte[p["codice"]] = p
            errori += not riuscito
            conversazione.append({"role": "tool", "tool_call_id": chiamata.get("id"), "name": (chiamata.get("function") or {}).get("name"),
                                  "content": f"<<<\n{neutralizza_delimitatori(contenuto)}\n>>>"})  # fmt: skip
    if not testo:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, "Il modello non ha restituito alcuna risposta")
    if not proposte:
        proposte = {p["codice"]: p for p in await MA.nominate(testo)}
    procedure = list(proposte.values())[: MA.MAX_PROPOSTE]
    await registro_ia.segnala(passi=passi, strumenti=len(usati), strumenti_errori=errori, procedure=len(procedure))
    avvisi = await istruzioni_ostili.passaggi(letti)
    if inventati:
        avvisi.append("La risposta conteneva importi o quantità che non risultano dai dati letti: AURA li ha tolti")
    await c.libera()
    return {"testo": testo, "dati": usati, "avvisi": avvisi, "procedure": procedure, "modifica": computo.modifica}


@bp.post("/computo")
@accesso
async def conferma_modifica():
    """La modifica di un computo confermata dall'utente: si fa su una copia (strumenti_chat_computo.py). Serve «Usa» su Computi e SAL."""
    await verifica_voce(SCO.VOCE, G.USA)
    dati = corpo(ModificaIn)
    return await SCO.conferma(dati.proposta, dati.firma)


def _testo(contenuto: Any) -> str:
    if isinstance(contenuto, list):  # alcuni gateway restituiscono parti {"type": "text", "text": ...}
        contenuto = "".join(str(p.get("text") or "") for p in contenuto if isinstance(p, dict))
    return (contenuto or "").strip()
