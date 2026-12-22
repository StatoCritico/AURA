"""Da dove l'assistente prende i passaggi delle fonti ufficiali: dal **server MCP** dell'assistente
specialistico configurato in Archivi → Server MCP (codice `specialistica`, servizio mcp-specialistica)
o, se il server è disattivato, non configurato o non risponde, dal **recupero interno** (stesse funzioni
di common/specialistica/strumenti.py, quindi lo stesso risultato) con un avviso nella risposta e nel log.

Strumenti chiamati: `cerca_fonti` sempre, `bandi_aperti` quando la domanda parla di bandi, contributi o
finanziamenti. Il server serve un solo ente: se risponde per un ente diverso da quello della domanda si
usa il recupero interno.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx
from sqlalchemy import select

from common import mcp_client, riservatezza, strumenti_mcp
from common.archivi.modelli import ServerMcp
from common.mcp_server.protocollo import ErroreStrumento
from common.models import Ente
from common.specialistica import strumenti

log = logging.getLogger("common.specialistica")

CODICE_SERVER = "specialistica"
MCP = "mcp"
LOCALE = "locale"
_HTTP: httpx.AsyncClient | None = None  # i test sostituiscono il client HTTP verso il server

_BANDI = re.compile(r"\b(band[oi]|contribut[oi]|finanziament[oi]|incentiv[oi]|agevolazion[ei]|avvis[oi] pubblic[oi]"
                    r"|fond[oi] (?:regional|europe|pnrr|fesr)|pnrr|fesr)", re.IGNORECASE)  # fmt: skip


def parla_di_bandi(domanda: str) -> bool:
    return bool(_BANDI.search(domanda or ""))


@dataclass
class Recupero:
    passaggi: list[dict[str, Any]] = field(default_factory=list)  # come cerca_fonti
    bandi: list[dict[str, Any]] = field(default_factory=list)  # come bandi_aperti
    via: str = LOCALE
    avvisi: list[str] = field(default_factory=list)
    server: str | None = None  # nome e versione del server MCP usato


async def _server(db) -> ServerMcp | None:
    try:
        return await db.scalar(select(ServerMcp).where(ServerMcp.codice == CODICE_SERVER))
    except Exception as e:  # noqa: BLE001 - tabella assente (migrazione 0066 non eseguita): recupero interno
        log.warning("Server MCP dell'assistente specialistico non leggibile: %r", e)
        await db.rollback()
        return None


async def _via_mcp(db, server: ServerMcp, settings, ente_id: str, ente_codice: str, chiamate: list[tuple[str, dict]],
                   http: httpx.AsyncClient | None) -> tuple[list[dict], str]:  # fmt: skip
    intestazioni = mcp_client.intestazioni(server.intestazione, server.segreto_cifrato,
                                           getattr(settings, "chiave_cifratura", "") or "")  # fmt: skip
    timeout = float(getattr(settings, "specialistica_mcp_timeout", 20.0) or 20.0)
    async with mcp_client.Connessione(server.url, intestazioni, http=http, timeout=timeout) as c:
        risultati = []
        for nome, argomenti in chiamate:
            # A5 (MikeOSS): niente strumenti classificati «scrittura» o disattivati, argomenti controllati
            if motivo := await strumenti_mcp.verifica_lettura(db, ente_id, server, nome, argomenti):
                raise mcp_client.ErroreMcp(motivo)
            dati = await c.chiama(nome, argomenti)
            if dati.get("ente") != ente_codice:
                raise mcp_client.ErroreMcp(f"il server risponde per l'ente «{dati.get('ente')}», non per «{ente_codice}»")
            risultati.append(dati)
        nome = " ".join(str(x) for x in (c.server.get("name"), c.server.get("version")) if x)
        return risultati, nome or server.nome


async def recupera(db, *, ente_id: str, argomento: str, domanda: str, regione: str | None, quanti: int, settings,
                   embedding=None, etichette: list[str] | None = None, oggi: date | None = None,
                   http: httpx.AsyncClient | None = None, sottoargomento: str | None = None) -> Recupero:  # fmt: skip
    """Passaggi delle fonti ufficiali (e bandi aperti se la domanda ne parla) per l'argomento."""
    args: dict[str, Any] = {"domanda": domanda[:2000], "argomento": argomento, "regione": regione or "nessuna",
                            "solo_vigenti": True, "quanti": max(1, min(30, int(quanti or 10)))}  # fmt: skip
    if etichette:
        args["etichette"] = list(etichette)
    if sottoargomento:
        args["sottoargomento"] = sottoargomento
    chiamate = [("cerca_fonti", args)]
    if parla_di_bandi(domanda):
        chiamate.append(("bandi_aperti", {"argomento": argomento, "regione": regione or "nessuna"}))
    ente_codice = await db.scalar(select(Ente.codice).where(Ente.id == ente_id)) or ""
    esito = Recupero()
    server = await _server(db)
    motivo: str | None = None
    if server is None:
        motivo = "non configurato in Archivi → Server MCP (migrazione 0112)"
    elif not server.attivo or not server.url:
        motivo = "disattivato in Archivi → Server MCP"
    else:
        decisione = await riservatezza.consenti_uscita(
            riservatezza.Destinazione(nome=f"Server MCP {server.nome}", tipo=riservatezza.MCP, url=server.url,
                                      interna=server.esterno is False),
            domanda, ente=ente_id, sessione=db,
            contesto=riservatezza.ContestoUscita(contesto="assistente specialistico"))  # fmt: skip
        if not decisione.consentita:
            motivo = f"domanda non inviata: {decisione.motivo}"
        else:
            try:
                risultati, esito.server = await _via_mcp(db, server, settings, ente_id, ente_codice, chiamate, http or _HTTP)
                esito.via = MCP
                esito.passaggi = list(risultati[0].get("passaggi") or [])
                if len(risultati) > 1:
                    esito.bandi = list(risultati[1].get("bandi") or [])
                return esito
            except Exception as e:  # noqa: BLE001 - qualunque errore del server: recupero interno
                motivo = f"non risponde ({str(e)[:300] or type(e).__name__})"
    log.warning("Assistente specialistico: server MCP %s; fonti dal recupero interno", motivo)
    esito.avvisi.append(f"Server MCP dell'assistente specialistico {motivo}: fonti ufficiali cercate con il "
                        "recupero interno.")  # fmt: skip
    amb = strumenti.Ambito(ente_id, ente_codice, embedding=embedding, oggi=oggi)
    for nome, argomenti in chiamate:
        try:
            dati = await strumenti.esegui(db, amb, nome, argomenti)
        except ErroreStrumento as e:
            log.info("Recupero interno %s: %s", nome, e)
            continue
        if nome == "cerca_fonti":
            esito.passaggi = list(dati.get("passaggi") or [])
        else:
            esito.bandi = list(dati.get("bandi") or [])
    return esito
