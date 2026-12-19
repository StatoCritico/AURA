"""Lato di AURA: i passaggi degli archivi dell'ente dai server MCP del RAG (progettazione/aura_rag_mcp.md).

I server sono quelli di Archivi → Server MCP con il codice `rag` (voce della migrazione 0119, servizio
mcp-rag) o `rag-<nome>`, attivi e con l'indirizzo. Per ognuno, come per l'assistente specialistico:

1. controllo delle uscite (common/riservatezza): la domanda va al server solo se consentito; un RAG di
   terze parti fuori dall'ente va segnato «esterno» nella scheda del server;
2. controllo A5 (`strumenti_mcp.verifica_lettura`): lo strumento deve essere attivo e di sola lettura;
3. `cerca_passaggi` con la domanda; se il server dichiara un ente diverso da quello della domanda, i suoi
   passaggi non si usano.

Un server che non risponde o non offre la ricerca dà un avviso (mostrato sotto la risposta), mai un errore
della domanda: la risposta si scrive con le altre fonti. Nessun ripiego interno: senza RAG non ci sono
passaggi degli archivi.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy import select

from common import mcp_client, riservatezza, strumenti_mcp
from common.archivi.modelli import ServerMcp
from common.models import Ente
from common.rag_archivi import contratto as C

log = logging.getLogger("common.rag_archivi")

ORIGINE = "archivio"  # i passaggi degli archivi, distinti da quelli della sessione dei documenti
_HTTP: httpx.AsyncClient | None = None  # i test sostituiscono il client HTTP verso i server


@dataclass
class Esito:
    passaggi: list[dict[str, Any]] = field(default_factory=list)  # forma del contratto + "server"
    avvisi: list[str] = field(default_factory=list)
    server: list[str] = field(default_factory=list)  # nomi dei server che hanno risposto


async def server_rag(db) -> list[ServerMcp]:
    """I server MCP del RAG attivi e con l'indirizzo (vuoto se la tabella non c'è)."""
    try:
        righe = (await db.scalars(select(ServerMcp).where(ServerMcp.attivo.is_(True)))).all()
    except Exception as e:  # noqa: BLE001 - tabella assente: nessun RAG degli archivi
        log.warning("Server MCP del RAG non leggibili: %r", e)
        await db.rollback()
        return []
    return sorted((s for s in righe if C.codice_rag(s.codice) and s.url), key=lambda s: s.codice)


async def disponibile(db) -> bool:
    return bool(await server_rag(db))


async def _chiama(db, server: ServerMcp, settings, ente_id: str, ente_codice: str, argomenti: dict[str, Any],
                  http: httpx.AsyncClient | None) -> tuple[list[dict[str, Any]], str]:  # fmt: skip
    intestazioni = mcp_client.intestazioni(server.intestazione, server.segreto_cifrato,
                                           getattr(settings, "chiave_cifratura", "") or "")  # fmt: skip
    timeout = float(getattr(settings, "rag_mcp_timeout", 20.0) or 20.0)
    async with mcp_client.Connessione(server.url, intestazioni, http=http, timeout=timeout) as c:
        if motivo := await strumenti_mcp.verifica_lettura(db, ente_id, server, C.CERCA_PASSAGGI, argomenti):
            raise mcp_client.ErroreMcp(motivo)
        dati = await c.chiama(C.CERCA_PASSAGGI, argomenti)
        nome = " ".join(str(x) for x in (c.server.get("name"), c.server.get("version")) if x) or server.nome
    if dati.get("ente") and ente_codice and dati.get("ente") != ente_codice:
        raise mcp_client.ErroreMcp(f"il server risponde per l'ente «{dati.get('ente')}», non per «{ente_codice}»")
    passaggi = []
    for p in dati.get("passaggi") or []:
        n = C.normalizza_passaggio(p)
        if n is not None:
            n["server"] = server.nome
            passaggi.append(n)
    return passaggi, nome


async def cerca(db, *, ente_id: str, domanda: str, quanti: int, settings, utente: str | None = None,
                http: httpx.AsyncClient | None = None) -> Esito:  # fmt: skip
    """Passaggi degli archivi del RAG pertinenti alla domanda, dal più pertinente (al più `quanti`)."""
    esito = Esito()
    servizi = await server_rag(db)
    if not servizi:
        return esito
    ente_codice = await db.scalar(select(Ente.codice).where(Ente.id == ente_id)) or ""
    argomenti = {"domanda": domanda[: C.MAX_DOMANDA], "quanti": max(1, min(C.MAX_PASSAGGI, int(quanti or 8)))}
    for server in servizi:
        decisione = await riservatezza.consenti_uscita(
            riservatezza.Destinazione(nome=f"Server MCP {server.nome}", tipo=riservatezza.MCP, url=server.url,
                                      interna=server.esterno is False),
            domanda, ente=ente_id, sessione=db,
            contesto=riservatezza.ContestoUscita(contesto="assistente, RAG degli archivi", utente=utente))  # fmt: skip
        if not decisione.consentita:
            esito.avvisi.append(f"Domanda non inviata al RAG «{server.nome}»: {decisione.motivo}")
            continue
        try:
            passaggi, nome = await _chiama(db, server, settings, ente_id, ente_codice, argomenti, http or _HTTP)
        except Exception as e:  # noqa: BLE001 - qualunque errore del server: avviso, si risponde senza
            log.warning("RAG degli archivi %s: %r", server.codice, e)
            esito.avvisi.append(f"Il RAG «{server.nome}» non ha dato passaggi degli archivi ({str(e)[:300] or type(e).__name__}).")
            continue
        esito.passaggi += passaggi
        esito.server.append(nome)
    esito.passaggi.sort(key=lambda p: -(p.get("punteggio") or 0.0))
    esito.passaggi = esito.passaggi[: argomenti["quanti"]]
    return esito


def fonti_citabili(passaggi: list[dict[str, Any]]) -> dict[str, Any]:
    """Fonti delle citazioni (common/citazioni) dai passaggi degli archivi in forma di sessione: le frasi
    si verificano sui passaggi ricevuti. Il resto del documento non è nella sessione dei documenti: se la
    frase non è nei passaggi la citazione resta «non verificata» (o «documento non leggibile» se c'è una
    sessione e la lettura per id non riesce), mai «verificata» senza prova."""
    from common.citazioni import fonti_da_passaggi

    return fonti_da_passaggi(passaggi)


def forma_sessione(p: dict[str, Any]) -> dict[str, Any]:
    """Un passaggio degli archivi nella forma dei passaggi della sessione dei documenti (doc_id,
    file_name, parent_index da 0, content, headings), usata dal contesto e dalle citazioni; `doc_id`
    distinto da quelli della sessione."""
    return {
        "doc_id": f"{ORIGINE}:{p.get('archivio') or ''}:{p.get('documento_id') or p.get('documento')}",
        "file_name": p.get("documento") or "documento",
        "parent_index": max(0, int(p.get("sezione") or 1) - 1),
        "content": p.get("testo") or "",
        "headings": {str(i): t for i, t in enumerate(p.get("titoli") or [], 1)},
        "origine": ORIGINE,
        "archivio": p.get("archivio") or None,
        "server": p.get("server"),
        "url": p.get("url"),
    }
