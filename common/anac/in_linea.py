"""Verifica in linea di un CIG con il servizio pubblico di ANAC (nessuna chiave):

    GET https://api.anticorruzione.it/apicig/1.0.0/getSmartCig/<CIG>

Vale anche per i CIG ordinari, nonostante il nome. Rispetto agli open data ha i micro-affidamenti (schede AD5), che
nei file quasi mancano, e i nomi di RUP e DEC. Provato il 22/12/2026 su CIG di ogni tipo: di solito da 2 a 8 secondi, a volte
oltre 40.
`codice_risposta` vale OK o NOKSN, ma i dati ci sono in entrambi i casi: conta la presenza di `bando`.
I codici fiscali delle persone (incaricati) si scartano qui e non arrivano a nessuno.
"""

from __future__ import annotations

import os
from typing import Any

import httpx

from common import rete
from common.contratti.cig import normalizza

URL = os.environ.get("ANAC_URL_CIG") or "https://api.anticorruzione.it/apicig/1.0.0/getSmartCig/"
MAX_BYTE = 2 * 1024 * 1024


class NonRaggiungibile(Exception):
    pass


def leggi(dati: dict[str, Any]) -> dict[str, Any] | None:
    """Risposta di ANAC nei nomi della copia locale; None se il CIG non c'è."""
    b = dati.get("bando") or {}
    if not b.get("CIG"):
        return None
    sa, p = dati.get("stazione_appaltante") or {}, dati.get("pubblicazioni") or {}
    risultato = {
        "cig": b["CIG"], "tipo": b.get("TIPO_CIG"), "oggetto": b.get("OGGETTO_LOTTO") or b.get("OGGETTO_GARA"),
        "natura": b.get("OGGETTO_PRINCIPALE_CONTRATTO"), "importo": b.get("IMPORTO_LOTTO"),
        "importo_sicurezza": b.get("IMPORTO_SICUREZZA"), "procedura": b.get("TIPO_SCELTA_CONTRAENTE"),
        "stato": b.get("STATO"), "esito": b.get("ESITO"), "numero_gara": str(b.get("NUMERO_GARA") or "").strip() or None,
        "cig_accordo_quadro": b.get("CIG_ACCORDO_QUADRO"),
        "cpv": [{"codice": c.get("COD_CPV"), "descrizione": c.get("DESCRIZIONE_CPV"), "prevalente": c.get("FLAG_PREVALENTE") == 1}
                for c in b.get("CPV") or [] if not str(c.get("COD_CPV") or "").startswith("99999999")],
        "pnrr": bool(b["FLAG_PNRR_PNC"]) if b.get("FLAG_PNRR_PNC") is not None else None,
        "data_pubblicazione": p.get("DATA_PUBBLICAZIONE") or p.get("DATA_CREAZIONE"),
        "stazione_appaltante": sa.get("DENOMINAZIONE_AMMINISTRAZIONE_APPALTANTE"),
        "cf_stazione_appaltante": sa.get("CF_AMMINISTRAZIONE_APPALTANTE"), "centro_costo": sa.get("DENOMINAZIONE_CENTRO_COSTO"),
        "incaricati": [{"ruolo": i.get("DESCRIZIONE_RUOLO") or i.get("COD_RUOLO"),
                        "nome": " ".join(x for x in (i.get("NOME"), i.get("COGNOME")) if x)}
                       for i in dati.get("incaricati") or []],
    }  # fmt: skip
    return {k: v for k, v in risultato.items() if v not in (None, "", [])}


async def cerca(cig: str, http: httpx.AsyncClient | None = None) -> dict[str, Any] | None:
    codice = normalizza(cig)
    proprio = http is None
    http = http or httpx.AsyncClient(timeout=45)
    try:
        async with rete.flusso(http, URL + codice, intestazioni={"User-Agent": "AURA (verifica CIG)"}) as r:
            if r.status_code == 404:
                return None
            if r.status_code >= 400:
                raise NonRaggiungibile(f"HTTP {r.status_code}")
            corpo = b""
            async for pezzo in r.aiter_bytes():
                corpo += pezzo
                if len(corpo) > MAX_BYTE:
                    raise NonRaggiungibile("risposta troppo grande")
        return leggi(httpx.Response(200, content=corpo).json())
    except (httpx.HTTPError, ValueError) as e:  # ValueError: JSON non valido o indirizzo rifiutato da rete.py
        raise NonRaggiungibile(str(e) or type(e).__name__) from e
    finally:
        if proprio:
            await http.aclose()
