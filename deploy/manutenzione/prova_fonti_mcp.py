"""Prova delle fonti esterne degli strumenti MCP di AURA (EUR-Lex, OpenGA) e, con una chiave, del server MCP
stesso (progettazione/aura_mcp.md, «Prove su datitec»). Sola lettura: nessuna scrittura nel database.

Va lanciata DENTRO il contenitore dell'API, per provare la stessa rete e la stessa protezione SSRF degli
strumenti:

    docker compose exec api python deploy/manutenzione/prova_fonti_mcp.py
    docker compose exec api python deploy/manutenzione/prova_fonti_mcp.py \
        --url http://api:8000/api/v1/mcp --chiave aura_mcp_...

Esito: 0 se tutte le prove riescono, 1 se una fonte non è raggiunta o il server MCP non risponde.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx  # noqa: E402

from common import mcp_client  # noqa: E402
from common.fonti_esterne import eurlex, openga  # noqa: E402
from common.fonti_esterne.rete import FonteNonRaggiunta  # noqa: E402


async def _prova(nome: str, coro) -> bool:
    inizio = time.perf_counter()
    try:
        esito = await coro
    except FonteNonRaggiunta as e:
        print(f"NO  {nome}: fonte non raggiunta ({e.motivo})")
        return False
    except mcp_client.ErroreMcp as e:
        print(f"NO  {nome}: {e}")
        return False
    durata = time.perf_counter() - inizio
    print(f"OK  {nome} ({durata:.1f} s): {esito}")
    return True


async def principale(url: str | None, chiave: str | None) -> int:
    async with httpx.AsyncClient() as c:
        async def atto():
            r = await eurlex.atto(c, "32016R0679")
            return f"trovato={r['trovato']}, titolo={((r.get('atto') or {}).get('titolo') or '')[:60]}…"

        async def cerca():
            r = await eurlex.cerca(c, "appalti pubblici", "direttiva", 3)
            return ", ".join(a["celex"] for a in r["atti"]) or "nessun risultato"

        async def ga():
            r = await openga.cerca(c, "appalto", 2025, "tar-emilia-romagna-bologna", 3)
            return f"{len(r['provvedimenti'])} provvedimenti; non raggiunte: {r['non_raggiunte'] or 'nessuna'}"

        risultati = [
            await _prova("EUR-Lex, atto 32016R0679", atto()),
            await _prova("EUR-Lex, ricerca «appalti pubblici» (direttive)", cerca()),
            await _prova("OpenGA, «appalto» al TAR Bologna nel 2025", ga()),
        ]
    if url:
        async def server():
            e = await mcp_client.prova(url, {"Authorization": f"Bearer {chiave}"} if chiave else None)
            return f"{e.server.get('name')} {e.server.get('version')}, {len(e.strumenti)} strumenti"

        risultati.append(await _prova(f"Server MCP {url}", server()))
    return 0 if all(risultati) else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--url", help="indirizzo del server MCP di AURA (es. http://api:8000/api/v1/mcp)")
    p.add_argument("--chiave", help="chiave personale per gli strumenti MCP (aura_mcp_...)")
    a = p.parse_args()
    sys.exit(asyncio.run(principale(a.url, a.chiave)))
