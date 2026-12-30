# AURA – Patrimonio

Voce `patrimonio` del menu di AURA (pagina radice `PatrimonioPage`,
`frontend/src/lib/ui/patrimonio/patrimonio_page.dart`, da collegare in `home_shell.dart` a cura
dell'agente generale). Ipotesi e domande aperte: [`DOMANDE_patrimonio.md`](../DOMANDE_patrimonio.md).

## Cosa fa

| Voce | Contenuto |
|---|---|
| **Mappa** | sedi con coordinate su mappa: apertura sulle tre province romagnole; pannello dei livelli (caselle) con sfondi Mappa OSM e Ortofoto RER (accesa), edifici (cerchi azzurri, anelli da zoom 16), terreni (rombi verdi), sedi dismesse (spente); i raggruppamenti territoriali nTTT non ci sono (entità di area senza luogo fisico, esclusi anche dalle posizioni ANNCSU); particelle catastali e contorni dei fabbricati AdE (spenti, visibili da zoom 16) come in EuGEnio; tessere di mappa e ortofoto dal browser con ripiego sul proxy dell'API (`/mappa/prova-tessere` per la diagnosi); riepilogo delle sedi senza coordinate (`diagnosi`); filtro per ambito; clic → scheda sintetica con la freccia che apre la scheda singola della sede in Sedi |
| **Identifica** (18/12/2026) | correzione delle particelle catastali di una sede scegliendole sulla mappa: sede (anche senza punto), particelle del WFS AdE attorno caricate e colorate (della sede, da aggiungere, da togliere, di un'altra sede), clic su particelle ed edifici, rettangolo con Maiusc, punto trascinabile, subalterni, anteprima con caselle e conferma che scrive la tabella `catasto` e `catasto_mappa` (sezione «Identifica» qui sotto) |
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

## Schema: tabelle reali di NocoBase (29/11/2026)

Ambiti, comuni, sedi, padiglioni e catasto sono le tabelle del database NocoBase su datitec,
lette e scritte direttamente (progettazione/aura_dati_ente.md, `common/dati_ente/modelli.py`): la
griglia e la scheda mostrano tutte le colonne reali (sedi: codice = numero dell'ambito 1-99 + 3 caratteri, tipo
edificio/terreno/raggruppamento, categoria, possesso e dicitura, dismessa, superfici interna,
pavimentata, verde, scoperta, lat/long, centro di costo, Infocad, planimetrie…), le colonne di
sistema (uuid, valido_dal/al, origine, creato/modificato, bitrix_id) in fondo e in sola lettura.
"Elimina" chiude la validità. Le tabelle parallele delle migrazioni 0030–0032 sono state tolte;
nel database di AURA (`0030_aura_patrimonio_extra.sql`, `common/patrimonio/modelli.py`) restano:

- `visure`: sede_id (sedi.id di NocoBase), tipo (attuale | storica), catasto, provincia, comune,
  foglio, particella, subalterno, stato, id della richiesta a visura-api, file, impronta, unità
  lette, errore, date;
- `catasto_visure`: per uuid di un'unità della tabella `catasto`, i dati dell'ultima visura che
  la tabella reale non ha (catasto F/T, codice Belfiore, classe, consistenza, rendita, zona,
  microzona, piano, redditi dei terreni, **titolarità** e **intestata_ente**, soppressa, fonte).

Sottomenu delle sedi: Immobili = edifici non dismessi; Terreni = terreni; Immobili da reddito =
sedi con `da_reddito = 1` (campo apposito, migrazione v10 del 29/11/2026; prima della v10 la lista è vuota,
senza errore: un filtro su una colonna facoltativa assente non restituisce righe);
Fabbricati dismessi = edifici dismessi.

## API (`api/src/routers/patrimonio.py`, prefisso `/api/v1/patrimonio`)

| Metodo e percorso | Cosa fa |
|---|---|
| `GET /tabelle` | colonne di tutte le tabelle (campo, etichetta, tipo, sola lettura, obbligatoria, opzioni, riferimento) |
| `GET /<tabella>` | righe con `pagina`, `per_pagina` (≤ 1000), `ordina`, `verso`, `q`, filtri `f.<campo>=v` (più valori con "\|", `_vuoto` = nullo; `f.con_padiglioni` sulle sedi), `storico=1` (anche le righe chiuse) e i nomi dei riferimenti |
| `GET /<tabella>/voci` | id ed etichetta per selettori e "Vai a scheda…" |
| `GET /<tabella>/<id>` | riga, nomi dei riferimenti, elementi collegati |
| `POST /<tabella>`, `PATCH`/`PUT /<tabella>/<id>`, `DELETE /<tabella>/<id>` | CRUD (PUT = PATCH: l'`ApiClient` dell'app non ha patch); sulle tabelle di NocoBase DELETE chiude `valido_al` |
| `POST /<tabella>/blocco` | `{modifiche, nuove, elimina}` tutto o niente; 422 con `detail.errori` |
| `GET /<tabella>/esporta?formato=ods\|xlsx\|csv` | foglio con i filtri della query |
| `POST /<tabella>/importa` | file + `conferma`; anteprima o applicazione |
| `GET /mappa/config`, `GET /mappa/sedi`, `GET /mappa/tessere/<fonte>/<z>/<x>/<y>.png` | sfondi, segnaposto, tessere (proxy con copia in memoria; tessera vuota se la fonte non risponde) |
| `GET /mappa/contorni?ids=1,2,…` | contorni catastali di al massimo 6 sedi (WFS AdE, conservati per sede in `<archivio>/mappa_contorni/<ente>/`) |
| `GET /visure/stato`, `GET /visure/sedi` | visura-api e cartella; sedi con particelle e ultima visura |
| `POST /visure/scarica`, `POST /visure/aggiorna` | accoda a visura-api; archivia i completati (JSON con richiesta e risposta) |
| `POST /visure/allinea/anteprima`, `POST /visure/allinea/conferma` | differenze e applicazione delle voci scelte (`"tutte"` o elenco di chiavi) |

Permessi: `richiede_voce('patrimonio', 'mostra'|'usa')` da `api/src/auth/gruppi.py`, importato in
modo tollerante; finché manca basta l'utente autenticato (TODO). Dati sempre filtrati per ente.

## Mappa

(17/12/2026) Viste **2D / 3D / Modello (in preparazione)** (`frontend/src/lib/ui/patrimonio/modo_mappa.dart`) e
elenco degli edifici di **Manutenzione** ed **Energia** con la stessa mappa (`edifici_mappa_page.dart`: messaggio
`vai` alla pagina della mappa, anello sulla sede scelta; rotte `/mappa/...` aperte anche con le voci Manutenzione o
Energia). La vista «3D Tiles» (Google tramite Cesium ion), preparata l'11/12, è stata tolta prima dell'installazione:
per un ente pubblico Cesium chiede un piano a pagamento, e le regole di Google vietano copie dei tile sul server.

Dal 01/12/2026 la mappa è la pagina della mappa di EuGEnio (pagina «Modelli 3D»: `ortofoto.js`,
`edificio3d.js`, `confini_gl.js`; stesso autore, AGPL-3.0) portata come **pagina web statica**
`frontend/src/web/mappa3d/` (MapLibre GL 5.24 e PMTiles 4.4 inclusi, niente CDN), mostrata dalla
pagina Flutter `mappa_page.dart` in un iframe della stessa origine (`vista_mappa_web.dart`, come
l'editor della trasparenza) con una CSP propria (location `/mappa3d/` di `frontend/nginx.conf` e
`nginx-locale.conf`). Flutter tiene comandi (ambito, Romagna, inquadra, 2D/3D), livelli, riepilogo
delle coordinate e crediti, chiede `/mappa/config` e `/mappa/sedi` e li passa alla mappa con
postMessage; la mappa rimanda lo stato (zoom, modo, avvisi sulle tessere) e il clic su una sede
(scheda sintetica). Protocollo in `web/mappa3d/aura_mappa.js`.

- Ortofoto: AGEA 2022-2024 RGB del Geoportale AGEA (tutta Italia, CC BY 4.0, note legali
  verificate il 01/12/2026), tessere già pronte chieste dal browser (CORS aperto), un livello per
  anno con il più recente sopra (dove un anno non ha volato la tessera è trasparente); zoom 6–18,
  oltre si ingrandisce. Prima (fino al 30/11/2026) WMS della Regione Emilia-Romagna, nero fuori
  regione.
- 3D: corpi estrusi dagli archivi PMTiles di EuGEnio (`https://eugenio.statocritico.it/edifici3d/
  archivi.json`, CORS aperto; DBTR dei comuni dove ci sono, in Romagna Cesena, Forlì, Ravenna,
  Rimini, Riccione, Faenza, Lugo…), viste e tastiera di EuGEnio; terreno piatto (le tessere del
  terreno e il ripiego OSM di EuGEnio non hanno CORS o chiedono la verifica anti-robot).
- Ripiego: se le tessere non arrivano al browser la mappa passa al proxy dell'API
  (`/mappa/tessere/<fonte>/<z>/<x>/<y>.png?anno=`), poi chiede `/mappa/prova-tessere` e lo scrive.
  Il catasto (WMS AdE, né CORS né EPSG:3857) passa sempre dal proxy.
- Categorie (01/12/2026, `sedi.categoria`): ospedali +25% e più chiari, distretto come sono,
  territorio (con supporto, terreni e senza categoria) −25% e più scuri; sulla riga dei comandi (dopo
  pulsanti, 2D/3D e conteggio, a larghezza fissa come la casella Ambito) due scelte
  per scrivere sulla mappa i **nomi interi** (predefinito: ospedali) e i **codici** NXXX (predefinito:
  fino al distretto) delle sedi: nessuno / ospedali / distretto / territorio (tutte). Glifi Noto Sans
  serviti dalla pagina (`web/mappa3d/glyphs`, SIL OFL).
- Nomi dei comuni (01/12/2026): `web/mappa3d/dati/comuni_nomi.json` (punti dai file dei confini,
  abitanti ISTAT 2011; `deploy/manutenzione/genera_nomi_comuni.py`): da zoom 7 quelli sopra i 10.000
  abitanti, da zoom 11 tutti.
- Contorni delle sedi (01/12/2026, da zoom 15, livello «Contorni delle sedi»): retino del colore
  della sede, velatura uniforme semitrasparente (opacità 0,35, niente righe). Le particelle vengono dal **WFS INSPIRE dell'AdE** (`common/patrimonio/contorni.py`,
  `GET /mappa/contorni`; solo riquadro, niente filtri, 5-20 s a richiesta, risultato conservato per
  sede e ricalcolato se cambiano punto o particelle): quelle della tabella `catasto` entro 250 m dal
  punto, altrimenti quella che contiene il punto. Per gli **edifici** dentro un archivio 3D di
  EuGEnio il retino va sui **corpi di fabbrica** con lo stesso foglio e numero (proprietà `foglio` e
  `numero` dei corpi DBTR) e la particella resta tratteggiata; senza archivio, o se lì non c'è nessun
  corpo di quella particella, il retino copre la particella.
- Doppio clic e rotella (17/12/2026): il **doppio clic** inquadra i confini della particella catastale (o delle
  particelle) della sede il cui contorno contiene il punto o, se non ce n'è, della sede visibile più vicina al punto
  (`zoomParticella` in `aura_mappa.js`; la mappa va subito sulla sede e poi sulla particella, al più zoom 19,5; senza
  particella resta sulla sede a zoom 18); Maiusc + doppio clic allontana; il clic singolo su una sede apre la scheda
  dopo 280 ms, così il doppio clic sul simbolo non la apre. **Rotella** a circa 0,4 livelli di zoom per scatto
  (`setWheelZoomRate(1/162.5)`, touchpad 1/62.5; MapLibre di serie 1/450; la prima versione 1/130 e 1/50 era un po'
  troppo veloce, ridotta del 20% il 17/12): una venticinquina di scatti dalla Romagna (zoom 8-9) al singolo edificio
  (17-18). La **scheda sintetica** della sede (clic sul simbolo) ha la freccia per la scheda intera e la **X** per
  chiuderla: sopra la mappa il clic fuori dalla finestra lo riceve l'iframe e non la chiude.
- Contorni preparati di notte (17/12/2026, `common/patrimonio/contorni_notte.py`, `worker/src/contorni.py`): il
  worker scarica i contorni di **tutte le sedi** con le coordinate nella finestra `PATRIMONIO_CONTORNI_NOTTE`
  (predefinita `01:30-05:30`; vuota o `spento` = giro spento), **una richiesta alla volta** con
  `PATRIMONIO_CONTORNI_PAUSA` secondi tra l'una e l'altra (3) e al più `PATRIMONIO_CONTORNI_MASSIMO` richieste a notte
  (1500); prima le sedi senza file o cambiate (punto o particelle della tabella `catasto`), poi quelle più vecchie di
  60 giorni; al primo 403, 429 o 503 il giro si ferma fino alla notte dopo. File in `<archivio>/mappa_contorni/`
  (`<id>.json`, `riepilogo.json`, `errori.json`; i vecchi file in `mappa_contorni/<ente>/` sono ignorati, VERSIONE 2).
  `GET /mappa/contorni` accetta ora fino a 200 id: restituisce quelli pronti, ne chiede al WFS al più 6 nuovi e
  mette gli altri in `in_attesa` (la pagina li richiede); `GET /mappa/contorni/riepilogo` dà l'esito dell'ultimo
  giro, la finestra, i file pronti e le sedi non riuscite (la riga della tabella delle rotte qui sopra va letta così).
  Il servizio WFS è CC BY 4.0 senza limiti dichiarati: le regole servono a non pesare su un servizio pubblico unico.
  I **corpi degli edifici** non passano dal server: vengono dagli archivi PMTiles di EuGEnio (sito dello stesso autore,
  nessun limite di terzi) e li conserva la cache del browser. Possibile evoluzione: importare due volte l'anno il
  **download massivo** della cartografia catastale AdE (GML per regione, `GetDataset.php`) invece delle richieste al WFS.

- Vista **Modello** (18/12/2026, richiesta dell'utente: «preleva da EuGEnio le funzionalità per il disegno dei tetti e
  delle finestre a 1/8 della superficie»): `web/mappa3d/aura_modello.js` collega alla mappa la vista three.js dei
  «Modelli 3D» di EuGEnio (`web/mappa3d/eugenio/vista3d.js` ed `edifici_calcoli.js`, copiati senza modifiche, versione
  del 10/12/2026; three.js r186 in `web/mappa3d/lib/three`, MIT, caricato alla prima apertura). Inclinata come il 3D;
  dallo zoom 15 i corpi entro 300 m dal centro (celle `contesto/` degli archivi di EuGEnio, ricaricate quando il centro
  si sposta di 120 m) con muri, tetti, volumi tecnici, ombre del sole dell'ora attuale e finestre. **Tetti**, in
  ordine: (0) **scelto da un utente** con la tegola (sotto); (1) falde misurate dal DSM date dall'archivio (oggetto
  `tetto` del corpo); (2) falde o tetto piano misurati dal **LiDAR** pubblicati da EuGEnio (`<lidar>lidar/falde/`,
  `lidar` in `archivi.json`: al 18/12 il DSM della costa 2019, da Cesenatico a Cattolica; sospesi nelle pagine di
  EuGEnio); (3) falde dal colmo del DB topografico; (4) **tetto ipotizzato** di EuGEnio (22° in pianura, 32° in
  montagna; piani capannoni, corpi oltre 1.500 m² o con lato corto oltre 25 m, gronda sotto 3 m, cortili, piante poco
  rettangolari). Pulsante «Tetti»: scelti e stimati / solo scelti / tutti piani. Le forme dei tetti misurate dal server
  di EuGEnio per i DBSN (`/api/edifici/osm`) non si usano: la rotta è protetta dalla verifica anti-robot del sito.
  **Finestre** ipotetiche (casella «Finestre»): per ogni piano superficie finestrata = superficie in pianta ÷ 8 (DM
  5/7/1975), finestre 1,20 × 1,50 m sui lati esposti; piani stimati dalla gronda (`pianiCorpo`). Con le visure in XML i
  piani reali andranno in `pianiDaVisure()` di `aura_modello.js` (`pianiDato` del corpo). I corpi delle sedi nella vista
  (foglio e numero delle particelle del contorno) in azzurro.
- **Coperture: tetti disegnati dagli utenti** (18/12/2026 sera, richiesta dell'utente: «attivare le funzioni, in EuGEnio
  disattivate, perché sia l'utente stesso a disegnare le falde, e AURA le memorizzi e le ricordi»): pannello in alto a
  destra nella vista Modello con la **tegola** della sezione «Coperture» delle pagine Edificio di EuGEnio (spenta nei
  Modelli 3D): forma (automatica = `E.tettoScelto`, capanna sul lato lungo o padiglione, anche con i cortili; capanna;
  padiglione; una falda; piano) e inclinazione (5-60°, 22° all'inizio); clic su un edificio = gli dà quel tetto, un
  secondo clic con la stessa scelta lo riporta alla stima; Esc spegne la tegola. Le scelte si salvano nel database di
  AURA (tabella `tetti_scelti`, migrazione 0111; `GET/PUT/DELETE /mappa/tetti`, `POST /mappa/tetti/importa`; registro
  delle attività, entità `tetto`) e valgono per tutti gli utenti dell'ente in tutte le mappe (Mappa, Identifica,
  Manutenzione, Energia); chiave «archivio|id del corpo» come in EuGEnio: **Esporta** scarica un file «eugenio-tetti»
  (con anche la forma) e **Importa** accetta i file esportati da AURA o da EuGEnio. Leggere: chi apre la mappa;
  disegnare: «Usa» su Mappa, Identifica, Manutenzione o Energia (altrimenti la tegola è spenta).
  Dal 23/12/2026 (migrazione 0149) la forma si gira, la quota di gronda si corregge e le falde si disegnano a mano:
  `aura_tetti_falde.md`.
- **Identifica** (18/12/2026, `common/patrimonio/identifica.py`, rotte `/identifica/...`, migrazione 0111,
  `frontend/.../identifica_page.dart`, `web/mappa3d/aura_identifica.js`): voce del menu propria
  (`patrimonio.identifica`, «Mostra» per guardare e fare l'anteprima, «Usa» per confermare). Rotte:
  `GET /identifica/stato?sede_id` (sede, righe del catasto raggruppate per particella con il codice Belfiore, particelle
  di Identifica, contorno, codici dei comuni), `GET /identifica/particelle?lat&lon&raggio` (FeatureCollection del WFS
  AdE fino a ±600 m con le sedi che hanno già ogni particella), `POST /identifica/anteprima` e `POST
  /identifica/conferma` ({sede_id, aggiungi: [{rif, geometria, subalterni}], togli: [{rif} | {belfiore, foglio,
  numero}], punto, scelte, visure}). La conferma: righe nuove della tabella `catasto` (origine «aura», comune catastale
  dal Belfiore, subalterno vuoto o una riga per subalterno), righe chiuse (valido_al), `catasto_mappa` (stato
  inclusa/esclusa, geometria, uuid delle righe), punto della sede, visure facoltative (con «Usa» su Visure) e contorno
  ricalcolato subito; registro delle attività (entità `identifica`). Il contorno (`contorni.py`, VERSIONE 3) usa le
  geometrie di `catasto_mappa` senza limite di distanza e senza WFS se coprono tutte le particelle, non disegna mai le
  escluse, cerca le particelle della tabella catasto con il **codice Belfiore** del comune catastale e dà l'esito
  «parziale» con l'elenco `mancanti` quando alcune non sono entro 250 m dal punto.
- **Codici Belfiore** (18/12/2026, `common/patrimonio/belfiore.py`, decisione dell'utente: dall'ISTAT, aggiornati dal
  worker): elenco dei comuni italiani dell'ISTAT (`PATRIMONIO_ISTAT_COMUNI_URL`), riscaricato dal worker ogni
  `PATRIMONIO_ISTAT_GIORNI` giorni (7; 0 = spento; dopo un errore si riprova dopo 6 ore) in
  `<archivio>/istat/comuni_belfiore.json` (esito in `istat/stato.json`); finché manca vale la copia inclusa
  `common/patrimonio/dati/comuni_belfiore.json` (7.896 comuni al 18/12/2026). I PC non c'entrano: lo scarica il worker,
  che deve raggiungere `www.istat.it`.

Variabili: `PATRIMONIO_TESSERE_MAPPA`, `PATRIMONIO_ORTOFOTO_TESSERE` (con `{anno}`),
`PATRIMONIO_ORTOFOTO_ANNI`, `PATRIMONIO_ORTOFOTO_ATTRIBUZIONE`, `PATRIMONIO_CATASTO_WMS`, `PATRIMONIO_CATASTO_WFS`,
`PATRIMONIO_EDIFICI3D`, `PATRIMONIO_TESSERE_DAL_BROWSER` (descritte in `common/patrimonio/mappa.py`);
`PATRIMONIO_CONTORNI_NOTTE`, `PATRIMONIO_CONTORNI_PAUSA`, `PATRIMONIO_CONTORNI_MASSIMO` (giro notturno dei contorni,
`common/patrimonio/contorni_notte.py`); `PATRIMONIO_ISTAT_COMUNI_URL`, `PATRIMONIO_ISTAT_GIORNI` (codici Belfiore,
`common/patrimonio/belfiore.py`).
Cambiando i domini delle fonti va cambiata anche la CSP della location `/mappa3d/`.

## Visure

**Dal 19/12/2026: visure da SISTER e dalla Consultazione personale** con accesso assistito SPID/CIE e
servizio `visure-sister`: contratto e stato in `progettazione/aura_visure_sister.md`. Lato API: cartella
`visure` (Amministrazione → Percorsi, predefinita `VISURE`, `common/patrimonio/cartelle_visure.py`, per ambito
`<n>_<Ambito>` e sede `<CODICE>_<Denominazione>` con `aggiornata`, `storica`, `mappe` e `indice.json`; `_prove\<utente>`
per il canale personale), client `common/patrimonio/visure_sister.py`, rotte in `api/src/routers/patrimonio_visure.py`
(`/visure/servizio`, `/visure/accesso[/schermo|/input|/esci]`, `/visure/lavori[/personale|/<id>]`, `/visure/archivio[/file]`),
tabelle `visure_lavori` e `visure_documenti` (migrazione 0113), permessi della scheda «visure» (Mostra = stato,
lavori e archivio; Usa = accesso e lavori). Quanto segue descrive il percorso precedente con visura-api, che resta
per «Allinea dati» e per le rotte `/visure/scarica` e `/visure/aggiorna`.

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

Tolto (29/11/2026): AURA usa direttamente le tabelle di NocoBase. Al suo posto
`deploy/manutenzione/verifica_schema_dati.py` controlla che lo schema reale abbia le colonne
attese dai modelli.

## Scheda Superfici della sede (28/12/2026)

Le 14 superfici del database, in quattro gruppi: dell'edificio (interna, lorda, interna e lorda dei padiglioni), all'aperto e in copertura (scoperta, pavimentata,
verde), al catasto (catastale, terreni), secondo l'uso (utile della diagnosi, struttura antincendio, compartimento più grande, data e presa in locazione).
Definizioni in `common/patrimonio/superfici.py`, disegno in `schema_superfici.dart` con le stesse chiavi: una voce nuova va in tutti e due. Quelle di Affitti,
Energia e Prev. incendi si leggono solo se il gruppo vede quelle schede. I controlli segnalano e non correggono.

## File

- DB: tabelle di NocoBase (`common/dati_ente/`); nel database di AURA `deploy/k8s/sql/0030_aura_patrimonio_extra.sql`
- Python: `common/patrimonio/` (`modelli.py`, `tabelle.py`, `fogli.py`, `mappa.py`, `archivio_catasto.py`,
  `visura_client.py`, `allinea.py`, `import_mef.py`, `lettore_visure/`), `api/src/routers/patrimonio.py`
  (una riga in `api/src/main.py`), `api/requirements.txt` (+ pypdf)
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
