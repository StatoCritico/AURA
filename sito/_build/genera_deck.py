#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deck di formazione del sito di AURA: slide 16:9 (1280×720) in PDF, con l'aspetto del sito.

Uso (da qualsiasi cartella):
    python3 sito/_build/genera_deck.py                  tutti i deck
    python3 sito/_build/genera_deck.py --solo patrimonio    un deck (nome, es. «patrimonio»,
                                                        «per-rup», oppure «riferimento-patrimonio»);
                                                        si può ripetere
    python3 sito/_build/genera_deck.py --cambiati       solo i deck i cui contenuti sono cambiati
    python3 sito/_build/genera_deck.py --elenco         elenca i deck e termina
Poi: python3 sito/_build/genera.py (rigenera formazione.html da _build/dati/formazione.json).

Legge gli stessi contenuti del sito (nessun testo scritto qui):
    Guide di riferimento (funzioni): _build/dati/menu.json + _build/pagine/guida/<voce>.html
        una sezione per scheda: primo paragrafo/elenco come punti, figure come immagini
    Guide all'uso (processi): _build/pagine/manuale/*.html, avvio-rapido.html, per/*.html
        caroselli _build/dati/caroselli/*.json (una slide per diapositiva) + passi numerati
        (<ol class="passi">) + sezioni di testo. I caroselli con «_segnaposto» si saltano (avviso).
Scrive:
    sito/formazione/<gruppo>-<nome>.pdf           (gruppo: riferimento | uso)
    sito/assets/img/formazione/<nome>.webp        anteprima della copertina
    sito/_build/dati/formazione.json              elenco per la pagina formazione.html
Richiede: Python 3, Playwright (pacchetto Python) con Chrome in /usr/bin/google-chrome,
Pillow (con WebP), pdftoppm (poppler) per le anteprime; qpdf facoltativo (compressione).
"""
import argparse
import datetime
import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import genera as G  # noqa: E402  (stessi dati, icone e regole del generatore del sito)

SITO = G.SITO
DATI = G.DATI
PAGINE = G.PAGINE
OUT = SITO / "formazione"
ANTEPRIME = SITO / "assets" / "img" / "formazione"
ELENCO = DATI / "formazione.json"
CACHE = Path(tempfile.gettempdir()) / "aura-deck-cache"
CHROME = "/usr/bin/google-chrome"
SITO_URL = G.BASE_URL.rstrip("/")

GRUPPI = {
    "riferimento": ("Guide di riferimento", "Le funzioni di AURA voce per voce, scheda per scheda."),
    "uso": ("Guide all'uso", "I percorsi di lavoro: flussi del Manuale, Avvio rapido e ruoli."),
}
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
        "settembre", "ottobre", "novembre", "dicembre"]
AVVISI = []


# Descrizioni scritte a mano per i deck che uniscono più voci.
DESCRIZIONI_DECK = {
    "manutenzione-energia": "Le voci Manutenzione ed Energia: elenco degli edifici con ricerca e filtro per ambito e, a fianco, la mappa che vola sull'edificio scelto, in 2D, 3D o Modello (tetti e finestre).",
}


def avviso(msg):
    AVVISI.append(msg)
    print("AVVISO", msg)


esc = G.esc
testo_puro = G.testo_puro


# --- Testo ----------------------------------------------------------------------------------
CLASSI_OK = {"tasto", "percorso", "perm", "usa", "mostra", "nonconf", "inattivo", "in-arrivo"}


def pulisci(h):
    """HTML in linea essenziale: grassetto, corsivo, codice, tasti, percorsi, permessi."""
    h = re.sub(r"<!--.*?-->", "", h, flags=re.S)
    h = re.sub(r'<span class="ic[^"]*" data-icona="\w+"></span>', "", h)
    h = re.sub(r"<br\s*/?>", " ", h)
    h = h.replace("@@REPO@@", G.REPO)

    def tag(m):
        chiusura, nome, attr = m.group(1), m.group(2).lower(), m.group(3) or ""
        if nome in ("strong", "b", "em", "i", "code"):
            return f"<{chiusura}{nome}>"
        if nome == "kbd":
            return f"<{chiusura}code>"
        if nome == "span":
            if chiusura:
                return "</span>"
            c = re.search(r'class="([^"]*)"', attr)
            classi = [x for x in (c.group(1).split() if c else []) if x in CLASSI_OK]
            return f'<span class="{" ".join(classi)}">' if classi else "<span>"
        return " " if nome in ("p", "li", "div", "td", "th", "tr", "ul", "ol") else ""
    h = re.sub(r"<(/?)([a-zA-Z0-9]+)([^>]*)>", tag, h)
    return re.sub(r"\s+", " ", h).strip()


def frasi(h):
    parti = re.split(r'(?<=[.!?])\s+(?=[A-ZÀ-Ý«"(<])', h)
    out = []
    for p in (x.strip() for x in parti):
        if not p:
            continue
        # abbreviazioni: «es.», «ecc.», «art.», «n.», «cfr.», «pag.», «D.Lgs.», «Ing.», «Arch.»
        if out and re.search(r"(\b(es|ecc|art|artt|n|nn|cfr|pag|pagg|ad|ing|arch|dott|geom|sig|lgs|d|p)\.|\b[A-Z]\.)$",
                             testo_puro(out[-1]), re.I):
            out[-1] += " " + p
        else:
            out.append(p)
    return out


def accorcia(h, limite):
    """Al massimo `limite` caratteri visibili, tagliando su una frase o su una parola."""
    if len(testo_puro(h)) <= limite:
        return h
    out = ""
    for f in frasi(h):
        if len(testo_puro(out + " " + f)) > limite:
            break
        out = (out + " " + f).strip()
    if out:
        return out
    t = testo_puro(h)[:limite].rsplit(" ", 1)[0].rstrip(",;:–-")
    return esc(t) + "…"


def url_sito(href):
    """@/guida/x.html#a → https://aura.statocritico.it/guida/x.html#a"""
    if href.startswith("@/"):
        return f"{SITO_URL}/{href[2:]}"
    return href


def punti_da(h, budget, max_punti=4, max_punto=170):
    """Punti brevi dal testo di una sezione (paragrafi → frasi, elenchi → voci), in ordine."""
    h = re.sub(r"<table\b.*?</table>", " ", h, flags=re.S)
    h = re.sub(r'<ol class="passi">.*?</ol>', " ", h, flags=re.S)
    h = re.sub(r"<pre\b.*?</pre>", " ", h, flags=re.S)
    h = re.sub(r'<p class="chi">.*?</p>', " ", h, flags=re.S)
    candidati = []
    primo_par = True
    for m in re.finditer(r"<(p|li)\b[^>]*>(.*?)</\1>", h, re.S):
        tipo, inner = m.group(1), m.group(2)
        if tipo == "li":
            inner = re.sub(r"<(ul|ol)\b.*", "", inner, flags=re.S)  # niente sotto-elenchi
        t = pulisci(inner)
        pt = testo_puro(t)
        if len(pt) < 25 and tipo == "p":
            continue   # etichette («Comandi») e frasi monche
        if tipo == "p" and pt.endswith(":"):
            continue
        if tipo == "p":
            fs = frasi(t)
            candidati += fs[:2] if primo_par else fs[:1]
            primo_par = False
        else:
            candidati.append(t)
    out, tot = [], 0
    for c in candidati:
        c = accorcia(c, max_punto)
        n = len(testo_puro(c))
        if not n:
            continue
        if out and tot + n > budget:
            break
        out.append(c)
        tot += n
        if len(out) >= max_punti:
            break
    return out


# --- Immagini -------------------------------------------------------------------------------
def prepara_immagine(rel):
    """JPEG ricampionato (max 1600 px di larghezza) in cache; (percorso, larghezza, altezza) o None."""
    from PIL import Image
    src = SITO / "assets" / "img" / rel
    if not src.exists():
        return None
    if src.suffix == ".svg":   # vettoriale: va nel PDF così com'è
        d = G.dimensioni(src) or (1280, 720)
        return src, d[0], d[1]
    st = src.stat()
    chiave = hashlib.sha1(f"{rel}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:16]
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / f"{chiave}.jpg"
    meta = CACHE / f"{chiave}.json"
    if dest.exists() and meta.exists():
        w, h = json.loads(meta.read_text())
        return dest, w, h
    im = Image.open(src)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        fondo = Image.new("RGB", im.size, (255, 255, 255))
        fondo.paste(im, mask=im.split()[-1])
        im = fondo
    else:
        im = im.convert("RGB")
    if im.width > 1600:
        im = im.resize((1600, round(im.height * 1600 / im.width)), Image.LANCZOS)
    im.save(dest, "JPEG", quality=80, optimize=True, progressive=False)
    meta.write_text(json.dumps([im.width, im.height]))
    return dest, im.width, im.height


def figure_in(h):
    """Figure di un frammento: [(posizione, rel, alt, didascalia)]."""
    out = []
    for m in re.finditer(r"<!--\s*figura:\s*(.*?)\s*-->", h, re.S):
        p = [x.strip() for x in m.group(1).split("|")]
        out.append((m.start(), m.end(), p[0], p[1] if len(p) > 1 else "", p[2] if len(p) > 2 else ""))
    for m in re.finditer(r'<img\b[^>]*\bsrc="@/assets/img/([^"]+)"[^>]*>', h):
        alt = re.search(r'alt="([^"]*)"', m.group(0))
        out.append((m.start(), m.end(), m.group(1), html.unescape(alt.group(1)) if alt else "", ""))
    return sorted(out)


# --- Modello del deck -----------------------------------------------------------------------
def slide(tipo, **k):
    k["tipo"] = tipo
    return k


def contenuto(titolo, punti, img=None, alt="", eyebrow="", chi="", link=None, icona=None):
    return slide("contenuto", titolo=titolo, punti=punti, img=img, alt=alt, eyebrow=eyebrow, chi=chi,
                 link=link, icona=icona)


# --- Guide di riferimento -------------------------------------------------------------------
RIFERIMENTO = [  # nome, voci di menu.json, titolo (None = etichetta della voce)
    ("patrimonio", ["patrimonio"], None),
    ("bim", ["bim"], None),
    ("contratti", ["programmazione", "contratti"], "Programmazione e Contratti"),
    ("contabilita", ["contabilita"], None),
    ("atti", ["atti"], "Atti e Assistente"),
    ("procedimento", ["procedimento"], None),
    ("manutenzione-energia", ["manutenzione", "prevenzione_incendi", "energia"], "Manutenzione, prev. incendi ed energia"),
    ("archivi", ["archivi"], None),
    ("trasparenza", ["trasparenza"], None),
    ("strumenti", ["strumenti"], None),
    ("amministrazione", ["amministrazione"], None),
    ("home", ["home"], None),
]


def sezioni_h2(corpo):
    """[(id, titolo, html fino alla h2 successiva)]"""
    ms = list(re.finditer(r'<h2\b([^>]*)>(.*?)</h2>', corpo, re.S))
    out = []
    for i, m in enumerate(ms):
        fine = ms[i + 1].start() if i + 1 < len(ms) else len(corpo)
        ida = re.search(r'id="([^"]+)"', m.group(1))
        out.append((ida.group(1) if ida else G.slug(m.group(2)), pulisci(m.group(2)), corpo[m.end():fine]))
    return out


def blocchi_h3(h):
    """[(titolo h3 o None, html)]"""
    ms = list(re.finditer(r'<h3\b[^>]*>(.*?)</h3>', h, re.S))
    out = [(None, h[:ms[0].start()] if ms else h)]
    for i, m in enumerate(ms):
        fine = ms[i + 1].start() if i + 1 < len(ms) else len(h)
        out.append((pulisci(m.group(1)), h[m.end():fine]))
    return out


def unita_sezione(etichetta, h, eyebrow, chi, icona, descr_ripiego="", tetto=4):
    """Slide di una scheda: la principale + figure e sotto-sezioni (al massimo `tetto`)."""
    candidati = []   # (ordine, ha_figura, slide)
    for nb, (t3, bh) in enumerate(blocchi_h3(h)):
        figs = figure_in(bh)
        if not figs:
            testo = bh
            if nb == 0 or testo_puro(re.sub(r"<!--.*?-->", "", testo, flags=re.S)):
                candidati.append((nb * 100, False, dict(titolo=t3 or etichetta, testo=testo, fig=None)))
            continue
        for i, (a, b, rel, alt, cap) in enumerate(figs):
            fine = figs[i + 1][0] if i + 1 < len(figs) else len(bh)
            testo = (bh[:a] if i == 0 else "") + bh[b:fine]
            if not testo_puro(re.sub(r"<!--.*?-->", "", testo, flags=re.S)) and cap:
                testo = f"<p>{cap}</p>"
            if i == 0:
                titolo = t3 or etichetta
            else:
                titolo = testo_puro(cap) if cap and len(testo_puro(cap)) < 70 else (t3 or etichetta)
            candidati.append((nb * 100 + i, True, dict(titolo=titolo, testo=testo, fig=(rel, alt))))
    if not candidati:
        return []
    scelti = [candidati[0]]
    resto = sorted(candidati[1:], key=lambda c: (not c[1], c[0]))[:max(0, tetto - 1)]
    scelti += sorted(resto, key=lambda c: c[0])
    out = []
    for n, (_, _, u) in enumerate(scelti):
        img = u["fig"][0] if u["fig"] else None
        budget = 480 if img else 820
        punti = punti_da(u["testo"], budget, max_punti=4 if img else 5)
        if n == 0 and not punti and descr_ripiego:
            punti = [esc(descr_ripiego)]
        if img and (not punti or (len(punti) == 1 and testo_puro(punti[0]) == testo_puro(u["titolo"]))) \
                and u["fig"][1]:
            punti = [esc(accorcia(esc(u["fig"][1]), 200))]
        if not punti and not img:
            continue
        ey = eyebrow if n == 0 or u["titolo"] == etichetta else f"{eyebrow} · {etichetta}"
        out.append(contenuto(u["titolo"], punti, img=img, alt=u["fig"][1] if u["fig"] else "",
                             eyebrow=ey, chi=chi if n == 0 else "", icona=icona))
    return out


def chi_di(h):
    m = re.search(r'<p class="chi">(.*?)</p>', h, re.S)
    return accorcia(pulisci(m.group(1)), 200) if m else ""


def deck_riferimento(nome, chiavi, titolo, menu):
    voci = [v for v in menu["voci"] if v["chiave"] in chiavi]
    titolo = titolo or voci[0]["etichetta"]
    sezioni = []
    descr = []
    for v in voci:
        pagina = f"guida/{v['chiave']}.html"
        meta, corpo = G.leggi(pagina)
        descr.append(v.get("descrizione") or meta.get("descrizione", ""))
        h2 = {i: (t, h) for i, t, h in sezioni_h2(corpo)}
        schede = v.get("schede", [])
        multi = len(voci) > 1
        tetto = 4 if len(schede) <= 6 else 3
        if multi or not schede:
            # introduzione della voce (testo prima della prima h2) se è sostanziosa
            intro = re.split(r"<h2\b", corpo, maxsplit=1)[0]
            p = punti_da(intro, 820, 5)
            if p and multi:
                sezioni.append({"titolo": v["etichetta"], "icona": v["icona"], "slides": [
                    contenuto(v["etichetta"], p, eyebrow=titolo, chi=chi_di(intro), icona=v["icona"])]})
        if schede:
            for s in schede:
                anc = s["ancora"]
                ey = v["etichetta"]
                if s.get("in_arrivo"):
                    ey += " · In arrivo"
                if anc in h2:
                    _, h = h2[anc]
                    sl = unita_sezione(s["etichetta"], h, ey, chi_di(h), v["icona"],
                                       s.get("descrizione", ""), tetto)
                else:
                    sl = []
                if not sl:
                    if anc not in h2:
                        avviso(f"{pagina}: scheda #{anc} non ancora scritta: slide dalla descrizione di menu.json")
                    p = [esc(s.get("descrizione", ""))] if s.get("descrizione") else []
                    p += [f"<strong>{esc(ss['etichetta'])}</strong>: {esc(ss.get('descrizione', ''))}"
                          for ss in s.get("sottoschede", [])][:4]
                    sl = [contenuto(s["etichetta"], p or ["Scheda in preparazione."], eyebrow=ey,
                                    icona=v["icona"])]
                sezioni.append({"titolo": s["etichetta"], "icona": v["icona"], "slides": sl})
        else:
            if not h2:
                avviso(f"{pagina}: pagina ancora vuota")
            for i, (t, h) in h2.items():
                if i.startswith("vedi-anche"):
                    continue
                sl = unita_sezione(t, h, v["etichetta"], chi_di(h), v["icona"], tetto=3)
                if sl:
                    sezioni.append({"titolo": t, "icona": v["icona"], "slides": sl})
    pagine = [f"guida/{v['chiave']}.html" for v in voci]
    return {
        "nome": nome, "gruppo": "riferimento", "titolo": titolo,
        "sottotitolo": "Guida di riferimento: " + ", ".join(
            testo_puro(s["titolo"]) for s in sezioni[:6]) + ("…" if len(sezioni) > 6 else ""),
        "descrizione": DESCRIZIONI_DECK.get(nome) or " ".join(d for d in descr if d) or f"Le schede di {titolo}.",
        "icona": voci[0]["icona"], "pagine": pagine, "sezioni": sezioni, "vedi": [],
    }


# --- Guide all'uso --------------------------------------------------------------------------
def carica_carosello(cid):
    f = DATI / "caroselli" / f"{cid}.json"
    if not f.exists():
        avviso(f"carosello mancante: {cid}")
        return None
    c = json.loads(f.read_text(encoding="utf-8"))
    if c.get("_segnaposto"):
        avviso(f"carosello {cid} ancora segnaposto: saltato")
        return None
    return c


def slides_carosello(c, eyebrow):
    out = []
    diap = c.get("diapositive", [])
    for i, d in enumerate(diap, 1):
        ey = f"{eyebrow} · Passo {i} di {len(diap)}" if c.get("tipo") == "passi" else eyebrow
        punti = [accorcia(f, 200) for f in frasi(pulisci(d.get("testo", "")))][:3]
        link = (d.get("etichetta_link") or "Approfondisci", url_sito(d["link"])) if d.get("link") else None
        img = d.get("img")
        if img and not (SITO / "assets" / "img" / img).exists():
            avviso(f"immagine mancante assets/img/{img}: slide senza immagine")
            img = None
        out.append(contenuto(pulisci(d.get("titolo", "")), punti, img=img, alt=d.get("alt", ""),
                             eyebrow=ey, link=link, icona=c.get("icona")))
    return out


def slides_passi(titolo, h, eyebrow, icona):
    m = re.search(r'<ol class="passi"[^>]*>(.*?)</ol>', h, re.S)
    if not m:
        return []
    passi = []
    for li in re.findall(r"<li\b[^>]*>(.*?)</li>", m.group(1), re.S):
        t = pulisci(li)
        tm = re.match(r"<strong>(.*?)</strong>\s*(.*)", t, re.S)
        if tm:
            passi.append((tm.group(1).rstrip(". "), accorcia(tm.group(2), 230)))
        else:
            passi.append(("", accorcia(t, 260)))
    out = []
    n_sl = -(-len(passi) // 3)
    tagli = [round(i * len(passi) / n_sl) for i in range(n_sl + 1)]  # gruppi equilibrati (3-3-2-2…)
    for k, k2 in zip(tagli, tagli[1:]):
        gruppo = [(k + j + 1, a, b) for j, (a, b) in enumerate(passi[k:k2])]
        out.append(slide("passi", titolo=titolo, eyebrow=f"{eyebrow} · passi {k + 1}–{k + len(gruppo)} di {len(passi)}",
                         passi=gruppo, icona=icona))
    return out


def slides_testo(titolo, h, eyebrow, icona):
    out = []
    tutti = punti_da(h, 4000, max_punti=10, max_punto=210)
    gruppo, tot = [], 0
    for p in tutti:
        n = len(testo_puro(p))
        if gruppo and (tot + n > 820 or len(gruppo) >= 5):
            out.append(gruppo)
            gruppo, tot = [], 0
        gruppo.append(p)
        tot += n
    if gruppo:
        if out and len(gruppo) == 1 and len(out[-1]) <= 5:
            out[-1] += gruppo      # niente slide «segue» con un solo punto
        else:
            out.append(gruppo)
    out = out[:2]
    return [contenuto(titolo + (" (segue)" if i else ""), p, eyebrow=eyebrow, icona=icona,
                      chi=chi_di(h) if i == 0 else "") for i, p in enumerate(out)]


def vedi_anche(h):
    return [(testo_puro(t), url_sito(u)) for u, t in re.findall(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', h, re.S)][:6]


def deck_uso(nome, pagina, icona, sottotitolo=None, dividi=None):
    meta, corpo = G.leggi(pagina)
    titolo = meta.get("titolo", nome)
    eyebrow = titolo
    pezzi = re.split(r"(<!--\s*carosello:\s*[\w.-]+\s*-->|<h2\b[^>]*>.*?</h2>)", corpo, flags=re.S)
    sezioni, vedi = [], []
    prima = []          # «Prima di iniziare» in testa
    caroselli = len(re.findall(r"<!--\s*carosello:", corpo))
    dividi = caroselli > 1 if dividi is None else dividi
    corrente = None     # (titolo, id) della h2 in corso
    i = 0
    intro = pezzi[0]
    if testo_puro(re.sub(r"<!--.*?-->", "", intro, flags=re.S)):
        sl = slides_testo("Introduzione", intro, eyebrow, icona)
        if sl:
            sezioni.append({"titolo": "Introduzione", "icona": icona, "slides": sl})
    for k in range(1, len(pezzi), 2):
        tok, testo = pezzi[k], pezzi[k + 1]
        mc = re.match(r"<!--\s*carosello:\s*([\w.-]+)\s*-->", tok)
        if mc:
            c = carica_carosello(mc.group(1))
            if c:
                i += 1
                sl = []
                ic = c.get("icona") or icona
                if dividi:
                    sl.append(slide("divisore", titolo=c.get("titolo", ""), intro=pulisci(c.get("intro", "")),
                                    icona=ic, eyebrow=f"Parte {i}"))
                sl += slides_carosello(c, c.get("titolo", "") if dividi else eyebrow)
                sezioni.append({"titolo": c.get("titolo", ""), "icona": ic, "slides": sl})
            testo_dopo = testo
            if corrente and testo_puro(re.sub(r"<!--.*?-->", "", testo_dopo, flags=re.S)):
                sl = slides_testo(corrente[0], testo_dopo, eyebrow, icona)
                if sl:
                    sezioni.append({"titolo": corrente[0] + " (segue)", "icona": icona, "slides": sl})
            continue
        mh = re.match(r"<h2\b([^>]*)>(.*?)</h2>", tok, re.S)
        ida = re.search(r'id="([^"]+)"', mh.group(1))
        hid = ida.group(1) if ida else G.slug(mh.group(2))
        ht = pulisci(mh.group(2))
        corrente = (ht, hid)
        if hid.startswith("vedi-anche"):
            vedi = vedi_anche(testo)
            continue
        sl = slides_passi(ht, testo, eyebrow, icona) or slides_testo(ht, testo, eyebrow, icona)
        if not sl:
            continue
        sez = {"titolo": ht, "icona": icona, "slides": sl}
        (prima if hid == "prima-di-iniziare" else sezioni).append(sez)
    sezioni = prima + sezioni
    return {
        "nome": nome, "gruppo": "uso", "titolo": titolo,
        "sottotitolo": sottotitolo or testo_puro(meta.get("lead") or meta.get("breve") or meta.get("descrizione", "")),
        "descrizione": testo_puro(meta.get("breve") or meta.get("descrizione", "")),
        "icona": icona, "pagine": [pagina], "sezioni": sezioni, "vedi": vedi,
    }


def deck_tutti(menu):
    """[(nome, funzione che costruisce il deck)] nell'ordine della pagina Formazione."""
    out = []
    for nome, chiavi, titolo in RIFERIMENTO:
        out.append((nome, "riferimento", lambda n=nome, c=chiavi, t=titolo: deck_riferimento(n, c, t, menu)))
    for sl, _, ic in G.SEZIONI["manuale"]["pagine"]:
        out.append((sl, "uso", lambda s=sl, i=ic: deck_uso(s, f"manuale/{s}.html", i)))
    out.append(("avvio-rapido", "uso", lambda: deck_uso("avvio-rapido", "avvio-rapido.html", "rocket_launch")))
    for sl, _, ic in G.SEZIONI["per"]["pagine"]:
        out.append((f"per-{sl}", "uso", lambda s=sl, i=ic: deck_uso(f"per-{s}", f"per/{s}.html", i)))
    return out


# --- HTML di stampa -------------------------------------------------------------------------
def css_base():
    """Variabili (palette M3) e font di assets/style.css, con percorsi assoluti dei font."""
    css = (SITO / "assets" / "style.css").read_text(encoding="utf-8")
    font = "\n".join(re.findall(r"@font-face\s*\{[^}]*\}", css))
    font = font.replace('url("fonts/', f'url("{(SITO / "assets" / "fonts").as_uri()}/')
    root = re.search(r":root\s*\{.*?\n\}", css, re.S).group(0)
    regole = "\n".join(l for l in css.splitlines() if re.match(r"\.(perm|tasto|percorso|in-arrivo)\b", l))
    return font + "\n" + root + "\n" + regole


CSS_DECK = r"""
@page { size: 1280px 720px; margin: 0; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; background: #fff; }
body { font-family: var(--font); color: var(--on-surface); -webkit-print-color-adjust: exact; print-color-adjust: exact; }
code { overflow-wrap: anywhere; font-family: var(--mono); font-size: .88em; background: var(--surface-container); padding: .05em .3em; border-radius: 4px; }
.perm, .in-arrivo { font-size: .8em; line-height: 1.5; }
.tasto { font-size: .9em; }
svg.i { width: 1em; height: 1em; fill: currentColor; flex: none; }
.slide { width: 1280px; height: 720px; position: relative; overflow: hidden; page-break-after: always; break-after: page;
  background: var(--surface); display: flex; flex-direction: column; }
.slide:last-child { page-break-after: auto; break-after: auto; }
/* barra in alto come la barra di AURA */
.slide .riga { height: 10px; background: var(--primary); flex: none; }
.testa { padding: 26px 56px 0; flex: none; display: flex; gap: 20px; align-items: flex-start; }
.testa .tic { width: 56px; height: 56px; border-radius: 16px; background: var(--primary-container); color: var(--on-primary-container);
  display: flex; align-items: center; justify-content: center; font-size: 32px; flex: none; margin-top: 4px; }
.testa .tt { min-width: 0; }
.eyebrow { font-size: 20px; font-weight: 500; color: var(--primary); letter-spacing: .01em; margin: 0 0 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 1080px; }
.testa h2 { font-size: 36px; line-height: 1.15; font-weight: 500; margin: 0; color: var(--on-surface); }
.chi { font-size: 20px; line-height: 1.4; color: var(--on-surface-variant); margin: 8px 0 0; }
.corpo { flex: 1; min-height: 0; padding: 22px 56px 18px; display: flex; gap: 36px; }
.fig { flex: 0 0 64%; min-width: 0; min-height: 0; background: var(--surface-low); border: 1px solid var(--outline-variant);
  border-radius: 16px; display: flex; align-items: center; justify-content: center; padding: 14px; overflow: hidden; }
.fig img { display: block; max-width: 100%; max-height: 100%; border-radius: 8px; box-shadow: var(--ombra-1); background: #fff; }
.punti { flex: 1; min-width: 0; min-height: 0; overflow: hidden; display: flex; flex-direction: column; justify-content: center; font-size: 23px; line-height: 1.38; }
.punti ul { list-style: none; margin: 0; padding: 0; }
.punti li { position: relative; padding-left: 26px; margin: 0 0 .65em; }
.punti li::before { content: ""; position: absolute; left: 2px; top: .5em; width: 10px; height: 10px; border-radius: 3px; background: var(--primary); }
.punti .vai { margin: .3em 0 0; font-size: 20px; }
.punti .vai a, .fine a { color: var(--primary); text-decoration: none; font-weight: 500; }
.punti .vai a::after { content: " →"; }
/* immagine larga: sopra, punti sotto su due colonne */
.corpo.larga { flex-direction: column; gap: 18px; }
.corpo.larga .fig { flex: none; }
.corpo.larga .punti { justify-content: flex-start; }
.corpo.larga .punti ul { columns: 2; column-gap: 44px; }
.corpo.larga .punti li { break-inside: avoid; }
/* solo testo */
.corpo.testo .punti { font-size: 26px; max-width: 900px; }
.corpo.testo .deco { flex: 0 0 240px; display: flex; align-items: center; justify-content: center; }
.corpo.testo .deco span { width: 220px; height: 220px; border-radius: 50%; background: var(--primary-container); color: var(--primary);
  display: flex; align-items: center; justify-content: center; font-size: 120px; }
/* passi */
.corpo.passi .punti { font-size: 22px; max-width: none; }
.passi-lista { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 22px; }
.passi-lista li::before { display: none; }
.passi-lista li { padding-left: 0; margin: 0; display: flex; gap: 22px; align-items: flex-start; }
.passi-lista .n { flex: none; width: 52px; height: 52px; border-radius: 50%; background: var(--primary); color: #fff; font-size: 24px; font-weight: 500;
  display: flex; align-items: center; justify-content: center; }
.passi-lista strong { display: block; font-size: 25px; font-weight: 500; color: var(--p30); margin-bottom: 2px; }
/* piede */
.piede { flex: none; height: 54px; margin: 0 56px; border-top: 1px solid var(--outline-variant); display: flex; align-items: center;
  justify-content: space-between; font-size: 20px; color: var(--on-surface-variant); }
.piede .sx { display: flex; align-items: center; gap: 10px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 1000px; }
.piede .sx svg { width: 26px; height: 26px; flex: none; }
.piede .num { font-weight: 500; color: var(--primary); }
/* copertina e fine */
.cop { background: linear-gradient(135deg, var(--p20) 0%, var(--p30) 45%, var(--primary) 100%); color: #fff; padding: 64px 80px; justify-content: space-between; }
.cop .marca { display: flex; align-items: center; gap: 20px; }
.cop .marca svg { width: 76px; height: 76px; }
.cop .marca b { display: block; font-size: 38px; font-weight: 700; letter-spacing: .04em; line-height: 1; }
.cop .marca span { display: block; font-size: 22px; opacity: .92; margin-top: 6px; }
.cop .gruppo { display: inline-block; font-size: 20px; font-weight: 500; padding: 6px 18px; border-radius: 20px; background: rgba(255,255,255,.16);
  border: 1px solid rgba(255,255,255,.4); margin-bottom: 22px; }
.cop h1 { font-size: 66px; line-height: 1.05; font-weight: 500; margin: 0 0 18px; max-width: 1000px; }
.cop .sotto { font-size: 26px; line-height: 1.4; max-width: 980px; opacity: .95; margin: 0; }
.cop .data { font-size: 20px; opacity: .9; display: flex; justify-content: space-between; }
.cop .grande { position: absolute; right: 70px; top: 150px; width: 300px; height: 300px; color: rgba(255,255,255,.1); }
.cop .grande svg { width: 300px; height: 300px; }
.fine h1 { font-size: 52px; }
.fine .url { font-size: 44px; font-weight: 500; color: #fff !important; }
.fine ul { list-style: none; padding: 0; margin: 18px 0 0; font-size: 22px; line-height: 1.5; columns: 2; column-gap: 40px; max-width: 1100px; }
.fine li a { color: #fff !important; text-decoration: underline; text-underline-offset: .15em; font-weight: 400; }
.fine .src { font-size: 22px; margin: 16px 0 0; }
.fine .src a { color: var(--p90) !important; }
/* indice */
.indice { flex: 1; padding: 26px 56px 10px; }
.indice ol { list-style: none; margin: 0; padding: 0; display: grid; grid-auto-flow: column; column-gap: 56px; font-size: 23px; }
.indice li { display: flex; align-items: baseline; gap: 14px; padding: 9px 0; border-bottom: 1px solid var(--outline-variant); }
.indice li .k { flex: none; width: 36px; height: 36px; border-radius: 10px; background: var(--primary-container); color: var(--on-primary-container);
  font-size: 20px; font-weight: 500; display: inline-flex; align-items: center; justify-content: center; align-self: center; }
.indice li .t { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.indice li .p { flex: none; color: var(--primary); font-weight: 500; }
/* divisore */
.div { background: var(--primary-container); }
.div .dentro { flex: 1; display: flex; align-items: center; gap: 56px; padding: 0 96px; }
.div .big { flex: none; width: 200px; height: 200px; border-radius: 48px; background: var(--primary); color: #fff; display: flex; align-items: center;
  justify-content: center; font-size: 120px; }
.div .eyebrow { font-size: 24px; color: var(--p30); }
.div h2 { font-size: 54px; line-height: 1.1; font-weight: 500; margin: 6px 0 16px; color: var(--on-primary-container); }
.div p { font-size: 26px; line-height: 1.4; margin: 0; color: var(--on-primary-container); max-width: 760px; }
.div .piede { border-top-color: var(--p80); }
"""

JS_ADATTA = r"""
() => {
  const tagli = [];
  const dimensiona = (f, maxH) => {
    const img = f.querySelector('img'); if (!img) return;
    const larga = f.parentElement.classList.contains('larga');
    const bw = f.clientWidth - 28;
    const bh = larga ? (maxH || 390) - 28 : f.clientHeight - 28;
    const s = Math.min(bw / img.naturalWidth, bh / img.naturalHeight, 1.6);
    const w = Math.floor(img.naturalWidth * s), h = Math.floor(img.naturalHeight * s);
    img.style.width = w + 'px'; img.style.height = h + 'px';
    img.style.maxWidth = 'none'; img.style.maxHeight = 'none';
    if (larga) { f.style.maxHeight = 'none'; f.style.height = (h + 28) + 'px'; }
  };
  document.querySelectorAll('.fig').forEach(f => dimensiona(f));
  document.querySelectorAll('.punti').forEach(p => {
    let fs = parseFloat(getComputedStyle(p).fontSize);
    const pieno = () => p.scrollHeight > p.clientHeight + 1 || p.scrollWidth > p.clientWidth + 1;
    const corpo = p.closest('.corpo'), fig = corpo && corpo.querySelector('.fig');
    // immagine larga sopra: prima si abbassa l'immagine (fino a 240 px), poi il testo
    if (fig && corpo.classList.contains('larga')) {
      let fh = fig.getBoundingClientRect().height;
      while (pieno() && fh > 240) { fh -= 20; dimensiona(fig, fh); }
    }
    while (pieno() && fs > 20) { fs -= 1; p.style.fontSize = fs + 'px'; }
    let lis = p.querySelectorAll('li');
    while (pieno() && lis.length > 1) { lis[lis.length - 1].remove(); lis = p.querySelectorAll('li');
      tagli.push(p.closest('.slide').dataset.n); }
  });
  document.querySelectorAll('.testa h2').forEach(h => {
    let fs = parseFloat(getComputedStyle(h).fontSize);
    while (h.scrollHeight > 2 * fs * 1.2 && fs > 26) { fs -= 1; h.style.fontSize = fs + 'px'; }
  });
  return [...new Set(tagli)];
}
"""


def logo(fondo="#1F4E79", segno="#fff"):
    return (f'<svg viewBox="0 0 24 24" aria-hidden="true"><rect width="24" height="24" rx="6" fill="{fondo}"/>'
            f'<path fill="{segno}" d="M10.2 4.5h3.6l5.4 15h-3.3l-1.1-3.3H9.2l-1.1 3.3H4.8zm-.1 9h3.8L12 7.8z"/></svg>')


def ic(nome):
    return G.icona(nome) if nome in G.ICONE else G.icona("info")


def data_it(d):
    return f"{d.day} {MESI[d.month - 1]} {d.year}"


def html_deck(deck, oggi):
    gl = GRUPPI[deck["gruppo"]][0]
    # numerazione: 1 copertina, 2 indice, poi le slide, ultima la fine
    n = 3
    indice = []
    for s in deck["sezioni"]:
        indice.append((s["titolo"], n))
        n += len(s["slides"])
    totale = n
    piede_testo = f"AURA · {gl} · {esc(testo_puro(deck['titolo']))}"

    def piede(k):
        return (f'<div class="piede"><span class="sx">{logo()}{piede_testo}</span>'
                f'<span class="num">{k} / {totale}</span></div>')

    out = []
    sorg = f"{SITO_URL}/{deck['pagine'][0]}"
    out.append(f"""<section class="slide cop" data-n="1">
<div class="marca">{logo("#fff", "#1F4E79")}<div><b>AURA</b><span>{esc(G.NOME_ESTESO)}</span></div></div>
<div class="grande">{ic(deck["icona"])}</div>
<div><span class="gruppo">{gl}</span>
<h1>{esc(testo_puro(deck["titolo"]))}</h1>
<p class="sotto">{esc(testo_puro(accorcia(esc(deck["sottotitolo"]), 210)))}</p></div>
<div class="data"><span>Edizione del {data_it(oggi)} · documentazione di AURA, software libero (AGPL)</span><span>aura.statocritico.it</span></div>
</section>""")
    # indice
    righe = len(indice)
    per_col = righe if righe <= 7 else (righe + 1) // 2
    voci = "".join(f'<li><span class="k">{i}</span><span class="t">{t}</span><span class="p">{p}</span></li>'
                   for i, (t, p) in enumerate(indice, 1))
    fs = "" if per_col <= 8 else f' style="font-size:{max(20, 23 - (per_col - 8))}px"'
    out.append(f"""<section class="slide" data-n="2"><div class="riga"></div>
<div class="testa"><div class="tic">{ic("menu_book")}</div><div class="tt"><p class="eyebrow">{esc(testo_puro(deck["titolo"]))}</p><h2>In questo deck</h2></div></div>
<div class="indice"><ol style="grid-template-rows:repeat({per_col}, auto)"{fs}>{voci}</ol></div>
{piede(2)}</section>""")
    k = 3
    for s in deck["sezioni"]:
        for sl in s["slides"]:
            out.append(render_slide(sl, k, piede(k)))
            k += 1
    vedi = "".join(f'<li><a href="{esc(u)}">{esc(t)}</a></li>' for t, u in deck.get("vedi", []))
    vedi = f"<ul>{vedi}</ul>" if vedi else ""
    pagine = " · ".join(f'<a href="{SITO_URL}/{p}">{SITO_URL.split("//")[1]}/{p}</a>' for p in deck["pagine"])
    out.append(f"""<section class="slide cop fine" data-n="{totale}">
<div class="marca">{logo("#fff", "#1F4E79")}<div><b>AURA</b><span>{esc(G.NOME_ESTESO)}</span></div></div>
<div><h1>Per approfondire</h1>
<a class="url" href="{SITO_URL}/">aura.statocritico.it</a>
<p class="src">Questo deck viene da: {pagine}</p>
{vedi}</div>
<div class="data"><span>{gl} · {esc(testo_puro(deck["titolo"]))}</span><span>{totale} / {totale}</span></div>
</section>""")
    del sorg
    corpo = "\n".join(out)
    return f"""<!doctype html><html lang="it"><head><meta charset="utf-8">
<title>{esc(testo_puro(deck["titolo"]))} – AURA</title>
<style>{css_base()}{CSS_DECK}</style></head><body>
{corpo}
</body></html>"""


def render_slide(sl, k, piede):
    t = sl["tipo"]
    if t == "divisore":
        intro = f"<p>{sl['intro']}</p>" if sl.get("intro") else ""
        return f"""<section class="slide div" data-n="{k}"><div class="riga"></div>
<div class="dentro"><div class="big">{ic(sl["icona"])}</div><div><p class="eyebrow">{esc(sl["eyebrow"])}</p>
<h2>{esc(testo_puro(sl["titolo"]))}</h2>{intro}</div></div>{piede}</section>"""
    testa = (f'<div class="testa"><div class="tic">{ic(sl.get("icona") or "info")}</div><div class="tt">'
             f'<p class="eyebrow">{esc(testo_puro(sl.get("eyebrow", "")))}</p><h2>{sl["titolo"]}</h2>'
             + (f'<p class="chi">{sl["chi"]}</p>' if sl.get("chi") else "") + "</div></div>")
    if t == "passi":
        voci = "".join(f'<li><span class="n">{n}</span><div><strong>{a}</strong>{b}</div></li>'
                       for n, a, b in sl["passi"])
        return f"""<section class="slide" data-n="{k}"><div class="riga"></div>{testa}
<div class="corpo passi"><div class="punti"><ol class="passi-lista">{voci}</ol></div></div>{piede}</section>"""
    punti = "".join(f"<li>{p}</li>" for p in sl["punti"])
    vai = ""
    if sl.get("link"):
        et, u = sl["link"]
        vai = f'<p class="vai"><a href="{esc(u)}">{esc(et)}</a></p>'
    blocco_punti = f'<div class="punti"><ul>{punti}</ul>{vai}</div>'
    if sl.get("img"):
        im = prepara_immagine(sl["img"])
        if im:
            f, w, h = im
            cls = "corpo larga" if w / h >= 2.5 else "corpo"
            return f"""<section class="slide" data-n="{k}"><div class="riga"></div>{testa}
<div class="{cls}"><div class="fig"><img src="{f.as_uri()}" width="{w}" height="{h}" alt="{esc(sl.get("alt", ""))}"></div>{blocco_punti}</div>{piede}</section>"""
        avviso(f"immagine mancante assets/img/{sl['img']}")
    return f"""<section class="slide" data-n="{k}"><div class="riga"></div>{testa}
<div class="corpo testo">{blocco_punti}<div class="deco"><span>{ic(sl.get("icona") or "info")}</span></div></div>{piede}</section>"""


# --- Stampa ---------------------------------------------------------------------------------
def impronta(html_testo):
    h = hashlib.sha256(html_testo.encode())
    for f in sorted(set(re.findall(r'src="file://([^"]+)"', html_testo))):
        h.update(f.encode())   # i file in cache hanno nel nome l'impronta della sorgente
    h.update(CSS_DECK.encode())
    h.update(JS_ADATTA.encode())
    return h.hexdigest()[:20]


def dimensione_leggibile(n):
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f} MB".replace(".", ",")
    return f"{max(1, round(n / 1024))} kB"


def anteprima(pdf, dest):
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["pdftoppm", "-f", "1", "-l", "1", "-r", "48", "-png", str(pdf), f"{td}/p"], check=True)
        png = sorted(Path(td).glob("p*.png"))[0]
        im = Image.open(png).convert("RGB").resize((640, 360), Image.LANCZOS)
        dest.parent.mkdir(parents=True, exist_ok=True)
        im.save(dest, "WEBP", quality=82, method=6)


def comprimi(pdf):
    if not shutil.which("qpdf"):
        return
    tmp = pdf.with_suffix(".tmp.pdf")
    r = subprocess.run(["qpdf", "--object-streams=generate", "--compress-streams=y",
                        "--recompress-flate", "--compression-level=9", str(pdf), str(tmp)],
                       capture_output=True)
    if r.returncode in (0, 3) and tmp.exists() and tmp.stat().st_size < pdf.stat().st_size:
        tmp.replace(pdf)
    elif tmp.exists():
        tmp.unlink()


def main():
    ap = argparse.ArgumentParser(description="Deck PDF di formazione di AURA")
    ap.add_argument("--solo", action="append", default=[], help="nome del deck (ripetibile)")
    ap.add_argument("--cambiati", action="store_true", help="solo i deck con contenuti cambiati")
    ap.add_argument("--elenco", action="store_true", help="elenca i deck")
    a = ap.parse_args()

    menu = G.carica_menu()
    tutti = deck_tutti(menu)
    if a.elenco:
        for nome, gr, _ in tutti:
            print(f"{gr}-{nome}")
        return 0
    if a.solo:
        noti = {n for n, _, _ in tutti} | {f"{g}-{n}" for n, g, _ in tutti}
        for s in a.solo:
            if s not in noti:
                print(f"ERRORE deck sconosciuto: {s} (vedi --elenco)")
                return 1
    vecchio = {}
    if ELENCO.exists():
        for d in json.loads(ELENCO.read_text(encoding="utf-8")).get("deck", []):
            vecchio[d["nome"]] = d
    oggi = datetime.date.today()
    OUT.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    nuovi = {}
    da_stampare = []
    for nome, gruppo, costruisci in tutti:
        if a.solo and nome not in a.solo and f"{gruppo}-{nome}" not in a.solo:
            continue
        deck = costruisci()
        if not deck["sezioni"]:
            avviso(f"deck {gruppo}-{nome}: nessun contenuto pronto, saltato")
            continue
        # l'impronta non dipende dalla data: un deck invariato non si ristampa
        imp = impronta(html_deck(deck, datetime.date(2000, 1, 1)))
        file = f"{gruppo}-{nome}.pdf"
        if a.cambiati and vecchio.get(nome, {}).get("impronta") == imp and (OUT / file).exists():
            print(f"invariato: {file}")
            continue
        da_stampare.append((nome, gruppo, deck, imp, file))

    if da_stampare:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--allow-file-access-from-files"])
            pg = browser.new_page(viewport={"width": 1280, "height": 720})
            for nome, gruppo, deck, imp, file in da_stampare:
                f_html = CACHE / f"{gruppo}-{nome}.html"
                f_html.write_text(html_deck(deck, oggi), encoding="utf-8")
                pg.goto(f_html.as_uri(), wait_until="load")
                pg.evaluate("document.fonts.ready")
                tagli = pg.evaluate(JS_ADATTA)
                if tagli:
                    avviso(f"{file}: punti tolti per mancanza di spazio nelle slide {', '.join(tagli)}")
                pdf = OUT / file
                pg.pdf(path=str(pdf), width="1280px", height="720px", print_background=True,
                       prefer_css_page_size=True, margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
                comprimi(pdf)
                slide_n = 2 + sum(len(s["slides"]) for s in deck["sezioni"]) + 1
                anteprima(pdf, ANTEPRIME / f"{nome}.webp")
                dim = pdf.stat().st_size
                if dim > 8 * 1024 * 1024:
                    avviso(f"{file}: {dimensione_leggibile(dim)}, oltre l'obiettivo di 8 MB")
                nuovi[nome] = {
                    "nome": nome, "gruppo": gruppo, "titolo": testo_puro(deck["titolo"]),
                    "descrizione": deck["descrizione"], "icona": deck["icona"],
                    "file": f"formazione/{file}", "slide": slide_n, "byte": dim,
                    "dimensione": dimensione_leggibile(dim),
                    "anteprima": f"formazione/{nome}.webp", "pagine": deck["pagine"],
                    "data": oggi.isoformat(), "impronta": imp,
                }
                print(f"{file}: {slide_n} slide, {dimensione_leggibile(dim)}")
            browser.close()

    # formazione.json: ordine della pagina; si tengono le voci non rigenerate se il PDF c'è ancora
    elenco = []
    for nome, gruppo, _ in tutti:
        d = nuovi.get(nome) or vecchio.get(nome)
        if d and (SITO / d["file"]).exists():
            elenco.append(d)
    ELENCO.write_text(json.dumps({"gruppi": [{"chiave": k, "titolo": v[0], "descrizione": v[1]}
                                             for k, v in GRUPPI.items()], "deck": elenco},
                                 ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(nuovi)} deck stampati, {len(elenco)} in formazione.json. Avvisi: {len(AVVISI)}.")
    print("Ora: python3 sito/_build/genera.py (aggiorna formazione.html)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
