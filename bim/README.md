# Servizio BIM di AURA

Converte gli IFC nel formato Fragments, ne estrae l'indice (elementi, proprietà, quantità, piani), cerca le interferenze
(clash) e confronta due versioni. Serve anche il visualizzatore, sotto `/bim3d/`. È senza stato e senza database: riceve un
file, restituisce il risultato, cancella tutto. Contratto con il resto di AURA: `progettazione/aura_bim.md`.

La libreria di [That Open](https://github.com/ThatOpen) (MIT) e web-ifc (MPL-2.0) arrivano da npm con versione esatta e non
si modificano. Il servizio le usa **solo** in `src/server/adattatore.js`.

## Avvio

    npm ci
    BIM_API_KEY=... npm start        # porta 8080
    npm test                         # prove (gli IFC sintetici sono in tests/ifc)
    npm run build                    # visualizzatore in dist/web; se manca, il servizio parte lo stesso

    docker build -t aura-bim:latest bim     # dalla radice del repository
    docker run --read-only --tmpfs /tmp:size=1024m --cap-drop ALL -m 4g -e BIM_API_KEY=... -p 8080:8080 aura-bim:latest

Dietro un proxy aziendale che ricifra il traffico: `docker build --secret id=ca,src=/percorso/ca.pem …`.

| Variabile | Predefinito | |
|---|---|---|
| `BIM_API_KEY` | vuota | chiave di `/api` (intestazione `X-API-Key`). **Senza chiave `/api` risponde 503** |
| `BIM_PARALLELE` | 1 | lavori insieme (conversioni, correzioni, clash, confronti); oltre: 429 |
| `BIM_MEMORIA_MB` | 4096 | memoria residente massima di un lavoro: oltre, il processo figlio si ferma (413) |
| `BIM_TEMPO_MAX_S` | 1800 | durata massima di un lavoro (504) |
| `BIM_MASSIMO_MB` | 1024 | dimensione massima dei file ricevuti, e dell'IFC dentro un `.ifczip` |
| `BIM_TEMPO_CARICAMENTO_S` | 900 | tempo massimo per ricevere la richiesta |
| `BIM_TMP` | cartella temporanea del sistema | file in lavorazione |
| `BIM_WEB_DIR` | `dist/web` | visualizzatore costruito |
| `BIM_PORTA` | 8080 | |
| `LOG_LEVEL` | `INFO` | con `WARNING` o `ERROR` si registrano solo gli errori |

## Quanto server serve

Misure del 24/12/2026 su 2 CPU, con un modello strutturale vero (IFC4, 1541 elementi) e con lo stesso ripetuto più volte:

| IFC | conversione e indice | memoria di picco | `.frag` |
|---|---|---|---|
| 8,6 MB | 5 s | 390 MB | 0,7 MB |
| 35 MB | 13 s | 510 MB | 1,9 MB |
| 108 MB | 23 s | 910 MB | 5,1 MB |

Quindi circa **350 MB fissi più 5-6 MB per ogni MB di IFC**. I modelli architettonici con molte geometrie complesse e pochi
elementi ripetuti possono chiedere di più: per dimensionare conviene contare 10 MB per MB. Lo spazio in `/tmp` è circa 3
volte l'IFC, e se è un tmpfs conta nella memoria del contenitore. Clash rigido sullo stesso modello senza le barre
d'armatura: 951 coppie in 14 s, 450 MB.

## API

`GET /healthz` e `GET /versione` non chiedono la chiave. Gli errori sono JSON `{errore, dettagli}`: 400 richiesta sbagliata,
401 chiave, 413 troppo grande (file o memoria), 422 file non valido, 429 occupato (con `Retry-After`), 503 chiave non
configurata, 504 tempo scaduto, 507 disco pieno.

### `POST /api/converti`
Corpo: il file `.ifc` o `.ifczip` grezzo (un solo IFC per archivio; ifcXML non gestito). Risposta: zip con `modello.frag`,
`indice.json`, `esito.json` (impronta, statistiche, tempi, memoria, versioni dei componenti, avvisi).

Regole dell'indice, oltre al contratto:
- **coordinate**: metri, Z in alto, le stesse dell'IFC (compreso il posizionamento del sito; non `IfcMapConversion`). I
  Fragments sono invece Y in alto e spostati vicino all'origine: con `[tx, ty, tz]` = `getCoordinates()` del modello, il
  punto IFC `(x, y, z)` è `(x + tx, z + ty, −y + tz)` nel `.frag`. Lo spostamento è diverso per ogni modello;
- `classe` ha la grafia dello schema (`IfcWall`), non quella maiuscola dei Fragments; `piano` è l'`id` in `piani`, la `quota`
  è quella assoluta in metri;
- `pset`: le proprietà del tipo e dell'elemento insieme, l'elemento prevale. I valori restano nell'unità del progetto
  (`unita`). Proprietà complesse come `Nome.sotto`, con limiti come `{min, max, valore}`;
- `quantita`: convertite in metri, m², m³, kg. Lo stesso nome in un secondo insieme diventa `Insieme.nome`;
- `codice` è il `Tag`; in più ci sono `classificazioni`, `tipo_predefinito`, `nome_lungo`, `descrizione` e `geometria`
  (`area`, `volume`, `triangoli`, **calcolati dalla mesh**, non letti dal modello; `centro` e `momenti` della superficie, con cui
  il confronto riconosce un elemento girato o specchiato dentro lo stesso `box`);
- non si leggono i property set predefiniti con attributi propri (es. `IfcDoorLiningProperties`).

### `POST /api/clash`
Multipart: `m0`, `m1`, … (`.frag`, al massimo 20), `parametri` (JSON del contratto) e, facoltativo, il file `elementi`. Senza `gruppi.b` si confronta A con sé
stesso. Filtri: `classi`, `classi_escluse`, `guid`. Le classi si confrontano per nome, senza sottoclassi. Locali, aperture ed
elementi virtuali entrano solo se nominati in `classi`.

- `rigido`: `distanza_mm` è **negativa** ed è la profondità: lo spostamento, stimato mai per eccesso, che serve a separare i
  due solidi. Fino a `tolleranza_mm` (10) non è clash. Un solido tutto dentro l'altro si trova anche se le superfici non si
  toccano.
- `distanza`: coppie più vicine di `distanza_mm`; 0 se si toccano o si compenetrano.
- `duplicati`: stesse forme nello stesso posto, entro `tolleranza_mm` (5).
- `escludi_stesso_elemento` (vero): salta lo stesso GUID in due modelli e un assieme con le sue parti. Nei duplicati non
  vale, perché lì lo stesso GUID in due modelli è proprio ciò che si cerca.
- `elementi` (JSON) dice gli elementi già scelti da chi chiama, per `id` dell'indice. È un file e non un campo perché può essere
  di molti MB (i campi hanno un limite di 1 MB): `{a, b}` = per ogni modello gli id del gruppo o `null`, e i filtri di quel gruppo
  non valgono più, locali compresi; `cambiati` = per ogni modello gli id cambiati, e si provano solo le coppie con almeno uno di
  questi; `coppie` = `[[modello, id, modello, id], …]`, e si provano solo queste (ogni esito ha `coppia`, la posizione
  nell'elenco; `riepilogo.coppie_incerte` quelle esaminate per campioni).
- Ogni lato di un esito ha anche `piano`, il nome del piano che contiene l'elemento (o `null`).
- `riepilogo.incerte`: contatti su superfici curve o complesse esaminati per campioni, senza trovare niente oltre la
  tolleranza. `approssimata: true` sull'esito: due superfici senza volume che si attraversano, profondità non misurabile.
- Oltre `massimo` (5000) ci si ferma e `troncato` è vero. Esiti ripetibili, dal più profondo.

### `POST /api/ids`

`multipart/form-data`: i `.frag` come `m0`, `m1`…, il file `ids` (JSON: l'IDS già letto e controllato da `common/bim/ids.py`, `leggi`; il
servizio non interpreta XML) e il campo `parametri` `{versioni:[nome di ogni modello], file, massimo}`. Risposta `{riepilogo, esiti}` con la
stessa forma e le stesse chiavi del visualizzatore (`RiepilogoIds`, `EsitoIds` in `src/web/tipi.ts`).

Il valutatore (`src/server/ids.js`) è di AURA; il visualizzatore usa quello di `@thatopen/components`. Differenze con la 3.6.1, verificate in
`tests/ids_confronto.test.js` sugli stessi IFC e IDS:

| Requisito | Libreria | Servizio |
|---|---|---|
| classificazione, «parte di» | nessun controllo: risulta superato | controllati |
| materiale | solo sul primo elemento | su tutti, anche ereditato dal tipo |
| facoltativo (`optional`) | passa sempre | se il dato c'è, deve essere giusto |
| attributo, classificazione, «parte di» come condizione | non trova nessun elemento | controllati |
| misure con un valore | come scritte nel modello | convertite in unità SI, come vuole IDS |
| proprietà scritta ma vuota | accettata (il visualizzatore la corregge dall'indice) | non compilata |
| uguaglianza fra numeri | esatta | con la tolleranza di IDS 1.0 (1e-6) |
| elenco e modello insieme, espressioni XSD (`\i`, `\c`, sottrazioni) | ultima regola, sintassi JavaScript | tutte le regole, sintassi XSD |
| IFC2X3, classe data dal tipo (`IfcFlowTerminal` + `IfcAirTerminalType`) | non riconosciuta | riconosciuta |

Dove la libreria darebbe un esito sbagliato l'adattatore se ne accorge dal file (`limiti` in `src/web/adattatore/ids.ts`) e la specifica risulta «non
eseguita», con l'invito a eseguirla sul server; restano senza avviso la tolleranza, IFC2X3 e le classi tolte dalla conversione. Anche il servizio dichiara
«non eseguita», mai «superata», ciò che non può sapere: classi e attributi che la conversione non conserva (`IfcTask`, `ObjectPlacement`…), proprietà dei
materiali, unità sconosciute, vincoli non leggibili.

### `POST /api/confronta`
Multipart: `prima` e `dopo`, due `indice.json` (anche gzip). Risposta: `{riepilogo, aggiunti, tolti, modificati}`; ogni
modificato ha `modifiche: [{campo, prima, dopo}]`. Confronto per GUID: se il programma li rigenera a ogni esportazione,
risulta tutto tolto e aggiunto. Si vedono anche gli spostamenti (da 1 mm, dal `box`), i cambi di forma (`geometria.volume`,
`geometria.area`) e le rotazioni dentro lo stesso ingombro (`geometria.disposizione`): queste ultime solo se tutti e due gli indici
hanno `geometria.momenti`, altrimenti lo dice un avviso e la versione va riconvertita.

### `POST /api/scrivi`
Multipart: `ifc` (il file STEP, non `.ifczip`) e `richiesta` (JSON). Corregge attributi e proprietà senza riscrivere il file: ciò che non si chiede resta uguale byte per
byte (`src/server/step.js`, `scrivi.js`; regole in `progettazione/aura_bim_correzioni_piante.md`).

- `{modo: "leggi", guid: […], proprieta: [[pset, nome], …]}` → `{schema, elementi: {guid: {classe, attributi, proprieta}}, ripetuti, mancanti}`. Ogni proprietà è `{v, t, o, c, x}`:
  valore, tipo IFC, origine (`elemento`, `tipo` o `null`), in comune con altri elementi, perché non si può cambiare.
- `{modo: "scrivi", modifiche: [{guid, attributi: {Name: "…"|null}, proprieta: [{pset, nome, valore, tipo}]}]}` → zip con `corretto.ifc` ed `esito.json`. O tutte le modifiche o
  nessuna (422). `tipo` serve solo alle proprietà che non hanno ancora un valore.

## Rilievi (nuvole di punti)
Il servizio non le tocca: le prepara il worker (`common/bim/nuvole_prepara.py`) e il visualizzatore le legge dall'API di AURA a
blocchi (`src/web/adattatore/nuvole.ts`). Nuvole sintetiche: `node tests/genera_nuvole.mjs modello.ifc uscita.las 1000000`; prove nel
browser: `PYTHON=… node tests/web/prova_nuvole.mjs [screenshot] [punti della nuvola grande]`.

## Sicurezza
Ogni lavoro è un processo figlio senza la chiave nell'ambiente. Il corpo va su disco, non in memoria. Degli `.ifczip` si
contano i byte veri, con un limite di dimensione e di compressione. L'immagine gira senza root e con il disco in sola
lettura; serve solo `/tmp`. Il servizio parla HTTP: fuori dalla rete interna va messo dietro un proxy con TLS.

## Tavole (spazio carta)

`src/web/dati/foglio_disegno.ts` disegna un foglio (contratto in `dati/foglio.ts`) su una superficie qualunque in millimetri, lo schermo o
il PDF; `dati/foglio_pdf.ts` scrive il PDF vettoriale, `dati/genera.ts` impagina una serie da un modello, `dati/stampa.ts` disegna molte
tavole una per volta e le manda ad AURA, che le unisce. I caratteri incorporati sono in `src/web/caratteri` (Roboto, Apache 2.0).

    node --test tests/foglio.test.js                       # senza browser: misure, formati, impaginazione
    npm run build && node tests/web/prova_simulazione.mjs [cartella]   # simulazione dei lavori: API finta, modelli veri e Chrome
    npm run build && PYTHON=…/venv/bin/python node tests/web/prova_tavole.mjs [cartella]   # API vera e Chrome; QUANTE=200
