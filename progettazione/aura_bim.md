# AURA – voce BIM (24/12/2026): piano di lavoro e contratto fra i componenti

Seconda parte (25/12/2026: tavole e spazio carta, matrici, automazioni, approvazioni, lenti, codici, rilievi): [`aura_bim_2.md`](aura_bim_2.md).

Base: v1 7a15c07, ramo `aura/bim`. Migrazioni riservate **0210-0219**. Niente push: consegna in patch.

## Principi
1. **La libreria di That Open (MIT) è un componente esterno, mai modificato né copiato nel repository**: solo pacchetti npm
   con versione esatta in `bim/package.json` + `package-lock.json`. Tutto il codice di AURA la usa SOLO da
   `bim/src/web/adattatore/` (browser) e `bim/src/server/adattatore.js` (Node): se una versione nuova cambia le API si
   corregge lì. Niente chiamate a unpkg/CDN: worker, wasm e caratteri serviti da noi.
2. **Che cosa è davvero nella libreria aperta** (components 3.6.1, components-front 3.6.2, fragments 3.6.2,
   web-ifc 0.0.81): IFC → Fragments, albero e classificazione, ricerca (ItemsFinder), Hider, BCF, IDS, viste e
   piante, sezioni, misure, tavole tecniche con DXF, nuvole di punti e splat. **Clash detection e server MCP NON ci sono**
   (il clash è un'app della That Open Platform commerciale, che non si usa): li scrive AURA, il clash con
   `three-mesh-bvh` (MIT) sulla geometria dei Fragments.
3. Il servizio `bim` è **senza stato e senza database**: riceve un IFC, restituisce il risultato. Può quindi stare sullo
   stesso server di AURA o su un altro. L'archivio resta di AURA (percorso `bim`, predefinito `BIM`).
4. Repository pubblico: nessun nome interno, sede, persona, IP. Interfaccia e documenti in italiano.
5. I dati mostrati sono quelli dei modelli: niente valori inventati; un controllo non eseguito si dice «non eseguito».

## Componenti e proprietà dei file
| Area | File |
|---|---|
| servizio | `bim/src/server/**`, `bim/package*.json`, `bim/Dockerfile`, `bim/tests/**`, `bim/README.md` |
| visualizzatore | `bim/src/web/**`, `bim/vite.config.*` (le dipendenze npm nuove si concordano: le aggiunge chi le usa) |
| dati | `deploy/k8s/sql/0210_bim.sql`, `common/bim/{__init__,modelli,archivio,cliente,bcf,giornale,verifiche}.py`, `api/src/routers/bim.py`, `worker/src/bim.py` (conversioni), riga in main.py e worker.py |
| ontologia e MCP | `deploy/k8s/sql/0211_bim_ontologia.sql`, `common/bim/{ontologia,classi,strumenti}.py`, `common/bim/dati/**`, `api/src/routers/bim_ontologia.py`, `mcp-bim/**` |
| interfaccia | `frontend/src/lib/ui/bim/**`, `voci_menu.dart`, `home_shell.dart`, `common/gruppi.py`, test dei menu |
| ACDat | `deploy/k8s/sql/0213_acdat.sql`, `common/acdat/**`, `api/src/routers/acdat.py`, `worker/src/acdat.py`, `mcp-acdat/**`, `frontend/src/lib/ui/bim/acdat*.dart` (scheda `bim.acdat`, la collega il coordinatore) |
| installazione | `docker-compose.yml`, `deploy/docker/**`, `deploy/datitec/**`, `frontend/nginx*.conf`, `frontend/config-app.sh`, `.github/**`, `common/bim/aggiornamenti.py`, `worker/src/bim_aggiornamenti.py`, `common/destinatari_email.py`, `common/configurazione_voci.py`, stato_servizi, crediti, NOTICE, README, CHANGELOG, `sito/**` |

## Menu: voce `bim` «BIM», dopo Contabilità e prima di Affitti (dal 25/12/2026; prima era dopo Patrimonio)
| Scheda (chiave) | Contenuto |
|---|---|
| `bim.sedi` Sedi | ricerca per ambito/comune/nome/codice, solo con modelli, numero di modelli; la sede scelta vale per tutta la voce |
| `bim.modelli` Modelli | sottoschede Modelli, Cronologia, Approvazioni, Rilievi (dal 25/12/2026). Carica IFC (anche .ifczip) o prende un IFC già in archivio, conversione con stato, associa a sede/padiglione/contratto, disciplina, stato (di fatto, progetto, as built), versioni, scarica IFC e FRAG |
| `bim.visualizzatore` Visualizzatore | più modelli insieme; pulsante **Classi** con l'albero delle classi da accendere e spegnere; albero spaziale, piani, proprietà, sezioni, misure, viste salvate, fantasma, colora per proprietà, piante e tavole DXF; dal 25/12/2026 lenti, spazio carta, rilievi, guide |
| `bim.esplora` Esplora | ricerche per classe, proprietà, piano, materiale; ricerche salvate; quantità; export CSV, XLSX, JSON; evidenzia nel modello |
| `bim.tavole` Tavole (25/12/2026) | sottoschede Serie, Stampe, Cartigli: tavole generate dai modelli, spazio carta, revisioni, stampa massiva in PDF |
| `bim.verifica` Verifica progetto | sottoschede Verifiche, Gruppi e matrici, IDS, Codici, Automazioni (dal 25/12/2026). IDS, clash detection (rigido, con distanza, duplicati), confronto fra versioni, qualità dei dati e ontologia; gli esiti diventano segnalazioni BCF |
| `bim.cantiere` Cantiere e BCF | segnalazioni BCF 2.1/3.0 con viste, commenti, import/export .bcfzip; giornale dei lavori con allegati e PDF/DOCX |
| `bim.configurazione` Configurazione | sottoschede Installazione, Aggiornamenti, Server MCP, Cartelle, Classi openBIM, Ontologia |

## Database (0210; ente_id CHAR(36) → enti; id CHAR(36); rieseguibile; collazioni come 0132/0135)
- `bim_modelli`: ente_id, sede_id, padiglione_id, contratto_id (interi senza FK, tabelle dei dati), titolo, disciplina
  (`architettonico|strutturale|meccanico|elettrico|antincendio|idrico|coordinato|altro`), fase
  (`stato_di_fatto|progetto|as_built`), note, eliminato_il, creato_da, creato_il, aggiornato_il.
- `bim_versioni`: modello_id, numero (1..n, unico), nome_file, sha256, dimensione, stato (`in_coda|in_corso|pronto|errore`),
  errore, schema_ifc, statistiche JSON, componenti JSON (versioni usate), cartella (relativa), creato_da/il, convertito_il.
- `bim_viste`: sede_id, titolo, dati JSON (stato del visualizzatore), condivisa, creato_da.
- `bim_ricerche`: titolo, dati JSON (filtri), condivisa, creato_da.
- `bim_segnalazioni` (topic BCF): guid unico per ente, sede_id, contratto_id, numero, titolo, descrizione, tipo, stato, priorita,
  assegnato_a, scadenza, etichette JSON, versioni JSON (id), viste JSON (viewpoint BCF), origine (`utente|clash|ids|bcf`).
- `bim_commenti`: segnalazione_id, guid, testo, vista_guid, autore, data.
- `bim_verifiche`: tipo (`clash|ids|confronto|dati`), titolo, sede_id, versioni JSON, parametri JSON, stato, riepilogo JSON,
  esiti JSON (LONGTEXT compresso se grande), creato_da/il, finita_il. `bim_esiti_stato`: verifica_id, chiave, stato
  (`nuovo|accettato|risolto|ignorato`), nota, segnalazione_id.
- `bim_giornale`: contratto_id, sede_id, data, progressivo, meteo, temperatura_min/max, operai JSON (impresa, qualifica, n.),
  mezzi JSON, lavorazioni JSON (testo, riferimenti a elementi GUID), forniture, disposizioni, osservazioni, stato
  (`bozza|chiuso`), chiuso_da/il; le pagine chiuse non si cambiano (si aggiunge una rettifica: rettifica_di).
- `bim_giornale_allegati`: giornale_id, nome, tipo, dimensione, percorso.
- `bim_impostazioni`: ente_id, dati JSON (conversioni in parallelo, dimensione massima MB, avviso_aggiornamenti…).
- 0211: `bim_classi` (sistema `ifc|bsdd|altro`, versione, codice, nome, nome_it, padre, uri, dati JSON),
  `bim_ontologia_classi` (codice, nome, descrizione, padre_id, classe_ifc, tipo_predefinito, codice_categoria, colore),
  `bim_ontologia_proprieta` (classe_id, pset, nome, tipo, unita, obbligatoria, valori JSON, uri),
  `bim_ontologia_relazioni` (da_id, tipo, a_id), riga `bim` in `server_mcp` (disattivata).
- `bim_versioni_libreria` (0212, installazione): pacchetto, installata, disponibile, pubblicata_il, note, controllata_il, avvisata.

Archivio: `<percorso bim>/<sede o _senza_sede>/<modello_id>/v<NN>/{originale.ifc, modello.frag, indice.json.gz}`.

## Servizio `bim` (Node 22, porta 8080, `X-API-Key` = `BIM_API_KEY` su tutto `/api`)
- `GET /healthz`; `GET /versione` → `{servizio, componenti:{pacchetto:versione}, node}` (senza chiave).
- `GET /bim3d/**` statico del visualizzatore (compresi wasm e worker).
- `POST /api/converti` corpo IFC grezzo (o .ifczip) → `application/zip` con `modello.frag`, `indice.json`, `esito.json`.
  Un processo figlio per conversione con limite di memoria (`BIM_MEMORIA_MB`) e di tempo (`BIM_TEMPO_MAX_S`); al massimo
  `BIM_PARALLELE` insieme, altrimenti 429. Errori: JSON `{errore, dettagli}` 4xx/5xx.
- `indice.json`: `{schema:"IFC4", progetto:{…}, unita:{…}, piani:[{id,guid,nome,quota}], elementi:[{id, guid, classe, tipo,
  nome, codice, piano, materiali:[…], pset:{NomePset:{prop:valore}}, quantita:{…}, box:[minx,miny,minz,maxx,maxy,maxz]}],
  spaziale:{…albero…}}`; `id` = localId dei Fragments; coordinate in metri, Z in alto come nell'IFC.
- `POST /api/clash` multipart: file `m0`,`m1`… (.frag) + campo `parametri` JSON `{gruppi:{a:{modelli:[0],filtro:{classi:[…]}},
  b:{…}}, tipo:"rigido|distanza|duplicati", tolleranza_mm, distanza_mm, massimo, escludi_stesso_elemento:true}` →
  `{riepilogo:{coppie_provate, trovati, troncato, secondi}, esiti:[{chiave, a:{modello,id,guid,classe,nome}, b:{…}, tipo,
  distanza_mm, punto:[x,y,z], box}]}`; `chiave` = impronta stabile dei due GUID ordinati.
- `POST /api/confronta` due indici → aggiunti, tolti, modificati (per GUID, con le proprietà cambiate).

## API di AURA `/api/v1/bim` (permessi `richiede_voce("bim", …, scheda=…)`)
- `GET /sedi?q=&ambito=&con_modelli=1` → `[{id, codice, nome, comune, ambito, modelli}]`
- `GET /modelli?sede_id=&contratto_id=` · `POST /modelli` · `PATCH|DELETE /modelli/<id>` (eliminazione logica)
- `POST /modelli/<id>/versioni` caricamento **a pezzi** (nginx ammette 25 MB): `POST /caricamenti {nome, dimensione, sha256?}`
  → `{id, pezzo:8388608}`; `PUT /caricamenti/<id>/<n>` corpo binario; poi `POST /modelli/<id>/versioni {caricamento_id}`
  oppure `{percorso}` (IFC già nell'archivio, relativo alla radice, mai fuori).
- `GET /versioni/<id>` · `GET /versioni/<id>/frag|ifc|indice` (ETag, cache privata) · `POST /versioni/<id>/riconverti`
- `GET /archivio?cartella=` elenco di sottocartelle e file .ifc/.ifczip
- `GET /contesto?versioni=a,b&centro=x,y` → `{sede:{id,nome,lat,lon}|null, posizione:{origine:"salvata|crs|coordinate|sito|sede", x, y, lat, lon, rotazione, quota?},
  salvabile, avviso}`; `PUT /posizione {versioni, x, y, lat, lon, rotazione, quota}`, `DELETE /posizione?versioni=` (scheda modelli, «Usa»)
- `GET|POST|DELETE /viste`, `/ricerche`
- `GET|POST /segnalazioni`, `GET|PATCH|DELETE /segnalazioni/<id>`, `POST /segnalazioni/<id>/commenti`,
  `POST /segnalazioni/importa` (.bcfzip), `GET /segnalazioni/esporta?sede_id=&versione=2.1|3.0`
- `GET|POST /verifiche`, `GET|DELETE /verifiche/<id>`, `PUT /verifiche/<id>/esiti/<chiave>`, `POST /verifiche/<id>/segnalazioni {chiavi:[…]}`
  (clash e confronto li esegue il worker con il servizio; gli IDS li esegue il visualizzatore e salva `{tipo:"ids", riepilogo, esiti}`)
- `POST /esplora` `{versioni:[…], filtri:[{campo:"classe|nome|piano|materiale|pset.<P>.<prop>|quantita.<q>", op:"=|!=|contiene|>|<|esiste|manca", valore}],
  modo:"tutti|uno", raggruppa:"classe", pagina, per_pagina}` → `{totale, righe, gruppi, colonne}`; `POST /esplora/esporta?formato=csv|xlsx|json`
- `GET|POST /giornale`, `GET|PATCH /giornale/<id>`, `POST /giornale/<id>/chiudi|rettifica`, allegati, `GET /giornale/esporta?formato=pdf|docx&contratto_id=&dal=&al=`
- `GET|PUT /configurazione` (impostazioni, servizio raggiungibile, versioni, percorsi) · `GET /configurazione/aggiornamenti` · `POST /configurazione/aggiornamenti/controlla`
- `/api/v1/bim/ontologia/**`: `GET /classi?sistema=&q=&padre=`, `POST /classi/importa` (bSDD per URI, o file JSON/CSV), `GET|POST|PATCH|DELETE /classi-ente`,
  `/proprieta`, `/relazioni`, `GET /esporta?formato=ttl|json|ids`, `POST /importa`, `POST /controlla {versione_id}` (elementi non coperti, proprietà mancanti)

## Visualizzatore ↔ app (iframe `/bim3d/index.html`, stessa origine, postMessage; il cookie di sessione vale per `/api`)
Verso l'iframe: `{tipo:"apri", versioni:[{id, titolo, disciplina}], modo:"visualizzatore|esplora|verifica|tavole", permesso:"usa|mostra", tema:"chiaro|scuro"}`,
`{tipo:"evidenzia", elementi:[{versione, guid}], zoom:true}`, `{tipo:"vista", dati, fuoco?:true}` (fuoco: il resto del modello in trasparenza), `{tipo:"stato?"}`, `{tipo:"viewpoint?"}`.
Dall'iframe: `{tipo:"pronto"}`, `{tipo:"caricato", versioni}`, `{tipo:"selezione", elementi:[{versione, id, guid, classe, nome}]}`,
`{tipo:"stato", dati}`, `{tipo:"viewpoint", bcf, immagine}`, `{tipo:"ids", riepilogo, esiti}`, `{tipo:"verifica", id}` (interferenze avviate dal pannello), `{tipo:"errore", messaggio}`.
`apri` porta anche `sede_id` e `sede_nome`. **Finestra a parte** (25/12/2026): il visualizzatore apre sé stesso con `?finestra=1`; la finestra manda `pronto` a chi
l'ha aperta, riceve una volta `apri` e `vista` e poi va avanti da sola (l'ultima apertura resta in `sessionStorage` per il ricaricamento).

## Contesto 3D (26/12/2026)
- Pannello **Contesto**: edifici fino a 600 m con i tetti, ortofoto AGEA o mappa OpenStreetMap a terra, finestre ipotetiche. Il modello non si muove: sono i dintorni
  a essere portati nel suo spazio (`adattatore/dintorni.ts`), così misure, sezioni, viste e BCF non cambiano. Il terreno è piatto, come nella mappa.
- **Stessi dati della mappa**: il visualizzatore carica da `/mappa3d/` `edifici_calcoli.js`, `vista3d.js` (solo i calcoli), `aura_tetti.js` e `aura_corpi.js`
  (lettura di celle, LiDAR e tetti scelti, prima dentro `aura_modello.js`). Le geometrie sono in `adattatore/edifici3d.ts`: `vista3d.js` disegna solo dentro MapLibre
  e i file di EuGEnio non si modificano. Config, tetti e tessere della mappa si leggono anche con il solo permesso BIM; l'elenco delle sedi no.
- **Posizione**, nell'ordine: salvata (`bim_posizioni`, migrazione 0223); IfcMapConversion con EPSG UTM 32 o 33; coordinate UTM usate direttamente nel modello; IfcSite con il
  nord vero; centro del modello sul punto della sede. Quelle lette dal file valgono solo entro 2 km dalla sede. Gauss-Boaga non si converte: lo dice.
- **Quota a terra**: salvata; piano con «terra» nel nome; lo zero del modello; il punto più basso.
- Gli edifici della mappa coperti dal modello (impronta a celle di 2 m) si nascondono; un interruttore li mostra.

## Aggiornamenti della libreria
Il worker legge ogni notte le versioni dal registro npm; **il lunedì dalle 7** una e-mail agli amministratori SOLO se c'è una
versione nuova rispetto a quella installata (tipo «Aggiornamenti della libreria BIM», ripiego gruppo Admin). L'aggiornamento
NON è automatico: `bim/aggiorna.sh` cambia le versioni, rifà il lock, esegue le prove e costruisce l'immagine; se una prova
fallisce resta la versione di prima.

## Dove si installa
Codice unico, scelta con `BIM_URL`. Vedi il file di istruzioni in `deploy/datitec/aggiornamenti/`.
