"""Strumenti del server MCP Normattiva di AURA, sul client di common/normattiva.

Funzioni pure (ricevono il client): così si provano senza l'SDK MCP e senza rete. Il server
(server.py) le registra come tool. Tutte in sola lettura, verso le API OpenData di Normattiva
(https://api.normattiva.it), le stesse usate da AURA per la libreria normativa e dal job
normattiva-sync: nessun dato dell'ente esce, si inviano solo le parole cercate e le URN.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from common.normattiva import (
    ATTRIBUZIONE,
    AttoNonTrovato,
    NormattivaClient,
    RisultatoAmbiguo,
    TestoArticolo,
    Urn,
    testo_principale,
)
from common.normattiva.citazioni import citazione_atto, citazione_riferimento

URL_NORMATTIVA = "https://www.normattiva.it/uri-res/N2Ls?"
MAX_RISULTATI = 50
MAX_GIORNI_AGGIORNATI = 31


def url_normattiva(urn: Urn | str) -> str:
    return URL_NORMATTIVA + str(urn)


def urn_da_parametri(
    urn: str | None = None,
    tipo: str | None = None,
    data: str | None = None,
    numero: str | None = None,
    articolo: str | None = None,
) -> Urn:
    """URN dall'indicazione diretta (`urn:nir:stato:decreto.legislativo:2023-03-31;36~art50`) o
    da tipo ("d.lgs.", "legge", "dpr"...), data (aaaa-mm-gg o aaaa) e numero, più l'articolo."""
    if urn:
        u = Urn.parse(urn)
    elif tipo and data and numero:
        u = Urn.per_tipo(tipo, data, numero)
    else:
        raise ValueError("Indicare la URN, oppure tipo, data e numero dell'atto")
    if articolo:
        u = u.con_articolo(articolo)
    return u


def _metadati_atto(a: dict[str, Any]) -> dict[str, Any]:
    u = Urn.da_metadati(a)
    titolo = next((a[k] for k in ("titoloAtto", "titolo", "descrizioneAtto", "descrizione") if a.get(k)), None)
    return {
        "urn": str(u) if u else None,
        "citazione": citazione_atto(u) if u else None,
        "tipo": a.get("denominazioneAtto"),
        "numero": a.get("numeroProvvedimento"),
        "data": (u.data if u else None),
        "titolo": " ".join(str(titolo).split()) if titolo else None,
        "data_gu": a.get("dataGU"),
        "url": url_normattiva(u) if u else None,
    }


async def cerca_atti(client: NormattivaClient, testo: str, pagina: int = 1, per_pagina: int = 10,
                     recenti: bool = True) -> dict[str, Any]:
    """Ricerca semplice per parole nei titoli e nei testi degli atti."""
    if not testo or not testo.strip():
        raise ValueError("Indicare il testo da cercare")
    per_pagina = max(1, min(per_pagina, MAX_RISULTATI))
    risposta = await client.ricerca(testo.strip(), pagina=max(1, pagina), per_pagina=per_pagina, recenti=recenti)
    atti = [_metadati_atto(a) for a in (risposta or {}).get("listaAtti") or []]
    return {"testo": testo, "pagina": pagina, "atti": atti, "fonte": ATTRIBUZIONE}


def _articolo(t: TestoArticolo, u: Urn) -> dict[str, Any]:
    art = t.articolo
    return {
        "urn": t.urn,
        "citazione": citazione_riferimento(u.atto, u.articolo or art.numero or "") if u.articolo else citazione_atto(u),
        "titolo_atto": t.titolo_atto,
        "rubrica": art.rubrica,
        "vigente_dal": t.vigenza_inizio.isoformat() if t.vigenza_inizio else None,
        "vigente_fino_al": t.vigenza_fine.isoformat() if t.vigenza_fine else None,
        "commi": [{"numero": c.numero, "testo": c.testo} for c in art.commi],
        "testo": art.testo(),
        "url": url_normattiva(u.atto + (f"~art{u.articolo}" if u.articolo else "")),
        "fonte": ATTRIBUZIONE,
    }


async def testo_articolo(client: NormattivaClient, urn: str | None = None, tipo: str | None = None,
                         data: str | None = None, numero: str | None = None, articolo: str | None = None,
                         vigenza: str | None = None) -> dict[str, Any]:
    """Testo di un articolo vigente alla data indicata (aaaa-mm-gg; predefinita oggi)."""
    u = urn_da_parametri(urn, tipo, data, numero, articolo)
    if not u.articolo:
        raise ValueError("Indicare l'articolo (es. articolo='50' o '~art50' nella URN)")
    giorno = date.fromisoformat(vigenza) if vigenza else None
    try:
        t = await client.articolo(u, vigenza=giorno)
    except RisultatoAmbiguo as e:
        principale = testo_principale(e)
        if principale is None:
            return {"urn": str(u), "ambiguo": True,
                    "candidati": [{"titolo_atto": c.titolo_atto, "sottotitolo": c.sottotitolo} for c in e.candidati],
                    "fonte": ATTRIBUZIONE}
        t = principale
    except AttoNonTrovato:
        return {"urn": str(u), "trovato": False, "fonte": ATTRIBUZIONE}
    return _articolo(t, u)


async def atti_aggiornati(client: NormattivaClient, da: str, a: str | None = None) -> dict[str, Any]:
    """Atti modificati su Normattiva nell'intervallo (date aaaa-mm-gg, al massimo 31 giorni)."""
    inizio = datetime.fromisoformat(da)
    fine = datetime.fromisoformat(a) if a else datetime.now().replace(microsecond=0)
    if fine < inizio:
        raise ValueError("La data finale precede quella iniziale")
    if fine - inizio > timedelta(days=MAX_GIORNI_AGGIORNATI):
        raise ValueError(f"Intervallo troppo ampio: al massimo {MAX_GIORNI_AGGIORNATI} giorni")
    atti = [_metadati_atto(x) for x in await client.atti_aggiornati(inizio, fine)]
    return {"da": inizio.isoformat(), "a": fine.isoformat(), "atti": atti, "fonte": ATTRIBUZIONE}


def citazione(urn: str | None = None, tipo: str | None = None, data: str | None = None,
              numero: str | None = None, articolo: str | None = None, comma: str | None = None,
              lettera: str | None = None, estesa: bool = False) -> dict[str, Any]:
    """Citazione nella forma degli atti amministrativi e URN normalizzata (senza rete)."""
    u = urn_da_parametri(urn, tipo, data, numero, articolo)
    if u.articolo:
        testo = citazione_riferimento(u.atto, u.articolo, comma, lettera, abbreviata=not estesa)
    else:
        testo = citazione_atto(u, abbreviata=not estesa)
    return {"urn": str(u), "citazione": testo, "url": url_normattiva(u)}
