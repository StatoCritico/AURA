"""Regole applicative e tecniche del GSE, best effort.

Il GSE pubblica regole e procedure come file sotto https://www.gse.it/documenti_site/... collegati
dalle pagine dei servizi (https://www.gse.it/servizi-per-te/...). Il raccoglitore legge le pagine
indicate (SPECIALISTICA_GSE_PAGINE, o quelle predefinite qui sotto) e i collegamenti ai documenti;
un documento non ancora visto il cui nome o testo del collegamento contiene una parola chiave è una
novità. La prima lettura di una pagina fa solo da riferimento (nessuna novità: tutto sarebbe
«nuovo»).

Limiti (esame del 10/12/2026): il sito del GSE rifiuta spesso le richieste automatiche (HTTP 403):
l'errore si registra e il giro prosegue. Le pagine predefinite vanno verificate quando cambia il
sito.
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urljoin

from bs4 import BeautifulSoup

from common.specialistica.raccoglitori import Contesto, Novita, scarica

PAGINE = (
    "https://www.gse.it/servizi-per-te/efficienza-energetica/conto-termico",
    "https://www.gse.it/servizi-per-te/autoconsumo/gruppi-di-autoconsumatori-e-comunita-di-energia-rinnovabile",
    "https://www.gse.it/servizi-per-te/efficienza-energetica/certificati-bianchi",
    "https://www.gse.it/servizi-per-te/fotovoltaico/ritiro-dedicato",
)
DOCUMENTO = re.compile(r"\.(pdf|docx?|xlsx?|zip)(\?|$)|/documenti_site/", re.I)
MAX_VISTI = 500


def pagine(impostazioni) -> list[str]:
    testo = getattr(impostazioni, "specialistica_gse_pagine", "") or ""
    scelte = [p.strip() for p in testo.split(",") if p.strip()]
    return scelte or list(PAGINE)


def collegamenti(html: str, base: str) -> list[tuple[str, str]]:
    """(url, testo) dei collegamenti a documenti della pagina."""
    soup = BeautifulSoup(html, "html.parser")
    uscita, visti = [], set()
    for a in soup.find_all("a", href=True):
        url = urljoin(base, a["href"].strip())
        if not url.startswith("http") or not DOCUMENTO.search(url) or url in visti:
            continue
        visti.add(url)
        testo = " ".join(a.get_text(" ").split()) or unquote(url.rsplit("/", 1)[-1])
        uscita.append((url, testo))
    return uscita


async def raccogli(ctx: Contesto) -> list[Novita]:
    novita: list[Novita] = []
    errori: list[str] = []
    viste = ctx.stato.setdefault("pagine", {})
    for pagina in pagine(ctx.impostazioni):
        try:
            r = await scarica(ctx, pagina)
            if r.stato >= 400:
                raise ValueError(f"HTTP {r.stato}")
        except Exception as e:  # noqa: BLE001 - una pagina non blocca le altre
            errori.append(f"{pagina}: {e or type(e).__name__}")
            continue
        documenti = collegamenti(r.testo(), r.url)
        prima_volta = pagina not in viste
        gia = set(viste.get(pagina) or [])
        for url, testo in documenti:
            if prima_volta or url in gia or url in ctx.url_noti:
                continue
            parole = ctx.corrisponde(testo, unquote(url))
            if ctx.parole_chiave and not parole:
                continue
            novita.append(Novita("gse_regole_tecniche", "regola_tecnica_gse", f"GSE – {testo}"[:480], url, testo,
                                 None, parole))  # fmt: skip
        viste[pagina] = [u for u, _ in documenti][:MAX_VISTI]
    if errori and len(errori) == len(pagine(ctx.impostazioni)):
        raise ValueError("nessuna pagina del GSE letta: " + "; ".join(errori)[:500])
    if errori:
        ctx.stato["ultimi_errori"] = errori
    return novita[: ctx.max_novita]
