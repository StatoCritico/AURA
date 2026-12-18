"""Novità normative ambientali segnalate da Arpae Emilia-Romagna, best effort.

Il sito https://www.arpae.it è un Plone con l'API REST attiva sotto /it (esame dell'11/12/2026):

- le pagine «Normativa» dei temi ambientali stanno sotto `/it/temi-ambientali/<tema>/.../normativa`
  (aria, acqua, rifiuti, suolo, rischio industriale, campi elettromagnetici, balneazione...): la
  ricerca `GET https://www.arpae.it/it/temi-ambientali/@search?sort_on=modified&sort_order=descending
  &b_size=300&metadata_fields=modified&metadata_fields=portal_type` (Accept: application/json) dà i
  contenuti modificati di recente; si tengono quelli con «/normativa» nel percorso (documenti di
  indirizzo, linee guida, pagine della normativa nazionale e regionale aggiornate);
- la rubrica «Legislazione news» della rivista Ecoscienza (un PDF per numero, es.
  `/it/ecoscienza/numeri-ecoscienza/anno-2026/numero-4-anno-2026/rubriche/legislazione_news_es2026_4.pdf`)
  riassume le novità normative ambientali: `GET https://www.arpae.it/it/ecoscienza/@search?
  SearchableText=legislazione&sort_on=effective&sort_order=descending`.

- le **pagine** indicate negli elenchi (`fonti_aggiornamento[].pagine`, es. le pagine «Normativa»
  dei temi aria, acqua, rifiuti...): si leggono i collegamenti che portano fuori da arpae.it (Normattiva,
  EUR-Lex, siti della Regione) o a documenti (PDF...) o a pagine di normativa; la prima lettura di
  una pagina fa da riferimento, poi ogni collegamento nuovo è una novità.

Novità: i contenuti di normativa modificati dopo l'ultimo giro (la prima volta: degli ultimi
GIORNI_INIZIALI giorni) e i numeri di «Legislazione news» non ancora visti, con le parole chiave nel
titolo o nel percorso (per i PDF di Legislazione news nel testo, letto con pypdf). Entrano come
documenti di prassi regionali `da_verificare`.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup

from common.specialistica.raccoglitori import Contesto, Novita, scarica, scarica_json

SITO = "https://www.arpae.it/it"
TEMI = f"{SITO}/temi-ambientali/@search?sort_on=modified&sort_order=descending&b_size=300" \
       "&metadata_fields=modified&metadata_fields=portal_type"  # fmt: skip
ECOSCIENZA = f"{SITO}/ecoscienza/@search?SearchableText=legislazione&sort_on=effective&sort_order=descending" \
             "&b_size=20&metadata_fields=effective&metadata_fields=portal_type"  # fmt: skip
REGIONE = "emilia_romagna"
GIORNI_INIZIALI = 30
MAX_VISTI = 200
NUMERO = re.compile(r"numero-([\d-]+)-anno-(\d{4})")


def _tema(url: str) -> str:
    m = re.search(r"/temi-ambientali/([^/]+)/", url)
    return m[1].replace("-", " ").replace("_", " ") if m else ""


def normativa(elementi: list[dict], dal: str) -> list[dict]:
    """Contenuti delle sezioni «normativa» modificati dopo `dal` (aaaa-mm-gg)."""
    uscita = []
    for x in elementi:
        url = str(x.get("@id") or "")
        if "/normativa" not in url or (x.get("portal_type") or x.get("@type")) == "Folder":
            continue
        if str(x.get("modified") or "")[:10] > dal:
            uscita.append(x)
    return uscita


def legislazione_news(elementi: list[dict]) -> list[dict]:
    return [x for x in elementi if "legislazione" in str(x.get("title") or "").lower()
            and "legislazione" in str(x.get("@id") or "").lower()]  # fmt: skip


DOCUMENTO = re.compile(r"\.(pdf|docx?|xlsx?|zip)(\?|$)", re.I)
MAX_LINK = 300


def collegamenti(html: str, base: str) -> list[tuple[str, str]]:
    """(url, testo) dei collegamenti utili di una pagina di normativa: fuori da arpae.it, a documenti
    o a pagine di normativa (non la pagina stessa né i menu interni)."""
    soup = BeautifulSoup(html, "html.parser")
    for x in soup(["script", "style", "header", "footer", "nav"]):
        x.decompose()
    uscita, visti = [], {base.rstrip("/")}
    for a in soup.find_all("a", href=True):
        url = urljoin(base, a["href"].strip()).split("#")[0]
        if not url.startswith("http") or url.rstrip("/") in visti:
            continue
        host = (urlsplit(url).hostname or "").lower()
        if host.endswith("arpae.it") and not DOCUMENTO.search(url) and "/normativa" not in url:
            continue
        visti.add(url.rstrip("/"))
        uscita.append((url, " ".join(a.get_text(" ").split()) or unquote(url.rsplit("/", 1)[-1])))
    return uscita


async def _pagine(ctx: Contesto, novita: list[Novita], errori: list[str]) -> None:
    viste = ctx.stato.setdefault("pagine", {})
    for pagina in ctx.pagine:
        try:
            r = await scarica(ctx, pagina)
            if r.stato >= 400:
                raise ValueError(f"HTTP {r.stato}")
        except Exception as e:  # noqa: BLE001 - una pagina non blocca le altre
            errori.append(f"{pagina}: {e or type(e).__name__}")
            continue
        link = collegamenti(r.testo(), r.url)
        prima_volta = pagina not in viste
        gia = set(viste.get(pagina) or [])
        tema = _tema(pagina)
        for url, testo in link:
            if prima_volta or url in gia or url in ctx.url_noti or any(n.url == url for n in novita):
                continue
            parole = ctx.corrisponde(testo, tema, unquote(url))
            if ctx.parole_chiave and not parole:
                continue
            novita.append(Novita("arpae_normativa", "prassi", f"Arpae – {testo}{' (' + tema + ')' if tema else ''}"[:480],
                                 url, f"Segnalato nella pagina di normativa di Arpae {pagina}", None, parole,
                                 regione=REGIONE, fonte="arpae"))  # fmt: skip
        viste[pagina] = [u for u, _ in link][:MAX_LINK]


async def _testo_pdf(ctx: Contesto, url: str) -> str:
    from common.specialistica.testo import da_pdf

    r = await scarica(ctx, url)
    if r.stato >= 400:
        return ""
    try:
        return da_pdf(r.contenuto)
    except Exception:  # noqa: BLE001 - senza testo si cerca solo nel titolo
        return ""


async def raccogli(ctx: Contesto) -> list[Novita]:
    oggi = date.today()
    dal = ctx.stato.get("dal") or (oggi - timedelta(days=GIORNI_INIZIALI)).isoformat()
    novita: list[Novita] = []
    errori = []
    try:
        dati = await scarica_json(ctx, TEMI)
        for x in normativa(dati.get("items") or [], dal):
            url = str(x["@id"])
            titolo = " ".join(str(x.get("title") or "").split())
            if url in ctx.url_noti:
                continue
            parole = ctx.corrisponde(titolo, _tema(url), unquote(url))
            if ctx.parole_chiave and not parole:
                continue
            tema = _tema(url)
            novita.append(Novita("arpae_normativa", "prassi", f"Arpae – {titolo}{' (' + tema + ')' if tema else ''}"[:480],
                                 url, f"Normativa {tema}: {titolo}" if tema else titolo, str(x.get("modified"))[:10],
                                 parole, regione=REGIONE, fonte="arpae"))  # fmt: skip
    except Exception as e:  # noqa: BLE001 - la seconda fonte si legge lo stesso
        errori.append(f"normativa dei temi ambientali: {e or type(e).__name__}")
    visti = list(ctx.stato.get("legislazione_news") or [])
    try:
        dati = await scarica_json(ctx, ECOSCIENZA)
        for x in legislazione_news(dati.get("items") or []):
            url = str(x["@id"])
            if url in visti or url in ctx.url_noti:
                continue
            visti.insert(0, url)
            if "legislazione_news" not in ctx.stato:  # prima lettura: riferimento
                continue
            m = NUMERO.search(url)
            numero = f" n. {m[1]}/{m[2]}" if m else ""
            testo = await _testo_pdf(ctx, url) if url.lower().endswith(".pdf") else ""
            parole = ctx.corrisponde(testo, x.get("title"))
            if ctx.parole_chiave and not parole:
                continue
            novita.append(Novita("arpae_normativa", "prassi", f"Arpae – Ecoscienza{numero}, Legislazione news", url,
                                 "Rassegna delle novità normative ambientali a cura di Arpae Emilia-Romagna",
                                 str(x.get("effective") or "")[:10] or None, parole, regione=REGIONE, fonte="arpae"))  # fmt: skip
    except Exception as e:  # noqa: BLE001
        errori.append(f"Ecoscienza, Legislazione news: {e or type(e).__name__}")
    await _pagine(ctx, novita, errori)
    if len(errori) >= 2 + len(ctx.pagine):
        raise ValueError("; ".join(errori)[:500])
    ctx.stato["legislazione_news"] = visti[:MAX_VISTI]
    ctx.stato["dal"] = oggi.isoformat()
    if errori:
        ctx.stato["ultimi_errori"] = errori
    return novita[: ctx.max_novita]
