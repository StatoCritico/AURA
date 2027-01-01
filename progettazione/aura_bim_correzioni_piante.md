# BIM: dati corretti in Excel e piante DXF sotto il modello (31/12/2026)

## 1. Correzione dei dati di un IFC da Excel

**Dove si trova.** BIM → Modelli → Correzioni (elenco dei giri), «Correggi in Excel» sull'ultima versione pronta di un modello, in Esplora sui
risultati, in Verifica progetto → Codici sugli esiti di un controllo.

**Il giro** (una riga di `bim_correzioni`, migrazione 0272; `common/bim/correzioni.py`, `api/src/routers/bim_correzioni.py`,
`worker/src/bim_correzioni.py`):

| fase | chi | che cosa |
|---|---|---|
| `lettura` | worker | il servizio `bim` legge dall'IFC i valori veri di elementi e colonne scelti |
| `da_compilare` | utente | scarica l'Excel e lo compila |
| `anteprima` | API | l'Excel ricaricato si confronta cella per cella; niente è ancora scritto |
| `scrittura` | worker | IFC nuovo, rilettura, conversione, confronto, versione |
| `fatta` | | c'è la versione nuova, con la nota scritta da AURA |

I file del giro stanno in `<bim>/_correzioni/<id>/`: elementi, lettura, anteprima. L'IFC di partenza non si tocca mai.

**Perché si legge l'IFC e non l'indice di Esplora.** L'indice unisce le proprietà del tipo e dell'elemento, mette il nome del tipo dove manca
`ObjectType` e non conserva il tipo di dato. Per scrivere bisogna sapere se un valore è dell'elemento o del tipo, se il Pset è in comune e se è
un `IfcLabel` o un `IfcReal`.

**Che cosa si corregge.** Attributi `Name`, `Description`, `ObjectType`, `Tag`, `LongName` (solo dove la classe li ha) e proprietà con un valore solo
(`IfcPropertySingleValue`), anche nuove. Non si correggono: quantità, materiali, classificazioni, proprietà a elenco, a intervallo o composte, Pset
raggruppati in una sola relazione (`IfcPropertySetDefinitionSet` con più Pset). Queste celle sono grigie e una modifica lì si segnala.

**Regole dell'anteprima.** Una cella uguale a com'era esportata non è una modifica (anche con `\r\n`, caratteri che Excel non ammette, `0012`). Una cella
svuotata non cancella niente, se non lo si sceglie alla conferma. GUID sconosciuti, ripetuti nel file o nel modello, tipi sbagliati, errori di Excel e
formule senza risultato si dicono e non si applicano. Una colonna aggiunta a mano «Gruppo.Proprietà» è una proprietà nuova; il suo tipo si ricava dalle
celle e si mostra.

### Come si scrive (`bim/src/server/step.js`, `scrivi.js`, `POST /api/scrivi`)

Si è scelta la **modifica mirata del testo STEP**, non `WriteLine`/`SaveModel` di web-ifc: SaveModel riscrive tutto il file (numeri, ordine, intestazione),
e una differenza nella geometria non si potrebbe escludere. Qui si copiano i byte del file e si cambiano solo gli argomenti chiesti. Di web-ifc si usa
soltanto lo schema (posto degli attributi di ogni classe), attraverso `adattatore.js`.

- Pset usato solo dagli elementi chiesti: si cambia sul posto. Pset in comune: gli elementi chiesti ne ricevono una copia propria, gli altri restano come sono.
- Proprietà usata da due Pset: si copia, non si cambia.
- Valore che viene dal tipo: nasce un Pset dell'elemento con lo stesso nome, che nell'IFC prevale sul tipo. Il tipo non cambia mai.
- Il tipo di dato resta quello che c'era. Accenti e altri alfabeti in `\X2\…\X0\` (oltre il piano base `\X4\…\X0\`); in lettura anche `\X\`, `\S\`, UTF-8 e latin1 in chiaro.
- Entità nuove in fondo alla sezione dei dati, con numeri e GUID nuovi e l'`OwnerHistory` dell'elemento.
- O tutte le modifiche o nessuna.

**Tre controlli prima di creare la versione**: (1) il servizio rilegge i due file: tutto ciò che non si doveva toccare ha gli stessi byte, intestazione compresa, e
le entità sono quelle di prima più le nuove; (2) si rileggono dal file nuovo i valori chiesti; (3) il file si converte e il confronto fra versioni deve trovare
solo le differenze chieste. Se la versione di partenza era stata convertita con un'altra versione della libreria, si riconverte anche lei: altrimenti il
confronto vedrebbe differenze che non sono della correzione.

**Solo l'ultima versione.** Da una versione vecchia si perderebbero le modifiche venute dopo: lo controllano API e worker, fino all'ultimo momento. Le versioni
non convertite (errore) non contano.

**Limiti.** 20.000 elementi e 60 colonne per giro, Excel fino a 20 MB. Memoria e tempo sono quelli del servizio (`BIM_MEMORIA_MB`, `BIM_TEMPO_MAX_S`,
`BIM_MASSIMO_MB`). Misura del 31/12/2026: IFC di 80 MB con 1,2 milioni di entità, 20.000 elementi e 60.000 valori: lettura 2 s, scrittura 5 s, 640 MB; in più la
conversione. Un `.ifczip` è già estratto quando arriva in archivio.

**Prove.** `bim/tests/scrivi.test.js`, `common/tests/test_bim_correzioni.py`, `api/tests/test_bim_correzioni_api.py` (con il servizio Node vero). I file scritti sono
stati aperti anche con IfcOpenShell 0.9, che è un altro lettore: stesse entità più le nuove, nessun errore di schema, accenti giusti.

## 2. Pianta DXF sotto il modello

**Dove si trova.** BIM → Modelli → Piante DXF per caricarla (dal computer a pezzi, tipo `dxf`, o dall'archivio con gli stessi limiti di percorso) e associarla a sede,
padiglione, piano e quota. Nel visualizzatore: Rilievi → «DXF sotto il modello».

**Lettura** (`common/bim/piante.py`, coda `bim_piante`, migrazione 0273, `worker/src/bim_piante.py`): `ezdxf` in un processo a parte con memoria e tempo limitati (3 GB, 15
minuti). Linee, polilinee con archi, archi e cerchi ogni 7,5°, ellissi, spline, solidi 2D, quote, blocchi annidati, scritte. Non si disegnano campiture, immagini, solidi 3D,
riferimenti esterni: si contano e si dice. Limiti: 80 MB, 400.000 oggetti, 3 milioni di punti, 20.000 scritte, 2.000 layer; oltre, un messaggio dice che cosa fare.
Il codice di `planimetria.py` non si è toccato: quello misura locali e muri, questo disegna tutto senza interpretare.

`disegno.bin`: `AURAPDX1`, lunghezza e JSON (origine, riquadro, layer, scritte), punti `float32` riferiti all'origine, lunghezze `uint32`. I punti restano nell'unità del
disegno: unità, quota e posizione si cambiano senza rileggere il file.

**Unità.** Da `$INSUNITS`; se manca si sceglie fra mm, cm e m quella con cui il disegno è grande come un edificio, e si dice. Pagina e pannello mostrano sempre quanto è
largo e alto il disegno in metri.

**Posizione.** Coordinate del file, oppure due punti sul disegno (agganciati alle linee) e gli stessi due sul modello: `q = traslazione + scala · R · k · p`. Una scala diversa da 1
(oltre lo 0,2 %) si segnala sempre, con l'unità che la farebbe tornare se c'è, e si può rifiutare («Tieni le misure del disegno»). I conti salvati li fa il server.

**Nel visualizzatore** (`adattatore/piante_dxf.ts`, `pannelli/piante_dxf.ts`): layer, colori del disegno o uno solo, trasparenza, scritte, «Mostra anche dietro al
modello». Le linee stanno 2 cm sopra la quota, altrimenti sfarfallano con il pavimento. Le sezioni tagliano anche il disegno. «Salva per tutti» con il controllo delle
modifiche contemporanee; le viste salvate ricordano le piante accese.

**Messaggi in più fra app e visualizzatore**: `{tipo: "piante", piante: [id…]}` verso il visualizzatore; `{tipo: "correggi", ricerca: {versioni, filtri, modo, totale}}` verso
l'app, dal pannello Esplora.

**Prove nel browser**: `npm run build && PYTHON=…/venv/bin/python node tests/web/prova_piante.mjs [cartella]` (Chrome e `puppeteer-core`, come le altre).
