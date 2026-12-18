"""Novità di prevenzione incendi dal sito dei Vigili del fuoco (vigilfuoco.it), best effort.

La sezione «Prevenzione incendi» (https://www.vigilfuoco.it/servizi-le-aziende-e-i-professionisti/
prevenzione-incendi) è un Drupal: le pagine sono elenchi di voci con il titolo, la data e i
collegamenti ai file (`/sites/default/files/<aaaa-mm>/...pdf`, `/sites/default/files/rules-docs/...`).
Esame del 18/12/2026 (dall'indice dei motori di ricerca: il sito rifiuta le connessioni dall'estero,
quindi anche il recupero da un server fuori dall'Italia può fallire):

- «Norme di prevenzione incendi» (`.../prevenzione-incendi/norme-di-prevenzione-incendi`): decreti,
  circolari e note in ordine di data, le più recenti in testa (titolo, «Data», «Circolare»/«Norma»);
- «Testi coordinati» (`.../testi-coordinati-di-prevenzione/...`): Codice di prevenzione incendi
  (articolato, testo coordinato con le RTV, note e chiarimenti), regole tecniche per attività,
  disposizioni generali (DD.MM. 1-2-3/9/2021, linee guida FV, CPR...), procedure (D.P.R. 151/2011,
  D.M. 7/8/2012): ogni testo coordinato aggiornato è un file nuovo (cartella del mese di
  pubblicazione), con «Data pubblicazione»;
- «Elenco atti amministrativi generali» (`/disposizioni-generali/atti-generali/...`): i decreti del
  Ministro dell'interno appena pubblicati in Gazzetta.

Il raccoglitore legge le pagine indicate negli elenchi (`fonti_aggiornamento[].pagine`, oppure
PAGINE) e ne raccoglie i collegamenti ai file e alle pagine di dettaglio della sezione; la prima
lettura di una pagina fa da riferimento (nessuna novità), poi ogni collegamento nuovo con una delle
parole chiave nel testo della voce è una novità `da_verificare`: decreti e D.P.R. come norme
(`dm`, `dpr`), circolari, note e chiarimenti come `circolare_vvf`, testi coordinati e guide come
`prassi`. Se una pagina non risponde si registra l'errore e si prosegue con le altre.
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup

from common.specialistica.raccoglitori import _MESI, Contesto, Novita, prima_data, scarica

SITO = "https://www.vigilfuoco.it"
SEZIONE = "/servizi-le-aziende-e-i-professionisti/prevenzione-incendi"
PAGINE = (
    f"{SITO}{SEZIONE}/norme-di-prevenzione-incendi",
    f"{SITO}{SEZIONE}/testi-coordinati-di-prevenzione/codice-prevenzione-incendi",
    f"{SITO}{SEZIONE}/testi-coordinati-di-prevenzione/testi-coordinati-di-prevenzione-regole-tecniche-suddivise-per-attivita",
    f"{SITO}{SEZIONE}/testi-coordinati-di-prevenzione/testi-coordinati-di-prevenzione-incendi-disposizioni-generali",
    f"{SITO}{SEZIONE}/testi-coordinati-di-prevenzione-incendi-procedure",
    f"{SITO}/disposizioni-generali/atti-generali/atti-amministrativi-generali/elenco-atti-amministrativi-generali",
)  # fmt: skip
HOST = ("www.vigilfuoco.it", "vigilfuoco.it")
DOCUMENTO = re.compile(r"\.(pdf|docx?|xlsx?|zip|odt)(\?|$)", re.I)
DETTAGLIO = re.compile(r"^/(servizi-le-aziende-e-i-professionisti/prevenzione-incendi|disposizioni-generali/atti-generali)/")
# blocchi che contengono una voce dell'elenco (titolo, data, collegamenti)
BLOCCHI = ("li", "tr", "article", "div")
MAX_VOCE = 600  # caratteri del testo della voce
MAX_VISTI = 800
CIRCOLARE = re.compile(r"\b(circolare|nota|note|chiariment|lettera|quesit|indicazioni)", re.I)
DECRETO = re.compile(r"\b(d\.?\s?m\.?|decreto|d\.?\s?p\.?\s?r\.?|dpr|ddmm|d\.?\s?i\.?)\b", re.I)
DPR = re.compile(r"\b(d\.?\s?p\.?\s?r\.?|decreto del presidente della repubblica)\b", re.I)
INTERMINISTERIALE = re.compile(r"\binterministeriale\b", re.I)
GUIDA = re.compile(r"\b(testo coordinato|testi coordinati|coord_|guida|linea guida|linee guida)", re.I)
DATA_NUMERICA = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")
DATA_LUNGA = re.compile(r"\b(\d{1,2})[°º]?\s+(" + "|".join(_MESI) + r")\s+(\d{4})\b", re.I)


def di_vigilfuoco(url: str) -> bool:
    return (urlsplit(url).hostname or "").lower() in HOST


def _pulisci(testo: str) -> str:
    return " ".join(testo.split())


def _voce(a) -> str:
    """Testo della voce dell'elenco che contiene il collegamento (il blocco più piccolo con altro
    testo oltre al collegamento), per titolo, data e parole chiave."""
    proprio = _pulisci(a.get_text(" "))
    for genitore in a.parents:
        if genitore.name not in BLOCCHI:
            continue
        testo = _pulisci(genitore.get_text(" "))
        if len(testo) > len(proprio) + 10:
            return testo[:MAX_VOCE]
    return proprio


def collegamenti(html: str, base: str) -> list[tuple[str, str, str]]:
    """(url, testo del collegamento, testo della voce) dei file e delle pagine di dettaglio della
    sezione prevenzione incendi presenti nella pagina; esclusi menu, intestazione e piè di pagina,
    la paginazione e i collegamenti alla pagina stessa."""
    soup = BeautifulSoup(html, "html.parser")
    for x in soup(["script", "style", "nav", "header", "footer"]):
        x.decompose()
    pagina = urlsplit(base).path.rstrip("/")
    uscita: list[tuple[str, str, str]] = []
    visti: set[str] = set()
    for a in soup.find_all("a", href=True):
        url = urljoin(base, a["href"].strip()).split("#", 1)[0]
        parti = urlsplit(url)
        if parti.scheme not in ("http", "https") or not di_vigilfuoco(url) or url in visti:
            continue
        documento = bool(DOCUMENTO.search(parti.path))
        percorso = parti.path.rstrip("/")
        dettaglio = (bool(DETTAGLIO.match(parti.path)) and percorso.startswith(pagina + "/") and not parti.query)
        if not documento and not dettaglio:
            continue
        visti.add(url)
        testo = _pulisci(a.get_text(" ")) or unquote(parti.path.rsplit("/", 1)[-1])
        uscita.append((url, testo, _voce(a)))
    return uscita


def data_atto(testo: str) -> str | None:
    """Data dell'atto citato nel titolo («DM 22/11/2022», «Decreto 31 marzo 2026», «Nota 01/09/2025»)."""
    return prima_data(testo)


def estremi_decreto(testo: str) -> str | None:
    """Estremi di un decreto dal titolo della voce: «D.M. Interno 22 novembre 2022» / «D.P.R. ...»."""
    candidati = []  # (posizione, data): vale la prima data del testo (quella dell'atto, non «Data 24/09/2026»)
    if (m := DATA_NUMERICA.search(testo)) and 1 <= int(m[2]) <= 12:
        candidati.append((m.start(), f"{int(m[1])} {list(_MESI)[int(m[2]) - 1]} {m[3]}"))
    if m := DATA_LUNGA.search(testo):
        candidati.append((m.start(), f"{int(m[1])} {m[2].lower()} {m[3]}"))
    if not candidati:
        return None
    data = min(candidati)[1]
    if DPR.search(testo):
        numero = re.search(r"\bn\.?\s*(\d+)", testo)
        return f"D.P.R. {data}" + (f", n. {numero[1]}" if numero else "")
    return f"D.M. {'interministeriale' if INTERMINISTERIALE.search(testo) else 'Interno'} {data}"


def classifica(testo: str) -> tuple[str, str]:
    """(categoria, tipo) della novità dal testo della voce."""
    if CIRCOLARE.search(testo) and not GUIDA.search(testo):
        return "documento", "circolare_vvf"
    if DECRETO.search(testo) and not GUIDA.search(testo):
        return "norma", "dpr" if DPR.search(testo) else ("di" if INTERMINISTERIALE.search(testo) else "dm")
    return "documento", "prassi"


def novita_da(voci: list[tuple[str, str, str]], ctx: Contesto, gia: set[str]) -> list[Novita]:
    uscita: list[Novita] = []
    for url, testo, voce in voci:
        if url in gia or url in ctx.url_noti:
            continue
        parole = ctx.corrisponde(voce, testo, unquote(url))
        if ctx.parole_chiave and not parole:
            continue
        titolo = voce if len(voce) > len(testo) else testo
        categoria, tipo = classifica(titolo)
        estremi = estremi_decreto(titolo) if categoria == "norma" else None
        if categoria == "norma" and estremi is None:  # senza estremi certi resta un documento
            categoria, tipo = "documento", "prassi"
        uscita.append(Novita(
            "vvf_prevenzione", tipo, (estremi or f"VVF – {testo}")[:480], url, titolo[:1000],
            data_atto(titolo), parole, categoria=categoria, fonte="vvf"))  # fmt: skip
    return uscita


def pagine(ctx: Contesto) -> list[str]:
    return list(ctx.pagine) or list(PAGINE)


async def raccogli(ctx: Contesto) -> list[Novita]:
    novita: list[Novita] = []
    errori: list[str] = []
    viste = ctx.stato.setdefault("pagine", {})
    da_leggere = pagine(ctx)
    for pagina in da_leggere:
        try:
            r = await scarica(ctx, pagina)
            if r.stato >= 400:
                raise ValueError(f"HTTP {r.stato}")
            voci = collegamenti(r.testo(), r.url)
        except Exception as e:  # noqa: BLE001 - una pagina non blocca le altre
            errori.append(f"{pagina}: {e or type(e).__name__}")
            continue
        if pagina not in viste:  # prima lettura: riferimento
            viste[pagina] = [u for u, _, _ in voci][:MAX_VISTI]
            continue
        gia = set(viste.get(pagina) or [])
        nuove = novita_da(voci, ctx, gia | {n.url for n in novita})
        novita += nuove
        # i nuovi in testa, poi i già visti (si tiene la memoria anche di quelli spariti dalla pagina)
        attuali = [u for u, _, _ in voci]
        viste[pagina] = (attuali + [u for u in viste.get(pagina) or [] if u not in set(attuali)])[:MAX_VISTI]
    if errori and len(errori) == len(da_leggere):
        raise ValueError("nessuna pagina dei Vigili del fuoco letta: " + "; ".join(errori)[:500])
    if errori:
        ctx.stato["ultimi_errori"] = errori[:10]
    else:
        ctx.stato.pop("ultimi_errori", None)
    return novita[: ctx.max_novita]
