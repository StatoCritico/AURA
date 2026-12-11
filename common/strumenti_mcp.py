"""Strumenti dei server MCP esterni e approvazione delle scritture (proposte A5 e A6, ramo
mikeoss/strumenti, progettazione/mikeoss_strumenti.md). Idee prese da MikeOSS (docs/connectors.md
«Write actions and approvals», docs/google-workspace.md, docs/tool-call-validation.md), portate in
Python a parole nostre.

Preparato per la «fase 3» (assistente con strumenti MCP): oggi nessun modello chiama strumenti.

- **Elenco e classificazione** (`aggiorna_elenco`): `tools/list` del server, una riga per strumento
  in `strumenti_mcp` (per ente). Lettura solo se il server dichiara `readOnlyHint: true` e non
  `destructiveHint: true`; altrimenti, anche senza annotazioni, prudenzialmente scrittura.
  L'amministratore può correggere la classificazione e disattivare uno strumento (`modifica`).
- **Unico punto di chiamata** (`chiama_strumento`): uno strumento sconosciuto (non elencato) o
  disattivato non si chiama mai; gli argomenti si controllano con lo schema JSON (A6); gli
  strumenti di lettura si eseguono (dopo il controllo delle uscite di `common/riservatezza`), quelli
  di scrittura MAI: diventano una richiesta `in_attesa` e il chiamante riceve «in attesa di
  approvazione dell'utente».
- **Approvazione** (`approva`, chiamata dall'API dopo il clic dell'utente che ha generato la
  richiesta): esegue gli argomenti salvati, una volta sola (passaggio atomico `in_attesa` →
  `approvata` prima della chiamata), nessun nuovo tentativo automatico; esito incerto → `fallita`
  con il motivo. Non si esegue se la richiesta è scaduta (MCP_SCADENZA_MINUTI, 30) o se server o
  strumento sono cambiati, disattivati o eliminati dopo la richiesta.
- **Istruzioni ostili** (A7, `common/riservatezza/istruzioni_ostili.py`): i risultati degli
  strumenti di lettura si analizzano; con un punteggio da segnalare si registra l'evento e si
  restituisce l'avviso per l'utente; con un punteggio alto, le richieste di scrittura create nello
  stesso `Turno` (la stessa risposta dell'assistente) portano l'avviso evidenziato.
- **Registro**: ogni passaggio in `audit_log` (entità `strumento_mcp` e `richiesta_mcp`), mai i
  valori degli argomenti né i risultati: solo i nomi degli argomenti.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from common import mcp_client, riservatezza
from common.archivi.modelli import ServerMcp
from common.cifratura import ErroreCifratura, decifra
from common.models import AuditLog, RichiestaScritturaMcp, StrumentoMcp
from common.riservatezza import istruzioni_ostili

log = logging.getLogger("aura.strumenti_mcp")

LETTURA, SCRITTURA = "lettura", "scrittura"
CLASSIFICAZIONI = (LETTURA, SCRITTURA)
IN_ATTESA, APPROVATA, RIFIUTATA, ESEGUITA, FALLITA, SCADUTA = (
    "in_attesa", "approvata", "rifiutata", "eseguita", "fallita", "scaduta")  # fmt: skip
STATI = (IN_ATTESA, APPROVATA, RIFIUTATA, ESEGUITA, FALLITA, SCADUTA)

# Validazione degli argomenti con lo schema JSON dello strumento (A6, MCP_VALIDAZIONE)
REGISTRA, BLOCCA, SPENTA = "registra", "blocca", "spenta"
MODALITA_VALIDAZIONE = (REGISTRA, BLOCCA, SPENTA)

MAX_ARGOMENTI = 100_000  # caratteri del JSON degli argomenti
MAX_RISULTATO_MODELLO = 60_000  # caratteri del risultato passati al modello (come Mike)
MAX_ESITO_SALVATO = 20_000  # caratteri del risultato salvati nella richiesta eseguita
MESSAGGIO_IN_ATTESA = "In attesa di approvazione dell'utente: l'azione non è stata eseguita."


class ErroreStrumenti(Exception):
    """Errore leggibile dall'utente. [tipo]: non_trovato, non_permesso, conflitto, non_valido,
    non_consentito (riservatezza), server (errore del server MCP)."""

    def __init__(self, messaggio: str, tipo: str = "non_valido"):
        super().__init__(messaggio)
        self.tipo = tipo


def scadenza() -> timedelta:
    try:
        minuti = int(os.environ.get("MCP_SCADENZA_MINUTI", "30"))
    except ValueError:
        minuti = 30
    return timedelta(minutes=max(1, min(minuti, 24 * 60)))


def _ora() -> datetime:
    return datetime.now().replace(microsecond=0)


def registra(sessione: AsyncSession, ente_id: str | None, utente_id: str | None, entita: str, entita_id: str,
             azione: str, dettaglio: dict | None = None) -> None:  # fmt: skip
    """Riga del registro attività (come `audit` di api/src/deps.py, usabile anche fuori dall'API)."""
    sessione.add(AuditLog(ente_id=ente_id, user_id=utente_id, entita=entita, entita_id=str(entita_id)[:255],
                          azione=azione[:30], dettaglio=dettaglio))  # fmt: skip


# --- classificazione e impronte ------------------------------------------------------------------


def classifica(strumento: dict[str, Any]) -> str:
    """Lettura solo con `readOnlyHint: true` e senza `destructiveHint: true` (annotazioni MCP);
    in ogni altro caso, anche senza annotazioni, scrittura."""
    ann = strumento.get("annotations") or {}
    if not isinstance(ann, dict):
        return SCRITTURA
    return LETTURA if ann.get("readOnlyHint") is True and ann.get("destructiveHint") is not True else SCRITTURA


def _sha(*parti: Any) -> str:
    return hashlib.sha256(json.dumps(parti, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def impronta_strumento(descrizione: str | None, schema: Any, annotazioni: Any) -> str:
    return _sha(descrizione or "", schema or {}, annotazioni or {})


def impronta_server(server: ServerMcp) -> str:
    """Cambia se cambiano indirizzo, intestazione, chiave o interno/esterno: le richieste in attesa
    preparate prima non si eseguono (Mike: «Changing the server URL, credentials... invalidates»)."""
    return _sha(server.id, server.url, server.intestazione, server.segreto_cifrato, bool(server.esterno))


def _impronta_richiesta(server: ServerMcp, s: StrumentoMcp) -> str:
    return _sha(impronta_server(server), s.nome, s.impronta)


def intestazioni(server: ServerMcp, chiave_cifratura: str) -> dict[str, str]:
    """Intestazione di autenticazione (come `intestazioni_mcp` di api/src/routers/archivi.py)."""
    if not (server.segreto_cifrato and server.intestazione):
        return {}
    chiave = decifra(server.segreto_cifrato, chiave_cifratura, "La chiave del server MCP")
    if server.intestazione.lower() == "authorization" and not chiave.lower().startswith(("bearer ", "basic ")):
        chiave = f"Bearer {chiave}"
    return {server.intestazione: chiave}


def _destinazione(server: ServerMcp) -> riservatezza.Destinazione:
    return riservatezza.Destinazione(nome=f"Server MCP {server.nome}", tipo=riservatezza.MCP, url=server.url,
                                     interna=not server.esterno)  # fmt: skip


# --- elenco degli strumenti ----------------------------------------------------------------------


async def server_attivo(sessione: AsyncSession, server: ServerMcp | str) -> ServerMcp:
    """Il server (oggetto, id o codice), che deve essere attivo e avere l'indirizzo."""
    if isinstance(server, str):
        trovato = await sessione.get(ServerMcp, server) or await sessione.scalar(
            select(ServerMcp).where(ServerMcp.codice == server))
        if trovato is None:
            raise ErroreStrumenti("Server MCP non trovato", "non_trovato")
        server = trovato
    if not server.attivo or not server.url:
        raise ErroreStrumenti(f"Il server MCP «{server.nome}» non è attivo", "conflitto")
    return server


async def strumenti(sessione: AsyncSession, ente_id: str, server_id: str) -> list[StrumentoMcp]:
    return list(await sessione.scalars(select(StrumentoMcp).where(
        StrumentoMcp.ente_id == ente_id, StrumentoMcp.server_id == server_id).order_by(StrumentoMcp.nome)))


async def aggiorna_elenco(sessione: AsyncSession, ente_id: str, server: ServerMcp, *, chiave_cifratura: str,
                          utente_id: str | None = None, utente_nome: str | None = None,
                          http: httpx.AsyncClient | None = None) -> list[StrumentoMcp]:  # fmt: skip
    """«Aggiorna elenco»: legge `tools/list` e aggiorna gli strumenti del server per l'ente.
    Nuovi: classificazione automatica, attivi. Cambiati (impronta diversa): si aggiornano; una
    correzione manuale a «lettura» si toglie (lo strumento va riesaminato), quella a «scrittura»
    resta. Spariti dal server: si eliminano (le richieste in attesa non si potranno eseguire).
    La chiamata passa dal controllo delle uscite come «Prova connessione» (nessun testo dell'utente)."""
    if not server.url:
        raise ErroreStrumenti("Manca l'indirizzo del server", "non_valido")
    decisione = await riservatezza.consenti_uscita(
        _destinazione(server), "", ente=ente_id, sessione=sessione,
        contesto=riservatezza.ContestoUscita(ente_id=ente_id, utente=utente_nome, contesto="elenco strumenti MCP"))
    if not decisione.consentita:
        raise ErroreStrumenti(decisione.motivo or "Uscita verso il server non consentita", "non_consentito")
    try:
        elenco = await mcp_client.elenco_strumenti(server.url, intestazioni(server, chiave_cifratura), http=http)
    except (mcp_client.ErroreMcp, ErroreCifratura) as e:
        raise ErroreStrumenti(str(e)[:500], "server") from e
    esistenti = {s.nome: s for s in await strumenti(sessione, ente_id, server.id)}
    visti: set[str] = set()
    nuovi = cambiati = 0
    for t in elenco:
        nome = str(t["name"])[:200]
        if nome in visti:
            continue
        visti.add(nome)
        descrizione = (t.get("description") or "")[:4000] or None
        schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else None
        annotazioni = t.get("annotations") if isinstance(t.get("annotations"), dict) else None
        impronta = impronta_strumento(descrizione, schema, annotazioni)
        s = esistenti.get(nome)
        if s is None:
            sessione.add(StrumentoMcp(ente_id=ente_id, server_id=server.id, nome=nome, descrizione=descrizione,
                                      schema_json=schema, annotazioni_json=annotazioni, classificazione_auto=classifica(t),
                                      attivo=True, impronta=impronta, aggiornato_il=_ora()))  # fmt: skip
            nuovi += 1
        elif s.impronta != impronta:
            s.descrizione, s.schema_json, s.annotazioni_json = descrizione, schema, annotazioni
            s.classificazione_auto, s.impronta, s.aggiornato_il = classifica(t), impronta, _ora()
            if s.classificazione_manuale == LETTURA:
                s.classificazione_manuale = None
            cambiati += 1
    spariti = [n for n in esistenti if n not in visti]
    if spariti:
        await sessione.execute(delete(StrumentoMcp).where(
            StrumentoMcp.ente_id == ente_id, StrumentoMcp.server_id == server.id, StrumentoMcp.nome.in_(spariti)))
    await sessione.flush()
    registra(sessione, ente_id, utente_id, "server_mcp", server.id, "STRUMENTI_AGGIORNATI",
             {"strumenti": len(visti), "nuovi": nuovi, "cambiati": cambiati, "eliminati": len(spariti)})
    return await strumenti(sessione, ente_id, server.id)


async def modifica(sessione: AsyncSession, ente_id: str, strumento_id: str, *, utente_id: str | None,
                   classificazione: str | None = ..., attivo: bool | None = None) -> StrumentoMcp:  # type: ignore[assignment]
    """Correzione dell'amministratore: [classificazione] 'lettura' | 'scrittura' | None (torna
    quella automatica; ... = invariata), [attivo]."""
    s = await sessione.get(StrumentoMcp, strumento_id)
    if s is None or s.ente_id != ente_id:
        raise ErroreStrumenti("Strumento non trovato", "non_trovato")
    campi: dict[str, Any] = {}
    if classificazione is not ...:
        if classificazione is not None and classificazione not in CLASSIFICAZIONI:
            raise ErroreStrumenti("Classificazione non valida: lettura o scrittura", "non_valido")
        s.classificazione_manuale = classificazione
        campi["classificazione"] = classificazione or f"automatica ({s.classificazione_auto})"
    if attivo is not None:
        s.attivo = attivo
        campi["attivo"] = attivo
    s.modificato_da = utente_id
    registra(sessione, ente_id, utente_id, "strumento_mcp", s.id, "MODIFICATO", {"strumento": s.nome, **campi})
    return s


# --- validazione degli argomenti (A6) ------------------------------------------------------------


def modalita_validazione() -> str:
    m = (os.environ.get("MCP_VALIDAZIONE") or REGISTRA).strip().lower()
    return m if m in MODALITA_VALIDAZIONE else REGISTRA


class _NonVerificabile(Exception):
    pass


# parole chiave sotto le quali togliere `pattern` potrebbe far rifiutare una chiamata valida
_SENSIBILI = {"not", "if", "then", "else", "oneOf", "contains", "propertyNames", "dependentSchemas"}
_MAPPE_DI_SCHEMI = {"properties", "$defs", "definitions", "dependentSchemas", "patternProperties"}
_DATI = {"enum", "const", "default", "examples", "required", "example"}


def _prepara(nodo: Any, sensibile: bool) -> Any:
    """Copia dello schema senza `pattern` e `patternProperties` (espressioni regolari di un'altra
    parte: rischio ReDoS). Solleva _NonVerificabile se toglierli potesse rifiutare chiamate valide."""
    if isinstance(nodo, list):
        return [_prepara(v, sensibile) for v in nodo]
    if not isinstance(nodo, dict):
        return nodo
    if sensibile and ("pattern" in nodo or "patternProperties" in nodo or "$ref" in nodo or "$dynamicRef" in nodo):
        raise _NonVerificabile
    if "patternProperties" in nodo and ("additionalProperties" in nodo or "unevaluatedProperties" in nodo):
        raise _NonVerificabile
    uscita: dict[str, Any] = {}
    for chiave, valore in nodo.items():
        if chiave in ("pattern", "patternProperties"):
            continue
        if chiave in _DATI:
            uscita[chiave] = copy.deepcopy(valore)
        elif chiave in _MAPPE_DI_SCHEMI and isinstance(valore, dict):
            uscita[chiave] = {k: _prepara(v, sensibile or chiave in _SENSIBILI) for k, v in valore.items()}
        else:
            uscita[chiave] = _prepara(valore, sensibile or chiave in _SENSIBILI)
    return uscita


def _validatore(schema: dict[str, Any] | None):
    """Validatore per lo schema, o None se non verificabile (schema mancante o non valido)."""
    if not isinstance(schema, dict) or not schema:
        return None
    try:
        import jsonschema

        preparato = _prepara(schema, False)
        dichiarato = str(schema.get("$schema") or "")
        classe = (jsonschema.Draft7Validator if re.search(r"draft-0[4-7]", dichiarato)
                  else jsonschema.Draft202012Validator)  # fmt: skip
        preparato.pop("$schema", None)
        classe.check_schema(preparato)
        return classe(preparato)  # format non si controlla (nessun format_checker)
    except _NonVerificabile:
        return None
    except Exception:  # noqa: BLE001 - schema che non si compila: strumento non controllato
        return None


@dataclass
class Validazione:
    verificabile: bool = True
    errori: list[str] = field(default_factory=list)  # «percorso: parola chiave», mai i valori

    @property
    def valida(self) -> bool:
        return not self.errori


def valida_argomenti(schema: dict[str, Any] | None, argomenti: Any) -> Validazione:
    """Controllo stretto (nessuna conversione: "3" per un intero è un errore). Gli errori nominano
    solo i nomi dichiarati nello schema e gli indici degli elenchi; una chiave scritta dal modello
    appare come «*»."""
    validatore = _validatore(schema)
    if validatore is None:
        return Validazione(verificabile=False)
    try:
        errori = []
        for e in sorted(validatore.iter_errors(argomenti), key=lambda e: list(e.absolute_path))[:20]:
            schema_path = list(e.absolute_schema_path)
            dichiarati = {schema_path[i + 1] for i, t in enumerate(schema_path[:-1]) if t == "properties"}
            parti = [f"[{p}]" if isinstance(p, int) else (p if p in dichiarati else "*") for p in e.absolute_path]
            percorso = ".".join(parti).replace(".[", "[") or "(argomenti)"
            parola = str(e.validator)
            if parola == "required" and (m := re.match(r"'([^']+)' is a required property", e.message)):
                if m.group(1) in (e.validator_value or []):
                    percorso = f"{percorso}.{m.group(1)}" if parti else m.group(1)
            errori.append(f"{percorso}: {parola}")
        return Validazione(errori=list(dict.fromkeys(errori)))
    except Exception:  # noqa: BLE001 - riferimento irrisolvibile o altro: non controllato
        return Validazione(verificabile=False)


_NON_VERIFICABILI_SEGNALATI: set[str] = set()


def controlla_argomenti(nome: str, schema: dict[str, Any] | None, argomenti: Any, modalita: str | None = None) -> list[str]:
    """Applica la modalità: restituisce gli errori che BLOCCANO la chiamata (solo in «blocca»).
    In «registra» la chiamata procede e il log ha una riga con lo strumento e i percorsi (mai i
    valori); in «spenta» nessun controllo."""
    modalita = modalita or modalita_validazione()
    if modalita == SPENTA:
        return []
    v = valida_argomenti(schema, argomenti)
    if not v.verificabile:
        if schema and nome not in _NON_VERIFICABILI_SEGNALATI:
            _NON_VERIFICABILI_SEGNALATI.add(nome)
            log.warning("[strumenti-mcp] schema di %s non verificabile: argomenti non controllati", nome)
        return []
    if v.valida:
        return []
    log.warning("[strumenti-mcp] argomenti di %s non conformi allo schema (%s): %s", nome, modalita, "; ".join(v.errori))
    return v.errori if modalita == BLOCCA else []


# --- turno e risultati ---------------------------------------------------------------------------


@dataclass
class Turno:
    """Una risposta dell'assistente (fase 3): raccoglie le istruzioni ostili viste nei testi letti
    (documenti, passaggi, risultati degli strumenti), così le richieste di scrittura create dopo
    nella stessa risposta portano l'avviso evidenziato."""

    avvisi: list[dict[str, Any]] = field(default_factory=list)

    def aggiungi(self, esito: istruzioni_ostili.Esito, fonte: str) -> str | None:
        testo = istruzioni_ostili.avviso(esito, fonte)
        if testo:
            self.avvisi.append({"fonte": fonte, "testo": testo, **esito.vista()})
        return testo

    @property
    def punteggio(self) -> int:
        return max((a["punteggio"] for a in self.avvisi), default=0)

    @property
    def alto(self) -> bool:
        return self.punteggio >= istruzioni_ostili.SOGLIA_ALTA


@dataclass
class EsitoChiamata:
    stato: str  # eseguita | in_attesa | errore
    messaggio: str = ""
    testo: str = ""  # risultato dello strumento (lettura)
    errore_strumento: bool = False  # isError del server
    richiesta: dict[str, Any] | None = None  # vista della richiesta di scrittura
    avvisi: list[str] = field(default_factory=list)  # istruzioni ostili, per l'utente

    def per_modello(self, server: str, strumento: str) -> str:
        """Testo da dare al modello: il risultato tra i delimitatori (non li può chiudere), oppure lo
        stato («in attesa di approvazione», errore)."""
        if self.stato != ESEGUITA:
            return self.messaggio
        from common.llm import neutralizza_delimitatori

        testo = self.testo[:MAX_RISULTATO_MODELLO] + (" […]" if len(self.testo) > MAX_RISULTATO_MODELLO else "")
        etichetta = neutralizza_delimitatori(f"risultato di {strumento} ({server})")
        return f"<<< {etichetta} >>>\n{neutralizza_delimitatori(testo)}\n<<< fine >>>"


def vista_strumento(s: StrumentoMcp) -> dict[str, Any]:
    return {"id": s.id, "server_id": s.server_id, "nome": s.nome, "descrizione": s.descrizione,
            "schema": s.schema_json, "annotazioni": s.annotazioni_json,
            "classificazione": s.classificazione, "classificazione_auto": s.classificazione_auto,
            "classificazione_manuale": s.classificazione_manuale, "attivo": s.attivo,
            "aggiornato_il": s.aggiornato_il.isoformat() if s.aggiornato_il else None}  # fmt: skip


def vista_richiesta(r: RichiestaScritturaMcp) -> dict[str, Any]:
    def data(d: datetime | None) -> str | None:
        return d.isoformat() if d else None

    return {"id": r.id, "server_id": r.server_id, "server": r.server_nome, "strumento": r.strumento,
            "argomenti": r.argomenti_json or {}, "motivo": r.motivo, "avviso": r.avviso_json, "stato": r.stato,
            "esito": r.esito_json, "creata_il": data(r.creata_il), "scade_il": data(r.scade_il),
            "decisa_il": data(r.decisa_il), "eseguita_il": data(r.eseguita_il)}  # fmt: skip


def _avviso_richiesta(turno: Turno | None, argomenti: dict[str, Any], strumento: str) -> dict[str, Any] | None:
    """Avviso evidenziato della scheda di approvazione: istruzioni ostili lette nella stessa risposta
    con punteggio alto, o testo sospetto negli argomenti stessi."""
    avvisi = [a for a in (turno.avvisi if turno else []) if a["punteggio"] >= istruzioni_ostili.SOGLIA_ALTA]
    negli_argomenti = istruzioni_ostili.analizza(json.dumps(argomenti, ensure_ascii=False))
    if negli_argomenti.da_segnalare:
        avvisi.append({"fonte": f"gli argomenti di {strumento}",
                       "testo": istruzioni_ostili.avviso(negli_argomenti, f"gli argomenti di {strumento}"),
                       **negli_argomenti.vista()})  # fmt: skip
    if not avvisi:
        return None
    return {"punteggio": max(a["punteggio"] for a in avvisi),
            "testo": ("Questa richiesta è nata in una risposta in cui l'assistente ha letto testo che sembra "
                      "un'istruzione per l'IA. Controlla con attenzione che l'azione sia davvero quella che vuoi."),
            "dettagli": [{"fonte": a["fonte"], "testo": a["testo"]} for a in avvisi][:5]}  # fmt: skip


# --- chiamata -------------------------------------------------------------------------------------


async def _strumento(sessione: AsyncSession, ente_id: str, server: ServerMcp, nome: str) -> StrumentoMcp:
    s = await sessione.scalar(select(StrumentoMcp).where(
        StrumentoMcp.ente_id == ente_id, StrumentoMcp.server_id == server.id, StrumentoMcp.nome == nome))
    if s is None:
        raise ErroreStrumenti(f"Lo strumento «{nome}» non è nell'elenco del server «{server.nome}»: "
                              "aggiornare l'elenco in Archivi → Server MCP", "non_trovato")  # fmt: skip
    if not s.attivo:
        raise ErroreStrumenti(f"Lo strumento «{nome}» è disattivato", "conflitto")
    return s


async def verifica_lettura(sessione: AsyncSession, ente_id: str, server: ServerMcp, nome: str,
                           argomenti: dict[str, Any] | None) -> str | None:  # fmt: skip
    """Controllo A5 per chi chiama uno strumento di un server interno senza `chiama_strumento`
    (assistente specialistico, `mcp_client.Connessione`): None se la chiamata può partire, altrimenti
    il motivo. Se l'elenco degli strumenti di quel server è stato letto (Archivi → Server MCP →
    Strumenti), lo strumento deve esserci, essere attivo e classificato «lettura», e gli argomenti
    vengono controllati come in `chiama_strumento`; se l'elenco non è mai stato letto la chiamata parte
    (server interno di AURA che dichiara i suoi strumenti di sola lettura)."""
    righe = (await sessione.scalars(select(StrumentoMcp).where(
        StrumentoMcp.ente_id == ente_id, StrumentoMcp.server_id == server.id))).all()
    if not righe:
        return None
    s = next((r for r in righe if r.nome == nome), None)
    if s is None:
        return f"lo strumento «{nome}» non è nell'elenco del server «{server.nome}»"
    if not s.attivo:
        return f"lo strumento «{nome}» è disattivato"
    if s.classificazione == SCRITTURA:
        return f"lo strumento «{nome}» è classificato «scrittura»: va chiamato con l'approvazione dell'utente"
    if errori := controlla_argomenti(nome, s.schema_json, argomenti or {}):
        return "argomenti non conformi allo schema (" + "; ".join(errori[:5]) + ")"
    return None


async def chiama_strumento(sessione: AsyncSession, *, ente_id: str, utente_id: str, server: ServerMcp | str,
                           nome: str, argomenti: dict[str, Any] | None, chiave_cifratura: str,
                           motivo: str | None = None, turno: Turno | None = None, utente_nome: str | None = None,
                           http: httpx.AsyncClient | None = None) -> EsitoChiamata:  # fmt: skip
    """UNICO punto di chiamata degli strumenti MCP esterni.

    Lettura → eseguito (dopo validazione e controllo delle uscite), risultato analizzato per le
    istruzioni ostili. Scrittura → MAI eseguito: richiesta `in_attesa` (stato «in_attesa»
    dell'esito, con la vista della richiesta). Gli errori prevedibili (strumento sconosciuto o
    disattivato, argomenti non validi in «blocca», uscita negata, errore del server) tornano come
    esito «errore» con il messaggio, senza eccezioni: il chiamante (il modello) può correggersi.
    Il chiamante conferma la sessione (commit)."""
    argomenti = argomenti or {}
    try:
        if not isinstance(argomenti, dict):
            raise ErroreStrumenti("Gli argomenti devono essere un oggetto JSON")
        if len(json.dumps(argomenti, ensure_ascii=False, default=str)) > MAX_ARGOMENTI:
            raise ErroreStrumenti("Argomenti troppo lunghi")
        server = await server_attivo(sessione, server)
        s = await _strumento(sessione, ente_id, server, nome)
        errori = controlla_argomenti(nome, s.schema_json, argomenti)
        if errori:
            registra(sessione, ente_id, utente_id, "strumento_mcp", s.id, "ARGOMENTI_NON_VALIDI",
                     {"strumento": nome, "errori": errori[:10]})
            raise ErroreStrumenti("Argomenti non conformi allo schema dello strumento (" + "; ".join(errori[:10])
                                  + "). Nulla è stato eseguito: correggi gli argomenti e richiama lo strumento.")
    except ErroreStrumenti as e:
        return EsitoChiamata("errore", str(e))
    if s.classificazione == SCRITTURA:
        adesso = _ora()
        r = RichiestaScritturaMcp(ente_id=ente_id, utente_id=utente_id, server_id=server.id, server_nome=server.nome,
                                  strumento=nome, argomenti_json=argomenti, motivo=(motivo or "")[:4000] or None,
                                  avviso_json=_avviso_richiesta(turno, argomenti, nome),
                                  impronta=_impronta_richiesta(server, s), stato=IN_ATTESA,
                                  creata_il=adesso, scade_il=adesso + scadenza())  # fmt: skip
        sessione.add(r)
        await sessione.flush()
        registra(sessione, ente_id, utente_id, "richiesta_mcp", r.id, "IN_ATTESA",
                 {"server": server.codice, "strumento": nome, "argomenti": sorted(argomenti)[:50],
                  "avviso": bool(r.avviso_json)})  # fmt: skip
        return EsitoChiamata(IN_ATTESA, MESSAGGIO_IN_ATTESA, richiesta=vista_richiesta(r))
    # lettura
    decisione = await riservatezza.consenti_uscita(
        _destinazione(server), argomenti, ente=ente_id, sessione=sessione,
        contesto=riservatezza.ContestoUscita(ente_id=ente_id, utente=utente_nome, contesto="strumento MCP"))
    if not decisione.consentita:
        return EsitoChiamata("errore", decisione.motivo or "Uscita verso il server non consentita")
    try:
        risultato = await mcp_client.chiama(server.url, nome, argomenti, intestazioni(server, chiave_cifratura), http=http)
    except (mcp_client.ErroreMcp, ErroreCifratura) as e:
        registra(sessione, ente_id, utente_id, "strumento_mcp", s.id, "ERRORE", {"strumento": nome, "errore": str(e)[:300]})
        return EsitoChiamata("errore", f"Errore del server MCP: {str(e)[:500]}")
    testo = mcp_client.testo_risultato(risultato)
    esito = EsitoChiamata(ESEGUITA, "Eseguito", testo=testo, errore_strumento=bool(risultato.get("isError")))
    registra(sessione, ente_id, utente_id, "strumento_mcp", s.id, "LETTURA",
             {"strumento": nome, "argomenti": sorted(argomenti)[:50], "errore_strumento": esito.errore_strumento})
    analisi = istruzioni_ostili.analizza(testo)
    if analisi.da_segnalare:
        fonte = f"il risultato dello strumento «{nome}» del server «{server.nome}»"
        avviso = (turno or Turno()).aggiungi(analisi, fonte)
        if avviso:
            esito.avvisi.append(avviso)
        registra(sessione, ente_id, utente_id, "strumento_mcp", s.id, "ISTRUZIONI_OSTILI",
                 {"strumento": nome, **analisi.per_registro()})
    return esito


# --- richieste di scrittura -----------------------------------------------------------------------


async def scadi(sessione: AsyncSession, ente_id: str | None = None) -> int:
    """Le richieste in attesa oltre la scadenza diventano «scaduta». Restituisce quante."""
    condizioni = [RichiestaScritturaMcp.stato == IN_ATTESA, RichiestaScritturaMcp.scade_il < _ora()]
    if ente_id:
        condizioni.append(RichiestaScritturaMcp.ente_id == ente_id)
    r = await sessione.execute(update(RichiestaScritturaMcp).where(*condizioni).values(stato=SCADUTA, decisa_il=_ora()))
    return r.rowcount or 0


async def richieste(sessione: AsyncSession, ente_id: str, utente_id: str, stati: tuple[str, ...] | None = (IN_ATTESA,),
                    limite: int = 100) -> list[RichiestaScritturaMcp]:  # fmt: skip
    q = select(RichiestaScritturaMcp).where(RichiestaScritturaMcp.ente_id == ente_id,
                                            RichiestaScritturaMcp.utente_id == utente_id)  # fmt: skip
    if stati:
        q = q.where(RichiestaScritturaMcp.stato.in_(stati))
    return list(await sessione.scalars(q.order_by(RichiestaScritturaMcp.creata_il.desc()).limit(limite)))


async def _richiesta_propria(sessione: AsyncSession, richiesta_id: str, ente_id: str, utente_id: str) -> RichiestaScritturaMcp:
    r = await sessione.get(RichiestaScritturaMcp, richiesta_id)
    # di un altro utente: «non trovata», senza dire che esiste
    if r is None or r.ente_id != ente_id or r.utente_id != utente_id:
        raise ErroreStrumenti("Richiesta non trovata", "non_trovato")
    return r


async def _passa(sessione: AsyncSession, r: RichiestaScritturaMcp, nuovo: str) -> bool:
    """Passaggio atomico da «in_attesa» (una sola decisione anche con due clic contemporanei)."""
    esito = await sessione.execute(update(RichiestaScritturaMcp).where(
        RichiestaScritturaMcp.id == r.id, RichiestaScritturaMcp.stato == IN_ATTESA).values(stato=nuovo, decisa_il=_ora()))
    await sessione.commit()
    await sessione.refresh(r)
    return (esito.rowcount or 0) == 1


async def _scaduta(sessione: AsyncSession, r: RichiestaScritturaMcp, utente_id: str) -> None:
    if r.stato == IN_ATTESA and r.scade_il < _ora():
        if await _passa(sessione, r, SCADUTA):
            registra(sessione, r.ente_id, utente_id, "richiesta_mcp", r.id, "SCADUTA", {"strumento": r.strumento})
            await sessione.commit()
    if r.stato == SCADUTA:
        raise ErroreStrumenti("Richiesta scaduta: chiedi di nuovo l'azione all'assistente", "conflitto")
    if r.stato != IN_ATTESA:
        raise ErroreStrumenti(f"Richiesta già decisa (stato: {r.stato})", "conflitto")


async def rifiuta(sessione: AsyncSession, richiesta_id: str, *, ente_id: str, utente_id: str) -> RichiestaScritturaMcp:
    """Rifiuto dell'utente che ha generato la richiesta: nessuna chiamata al server."""
    r = await _richiesta_propria(sessione, richiesta_id, ente_id, utente_id)
    await _scaduta(sessione, r, utente_id)
    if not await _passa(sessione, r, RIFIUTATA):
        raise ErroreStrumenti(f"Richiesta già decisa (stato: {r.stato})", "conflitto")
    registra(sessione, ente_id, utente_id, "richiesta_mcp", r.id, "RIFIUTATA", {"strumento": r.strumento})
    await sessione.commit()
    return r


async def _fine(sessione: AsyncSession, r: RichiestaScritturaMcp, stato: str, esito: dict[str, Any], utente_id: str) -> None:
    r.stato, r.esito_json, r.eseguita_il = stato, esito, _ora()
    registra(sessione, r.ente_id, utente_id, "richiesta_mcp", r.id, stato.upper(),
             {"strumento": r.strumento, **{k: v for k, v in esito.items() if k in ("motivo", "incerto", "errore_strumento")}})
    await sessione.commit()


async def approva(sessione: AsyncSession, richiesta_id: str, *, ente_id: str, utente_id: str, chiave_cifratura: str,
                  utente_nome: str | None = None, http: httpx.AsyncClient | None = None) -> RichiestaScritturaMcp:  # fmt: skip
    """Approvazione dell'utente che ha generato la richiesta: esegue gli argomenti SALVATI, una volta
    sola. Stato finale «eseguita» o «fallita» (con il motivo; esito incerto compreso, senza nuovi
    tentativi). Errore se la richiesta è di un altro utente, già decisa o scaduta. Fa i commit:
    «approvata» è salvato prima di chiamare il server."""
    r = await _richiesta_propria(sessione, richiesta_id, ente_id, utente_id)
    await _scaduta(sessione, r, utente_id)
    if not await _passa(sessione, r, APPROVATA):
        raise ErroreStrumenti(f"Richiesta già decisa (stato: {r.stato})", "conflitto")
    registra(sessione, ente_id, utente_id, "richiesta_mcp", r.id, "APPROVATA", {"strumento": r.strumento})
    await sessione.commit()
    # server e strumento devono essere ancora quelli della richiesta
    server = await sessione.get(ServerMcp, r.server_id)
    s = None if server is None else await sessione.scalar(select(StrumentoMcp).where(
        StrumentoMcp.ente_id == ente_id, StrumentoMcp.server_id == server.id, StrumentoMcp.nome == r.strumento))
    if server is None or s is None or not server.attivo or not server.url or not s.attivo:
        await _fine(sessione, r, FALLITA, {"motivo": "Server o strumento eliminato o disattivato dopo la richiesta: "
                                                     "azione non eseguita"}, utente_id)  # fmt: skip
        return r
    if _impronta_richiesta(server, s) != r.impronta:
        await _fine(sessione, r, FALLITA, {"motivo": "Server o strumento cambiato dopo la richiesta (indirizzo, chiave "
                                                     "o definizione): azione non eseguita"}, utente_id)  # fmt: skip
        return r
    argomenti = r.argomenti_json or {}
    decisione = await riservatezza.consenti_uscita(
        _destinazione(server), argomenti, ente=ente_id, sessione=sessione, confermato=True,
        contesto=riservatezza.ContestoUscita(ente_id=ente_id, utente=utente_nome, contesto="scrittura MCP approvata"))
    if not decisione.consentita:
        await _fine(sessione, r, FALLITA, {"motivo": decisione.motivo or "Uscita non consentita"}, utente_id)
        return r
    try:
        risultato = await mcp_client.chiama(server.url, r.strumento, argomenti, intestazioni(server, chiave_cifratura),
                                            http=http)  # fmt: skip
    except mcp_client.EsitoIncerto as e:
        await _fine(sessione, r, FALLITA, {"motivo": f"{e}. Verifica sul sistema di destinazione prima di "
                                                     "chiedere di nuovo l'azione.", "incerto": True}, utente_id)  # fmt: skip
        return r
    except (mcp_client.ErroreMcp, ErroreCifratura) as e:
        await _fine(sessione, r, FALLITA, {"motivo": f"Non eseguita: {str(e)[:500]}"}, utente_id)
        return r
    testo = mcp_client.testo_risultato(risultato)
    errore_strumento = bool(risultato.get("isError"))
    esito = {"testo": testo[:MAX_ESITO_SALVATO], "errore_strumento": errore_strumento}
    if errore_strumento:
        esito["motivo"] = f"Lo strumento ha risposto con un errore: {testo[:300]}"
    analisi = istruzioni_ostili.analizza(testo)
    if analisi.da_segnalare:  # anche il risultato di una scrittura torna al modello (A7)
        esito["avviso"] = istruzioni_ostili.avviso(analisi, f"il risultato dello strumento «{r.strumento}»")
        registra(sessione, ente_id, utente_id, "richiesta_mcp", r.id, "ISTRUZIONI_OSTILI",
                 {"strumento": r.strumento, **analisi.per_registro()})
    await _fine(sessione, r, FALLITA if errore_strumento else ESEGUITA, esito, utente_id)
    return r
