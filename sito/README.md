# Sito di documentazione di AURA

Sorgenti del sito **https://aura.statocritico.it**: presentazione, avvio rapido, manuale per flussi di
lavoro, «AURA per…» (ruoli), guida di riferimento di tutte le voci, assistente AI, formazione, file per gli
LLM, installazione, link, contatti. Il sito ha lo stesso aspetto di AURA (Material 3 dal colore #1F4E79, Roboto, icone Material,
menu laterale e barre di schede) e non usa risorse esterne né cookie.

- Specifica: [`_build/SPEC.md`](_build/SPEC.md)
- **Formati dei dati** (pagine, caroselli, menu.json, link.json, icone): [`_build/FORMATI.md`](_build/FORMATI.md)
- Pubblicazione (Cloudflare Pages): [`PUBBLICAZIONE.md`](PUBBLICAZIONE.md)

## Comandi

```bash
python3 sito/_build/genera.py --bozza   # lavoro in corso: immagini mancanti → segnaposto, solo avvisi
python3 sito/_build/genera.py           # controllo completo prima del commit (errore se manca qualcosa)
python3 -m http.server -d sito 8000     # anteprima locale: http://localhost:8000/
```

Il generatore usa solo la libreria standard di Python 3. Le pagine HTML in `sito/` sono **generate**:
si modificano i file in `_build/`, mai le pagine.

## Dove sono le cose

```
_build/genera.py              generatore (intestazione, menu, briciole, piè di pagina, controlli, ricerca)
_build/pagine/**.html         corpi delle pagine (stesso percorso della pagina pubblicata)
_build/dati/menu.json         voci, schede e sotto-schede di AURA (Guida, menu ad albero)
_build/dati/link.json         piattaforme esterne (pagina Link)
_build/dati/caroselli/*.json  un file per carosello
_build/dati/icone.json        icone Material (SVG, Apache 2.0)
_build/mockup/, scene/, screenshot.py   replica statica di AURA e scene per gli screenshot
_build/genera_deck.py         deck PDF della pagina Formazione (vedi sotto)
_build/genera_agenti.py       AURA_PER_AGENTI.md e llms.txt (chiamato da genera.py; vedi sotto)
_build/pagine/agenti/         testi fissi del file per gli assistenti AI e modello di llms.txt
assets/style.css, main.js, avvio.js     aspetto e comportamento (nessuno stile o script in linea)
assets/fonts/                 Roboto (Apache 2.0, con la nota di licenza)
assets/img/<pagina>/<id>.webp screenshot
```

## Aggiungere una pagina

1. Scrivi il corpo in `_build/pagine/<percorso>.html` con il blocco `<!--meta ... -->` (titolo,
   descrizione; vedi FORMATI.md §1). Non scrivere `<h1>`: lo crea il generatore.
2. Registra la pagina in `_build/genera.py`:
   - pagina di una sezione (manuale, per): aggiungi `(slug, etichetta breve, icona)` all'elenco
     `pagine` della sezione in `SEZIONI` (l'ordine dell'elenco è l'ordine del menu laterale e della
     paginazione);
   - pagina singola: aggiungi `(file, icona)` a `SINGOLE`; se deve stare nella barra superiore anche a
     `NAV`;
   - pagina della Guida: nasce da una voce di `menu.json` (le 10 voci di AURA).
3. Collegamenti interni con `@/` (es. `href="@/guida/atti.html#modelli"`), poi
   `python3 sito/_build/genera.py --bozza`.

## Aggiungere un carosello

1. Crea `_build/dati/caroselli/<pagina>-<argomento>.json` (formato in FORMATI.md §2): titolo, icona,
   tipo (`vetrina` o `passi`), diapositive con immagine, testo alternativo, titolo, testo e, se serve,
   un link con testo personalizzato.
2. Mettilo nella pagina con `<!-- carosello: <pagina>-<argomento> -->`.
3. Le immagini vanno in `assets/img/…` (vedi sotto); finché mancano usa `--bozza`.

## Aggiungere una scena (screenshot)

Gli screenshot si fotografano dalla replica statica di AURA in `_build/mockup/` (dati di fantasia):

1. aggiungi la scena al file della tua area `_build/scene/<area>.json` (id, indirizzo hash del mockup,
   dimensioni, azioni, controllo da evidenziare, ritaglio: formato descritto in testa a
   `_build/screenshot.py`);
2. lancia `python3 sito/_build/screenshot.py` sulle tue scene: le immagini finiscono in
   `assets/img/<pagina>/<id>.webp`;
3. usa l'immagine in un carosello (`"img": "<pagina>/<id>.webp"`) o con
   `<!-- figura: <pagina>/<id>.webp | testo alternativo | didascalia -->`.

Mai dati reali negli screenshot: ente «Azienda USL di Esempio», persone, imprese e codici inventati.

## Formazione (deck PDF)

La pagina `formazione.html` elenca i deck di slide in PDF (16:9, 1280×720, stesso aspetto del sito),
in due gruppi: **Guide di riferimento** (una per voce del menu, da `menu.json` + `guida/*.html`) e
**Guide all'uso** (flussi del Manuale, Avvio rapido, ruoli di «AURA per…», dai caroselli e dai passi
numerati). I deck non hanno testi propri: si rigenerano dalle pagine quando cambiano i contenuti.

```bash
python3 sito/_build/genera_deck.py                 # tutti i deck
python3 sito/_build/genera_deck.py --cambiati      # solo quelli con contenuti o immagini cambiati
python3 sito/_build/genera_deck.py --solo per-rup  # un deck (ripetibile); --elenco per i nomi
python3 sito/_build/genera.py                      # poi: aggiorna formazione.html
```

Scrive `formazione/<gruppo>-<nome>.pdf`, le anteprime `assets/img/formazione/<nome>.webp` e
`_build/dati/formazione.json` (letto da `genera.py`). Richiede Playwright con Chrome
(`/usr/bin/google-chrome`), Pillow e `pdftoppm`; `qpdf` facoltativo. Le immagini vengono ricampionate in
JPEG (cache in `/tmp/aura-deck-cache`); i caroselli con `_segnaposto` vengono saltati con un avviso, e
se un testo non entra nella slide il generatore riduce il carattere (minimo 20 px) e poi toglie l'ultimo
punto, segnalandolo. `pubblica.sh` copia `formazione/` in `dist/`.

## File per gli assistenti AI

`genera.py` scrive anche `AURA_PER_AGENTI.md` (il file che insegna a un LLM che cosa fa AURA, scaricabile
dalla pagina `per-gli-llm.html`, voce «Per gli LLM» della barra superiore) e `llms.txt` (indice del sito nel
formato llms.txt). Elenco del menu, mappa del sito, strumenti MCP, fasi e date sono ricavati da `menu.json`,
dalle pagine generate e dal codice di AURA; i testi fissi sono in `_build/pagine/agenti/*.md` (una sezione
per file, collegamenti `@/…` controllati). Dettagli in [`AGGIORNARE_IL_SITO.md`](AGGIORNARE_IL_SITO.md).
`pubblica.sh` li copia in `dist/` (è l'unico `.md` pubblicato) e `_headers` li serve come
`text/markdown` e `text/plain`.

## Regole

- Italiano, frasi brevi, nessun gergo interno; nessun riferimento a enti, persone o server reali.
- Nessuno stile o script in linea (`style=`, `<script>`, `onclick`): la CSP li blocca.
- Accessibilità WCAG 2.1 AA: testo alternativo per ogni immagine, titoli in ordine, link con testo
  comprensibile fuori contesto.
