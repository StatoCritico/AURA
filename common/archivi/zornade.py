"""Particelle catastali da Zornade (server MCP https://mcp.zornade.com/mcp, strumento
`zornade_parcel_search`), per Archivi → Popola da banche dati → Catasto (common/archivi/popola.py).

Il server e la chiave API (zrn_..., gratuita, 10.000 richieste/ora) si configurano in Archivi →
Server MCP (voce `zornade`, chiave cifrata con CHIAVE_CIFRATURA). I dati sono la cartografia
catastale dell'Agenzia delle Entrate (riuso libero con attribuzione) rielaborata da Zornade: comune,
foglio, particella, superficie geometrica e centroide; non ci sono subalterni, intestatari, rendite
o categorie (per quelli serve la visura SISTER). Verso Zornade escono solo comune, foglio e numero
di particella.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from common import mcp_client
from common.cifratura import decifra

CODICE_SERVER = "zornade"
STRUMENTO = "zornade_parcel_search"
LIMITE = 100  # massimo dello strumento
ATTRIBUZIONE = ("Fonte: Agenzia delle Entrate, cartografia catastale; dati elaborati da Zornade (zornade.com)")


def intestazioni(intestazione: str | None, segreto_cifrato: str | None, chiave_cifratura: str) -> dict[str, str]:
    """Intestazione di autenticazione del server (come Archivi → Server MCP)."""
    if not (segreto_cifrato and intestazione):
        return {}
    chiave = decifra(segreto_cifrato, chiave_cifratura, "La chiave del server MCP")
    if intestazione.lower() == "authorization" and not chiave.lower().startswith(("bearer ", "basic ")):
        chiave = f"Bearer {chiave}"
    return {intestazione: chiave}


async def chiama_strumento(url: str, nome: str, argomenti: dict[str, Any], intestazioni_http: dict[str, str] | None = None,
                           http: httpx.AsyncClient | None = None, timeout: float = 60.0) -> str:  # fmt: skip
    """Chiama uno strumento MCP e ne restituisce il testo (contenuti di tipo text uniti).
    Stretta di mano classica se il server la accetta, altrimenti richiesta diretta (server senza
    sessione come zornade, revisione 2026-07-28)."""
    proprio = http is None
    http = http or httpx.AsyncClient(timeout=timeout, follow_redirects=True)
    s = mcp_client._Sessione(http, url, intestazioni_http)
    try:
        try:
            init = await s.richiesta("initialize", {"protocolVersion": mcp_client.VERSIONE_PROTOCOLLO,
                                                    "capabilities": {}, "clientInfo": mcp_client.CLIENT})
            s.protocollo = init.get("protocolVersion") or mcp_client.VERSIONE_PROTOCOLLO
            await s.notifica("notifications/initialized")
        except mcp_client.ErroreMcp as e:
            if "Accesso negato" in str(e):
                raise
            s.sessione = s.protocollo = None
        ris = await s.richiesta("tools/call", {"name": nome, "arguments": argomenti})
        testo = "\n".join(c.get("text") or "" for c in ris.get("content") or [] if c.get("type") == "text")
        if ris.get("isError") or testo.startswith("ERROR"):
            raise mcp_client.ErroreMcp(f"{nome}: {testo[:300] or 'errore dello strumento'}")
        return testo
    except httpx.HTTPError as e:
        raise mcp_client.ErroreMcp(f"Server non raggiungibile: {e.__class__.__name__} {e}".strip()) from e
    finally:
        await s.chiudi()
        if proprio:
            await http.aclose()


def _valore(d: dict, *nomi: str) -> Any:
    for n in nomi:
        if n in d and d[n] not in (None, ""):
            return d[n]
    return None


def particelle(testo: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Particelle della risposta di `zornade_parcel_search` (JSON con `data` e `meta`): elenco di
    {fid, comune, codice_catastale, foglio, particella, sezione, area_m2, lat, lon} e `meta`."""
    try:
        corpo = json.loads(testo)
    except ValueError as e:
        raise mcp_client.ErroreMcp(f"Risposta di Zornade non leggibile: {testo[:200]}") from e
    meta = corpo.get("meta") if isinstance(corpo, dict) else {}
    dati = corpo
    if isinstance(corpo, dict):
        dati = _valore(corpo, "data", "parcels", "results", "items") or []
        if isinstance(dati, dict):
            dati = _valore(dati, "parcels", "results", "items") or [dati]
    elenco = []
    for p in dati if isinstance(dati, list) else []:
        if not isinstance(p, dict):
            continue
        comune = p.get("municipality") if isinstance(p.get("municipality"), dict) else {}
        catasto = p.get("cadastral") if isinstance(p.get("cadastral"), dict) else {}
        centro = _valore(p, "centroid", "center") or {}
        if isinstance(centro, dict) and "coordinates" in centro:
            centro = {"lon": centro["coordinates"][0], "lat": centro["coordinates"][1]}
        foglio = _valore(p, "foglio", "sheet") or _valore(catasto, "foglio", "sheet")
        numero = _valore(p, "label", "particella", "parcel", "number") or _valore(catasto, "label", "particella")
        if foglio is None or numero is None:
            continue
        area = _valore(p, "area_m2", "area", "superficie")
        elenco.append({
            "fid": _valore(p, "fid", "id"),
            "comune": _valore(comune, "name") or _valore(p, "comune", "municipality_name") or (
                p.get("municipality") if isinstance(p.get("municipality"), str) else None),
            "codice_catastale": _valore(comune, "code") or _valore(catasto, "municipality_code")
            or _valore(p, "municipality_code", "codice_comune"),
            "foglio": re.sub(r"^0+(?=\d)", "", str(foglio).strip()),
            "particella": str(numero).strip(),
            "sezione": _valore(p, "sezione", "section") or _valore(catasto, "sezione", "urban_section"),
            "area_m2": float(area) if isinstance(area, (int, float)) or (isinstance(area, str) and re.fullmatch(r"[\d.]+", area)) else None,
            "lat": _valore(centro, "lat", "latitude") if isinstance(centro, dict) else None,
            "lon": _valore(centro, "lon", "lng", "longitude") if isinstance(centro, dict) else None,
        })  # fmt: skip
    return elenco, meta if isinstance(meta, dict) else {}


async def cerca(url: str, intestazioni_http: dict[str, str], comune: str, foglio: str, particella: str | None = None,
                sezione: str | None = None, http: httpx.AsyncClient | None = None) -> tuple[list[dict], dict]:  # fmt: skip
    argomenti: dict[str, Any] = {"comune": comune, "foglio": str(foglio), "limit": LIMITE}
    if particella:
        argomenti["label"] = str(particella)
    if sezione:
        argomenti["sezione"] = str(sezione)
    return particelle(await chiama_strumento(url, STRUMENTO, argomenti, intestazioni_http, http=http))
