"""Gli strumenti del contratto (common/rag_archivi/contratto.py) eseguiti con un adattatore.

Li espone il servizio mcp-rag (mcp-rag/src/servizio.py). Sola lettura. `Ambito.archivi_ammessi` limita gli
archivi consultabili anche quando la chiave del RAG ne apre di più (RAG_MCP_ARCHIVI): un archivio fuori
elenco non si cerca, non si elenca e non si legge.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from common.mcp_server.protocollo import ErroreStrumento, FonteNonDisponibile
from common.rag_archivi import contratto as C
from common.rag_archivi.adattatori import Adattatore, ErroreRag, NonSupportato

MAX_TESTO = 30000


@dataclass
class Ambito:
    ente: str | None  # codice dell'ente servito (None: il server non lo dichiara)
    adattatore: Callable[[], Awaitable[Adattatore]]  # l'adattatore con la configurazione corrente
    archivi_ammessi: list[str] = field(default_factory=list)  # vuoto = tutti quelli della chiave
    passaggi_predefiniti: int = 8


async def _archivi(amb: Ambito, ad: Adattatore) -> list[dict[str, Any]]:
    tutti = await ad.archivi()
    if amb.archivi_ammessi:
        tutti = [a for a in tutti if a["codice"] in amb.archivi_ammessi]
    return tutti


def _errore(e: ErroreRag) -> ErroreStrumento:
    if isinstance(e, NonSupportato):
        return ErroreStrumento(str(e))
    if e.stato_http in (403, 404):
        return ErroreStrumento(str(e))
    return FonteNonDisponibile(f"RAG: {e}")


async def descrivi(amb: Ambito, _args: dict[str, Any]) -> dict[str, Any]:
    ad = await amb.adattatore()
    return C.base(amb.ente, adattatore=ad.nome, capacita=await ad.capacita(),
                  archivi_limitati=bool(amb.archivi_ammessi), strumenti=list(C.NOMI))  # fmt: skip


async def elenca_archivi(amb: Ambito, _args: dict[str, Any]) -> dict[str, Any]:
    ad = await amb.adattatore()
    return C.base(amb.ente, archivi=await _archivi(amb, ad))


async def cerca_passaggi(amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    ad = await amb.adattatore()
    consultabili = [a["codice"] for a in await _archivi(amb, ad)]
    chiesti = [a for a in args.get("archivi") or [] if a]
    if chiesti:
        fuori = [a for a in chiesti if a not in consultabili]
        if fuori:
            raise ErroreStrumento("Archivi non consultabili: " + ", ".join(fuori))
        archivi = chiesti
    else:
        archivi = consultabili
    quanti = max(1, min(C.MAX_PASSAGGI, int(args.get("quanti") or amb.passaggi_predefiniti)))
    passaggi = await ad.cerca(str(args["domanda"])[: C.MAX_DOMANDA], archivi=archivi, quanti=quanti,
                              sottoarchivi=args.get("sottoarchivi") or None, data_da=args.get("data_da"),
                              data_a=args.get("data_a"))  # fmt: skip
    return C.base(amb.ente, archivi=archivi, passaggi=passaggi[:quanti])


async def elenca_documenti(amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    ad = await amb.adattatore()
    archivio = str(args["archivio"])
    if archivio not in [a["codice"] for a in await _archivi(amb, ad)]:
        raise ErroreStrumento(f"Archivio non consultabile: {archivio}")
    dati = await ad.documenti(archivio, sottoarchivio=args.get("sottoarchivio"), pagina=int(args.get("pagina") or 1),
                              per_pagina=int(args.get("per_pagina") or 50))  # fmt: skip
    return C.base(amb.ente, archivio=archivio, **dati)


async def testo_documento(amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    ad = await amb.adattatore()
    archivio = str(args["archivio"])
    if archivio not in [a["codice"] for a in await _archivi(amb, ad)]:
        raise ErroreStrumento(f"Archivio non consultabile: {archivio}")
    d = await ad.testo(archivio, str(args["documento_id"]))
    testo = str(d.get("testo") or "")
    da = max(0, int(args.get("da") or 0))
    massimo = int(args.get("max_caratteri") or MAX_TESTO)
    parte = testo[da: da + massimo]
    return C.base(amb.ente, archivio=archivio, documento_id=d.get("id"), documento=d.get("nome"),
                  sottoarchivio=d.get("sottoarchivio"), metadati=d.get("metadati") or {}, testo=parte,
                  da=da, caratteri_totali=len(testo),
                  continua_da=da + len(parte) if da + len(parte) < len(testo) else None)  # fmt: skip


FUNZIONI: dict[str, Callable[[Ambito, dict[str, Any]], Awaitable[dict[str, Any]]]] = {
    C.DESCRIVI: descrivi,
    C.ELENCA_ARCHIVI: elenca_archivi,
    C.CERCA_PASSAGGI: cerca_passaggi,
    C.ELENCA_DOCUMENTI: elenca_documenti,
    C.TESTO_DOCUMENTO: testo_documento,
}


async def esegui(amb: Ambito, nome: str, args: dict[str, Any]) -> dict[str, Any]:
    funzione = FUNZIONI.get(nome)
    if funzione is None:
        raise ErroreStrumento(f"Strumento sconosciuto: {nome}")
    try:
        return await funzione(amb, args or {})
    except ErroreRag as e:
        raise _errore(e) from e
    except ValueError as e:  # configurazione dell'adattatore incompleta
        raise FonteNonDisponibile(str(e)) from e
