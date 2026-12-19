#!/usr/bin/env python3
"""Fotografa le scene del mockup di AURA (sito/_build/mockup/) e salva gli screenshot del sito.

Legge sito/_build/scene/*.json (una lista di scene per file), apre il mockup in Chrome con Playwright,
esegue le azioni, disegna le evidenziazioni e salva sito/assets/img/<pagina>/<id>.webp.

Formato di una scena (tutti i campi tranne id, pagina e url sono facoltativi):

    {
      "id": "contratti-elenco",                 nome del file (senza estensione)
      "pagina": "manuale",                      sottocartella di sito/assets/img/
      "url": "contratti/contratti/diretti",     hash del mockup (index.html#...), anche con ?stato=...
      "viewport": {"w": 1280, "h": 800},        finestra (predefinita 1280 × 800)
      "azioni": [                               eseguite in ordine dopo il caricamento
        {"click": "ui:apri-accesso"},
        {"hover": "ui:scheda-mappa"},           (i suggerimenti compaiono dopo 0,2 s: aggiungi un wait)
        {"type": "ui:campo-cerca", "testo": "verde"},
        {"press": "Enter"},
        {"wait": 400}                            millisecondi
      ],
      "evidenzia": ["ui:scheda-visure", {"selettore": "ui:avvia-scarico", "forma": "cerchio", "margine": 8}],
      "ritaglio": {"selettore": "ui:pannello-identifica", "margine": 12}   oppure {"x":0,"y":0,"w":640,"h":400},
      "scala": 2,                               densità dei pixel (1 o 2; predefinita 1)
      "qualita": 82,                            qualità WebP
      "alt": "testo alternativo"                non usato qui: lo legge il generatore del sito
    }

Selettori: CSS normali, oppure "ui:nome" per [data-ui="nome"] (attributi stabili del mockup, elencati in
mockup/LEGGIMI.md) e "testo:Etichetta" per il primo elemento con quel testo.

Uso:
    python3 sito/_build/screenshot.py                    tutte le scene di tutti i file
    python3 sito/_build/screenshot.py --file scene/x.json solo le scene di un file (percorso relativo a _build/ o assoluto)
    python3 sito/_build/screenshot.py --id contratti-elenco [--id altra]
    python3 sito/_build/screenshot.py --cambiate         solo le scene cambiate (o con il mockup cambiato) dall'ultima volta
    python3 sito/_build/screenshot.py --elenco           elenca le scene senza fotografarle
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parent
SITO = BUILD.parent
MOCKUP = BUILD / "mockup"
SCENE = BUILD / "scene"
IMMAGINI = SITO / "assets" / "img"
CACHE = SCENE / ".cache.json"
CHROME = "/usr/bin/google-chrome"

JS_EVIDENZIA = """
([selettori]) => {
  for (const {el, forma, margine} of selettori) {
    const r = el.getBoundingClientRect();
    const d = document.createElement('div');
    d.className = 'evidenzia-cerchio';
    const m = margine;
    if (forma === 'cerchio') {
      const lato = Math.max(r.width, r.height) + 2 * m;
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      const w = Math.max(lato, r.width * 1.25 + 2 * m), h = Math.max(r.height + 2 * m, Math.min(lato, r.height * 2.2 + 2 * m));
      Object.assign(d.style, {left: (cx - w / 2) + 'px', top: (cy - h / 2) + 'px', width: w + 'px', height: h + 'px', borderRadius: '50%'});
    } else {
      Object.assign(d.style, {left: (r.left - m) + 'px', top: (r.top - m) + 'px', width: (r.width + 2 * m) + 'px', height: (r.height + 2 * m) + 'px'});
    }
    d.setAttribute('aria-hidden', 'true');
    document.body.appendChild(d);
  }
}
"""


def selettore(s: str) -> str:
    if s.startswith("ui:"):
        return f'[data-ui="{s[3:]}"]'
    if s.startswith("testo:"):
        return f"text={s[6:]}"
    return s


def impronta_mockup() -> str:
    h = hashlib.sha256()
    for f in sorted(MOCKUP.rglob("*")):
        if f.is_file() and f.suffix in {".js", ".css", ".html", ".svg", ".ttf"}:
            h.update(f.name.encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def impronta_scena(scena: dict, mockup: str) -> str:
    return hashlib.sha256((json.dumps(scena, sort_keys=True, ensure_ascii=False) + mockup).encode()).hexdigest()


def leggi_scene(file: list[str] | None) -> list[tuple[Path, dict]]:
    if file:
        percorsi = [Path(f) if Path(f).is_absolute() else (BUILD / f if (BUILD / f).exists() else Path.cwd() / f) for f in file]
    else:
        percorsi = sorted(SCENE.glob("*.json"))
    scene = []
    for p in percorsi:
        dati = json.loads(p.read_text(encoding="utf-8"))
        for s in dati if isinstance(dati, list) else dati.get("scene", []):
            for campo in ("id", "pagina", "url"):
                if campo not in s:
                    sys.exit(f"{p.name}: scena senza «{campo}»: {s}")
            scene.append((p, s))
    visti: dict[str, Path] = {}
    for p, s in scene:
        chiave = f"{s['pagina']}/{s['id']}"
        if chiave in visti:
            sys.exit(f"scena duplicata {chiave} in {visti[chiave].name} e {p.name}")
        visti[chiave] = p
    return scene


def esegui_azioni(pagina, azioni: list[dict]) -> None:
    for a in azioni or []:
        if "click" in a:
            pagina.click(selettore(a["click"]))
            pagina.wait_for_timeout(150)
        elif "hover" in a:
            pagina.hover(selettore(a["hover"]))
            pagina.wait_for_timeout(450)
        elif "type" in a:
            pagina.fill(selettore(a["type"]), a.get("testo", ""))
        elif "press" in a:
            pagina.keyboard.press(a["press"])
        elif "wait" in a:
            pagina.wait_for_timeout(int(a["wait"]))
        elif "eval" in a:
            pagina.evaluate(a["eval"])
        else:
            sys.exit(f"azione sconosciuta: {a}")
        if "click" in a or "press" in a:
            pagina.wait_for_function("document.body.dataset.pronto === '1'")


def fotografa(browser, scena: dict) -> Path:
    from PIL import Image

    vp = scena.get("viewport") or {}
    w, h = int(vp.get("w", 1280)), int(vp.get("h", 800))
    scala = float(scena.get("scala", 1))
    contesto = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=scala, locale="it-IT")
    pagina = contesto.new_page()
    url = (MOCKUP / "index.html").as_uri() + "#" + scena["url"].lstrip("#")
    pagina.goto(url)
    pagina.wait_for_function("document.body.dataset.pronto === '1'")
    pagina.evaluate("document.fonts.ready")
    pagina.wait_for_timeout(120)
    esegui_azioni(pagina, scena.get("azioni"))
    evid = []
    for e in scena.get("evidenzia") or []:
        x = {"selettore": e} if isinstance(e, str) else dict(e)
        evid.append((selettore(x["selettore"]), x.get("forma", "riquadro"), int(x.get("margine", 6))))
    if evid:
        maniglie = []
        for sel, forma, margine in evid:
            el = pagina.query_selector(sel)
            if el is None:
                sys.exit(f"{scena['id']}: elemento da evidenziare non trovato: {sel}")
            maniglie.append({"el": el, "forma": forma, "margine": margine})
        pagina.evaluate(JS_EVIDENZIA, [maniglie])
    clip = None
    r = scena.get("ritaglio")
    if r:
        if "selettore" in r:
            el = pagina.query_selector(selettore(r["selettore"]))
            if el is None:
                sys.exit(f"{scena['id']}: elemento del ritaglio non trovato: {r['selettore']}")
            b = el.bounding_box()
            m = float(r.get("margine", 0))
            x0, y0 = max(0, b["x"] - m), max(0, b["y"] - m)
            clip = {"x": x0, "y": y0, "width": min(w - x0, b["width"] + 2 * m), "height": min(h - y0, b["height"] + 2 * m)}
        else:
            clip = {"x": r["x"], "y": r["y"], "width": r["w"], "height": r["h"]}
    png = pagina.screenshot(clip=clip, animations="disabled")
    contesto.close()
    dest = IMMAGINI / scena["pagina"] / f"{scena['id']}.webp"
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.open(io.BytesIO(png)).convert("RGB").save(dest, "WEBP", quality=int(scena.get("qualita", 82)), method=6)
    return dest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", action="append", help="file di scene (ripetibile)")
    ap.add_argument("--id", action="append", help="id della scena (ripetibile)")
    ap.add_argument("--cambiate", action="store_true", help="solo le scene cambiate dall'ultima esecuzione")
    ap.add_argument("--elenco", action="store_true", help="elenca le scene e esce")
    arg = ap.parse_args()

    scene = leggi_scene(arg.file)
    if arg.id:
        scene = [(p, s) for p, s in scene if s["id"] in arg.id]
        if not scene:
            sys.exit("nessuna scena con questi id")
    if arg.elenco:
        for p, s in scene:
            print(f"{p.name}: {s['pagina']}/{s['id']}  #{s['url']}")
        return
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    mockup = impronta_mockup()
    da_fare = []
    for p, s in scene:
        chiave = f"{s['pagina']}/{s['id']}"
        imp = impronta_scena(s, mockup)
        dest = IMMAGINI / s["pagina"] / f"{s['id']}.webp"
        if arg.cambiate and cache.get(chiave) == imp and dest.exists():
            continue
        da_fare.append((chiave, imp, s))
    if not da_fare:
        print("Nessuna scena da fotografare.")
        return

    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME, ignore_default_args=["--hide-scrollbars"],
                                    args=["--allow-file-access-from-files", "--font-render-hinting=none"])
        for chiave, imp, s in da_fare:
            dest = fotografa(browser, s)
            cache[chiave] = imp
            print(f"{chiave} → {dest.relative_to(SITO.parent)}")
        browser.close()
    CACHE.write_text(json.dumps(cache, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
