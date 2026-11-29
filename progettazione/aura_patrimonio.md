# AURA – Patrimonio

Voce `patrimonio` del menu di AURA (pagina radice `PatrimonioPage`,
`frontend/src/lib/ui/patrimonio/patrimonio_page.dart`, da collegare in `home_shell.dart` a cura
dell'agente generale). Ipotesi e domande aperte: [`DOMANDE_patrimonio.md`](../DOMANDE_patrimonio.md).

## Cosa fa

| Voce | Contenuto |
|---|---|
| **Mappa** | sedi con coordinate su mappa (OpenStreetMap o ortofoto RER) con le particelle catastali dell'Agenzia delle Entrate dallo zoom 16; segnaposto colorati per tipologia (grigi i dismessi), filtro per ambito; clic → scheda sintetica con la freccia che apre la scheda singola della sede in Sedi |
| **Ambiti**, **Comuni**, **Sedi**, **Padiglioni**, **Catasto** | in alto le caselle della categoria superiore (comuni: ambito; sedi: ambito e comune; padiglioni: sede, solo quelle divise in padiglioni; catasto: sede) e "Vai a scheda…"; sotto le schede **Elenco** (griglia tipo foglio di calcolo con tutte le colonne, scorrimento orizzontale) e **Scheda singola** (anche con doppio clic su una riga), con gli elementi collegati |
| Sedi – sottomenu | Immobili · Terreni · Immobili da reddito · Fabbricati dismessi (come le schede della libreria normativa); nella scheda della sede i pulsanti "Catasto della sede" e "Padiglioni" aprono quelle pagine con la sede già scelta |
| **Visure** | **Scarica aggiornate** e **Scarica storiche** (percorso guidato: filtri ambito/comune/in uso–dismesse → scelta delle sedi → catasto F/T → avvio con visura-api, esiti ogni 15 s, file nella cartella del catasto); **Allinea dati** (legge la cartella, anteprima di nuove/modificate/da sopprimere con caselle, conferma) |
| **Rendicontazioni** | simbolo "lavori in corso" e messaggio |

## Decisione: vista tabellare

Richiesta dell'utente: «è possibile utilizzare direttamente LibreOffice per mostrarle/modificarle?».
Il converter di atti-pa è **LibreOffice headless** (conversioni di file via HTTP), non un editor
web: per avere LibreOffice nella pagina serve **Collabora Online** (LibreOffice nel browser).

### (a) Collabora Online CODE incorporato via WOPI – *opzione futura*

Flusso: l'API genera un `.ods` dalla tabella (filtri compresi), lo espone con un host WOPI
(`CheckFileInfo`, `GetFile`, `PutFile`), la pagina incorpora l'iframe di Collabora; al salvataggio
(`PutFile`) l'API rilegge il foglio e applica le differenze (stessa logica di `/importa`).

Pro: è proprio LibreOffice Calc (formule, filtri, ordinamenti, copia-incolla da/verso Excel,
stampa), familiare agli uffici; nessun limite di colonne; il flusso di reimportazione esiste già.

Contro: un servizio in più (container `collabora/code`, ~1,5 GB, 1–2 GB di RAM per alcune
sessioni) da tenere aggiornato sul server dati-tec; CODE è gratuito ma "per sviluppo/uso
limitato" (avviso oltre ~20 documenti/utenti contemporanei: in produzione la licenza commerciale
Collabora o la build da sorgente MPL 2.0); WOPI va implementato (token d'accesso per file,
lock, versioni); il foglio è una **copia**: tra apertura e salvataggio altri possono cambiare il
DB → conflitti da risolvere riga per riga; tipi, menu a tendina per ambito/comune/sede e controlli
si perdono o vanno ricostruiti con la convalida di Calc; CSP (`frame-src`) e un dominio/porta in
più dietro l'Ingress; dati personali nei file temporanei.

### (b) Griglia Flutter tipo foglio – *scelta e implementata*

Librerie valutate:

| Libreria | Licenza | Note |
|---|---|---|
| **trina_grid 2.4** | MIT | fork mantenuto di pluto_grid (stessa API): colonne fisse, ridimensionamento, filtri per colonna, ordinamento, selezione di celle, copia e incolla, modifica da tastiera, menu a tendina; dipende da `shadcn_ui` (MIT) |
| pluto_grid 8 | MIT | fermo dal 2024: sostituito da trina_grid |
| syncfusion_flutter_datagrid | commerciale (Community License solo sotto 1 M$ di fatturato e 5 sviluppatori) | non utilizzabile da un'azienda sanitaria senza licenza a pagamento |

Pro: sincrona con il DB (niente copie di file), salvataggio di più celle e righe insieme
**tutto o niente** (`POST /<tabella>/blocco`, errori per riga e colonna), riferimenti (ambito,
comune, sede) come menu a tendina, colonne generate dai modelli (una colonna nuova compare da
sola), nessun servizio in più, permessi della voce applicati a ogni chiamata.

Contro: non è Calc (niente formule né grafici). Per questo c'è il pulsante **LibreOffice**:
"Apri in LibreOffice (.ods)" / ".xlsx" / "CSV" esporta la tabella filtrata (con i nomi accanto agli
id dei riferimenti); "Reimporta il foglio modificato…" mostra l'anteprima (nuove, modificate con
le differenze, errori, colonne ignorate) e applica solo se non ci sono errori. Il formato è lo
stesso che servirebbe a Collabora: l'opzione (a) si può aggiungere sopra senza toccare il resto.

## Schema (migrazioni 0030–0031, `common/patrimonio/modelli.py`)

Tutte le tabelle: `id` intero (come NocoBase), `ente_id`, `note`, `nocobase_id`, `extra` (JSON:
colonne dell'export senza un posto), `created_at`, `updated_at`.

- `ambiti`: codice, nome, descrizione, responsabile.
- `comuni`: ambito_id, nome, codice ISTAT, codice catastale (Belfiore), sigla e nome provincia
  (visura-api chiede la provincia per nome), CAP, coordinate.
- `sedi`: codice, denominazione, **tipologia** (immobile | terreno | reddito), **dismesso**,
  **ha_padiglioni**, ambito_id, comune_id, indirizzo, civico, CAP, **lat/lon**, destinazione d'uso,
  utilizzo, titolo di possesso, quota, canone, superfici (lorda, utile, terreno), volume, anno ed
  epoca di costruzione, piani, vincolo, sezione/foglio/particella + `altre_particelle`
  ("12/45; 12/46"), id bene MEF, data di dismissione. Campi ispirati al censimento MEF
  «Patrimonio della PA» (EuGEnio fase 7, `immobili_pa.py`).
- `padiglioni`: sede_id, codice, denominazione, destinazione, dismesso, piani, superfici, volume,
  anno, foglio/particella/subalterni, coordinate.
- `catasto_unita`: sede_id, padiglione_id, catasto F/T, comune e codice comune, sezione, foglio,
  particella, subalterno (chiave unica per ente), categoria, classe, consistenza e unità,
  superficie catastale, rendita, zona, microzona, indirizzo, piano; per i terreni qualità, classe,
  superficie, redditi dominicale e agrario; **titolarità** ("Proprietà per 1/1") e
  **intestata_ente** al posto degli intestatari (nessun nome né codice fiscale); soppressa; fonte
  (visura_pdf, visura_api, manuale, nocobase), visura_id, data visura.
- `visure`: sede_id, tipo (attuale | storica), catasto, provincia, comune, sezione, foglio,
  particella, subalterno, stato (da_scaricare, in_coda, scaricata, allineata, errore), id della
  richiesta a visura-api, percorso del file nella cartella del catasto, formato, impronta SHA-256
  (unica: un file si registra una volta), unità lette, errore, date.

## API (`api/src/routers/patrimonio.py`, prefisso `/api/v1/patrimonio`)

| Metodo e percorso | Cosa fa |
|---|---|
| `GET /tabelle` | colonne di tutte le tabelle (campo, etichetta, tipo, sola lettura, obbligatoria, opzioni, riferimento) |
| `GET /<tabella>` | righe con `pagina`, `per_pagina` (≤ 1000), `ordina`, `verso`, `q`, filtri `f.<campo>=v` (più valori con "\|", `_vuoto` = nullo) e i nomi dei riferimenti |
| `GET /<tabella>/voci` | id ed etichetta per selettori e "Vai a scheda…" |
| `GET /<tabella>/<id>` | riga, nomi dei riferimenti, elementi collegati |
| `POST /<tabella>`, `PATCH`/`PUT /<tabella>/<id>`, `DELETE /<tabella>/<id>` | CRUD (PUT = PATCH: l'`ApiClient` dell'app non ha patch) |
| `POST /<tabella>/blocco` | `{modifiche, nuove, elimina}` tutto o niente; 422 con `detail.errori` |
| `GET /<tabella>/esporta?formato=ods\|xlsx\|csv` | foglio con i filtri della query |
| `POST /<tabella>/importa` | file + `conferma`; anteprima o applicazione |
| `GET /mappa/config`, `GET /mappa/sedi`, `GET /mappa/tessere/<fonte>/<z>/<x>/<y>.png` | sfondi, segnaposto, tessere (proxy con copia in memoria; tessera vuota se la fonte non risponde) |
| `GET /visure/stato`, `GET /visure/sedi` | visura-api e cartella; sedi con particelle e ultima visura |
| `POST /visure/scarica`, `POST /visure/aggiorna` | accoda a visura-api; archivia i completati (JSON con richiesta e risposta) |
| `POST /visure/allinea/anteprima`, `POST /visure/allinea/conferma` | differenze e applicazione delle voci scelte (`"tutte"` o elenco di chiavi) |

Permessi: `richiede_voce('patrimonio', 'mostra'|'usa')` da `api/src/auth/gruppi.py`, importato in
modo tollerante; finché manca basta l'utente autenticato (TODO). Dati sempre filtrati per ente.

## Mappa

Portata da EuGEnio (fase5-sito: `patrimonio.html` per l'uso, `strati_gl.js` e
`fase10-edifici3d/ortofoto/strati/catasto.toml` per le particelle) in **Flutter con flutter_map**,
non come iframe: la pagina di EuGEnio dipende dalla sua API pubblica (Turnstile, geocodifica
Zornade, mappa 3D SVG) e non dalle sedi del nostro DB. Le tessere passano dall'API
(`common/patrimonio/mappa.py`) perché la CSP dell'app ha `connect-src 'self'` e il WMS catastale
non ha CORS né EPSG:3857 (riquadro chiesto in EPSG:4258 lat,lon; sotto il pixel dallo zoom 16,
EuGEnio invece riproietta riga per riga e ricolora le linee). Fonti cambiabili con
`PATRIMONIO_TESSERE_MAPPA`, `PATRIMONIO_ORTOFOTO_WMS`, `PATRIMONIO_ORTOFOTO_LIVELLO`,
`PATRIMONIO_CATASTO_WMS`.

## Visure

- Client minimale di visura-api in `common/patrimonio/visura_client.py` (`VISURA_API_URL`):
  `POST /visura` per particella e catasto, `GET /visura/{id}` per l'esito. visura-api restituisce
  JSON (immobili; intestati per i terreni), non il PDF, e non offre le visure storiche: "Scarica
  storiche" risponde 501 con la spiegazione, a meno di `VISURA_API_STORICHE=1` (servizio esteso
  che accetta `"tipo_visura": "storica"`).
- Cartella: `common/percorsi.py` (chiave `catasto`), altrimenti `AURA_CATASTO_DIR`,
  `AURA_ARCHIVIO_CONTRATTI/catasto`, `ARCHIVIO_DIR/catasto` (`archivio_catasto.py`). File:
  `<COMUNE>/<COMUNE>_F<fg>_P<part>[_S<sub>]_<F|T>_<attuale|storica>_<data>.json`; i PDF scaricati a
  mano da SISTER si mettono nella stessa cartella (anche in sottocartelle).
- Allinea: lettore dei PDF **portato da EuGEnio Visure** (`common/patrimonio/lettore_visure/`,
  regole in `regole.toml`) + JSON di visura-api; un'unità per chiave (prima le attuali, poi la più
  recente); intestatari letti solo per titolarità e `intestata_ente` (codici in
  `PATRIMONIO_CF_ENTE`) e scartati; sede assegnata da foglio/particella (e `altre_particelle`)
  delle sedi con il codice catastale del comune, o dalla sede per cui era stata scaricata la
  visura; le unità di una particella visurata che non compaiono più si propongono come soppresse.

## Import NocoBase

`deploy/manutenzione/importa_nocobase.py --ente <codice> --mappa nocobase_patrimonio.yaml
ambiti=… comuni=… sedi=… [--dry-run]`: CSV/xlsx/ods, mappa colonne in YAML (riferimenti
`campo@nome|codice|nocobase_id`, traduzioni di valori), colonne non mappate in `extra`,
rilanciabile (riconosce le righe da `nocobase_id`), tutto o niente.

## File

- DB: `deploy/k8s/sql/0030_patrimonio.sql`, `0031_catasto_visure.sql` (+ `kustomization.yaml`, `sql/README.md`)
- Python: `common/patrimonio/` (`modelli.py`, `tabelle.py`, `fogli.py`, `mappa.py`, `archivio_catasto.py`,
  `visura_client.py`, `allinea.py`, `importa_nocobase.py`, `lettore_visure/`), `api/src/routers/patrimonio.py`
  (una riga in `api/src/main.py`), `deploy/manutenzione/importa_nocobase.py` e `nocobase_patrimonio.yaml`
  (`.dockerignore` li include), `api/requirements.txt` (+ pypdf)
- Flutter: `frontend/src/lib/ui/patrimonio/` (`patrimonio_page.dart`, `navigazione.dart`, `api_patrimonio.dart`,
  `griglia.dart`, `pagina_tabella.dart`, `scheda_singola.dart`, `scheda_sintetica.dart`, `mappa_page.dart`,
  `visure_page.dart`), `pubspec.yaml` (+ trina_grid, flutter_map, latlong2)
- Test: `common/tests/test_patrimonio.py` (+ `patrimonio_visure_sintetiche.py`, da EuGEnio, richiede reportlab),
  `api/tests/test_patrimonio_api.py`, `frontend/src/test/patrimonio_test.dart`

## Stato

Fatto: tutto quanto sopra; test Python (12 + 3) e Flutter (2 test di widget, `flutter analyze`
pulito salvo l'avviso di deprecazione di `material.dart` dell'SDK 3.50 usato per la prova; il
progetto dichiara Flutter 3.38) eseguiti nel container.

Resta: collegare `PatrimonioPage` nel menu; mappa colonne vera dell'export NocoBase; prova su
MySQL reale e con visura-api autenticato su SISTER (e chiarimento dei termini d'uso dell'Agenzia);
visure storiche (servizio o PDF a mano); lettore da tarare su visure vere (`regole.toml`); opzione
Collabora (a) se richiesta; Rendicontazioni.
