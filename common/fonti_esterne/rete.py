"""Richieste in uscita verso le fonti esterne: protezione SSRF (common/trasparenza/rete.py), tempo
massimo breve, un solo nuovo tentativo sugli errori di rete e sulle risposte 5xx/429."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any
from urllib.parse import urlencode

import httpx

from common.trasparenza import rete

log = logging.getLogger("common.fonti_esterne")

TIMEOUT = 8.0  # secondi per tentativo: la fonte può non essere raggiungibile da datitec
PAUSA = 0.5  # secondi prima del nuovo tentativo
MAX_BYTE = 5 * 1024 * 1024


class FonteNonRaggiunta(Exception):
    """La fonte non ha risposto (rete, tempo scaduto, errore del server, risposta illeggibile)."""

    def __init__(self, fonte: str, motivo: str):
        super().__init__(f"{fonte}: fonte non raggiunta ({motivo})")
        self.fonte, self.motivo = fonte, motivo


async def leggi_json(client: httpx.AsyncClient, fonte: str, url: str, parametri: dict[str, Any] | None = None,
                     *, timeout: float = TIMEOUT, accetta: str = "application/json") -> Any:
    """GET con parametri e risposta JSON; FonteNonRaggiunta se non riesce dopo due tentativi."""
    indirizzo = f"{url}?{urlencode(parametri)}" if parametri else url
    ultimo = "errore sconosciuto"
    for tentativo in (1, 2):
        try:
            r = await _scarica(client, indirizzo, timeout, accetta)
            if r.stato == 429 or r.stato >= 500:
                ultimo = f"HTTP {r.stato}"
            elif r.stato >= 400:
                raise FonteNonRaggiunta(fonte, f"HTTP {r.stato}")  # richiesta rifiutata: inutile riprovare
            else:
                try:
                    return json.loads(r.contenuto.decode("utf-8"))
                except (ValueError, UnicodeDecodeError) as e:
                    raise FonteNonRaggiunta(fonte, "risposta non in formato JSON") from e
        except rete.UrlNonConsentito as e:
            raise FonteNonRaggiunta(fonte, f"indirizzo non consentito: {e}") from e
        except httpx.TimeoutException:
            ultimo = f"nessuna risposta entro {timeout:g} s"
        except httpx.HTTPError as e:
            ultimo = f"{e.__class__.__name__}"
        log.info("%s: tentativo %d non riuscito (%s)", fonte, tentativo, ultimo)
        if tentativo == 1:
            await asyncio.sleep(PAUSA)
    raise FonteNonRaggiunta(fonte, ultimo)


async def _scarica(client: httpx.AsyncClient, url: str, timeout: float, accetta: str) -> rete.Scaricato:
    return await rete.scarica(client, url, timeout=timeout, max_byte=MAX_BYTE, intestazioni={"Accept": accetta})
