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
| `BIM_PARALLELE` | 1 | lavori insieme (conversioni, clash, confronti); oltre: 429 |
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
  (`area`, `volume`, `triangoli`, **calcolati dalla mesh**, non letti dal modello);
- non si leggono i property set predefiniti con attributi propri (es. `IfcDoorLiningProperties`).

### `POST /api/clash`
Multipart: `m0`, `m1`, … (`.frag`, al massimo 20) e `parametri` (JSON del contratto). Senza `gruppi.b` si confronta A con sé
stesso. Filtri: `classi`, `classi_escluse`, `guid`. Le classi si confrontano per nome, senza sottoclassi. Locali, aperture ed
elementi virtuali entrano solo se nominati in `classi`.

- `rigido`: `distanza_mm` è **negativa** ed è la profondità: lo spostamento, stimato mai per eccesso, che serve a separare i
  due solidi. Fino a `tolleranza_mm` (10) non è clash. Un solido tutto dentro l'altro si trova anche se le superfici non si
  toccano.
- `distanza`: coppie più vicine di `distanza_mm`; 0 se si toccano o si compenetrano.
- `duplicati`: stesse forme nello stesso posto, entro `tolleranza_mm` (5).
- `escludi_stesso_elemento` (vero): salta lo stesso GUID in due modelli e un assieme con le sue parti. Nei duplicati non
  vale, perché lì lo stesso GUID in due modelli è proprio ciò che si cerca.
- `riepilogo.incerte`: contatti su superfici curve o complesse esaminati per campioni, senza trovare niente oltre la
  tolleranza. `approssimata: true` sull'esito: due superfici senza volume che si attraversano, profondità non misurabile.
- Oltre `massimo` (5000) ci si ferma e `troncato` è vero. Esiti ripetibili, dal più profondo.

### `POST /api/confronta`
Multipart: `prima` e `dopo`, due `indice.json` (anche gzip). Risposta: `{riepilogo, aggiunti, tolti, modificati}`; ogni
modificato ha `modifiche: [{campo, prima, dopo}]`. Confronto per GUID: se il programma li rigenera a ogni esportazione,
risulta tutto tolto e aggiunto.

## Sicurezza
Ogni lavoro è un processo figlio senza la chiave nell'ambiente. Il corpo va su disco, non in memoria. Degli `.ifczip` si
contano i byte veri, con un limite di dimensione e di compressione. L'immagine gira senza root e con il disco in sola
lettura; serve solo `/tmp`. Il servizio parla HTTP: fuori dalla rete interna va messo dietro un proxy con TLS.
