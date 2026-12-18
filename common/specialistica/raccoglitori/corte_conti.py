"""Sentenze della Corte dei conti, best effort.

Il sito (pagina «Documenti», https://www.corteconti.it/HOME/Documenti) carica i risultati con una
ricerca JSON:

    POST https://www.corteconti.it/DesktopModules/CdcWebApi/API/document/Search
    {"Filters": [{"PropertyName", "Operation", "Value", "Predicate"}...],
     "ResultParams": {"PageNumber", "PageSize", "RowCount", "SortFieldTypes": [{"SortField": "DataElemento", "SortType": "Desc"}]},
     "Settings": <campo nascosto HF_Settings della pagina>, "IdModulo": <campo nascosto HF_IdModulo>}

Il raccoglitore legge la pagina per i due campi nascosti e per il valore dell'opzione «Sentenze»
(nel menu in cui compare: area tematica, tipo o categoria), poi cerca per ogni parola chiave
(Titolo o DescrizioneBreve che la contengono) le sentenze dalla data dell'ultimo giro. Il
dettaglio di un documento è https://www.corteconti.it/HOME/Documenti/DettaglioDocumenti?Id=<id>.

Limiti (esame del 10/12/2026): la ricerca è protetta da un sistema anti-automazione (Akamai) che
può rispondere 403 alle richieste fuori dal browser. AURA si presenta per quello che è (nessun
aggiramento della protezione): in quel caso l'errore si registra e il giro prosegue; se serve,
chiedere alla Corte dei conti un accesso per l'ente. Il formato della risposta non è documentato: si leggono gli elenchi con i campi Titolo,
DataElemento e Id (o Url).
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

from common.specialistica.raccoglitori import Contesto, Novita, scarica

PAGINA = "https://www.corteconti.it/HOME/Documenti"
RICERCA = "https://www.corteconti.it/DesktopModules/CdcWebApi/API/document/Search"
DETTAGLIO = "https://www.corteconti.it/HOME/Documenti/DettaglioDocumenti?Id="
PROPRIETA = {"selArea": "AreaTematica", "selTipo": "Tipo", "selCategoria": "Categoria", "selMateria": "Materia"}
GIORNI_INIZIALI = 30


def leggi_pagina(html: str) -> tuple[str, str, tuple[str, str] | None]:
    """Settings, IdModulo e (proprietà, valore) dell'opzione «Sentenze»."""
    def nascosto(nome: str) -> str:
        m = re.search(r'id="[^"]*' + nome + r'"[^>]*value="([^"]*)"', html) or re.search(
            r'value="([^"]*)"[^>]*id="[^"]*' + nome + '"', html)  # fmt: skip
        if not m:
            raise ValueError(f"pagina dei documenti cambiata: manca {nome}")
        return m.group(1)

    sentenze = None
    for m in re.finditer(r'<select[^>]*id="(sel[A-Za-z]+)"(.*?)</select>', html, re.S):
        o = re.search(r'<option value="([0-9a-f-]{36})"[^>]*label="Sentenze"', m.group(2))
        if o and m.group(1) in PROPRIETA:
            sentenze = (PROPRIETA[m.group(1)], o.group(1))
            break
    return nascosto("HF_Settings"), nascosto("HF_IdModulo"), sentenze


def _elementi(dati) -> list[dict]:
    """Gli elementi della risposta, ovunque sia l'elenco (Items, Data, Result...)."""
    if isinstance(dati, list):
        return [x for x in dati if isinstance(x, dict)]
    if isinstance(dati, dict):
        for v in dati.values():
            if isinstance(v, list) and v and isinstance(v[0], dict) and any("Titolo" in x or "titolo" in x for x in v):
                return v
        for v in dati.values():
            if isinstance(v, (dict, list)) and (trovati := _elementi(v)):
                return trovati
    return []


def _campo(x: dict, *nomi: str):
    for n in nomi:
        for k, v in x.items():
            if k.lower() == n.lower() and v:
                return v
    return None


async def raccogli(ctx: Contesto) -> list[Novita]:
    pagina = await scarica(ctx, PAGINA)
    if pagina.stato >= 400:
        raise ValueError(f"pagina dei documenti: HTTP {pagina.stato}")
    settings, modulo, sentenze = leggi_pagina(pagina.testo())
    dal = ctx.stato.get("dal") or (date.today() - timedelta(days=GIORNI_INIZIALI)).isoformat()
    novita: list[Novita] = []
    for parola in ctx.parole_chiave or [""]:
        filtri = [{"PropertyName": "DataElemento", "Operation": "GreaterThanOrEqual", "Value": f"{dal}T00:00:00Z",
                   "Predicate": "And"}]  # fmt: skip
        if sentenze:
            filtri.append({"PropertyName": sentenze[0], "Operation": "Equals", "Value": sentenze[1], "Predicate": "And"})
        if parola:
            filtri += [{"PropertyName": "Titolo", "Operation": "Contains", "Value": parola, "Predicate": "And"},
                       {"PropertyName": "DescrizioneBreve", "Operation": "Contains", "Value": parola, "Predicate": "Or"}]  # fmt: skip
        corpo = {"Filters": filtri, "Settings": settings, "IdModulo": modulo,
                 "ResultParams": {"PageNumber": 1, "PageSize": 20, "RowCount": 0,
                                  "SortFieldTypes": [{"SortField": "DataElemento", "SortType": "Desc"}]}}  # fmt: skip
        r = await ctx.http.post(RICERCA, content=json.dumps(corpo), timeout=30,
                                headers={"Content-Type": "application/json; charset=utf-8",
                                         "Accept": "application/json",
                                         "User-Agent": "AURA-assistente-specialistico/1.0 (+ufficio tecnico)"})  # fmt: skip
        if r.status_code >= 400:
            raise ValueError(f"ricerca dei documenti: HTTP {r.status_code}"
                             + (" (protezione anti-automazione del sito)" if r.status_code == 403 else ""))  # fmt: skip
        for x in _elementi(r.json()):
            titolo = str(_campo(x, "Titolo", "Title") or "").strip()
            ident = _campo(x, "Id", "IdElemento")
            url = _campo(x, "Url", "Link", "UrlDettaglio") or (f"{DETTAGLIO}{ident}" if ident else None)
            if not titolo or not url:
                continue
            url = url if str(url).startswith("http") else f"https://www.corteconti.it{url}"
            if url in ctx.url_noti or any(n.url == url for n in novita):
                continue
            data = str(_campo(x, "DataElemento", "Data") or "")[:10] or None
            descrizione = str(_campo(x, "DescrizioneBreve", "Descrizione") or "")
            parole = ctx.corrisponde(titolo, descrizione) or ([parola] if parola else [])
            novita.append(Novita("corte_conti", "sentenza_corte_conti", f"Corte dei conti – {titolo}"[:480], url,
                                 descrizione[:1000] or titolo, data, parole))  # fmt: skip
        if len(novita) >= ctx.max_novita:
            break
    ctx.stato["dal"] = date.today().isoformat()
    return novita[: ctx.max_novita]
