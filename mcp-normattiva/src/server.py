"""Server MCP Normattiva di AURA (Model Context Protocol, SDK ufficiale `mcp` 2.x).

Espone agli assistenti compatibili MCP (Claude Desktop/Code, l'assistente di AURA in futuro)
gli strumenti di strumenti.py, in sola lettura sulle API OpenData di Normattiva, con lo stesso
client della libreria normativa di AURA (common/normattiva).

Avvio:
    python server.py                       # stdio (client MCP locale)
    python server.py --http --port 8010    # Streamable HTTP su /mcp (servizio nel compose)

Variabili: NORMATTIVA_BASE_URL, NORMATTIVA_TIMEOUT, NORMATTIVA_TENTATIVI (come il resto di AURA),
MCP_HOST (predefinito 127.0.0.1; nel container 0.0.0.0). Nessuna autenticazione: va esposto solo
nella rete interna (nel compose non pubblica porte sull'host se non richiesto).
"""

from __future__ import annotations

import argparse
import os
from contextlib import asynccontextmanager
from typing import Any

from mcp.server.mcpserver import MCPServer

import strumenti
from common.config import get_settings
from common.normattiva import NormattivaClient

ISTRUZIONI = (
    "Strumenti in sola lettura su Normattiva (banca dati ufficiale della normativa statale italiana). "
    "Cita sempre la fonte restituita nel campo 'fonte'. Per il testo di un articolo indica la data di "
    "vigenza che interessa (es. la data di adozione dell'atto amministrativo). Le leggi regionali e gli "
    "atti degli enti non sono su Normattiva."
)

_client: NormattivaClient | None = None


def client() -> NormattivaClient:
    global _client
    if _client is None:
        s = get_settings()
        _client = NormattivaClient(base_url=s.normattiva_base_url, timeout=s.normattiva_timeout,
                                   tentativi=s.normattiva_tentativi)
    return _client


@asynccontextmanager
async def ciclo_di_vita(_server):
    try:
        yield {}
    finally:
        if _client is not None:
            await _client.close()


def crea_server() -> MCPServer:
    server = MCPServer(name="aura-normattiva", title="Normattiva (AURA)", instructions=ISTRUZIONI,
                       version="0.1.0", lifespan=ciclo_di_vita)

    @server.tool(description="Cerca atti normativi su Normattiva per parole (titolo e testo).")
    async def cerca_atti(testo: str, pagina: int = 1, per_pagina: int = 10, recenti: bool = True) -> dict[str, Any]:
        return await strumenti.cerca_atti(client(), testo, pagina, per_pagina, recenti)

    @server.tool(description=(
        "Testo di un articolo vigente a una data. Indicare la URN NIR (urn:nir:stato:decreto.legislativo:"
        "2023-03-31;36~art50) oppure tipo ('d.lgs.', 'legge', 'dpr'...), data (aaaa-mm-gg o aaaa), numero "
        "e articolo; vigenza aaaa-mm-gg (predefinita oggi)."))
    async def testo_articolo(urn: str | None = None, tipo: str | None = None, data: str | None = None,
                             numero: str | None = None, articolo: str | None = None,
                             vigenza: str | None = None) -> dict[str, Any]:
        return await strumenti.testo_articolo(client(), urn, tipo, data, numero, articolo, vigenza)

    @server.tool(description="Atti modificati su Normattiva tra due date (aaaa-mm-gg, al massimo 31 giorni).")
    async def atti_aggiornati(da: str, a: str | None = None) -> dict[str, Any]:
        return await strumenti.atti_aggiornati(client(), da, a)

    @server.tool(description=(
        "Citazione nella forma degli atti amministrativi (es. 'art. 50, comma 1, lett. b), del D.Lgs. "
        "31 marzo 2023, n. 36') e URN normalizzata, senza interrogare Normattiva."))
    def citazione(urn: str | None = None, tipo: str | None = None, data: str | None = None,
                  numero: str | None = None, articolo: str | None = None, comma: str | None = None,
                  lettera: str | None = None, estesa: bool = False) -> dict[str, Any]:
        return strumenti.citazione(urn, tipo, data, numero, articolo, comma, lettera, estesa)

    return server


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--http", action="store_true", help="Streamable HTTP invece di stdio")
    p.add_argument("--host", default=os.environ.get("MCP_HOST", "127.0.0.1"))
    p.add_argument("--port", type=int, default=int(os.environ.get("MCP_PORT", "8010")))
    args = p.parse_args()
    server = crea_server()
    if args.http:
        server.run("streamable-http", host=args.host, port=args.port)
    else:
        server.run("stdio")


if __name__ == "__main__":
    main()
