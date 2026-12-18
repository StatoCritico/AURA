"""Leggi e regolamenti dell'Emilia-Romagna da Demetra (banca dati dell'Assemblea legislativa), best effort.

Demetra (https://demetra.regione.emilia-romagna.it/al/) pubblica il testo vigente coordinato delle
leggi e dei regolamenti regionali. Esame dell'11/12/2026:

- la pagina iniziale ha le «Ultime pubblicazioni» con i collegamenti
  `articolo?urn=er:assemblealegislativa:legge:2026;21` (anche `regolamento:<anno>;<n>`);
- la pagina di un atto (`/al/articolo?urn=...`) porta l'intestazione «LEGGE REGIONALE 04 dicembre
  2026 , n. 21» seguita dal titolo, e lo stato: «Documento vigente» oppure «Documento abrogato» con
  «Legge abrogata da: art. 79 L.R. 21 dicembre 2017, n. 24».

Il raccoglitore fa due cose:
1. **novità**: leggi e regolamenti nuovi tra le ultime pubblicazioni (la prima lettura fa solo da
   riferimento), con le parole chiave nel titolo: norme regionali `da_verificare`;
2. **vigenza**: per le fonti regionali dell'ente con un indirizzo di Demetra (al più MAX_VIGENZA per
   notte, a rotazione) legge lo stato; se l'atto è abrogato il giro segna la fonte `abrogato` con
   «abrogata da».
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

from common.specialistica.raccoglitori import _MESI, Contesto, Novita, scarica

BASE = "https://demetra.regione.emilia-romagna.it/al/"
HOST = "demetra.regione.emilia-romagna.it"
REGIONE = "emilia_romagna"
URN = re.compile(r"urn=(?:urn:nir:regione\.emilia\.romagna:|er:assemblealegislativa:)(legge|regolamento):(\d{4});(\d+)")
INTESTAZIONE = re.compile(r"(LEGGE|REGOLAMENTO)\s+REGIONALE\s+(\d{1,2})\s+([a-zA-Zàé]+)\s+(\d{4})\s*,\s*n\.\s*(\d+)", re.I)
ABROGATA_DA = re.compile(r"(?:Legge|Regolamento|Atto|Documento)\s+abrogat[oa]\s+da:?\s*(.*)$", re.I)
MAX_VISTI = 300
MAX_NUOVI = 15
MAX_VIGENZA = 40


def url_atto(tipo: str, anno: str, numero: str) -> str:
    return f"{BASE}articolo?urn=er:assemblealegislativa:{tipo}:{anno};{numero}"


def ultime(html: str) -> list[tuple[str, str, str]]:
    """(tipo, anno, numero) degli atti tra i collegamenti della pagina iniziale, senza ripetizioni."""
    uscita: list[tuple[str, str, str]] = []
    for m in URN.finditer(unquote(html)):
        voce = (m[1].lower(), m[2], m[3])
        if voce not in uscita:
            uscita.append(voce)
    return uscita


def leggi_atto(html: str) -> dict:
    """Estremi, titolo, data e stato (vigente | abrogato, con «abrogata da») della pagina di un atto."""
    soup = BeautifulSoup(html, "html.parser")
    for x in soup(["script", "style"]):
        x.decompose()
    righe = [r.strip() for r in soup.get_text("\n").splitlines() if r.strip()]
    testo = "\n".join(righe)
    uscita: dict = {"stato": None, "sostituito_da": None, "estremi": None, "titolo": None, "data": None}
    if "Documento abrogato" in testo:
        uscita["stato"] = "abrogato"
        for i, r in enumerate(righe):  # «Legge abrogata da:» e gli estremi sulla stessa riga o sotto
            if m := ABROGATA_DA.match(r):
                resto = m[1].strip() or (righe[i + 1] if i + 1 < len(righe) else "")
                uscita["sostituito_da"] = " ".join(resto.split())[:300] or None
                break
    elif "Documento vigente" in testo:
        uscita["stato"] = "vigente"
    for i, r in enumerate(righe):
        m = INTESTAZIONE.search(r)
        if not m:
            continue
        mese = _MESI.get(m[3].lower())
        sigla = "L.R." if m[1].upper() == "LEGGE" else "Reg. reg."
        uscita["estremi"] = f"{sigla} {int(m[2])} {m[3].lower()} {m[4]}, n. {m[5]}"
        if mese:
            uscita["data"] = f"{m[4]}-{mese:02d}-{int(m[2]):02d}"
        titolo = []
        for riga in righe[i + 1 : i + 12]:
            if riga.upper().startswith(("BOLLETTINO UFFICIALE", "INDICE", "CHIUDI", "ANNESSI")) or ABROGATA_DA.match(riga):
                break
            titolo.append(riga)
        uscita["titolo"] = " ".join(titolo)[:1000] or None
        break
    return uscita


def di_demetra(url: str) -> bool:
    return (urlsplit(url).hostname or "").lower() == HOST


async def _vigenza(ctx: Contesto) -> None:
    da_controllare = sorted(u for u in ctx.url_regionali if di_demetra(u))
    if not da_controllare:
        return
    inizio = int(ctx.stato.get("vigenza_da") or 0) % len(da_controllare)
    giro = (da_controllare[inizio:] + da_controllare[:inizio])[:MAX_VIGENZA]
    errori = []
    for url in giro:
        try:
            r = await scarica(ctx, url)
            if r.stato >= 400:
                raise ValueError(f"HTTP {r.stato}")
            atto = leggi_atto(r.testo())
        except Exception as e:  # noqa: BLE001 - un atto non blocca gli altri
            errori.append(f"{url}: {e or type(e).__name__}")
            continue
        if atto["stato"] == "abrogato":
            ctx.vigenza[url] = {"stato": "abrogato", "sostituito_da": atto["sostituito_da"]}
    ctx.stato["vigenza_da"] = inizio + len(giro)
    if errori:
        ctx.stato["ultimi_errori"] = errori[:10]


async def raccogli(ctx: Contesto) -> list[Novita]:
    pagina = await scarica(ctx, BASE)
    if pagina.stato >= 400:
        raise ValueError(f"pagina iniziale di Demetra: HTTP {pagina.stato}")
    atti = ultime(pagina.testo())
    if not atti:
        raise ValueError("nessun atto tra le ultime pubblicazioni di Demetra (pagina cambiata?)")
    prima_volta = "visti" not in ctx.stato
    visti = set(ctx.stato.get("visti") or [])
    novita: list[Novita] = []
    nuovi = [a for a in atti if ";".join(a) not in visti]
    if not prima_volta:
        for tipo, anno, numero in nuovi[:MAX_NUOVI]:
            url = url_atto(tipo, anno, numero)
            if url in ctx.url_noti:
                continue
            r = await scarica(ctx, url)
            if r.stato >= 400:
                continue
            atto = leggi_atto(r.testo())
            titolo = atto["titolo"] or ""
            parole = ctx.corrisponde(titolo)
            if ctx.parole_chiave and not parole:
                continue
            estremi = atto["estremi"] or (f"L.R. n. {numero}/{anno}" if tipo == "legge" else f"Reg. reg. n. {numero}/{anno}")
            novita.append(Novita("demetra", "legge_regionale" if tipo == "legge" else "regolamento_regionale",
                                 f"{estremi} (Emilia-Romagna)", url, titolo or None, atto["data"], parole,
                                 categoria="norma", regione=REGIONE, fonte="demetra"))  # fmt: skip
    ctx.stato["visti"] = ([";".join(a) for a in atti] + [v for v in ctx.stato.get("visti") or []
                                                          if v not in {";".join(a) for a in atti}])[:MAX_VISTI]  # fmt: skip
    await _vigenza(ctx)
    return novita[: ctx.max_novita]
