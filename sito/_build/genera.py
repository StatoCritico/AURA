#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Generatore del sito di documentazione di AURA (solo libreria standard di Python 3).

Uso:
    python3 sito/_build/genera.py            controllo completo: ogni link, ancora o immagine
                                             mancante è un errore (uscita 1)
    python3 sito/_build/genera.py --bozza    lavoro in corso: immagini mancanti sostituite da un
                                             segnaposto visibile, ancore della Guida mancanti
                                             aggiunte come «Da scrivere» (solo avvisi)

Legge:
    _build/pagine/**/*.html        corpi delle pagine, con il blocco <!--meta ... --> (FORMATI.md §1)
    _build/dati/menu.json          voci e schede di AURA (se manca: menu.esempio.json)
    _build/dati/link.json          piattaforme esterne (pagina link.html)
    _build/dati/caroselli/*.json   caroselli (FORMATI.md §2)
    _build/dati/formazione.json    deck PDF della pagina Formazione (scritto da genera_deck.py)
    _build/dati/icone.json         icone Material (SVG, Apache 2.0)
    ../common/macro/               guida del linguaggio macro e procedure predefinite (genera_procedure.py)
Scrive (in sito/):
    index.html, manuale/, per/, guida/, pagine singole, 404.html, cerca.json
    AURA_PER_AGENTI.md e llms.txt (file per gli assistenti AI: genera_agenti.py, testi in _build/pagine/agenti/)

Intestazione, navigazione, menu laterale, briciole, piè di pagina, paginazione e indice di
ricerca sono scritti qui, così restano uguali in tutte le pagine. I formati dei dati sono
documentati in FORMATI.md: chi scrive i contenuti non ha bisogno di leggere questo file.
"""
import base64
import datetime
import html
import json
import re
import struct
import sys
from pathlib import Path

import genera_procedure

SITO = Path(__file__).resolve().parent.parent
BUILD = SITO / "_build"
DATI = BUILD / "dati"
PAGINE = BUILD / "pagine"

BASE_URL = "https://aura.statocritico.it/"
REPO = "https://github.com/StatoCritico/AURA"
EMAIL = "aura@statocritico.it"             # unico punto: indirizzo dei contatti (alias)
EMAIL_PRIVACY = "privacy@statocritico.it"  # diritti sui dati personali
EUGENIO = "https://eugenio.statocritico.it"
PSEUDOMANIA = "https://pseudomania.statocritico.it"
NOME = "AURA"
NOME_ESTESO = "Azienda USL Risorse e Automazione"
COLORE_TEMA = "#35618E"  # primary del tema M3 di AURA (vedi assets/style.css)

# --- Struttura del sito (SPEC) -------------------------------------------------------------
# Navigazione superiore: chiave, etichetta, pagina, icona
NAV = [
    ("index", "Presentazione", "index.html", "home"),
    ("avvio-rapido", "Avvio rapido", "avvio-rapido.html", "rocket_launch"),
    ("assistente-ai", "Assistente AI", "assistente-ai.html", "smart_toy"),
    ("manuale", "Manuale", "manuale/index.html", "menu_book"),
    ("per", "AURA per…", "per/index.html", "groups"),
    ("guida", "Guida", "guida/index.html", "info"),
    ("formazione", "Formazione", "formazione.html", "school"),
    ("per-gli-llm", "Per gli LLM", "per-gli-llm.html", "memory"),
    ("installazione", "Installazione", "installazione.html", "download"),
    ("link", "Link", "link.html", "link"),
    ("contatti", "Contatti", "contatti.html", "mail"),
]

# Sezioni con più pagine: (slug, etichetta breve per il menu laterale, icona)
SEZIONI = {
    "manuale": {
        "titolo": "Manuale",
        "icona": "menu_book",
        "pagine": [
            ("contratto", "Contratto", "handshake"),
            ("ricerca-assistente", "Ricerca", "chat"),
            ("patrimonio-sedi", "Patrimonio", "location_city"),
            ("atto-da-modello", "Atto da modello", "description"),
            ("visure-catasto", "Visure e catasto", "map"),
            ("modello-tavole", "Tavole dal modello BIM", "view_in_ar"),
        ],
    },
    "per": {
        "titolo": "AURA per…",
        "icona": "groups",
        "pagine": [
            ("rup", "RUP", "person"),
            ("patrimonio", "Patrimonio", "location_city"),
            ("amministrativi", "Amministrativi", "receipt_long"),
            ("manutenzione-energia", "Manutenzione ed energia", "engineering"),
            ("direzione", "Direzione", "account_balance"),
            ("ente-trasparenza", "Trasparenza", "visibility"),
            ("servizi-it", "Servizi IT", "dns"),
        ],
    },
    # le pagine della Guida vengono da menu.json (ordine del menu di AURA)
    "guida": {"titolo": "Guida", "icona": "info", "pagine": []},
}
VOCI_GUIDA = ["home", "patrimonio", "programmazione", "contratti", "atti", "procedimento", "contabilita", "bim", "affitti", "manutenzione", "prevenzione_incendi", "energia",
              "archivi", "trasparenza", "strumenti", "amministrazione"]

SINGOLE = [  # pagine singole: file, icona
    ("avvio-rapido.html", "rocket_launch"),
    ("assistente-ai.html", "smart_toy"),
    ("macro.html", "terminal"),
    ("procedure.html", "task_alt"),
    ("formazione.html", "school"),
    ("per-gli-llm.html", "memory"),
    ("installazione.html", "download"),
    ("link.html", "link"),
    ("contatti.html", "mail"),
    ("novita.html", "new_releases"),
    ("licenza.html", "gavel"),
    ("privacy.html", "policy"),
]

BOZZA = "--bozza" in sys.argv
ERRORI, AVVISI = [], []


def errore(msg):
    ERRORI.append(msg)


def avviso(msg):
    AVVISI.append(msg)


def problema(msg):
    """Errore nel controllo completo, avviso con --bozza."""
    (avviso if BOZZA else errore)(msg)


def esc(t):
    return html.escape(str(t), quote=True)


def testo_puro(h):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def slug(t):
    t = testo_puro(t).lower()
    for a, b in (("à", "a"), ("è", "e"), ("é", "e"), ("ì", "i"), ("ò", "o"), ("ù", "u")):
        t = t.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "sezione"


# --- Icone ---------------------------------------------------------------------------------
ICONE = json.loads((DATI / "icone.json").read_text(encoding="utf-8"))["icone"]


def icona(nome, cls="i"):
    if nome not in ICONE:
        errore(f"icona sconosciuta: {nome} (vedi FORMATI.md §5)")
        return ""
    return (f'<svg class="{cls}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
            f'{ICONE[nome]}</svg>')


# --- Immagini ------------------------------------------------------------------------------
def dimensioni(percorso):
    """(larghezza, altezza) di PNG, WebP, JPEG, SVG; None se non leggibile."""
    try:
        d = percorso.read_bytes()
    except OSError:
        return None
    try:
        if d[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", d[16:24])
        if d[:4] == b"RIFF" and d[8:12] == b"WEBP":
            tipo = d[12:16]
            if tipo == b"VP8X":
                return (int.from_bytes(d[24:27], "little") + 1, int.from_bytes(d[27:30], "little") + 1)
            if tipo == b"VP8 ":
                w, h = struct.unpack("<HH", d[26:30])
                return (w & 0x3FFF, h & 0x3FFF)
            if tipo == b"VP8L":
                b = int.from_bytes(d[21:25], "little")
                return ((b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1)
        if d[:2] == b"\xff\xd8":
            i = 2
            while i < len(d):
                if d[i] != 0xFF:
                    i += 1
                    continue
                m = d[i + 1]
                if m in (0xC0, 0xC1, 0xC2):
                    h, w = struct.unpack(">HH", d[i + 5:i + 9])
                    return (w, h)
                i += 2 + struct.unpack(">H", d[i + 2:i + 4])[0]
        if percorso.suffix == ".svg":
            m = re.search(rb'viewBox="[\d.]+ [\d.]+ ([\d.]+) ([\d.]+)"', d)
            if m:
                return (int(float(m.group(1))), int(float(m.group(2))))
    except (struct.error, IndexError):
        pass
    return None


def immagine(rel, alt, cls="", zoom=True, contesto=""):
    """<img> (con link d'ingrandimento) per assets/img/<rel>; segnaposto in bozza se manca."""
    f = SITO / "assets" / "img" / rel
    if not f.exists():
        problema(f"{contesto}: immagine mancante assets/img/{rel}")
        return (f'<div class="img-mancante {cls}" role="img" aria-label="{esc(alt)}">'
                f'<span>Immagine da generare</span><code>assets/img/{esc(rel)}</code></div>')
    dim = dimensioni(f)
    wh = f' width="{dim[0]}" height="{dim[1]}"' if dim else ""
    if not dim:
        avviso(f"{contesto}: dimensioni non leggibili per {rel}")
    # l'immagine dell'intestazione della home si carica subito (è nella prima schermata)
    carico = 'fetchpriority="high"' if rel.endswith("/eroe.webp") else 'loading="lazy" decoding="async"'
    img = f'<img src="@/assets/img/{esc(rel)}" alt="{esc(alt)}"{wh} {carico}>'
    if not zoom:
        return img
    return (f'<a class="zoom {cls}" href="@/assets/img/{esc(rel)}" '
            f'aria-label="Ingrandisci l\'immagine: {esc(alt)}">{img}</a>')


def figura(arg, contesto):
    parti = [p.strip() for p in arg.split("|")]
    rel, alt = parti[0], parti[1] if len(parti) > 1 else ""
    didascalia = parti[2] if len(parti) > 2 else ""
    if not alt:
        errore(f"{contesto}: figura {rel} senza testo alternativo")
    cap = f"<figcaption>{didascalia}</figcaption>" if didascalia else ""
    return f'<figure class="shot">{immagine(rel, alt, contesto=contesto)}{cap}</figure>'


# --- Caroselli -----------------------------------------------------------------------------
def carosello(cid, contesto):
    f = DATI / "caroselli" / f"{cid}.json"
    if not f.exists():
        errore(f"{contesto}: carosello mancante _build/dati/caroselli/{cid}.json")
        return ""
    try:
        c = json.loads(f.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        errore(f"{f.name}: JSON non valido ({e})")
        return ""
    diap = c.get("diapositive", [])
    if not diap:
        errore(f"{f.name}: nessuna diapositiva")
        return ""
    tipo = c.get("tipo", "vetrina")
    liv = int(c.get("titolo_livello", 2))
    sub = "h3" if liv == 2 else "h4"
    titolo = c.get("titolo", cid)
    ic = f'<span class="ic">{icona(c["icona"])}</span>' if c.get("icona") else ""
    intro = f'<p class="car-intro">{c["intro"]}</p>' if c.get("intro") else ""
    n = len(diap)
    voci = []
    for i, d in enumerate(diap, 1):
        ctx = f"{f.name} diapositiva {i}"
        if not d.get("titolo"):
            errore(f"{ctx}: titolo mancante")
        if d.get("img"):
            if not d.get("alt"):
                errore(f"{ctx}: alt mancante")
            fig = f'<div class="car-fig">{immagine(d["img"], d.get("alt", ""), contesto=ctx)}</div>'
        else:
            fig = f'<div class="car-fig car-fig-vuota">{icona(c.get("icona") or "arrow_forward", "i grande")}</div>'
        passo = f'<p class="car-passo">Passo {i} di {n}</p>' if tipo == "passi" else ""
        link = ""
        if d.get("link"):
            link = (f'<p class="car-azione"><a class="btn btn-tonale" href="{esc(d["link"])}">'
                    f'{esc(d.get("etichetta_link") or "Approfondisci")}{icona("arrow_forward")}</a></p>')
        voci.append(
            f'<li class="car-diap" id="{cid}-{i}" role="group" aria-roledescription="diapositiva" '
            f'aria-label="{i} di {n}: {esc(testo_puro(d.get("titolo", "")))}">{fig}'
            f'<div class="car-testo">{passo}<{sub}>{d.get("titolo", "")}</{sub}>'
            f'<p>{d.get("testo", "")}</p>{link}</div></li>')
    return f"""<section class="car-sez car-{tipo}" aria-labelledby="{cid}">
<h{liv} id="{cid}" class="car-titolo">{ic}{esc(titolo)}</h{liv}>
{intro}
<div class="carosello" role="region" aria-roledescription="carosello" aria-label="{esc(titolo)}">
<div class="car-comandi">
<button type="button" class="btn-icona car-prec" aria-label="Diapositiva precedente">{icona("chevron_left")}</button>
<span class="car-stato" aria-hidden="true"></span>
<button type="button" class="btn-icona car-succ" aria-label="Diapositiva successiva">{icona("chevron_right")}</button>
</div>
<ol class="car-binario">
{chr(10).join(voci)}
</ol>
<div class="car-punti" role="group" aria-label="Scegli la diapositiva"></div>
</div>
</section>"""


# --- Menu di AURA (menu.json) --------------------------------------------------------------
def carica_menu():
    f = DATI / "menu.json"
    if not f.exists():
        avviso("menu.json non c'è ancora: uso menu.esempio.json")
        f = DATI / "menu.esempio.json"
    m = json.loads(f.read_text(encoding="utf-8"))
    chiavi = [v["chiave"] for v in m["voci"]]
    if chiavi != VOCI_GUIDA:
        errore(f"{f.name}: le voci devono essere, in ordine, {VOCI_GUIDA} (trovate {chiavi})")
    for v in m["voci"]:
        v.setdefault("ancora", v["chiave"])

        def ancore(lista, base):
            for s in lista:
                s.setdefault("ancora", (base + "-" if base else "") + s["chiave"])
                ancore(s.get("sottoschede", []), s["ancora"])
        ancore(v.get("schede", []), "")
        viste = {}
        for a, et, _, _ in ancore_attese(v):
            if a in viste:
                errore(f"{f.name}: in «{v['chiave']}» l'ancora #{a} è usata da «{viste[a]}» e da «{et}»: "
                       "aggiungi un campo «ancora» diverso")
            viste[a] = et
    return m


def ancore_attese(voce):
    out = []

    def giro(lista, livello):
        for s in lista:
            out.append((s["ancora"], s["etichetta"], livello, s))
            giro(s.get("sottoschede", []), livello + 1)
    giro(voce.get("schede", []), 2)
    return out


# --- Pagine --------------------------------------------------------------------------------
class Pagina:
    def __init__(self, percorso, sezione=None, nav=None, icona=None, breve=None):
        self.percorso = percorso            # es. "guida/patrimonio.html"
        self.sezione = sezione              # manuale / per / guida / None
        self.nav = nav                      # voce attiva della navigazione superiore
        self.icona = icona
        self.breve = breve                  # etichetta breve (menu laterale)
        self.meta, self.corpo = leggi(percorso)
        self.titolo = self.meta.get("titolo", percorso)
        self.prof = percorso.count("/")
        self.radice = "/" if percorso == "404.html" else "../" * self.prof


def leggi(percorso):
    f = PAGINE / percorso
    if not f.exists():
        errore(f"pagina mancante: _build/pagine/{percorso}")
        return {"titolo": percorso, "descrizione": ""}, "<p>Pagina mancante.</p>"
    testo = f.read_text(encoding="utf-8")
    meta = {}
    m = re.match(r"\s*<!--meta\s*\n(.*?)\n\s*-->\s*\n?", testo, re.S)
    if m:
        for riga in m.group(1).splitlines():
            if ":" in riga:
                k, v = riga.split(":", 1)
                meta[k.strip()] = v.strip()
        testo = testo[m.end():]
    else:
        errore(f"{percorso}: manca il blocco <!--meta ... -->")
    for k in ("titolo", "descrizione"):
        if not meta.get(k):
            errore(f"{percorso}: meta «{k}» mancante")
    if re.search(r"<h1[\s>]", testo):
        errore(f"{percorso}: non scrivere <h1> nel corpo (lo genera il generatore dal titolo)")
    if re.search(r"<script|<style|\sstyle=\"|\son[a-z]+=", testo, re.I):
        errore(f"{percorso}: script, stili o gestori in linea non ammessi (CSP)")
    return meta, testo


def codifica(indirizzo):
    """Indirizzo offuscato: base64 dell'indirizzo rovesciato (main.js lo ricompone)."""
    return base64.b64encode(indirizzo[::-1].encode()).decode()


def email_html(indirizzo):
    u, d = indirizzo.split("@")
    d1, _, d2 = d.rpartition(".")
    return (f'<a class="email" data-e="{codifica(indirizzo)}" href="@/contatti.html">'
            f'{esc(u)} [chiocciola] {esc(d1)} [punto] {esc(d2)}</a>')


def prepara_corpo(pag, menu):
    c = pag.corpo
    ctx = pag.percorso
    c = re.sub(r"<!--\s*carosello:\s*([\w.-]+)\s*-->", lambda m: carosello(m.group(1), ctx), c)
    c = re.sub(r"<!--\s*figura:\s*(.*?)\s*-->", lambda m: figura(m.group(1), ctx), c, flags=re.S)
    c = c.replace("<!-- email -->", email_html(EMAIL)).replace("<!-- email-privacy -->", email_html(EMAIL_PRIVACY))
    c = c.replace("@@EMAIL@@", codifica(EMAIL)).replace("@@EMAIL_PRIVACY@@", codifica(EMAIL_PRIVACY))
    c = c.replace("@@REPO@@", REPO)
    c = c.replace("@@PROCEDURE@@", str(len(PROCEDURE.tutte))).replace("@@PROCEDURE_PAGINE@@", str(len(PROCEDURE.per_pagina)))
    if "<!-- macro: guida -->" in c:
        c = c.replace("<!-- macro: guida -->", genera_procedure.guida_html())
    if "<!-- macro: elenco -->" in c:
        c = c.replace("<!-- macro: elenco -->", genera_procedure.elenco(PROCEDURE, menu))
    if pag.sezione == "guida" and pag.percorso != "guida/index.html":  # prima di «Vedi anche», se c'è
        blocco = genera_procedure.riquadro_guida(PROCEDURE, Path(pag.percorso).stem) + "\n\n"
        prima, segno, dopo = c.partition('<h2 id="vedi-anche">')
        c = prima + blocco + segno + dopo

    # immagini scritte a mano con @/: in bozza un segnaposto se il file manca
    def img(m):
        rel = m.group(1)
        if (SITO / rel).exists():
            return m.group(0)
        problema(f"{ctx}: immagine mancante {rel}")
        return f'<div class="img-mancante" role="img"><span>Immagine da generare</span><code>{esc(rel)}</code></div>'
    if BOZZA:
        c = re.sub(r'<img\b[^>]*\bsrc="@/([^"]+)"[^>]*>', img, c)

    # Guida: un'ancora per ogni scheda e sotto-scheda di menu.json
    if pag.sezione == "guida" and pag.percorso != "guida/index.html":
        chiave = Path(pag.percorso).stem
        voce = next((v for v in menu["voci"] if v["chiave"] == chiave), None)
        if voce:
            ids = set(re.findall(r'\sid="([^"]+)"', c))
            mancanti = [a for a in ancore_attese(voce) if a[0] not in ids]
            for a, et, liv, _ in mancanti:
                problema(f"{ctx}: manca l'ancora #{a} ({et})")
            if BOZZA and mancanti:
                c += '\n<div class="da-scrivere-blocco">'
                for a, et, liv, s in mancanti:
                    h = "h2" if liv == 2 else "h3"
                    c += (f'\n<{h} id="{a}">{esc(et)}</{h}>\n<p class="da-scrivere">Da scrivere. '
                          f'{esc(s.get("descrizione", ""))}</p>')
                c += "\n</div>"

    # titoli senza id: id calcolato
    usati = set(re.findall(r'\sid="([^"]+)"', c))

    def aggiungi_id(m):
        if " id=" in m.group(2):
            return m.group(0)
        base = slug(m.group(3))
        i, nuovo = 2, base
        while nuovo in usati:
            nuovo, i = f"{base}-{i}", i + 1
        usati.add(nuovo)
        return f'<{m.group(1)} id="{nuovo}"{m.group(2)}>{m.group(3)}</{m.group(1)}>'
    c = re.sub(r"<(h[23])([^>]*)>(.*?)</\1>", aggiungi_id, c, flags=re.S)

    # icone, tabelle, link esterni
    def ic(m):
        return f'<span class="ic{m.group(1)}">{icona(m.group(2))}</span>'
    c = re.sub(r'<span class="ic([^"]*)" data-icona="([\w]+)"></span>', ic, c)
    c = re.sub(r'(<table\b.*?</table>)',
               r'<div class="tabella-scorri" tabindex="0" role="region" aria-label="Tabella">\1</div>',
               c, flags=re.S)
    c = re.sub(r'<a ((?:(?!>).)*?href="https?://[^"]+")(?![^>]*\brel=)', r'<a rel="noopener" \1', c)
    return c


def titoli_h2(corpo):
    return [(m.group(1), testo_puro(m.group(2)))
            for m in re.finditer(r'<h2 id="([^"]+)"[^>]*>(.*?)</h2>', corpo, re.S)]


# --- Parti comuni --------------------------------------------------------------------------
def versione_asset():
    """AAAAMMGG dell'ultima modifica di style.css / main.js / avvio.js (cache-busting stabile)."""
    t = max((SITO / "assets" / n).stat().st_mtime for n in ("style.css", "main.js", "avvio.js"))
    return datetime.date.fromtimestamp(t).strftime("%Y%m%d")


V = None
PROCEDURE = None  # procedure predefinite, lette da common/macro (genera_procedure.py)


def testa(pag):
    titolo = NOME if pag.percorso == "index.html" else f"{pag.titolo} – {NOME}"
    canon = "" if pag.percorso == "404.html" else \
        f'<link rel="canonical" href="{BASE_URL}{"" if pag.percorso == "index.html" else pag.percorso}">\n'
    robots = '<meta name="robots" content="noindex">\n' if pag.percorso == "404.html" else ""
    return f"""<!doctype html>
<html lang="it" data-radice="{pag.radice}">
<head>
<meta charset="utf-8">
{robots}<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(titolo)}</title>
<meta name="description" content="{esc(pag.meta.get('descrizione', ''))}">
<meta name="color-scheme" content="light">
<meta name="theme-color" content="{COLORE_TEMA}">
<meta name="referrer" content="no-referrer">
{canon}<link rel="icon" href="@/assets/favicon.svg" type="image/svg+xml">
<link rel="preload" href="@/assets/fonts/Roboto-Regular.ttf" as="font" type="font/ttf" crossorigin>
<link rel="stylesheet" href="@/assets/style.css?v={V}">
<script src="@/assets/avvio.js?v={V}"></script>
<script src="@/assets/main.js?v={V}" defer></script>
</head>
"""


def marchio():
    return ('<svg class="marchio-logo" viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
            '<rect width="24" height="24" rx="6" fill="#fff"/><path fill="#1F4E79" '
            'd="M10.2 4.5h3.6l5.4 15h-3.3l-1.1-3.3H9.2l-1.1 3.3H4.8zm-.1 9h3.8L12 7.8z"/></svg>')


def lista_nav(pag, con_icone=False):
    voci = []
    for k, et, href, ic in NAV:
        cur = ' aria-current="page"' if pag.percorso == href else (
            ' aria-current="true"' if pag.nav == k else "")
        i = icona(ic) if con_icone else ""
        voci.append(f'<li><a href="@/{href}"{cur}>{i}<span>{esc(et)}</span></a></li>')
    return "\n".join(voci)


def intestazione(pag):
    return f"""<body class="{'home' if pag.percorso == 'index.html' else 'interna'}{' sez-' + pag.sezione if pag.sezione else ''}">
<a class="salta" href="#contenuto">Vai al contenuto principale</a>
<header class="barra-alta">
<div class="barra-alta-riga">
<button type="button" class="btn-icona apri-cassetto" id="apri-cassetto" aria-controls="cassetto" aria-expanded="false" aria-label="Apri il menu">{icona("menu")}</button>
<a class="marchio" href="@/index.html">{marchio()}<span class="marchio-testi"><span class="marchio-nome">{NOME}</span><span class="marchio-esteso">{NOME_ESTESO}</span></span></a>
<nav class="nav-alto" aria-label="Sezioni del sito"><ul>
{lista_nav(pag)}
</ul></nav>
<button type="button" class="btn-icona apri-cerca" id="apri-cerca" aria-controls="dlg-cerca" aria-label="Cerca nel sito">{icona("search")}</button>
</div>
</header>
"""


def rotaia(pag, sezioni):
    """Colonna sinistra come il menu laterale di AURA (pillola sull'icona, etichetta sotto)."""
    s = SEZIONI[pag.sezione]
    voci = []
    for p in sezioni[pag.sezione]:
        cur = ' aria-current="page"' if p.percorso == pag.percorso else ""
        voci.append(f'<li><a class="rotaia-voce" href="@/{p.percorso}"{cur} title="{esc(p.titolo)}">'
                    f'<span class="pillola">{icona(p.icona)}</span><span class="rotaia-etichetta">{esc(p.breve)}</span></a></li>')
    return f"""<nav class="rotaia" aria-label="Pagine della sezione {esc(s['titolo'])}"><ul>
{chr(10).join(voci)}
</ul></nav>
"""


def albero_guida(pag, menu, id_lista="albero"):
    righe = [f'<ul class="albero-lista" id="{id_lista}">']
    cur_idx = ' aria-current="page"' if pag.percorso == "guida/index.html" else ""
    righe.append(f'<li class="albero-radice"><a href="@/guida/index.html"{cur_idx}>{icona("info")}<span>Menu completo</span></a></li>')

    def sotto(lista, file):
        if not lista:
            return ""
        out = ["<ul>"]
        for s in lista:
            out.append(f'<li><a href="@/{file}#{s["ancora"]}">{esc(s["etichetta"])}</a>{sotto(s.get("sottoschede", []), file)}</li>')
        out.append("</ul>")
        return "".join(out)
    for v in menu["voci"]:
        file = f"guida/{v['chiave']}.html"
        attiva = pag.percorso == file
        cur = ' aria-current="page"' if attiva else ""
        if v.get("schede"):
            righe.append(f'<li><details{" open" if attiva else ""}><summary>'
                         f'<span class="pillola">{icona(v["icona"])}</span><span>{esc(v["etichetta"])}</span></summary>'
                         f'<ul><li><a href="@/{file}"{cur}>Panoramica di {esc(v["etichetta"])}</a></li>'
                         + "".join(f'<li><a href="@/{file}#{s["ancora"]}">{esc(s["etichetta"])}</a>'
                                   f'{sotto(s.get("sottoschede", []), file)}</li>' for s in v["schede"])
                         + "</ul></details></li>")
        else:
            righe.append(f'<li><a class="albero-foglia" href="@/{file}"{cur}><span class="pillola">{icona(v["icona"])}</span>'
                         f'<span>{esc(v["etichetta"])}</span></a></li>')
    righe.append("</ul>")
    return "\n".join(righe)


def pannello_albero(pag, menu):
    return f"""<nav class="albero" aria-label="Menu della Guida">
<p class="albero-titolo">Menu della Guida</p>
<div class="albero-strumenti"><button type="button" class="btn-testo" data-albero="apri">Espandi tutto</button><button type="button" class="btn-testo" data-albero="chiudi">Comprimi tutto</button></div>
{albero_guida(pag, menu)}
</nav>
"""


def cassetto(pag, sezioni, menu):
    """Menu a cassetto (mobile): sezioni del sito, pagine della sezione, albero della Guida."""
    parti = [f'<nav aria-label="Sezioni del sito (menu)"><ul class="cassetto-lista">{lista_nav(pag, True)}</ul></nav>']
    if pag.sezione in ("manuale", "per"):
        voci = "".join(
            f'<li><a href="@/{p.percorso}"{" aria-current=" + chr(34) + "page" + chr(34) if p.percorso == pag.percorso else ""}>'
            f'{icona(p.icona)}<span>{esc(p.titolo)}</span></a></li>' for p in sezioni[pag.sezione])
        parti.append(f'<h2 class="cassetto-sez">{esc(SEZIONI[pag.sezione]["titolo"])}</h2>'
                     f'<nav aria-label="Pagine della sezione (menu)"><ul class="cassetto-lista">{voci}</ul></nav>')
    if pag.sezione == "guida":
        parti.append('<h2 class="cassetto-sez">Menu della Guida</h2><nav aria-label="Menu della Guida (menu)" class="albero">'
                     + albero_guida(pag, menu, "albero-cassetto") + "</nav>")
    return f"""<dialog class="cassetto" id="cassetto" aria-label="Menu">
<div class="cassetto-testa"><span class="marchio-nome">{NOME}</span>
<button type="button" class="btn-icona chiudi-dialogo" aria-label="Chiudi il menu">{icona("close")}</button></div>
{chr(10).join(parti)}
</dialog>
"""


def dialogo_cerca():
    return f"""<dialog class="dlg-cerca" id="dlg-cerca" aria-labelledby="t-cerca">
<div class="cerca-testa" role="search">
<h2 id="t-cerca" class="vh">Cerca nel sito</h2>
{icona("search")}
<label for="cerca-q" class="vh">Testo da cercare</label>
<input id="cerca-q" type="search" autocomplete="off" spellcheck="false" placeholder="Cerca nel sito (es. visure, OdL, Keycloak)">
<button type="button" class="btn-icona chiudi-dialogo" aria-label="Chiudi la ricerca">{icona("close")}</button>
</div>
<p id="cerca-stato" class="cerca-stato" role="status" aria-live="polite"></p>
<ul id="cerca-risultati" class="cerca-risultati"></ul>
</dialog>
<template id="icone-js"><span data-n="copia">{icona("content_copy")}</span><span data-n="chiudi">{icona("close")}</span></template>
"""


def piede():
    anno = datetime.date.today().year
    return f"""<footer class="piede">
<div class="piede-griglia">
<div class="piede-col piede-intro">
<p class="piede-marchio">{marchio()}<span><strong>{NOME}</strong> – {NOME_ESTESO}</span></p>
<p>Software libero per gli uffici tecnici delle aziende sanitarie e degli enti pubblici, distribuito con licenza GNU AGPL&nbsp;v3 o successiva. Deriva da <a href="https://github.com/francesco74/atti-pa" rel="noopener">atti-pa – Francesco Bertozzi</a> (versione modificata).</p>
</div>
<div class="piede-col">
<h2>Il progetto</h2>
<ul>
<li><a href="@/novita.html">Novità</a></li>
<li><a href="@/macro.html">Macro e procedure guidate</a></li>
<li><a href="@/licenza.html">Licenza AGPL</a></li>
<li><a href="@/privacy.html">Privacy</a></li>
<li><a href="{REPO}" rel="noopener">Codice su GitHub</a></li>
<li><a href="@/per-gli-llm.html">File per gli assistenti AI</a></li>
<li><a href="@/contatti.html">Contatti</a></li>
</ul>
</div>
<div class="piede-col">
<h2>Progetti affini</h2>
<ul>
<li><a href="{EUGENIO}" rel="noopener">EuGEnio</a></li>
<li><a href="{PSEUDOMANIA}" rel="noopener">Pseudomania</a></li>
</ul>
</div>
</div>
<div class="piede-fondo">
<p>Un progetto <strong>Stato Critico</strong> · © {anno} gli autori di AURA · Questo sito non usa cookie, non traccia i visitatori e non carica risorse da terzi.</p>
</div>
</footer>
"""


def briciole(pag):
    voci = ['<li><a href="@/index.html">Presentazione</a></li>']
    if pag.sezione:
        s = SEZIONI[pag.sezione]
        idx = f"{pag.sezione}/index.html"
        if pag.percorso != idx:
            voci.append(f'<li><a href="@/{idx}">{esc(s["titolo"])}</a></li>')
    voci.append(f'<li aria-current="page">{esc(pag.titolo)}</li>')
    return f'<nav class="briciole" aria-label="Percorso"><ol>{"".join(voci)}</ol></nav>'


def barra_schede(corpo):
    """Barra delle schede come BarraSchede di AURA: le <h2> della pagina."""
    h2 = titoli_h2(corpo)
    if len(h2) < 2:
        return ""
    voci = "".join(f'<li><a href="#{a}">{esc(t)}</a></li>' for a, t in h2)
    return (f'<nav class="barra-schede" aria-label="In questa pagina"><ul>{voci}</ul></nav>')


def paginazione(pag, sezioni):
    if not pag.sezione:
        return ""
    elenco = sezioni[pag.sezione]
    i = next(k for k, p in enumerate(elenco) if p.percorso == pag.percorso)
    parti = []
    if i > 0:
        p = elenco[i - 1]
        parti.append(f'<a class="pag-prec" href="@/{p.percorso}">{icona("chevron_left")}<span><small>Precedente</small>{esc(p.titolo)}</span></a>')
    if i + 1 < len(elenco):
        p = elenco[i + 1]
        parti.append(f'<a class="pag-succ" href="@/{p.percorso}"><span><small>Successiva</small>{esc(p.titolo)}</span>{icona("chevron_right")}</a>')
    return f'<nav class="paginazione" aria-label="Pagine della sezione">{"".join(parti)}</nav>' if parti else ""


def indice_sezione(pag, sezioni):
    """Schede con icona delle pagine di una sezione (manuale/index, per/index)."""
    voci = []
    for p in sezioni[pag.sezione][1:]:
        voci.append(f'<a class="scheda-link" href="@/{p.percorso}"><span class="ic">{icona(p.icona)}</span>'
                    f'<strong>{esc(p.titolo)}</strong><span>{p.meta.get("breve") or esc(p.meta.get("descrizione", ""))}</span></a>')
    return f'<h2 id="pagine">Le pagine</h2>\n<div class="schede-griglia">{"".join(voci)}</div>'


def pannello_menu(menu):
    """guida/index.html: il pannello «Menu» come quello di EuGEnio."""
    blocchi = []
    for v in menu["voci"]:
        file = f"{v['chiave']}.html"

        def lista(sch):
            if not sch:
                return ""
            return "<ul>" + "".join(
                f'<li><a href="{file}#{s["ancora"]}">{esc(s["etichetta"])}</a>'
                f'{" <span class=" + chr(34) + "in-arrivo" + chr(34) + ">In arrivo</span>" if s.get("in_arrivo") else ""}'
                f'{lista(s.get("sottoschede", []))}</li>' for s in sch) + "</ul>"
        desc = f'<p>{esc(v["descrizione"])}</p>' if v.get("descrizione") else ""
        blocchi.append(f'<section class="menu-voce" aria-labelledby="menu-{v["chiave"]}">'
                       f'<h3 id="menu-{v["chiave"]}"><a href="{file}"><span class="pillola">{icona(v["icona"])}</span>{esc(v["etichetta"])}</a></h3>'
                       f'{desc}{lista(v.get("schede", []))}</section>')
    return f'<h2 id="menu">Menu</h2>\n<div class="pannello-menu">{"".join(blocchi)}</div>'


def pagina_formazione():
    """Deck PDF da _build/dati/formazione.json (scritto da genera_deck.py)."""
    f = DATI / "formazione.json"
    if not f.exists():
        problema("formazione.json non c'è ancora: lancia python3 sito/_build/genera_deck.py")
        return '<p class="da-scrivere">Deck in preparazione.</p>'
    d = json.loads(f.read_text(encoding="utf-8"))
    out = []
    for g in d.get("gruppi", []):
        deck = [x for x in d.get("deck", []) if x["gruppo"] == g["chiave"]]
        if not deck:
            continue
        schede = []
        for x in deck:
            img = immagine(x["anteprima"], f"Copertina del deck {x['titolo']}", zoom=False,
                           contesto="formazione.json")
            schede.append(
                f'<li class="deck"><div class="deck-anteprima">{img}</div><div class="deck-testo">'
                f'<h3 id="deck-{esc(x["nome"])}">{esc(x["titolo"])}</h3><p>{esc(x.get("descrizione", ""))}</p>'
                f'<p class="deck-dati">{x["slide"]} slide · PDF {esc(x["dimensione"])}</p>'
                f'<p><a class="btn btn-pieno" href="@/{esc(x["file"])}" download>{icona("download")}'
                f'Scarica PDF<span class="vh">: {esc(x["titolo"])}</span></a></p></div></li>')
        desc = f'<p>{esc(g["descrizione"])}</p>' if g.get("descrizione") else ""
        out.append(f'<h2 id="{esc(g["chiave"])}">{esc(g["titolo"])}</h2>{desc}'
                   f'<ul class="deck-griglia">{"".join(schede)}</ul>')
    return "\n".join(out)


def pagina_link():
    f = DATI / "link.json"
    if not f.exists():
        problema("link.json non c'è ancora: la pagina Link è vuota")
        return '<p class="da-scrivere">Elenco in preparazione.</p>'
    d = json.loads(f.read_text(encoding="utf-8"))
    out = []
    for g in d.get("gruppi", []):
        voci = []
        for v in g.get("voci", []):
            if not v.get("url", "").startswith("https://"):
                errore(f"link.json: {v.get('nome')}: url non https")
            uso = f'<span class="link-uso">{esc(v["usato_in"])}</span>' if v.get("usato_in") else ""
            voci.append(f'<li><a href="{esc(v["url"])}" rel="noopener">{esc(v["nome"])}</a>{uso}'
                        f'<p>{v.get("descrizione", "")}</p></li>')
        desc = f'<p>{g["descrizione"]}</p>' if g.get("descrizione") else ""
        out.append(f'<h2 id="{esc(g["chiave"])}">{esc(g["titolo"])}</h2>{desc}<ul class="elenco-link">{"".join(voci)}</ul>')
    return "\n".join(out)


def componi(pag, sezioni, menu):
    corpo = prepara_corpo(pag, menu)
    if pag.percorso in ("manuale/index.html", "per/index.html"):
        corpo += "\n" + indice_sezione(pag, sezioni)
    if pag.percorso == "guida/index.html":
        corpo += "\n" + pannello_menu(menu)
    if pag.percorso == "formazione.html":
        corpo += "\n" + pagina_formazione()
    if pag.percorso == "link.html":
        corpo += "\n" + pagina_link()
    pag.corpo_finale = corpo

    if pag.percorso == "index.html":
        # il titolo dell'eroe è il titolo principale della pagina (un solo <h1> anche nella home)
        corpo = re.sub(r'<h2( id="eroe-titolo"[^>]*)>(.*?)</h2>', r'<h1\1>\2</h1>', corpo, count=1, flags=re.S)
        main = f'<main id="contenuto" tabindex="-1" class="principale-home">\n<!--inizio-contenuto-->\n{corpo}\n<!--fine-contenuto-->\n</main>\n'
        disp = ""
    else:
        ic = f'<span class="h1-icona">{icona(pag.icona)}</span>' if pag.icona else ""
        lead = f'<p class="lead">{pag.meta["lead"]}</p>'.replace("@@PROCEDURE@@", str(len(PROCEDURE.tutte))) if pag.meta.get("lead") else ""
        laterali = ""
        disp = "disp"
        if pag.sezione in ("manuale", "per"):
            laterali = rotaia(pag, sezioni)
            disp += " con-rotaia"
        elif pag.sezione == "guida":
            laterali = pannello_albero(pag, menu)
            disp += " con-albero"
        main = f"""<div class="{disp}">
{laterali}<main id="contenuto" tabindex="-1" class="principale">
<div class="barra-voce">{icona(pag.icona or "info")}{briciole(pag)}</div>
<article class="articolo">
<h1>{ic}<span>{esc(pag.titolo)}</span></h1>
{lead}
{barra_schede(corpo)}
<!--inizio-contenuto-->
{corpo}
<!--fine-contenuto-->
{paginazione(pag, sezioni)}
</article>
</main>
</div>
"""
    out = testa(pag) + intestazione(pag) + main + piede() + cassetto(pag, sezioni, menu) + dialogo_cerca() + \
        '<p id="annuncio" class="vh" role="status" aria-live="polite"></p>\n</body>\n</html>\n'
    # percorsi @/ → relativi alla pagina
    return re.sub(r'(href|src)="@/', lambda m: f'{m.group(1)}="{pag.radice}', out)


# --- Controlli -----------------------------------------------------------------------------
def controlla(scritte):
    ancore_mancanti = {}  # (file, ancora) -> pagine che la richiamano: un solo errore per bersaglio
    ids = {}
    for f, testo in scritte.items():
        ids[f] = set(re.findall(r'\sid="([^"]+)"', testo))
    for f, testo in scritte.items():
        rel = f.relative_to(SITO).as_posix()
        if "@/" in re.sub(r"<pre.*?</pre>|<code.*?</code>", "", testo, flags=re.S):
            errore(f"{rel}: percorso @/ non risolto (fuori da href/src?)")
        for attr, url in re.findall(r'\s(href|src)="([^"]*)"', testo):
            if re.match(r"(https?:|mailto:|tel:|data:)", url) or url == "":
                continue
            percorso, _, ancora = url.partition("#")
            percorso = percorso.split("?")[0]
            if percorso.startswith("/"):
                dest = SITO / percorso.lstrip("/")
            elif percorso:
                dest = (f.parent / percorso).resolve()
            else:
                dest = f
            if dest.is_dir():
                dest = dest / "index.html"
            if not dest.exists():
                errore(f"{rel}: {attr} verso file mancante «{url}»")
                continue
            if ancora and dest.suffix == ".html":
                bersaglio = ids.get(dest)
                if bersaglio is None:
                    bersaglio = set(re.findall(r'\sid="([^"]+)"', dest.read_text(encoding="utf-8")))
                if ancora not in bersaglio:
                    ancore_mancanti.setdefault((dest.relative_to(SITO).as_posix(), ancora), set()).add(rel)
        doppi = [i for i in set(re.findall(r'\sid="([^"]+)"', testo))
                 if len(re.findall(rf'\sid="{re.escape(i)}"', testo)) > 1]
        for i in doppi:
            errore(f"{rel}: id duplicato «{i}»")
    for (dest, anc), da in sorted(ancore_mancanti.items()):
        elenco = sorted(da)
        altri = f" e altre {len(elenco) - 3}" if len(elenco) > 3 else ""
        errore(f"ancora mancante «{dest}#{anc}», richiamata da {', '.join(elenco[:3])}{altri}")


def indice_ricerca(pagine):
    voci = []
    for p in pagine:
        if p.percorso == "404.html":
            continue
        corpo = re.sub(r'<div class="img-mancante.*?</div>|<p class="car-passo">.*?</p>|<svg.*?</svg>', " ",
                       p.corpo_finale, flags=re.S)
        voci.append({"t": p.titolo, "u": p.percorso, "s": "", "x": testo_puro(
            p.meta.get("descrizione", "") + " " + re.split(r'<h2 ', corpo)[0])[:500]})
        for m in re.finditer(r'<h2 id="([^"]+)"[^>]*>(.*?)</h2>(.*?)(?=<h2 |\Z)', corpo, re.S):
            voci.append({"t": p.titolo, "u": f"{p.percorso}#{m.group(1)}", "s": testo_puro(m.group(2)),
                         "x": testo_puro(m.group(3))[:600]})
    (SITO / "cerca.json").write_text(json.dumps(voci, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(voci)


# --- Principale ----------------------------------------------------------------------------
def main():
    global V, PROCEDURE
    V = versione_asset()
    menu = carica_menu()
    PROCEDURE = genera_procedure.Procedure(errore)
    sezioni = {}
    for nome, s in SEZIONI.items():
        elenco = [Pagina(f"{nome}/index.html", nome, nome, s["icona"], "Indice" if nome != "guida" else "Menu")]
        if nome == "guida":
            for v in menu["voci"]:
                elenco.append(Pagina(f"guida/{v['chiave']}.html", "guida", "guida", v["icona"], v["etichetta"]))
        else:
            for sl, breve, ic in s["pagine"]:
                elenco.append(Pagina(f"{nome}/{sl}.html", nome, nome, ic, breve))
        sezioni[nome] = elenco
    pagine = [Pagina("index.html", None, "index", "home")]
    for el in sezioni.values():
        pagine += el
    for f, ic in SINGOLE:
        pagine.append(Pagina(f, None, f[:-5], ic))
    pagine.append(Pagina("404.html", None, None, "warning"))

    scritte = {}
    for p in pagine:
        testo = componi(p, sezioni, menu)
        dest = SITO / p.percorso
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(testo, encoding="utf-8")
        scritte[dest.resolve()] = testo
    import genera_agenti  # file per gli assistenti AI (AURA_PER_AGENTI.md, llms.txt): dopo le pagine, prima dei controlli
    agenti = genera_agenti.genera(sys.modules[__name__], pagine, menu, scritte) or {}
    n = indice_ricerca(pagine)
    controlla(scritte)
    for a in AVVISI:
        print("AVVISO", a)
    for e in ERRORI:
        print("ERRORE", e)
    print(f"{len(pagine)} pagine generate, {n} voci nell'indice di ricerca, asset ?v={V}"
          f"{' (bozza)' if BOZZA else ''}; AURA_PER_AGENTI.md {agenti.get('md_kb', '?')} kB, "
          f"{agenti.get('strumenti', '?')} strumenti MCP. Errori: {len(ERRORI)}, avvisi: {len(AVVISI)}.")
    return 1 if ERRORI else 0


if __name__ == "__main__":
    sys.exit(main())
