"""Atti della Regione Emilia-Romagna nel BURERT (Bollettino ufficiale), best effort.

Esame dell'11/12/2026 di https://bur.regione.emilia-romagna.it (Plone classico):

- la ricerca è un modulo `POST https://bur.regione.emilia-romagna.it/risultati` con i campi `key`
  (parole), `dal` e `al` (gg/mm/aaaa) e il pulsante `titolo=Cerca nel Titolo` (o `testo=Cerca nel
  Testo`);
- i risultati sono blocchi `div.risultati` con un collegamento `h3 a` alla pagina
  `dettaglio-inserzione?i=<id>` («n.323 del 11.12.2026 (Parte Seconda)»), l'oggetto in un `p` e
  la data di pubblicazione;
- la pagina dell'inserzione porta l'intestazione dell'atto, es. «DELIBERAZIONE DELLA GIUNTA
  REGIONALE 23 NOVEMBRE 2026, N. 2050».

Per ogni parola chiave degli elenchi si cercano nel titolo le inserzioni della Parte prima e della
Parte seconda pubblicate dall'ultimo giro (la prima volta negli ultimi GIORNI_INIZIALI giorni); si
apre la pagina dell'inserzione e si tengono solo gli atti della Regione riconosciuti
dall'intestazione (legge e regolamento regionale, deliberazione della Giunta o dell'Assemblea
legislativa, determinazione dirigenziale): gli avvisi di enti e privati (Parte terza, istanze,
autorizzazioni) restano fuori. Le novità sono norme regionali `da_verificare`.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from common.specialistica.raccoglitori import _MESI, UTENTE_AGENTE, Contesto, Novita, scarica

SITO = "https://bur.regione.emilia-romagna.it"
RICERCA = f"{SITO}/risultati"
REGIONE = "emilia_romagna"
GIORNI_INIZIALI = 30
MAX_DETTAGLI = 40
INIZIO = 400  # caratteri iniziali della pagina in cui cercare l'intestazione
PARTI = ("parte prima", "parte seconda")

_DATA = r"(\d{1,2})\s+([a-zA-Zàé]+)\s+(\d{4})\s*,?\s*n\.\s*([\w/.-]+)"
ATTI = (  # intestazione -> (tipo, sigla)
    (re.compile(r"LEGGE REGIONALE\s+" + _DATA, re.I), "legge_regionale", "L.R."),
    (re.compile(r"REGOLAMENTO REGIONALE\s+" + _DATA, re.I), "regolamento_regionale", "Reg. reg."),
    (re.compile(r"DELIBERAZIONE DELLA GIUNTA REGIONALE\s+" + _DATA, re.I), "dgr", "D.G.R."),
    (re.compile(r"DELIBERAZIONE DELL['’]ASSEMBLEA LEGISLATIVA\s+" + _DATA, re.I), "delibera_assemblea_legislativa",
     "Delibera dell'Assemblea legislativa"),
    (re.compile(r"DETERMINAZIONE (?:DIRIGENZIALE|DEL DIRIGENTE[^\n]*?)\s+" + _DATA, re.I), "determinazione_regionale",
     "Determinazione dirigenziale"),
)  # fmt: skip


def risultati(html: str, base: str = SITO) -> list[dict]:
    """[{url, numero (es. «n.323 del 11.12.2026 (Parte Seconda)»), oggetto, pubblicato}] della ricerca."""
    soup = BeautifulSoup(html, "html.parser")
    uscita = []
    for blocco in soup.select("div.risultati"):
        a = blocco.select_one("h3 a[href]")
        if a is None:
            continue
        paragrafi = [" ".join(p.get_text(" ").split()) for p in blocco.find_all("p")]
        oggetto = paragrafi[0] if paragrafi else ""
        pubblicato = None
        for p in paragrafi[1:]:
            if m := re.search(r"Pubblicato il\s+(\d{2})/(\d{2})/(\d{4})", p):
                pubblicato = f"{m[3]}-{m[2]}-{m[1]}"
        uscita.append({"url": urljoin(base, a["href"].strip()), "numero": " ".join(a.get_text(" ").split()),
                       "oggetto": oggetto, "pubblicato": pubblicato})  # fmt: skip
    return uscita


def intestazione(html: str) -> tuple[str, str, str | None] | None:
    """(tipo, estremi, data aaaa-mm-gg) dell'atto della Regione nella pagina dell'inserzione."""
    soup = BeautifulSoup(html, "html.parser")
    corpo = soup.find(id="content-core") or soup.find(id="content") or soup.body or soup
    # l'intestazione è in cima: nel testo dell'atto si citano altre leggi e delibere
    testo = " ".join(corpo.get_text(" ").split())[:INIZIO]
    trovati = [(m.start(), m, tipo, sigla) for regola, tipo, sigla in ATTI if (m := regola.search(testo))]
    if not trovati:
        return None
    _, m, tipo, sigla = min(trovati, key=lambda x: x[0])
    mese = _MESI.get(m[2].lower())
    data = f"{m[3]}-{mese:02d}-{int(m[1]):02d}" if mese else None
    return tipo, f"{sigla} {int(m[1])} {m[2].lower()} {m[3]}, n. {m[4].rstrip('.')}", data


async def raccogli(ctx: Contesto) -> list[Novita]:
    oggi = date.today()
    dal = date.fromisoformat(ctx.stato["dal"]) if ctx.stato.get("dal") else oggi - timedelta(days=GIORNI_INIZIALI)
    trovati: dict[str, dict] = {}
    for parola in ctx.parole_chiave or []:
        r = await ctx.http.post(RICERCA, timeout=30, headers={"User-Agent": UTENTE_AGENTE},
                                data={"key": parola, "dal": dal.strftime("%d/%m/%Y"), "al": oggi.strftime("%d/%m/%Y"),
                                      "titolo": "Cerca nel Titolo"})  # fmt: skip
        if r.status_code >= 400:
            raise ValueError(f"ricerca nel BURERT: HTTP {r.status_code}")
        for x in risultati(r.text):
            if any(p in x["numero"].lower() for p in PARTI) and x["url"] not in ctx.url_noti:
                trovati.setdefault(x["url"], x)
    novita: list[Novita] = []
    for url, x in list(trovati.items())[:MAX_DETTAGLI]:
        pagina = await scarica(ctx, url)
        if pagina.stato >= 400:
            continue
        atto = intestazione(pagina.testo())
        if atto is None:  # non è un atto della Regione (avvisi, istanze...)
            continue
        tipo, estremi, data = atto
        parole = ctx.corrisponde(x["oggetto"])
        novita.append(Novita("burert", tipo, f"{estremi} (Emilia-Romagna)", url, x["oggetto"] or None,
                             data or x["pubblicato"], parole, categoria="norma", regione=REGIONE, fonte="burert"))  # fmt: skip
        if len(novita) >= ctx.max_novita:
            break
    ctx.stato["dal"] = oggi.isoformat()
    return novita
