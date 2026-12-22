"""Riferimenti normativi dalle pagine elenco dei portali tematici (18/12/2026), best effort.

Le pagine di normativa dei portali ufficiali (ministeri, Vigili del fuoco, ENEA, Regione, Gazzetta
Ufficiale...) elencano leggi, decreti e circolari. Questo raccoglitore NON salva le pagine né i
documenti: da ogni voce ricava **solo gli estremi** dell'atto (common/specialistica/estremi.py) e li
passa al giro come novità:

- atti dello Stato (leggi, D.Lgs., D.L., D.P.R., D.P.C.M., D.M., D.I., R.D.): con la **URN NIR**, così
  l'indicizzatore ne prende il testo vigente da **Normattiva** (e la vigenza); l'indirizzo resta quello
  del documento sul portale, che si usa se l'atto su Normattiva non c'è (es. decreti ministeriali
  senza numero);
- atti dell'Unione (direttive, regolamenti): con il numero **CELEX** (testo e vigenza da EUR-Lex);
- tutti gli altri (circolari, lettere circolari, decreti direttoriali, leggi regionali, delibere di
  Giunta): con il **collegamento alla pagina del portale** (decisione dell'utente del 18/12/2026).

Pagine HTML, feed RSS/Atom e pagine dei siti Plone 6 «Volto» (portali della Regione Emilia-Romagna:
ambiente, territorio, Intercent-ER), che il server manda senza contenuto: se nell'HTML non c'è nessun
atto si prova l'API REST `/++api++/<percorso>` (elementi della cartella e collegamenti dei blocchi) e,
se la pagina è solo un indice (es. «Normativa» con «Normativa nazionale/regionale/europea»), le sue
sottopagine (al più MAX_SOTTOPAGINE, prima quelle di normativa). Verifica sulle pagine reali del 18/12/2026: 27 pagine lette dalla
rete italiana, 167 atti riconosciuti.

Le pagine sono quelle indicate negli elenchi (`fonti_aggiornamento` con `raccoglitore: portali`):
ogni novità porta con sé la pagina da cui viene (`Novita.pagina`) e il giro la mette solo negli
elenchi (argomento e regione) che dichiarano quella pagina, filtrando con le loro parole chiave se
ne hanno. Le novità entrano **già confermate** (decisione dell'utente del 18/12/2026): sono atti
ufficiali citati da pagine ufficiali. Pagine HTML (collegamenti con il testo della voce) e feed
RSS/Atom (titolo e collegamento di ogni elemento).

Le voci con `solo_novita: true` (22/12/2026: le pagine censite con gli elenchi di tutte le regioni) alla
prima lettura fanno solo da riferimento, come negli altri raccoglitori. Per le altre voci,
a differenza degli altri raccoglitori, anche la prima lettura di una pagina produce novità: lo scopo è
popolare gli elenchi con gli atti citati. Per non appesantire il giro (ogni atto nuovo si indicizza
subito) si passano al più MAX_PER_GIRO atti nuovi a notte; quelli in più arrivano le notti seguenti
(non si segnano come visti).
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urljoin, urlsplit

import warnings

from bs4 import BeautifulSoup, FeatureNotFound, XMLParsedAsHTMLWarning

from common.specialistica.estremi import Estremi, estremi
from common.specialistica.raccoglitori import Contesto, Novita, prima_data, scarica
from common.specialistica.robots import Robots

NOME = "portali"
MAX_PER_GIRO = 150
MAX_VISTI = 3000
MAX_VOCE = 600
MAX_VOCE_BREVE = 300  # oltre, il blocco è un paragrafo: se ne guarda solo l'inizio (INIZIO_VOCE caratteri)
INIZIO_VOCE = 100
MAX_SOTTOPAGINE = 8
SOTTOPAGINE_NORMATIVA = re.compile(r"normativ|norme|leggi|legislazione|regional|nazional|europe|circolari|decreti",
                                   re.IGNORECASE)  # fmt: skip
BLOCCHI = ("li", "tr", "article", "dd", "p", "div")
# tipi che vanno solo negli elenchi regionali
TIPI_REGIONALI = ("legge_regionale", "regolamento_regionale", "dgr")
FONTI_PER_SITO = {
    "normattiva.it": "normattiva", "eur-lex.europa.eu": "eurlex", "gazzettaufficiale.it": "gu",
    "vigilfuoco.it": "vvf", "mase.gov.it": "mase", "mit.gov.it": "mit", "serviziocontrattipubblici.it": "mit",
    "gse.it": "gse", "bur.regione.emilia-romagna.it": "burert", "demetra.regione.emilia-romagna.it": "demetra",
    "arpae.it": "arpae", "regione.emilia-romagna.it": "regione_er",
}  # fmt: skip


def fonte_di(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    for sito, fonte in FONTI_PER_SITO.items():
        if host == sito or host.endswith("." + sito):
            return fonte
    return "altra"


def _pulisci(testo: str) -> str:
    return " ".join((testo or "").split())


def _voce(a, proprio: str) -> str:
    """Testo del blocco più piccolo che contiene il collegamento e altro testo (titolo, data)."""
    for genitore in a.parents:
        if genitore.name not in BLOCCHI:
            continue
        testo = _pulisci(genitore.get_text(" "))
        if len(testo) > len(proprio) + 10:
            return testo[:MAX_VOCE]
        if len(testo) > MAX_VOCE:
            break
    return proprio


def e_feed(contenuto: str) -> bool:
    inizio = contenuto.lstrip()[:400].lower()
    return inizio.startswith("<?xml") and ("<rss" in inizio or "<feed" in inizio or "<rdf" in inizio) \
        or inizio.startswith(("<rss", "<feed"))


def voci_feed(xml: str, base: str) -> list[tuple[str, str, str]]:
    """(url, titolo, testo della voce) degli elementi di un feed RSS o Atom."""
    try:
        soup = BeautifulSoup(xml, "xml")
    except FeatureNotFound:  # senza lxml: html.parser, tollerante anche con i feed non ben formati
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
            soup = BeautifulSoup(xml, "html.parser")
    uscita: list[tuple[str, str, str]] = []
    for item in soup.find_all(["item", "entry"]):
        titolo = _pulisci(item.find("title").get_text(" ")) if item.find("title") else ""
        link = item.find("link")
        url = ""
        if link is not None:
            url = (link.get("href") or link.get_text(" ") or "").strip()
            if not url and link.next_sibling:  # html.parser chiude <link> da solo: il testo segue
                url = str(link.next_sibling).strip()
        if not url and item.find("guid"):
            url = _pulisci(item.find("guid").get_text(" "))
        descrizione = item.find(["description", "summary"])
        testo = _pulisci(BeautifulSoup(descrizione.get_text(" "), "html.parser").get_text(" ")) if descrizione else ""
        if url:
            uscita.append((urljoin(base, url), titolo, f"{titolo} {testo}".strip()[:MAX_VOCE]))
    return uscita


def voci_html(html: str, base: str) -> list[tuple[str, str, str]]:
    """(url, testo del collegamento, testo della voce) dei collegamenti della pagina, esclusi menu,
    intestazione e piè di pagina."""
    soup = BeautifulSoup(html, "html.parser")
    for x in soup(["script", "style", "nav", "header", "footer", "noscript"]):
        x.decompose()
    uscita: list[tuple[str, str, str]] = []
    visti: set[str] = set()
    for a in soup.find_all("a", href=True):
        url = urljoin(base, a["href"].strip()).split("#", 1)[0]
        parti = urlsplit(url)
        if parti.scheme not in ("http", "https") or url in visti or parti.path in ("", "/"):
            continue  # anche i collegamenti alla home di un sito (loghi)
        visti.add(url)
        testo = _pulisci(a.get_text(" ")) or _pulisci(a.get("title", "")) or unquote(urlsplit(url).path.rsplit("/", 1)[-1])
        uscita.append((url, testo, _voce(a, testo)))
    return uscita


def _testi_slate(nodo) -> str:
    if isinstance(nodo, dict):
        return nodo.get("text", "") + "".join(_testi_slate(c) for c in nodo.get("children") or [])
    if isinstance(nodo, list):
        return "".join(_testi_slate(c) for c in nodo)
    return ""


def voci_volto(dati: dict, base: str) -> list[tuple[str, str, str]]:
    """(url, titolo, testo) dalla risposta JSON di `/++api++/...` di un sito Plone 6 (Volto): elementi
    della cartella (`items`) e collegamenti nel testo dei blocchi (nodi slate di tipo `link`)."""
    uscita: list[tuple[str, str, str]] = []
    visti: set[str] = set()

    def aggiungi(url: str | None, titolo: str, testo: str = "") -> None:
        if not url or not titolo:
            return
        url = urljoin(base, url).replace("/++api++", "")
        if url in visti or urlsplit(url).path in ("", "/"):
            return
        visti.add(url)
        uscita.append((url, _pulisci(titolo), _pulisci(f"{titolo} {testo}")[:MAX_VOCE]))

    for it in dati.get("items") or []:
        if isinstance(it, dict):
            aggiungi(it.get("@id"), it.get("title") or "", it.get("description") or "")

    def cammina(x) -> None:
        if isinstance(x, dict):
            if x.get("type") == "link" and isinstance(x.get("data"), dict):
                aggiungi(x["data"].get("url"), _testi_slate(x.get("children")))
            for v in x.values():
                cammina(v)
        elif isinstance(x, list):
            for v in x:
                cammina(v)

    cammina(dati.get("blocks") or {})
    return uscita


def url_api_volto(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}/++api++{p.path}"


def riconosci_voce(url: str, testo: str, voce: str) -> Estremi | None:
    """Estremi dal collegamento (Normattiva, EUR-Lex), dal testo del collegamento o dalla voce. La voce
    (il blocco intorno al collegamento) vale tutta se è breve, cioè una riga di un elenco; se è lunga
    solo il suo inizio: in un paragrafo l'atto citato più avanti di solito non è il documento collegato."""
    e = estremi(testo, url)
    if e is None or not e.completi:
        # riga di un elenco: tutta la voce; blocco lungo: solo il suo inizio (il titolo dell'atto)
        e2 = estremi(voce if len(voce) <= MAX_VOCE_BREVE else voce[:INIZIO_VOCE])
        e = e2 if e2 is not None and e2.completi else e
    if e is None or not e.completi or e.tipo.codice == "norma_tecnica":
        return None
    return e


def chiave_atto(e: Estremi) -> str:
    """Identità dell'atto per riconoscerlo tra pagine e notti diverse (URN, CELEX o estremi)."""
    if e.urn:
        return e.urn
    if e.celex:
        return f"celex:{e.celex}"
    return f"{e.tipo.sigla}:{e.data or ''}:{e.numero or ''}:{e.anno or ''}".lower()


def chiave_nel_giro(chiave: str, n: Novita, pagina: str) -> str:
    """Leggi regionali e delibere si numerano in ogni regione: «L.R. n. 1/2020» di due siti diversi sono due
    atti. Per tutti gli altri basta l'identità dell'atto."""
    return f"{urlsplit(pagina).hostname}|{chiave}" if n.tipo in TIPI_REGIONALI else chiave


def _codice(chiave: str) -> str:
    """Chiave della fonte (spec_fonti.chiave, 120 caratteri) dagli estremi."""
    testo = chiave.replace("urn:nir:", "").replace("stato:", "")
    return ("port-" + re.sub(r"[^a-z0-9]+", "-", testo.lower()).strip("-"))[:120]


def novita_da(voci: list[tuple[str, str, str]], pagina: str, gia: set[str]) -> list[tuple[str, Novita]]:
    """(chiave dell'atto, novità) degli atti citati nelle voci, senza doppioni e senza quelli già visti."""
    uscita: list[tuple[str, Novita]] = []
    viste: set[str] = set(gia)
    for url, testo, voce in voci:
        e = riconosci_voce(url, testo, voce)
        if e is None:
            continue
        chiave = chiave_atto(e)
        if chiave in viste:
            continue
        viste.add(chiave)
        titolo = voce if len(voce) > len(testo) else testo
        if e.celex:
            indirizzo = f"https://eur-lex.europa.eu/legal-content/IT/TXT/?uri=CELEX:{e.celex}"
        else:
            indirizzo = url  # documento o pagina sul portale (Normattiva, se la URN non porta a nulla)
        n = Novita(NOME, e.tipo.codice, e.citazione()[:480], indirizzo, titolo[:1000], e.data or prima_data(titolo),
                   [], categoria=e.tipo.categoria, fonte="normattiva" if e.urn else ("eurlex" if e.celex else fonte_di(url)),
                   confermata=True)  # fmt: skip
        n.urn, n.celex, n.pagina, n.codice = e.urn, e.celex, pagina, _codice(chiave)
        uscita.append((chiave, n))
    return uscita


async def _json(ctx: Contesto, url: str) -> dict:
    import json

    r = await scarica(ctx, url, intestazioni={"Accept": "application/json"})
    if r.stato >= 400:
        raise ValueError(f"HTTP {r.stato}")
    return json.loads(r.testo())


async def leggi_pagina(ctx: Contesto, pagina: str) -> list[tuple[str, str, str]]:
    """Voci della pagina (HTML, feed o API di Volto, con le sottopagine di normativa di un indice)."""
    if ctx.robots is None:
        async def leggi(u: str) -> tuple[int, str, str]:
            x = await scarica(ctx, u)
            return x.stato, x.tipo, x.testo()

        ctx.robots = Robots(leggi)
    await ctx.robots.attendi(pagina)
    r = await scarica(ctx, pagina)
    if r.stato >= 400:
        raise ValueError(f"HTTP {r.stato}")
    testo = r.testo()
    if e_feed(testo):
        return voci_feed(testo, r.url)
    html = voci_html(testo, r.url)
    if any(riconosci_voce(*v) for v in html):
        return html
    # nessun atto nell'HTML: forse è un sito Volto (contenuto dall'API REST); se non lo è, l'HTML
    try:
        voci = voci_volto(await _json(ctx, url_api_volto(r.url)), r.url)
    except (ValueError, OSError):
        return html
    if any(riconosci_voce(*v) for v in voci):
        return voci
    # pagina indice: le sottopagine dello stesso sito (prima quelle che parlano di normativa)
    host = urlsplit(r.url).netloc
    figlie = [(u, t) for u, t, _ in voci if urlsplit(u).netloc == host and urlsplit(u).path.startswith(urlsplit(r.url).path)]
    sotto = [u for u, t in sorted(figlie, key=lambda x: not SOTTOPAGINE_NORMATIVA.search(f"{x[1]} {x[0]}"))]
    tutte: list[tuple[str, str, str]] = []
    for u in sotto[:MAX_SOTTOPAGINE]:
        try:
            tutte += voci_volto(await _json(ctx, url_api_volto(u)), u)
        except (ValueError, OSError):
            continue
    return tutte


async def raccogli(ctx: Contesto) -> list[Novita]:
    if not ctx.pagine:
        from common.specialistica.raccoglitori import RaccoglitoreSaltato

        raise RaccoglitoreSaltato("nessuna pagina indicata negli elenchi (fonti_aggiornamento con raccoglitore portali)")
    novita: list[Novita] = []
    errori: list[str] = []
    viste = ctx.stato.setdefault("pagine", {})
    lette = 0
    prese_tutte: set[str] = set()  # chiavi degli atti già passati in questo giro (anche da altre pagine)
    for i, pagina in enumerate(ctx.pagine):
        if ctx.avanza is not None:
            ctx.avanza(i, f"pagina {i + 1} di {len(ctx.pagine)}: {urlsplit(pagina).netloc}")
        if len(novita) >= MAX_PER_GIRO:
            break
        try:
            voci = await leggi_pagina(ctx, pagina)
        except Exception as e:  # noqa: BLE001 - una pagina non blocca le altre
            errori.append(f"{pagina}: {e or type(e).__name__}")
            continue
        lette += 1
        if pagina in ctx.pagine_solo_novita and pagina not in viste:
            viste[pagina] = [k for k, _ in novita_da(voci, pagina, set())][:MAX_VISTI]  # solo riferimento
            continue
        gia = set(viste.get(pagina) or [])
        nuove = [(k, n) for k, n in novita_da(voci, pagina, gia)
                 if n.url not in ctx.url_noti and chiave_nel_giro(k, n, pagina) not in prese_tutte]  # fmt: skip
        prese = nuove[: MAX_PER_GIRO - len(novita)]
        novita += [n for _, n in prese]
        prese_tutte |= {chiave_nel_giro(k, n, pagina) for k, n in prese}
        # si segnano come visti solo gli atti passati al giro: gli altri arrivano le notti seguenti
        viste[pagina] = ([k for k, _ in prese] + list(viste.get(pagina) or []))[:MAX_VISTI]
    if errori and not lette:
        raise ValueError("nessuna pagina dei portali letta: " + "; ".join(errori)[:500])
    if errori:
        ctx.stato["ultimi_errori"] = errori[:20]
    else:
        ctx.stato.pop("ultimi_errori", None)
    return novita
