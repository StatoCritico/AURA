"""Server di distribuzione degli elenchi dell'assistente specialistico (da creare: formato in
progettazione/aura_specialistica.md).

    GET <url>/indice.json -> {"versione": "2026.12.1", "zip": "<url dello zip>", "sha256": "...", "note": "..."}

Lo zip ha la struttura di pacchetto/ con `pacchetto.yaml` (`tipo: specialistica`) e
`specialistica/*.yaml`. Ogni notte (e con «Controlla») AURA legge l'indice e, se la versione è più
recente di quella installata, la propone all'amministratore; non la applica mai da sola. Con
«Applica» lo zip si scarica, si controlla l'impronta SHA-256 e si importa come un pacchetto.
L'indirizzo lo configura l'amministratore (anche un server della rete interna): niente protezione
SSRF, come per i server MCP; si legge solo, non si invia nulla.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from common.specialistica import modelli as M

TIMEOUT = 30.0
MAX_ZIP = 20 * 1024 * 1024
MAX_INDICE = 256 * 1024


class ServerErrore(Exception):
    pass


@dataclass
class Indice:
    versione: str
    zip: str
    sha256: str | None = None
    note: str | None = None


def chiave_versione(v: str | None) -> tuple:
    """Versioni come 2026.12.1 confrontate per numeri (2026.12.10 > 2026.12.9)."""
    parti = re.split(r"[.\-_]", (v or "").strip())
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in parti if p)


def piu_recente(disponibile: str | None, installata: str | None) -> bool:
    if not disponibile:
        return False
    if not installata:
        return True
    return chiave_versione(disponibile) > chiave_versione(installata)


def indirizzo_indice(url: str) -> str:
    url = url.strip()
    return url if url.endswith(".json") else url.rstrip("/") + "/indice.json"


async def leggi_indice(http: httpx.AsyncClient, url: str) -> Indice:
    indirizzo = indirizzo_indice(url)
    try:
        r = await http.get(indirizzo, timeout=TIMEOUT, follow_redirects=True)
    except httpx.TimeoutException as e:
        raise ServerErrore("Il server di distribuzione non ha risposto in tempo") from e
    except httpx.HTTPError as e:
        raise ServerErrore(f"Server di distribuzione non raggiungibile: {type(e).__name__}") from e
    if r.status_code >= 400:
        raise ServerErrore(f"Il server di distribuzione ha risposto con l'errore HTTP {r.status_code}")
    if len(r.content) > MAX_INDICE:
        raise ServerErrore("indice.json troppo grande")
    try:
        dati = r.json()
        versione = str(dati["versione"]).strip()
        zip_url = urljoin(indirizzo, str(dati["zip"]).strip())
    except (ValueError, KeyError, TypeError) as e:
        raise ServerErrore("indice.json non valido: servono «versione» e «zip»") from e
    if not versione or not zip_url.startswith(("http://", "https://")):
        raise ServerErrore("indice.json non valido: versione o indirizzo dello zip mancanti")
    sha = str(dati.get("sha256") or "").strip().lower() or None
    if sha and not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ServerErrore("indice.json non valido: sha256 non è un'impronta SHA-256")
    return Indice(versione, zip_url, sha, (str(dati["note"])[:2000] if dati.get("note") else None))


async def controlla(http: httpx.AsyncClient, imp: M.SpecImpostazioni) -> dict:
    """Legge l'indice e aggiorna le impostazioni (senza commit); lo stato del server."""
    imp.server_ultimo_controllo = M.adesso()
    if not imp.server_url:
        imp.server_errore = None
        return stato(imp)
    try:
        indice = await leggi_indice(http, imp.server_url)
        imp.server_versione_disponibile = indice.versione
        imp.server_zip, imp.server_sha256, imp.server_note = indice.zip, indice.sha256, indice.note
        imp.server_errore = None
    except ServerErrore as e:
        imp.server_errore = str(e)
    return stato(imp)


def stato(imp: M.SpecImpostazioni | None) -> dict:
    if imp is None:
        return {"url": None, "ultimo_controllo": None, "versione_installata": None, "versione_disponibile": None,
                "aggiornamento_disponibile": False, "errore": None, "note": None}  # fmt: skip
    return {
        "url": imp.server_url,
        "ultimo_controllo": imp.server_ultimo_controllo.isoformat() if imp.server_ultimo_controllo else None,
        "versione_installata": imp.versione_installata,
        "versione_disponibile": imp.server_versione_disponibile,
        "aggiornamento_disponibile": bool(imp.server_url) and bool(imp.server_zip)
        and piu_recente(imp.server_versione_disponibile, imp.versione_installata),
        "errore": imp.server_errore,
        "note": imp.server_note,
    }


async def scarica_zip(http: httpx.AsyncClient, imp: M.SpecImpostazioni) -> bytes:
    """Lo zip della versione disponibile, con l'impronta controllata."""
    if not imp.server_zip:
        raise ServerErrore("Nessuna versione disponibile: controlla prima il server")
    try:
        async with http.stream("GET", imp.server_zip, timeout=TIMEOUT, follow_redirects=True) as r:
            if r.status_code >= 400:
                raise ServerErrore(f"Scaricamento dello zip non riuscito: HTTP {r.status_code}")
            dati = bytearray()
            async for blocco in r.aiter_bytes():
                dati.extend(blocco)
                if len(dati) > MAX_ZIP:
                    raise ServerErrore("Lo zip degli elenchi è troppo grande")
    except httpx.HTTPError as e:
        raise ServerErrore(f"Scaricamento dello zip non riuscito: {type(e).__name__}") from e
    if imp.server_sha256 and hashlib.sha256(dati).hexdigest() != imp.server_sha256:
        raise ServerErrore("L'impronta SHA-256 dello zip non corrisponde a quella di indice.json: non applicato")
    return bytes(dati)
