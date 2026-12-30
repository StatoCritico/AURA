# Formati dei dati del sito di AURA

Guida per chi scrive i contenuti: basta questo file, non serve leggere `genera.py`.
Dopo ogni modifica: `python3 sito/_build/genera.py --bozza` (lavoro in corso, tollera immagini e
ancore della Guida mancanti) oppure `python3 sito/_build/genera.py` (controllo completo, da usare prima
del commit finale: qualsiasi link, ancora o immagine mancante è un errore).

Cartelle:

```
sito/_build/pagine/**.html          corpi delle pagine (uno per pagina del sito)
sito/_build/dati/menu.json          voci, schede e sotto-schede di AURA (Guida, menu laterale)
sito/_build/dati/link.json          piattaforme esterne (pagina link.html)
sito/_build/dati/caroselli/*.json   un file per carosello
sito/assets/img/<pagina>/<id>.webp  screenshot (o .png), scritti da screenshot.py
```

Le pagine HTML in `sito/` (fuori da `_build/`) sono **generate**: non modificarle a mano.

---

## 1. Pagine: `_build/pagine/<percorso>.html`

Il percorso del file è il percorso della pagina pubblicata:
`_build/pagine/guida/patrimonio.html` → `sito/guida/patrimonio.html`.
L'elenco delle pagine e il loro ordine (navigazione, paginazione precedente/successiva, menu
laterale) sono fissi nel generatore secondo la SPEC; ecco le pagine esistenti:

| Sezione | File |
|---|---|
| Presentazione | `index.html` |
| Avvio rapido | `avvio-rapido.html`: introduzione + 7 caroselli `avvio-prerequisiti`, `avvio-installare`, `avvio-configurare`, `avvio-assistente`, `avvio-mappa`, `avvio-primo-atto`, `avvio-e-ora` (tipo `passi`); **ogni diapositiva** ha `link` + `etichetta_link` verso la pagina dettagliata (es. «Approfondisci», «Requisiti nell'Installazione») |
| Manuale | `manuale/index.html`, `manuale/contratto.html`, `manuale/ricerca-assistente.html`, `manuale/patrimonio-sedi.html`, `manuale/atto-da-modello.html`, `manuale/visure-catasto.html`, `manuale/modello-tavole.html` |
| AURA per… | `per/index.html`, `per/rup.html`, `per/patrimonio.html`, `per/amministrativi.html`, `per/manutenzione-energia.html`, `per/direzione.html`, `per/ente-trasparenza.html`, `per/servizi-it.html` |
| Guida | `guida/index.html` (il pannello «Menu» è generato da menu.json: il corpo è solo l'introduzione), `guida/home.html`, `guida/patrimonio.html`, `guida/bim.html`, `guida/contratti.html`, `guida/atti.html`, `guida/manutenzione.html`, `guida/energia.html`, `guida/archivi.html`, `guida/trasparenza.html`, `guida/strumenti.html`, `guida/amministrazione.html` |
| Pagine singole | `assistente-ai.html`, `installazione.html`, `link.html` (l'elenco è generato da link.json: il corpo è l'introduzione), `formazione.html` (l'elenco dei deck è generato da formazione.json, scritto da `genera_deck.py`: il corpo è l'introduzione), `contatti.html`, `macro.html`, `procedure.html` (elenco generato), `per-gli-llm.html` (pagina della voce «Per gli LLM»), `novita.html`, `licenza.html`, `privacy.html`, `404.html` |
| File per gli assistenti AI | `agenti/00_testa.md`, `agenti/NN_*.md` (sezioni di `AURA_PER_AGENTI.md`, in Markdown, collegamenti `@/`), `agenti/llms.txt`: li legge `genera_agenti.py` (vedi AGGIORNARE_IL_SITO.md) |

### 1.1 Intestazione `<!--meta ... -->`

Ogni file comincia con un blocco di metadati (una riga `chiave: valore` ciascuna):

```html
<!--meta
titolo: Gestire il patrimonio di sedi
descrizione: Dalla mappa alle superfici: come si tengono aggiornate sedi, padiglioni e particelle.
lead: Una frase introduttiva mostrata sotto il titolo (HTML in linea ammesso).
breve: Testo corto per le schede degli indici (manuale/index, per/index).
-->
<h2 id="prima-di-iniziare">Prima di iniziare</h2>
<p>…</p>
```

- `titolo` (obbligatorio): `<h1>` della pagina, `<title>` e voce del menu laterale. **Non scrivere
  `<h1>` nel corpo.**
- `descrizione` (obbligatorio): meta description (max ~160 caratteri) e testo dell'indice di ricerca.
- `lead`, `breve`: facoltativi.

### 1.2 Corpo

HTML semplice. Regole:

- **Titoli**: `<h2 id="...">` e `<h3 id="...">` con `id` in minuscolo-con-trattini. Le `<h2>` formano
  l'indice «In questa pagina» e l'indice di ricerca.
- **Collegamenti interni**: scrivi i percorsi dalla radice del sito con il prefisso `@/`; il generatore
  li trasforma in relativi. Esempi: `href="@/guida/patrimonio.html#visure"`,
  `href="@/manuale/contratto.html"`, `src="@/assets/img/guida/mappa.webp"`.
  Vengono controllati: file e ancora devono esistere.
- **Niente** `style="..."`, `<style>`, `<script>`, `onclick=...` (la CSP li blocca).
- **Link esterni**: `https://...` normali; il generatore aggiunge `rel="noopener"`.

### 1.3 Segnaposti (commenti speciali, sostituiti dal generatore)

| Scrivi | Ottieni |
|---|---|
| `<!-- carosello: home-assistente -->` | il carosello di `_build/dati/caroselli/home-assistente.json` |
| `<!-- figura: guida/mappa.webp \| Testo alternativo \| Didascalia -->` | `<figure>` con immagine ingrandibile (clic → finestra), `width`/`height` letti dal file, `loading="lazy"`. Il percorso è relativo a `assets/img/`. La didascalia è facoltativa. |
| `<!-- indice -->` | elenco «In questa pagina» con le `<h2>` della pagina (le pagine di Guida e Manuale lo hanno già in cima, non serve) |
| `<!-- email -->`, `<!-- email-privacy -->` | l'indirizzo di contatto (aura@statocritico.it) o quello per la privacy, offuscati (ricomposti da main.js) |
| `<!-- macro: guida -->`, `<!-- macro: elenco -->` | la guida del linguaggio macro e l'elenco delle procedure, dal codice di AURA (`genera_procedure.py`) |
| `@@PROCEDURE@@`, `@@PROCEDURE_PAGINE@@` | quante procedure guidate ci sono e in quante pagine |
| `@@REPO@@` | l'indirizzo del repository GitHub (https://github.com/StatoCritico/AURA) |

### 1.4 Classi CSS disponibili

| Elemento | Uso |
|---|---|
| `<ol class="passi">` | passi numerati grandi (manuale, installazione) |
| `<pre class="cmd"><code>…</code></pre>` | blocco di comandi con pulsante «Copia» |
| `<div class="nota">`, `<div class="attenzione">`, `<div class="consiglio">` | riquadri; il primo `<p>` può iniziare con `<strong>Nota.</strong>` |
| `<span class="perm usa">Usa</span>`, `<span class="perm mostra">Mostra</span>`, `<span class="perm nonconf">Non configurata</span>`, `<span class="perm inattivo">Inattivo</span>` | permessi, con i colori dei pulsanti di AURA |
| `<span class="tasto">Salva</span>` | nome di un pulsante/comando dell'interfaccia |
| `<span class="percorso">Patrimonio → Visure</span>` | percorso di menu |
| `<span class="in-arrivo">In arrivo</span>` | funzione annunciata, non ancora disponibile |
| `<table class="tabella">` | tabella (avvolta automaticamente in un contenitore scorrevole) |
| `<div class="schede-griglia">` con figli `<a class="scheda-link" href="…"><span class="ic" data-icona="handshake"></span><strong>Titolo</strong><span>Testo</span></a>` | griglia di schede con icona |
| `data-icona="nome"` su un `<span class="ic">` vuoto | inserisce l'icona SVG (vedi §5) |

### 1.5 Guida: ancore obbligatorie

Ogni pagina `guida/<voce>.html` deve contenere un'ancora per ogni scheda e sotto-scheda di `menu.json`
(vedi §3): `<h2 id="<ancora scheda>">` e `<h3 id="<ancora sotto-scheda>">`. Con `--bozza` le ancore
mancanti vengono aggiunte in fondo come sezioni «Da scrivere» (avviso); senza `--bozza` sono un errore.
Struttura consigliata di ogni scheda:

```html
<h2 id="visure">Visure</h2>
<p class="chi">Chi la vede: <span class="perm usa">Usa</span> … gruppi …</p>
<p>Cosa fa…</p>
<!-- figura: guida/patrimonio-visure.webp | Scheda Visure con l'elenco delle visure | La scheda Visure -->
<h3 id="visure-scarica">Scarica visure aggiornate</h3>
…
```

---

## 2. Caroselli: `_build/dati/caroselli/<id>.json`

Un file per carosello; l'`id` (nome del file senza `.json`) si usa nel segnaposto
`<!-- carosello: id -->`. Convenzione per i nomi: `<pagina>-<argomento>`, es. `home-mappa`,
`manuale-contratto`, `per-rup-gare`.

```json
{
  "titolo": "Mappa",
  "icona": "map",
  "intro": "Tutte le sedi dell'ente su una mappa, con particelle e fabbricati del catasto.",
  "tipo": "vetrina",
  "diapositive": [
    {
      "img": "home/mappa-1.webp",
      "alt": "Mappa con i segnaposto delle sedi e il pannello dei filtri",
      "titolo": "Le sedi sulla mappa",
      "testo": "Ogni segnaposto è una sede; il colore indica …",
      "link": "@/guida/patrimonio.html#mappa",
      "etichetta_link": "Mappa nella Guida"
    }
  ]
}
```

- `titolo` (obbligatorio): titolo `<h2>` della sezione del carosello e nome accessibile.
  `"titolo_livello": 3` per usare `<h3>`. L'ancora della sezione è `id` del file (es. `#home-mappa`).
- `icona` (facoltativo): nome di un'icona (§5), mostrata accanto al titolo.
- `intro` (facoltativo): paragrafo sotto il titolo (HTML in linea ammesso).
- `tipo`: `"vetrina"` (predefinito: una diapositiva grande alla volta, testo accanto all'immagine) oppure
  `"passi"` (come vetrina, con «Passo 1 di N» sopra il titolo: manuale).
- `diapositive` (3–6 elementi consigliati):
  - `img`: percorso relativo a `sito/assets/img/`; facoltativo (diapositiva solo testo, es. l'ultima
    «Vai alla Guida»). Se il file non c'è: errore, oppure con `--bozza` un segnaposto tratteggiato.
  - `alt` (obbligatorio se c'è `img`): cosa mostra l'immagine, non ripetere il titolo.
  - `titolo` (obbligatorio), `testo` (1–2 frasi, HTML in linea ammesso, anche link con `@/`).
  - `link` + `etichetta_link` (facoltativi): pulsante sotto il testo. Percorsi interni con `@/`.
    Se manca `etichetta_link` si usa «Approfondisci».
- Ogni diapositiva può avere il **proprio** link con testo personalizzato (`link`, `etichetta_link`): è il
  modo per i rimandi «Approfondisci» dell'Avvio rapido.
- Le diapositive hanno l'ancora `#<id>-<n>` (es. `#avvio-mappa-2`): un link così apre il carosello su
  quella diapositiva.
- I caroselli con `"_segnaposto"` sono stati scritti dall'agente struttura: sostituiscili interamente
  (e togli il campo).
- Vale la SPEC: nella Presentazione l'**ultima diapositiva** di ogni carosello porta a
  `@/guida/<voce>.html`.

Senza JavaScript il carosello è un elenco di diapositive una sotto l'altra; con JavaScript diventa una
diapositiva alla volta con pulsanti precedente/successivo, punti e frecce della tastiera. Nessuna
rotazione automatica. Clic sull'immagine: ingrandimento.

---

## 3. `_build/dati/menu.json` (voci, schede, sotto-schede di AURA)

Scritto dall'agente «inventario» a partire da `frontend/src/lib/stato/voci_menu.dart`, dalle pagine
`ui/*` (sotto-schede) e da `ui/guida.dart` (descrizioni). Usato per: pannello «Menu» di
`guida/index.html`, menu laterale ad albero della Guida, controllo delle ancore della Guida, schede
d'indice. Se manca, il generatore usa `menu.esempio.json` (avviso).

```json
{
  "voci": [
    {
      "chiave": "patrimonio",
      "etichetta": "Patrimonio",
      "icona": "location_city",
      "descrizione": "Sedi, padiglioni, catasto e visure dell'ente.",
      "schede": [
        {
          "chiave": "mappa",
          "etichetta": "Mappa",
          "permesso": "patrimonio.mappa",
          "descrizione": "Le sedi su mappa con particelle e fabbricati.",
          "in_arrivo": false,
          "sottoschede": [
            { "chiave": "filtri", "etichetta": "Filtri", "descrizione": "…" }
          ]
        }
      ]
    }
  ]
}
```

- **Ordine delle voci** = ordine del menu verticale di AURA: `home, patrimonio, bim, contratti, atti,
  manutenzione, energia, archivi, trasparenza, strumenti, amministrazione`. La pagina della Guida di
  ciascuna è `guida/<chiave>.html` (le chiavi devono essere esattamente queste).
- `icona`: nome dell'icona Material (§5) come in `home_shell.dart`.
- `schede` ([] se la voce non ha schede, es. Manutenzione, Energia), nell'ordine della barra.
- Scheda: `chiave` breve in minuscolo-con-trattini (diventa l'**ancora** `#<chiave>` nella pagina della
  voce; deve essere unica nella pagina), `etichetta` come nell'interfaccia, `permesso` = chiave di
  `voci_menu.dart` (facoltativo), `descrizione` (una frase), `in_arrivo: true` per funzioni annunciate.
- Sotto-scheda: `chiave`, `etichetta`, `descrizione`; l'ancora è `#<scheda>-<sottoscheda>` (es.
  `#visure-storiche`). Le sotto-schede possono avere a loro volta `sottoschede` (stessa regola: ancora =
  ancora del genitore + `-` + chiave).
- Campo facoltativo `ancora` su voce/scheda/sotto-scheda per imporre un'ancora diversa da quella calcolata.

---

## 4. `_build/dati/link.json` (pagina link.html)

```json
{
  "gruppi": [
    {
      "chiave": "catasto",
      "titolo": "Catasto e territorio",
      "descrizione": "Banche dati catastali e cartografiche usate da Patrimonio.",
      "voci": [
        {
          "nome": "SISTER – Agenzia delle Entrate",
          "url": "https://sister.agenziaentrate.gov.it/",
          "descrizione": "Visure catastali e ispezioni ipotecarie: usato da Patrimonio → Visure.",
          "usato_in": "Patrimonio → Visure",
          "verificato": "2026-12-19"
        }
      ]
    }
  ]
}
```

- `chiave` del gruppo = ancora `#<chiave>` in `link.html`. I gruppi compaiono nell'ordine del file.
- `url` solo `https://` (verificato a mano: data in `verificato`, AAAA-MM-GG). `usato_in` facoltativo.
- Il corpo `_build/pagine/link.html` contiene solo l'introduzione; l'elenco lo genera il generatore.

---

## 5. Icone

Icone Material (Apache 2.0) disponibili, come SVG in linea scritti dal generatore:
`home, rocket_launch, memory, tune, explore, location_city, handshake, description, engineering, bolt, folder_copy, visibility, build,
admin_panel_settings, chat, map, menu_book, groups, person, security, dns, download, mail, link,
gavel, search, account_balance, apartment, info, warning, check_circle, arrow_forward, school,
receipt_long, policy, cloud, lock, settings, terminal, update, verified, smart_toy, task_alt,
menu, close, chevron_left, chevron_right, expand_more, content_copy, open_in_new, zoom_in, code,
lightbulb, new_releases, fullscreen, arrow_back`. Per aggiungerne una: copia il contenuto dell'SVG
«Outlined» di Google Material Icons (Apache 2.0) in `_build/dati/icone.json`.

Nei corpi: `<span class="ic" data-icona="handshake"></span>`. Un nome sconosciuto è un errore.

---

## 6. Altri file generati

- `sito/cerca.json`: indice di ricerca (titolo, url, testo per ogni `<h2>` di ogni pagina).
- `?v=AAAAMMGG` sugli asset (data della generazione) per forzare l'aggiornamento della cache.
- Novità: il corpo `_build/pagine/novita.html` è scritto a mano a partire dal `CHANGELOG.md`
  (una `<h2 id="v1-0">` per versione, voci in linguaggio utente).
