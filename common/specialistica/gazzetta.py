"""Testo degli atti dalla Gazzetta Ufficiale (Serie generale e 3a Serie speciale «Regioni») a partire dal collegamento ELI (22/12/2026).

La pagina `https://www.gazzettaufficiale.it/eli/id/AAAA/MM/GG/CODICE/sg` è una cornice: il testo sta in
riquadri caricati a parte, quindi scaricandola si leggeva solo il menu. Qui si legge l'indice degli articoli
(`caricaAlberoArticoli`) e poi ogni articolo e allegato, con una pausa tra le richieste. Serve per gli atti
che Normattiva non pubblica, di norma i decreti ministeriali senza numero (Codice di prevenzione incendi,
NTC 2018...). È il testo **originario**, com'è stato pubblicato: le modifiche successive non ci sono.
Gli allegati pubblicati «in formato grafico» non hanno testo: il passaggio lo dice."""

from __future__ import annotations

import asyncio
import html
import re
from collections.abc import Awaitable, Callable
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

SITO = "https://www.gazzettaufficiale.it"
_ELI = re.compile(r"^https?://(?:www\.)?gazzettaufficiale\.it/eli/id/(\d{4})/(\d{2})/(\d{2})/([0-9A-Z]+)/(sg|s3)/?$", re.I)
_ARTICOLO = re.compile(r'href="(/atto/(?:serie_generale|regioni)/caricaArticolo\?[^"]+)"')
SERIE = {"sg": "serie_generale", "s3": "regioni"}
_UNICO = re.compile(r'src="(/atto/(?:serie_generale|regioni)/caricaArticoloDefault/[^"]+)"')
MAX_PARTI = 400
SENZA_TESTO = "Parte di provvedimento in formato grafico"


def atto_da_url(url: str | None) -> tuple[str, str, str] | None:
    """(data della Gazzetta aaaa-mm-gg, codice redazionale, serie) dal collegamento ELI."""
    m = _ELI.match((url or "").strip())
    return (f"{m[1]}-{m[2]}-{m[3]}", m[4].upper(), SERIE[m[5].lower()]) if m else None


def url_indice(data: str, codice: str, serie: str = "serie_generale") -> str:
    return (f"{SITO}/atto/{serie}/caricaAlberoArticoli/originario"
            f"?atto.dataPubblicazioneGazzetta={data}&atto.codiceRedazionale={codice}")  # fmt: skip


def parti(indice: str) -> list[str]:
    """Indirizzi degli articoli e degli allegati, nell'ordine dell'indice e senza doppioni."""
    uscita: list[str] = []
    for percorso in _ARTICOLO.findall(indice):
        url = SITO + html.unescape(percorso).split("#", 1)[0]
        if url not in uscita:
            uscita.append(url)
    return uscita[:MAX_PARTI]


def testo_parte(pagina: str, url: str) -> str:
    """Testo di un articolo: le righe del <pre> della Gazzetta riunite in paragrafi. Il numero si aggiunge se manca."""
    soup = BeautifulSoup(pagina, "html.parser")
    pre = soup.find_all("pre")
    grezzo = "\n".join(p.get_text() for p in pre) if pre else (soup.body or soup).get_text("\n")
    paragrafi: list[str] = []
    for riga in grezzo.replace("\r", "").replace("\xa0", " ").split("\n"):
        pulita = " ".join(riga.split())
        if not pulita:
            paragrafi.append("")
        elif paragrafi and paragrafi[-1] and not re.match(r"^\s{2,}\S", riga):
            paragrafi[-1] += f" {pulita}"  # la Gazzetta va a capo a riga fissa; un rientro apre un paragrafo
        else:
            paragrafi.append(pulita)
    testo = "\n\n".join(p for p in paragrafi if p)
    q = parse_qs(urlsplit(url).query)
    numero, allegato = (q.get("art.idArticolo") or [""])[0], (q.get("art.flagTipoArticolo") or ["0"])[0] != "0"
    if testo and numero and not allegato and not re.match(r"^Art\.?\s*\d", testo):
        testo = f"Art. {numero}\n\n{testo}"
    return testo


async def leggi(scarica: Callable[[str], Awaitable[str]], url: str, pausa: float = 0.3) -> str:
    """Testo dell'atto; `scarica(url)` restituisce la pagina (con la protezione di common/rete.py)."""
    atto = atto_da_url(url)
    if atto is None:
        raise ValueError(f"collegamento della Gazzetta non riconosciuto: {url}")
    indirizzi = parti(await scarica(url_indice(*atto)))
    if not indirizzi:  # circolari, comunicati e decreti brevi: nessun indice, un testo solo
        if m := _UNICO.search(await scarica(url)):
            indirizzi = [SITO + html.unescape(m[1])]
    if not indirizzi:
        raise ValueError("la Gazzetta Ufficiale non ha dato l'indice degli articoli")
    testi = []
    for u in indirizzi:
        if pausa:
            await asyncio.sleep(pausa)
        if t := testo_parte(await scarica(u), u):
            testi.append(t)
    return "\n\n".join(testi)
