# Novità di AURA

AURA – Azienda USL Risorse e Automazione: fork di [atti-pa](https://github.com/francesco74/atti-pa) per gli uffici
tecnici delle aziende sanitarie e degli enti pubblici (AGPL-3.0). Ramo principale `v1`. Le novità di atti-pa a monte non sono elencate qui.

## 31/12/2026 – BIM: gestione informativa, consegna as built, correzioni in Excel, piante DXF, simulazione 4D e 5D

- **BIM → Gestione informativa** (scheda nuova): se il BIM è obbligatorio e perché, adempimenti, capitolato informativo con livelli e IDS, offerte affiancate senza punteggi, piano dell'affidatario e
  consegne dei modelli. Documento: `progettazione/aura_bim_informativa.md`.
- **BIM → Consegna as built** (scheda nuova): controllo dei modelli di fine lavori, locali e asset, documenti degli impianti, Excel per il gestionale tecnico, struttura COBie, pacchetto con indice.
- **Modelli → Correzioni**: nomi, codici e proprietà si correggono in Excel; AURA mostra che cosa cambia e crea una versione nuova. Quella di partenza non si tocca.
- **Modelli → Piante DXF**: una pianta si vede sotto il modello, alla quota del suo piano, con layer, trasparenza e posizione con due punti.
- **Verifica progetto → Qualità**: per ogni modello i problemi trovati da ogni controllo, l'andamento fra le versioni e ciò che non è mai stato controllato.
- **Visualizzatore → Simulazione**: le attività del cronoprogramma legate agli elementi e un cursore delle date, con importo previsto e SAL; immagine e tabelle da scaricare.
- **Giornale dei lavori**: da una riga o da una foto nasce una segnalazione già compilata; la pagina mostra a che punto è.
- **Mappe delle sedi**: segno e filtro delle sedi con modelli BIM, «Apri nel BIM».
- Migrazioni 0268, 0270-0273, 0280, solo tabelle nuove. Si aggiornano **insieme** api, worker, frontend e servizio `bim`.

## 31/12/2026 – Computi da PDF, da IFC e da pianta, disciplinare tecnico, congruità dell'offerta, computi in Chat AI

- **Computo da PDF**: legge un computo o un elenco prezzi, anche scansionato, rifà tutti i conti e segna ciò che non torna accanto alla pagina. Documento: `progettazione/aura_computi_documenti.md`.
- **Disciplinare tecnico**: archivio dei testi dell'ufficio con versioni e approvazione; dal computo AURA sceglie i paragrafi, elenca le voci senza testo e prepara il Word.
- **Congruità dell'offerta**: progetto e offerta a confronto, conto economico, manodopera, foglio Excel per l'operatore, richiesta di spiegazioni in bozza. AURA non giudica: valuta il RUP.
- **Dal modello IFC**: quantità con le regole dell'ente, anteprima degli elementi senza quantità o non presi, aggiornamento con una versione nuova; dalla misura all'elemento nel modello.
  Le righe corrette a mano non si sovrascrivono mai. Documento: `progettazione/aura_computi_ifc_chat.md`.
- **Pianta DXF conservata** (a scelta): con una pianta nuova si vede che cosa cambia nei locali e nelle voci e si aggiorna dopo la conferma.
- **Chat AI**: domande sui computi (totali, voci più pesanti, confronti, SAL) e modifiche preparate su una copia, da confermare una alla volta. Un numero che non viene dai dati si toglie dalla risposta.
- **Servizio `bim`**: una quantità IFC con un'unità propria si converte con quella; se l'unità non si riconosce la quantità non si usa e AURA lo dice. I modelli già caricati vanno riconvertiti per averlo.
- Migrazioni 0276-0279, solo tabelle nuove. Si aggiornano api, worker, frontend e servizio `bim`.

## 31/12/2026 – Esecuzione dei lavori, fascicolo dell'opera e scadenze nel calendario

- **Procedimento → Esecuzione** (scheda nuova), cinque sottoschede con un solo permesso. Documento: `progettazione/aura_esecuzione.md`.
  - **Verbali e ordini**: consegne, sospensioni, riprese, proroghe, ordini di servizio, ultimazione. Si registra il verbale firmato del direttore dei lavori o si compila in AURA; la scadenza
    aggiornata si calcola da sola e le date si riportano in «CRE e collaudo».
  - **Cronoprogramma**: versioni, attività con legami e percorso critico, diagramma di Gantt, attività dal computo, confronto con i SAL in euro e giorni, pagamenti per anno e per mese, MS Project ed Excel.
  - **Varianti**: registro delle modifiche con i limiti del codice, adempimenti verso ANAC, importi dal raffronto dei computi. Le modifiche approvate entrano nelle relazioni guidate.
  - **Materiali e CAM**: accettazione dei materiali con documenti e scadenze; criteri ambientali minimi con l'edizione del contratto, prove e percentuale.
  - **Sicurezza di cantiere**: dice se servono notifica preliminare, coordinatori e PSC, compila la notifica, controlla POS, idoneità, DURC e patente a crediti. Nessun dato dei singoli lavoratori.
- **Procedimento → Fascicolo dell'opera**: documenti attesi fase per fase, che cosa manca, pacchetto zip con indice e impronta.
- **AURA-Home → Scadenze nel calendario**: file .ics di contratti, lavori, affitti, antincendio, manutenzione, fatture, garanzie, subappalti e finanziamenti, con promemoria e collegamento ad AURA.
- **Scadenzario**: fine dei lavori calcolata dai verbali, sospensioni lunghe, documenti del cantiere in scadenza.
- Migrazioni 0260, 0262, 0264, 0265, 0266, 0267: solo tabelle nuove.

## 31/12/2026 – Computi: controllo dei prezzi, TOL, altro prezzario, categorie SOA

- **Contabilità → Computi e SAL**: pulsante **Controlli e gara** nei file XPWE e nei computi in preparazione. Documento: `progettazione/aura_computi_controlli.md`.
- **Controlla i prezzi**: ogni articolo contro un prezzario, con il ribasso già applicato riconosciuto e la relazione in PDF, Excel e LibreOffice.
- **Passa a un altro prezzario**: anteprima voce per voce e computo nuovo; l'originale non cambia.
- **TOL per la revisione dei prezzi**: proposte da confermare, pesi che sommano 100, scomposizione da allegare, revisione dei prezzi già compilata anche con i pesi del SAL.
- **Categorie SOA e manodopera**: prevalente, scorporabili, classifiche, manodopera e sicurezza per categoria; importi e categorie in «Nuovi affidamenti».
- Un nuovo prezzo di un computo conserva incidenze e capitolo. La X di un computo modificato chiede conferma, prima perdeva le modifiche.
- I messaggi dati da una finestra aperta stanno sopra la finestra: prima erano sotto il velo scuro.
- Migrazione 0274, da eseguire **prima** di riavviare l'API: senza la tabella non vanno «Duplica» e «Archivia fra i file».

## 31/12/2026 – Finanziamenti, garanzie, subappalti, incentivi, scadenzario, accesso agli atti e relazioni guidate

Prime versioni, con le ipotesi numerate nei documenti di `progettazione/`: vanno riviste con chi segue ogni materia.

- **Voce nuova «Programmazione»**: **Cruscotto** (importi e semafori tempi, costi, documenti per ogni contratto, con il motivo) e **Finanziamenti** (fonti, quote sui
  contratti, scadenze, rendicontazione). `common/cruscotto`, `common/finanziamenti`.
- **AURA-Home → Scadenzario**: le scadenze di tutti i moduli in un elenco o in un calendario, con responsabile e rinvio motivato; ognuno vede quelle delle sue schede.
  E-mail unica del lunedì e solleciti: spenti finché l'amministratore non li accende. `common/scadenzario`.
- **Contratti → Garanzie e polizze**: registro, dovuto e svincolo con formula e norma, controlli, esame delle polizze con il modello interno. `common/garanzie`.
- **Contratti → Subappalti**: istanze con i termini, documenti, somme, controlli, lettere (pacchetto `aura_subappalti`). `common/subappalti`.
- **Contabilità → Incentivi tecnici**: regolamento configurabile, fondi, gruppo di lavoro, attestazioni a mano, prospetto. Le persone restano fuori dalla Chat AI. `common/incentivi`.
- **Atti → Tabelle** (stesse domande a molti documenti), **Linee guida** (regole approvate da una persona, revisioni di Word), **Relazioni** (relazione del RUP, variante,
  parere, DOCFAP, DIP, dossier dell'immobile) e **Accesso agli atti** (termini, controinteressati, copie oscurate senza testo).
- **Controllo prima della firma** nella redazione dell'atto. `common/controllo_firma`.
- Importazione da Excel: nelle tabelle nuove il contratto si riconosce da codice o CIG (`common/gestione.py`).
- Migrazioni 0240-0249, solo tabelle nuove. MikeOSS è passato alla licenza MIT: corretti README e NOTICE.

## 31/12/2026 – Impianti delle pratiche INAIL e avviso della fine lavori

- **Pratiche INAIL**: una pratica ha uno o più impianti della stessa tipologia, un impianto può stare in più pratiche (la vecchia scaduta e quella rinnovata). Si scelgono nella
  scheda della pratica o in quella dell'impianto (PED, sollevamento, terra, fulmini, ATEX, impianti termici di CRITER). Tabella `mt_inail_impianti`, migrazione 0235, che
  sostituisce la colonna «Pratica INAIL» del 30/12 e ne sposta i dati (`common/manutenzione/inail_impianti.py`). Stato nuovo «scaduta»; procedura «Rinnova una pratica INAIL».
- **Fine lavori passata**: i 30 giorni si contano dalla data, non dal terzo avviso; dopo un'assenza un avviso solo con tutti i cantieri scaduti e i giorni saltati; si avvisa
  sempre il RUP dei lavori, gli altri contratti non contano più.

## 30/12/2026 – Procedure guidate, linguaggio macro e sedi in costruzione

- **Pulsante «Procedure»** in tutte le voci, fra «Guida» e «Chat AI»: le procedure della scheda aperta, la ricerca fra tutte, l'esecuzione passo per passo
  con domande, scelte, file, conferme e passi a mano. Chiuso il browser si riprende da dove era (`frontend/src/lib/ui/procedure/`).
- **1.024 procedure già pronte** in 425 pagine (voci, schede e sottoschede), da 3 a 10 per pagina: inserimenti, importazioni guidate, controlli di ciò che manca o scade,
  documenti, prima configurazione (`common/macro/procedure/*.aura`, pagine in `common/macro/pagine/*.yaml`).
- **Linguaggio macro** in italiano, un'istruzione per riga (`common/macro/guida.md`). Le operazioni sono 1.136 rotte dell'API, con la sessione e i permessi di chi
  avvia. Eliminazioni, invii, pubblicazioni e sostituzioni in blocco si confermano sempre; firme, approvazioni, password, chiavi e permessi si fanno solo a mano.
- **Strumenti → Macro**: macro proprie, condivise dall'amministratore (anche solo con alcuni gruppi), editor con controllo, catalogo delle operazioni, guida e «Prova»;
  esecuzioni conservate 90 giorni, file 7.
- **Permessi per voce**: in fondo a ogni voce principale di Gruppi e Singoli utenti la riga «Macro» (`<voce>.macro`): Usa tutte le procedure, Mostra solo quelle che
  leggono, Inattivo nessuna e niente pulsante. Le bozze scritte dal modello interno chiedono anche `atti.macro` (Registro IA: «Bozze delle macro»).
- **Chat AI**: prima della prima domanda fino a 10 procedure della pagina con «Avvia», sotto una risposta al più 3; non le esegue.
- **Sedi e padiglioni in costruzione**: campi «In costruzione» e «Fine lavori prevista», filtro «Lavori», segno sulla mappa e negli elenchi. Si usano in tutte le pagine ma
  restano fuori dalle rendicontazioni, che dicono che cosa hanno escluso (`common/patrimonio/in_costruzione.py`, uscite in `progettazione/aura_sedi_costruzione.md`; un test
  fallisce se una rendicontazione nuova non decide). Per un padiglione restano fuori lui e ciò che gli è collegato, la sede no.
- **Fine lavori passata**: avviso al RUP del cantiere quando apre AURA, 1, 2 e 3 giorni dopo la data e poi ogni 30, con «Aggiorna la data» e «Chiudi il cantiere»; senza un
  RUP va ad Amministrativi e Admin (`common/patrimonio/cantieri.py`).
- **Ambiti da 1 a 99**: codice della sede = numero dell'ambito + 3 caratteri (`1ABC`, `12ABC`); i codici di oggi non cambiano (`common/patrimonio/codici_sede.py`).
- **INAIL per impianto**: colonna facoltativa «Pratica INAIL» in PED, Apparecchi di sollevamento e Impianti di terra; il controllo guarda ogni impianto e raggruppa per sede.
- **Importazione di strutture e operatori**: anteprima delle differenze, poi conferma, anche nell'app (`conferma=1`: API e app si aggiornano insieme). Senza la colonna «padre»
  la gerarchia delle strutture resta.
- **BIM**: un proprio commento a una segnalazione si invia per e-mail, con destinatari, anteprima e traccia nello storico.
- **Piani di emergenza**: «Prossima revisione» facoltativa; la validità si controlla quando si rivede il documento di strategia.
- **Corretto**: con il tasto destro su una tabella si apriva anche il menu del browser (su Windows); Manutenzione, «Sottoscritta il» su una richiesta già inviata dava errore
  interno; nuovi affidamenti, un CPV inesistente o di raggruppamento è rifiutato già all'invio del RUP; Energia, potenza impegnata confrontata solo fino a 16,5 kW, convenzioni di
  fornitura scadute dal giorno dopo la fine, curve «da registrare» se manca solo l'indice; Affitti → Rendimento, comodati fuori dal confronto con il mercato.
- Pacchetti: tipo di ente «Azienda sanitaria». Carattere **Roboto Mono** (Apache 2.0) per l'editor. Documenti: `progettazione/aura_macro.md`, `aura_sedi_costruzione.md`,
  `aura_chat_ai.md`.
- Migrazioni **0230-0234**, da eseguire prima delle versioni nuove; nessuna variabile nuova; rebuild api, worker e frontend. Istruzioni:
  `deploy/datitec/aggiornamenti/2026-12-31_macro_sedi_in_costruzione_inail.md`.

## 30/12/2026 – Tabelle con i comandi di Excel, un collegamento per ogni pagina, superfici delle sedi

- **Comandi di Excel** nella barra sopra le tabelle, nel tasto destro e sulla tastiera: taglia, copia (anche con le intestazioni), incolla, riempi in basso e
  a destra, quadratino di trascinamento con le serie, cancella, seleziona, annulla e ripristina a passi (`ui/comune/excel.dart`). Le tabelle di sola lettura
  hanno selezione, copia, ordinamento e filtro (`TabellaLettura`).
- **Filtro automatico** dalla freccia nelle intestazioni: valori con le caselle, ricerca, condizioni per testo, numeri e date; più colonne insieme
  (`ui/comune/filtro_excel.dart`). Il clic sull'intestazione ordina come prima, ora anche numeri e date per valore.
- **Il doppio clic non apre più la scheda**: entra nel testo della cella. La scheda si apre con «Vai a scheda», in alto e nel tasto destro («Vai al
  fascicolo» in Manutenzione). Un clic seleziona, battendo si scrive.
- **Un indirizzo per ogni voce, scheda e sotto-scheda**, `/vai/patrimonio/sedi/terreni`, e per la scheda di una riga con `?id=`: vale anche prima dell'accesso
  e con Keycloak; catena in alto a destra per copiarlo (`stato/percorso.dart`, `common/collegamenti.py`; elenco in `progettazione/aura_collegamenti.md`).
  Le e-mail di AURA, comprese quelle del BIM (`?oggetto=`), portano alla pagina giusta; gli indirizzi di quelle vecchie valgono ancora.
- **Elenco delle sedi** di Manutenzione, Prev. incendi ed Energia: all'apertura ospedali e distretto, dalla superficie interna più grande; colonna nuova.
- **Patrimonio → Sedi → scheda Superfici**: tutte le superfici del database con definizione, provenienza, valore, uno schema dell'edificio in sezione e i conti che
  non tornano (`GET /patrimonio/sedi/<id>/superfici`, `common/patrimonio/superfici.py`).
- Nessuna migrazione, nessuna variabile nuova; rebuild frontend, api, worker. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-28_excel_collegamenti_superfici.md`.

## 30/12/2026 – BIM, seconda parte: tavole in PDF, matrici, approvazioni, rilievi

- **Tavole** (scheda nuova `bim.tavole`, dopo Esplora, con il permesso di Patrimonio → Sedi): serie per sede con lo stesso cartiglio; «Genera dai modelli» crea piante,
  prospetti e sezioni; revisioni con il PDF in archivio (SHA-256), immutabili, e confronto a colori; cartigli dell'ente.
- **Spazio carta** nel visualizzatore: foglio da A4 ad A0 in millimetri, finestre in scala (pianta, prospetto, sezione tracciata sulla pianta, assonometria, dettaglio), quote
  agganciate, annotazioni, penne, lenti; salvataggio da solo e conflitto di modifica dichiarato (409). Niente retini, niente DXF del foglio.
- **Stampa massiva in PDF**: fino a 1000 tavole di serie e sedi diverse; PDF unico, uno per serie o ZIP; tutto in un formato con la scala vera; filigrana ed elenco elaborati; ripresa
  delle sole mancanti. I disegni li calcola il browser, che resta aperto; l'API unisce con pypdf. I file stampati restano 7 giorni.
- **Interferenze**: esiti raggruppati per elemento, vicinanza o piano; gruppi di elementi e **matrici**; «Solo ciò che è cambiato»; «Ricontrolla» anche dalla segnalazione.
- **IDS**: archivio dell'ente ed esecuzione sul server (`POST /api/ids`). Alcune specifiche che la libreria nel browser dava per superate ora sono «non eseguite».
- **Automazioni**: a ogni versione nuova pronta confronto, matrici, IDS, ontologia e codici, con registro e avvisi.
- **Codici di locali e asset**: formati dell'ente come configurazione, controllo, confronto con l'elenco del gestionale, passaggio da e verso Manutenzione.
- **Versioni**: note, cronologia, storia di un elemento, **approvazioni** con registro immutabile. È un registro interno, non una firma digitale.
- **Segnalazioni**: assegnate agli utenti con avvisi per e-mail, stato «Da verificare», bacheca, documenti (dall'archivio solo quelli della sede o del contratto), storico. I collegamenti delle e-mail aprono la voce giusta.
- **Lenti** (regole di colore salvate e condivise, sei già pronte) e **guide** passo per passo nel visualizzatore.
- **Rilievi**: nuvole di punti LAS, LAZ, PLY ed E57 sopra il modello, con misure e allineamento; le prepara il worker. Provate solo nuvole generate, fino a 25 milioni di punti.
- **Chat AI** sui modelli BIM: strumenti `bim_` in sola lettura, con i permessi delle schede; modello, versione e data sotto la risposta.
- Migrazioni **0214-0219** e **0222**, da eseguire prima delle versioni nuove (la 0216 e la 0218 creano due trigger ciascuna). API, worker, frontend e servizio `bim` si aggiornano insieme. Il worker va
  ricostruito: `numpy`, `lazrs`, `pye57` (circa 120 MB). Nessuna variabile nuova.
- Le approvazioni valgono anche per le serie di tavole: cambiare un disegno riporta la serie in lavorazione. Cartiglio dell'ente e ordine delle tavole non la toccano.
- Barra del **Visualizzatore** in otto gruppi con linguette; «Tavole» lì si chiama «Piante e DXF». Carattere `SimboliAura.ttf` per i simboli che prima si vedevano come rettangoli.
- Progetto: `progettazione/aura_bim_2.md`.

## 26/12/2026 – Contabilità: computo dal prezzario e dalla pianta DXF

- **Computi e SAL → Computi in preparazione**: un computo nuovo prende le voci da **un solo prezzario**, con righe di misura (anche formule e detrazioni), categorie,
  nuovi prezzi segnati a parte e controlli. Codice, testo e prezzo li rilegge sempre l'API dal prezzario. Si esporta in XPWE, Excel e PDF; finito, **si archivia fra i
  file** del contratto, dove si confronta con le altre versioni.
- **Da un elenco Excel**: ogni riga (xlsx, xls, ods, csv) arriva con le voci candidate del prezzario. Si aggiunge solo ciò che si spunta.
- **Descrivi un intervento**: il modello linguistico propone le lavorazioni, mai codici, prezzi o quantità; le voci le cerca AURA nel prezzario.
- **Da una pianta DXF**: locali, porte, finestre, muri da demolire e da costruire, con ruoli dei layer e correzioni; quantità con regole fisse, dalle avvertenze
  dell'Elenco prezzi 2026 dell'Emilia-Romagna. Il file non si conserva. I DWG vanno salvati in DXF.
- Migrazione **0221**, dipendenza nuova `ezdxf` (MIT). Progetto: `progettazione/aura_contabilita.md`. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-26_computo.md`.

## 25/12/2026 – NocoBase tolto da AURA; BIM: filtri, interferenze dal modello e finestra a pieno schermo, contesto 3D; sottomenu su due righe

- **NocoBase non c'è più in AURA**: tolti la voce in Stato dei servizi, il collegamento a un secondo database (`NOCOBASE_DATABASE_URL`), gli script della
  vecchia fusione e i riferimenti nel codice e nel sito. `common/nocobase` è ora `common/dati_ente`; `NOCOBASE_ENTE` è `ENTE_DATI`. Restano solo nella storia:
  migrazioni già eseguite, novità e istruzioni passate, note di progetto.
- **BIM → Sedi**: filtri per comune e Ospedali / Distretto / Territorio; l'icona dei modelli solo se ci sono, altrimenti «Modelli non presenti».
- **Modelli BIM**: disciplina «Impianti (tutti)» per i file con tutti gli impianti (MEP).
- **Interferenze**: «Cerca le interferenze» nel riquadro delle verifiche e nel pannello Verifica del modello; gli esiti si aprono da soli quando la ricerca
  finisce. Nei menu sopra il modello risponde tutta la riga, non solo il testo.
- **Visualizzatore a pieno schermo** in una finestra a parte con il nome della sede (strumenti, modello, tabelle laterali), che va avanti da sola.
- **Contesto** nel visualizzatore: edifici con i tetti e ortofoto o mappa attorno alla sede geolocalizzata, con i dati della vista «Modello» di Patrimonio
  (`mappa3d/aura_corpi.js`, ora comune ai due). Posizione del modello dalla georeferenziazione dell'IFC (`common/bim/georef.py`: IfcMapConversion, coordinate UTM,
  IfcSite) o dal punto della sede; si corregge a mano e si salva per tutti (`GET /bim/contesto`, `PUT|DELETE /bim/posizione`). Entra nelle viste salvate.
- **Sottomenu** (`BarraSchede` annidata, `BarraSecondaria`): se le voci non stanno in una riga vanno a capo, al massimo su tre; sul telefono resta l'elenco.
- **Procedimento**: la scelta del contratto propone solo i lavori (`lavori` in `GET /procedimento/contratti`, `?lavori=1` in `GET /contabilita/contratti`); gli
  altri contratti si aprono dai Collegamenti. Contabilità resta con tutti.
- **Utente di un ruolo e nomi di persone**: casella a discesa che si apre subito, in ordine di cognome, con la ricerca dal cognome (`scegli_persone` in
  `common/patrimonio/suggerimenti.py`, `elenco` nella descrizione delle colonne). Nel Gruppo di lavoro si salvano solo utenti esistenti.
- Migrazione 0223; va ricostruito anche il servizio `bim`. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-25_senza_nocobase_bim_sedi.md`.

## 25/12/2026 – Prime correzioni dai controlli nel browser

- **Trasparenza → Obblighi**: il sito dell'ente che dal server risponde con un indirizzo interno («Host non consentito») si ammette con
  `TRASPARENZA_HOST_INTERNI` (nomi esatti, solo https sulla porta 443); tutti gli altri indirizzi interni restano vietati, reindirizzamenti compresi.
- **Menu «Scarica» e altri menu a tendina**: rispondeva solo il testo della voce, ora tutta la riga (`VoceSopraIframe`).
- **Contratti pubblicati**: i contratti senza CIG si vedono anche se il sito non è stato letto; messaggi corretti.
- **Procedimento**: le fasi facoltative vuote sono nascoste in partenza; schede in ordine nuovo (Collegamenti dopo Quadro economico, Revisione prezzi
  prima di Riepilogo).
- **Elenco delle sedi con la mappa** (Manutenzione, Prev. incendi, Energia): filtro per comune e pulsanti Ospedali, Distretto, Territorio.
- **AURA-Home** la vedono tutti gli utenti, con il messaggio di benvenuto: tolta dai permessi di gruppi e singoli utenti.
- **Ctrl+rotella** ingrandisce e rimpicciolisce AURA come le altre pagine del browser (`web/zoom.js`).
- **Tabelle come in Excel**: un clic attiva la cella, cambiando cella (o con Invio, o cliccando fuori) si salva; niente «Salva» e «Chiudi». Un valore
  rifiutato torna quello di prima. Il doppio clic salva e apre la scheda con attiva la casella cliccata (`ui/patrimonio/griglia.dart`, `ui/comune/tabella_scheda.dart`).
- **«Nuovo» in basso a destra** in tutte le tabelle modificabili, anche vuote.
- **Completamento automatico** mentre si scrive: `GET /patrimonio/<tabella>/suggerimenti/<campo>` (`common/patrimonio/suggerimenti.py`), elenchi chiusi con
  ricerca (`ui/comune/suggerimenti.dart`).
- **Partita IVA dell'ente** in Amministrazione → Organizzazione → Dati per gli atti; quella già scritta nei termini di pagamento resta valida.
- **Contabilità → Fatture**: pulsante «Termini» al posto della voce nei tre puntini, solo per Amministrativi e Admin (anche nell'API).
- **Affitti**: schede in ordine nuovo, «Documenti» si chiama «Modelli» (il permesso resta `affitti.documenti`).
- **Stato dei servizi**: «Database NocoBase» compare solo con `NOCOBASE_DATABASE_URL` compilata.
- Nessuna migrazione; rebuild frontend, api, worker. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-25_correzioni_controlli.md`.

## 25/12/2026 – Chat AI: domande sui dati di AURA da ogni pagina

- **Pulsante «Chat AI»** con il walkie-talkie in tutti i menu, all'estrema destra oltre il «Guida»: apre un riquadro sopra la pagina, largo circa un
  quarto dello schermo (tutta la larghezza sul telefono), che resta aperto cambiando voce.
- **Risponde sui dati presenti in AURA** (109 tabelle: patrimonio, contratti, contabilità, manutenzione, prevenzione incendi, energia, affitti, trasparenza) con
  strumenti di sola lettura e i permessi del gruppo. Il modello non scrive SQL: filtri e conti li esegue AURA (`common/chat_dati.py`).
- **Dati letti** sotto ogni risposta: tabella, righe trovate, filtri, clic per aprire la pagina. Le tabelle si scaricano.
- **Solo con il modello interno**. La vede chi ha Atti → Assistente e, voce per voce, chi ha «Usa» nella voce aperta. Registro IA: «Chat AI (dati di AURA)».
- Da un dato si apre direttamente la scheda giusta di Patrimonio, Contabilità, Affitti, Manutenzione, Prev. incendi ed Energia (`VoceAttiva.scheda`).
- Icona nuova in `IconeAura`. Progetto: `progettazione/aura_chat_ai.md`. Nessuna migrazione. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-25_chat_ai.md`.

## 25/12/2026 – Prev. incendi: adeguamento con l'albero, SGSA, programma e documento di strategia

- **Menu**: Sedi, Adeguamento, Attività soggette (con Pratiche, Scadenze, Elenco DPR 151), Documenti VVF, SGSA (era Squadra antincendio), Programma e risorse,
  Documento di strategia, Riferimenti. Le quattro schede nuove nascono con il permesso di Attività soggette.
- **Adeguamento → Albero**: ambiti, sedi, attività e stato, con due interruttori indipendenti (attività sanitarie, altre attività), filtri e
  «Scarica» in Excel, LibreOffice e CSV. Poi Piano delle strutture, Lotti e padiglioni, Interventi e costi, Incarichi.
- **SGSA**: squadre e centri di gestione delle emergenze, calcolo della squadra confrontato con gli addetti, formazione, piani di emergenza, eventi.
- **Programma e risorse**: fabbisogno per scadenza di legge, ambito e struttura, confrontato con le stime comunicate; finanziamenti; spese.
- **Documento di strategia**: edizioni annuali copiate dalla precedente, testi con segnaposto e tabelle compilate dai dati, controlli prima della
  firma, anteprima, Word; l'edizione firmata resta com'era. Firma e riapre solo il RTA in carica (utente nel Gruppo di lavoro).
- **Rinnovi**: in anticipo dalla presentazione, in ritardo dalla scadenza che aveva; una SCIA nuova fa ripartire il termine.
- **Più impianti uguali nella sede**: un'attività sola oppure una per impianto, distinte da padiglione o descrizione.
- **Importazione da Excel** di tutte le tabelle, attività soggette comprese, con anteprima; reimportare non duplica.
- **Correzioni**: la griglia e il foglio reimportato saltavano le regole di Prev. incendi; eliminando o correggendo una pratica l'attività si ricalcola;
  elenco «Senza scadenza»; e-mail del lunedì anche per le strutture e le scadenze di legge.
- Migrazione **0190** (17 tabelle nuove, nessuna modificata). Istruzioni: `deploy/datitec/aggiornamenti/2026-12-23_strategia_antincendio.md`.

## 25/12/2026 – Documenti: cartelle delle sedi con il prefisso attaccato

- **Documenti nelle cartelle degli ambiti**: la sede si riconosce anche con la «d» (distretto) o la «t» (territorio) attaccata al codice, `d1ABC`,
  oltre che con `d_1ABC`. Solo all'inizio del nome. Nessuna migrazione, solo api. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-25_cartelle_prefisso.md`.

## 25/12/2026 – Manutenzione: autorizzazioni, impianti e documenti; tabelle da scaricare ovunque

- **Migrazioni 0160-0168**: 0160 titoli di AUA e scarichi; 0161 pratiche INAIL; 0162 CRITER, F-gas, cabine e depositi; 0163 emissioni e scarichi;
  0164 documenti dei locali medici e acqua; 0165 documenti e nuovi impianti; 0166 `ambiti.struttura_id`; 0167 impianti censiti (ascensori, terra, ATEX, illuminazione,
  IRAI, quadri, fulmini, UPS e gruppi, PED, sollevamento, UTA); 0168 registro eventi della legionella, referenti, richieste di sottoscrizione. Tabelle nuove e una colonna facoltativa: la versione precedente continua a funzionare.
- **Motore dei registri** (`common/manutenzione`, progetto in `progettazione/aura_manutenzione.md`): ogni registro è una descrizione di tabella;
  lettura, scrittura, importazione ed esportazione sono quelle della griglia di Patrimonio. Scadenze ricalcolate dall'intero storico.
- **Manutenzione in otto gruppi** (25/12/2026): Sedi, Fascicolo, Nuovi impianti, Autorizzazioni, Impianti elettrici (con ascensori, terra e ATEX), Impianti meccanici, Sanità, Referenti. Le schede
  nuove nascono con il permesso della scheda Sedi. In Energia: Cabine e depositi.
- **Pratiche degli edifici** con le scadenze (AUA, scarichi, INAIL, CRITER, acque); **impianti censiti** con mappatura e documenti: `Tabella.attesi` dice quali
  documenti servono, «Documenti mancanti» si aggiorna da sola. Le verifiche periodiche stanno nel gestionale tecnico.
- **Legionella** secondo la DGR Emilia-Romagna 828/2017: frequenze di 6 mesi (3 a rischio molto elevato, 2 le torri), più strette se lo decide il team locale. **Importa rapporti** (`rapporti_acqua.py`): lettura a etichette dei PDF, senza IA, valori corretti dall'operatore prima di salvare; provata solo su
  rapporti inventati. **Registro eventi** (`registro_eventi.py`), anche da e verso Excel.
- **Referenti** (`referenti.py`, `worker/src/sottoscrizioni.py`): richiesta di sottoscrizione delle planimetrie dei locali medici per e-mail alla data programmata, due solleciti al massimo.
- **Locali medici**: solo planimetrie e verbali, i gruppi sono tracciati nei DWG. **F-gas**: dichiarazioni annuali. La dichiarazione di rispondenza vale come quella di
  conformità. Sanificazioni, svuotamento delle fosse e verifiche delle cabine non sono in AURA.
- **CRITER**: controlli solo sopra 10 e 12 kW; il fluido del generatore prepara la riga in PED (vapore) o la denuncia INAIL (acqua calda oltre 35 kW). Serbatoi: tenuta ogni 5
  anni. Pozzi: comunicazione al 31 gennaio. Emissioni: esenzione delle 500 ore da indicare.
- **Assistente specialistico, correzione**: il giro degli archivi teneva una transazione aperta per tutto lo scarico dei file. Ora salva atto per atto e la chiude prima
  di aspettare un sito, Normattiva o i vettori (`indicizza.libera`; test `test_nessuna_transazione_durante_gli_scarichi`).
- **Menu**: Contabilità e BIM stanno subito dopo Procedimento.
- **Fascicolo**: `GET /manutenzione/scadenze` riunisce tutte le scadenze, con i rinnovi di Prev. incendi; doppio clic su sede o padiglione.
- **Documenti nelle cartelle degli ambiti** (`archivio.py`): cartella fissa per materia; la sede si riconosce dal codice scritto nei nomi di
  cartelle e file, fino a quattro livelli (`indice`); anche DWG e DXF. Impianti di terra, con le loro pratiche,
  nella cartella dedicata `ImpiantiTerra`. Ogni ambito può avere la sua condivisione. Togliendo un documento si
  può cancellare anche il file. Sotto-scheda «Documenti» con il contenuto delle cartelle; **Prev. incendi → Documenti VVF** per la cartella `VVF`.
- **Patrimonio → Ambiti**: «U.O. di riferimento», dalle Strutture organizzative (nel foglio compare il nome, nel database l'id).
- **Stato per sede** nell'elenco e sulla mappa: verde solo se non manca niente. Fascicolo ZIP per i controlli.
- **Ogni tabella si scarica** in Excel, OpenDocument e CSV con «Usa»: componente `ScaricaTabella`, rotta `POST /api/v1/tabelle/scarica`, prova
  automatica che fallisce se una tabella nuova non ce l'ha. Se l'elenco è tagliato chiede «visibili o tutte»
  (`limite_righe`, `?righe=tutte`). Elenchi di RUP e utenti solo all'amministratore. Vale anche per le pagine del BIM.
- Variabili facoltative: `AURA_ARCHIVI_RETE` e `AURA_ARCHIVI_HOST` (condivisioni montate, volume `/mnt/archivi`), `AURA_FASCICOLO_MAX_MB` (500).
- Istruzioni: `deploy/datitec/aggiornamenti/2026-12-23_manutenzione_registri.md`.
## 25/12/2026 – Accordi quadro anche di servizi

- **Migrazione 0220** (`deploy/k8s/sql/0220_accordi_quadro_servizi.sql`): il trigger `trg_contratti_codice_ins` accetta gli accordi quadro di lavori o di servizi (categoria L o S,
  decisione dell'utente del 10/12/2026); il contratto applicativo prende la categoria del suo accordo quadro e non può averne un'altra. Prima il database rifiutava ogni accordo
  quadro che non fosse di lavori, anche se le API di AURA lo ammettevano. Codici, numerazione e altre regole invariati; nessun dato modificato.
- **Compilazione del frontend** (`frontend/Dockerfile`): `flutter build web` con `--no-wasm-dry-run`. Il picco di memoria scende da quasi 5 GB a circa 1,5 GB; analisi e test invariati, app identica.

## 23/12/2026 – Contabilità: SAL e certificati dai file XPWE, prezzari, fatture, liquidazione, quadro economico

- **Voce nuova «Contabilità»** (`common/contabilita`, `routers/contabilita_*.py`, `ui/contabilita/`, `progettazione/aura_contabilita.md`), otto schede con permesso proprio. I
  gruppi la ricevono con il permesso della scheda Contratti; «Gestionale contabile» solo Admin. AURA non tiene la contabilità dei lavori: legge i file di PriMus.
- **Computi e SAL** (0170): lettore e scrittore XPWE (`xpwe.py`), controlli, voci e misure, quadro di raffronto, prospetti e fascicolo. L'XPWE non contiene i SAL: si indica
  l'ultima voce compresa, come nella stampa di PriMus (oppure un file per SAL, differenza fra file, data).
- **Certificati di pagamento** (0170): ritenuta 0,50%, garanzia, recupero dell'anticipazione, certificati precedenti, subappaltatori, IVA per aliquota, saldo, verifiche, termini
  dell'art. 125, emissione e annullamento. Riferimenti normativi con date di validità (`norme.py`).
- **Prezzari** (0171): da XPWE, Excel, CSV e XML SIX; ricerca, confronto fra edizioni, esportazione in XPWE per PriMus, verifica e aggiornamento dei prezzi di un computo in un
  file nuovo, analisi dei nuovi prezzi (spese generali 16% proposte).
- **Lettori dei prezzari regionali** (`prezzari_formati.py`): formati di 16 fonti, archivi con più file, manodopera riportata al prezzo finale. Un XML sconosciuto con analisi è
  rifiutato; una lettura incerta chiede la conferma dell'utente.
- **Fatture** (0172): XML, .p7m, zip, lotti e PDF; controlli, abbinamento dal CIG, quote, stati, mandati, scadenzario (60 giorni data fattura fine mese, modificabili). I
  PDF restano da confermare; l'IA solo con il modello interno e solo valori presenti nel testo.
- **Fatture scansionate** (`ocr.py`, `fattura_stampa.py`): Tesseract sul server (immagini `api` e `worker`), linee delle tabelle tolte prima della lettura; della stampa del gestionale
  si leggono i valori sotto le etichette e si accettano solo partite IVA, CIG e importi che superano il loro controllo.
- **Quadro economico** (0172): versioni, avanzamento, residui e quadratura con la spiegazione; tutti i contratti con il semaforo.
- **Gestionale contabile** (0173): fatture da una cartella o da un web service SOAP (client proprio, WSDL, sessione, abbinamento delle operazioni dalla scheda). Provato solo con
  un servizio simulato: mancano i riferimenti del fornitore. Servizio nuovo `mcp-contabilita`, disattivato.
- **Revisione prezzi** (0174): SAL revisionale, allegato II.2-bis tabella B, con indici scritti dall'ufficio.
- **Liquidazione** (0175): prelievo, documenti da firmare in blocco, ricarico dei firmati riconosciuti dal contenuto (integrità, non catena di fiducia), assegnazione automatica dal CIG, e-mail
  o sola pagina «Da liquidare» per gli Amministrativi scelti (destinatari «Liquidazioni»), che scaricano i firmati in uno zip e segnano le liquidate. AURA non scrive nel gestionale.
  **Copie firmate** di SAL, certificati e revisioni (`contabilita_firmati.py`, tabella `contab_firmati` nella 0170). Documenti salvati in una cartella del computer o in uno zip. Percorso nuovo `fatture`; `posta.invia_messaggio` con allegati.
- **Menu**: Affitti dopo Procedimento; se le voci superano l'altezza dello schermo la fascia si allarga e la barra di scorrimento resta di fianco alle icone. Icone nuove per Collegamenti,
  CER e Ambiti, che erano uguali a quella di Server MCP (`frontend/icone/genera.py`, `icone_aura.dart`).
- Istruzioni: `deploy/datitec/aggiornamenti/2026-12-23_contabilita.md`.

## 24/12/2026 – Voce «Procedimento»: fasi, attività, corrispondenza e protocollo, conti, CRE e collaudo, incarichi collegati

- **Procedimento** (0153), fra Atti e Manutenzione, un contratto alla volta: `progettazione/aura_procedimento.md`.
  - **Fasi**: tabella con necessaria, cartella, documenti, atti e stato (fatta, saltata, da fare). La necessità viene da regole sul codice dei
    contratti con motivo e articolo; si cambia scrivendo il perché. **Attività**: tutto in sequenza, per data o per fase.
  - **Riepilogo economico**, **CRE e collaudo** (certificato dovuto, termine, controlli, «Redigi»), **Collegamenti** (ruoli professionali di un lavoro e
    incarichi che li coprono).
- **Corrispondenza** in ingresso e in uscita ricostruita da documenti, PEC ed e-mail delle cartelle, con le risposte collegate; il clic apre il file.
  **Protocollo**: client SOAP in sola lettura per il protocollo di Maggioli e server MCP nuovo `mcp-protocollo`: `progettazione/aura_corrispondenza.md`.
- Pacchetto `pacchetto/aura_certificati`: certificato di regolare esecuzione e di collaudo, con i dati di Procedimento già scritti.
- Istruzioni: `deploy/datitec/aggiornamenti/2026-12-24_procedimento.md`.

## 24/12/2026 – BIM: modelli IFC, visualizzatore, verifiche, segnalazioni BCF, giornale dei lavori

- **Voce BIM** (`frontend/src/lib/ui/bim/`, dopo Patrimonio) con otto schede: Sedi, Modelli, Visualizzatore, Esplora, Verifica progetto, Cantiere e
  BCF, ACDat, Configurazione. Permesso iniziale come Patrimonio → Sedi; ACDat e Configurazione solo Admin. Piano e contratto fra i componenti:
  `progettazione/aura_bim.md`.
- **Servizio `bim`** (`bim/`, Node 22, senza stato né database): IFC → Fragments, indice degli elementi, interferenze, confronto fra versioni e
  visualizzatore in `/bim3d/`. Libreria aperta di **That Open** (MIT) e **web-ifc** (MPL-2.0) come pacchetti npm con versione esatta, mai
  copiati né modificati. Profilo `bim` di docker compose, oppure un altro server con `deploy/docker/compose.bim.yml` (porta 8090): si
  sceglie con `BIM_URL`; chiave `BIM_API_KEY`.
- **nginx**: `/bim3d/` in sola lettura verso `BIM_URL`, senza cookie, con policy propria; nome risolto a ogni richiesta. Senza servizio il
  frontend parte lo stesso (503 «non configurato», 502 «non risponde»).
- **Aggiornamenti della libreria** (0212, `common/bim/aggiornamenti.py`, `worker/src/bim_aggiornamenti.py`): confronto notturno con il registro npm,
  compatibilità fra i pacchetti, e-mail il lunedì dalle 7 ai destinatari «Aggiornamenti della libreria BIM» solo per una versione non ancora
  segnalata. `BIM_AGGIORNAMENTI_ORA`, `BIM_AGGIORNAMENTI_EMAIL`. L'aggiornamento è manuale: `bim/aggiorna.sh` prova le versioni su una copia e
  cambia l'installazione solo se tutto riesce; `--ripristina` torna indietro.
- **Ontologia dell'ente e classi openBIM** (0211): IFC4 e IFC4X3, bSDD, file; esportazione in Turtle, JSON e IDS. Server MCP **`mcp-bim`** (profilo `mcp`,
  sola lettura, tutti i modelli dell'ente), disattivato.
- **Stato dei servizi**: «Servizio BIM» (risposta, posizione, chiave). Schede in arancio finché mancano servizio o cartella CONTRATTI.
- **Riconoscimenti** a That Open Company e a web-ifc in fondo ad Amministrazione, in Informazioni, NOTICE, README e sito.
- **ACDat esterni** (BIM → ACDat, 0213, `common/acdat/`, `worker/src/acdat.py`): collegamenti con gli ambienti di condivisione dei dati di altri enti secondo
  **OpenCDE** (Foundation 1.0/1.1, Documents 1.0, BCF 2.1/3.0), nessuna dipendenza da un prodotto. Le capacità di ogni servizio si verificano con sole
  letture all'avvio, al salvataggio, a richiesta e ogni giorno; AURA usa solo quelle disponibili e dice perché mancano le altre.
  Accesso OAuth2 con PKCE e account di ogni persona (oppure client credentials, token, nome e password); segreti cifrati con `CHIAVE_CIFRATURA`.
  Dall'ACDat: segnalazioni per GUID e documenti scelti (gli IFC diventano versioni BIM), anche periodico; i conflitti si mostrano, mai sovrascritti.
  Verso l'ACDat: solo con anteprima e conferma, registro e controllo delle uscite. Indirizzi controllati (SSRF): https, host ammessi, niente metadati.
  Server MCP **`mcp-acdat`** (profilo `mcp`, sola lettura dal database di AURA, senza segreti), disattivato. `ACDAT_CA_FILE` per una CA interna.
- Migrazioni 0210-0213. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-24_bim.md`.

## 24/12/2026 – Affitti: documenti già compilati, indice FOI dall'ISTAT, gruppo Patrimonio

- **Documenti** (scheda nuova di Affitti e pulsante «Crea documento» su contratti, aste e offerte): 20 modelli nel pacchetto
  `pacchetto/aura_affitti` (codici `AFFITTI_…`), da importare. Nascono come atti liberi con i dati già compilati
  (`common/affitti/documenti.py`) e si completano in Atti. I capoversi con norme o termini sono «da verificare».
- **Intestazione** dei soli documenti degli affitti: struttura scelta in Affitti → Documenti, altrimenti l'unica struttura attiva con
  «amministrativ…» e «patrimoni…» nel nome (`common/affitti/impostazioni.py`). Sulla carta un recapito vuoto porta via la sua etichetta.
- **Indice FOI automatico** con il server MCP [istat_mcp_server](https://github.com/ondata/istat_mcp_server) di onData (MIT): servizio
  `mcp-istat`, voce «ISTAT» in Archivi → Server MCP, controllo del worker ogni giorno finché manca il mese atteso, «Aggiorna da ISTAT» in
  Indici (`common/affitti/foi.py`). Aggiunge i mesi mancanti, segnala i valori diversi. Citato in Amministrazione, Informazioni, NOTICE e sito.
- **Gruppo Patrimonio** predefinito, con «Usa» su Affitti, Patrimonio e Atti; riceve l'e-mail del lunedì se non si scelgono altri destinatari.
- Migrazione **0200** ampliata (stessa della voce Affitti qui sotto, mai pubblicata prima): `affitti_impostazioni`, server MCP, gruppo.

## 23/12/2026 – Affitti: locazioni attive e passive, spese condominiali, immobili da reddito, aste

- **Voce nuova «Affitti»** dopo Patrimonio, dieci schede: Quadro, Locazioni attive, Locazioni passive, Spese condominiali, Immobili da
  reddito, Aste, Scadenze, Indagini, Documenti, Indici. Permesso iniziale «Inattivo» per tutti i gruppi tranne Admin: ci sono dati dei conduttori.
- **Tabelle** (migrazione **0200**, `common/affitti/modelli.py`): 12 griglie `affitti_*` con le regole di Patrimonio (Excel, importazione, storico)
  più lo storico degli aggiornamenti ISTAT. Registro delle regole in `common/affitti/registro.py`; `REGISTRI` in `common/patrimonio/modelli.py`.
- **Calcoli** (`common/affitti/calcoli.py`, `analisi.py`, `/api/v1/affitti`): rate del canone, arretrati con interessi legali e prescrizione,
  aggiornamento ISTAT, rimborsi dei conduttori, resa degli immobili, controllo delle aste, scadenze, indagini, canoni dell'anno per l'art. 30
  del D.Lgs. 33/2013. Nessuna IA. Ogni rapporto si scarica in Excel.
- **E-mail del lunedì** «Scadenze degli affitti».
- Istruzioni: `deploy/datitec/aggiornamenti/2026-12-24_affitti.md`.

## 24/12/2026 – Quadro economico prima dell'appalto, Riepilogo unico con i limiti, prezzario del contratto, controllo settimanale

- **Procedimento → Quadro economico** (prima scheda, `procedimento.quadro`): quadro senza contratto, poi collegato (0178); tutte le voci dell'allegato I.7, art. 5, con i codici che
  seguono la legge (A4 mitigazione, B5 imprevisti, B8 spese tecniche); modello Excel con formule e controlli (`quadro_modello.py`), anche per rileggerlo. Soglia 5-10% estesa ai lavori in
  amministrazione diretta, limite del 2% per la mitigazione.
- **Riepilogo** al posto di «Quadro economico» (Contabilità) e «Riepilogo economico» (Procedimento): una sola scheda nelle due voci (`riepilogo.py`). Classifica le fatture, anche degli
  incarichi collegati (`quadri_contratti`, 0178), e verifica limiti distinti per lavori e somme a disposizione. Le economie da ribasso allargano il limite delle somme (decisione del 25/12/2026).
  I permessi già dati alle schede sostituite passano a Riepilogo.
- **Revisione prezzi** uguale nelle due voci. **Prezzari** solo in Contabilità, con l'albero in «Categorie»; edizioni superate segnate e conservate.
- **`contratti.prezzario_id`** (0178): prezzario applicabile per affidamenti, accordi quadro, gare e applicativi, che lo ereditano. Un prezzario usato non si toglie né si riscrive.
- **Siti dei prezzari**: controllo una notte alla settimana per tutte le Regioni (`PREZZARI_ORA` 3, `PREZZARI_GIORNO` 7); si scarica solo dalle fonti accese, delle altre si avvisa.
- Permessi: `contabilita.quadro` → `contabilita.riepilogo`, `procedimento.economico` → `procedimento.riepilogo`, `procedimento.prezzi` → `procedimento.revisione`; via `procedimento.prezzari`.
- Istruzioni: `deploy/datitec/aggiornamenti/2026-12-24_prezzi_e_quadro_economico.md`.

## 23/12/2026 – Procedimento: prezzari ad albero, adeguamento e revisione dei prezzi (regole 2026)

- **Procedimento, due schede nuove** (`ui/procedimento/`, `routers/procedimento_prezzi.py`): «Prezzari» e «Prezzi», con permesso proprio, ereditato dalla scheda Contratti. Usano le
  tabelle di Contabilità; `richiede_voce` accetta più voci alternative.
- **Prezzari**: albero Regione → edizione → categorie, con le voci a lato. Prezzari importabili anche da `.ods`.
- **Adeguamento** (0176, `common/contabilita/adeguamento.py`): L. 199/2025, art. 1, cc. 490-494, e circolare MIT 22107/2026. File di contabilità xlsx, xls, csv, ods o xpwe
  (`foglio_lavori.py`, anche nella forma della stampa di PriMus), abbinamento per codice, scelte a mano, copertura, prospetto e CSV.
- **Revisione**: tabella C, importo da file, indici dalle TOL (`indici_tol.py`: aprile-settembre 2026, gli altri mesi da importare). **Corretto** l'indice sintetico: ogni TOL vale 100
  nel mese di aggiudicazione (allegato II.2-bis, tabella B); prima era la media degli indici grezzi. Con più indici il risultato può cambiare.
- Istruzioni: `deploy/datitec/aggiornamenti/2026-12-24_prezzi_e_quadro_economico.md`.

## 23/12/2026 – Prezzari regionali: controllo quotidiano dei siti ufficiali e lettori dedicati

- **Prezzari → Aggiornamenti** (0177): controllo quotidiano delle pagine ufficiali (`common/contabilita/fonti_prezzari.py`, catalogo `fonti_prezzari.yaml`,
  `worker/src/prezzari_fonti.py`, `routers/contabilita_fonti.py`). Riconosce un'edizione nuova o un file corretto allo stesso indirizzo, lo archivia e lo aggiunge come prezzario
  a parte; con una lettura dubbia si ferma e lo dice. E-mail ai destinatari «Prezzari regionali». Fonti tutte spente all'inizio. `PREZZARI_ORA` (5; -1 = solo a richiesta).
  Dove il sito non ammette programmi resta il collegamento.
- **Corretto: prezzi sbagliati senza avviso** dagli XML di Piemonte, Sardegna, Toscana, Campania, Bolzano e Lombardia, letti dai componenti delle analisi. Lettori dedicati
  (`prezzari_formati.py`) per i formati di 16 fonti, archivi con più file, manodopera riportata al prezzo finale. Un XML sconosciuto con analisi è rifiutato; una lettura incerta
  chiede la conferma dell'utente.
- Istruzioni: `deploy/datitec/aggiornamenti/2026-12-24_prezzi_e_quadro_economico.md`.

## 23/12/2026 – Nuovo atto: modello per parole, dati già compilati; RUP e Dati strutture in Amministrazione; nota delle mappe riducibile

- **Nuovo atto**: finestra da 620 a 920 px, codice dei contratti pubblici su una riga sua. Con una fase scelta il modello è una casella a
  discesa (come prima); senza fase si cerca per parole (`bozze/cerca_modelli.dart`: senza accenti né desinenze, prima chi ha tutte le parole)
  e il modello porta la sua fase, la prima di `classificazione.fasi`. Cambiando la fase portata il modello resta. «Togli la fase».
- **Dati già compilati** (`common/contratti/precompilazione.py`, `api/src/precompilazione.py`): domande e campi riconosciuti dal nome si riempiono
  da contratto, accordo quadro, operatore, modulo del RUP, anagrafica del RUP e unità operativa; il resto (elenco `DA_ALTRI_ATTI`) dagli altri
  atti dello stesso contratto visibili all'utente. Mai le valutazioni (requisiti, DURC, conflitti). `POST /bozze` restituisce `precompilati`.
- **Dichiarazione di conflitto di interessi** (modello versione 3, pacchetto `2026.12-3`): ogni combinazione di ruoli; ruoli e dati di chi
  dichiara già compilati (scelto in «Chi dichiara», oppure chi crea l'atto, oppure il RUP). `GET /atti/dichiaranti`.
- **RUP** passa da Contratti ad Amministrazione → Organizzazione (permesso `amministrazione.rup`). Chi aveva «Usa» lo conserva, anche fra i
  permessi personali, e trova in Amministrazione solo RUP; «Mostra» diventa «Inattivo» come il resto di Amministrazione. Il passaggio lo fa l'API
  al primo uso, senza migrazione. Gli indirizzi `/contratti/rup` non cambiano.
- **Dati strutture** (Amministrazione → Organizzazione, `admin/dati_strutture.dart`): tabella con tutti i dati, albero con i rami nella prima
  colonna ferma, ricerca; vista scheda con l'albero intero a sinistra. Permesso di Strutture organizzative.
- **Nota sotto le mappe** (fonti e licenze, componenti esterni): si riduce a un'icona nell'angolo; scelta ricordata nel browser e comune a
  Patrimonio, Manutenzione, Prev. incendi, Energia.
- Nessuna migrazione. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-23_nuovo_atto.md`.

## 23/12/2026 – Padiglioni autonomi per l'energia; esterni sulla carta intestata

- **Padiglioni autonomi** (0152): `padiglioni.energia_autonoma`, `superficie_interna_mq`, `superficie_lorda_mq`; `energia_interventi.padiglione_id`.
  Un APE o una diagnosi con il padiglione vale solo per lui: `situazioni()` in `common/energia/edifici.py` dà una riga alla sede e una a ogni
  padiglione autonomo (o con un documento suo), nella copertura, nella scheda della sede e nel server MCP. Colonna «padiglione» negli
  importatori di APE, diagnosi e interventi.
- **File di APE e diagnosi**: una cartella per ambito, nome `NXXX_AAMMGG_DE…` o `NXXX_AAMMGG_APE…` (`progettazione/aura_energia.md`).
- **Importazione da CSV** in Energia: i fogli dell'ufficio salvati in CSV si leggono come gli Excel; `common/energia/tabelle_csv.py` aggiunge il
  CSV di AURA (colonna «tabella», una riga per record) per dieci tabelle più i consumi, con i modelli vuoti da
  `GET /energia/importa/modello?tabella=`. Curve di carico di più punti anche da CSV con un POD per colonna.
- **Dichiarazioni degli esterni** sulla carta intestata dell'unità operativa, come quelle dei dipendenti.
- Istruzioni: `deploy/datitec/aggiornamenti/2026-12-23_padiglioni_energia.md`.

## 23/12/2026 – Correzione: build del frontend fermo su telefono_test

- **Curve di carico** e revisione dei testi delle norme: il `TabController` si crea in `initState`, non più al primo uso (che poteva essere il
  `dispose`, se la pagina si chiudeva prima dell'arrivo dei dati). Test nuovo in `energia_curve_test.dart`.
  Istruzioni: `deploy/datitec/aggiornamenti/2026-12-23_energia_correzione_build.md`.

## 23/12/2026 – Amministrazione riordinata, carta intestata delle unità operative, RUP ad interim, operatori da censire

- **Amministrazione**: Accesso, **Organizzazione** (Profilo dell'ente, Strutture organizzative, Gruppi, Utenti, Destinatari delle e-mail,
  Dati per gli atti), **Configurazione** (Percorsi, Collegamento al RAG, Posta in uscita, Stato dei servizi), Riservatezza, Registro IA,
  Pacchetti. I permessi non cambiano; i Destinatari sono una pagina con una scheda per tipo e seguono quello di Gruppi. **Dati per gli atti**
  arancio finché manca la carta intestata o un dato chiesto dai modelli attivi (voce `amministrazione.dati_atti`).
- **Sigle automatiche** (`common/contratti/sigle.py`): iniziali di nome e cognome agli Amministrativi e Attivatori senza sigla; vuota se
  doppia; quelle già scritte non cambiano. Audit `contratti.sigle` / `COMPILA`.
- **Correzione – dichiarazioni non formattate**: senza carta intestata AURA usava un ODT senza stili. Ora `common/odt.py` impagina il testo dei
  modelli (titolo, formule centrate, elenchi, firma, note), anche in Atti; il foglio senza carta è un A4 con margini e carattere.
- **Carta intestata** (`common/contratti/unita.py`): segnaposto `{{uo_nome}}`, `{{uo_direttore}}`… compilati dalla struttura dell'affidamento, anche
  in testa e a piè di pagina; una carta senza i segnaposto delle quattro parti li riceve in fondo. Un avviso se manca.
- **Formato** dei documenti creati da AURA (`enti.formato_documenti`): docx predefinito, odt o pdf. Se la conversione non riesce restano `.odt`,
  con un avviso. «Riprova cartella» non riscrive un documento che c'è già in un altro formato.
- **RUP con più unità operative** (`rup_anagrafica.unita_json`, `qualifica`; `proposte_contratto.struttura_id`): una principale e le altre ad interim;
  chi ne ha più d'una sceglie nel modulo per quale fa l'affidamento.
- **Operatore non censito**: `operatore_da_censire` nelle risposte di Invia e Crea contratto; l'app apre Operatori con i dati già scritti;
  `POST /contratti/proposte/<id>/operatore` lo collega all'affidamento e al contratto.
- Migrazione **0151**. Istruzioni insieme a quelle di Energia: `deploy/datitec/aggiornamenti/2026-12-23_energia.md`.

## 23/12/2026 – Energia: 15 schede, impianti sul 3D, interventi, curve di carico, moduli di adesione

- **Migrazioni 0140-0150**: 27 tabelle `energia_*` (elenco in `deploy/k8s/sql/README.md`), più tre colonne in `tetti_scelti` (0149).
- **Struttura** (`common/energia/registro.py`): ogni area dichiara tabelle, regole e la sua sezione della scheda della sede; griglia,
  storico, esportazione e permessi sono quelli del Patrimonio. La voce Energia ha ora le schede (`energia.sedi`, `energia.ape`…), che
  nascono con il permesso che il gruppo aveva su Energia. `progettazione/aura_energia.md`.
- **Sedi**: scegliendo un edificio si apre la scheda con tutti i dati dell'energia (`GET /energia/sedi/<id>`).
- **Importa da Excel** (`POST /energia/importa`): riconosce il foglio, anteprima, abbinamento dei codici alle sedi (ricordato), conferma;
  APE e diagnosi, clienti nascosti, impianti, contatori, consumi. Anche `.xls` (libreria `xlrd`).
  «Riempi solo i campi vuoti» non tocca i valori già in AURA.
- **APE e Diagnosi**: copertura delle sedi con le soglie dell'ufficio (250 e 500 m² di superficie interna o, se manca, lorda, di
  nuovo mostrata nelle sedi); la diagnosi non scade, si segnalano quelle di oltre 10 anni. Diagnosi con revisione e stato: le superate
  non contano per l'obbligo.
- **Interventi di efficientamento** (`common/energia/interventi.py`, 0150): importatore del foglio dell'ufficio, riepilogo per anno e per
  sede con i tep (`GET /energia/edifici/interventi`), sezione nella scheda della sede.
- **Autoproduzione**: stati da studio a dismesso; impianti senza sede sulla sede di ambito, da associare. Mappa: fotovoltaico piano,
  aderente alla falda, a terra o su pensilina, con i moduli in 3D (`aura_fv.js`), cogenerazione come punto; «Nuovo disegno» crea
  l'impianto o lo associa a uno esistente, con la conferma della potenza (`aura_impianti.js`, `POST /energia/impianti/disegna`).
- **Coperture a falde** (`aura_tetti.js`): in Mappa, Identifica, Manutenzione ed Energia, vista Modello, i tetti si girano, si corregge
  la gronda e si disegnano le singole falde. `progettazione/aura_tetti_falde.md`.
- **Contatori, consumi, Utenze**: moduli Excel di adesione compilati modificando solo l'XML dei fogli, così restano formule ed elenchi.
- **Teleriscaldamento, teleraffrescamento e vapore** dal foglio dei consumi; classe di tensione del lotto nelle convenzioni; consumi del
  modulo = ultimo anno completo diviso 12.
- **Curve di carico**: archivio in file, consultazione, CSV; attiva prelevata e immessa e reattiva da e-distribuzione; servizio nuovo `portali-energia` (profilo omonimo) per e-distribuzione e
  Portale Consumi con l'accesso dell'utente: nessuna credenziale chiesta o conservata, CAPTCHA sempre all'utente.
- **Curve storiche**: misure orarie accanto a quelle quartorarie (mai mescolate nello stesso mese) e molti POD in un file, ZIP di CSV o
  Excel con un POD per colonna (`curve_archivio.py`, `POST /energia/curve/importa-archivio`, a pezzi se dura troppo); errori tipici degli
  archivi scartati e segnalati. Bassa e media tensione sui contatori.
- **CER, GSE, ARERA, Officine, Clienti nascosti, Rendicontazioni → Regione** (solo registro).
- **Collegamenti**: Elyx ed Ento predisposti (API non ancora disponibili), fonte prevalente scelta dall'amministratore; server `mcp-energia` di sola lettura.
- Test: common e api `test_energia_*`, `portali-energia/tests`, `mcp-energia/tests`, Flutter `energia_*_test`. Istruzioni:
  `deploy/datitec/aggiornamenti/2026-12-23_energia.md`.

## 23/12/2026 – Modulo del RUP: motivazione dal preventivo, pulsanti di conferma, sigle mancanti

- **Bozza della motivazione** (`common/contratti/motivazione.py`, prompt `motivazione_sistema` e `motivazione_utente`,
  `POST /contratti/proposte/<id>/motivazione/suggerisci`): il modello la scrive dai dati del modulo, dagli appunti del RUP e dal
  testo dei preventivi; il RUP la corregge e la accetta in una finestra, AURA non la salva da sola. Ciò che il preventivo non
  dice resta «[DA COMPLETARE: …]» e blocca l'invio. Registro IA: funzione «affidamenti». Azione di audit `PROPONE_MOTIVAZIONE`.
- **Pulsanti di conferma** dell'attivatore (oggetto e CPV proposto dal RUP): contornati e senza spunta finché non si premono,
  poi pieni con la spunta; cambiando l'oggetto la spunta sparisce. «Crea contratto» non ha più l'icona con la spunta.
- **Amministrativi senza sigla**: all'accesso dell'amministratore una finestra li elenca e permette di assegnarla
  (`GET /contratti/proposte/sigle/mancanti`, `ui/admin/sigle_contratti.dart`).
- Nessuna migrazione. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-23_modulo_rup_motivazione.md`.

## 23/12/2026 – Normativa regionale e correzione del giro notturno

- **Correzione**: `common/specialistica/ca_intermedi.pem` era escluso da `.gitignore` (`*.pem`) e non è mai arrivato nel repository:
  `contesto_tls()` sollevava FileNotFoundError e il giro («Aggiorna ora» e notturno) si fermava all'avvio. Il file ora è
  versionato (nove certificati intermedi pubblici, nessuna radice, nessuna chiave); se manca, si registra un avviso e si va avanti.
  Test: `test_certificati_intermedi_nel_repository`.
- **Elenchi 2026.12.8**: 7.249 voci. Dalle pagine regionali di Reteambiente salvate dall'utente si sono letti solo tipo, data e
  numero; 401 atti nuovi, con titolo e indirizzo presi da banche dati regionali, bollettini e Gazzetta Ufficiale (3a Serie
  speciale). Delibere e determinazioni restano «da verificare»; «abrogate» quelle revocate nel titolo di un atto successivo.
- Istruzioni: `deploy/datitec/aggiornamenti/2026-12-23_normativa_reteambiente_regioni.md`.

## 22/12/2026 – Avviso se il modello di IA interno è fermo

- **Worker** (`worker/src/modello_ia.py`): ogni 5 minuti una richiesta minima al modello interno; se non risponde da più di
  `MODELLO_AVVISO_MINUTI` (60; 0 = spento) e-mail ai destinatari «Modello di IA fermo» (ripiego: gruppo Admin), ripetuta ogni
  24 ore finché dura, e una al ritorno. Solo provider interni (ollama, openai_compatibile) e solo con `LLM_BASE_URL` o
  `LLM_MODEL`; mai i modelli esterni. La prova non entra nel registro dell'IA. Stato in `.modello_ia.json` nell'archivio:
  resiste al riavvio. Test: `worker/tests/test_modello_ia_worker.py`.

## 22/12/2026 – Trasparenza: registro degli obblighi e contratti pubblicati

- **Migrazione 0134** (`deploy/k8s/sql/0134_trasparenza_sito.sql`): `tr_obblighi`, `tr_pubblicati`, `tr_esclusioni`.
- **Trasparenza → Obblighi** (`common/trasparenza_sito/obblighi.py`): nove obblighi iniziali dell'ufficio tecnico (senza
  art. 41 e canoni di locazione, decisione dell'utente), stato e scadenza calcolati (ultimo periodo chiuso + 30 giorni,
  soglia di lavoro), responsabile, filtro per le pagine di tutto l'ente.
- **Lettura del sito** (`common/trasparenza_sito/lettura.py`), senza IA, con la protezione di `common/rete.py`: tabelle
  Fabrik di Joomla a pagine di 100 righe; liste JCityGov (`data-mainurl`, sempre in sequenza e con cookie propri: il
  portale ricorda l'ultima lista nella sessione); altre pagine: solo la data dichiarata. Con un errore i dati di prima
  restano.
- **Trasparenza → Contratti pubblicati** (`common/trasparenza_sito/confronto.py`): CIG dei contratti di AURA contro quelli
  del sito, segnalazioni, esclusioni con motivo, Excel con le colonne del portale di pubblicazione.
- **Worker** (`worker/src/trasparenza_sito.py`): controllo notturno (`TRASPARENZA_ORA_CONTROLLO`, 4), «Controlla ora»,
  e-mail del lunedì (`TRASPARENZA_EMAIL`; destinatari «Scadenze della trasparenza», ripiego Amministrativi, e il
  responsabile di ogni obbligo).
- Permessi: `trasparenza.obblighi` e `trasparenza.contratti` nascono con il permesso di Contratti e non chiedono il ruolo
  trasparenza; la voce Trasparenza compare quindi anche a chi prima non la vedeva.
- Archivi → Pacchetti, anteprima dell'importazione: l'azione «Applica lo standard» si chiama «Applica il pacchetto».
- Guida: l'art. 37 non è fra gli schemi delle Verifiche ANAC (l'esempio era sbagliato).
- Test: common `test_trasparenza_sito`, api `test_trasparenza_sito_api`, worker `test_trasparenza_sito_worker`, Flutter
  `trasparenza_sito_test`. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-22_trasparenza_obblighi.md`.

## 22/12/2026 – Modelli di atto: norme e controlli aggiornati

- **Modelli AURA** (`pacchetto/aura`, 2026.12-3): affidamento diretto di lavori (requisiti secondo l'importo, qualificazione, penali
  0,5-1,5 per mille, polizza, blocco senza CUP per gli investimenti), liquidazione del SAL (norme applicabili dal 1/1/2027, contratti
  con il D.Lgs. 50/2016, quote dei subappaltatori, recupero dell'anticipazione), nomina del RUP, approvazione del progetto; ricorso
  con i termini. Le domande nuove sono obbligatorie: le bozze già aperte vanno completate.
- **Dichiarazione di conflitto di interessi** (`pacchetto/aura_dichiarazioni`, 2026.12-2): testo vigente dell'art. 16 del codice.
- Checklist dell'affidamento di lavori: penali secondo l'art. 126 dopo il correttivo.
- **Capoversi «da verificare»**: campo facoltativo `verifica` del capoverso (nota breve). In bozza e nei file ODT e Word il testo è in
  giallo finché chi compila non lo cambia o preme «Verificato»; mai nel PDF. Si imposta anche in Configurazione → Modelli.
- **Oggetto compatto** (nome della cartella): ammesso anche il carattere «_», per separare le parole.
- Nessuna migrazione; ricostruzione di frontend, api e worker. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-22_modelli_da_verificare.md`.

## 22/12/2026 – Modulo del RUP: correzioni dalle prove

- **Importi dal preventivo**: caricato il preventivo, `POST /contratti/proposte/<id>/compila-importi` compila i campi ancora
  vuoti (con `sostituisci` anche gli altri) dal modello linguistico o, se non risponde, dalle parole del testo
  (`importi_dal_testo`, `compila_importi`). La sezione Preventivi è subito dopo DEC/DL.
- **Date** con tre caselle a discesa; `data_completamento` è la data entro cui eseguire le prestazioni (opzioni escluse),
  `data_opzione` la scadenza con le opzioni, successiva (durata totale).
- **DEC/DL** in rosso finché mancano; **CUP** facoltativo anche con Stato o Regione; **IVA** 4, 5, 10 o 22% (predefinita 22)
  per tutte le nature; **oneri e manodopera** obbligatori per lavori, servizi e forniture con posa (mai zero), assenti negli altri casi.
- **Sconto da offerta a PU** (`sconto_tipo` `offerta_pu`, `importo_offerto`): il totale offerto comprende gli oneri se li comprende la base d'asta, sempre senza IVA. L'importo del preventivo non si reinserisce: la
  congruità è sull'importo contrattuale calcolato.
- **CPV proposto dal RUP** (`cpv_rup`, obbligatorio): l'amministrativo lo conferma o lo cambia. Le proposte lessicali compaiono
  subito (`rapido`), quelle affinate dal modello con un pulsante; tempo massimo di 45 secondi per il modello (CPV e CCNL).
- **Oggetto completo** del RUP fino a 2000 caratteri; l'amministrativo lo rivede e cambia, se serve, l'oggetto compatto.
- **Respinto**: il motivo è obbligatorio (prima, se era troppo corto, il pulsante non faceva nulla e non lo diceva); e-mail
  all'indirizzo del modulo e a quello attuale del RUP; in rosso e in cima all'elenco del RUP.
- Campi in sola lettura con un grigio più leggibile.
- **«Aggiorna ora» (Archivi → Argomenti)**: `dettagli.avanzamento` del giro (passo, voci fatte e totali, atto o pagina in corso,
  esiti, inizio del passo), scritto ogni 10 secondi; la pagina mostra barra, contatore e tempo che manca, anche con il giro in coda.
- **Pacchetti**: le checklist mancanti si segnalano solo importando modelli, specificità o checklist, non i soli elenchi normativi.
- Migrazione **0139**. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-22_modulo_rup_correzioni.md`.

## 22/12/2026 – Assistente specialistico: Urbanistica, Fisco, sottoargomenti e normativa di tutte le regioni

- **Due argomenti nuovi**: Urbanistica (governo del territorio, titoli edilizi, vincoli) e Fisco (IVA, tributi e catasto
  per le opere e gli immobili dell'ente, agevolazioni e incentivi).
- **Elenchi 2026.12.7**: da circa 2.100 a 6.789 voci, con gli elenchi di tutte le 19 regioni e delle 2 province autonome
  (prima solo l'Emilia-Romagna) e gli atti europei su prodotti e classificazioni (CPD/CPR ed Euroclassi, ecodesign ed
  etichettatura energetica, marcatura CE degli impianti). Censimento con verifica indipendente di estremi, vigenza e
  indirizzi; ciò che nessuna fonte ufficiale conferma resta «da verificare» o ha l'etichetta `vigenza_non_certificata`.
- **Testi europei**: EUR-Lex risponde ai programmi con una pagina vuota (codice 202), quindi i testi mancavano; ora si
  leggono da CELLAR, nell'ultima versione consolidata.
- **Decreti senza numero**: dai collegamenti della Gazzetta Ufficiale si leggeva solo la cornice della pagina; ora si
  leggono articoli e allegati (Serie generale e 3a Serie speciale «Regioni»), nel testo originario.
- **Sorveglianza notturna**: 293 pagine ufficiali di Stato e regioni provate una per una; alla prima lettura le nuove fanno
  solo da riferimento (`solo_novita`). Nuovo raccoglitore `eurlex_novita`: atti dell'Unione che attuano, modificano o
  abrogano quelli in elenco.
- **Rispetto dei siti**: robots.txt letto prima di ogni scaricamento (divieti, pausa, orario); i testi presi da un indirizzo
  si rileggono ogni 7 giorni a scaglioni (`SPECIALISTICA_GIORNI_INDIRIZZI`), non tutti ogni notte.
- Leggi con lo stesso numero di regioni diverse non si confondono più nel raccoglitore `portali`; certificati intermedi
  che alcuni siti regionali non inviano (`ca_intermedi.pem`), con la verifica TLS sempre attiva.
- **Riscontro con Reteambiente**: dalle pagine salvate dall'utente si sono letti solo tipo, data e numero degli atti; 430 voci
  in più, con titolo, indirizzo e (per gli atti su Normattiva) vigenza presi dalle fonti ufficiali.
- **Sottoargomenti** (migrazione **0138**, `spec_argomenti.sottoargomenti`): da 11 a 15 per argomento, in
  `specialistica/argomenti.yaml`. Nell'Assistente si sceglie la parte dell'argomento o «Tutto l'argomento»; la ricerca
  mette prima le sue fonti e le norme di base, poi il resto. Le fonti si riconoscono da parole di titolo, etichette e
  cartelle di TecnoDB: vale anche per le novità notturne. `sottoargomento` in `/assistente/messaggi`, `/assistente/azioni`
  e negli strumenti MCP `cerca_fonti` e `fonti_argomento`.
- «TecnoDB» si scrive senza H ovunque (`deploy/manutenzione/inventario_tecnodb.py`).
- Istruzioni: `deploy/datitec/aggiornamenti/2026-12-22_normativa_regioni.md`.

## 22/12/2026 – Modulo del RUP (suggerimenti, oneri in %, controllo degli importi) e percorso degli ambiti

- **Suggerimenti dall'anagrafica** in Nuovi affidamenti: DL, CSE e DEC (`GET /contratti/proposte/persone`, ora con `dec`,
  `email`, tutti i professionisti di Operatori e i RUP) e operatore economico (`GET /contratti/proposte/operatori` con
  `categoria` ed `esatto`: prima chi ha contratti nella categoria). E-mail, partita IVA e codice fiscale completi
  recuperano gli altri dati.
- **Oneri della sicurezza in % o in euro, esclusi o inclusi** nell'importo a base d'asta (migrazione **0136**:
  `oneri_sicurezza_tipo`, `oneri_sicurezza_percentuale`, `oneri_inclusi`). La percentuale è riferita all'importo
  ribassabile: in aggiunta con «esclusi», a scorporo con «inclusi» (5% → importo × 100/105); sconto e contratto usano
  l'importo ribassabile. Oneri, sconto e manodopera predefiniti in %; percentuali con la virgola accettate; motivazione
  su quattro righe.
- **Controllo degli importi**: un modulo o un preventivo senza importi non risulta più «coerente»; dice che cosa manca e
  quali importi ha individuato; si rifà a ogni «Salva»; di un preventivo lungo il modello legge l'inizio e le righe con
  gli importi, non solo le prime pagine.
- **Allegati apribili**: clic per vederli in una scheda del browser, «Scarica» per aprirli con il programma del computer.
- **Patrimonio → Ambiti**: `percorso_manutenzione`, cartella dei documenti della manutenzione (migrazione **0137**; più
  ambiti possono avere la stessa). Istruzioni: `2026-12-22_modulo_rup_ambiti.md`.

## 22/12/2026 – Contratti pubblici da ANAC: copia locale, server MCP e confronto

- **Migrazione 0135** (`deploy/k8s/sql/0135_anac.sql`): tabelle `anac_impostazioni`, `anac_file`, `anac_cig`,
  `anac_schede`; la voce «Contratti pubblici (ANAC)» dei server MCP passa da un progetto esterno senza licenza al
  servizio di AURA `mcp-anac` (un indirizzo scritto a mano resta).
- **Copia locale** (`common/anac/`, `worker/src/anac.py`): CIG, SmartCIG e schede dell'ente dagli open data. Primo
  scaricamento con «Aggiorna ora», poi solo i file nuovi, di notte; ripresa dopo un'interruzione.
- **`mcp-anac`**: ricerca, scheda e verifica di un CIG (anche in linea), confronto con i contratti di AURA, contratti di
  un operatore, schede mancanti. Immagine, profilo `mcp`, CI.
- **Popola da banche dati → Contratti e Operatori** dalla copia: tutti gli anni, dati mancanti e valori diversi separati,
  una spunta per ogni sovrascrittura; nella tabella `cig` si completano numero di gara, ID appalto, CPV e importi.
- **Corretto**: lo scaricamento di un anno non funzionava per l'anno in corso (`cig-<anno>` nasce ad anno finito) e
  accettava come file le pagine di rifiuto del portale.
- **Crediti**: riconoscimento a MikeOSS (open-legal-products, AGPL-3.0) in fondo ad Amministrazione e in Informazioni e licenza,
  come atti-pa e visura-api; anche in NOTICE, README e sito.
- Test: common `test_anac`, api `test_anac_api`, worker `test_anac_worker`, `mcp-anac/tests`, Flutter `anac_test`.
  Istruzioni: `deploy/datitec/aggiornamenti/2026-12-22_mcp_anac.md`. Progetto: `progettazione/aura_anac.md`.

## 22/12/2026 – Correzione: «Errore interno del server» in Nuovi affidamenti

- `api/src/routers/proposte.py`: il RUP collegato si cerca leggendo solo le colonne che la tabella `rup` ha davvero
  (prima tutte quelle del modello, anche le facoltative: errore 500 all'apertura della pagina). Test con la tabella
  `rup` senza le colonne facoltative. Nessuna migrazione. Istruzioni: `2026-12-22_nuovi_affidamenti_errore.md`.

## 22/12/2026 – Modelli Excel

- **Modelli con il blocco `foglio`** (`common/foglio.py`, [progettazione/aura_modelli_excel.md](progettazione/aura_modelli_excel.md)):
  l'atto si scarica e si salva in xlsx, ods, PDF e PDF/A; le formule restano nel file, con i risultati già calcolati.
- Tipo di campo **percentuale**; `oggetto_contratto` e `operatore_denominazione` compilati dal contratto.
- Converter: fogli di calcolo aperti con le impostazioni italiane (numeri e date).
- `deploy/manutenzione/foglio_modello.py`: estrae o sostituisce il file Excel di un modello. Nessuna migrazione.

## 22/12/2026 – Catasto dell'ente dall'Agenzia e Identifica in tre schede

- Correzione (build del frontend su datitec fermo su `telefono_test`): il `TabController` di Identifica si crea in
  `initState` invece che pigro (letto la prima volta in `dispose`). Istruzioni: `2026-12-22_identifica_correzione_build.md`.

- **Migrazione 0133** (`deploy/k8s/sql/0133_catasto_ente.sql`): `catasto` con i dati della visura (tipo_catasto,
  belfiore, sezione, classe, consistenza, rendita, qualità, superficie e redditi dei terreni, indirizzo, piano,
  graffati, dati_agenzia JSON), `associata`, `sede_proposta_id`/`proposta_motivo`, `agenzia_visto_il`, `rif_particella`;
  `sede_id` facoltativa (solo unità fuori dai comuni dell'ente); tabelle `catasto_fogli`, `catasto_particelle`,
  `catasto_ricerche`. Colonne facoltative nei modelli (`catasto_ente_0133`).
- **Popolamento** (`common/patrimonio/catasto_agenzia.py`, `POST /patrimonio/catasto/popola`, opzione `popola` di
  `POST /visure/lavori/elenco_ente`): tutte le unità dell'elenco dell'ente; già presenti → aggiornate (sede invariata);
  nuove → sede di ambito NXXX del comune (creata se manca, decisione dell'utente del 22/12/2026), `associata` = 0, sede
  proposta; idempotente. Il confronto dell'elenco tiene le unità sulla sede di ambito fra quelle «da abbinare».
- **Forme delle particelle** (`common/patrimonio/catasto_ricerca.py`): il WFS dell'Agenzia non accetta il filtro per
  riferimento (500) e restituisce vuoto sui riquadri grandi; si leggono i fogli (CadastralZoning) a tessere di 0,04°
  sul riquadro del comune (`common/patrimonio/dati/riquadri_comuni.json`, da `deploy/manutenzione/genera_riquadri_comuni.py`
  sui confini ISTAT già nell'app; anche provincia e regione per i filtri) e poi le particelle di ogni foglio a pagine;
  ripetizione automatica su «Richiesta non valida». Di notte nel worker (dopo i contorni, stessa finestra), su
  richiesta con `POST /patrimonio/catasto/ricerca` (loop persistente dell'API). Proposta della sede dalla posizione
  (punto nella particella o entro 30 m).
- **API di Identifica** (`api/src/routers/patrimonio_catasto.py`): `GET /identifica/dati`, `/forme`, `/controlli`;
  `POST /identifica/associa` (particella nel contorno della sede, documenti copiati nella cartella della sede),
  `/dissocia`, `GET|POST /identifica/nuova_sede`, `GET|POST /identifica/documento/<id>` (planimetria o mappa
  dall'archivio, o chiesta al portale con un lavoro «catasto_ente» del canale personale), `POST
  /visure/lavori/catasto_ente` (planimetrie e mappe che mancano). I lavori «catasto_ente» archiviano nelle cartelle
  delle sedi.
- **App**: Identifica in tre schede (`identifica_schede.dart`): Mappa (livello del catasto in `aura_identifica.js`:
  `id_catasto`, `id_vola`, clic → `id_catasto_clic`, Ctrl per il WFS), Tabelle, Controlli; filtri per tipo, possesso,
  regione, provincia, ambito, comune; scheda della particella; nuova sede; PDF in una finestra separata
  (`apriFinestra`). Visure → Scarica: «e popola il Catasto», «Popola il Catasto da questo elenco», «Scarica planimetrie
  e mappe che mancano». Visure → Accedi: spiegazione della Consultazione personale corretta.
- Test: common `test_catasto_ente`, api `test_08_catasto_ente_e_identifica`, Flutter `identifica_schede_test`.
  Istruzioni: `deploy/datitec/aggiornamenti/2026-12-22_identifica_catasto.md`.

## 21/12/2026 (sera) – Visure: elenco degli immobili dell'ente e confronto con il Catasto

- **Accesso come incaricato dell'ente** (l'ente non usa SISTER: SPID personale, «Cambia utenza» → utenza dell'ente):
  visure-sister riconosce «Stai operando per conto di NOME CF» / «Utenza di lavoro: NOME CF» (`per_conto_di` nella
  sessione); l'API lo passa all'app solo come `{nome, ente}` (ente = codice fiscale del Profilo dell'ente o di
  `PATRIMONIO_CF_ENTE`), mai il codice fiscale; barra della sessione «per conto di …».
- **Tutte le denominazioni dell'ente**: l'ente compare nella pagina degli omonimi con più nomi (stesso codice
  fiscale, denominazioni di uffici diversi), ognuno con le sue province: l'elenco percorre tutto l'albero denominazione ×
  provincia (prima solo la prima denominazione); lo stesso immobile sotto più nomi è un elemento con `soggetti`; anche la
  ricerca dell'immobile per i documenti passa per tutte le denominazioni.
- **Lavoro «solo elenco»** (`{"elementi": "tutti", "solo_elenco": true}`, canale personale): tutti gli immobili con le
  colonne visibili della riga, avviso se l'elenco sembra diviso in pagine, ricognizione dei comandi della visura sul
  primo fabbricato (c'è l'XML?).
- **`POST /visure/lavori/elenco_ente`** e **`GET /visure/elenco_ente`**: confronto con il Catasto di AURA
  (`common/patrimonio/elenco_ente.py`): abbinati; da abbinare con la sede proposta (stessa particella, altrimenti
  indirizzo simile di una sede o di un padiglione dello stesso comune); solo in AURA. JSON e CSV in
  `visure/_elenco_ente`. App: pannello in Visure → Scarica.
- Visure → Accedi: la spiegazione del canale «Consultazione personale» dice come si entra per conto dell'ente
  (SPID o CIE, «Cambia utenza» → utenza dell'ente); guida allineata.
- **Elenco dell'ente corretto (21/12 sera, dal primo giro vero: 1138 invece di ~820)**: `RE_PERSONALE_IMMOBILE` accetta
  l'apostrofo nel valore (comune «FORLI'», 43 righe perse); il 7° campo di `setHiddenFields` per i terreni è un numero
  che non è la sezione (`codice_portale`); `elenco_ente.unisci_elenchi` riconosce la stessa unità per gradi
  (identificativo senza zeri iniziali, senza sezione se unico, identificativi graffati della visura) e prende la sezione
  della visura. Avanzamento della lettura nel messaggio del lavoro (denominazione, provincia, visura per soggetto);
  «Scarica tutti i miei immobili» nascosto per conto dell'ente; scheda Scarica in due colonne da 1100 px (sinistra elenco
  dell'ente, scarico ed esiti; destra sedi e documenti). Istruzioni: `deploy/datitec/aggiornamenti/2026-12-21_visure_elenco_correzioni.md`.
- **Visure per soggetto**: con l'elenco (`"visure_soggetto": "sintetica"`, predefinito nell'API) la visura sintetica per
  soggetto di ogni denominazione × provincia (pulsanti della pagina delle province, pronta subito su CheckRichiesta);
  l'API le legge con il nuovo lettore `common/patrimonio/visura_soggetto.py` (unità di fabbricati e terreni con
  classamento, consistenza, superfici, rendite e redditi, indirizzo e piani, dati derivanti, annotazioni, titolarità e
  quota; controllo con i totali dichiarati; dati delle persone fisiche scartati), le unisce all'elenco
  (`elenco_ente.unisci_elenchi`), segnala le **differenze** di categoria e superficie con il Catasto di AURA e salva il
  **PDF unico** con un segnalibro per visura (`…_visure_per_soggetto.pdf`).
- Ricognizione del portale (21/12/2026, accesso da incaricato): denominazioni con un pulsante «Ricerca» ciascuna
  (`add_omonimoSel`), «Seleziona» distinto da «Ispezione Ipotecaria», foglio «RA/46» = sezione/foglio, totale delle
  righe in `#elencImmobTot` (nessuna paginazione), Archivio richieste con pulsanti «Apri» (le mappe dei terreni ci
  arrivano dopo ~45 s), nessun XML. Selettori corretti in `portale.py`.
- Test: visure-sister `test_personale_solo_elenco_per_conto_di`, `test_personale_tutte_le_denominazioni`, api
  `test_06_elenco_ente`, `test_07_elenco_ente_con_visure_per_soggetto`, common `test_elenco_ente`,
  `test_visura_soggetto`, Flutter visure_test. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-21_visure_elenco_ente.md`.

## 21/12/2026 (sera) – Visure: caselle a discesa nella pagina remota

- **visure-sister**: il browser senza finestra disegna l'elenco di un `<select>` in una finestrella che lo screencast
  non mostra, quindi dall'app la casella non si apriva (es. «Cambia utenza di lavoro → Scegli» dell'area riservata).
  `src/tendine.py`: script aggiunto a ogni documento del contesto (`add_init_script`, anche nei riquadri) che al clic
  apre un elenco disegnato nella pagina (shadow DOM; gruppi, voci disabilitate, sopra o sotto la casella secondo lo
  spazio); clic sulla voce = scelta con gli eventi `input` e `change`; Esc, clic fuori o scorrimento della pagina lo
  chiudono. Le scelte automatiche dei flussi (`select_option`) non cambiano. Test `tests/test_tendine.py` (portale
  finto con una seconda convenzione). Istruzioni: `deploy/datitec/aggiornamenti/2026-12-21_visure_tendine.md`.

## 21/12/2026 – Prev. incendi; Manutenzione → Padiglioni; permessi per singolo utente; doppio clic verso l'ospedale

- **Voce «Prev. incendi»** (`prevenzione_incendi`, fra Manutenzione ed Energia; schede Sedi, Attività soggette,
  Scadenze, Squadra antincendio, Elenco DPR 151; i gruppi la ricevono col permesso che avevano su Manutenzione):
  - archivio `pi_attivita` dell'Allegato I del D.P.R. 151/2011 (172 sottoclassi N.s.C, testo dell'Allegato da
    Normattiva, `rinnovo_anni` 5 o 10 per 6, 7, 8, 64, 71, 72, 77); `in_evidenza` modificabile: le attività in
    evidenza si **ripetono** in cima ai selettori con ★ (`tabelle.in_evidenza_prima`), all'inizio 68, 5, 49, 74,
    34, 71, 72, 75 in quest'ordine; l'elenco resta nell'ordine dell'Allegato;
  - `sedi_attivita_pi` (sede, padiglione facoltativo, una sola attività attiva per numero nella sede, SCIA/DIA/CPI,
    riferimenti, data SCIA, ultimo e prossimo rinnovo calcolato) e `pi_pratiche` (storico con sottoclasse e
    categoria di allora; la pratica più recente aggiorna l'attività): regole in `common/prevenzione_incendi/attivita.py`,
    nella griglia di Patrimonio;
  - `/api/v1/prevenzione-incendi`: riepilogo della sede (squadra antincendio D.M. 19/3/2015 Titolo V, con le scale
    protette 0 fino a 24 m, 0,3 fino a 32 m, 1 oltre; classi H e P della RTV V.11; Comando VVF dalla provincia;
    posti letto proposti da SISEPS), scadenze, fasi del piano di adeguamento (`pi_fasi_2015`: 24/4/2027 e 24/4/2029,
    L. 152/2026), calcolo di prova;
  - worker: ogni lunedì dalle 7 l'e-mail dei rinnovi entro `PI_SCADENZE_GIORNI` (180) ai destinatari del nuovo tipo
    «Scadenze antincendio» (ripiego: gruppo Tecnici).
- **Sedi**: `altezza_ai`, `quota_min_piani`, `max_comparto`, `irai_full`, `scale_protette`, `posti_letto`, `num_pos`
  (numero di posizione nel registro del Comando provinciale VVF), `pi_regola_tecnica`, `pi_piano_2015`,
  `pi_fase_2015`, `pi_cartella` (facoltative, vuote).
- **Manutenzione** con le schede Sedi (edifici e mappa) e **Padiglioni** (sedi con almeno due padiglioni a sinistra,
  filtro `piu_padiglioni`; padiglioni della sede scelta a destra).
- **Amministrazione → Gruppi → Singoli utenti**: per ogni utente e scheda «Da gruppo» (predefinito) o Usa, Mostra,
  Inattivo, che prevalgono sul gruppo (`utente_voci`, `GET/PUT /amministrazione/utenti/<id>/voci`, audit
  PERMESSI_PERSONALI; niente nel gruppo Admin).
- **Mappa**: il doppio clic a zoom sovracomunale (sotto 11) va all'ospedale più vicino (`ZOOM_SOVRACOMUNALE`).
- **Assistente specialistico, antincendio** (elenco 2026.12.5): 1.141 norme, circolari, lettere circolari e
  chiarimenti di prevenzione incendi pertinenti alle aziende sanitarie, censiti su due siti specializzati e confrontati
  per estremi (etichetta `censimento_2026_12`; vigenza da verificare dove non controllata); CELEX degli atti UE.
- Migrazione **0132** (rieseguibile). Test: common test_prevenzione_incendi, test_gruppi_voci, test_patrimonio; api
  test_prevenzione_incendi_api e permessi personali; worker test_prevenzione_incendi_worker; Flutter
  prevenzione_incendi_test e home_shell_test. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-21_prevenzione_incendi.md`.
  Sito: Guida (Prev. incendi nuova, Manutenzione, Amministrazione, Patrimonio), Novità, Installazione, deck.

## 21/12/2026 – Dichiarazione unica di conflitto di interessi; Aggiungi contratto attivo

- **Modello unico `AURA_DICH_CONFLITTO`** (pacchetto `pacchetto/aura_dichiarazioni`, che contiene solo questo
  modello; tipologia nuova DICHIARAZIONE): riunisce le dichiarazioni dell'ufficio per i dipendenti (RUP, DEC, DL,
  CSE: CIG/CUP, struttura di servizio, art. 35-bis D.Lgs. 165/2001, art. 7 D.P.R. 62/2013) e per i professionisti
  esterni (DEC, DL, CSE: albo, atto di incarico, codice di comportamento, artt. 2 e 7 D.P.R. 62/2013). Domande: ruoli
  (più ruoli = una dichiarazione), esterno (nascosta se c'è il RUP), forma. Allegati: note *, **, ***, art. 16
  D.Lgs. 36/2023, elenco aggiornato degli articoli vigenti del Capo I, Titolo II, Libro II c.p. (art. 314-bis; art.
  323 abrogato dalla L. 114/2024; abrogati 315, 324, 327, 330, 332, 333). Il modello ha solo segnaposto.
- **Nuovi affidamenti → Crea contratto**: in `01_Istruttoria` una dichiarazione per **persona** dal modello
  (`common/contratti/dichiarazioni.py`): RUP sempre dipendente, DEC o DL, CSE (lavori), unione dei ruoli per e-mail o
  nome (senza titoli); dati veri nei file creati da AURA: dipendenti dall'anagrafica dei RUP (titolo e nome, luogo e
  data di nascita, codice fiscale decifrati, struttura, forma), esterni da Operatori (codice fiscale, ordine, numero
  di iscrizione); il resto «……» e un avviso. File `01_DichiarazioneConflitto<RUOLI>_<codice>.odt` (es. RUP-DEC),
  composti con le regole del modello e la carta intestata, senza IA. Senza il modello nel database resta il vecchio
  segnaposto (`moduli_avvio.py`) con l'avviso «importa il pacchetto».
- **Modulo RUP**: `dec_esterno` e `cse_esterno` (Dipendente / Professionista esterno), obbligatori per «Invia» con il
  nome indicato; scegliere un professionista proposto lo segna esterno. Migrazione **0131** (colonne nuove,
  rieseguibile). Riepilogo del modulo con «(dipendente)» / «(professionista esterno)».
- **Atti → Crea atto** con il modello e un contratto: oggetto, CIG, CUP e dati del RUP del contratto già compilati,
  ruolo RUP e forma (`bozze._precompila_dichiarazione`).
- **Contratti → «Aggiungi contratto» attivo** (`aggiungi_contratto.dart`): accordi quadro, contratti applicativi
  (con l'accordo quadro), gare, global service, utenze; niente AD (nasce dal modulo RUP). `POST /contratti`: oggetto
  compatto proposto dall'oggetto esteso se manca; `?cartella=1` crea la cartella con 01_Istruttoria (`cartella`,
  `avvisi` nella risposta).
- Test: common test_dichiarazioni (6) e test_proposte_contratti, api test_proposte_api (dichiarazioni con anagrafica
  e Operatori, dichiarazione libera da Atti, Aggiungi contratto con cartella), Flutter aggiungi_contratto_test e
  nuovi_affidamenti_test. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-21_dichiarazioni_aggiungi_contratto.md`.
  Sito: Guida (Contratti, Atti), Manuale, file per gli LLM, Novità, schermate dell'elenco dei contratti.

## 20/12/2026 – Registro IA a sei mesi; aggiornamento notturno delle norme su datitec

- **Registro IA**: conservazione predefinita **184 giorni (sei mesi)** al posto di 90
  (`common/registro_ia.CONSERVAZIONE_PREDEFINITA`), il minimo che l'AI Act (regolamento UE 2024/1689, art. 26
  par. 6) chiede per i log dei sistemi ad alto rischio. Sotto i sei mesi Amministrazione → Registro IA →
  Conservazione mostra un avviso (come già per 0 = mai). Gli enti che avevano scelto un valore lo tengono; chi usa i
  predefiniti passa da solo a sei mesi. Nessuna migrazione.
- **datitec, `normattiva-sync` ogni notte alle 03:30**: in `deploy/docker/compose.datitec.yml` il servizio non è più
  solo nel profilo `job`: parte con gli altri e usa `deploy/docker/pianifica.py` come il compose di produzione
  (ora italiana, `restart: unless-stopped`). Prima su datitec le norme e gli avvisi normativi si aggiornavano solo con
  Archivi → Aggiornamenti → Normattiva → «Aggiorna ora». Esecuzione a mano: `docker compose run --rm normattiva-sync
  python /app`.
- Istruzioni: `deploy/datitec/aggiornamenti/2026-12-20_registro_ia_normattiva.md`. Sito: Guida (Amministrazione →
  Registro IA), Assistente AI, AURA per i servizi IT, Novità.

## 20/12/2026 – RAG degli archivi come server MCP collegabile

«Integra con il RAG» cerca anche negli **archivi permanenti** dell'ente (atti, contratti, normativa, documentazione
tecnica), non solo nei documenti caricati nella conversazione. AURA non lega l'assistente alle API di un RAG: lo
collega con un **contratto di strumenti MCP** di sola lettura, così si può usare il RAG di francesco74 o un RAG di
terze parti. Progetto: `progettazione/aura_rag_mcp.md`. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-20_rag_mcp.md`.

- **Contratto** (`common/rag_archivi/contratto.py`, versione 1): `descrivi`, `elenca_archivi`, `cerca_passaggi`,
  `elenca_documenti`, `testo_documento`; passaggi con archivio, documento, sezione, testo, punteggio e dati di
  catalogo; il RAG cerca, non genera.
- **Servizio `mcp-rag`** (profilo `mcp`, `http://mcp-rag:8000/mcp`, nessuna porta sull'host): ponte tra il contratto e
  il RAG, con gli adattatori `francesco74` (API `/external/v1` del RAG) e `memoria` (prova). Indirizzo e chiave del
  RAG da **Amministrazione → Collegamento al RAG** (riletti ogni minuto) o da `RAG_MCP_URL`/`RAG_MCP_CHIAVE_RAG`;
  archivi ammessi con `RAG_MCP_ARCHIVI`; chiave d'accesso facoltativa `RAG_MCP_CHIAVE`. Immagine
  `aura-mcp-rag` nei compose (radice, produzione, datitec, rete del RAG), nel workflow delle immagini e nella CI.
- **Archivi → Server MCP → «RAG degli archivi»** (migrazione **0105**, codice `rag`, interno, nasce disattivata).
  Altri RAG con lo stesso contratto: codice `rag-<nome>`, «esterno» se fuori dall'ente.
- **Assistente**: con «Integra con il RAG» i passaggi degli archivi entrano dopo quelli dei documenti caricati, con
  l'etichetta [R] nello specialistico (`contesto.passaggi_rag_topic`) e con `origine: "archivio"` nelle fonti
  dell'assistente generale; citazioni verificate sui passaggi; controllo delle uscite e strumenti di sola lettura
  (A5) come per gli altri server; un server che non risponde o serve un altro ente dà un avviso. `GET
  /api/v1/assistente` dice `rag_archivi`; l'app abilita la casella anche senza documenti caricabili. Impostazioni
  `RAG_MCP_TIMEOUT` e `RAG_MCP_PASSAGGI`.
- **Limite**: il RAG di francesco74 (v4.1) non ha ancora la ricerca nei topic per i sistemi esterni; finché non c'è,
  l'assistente lo dice nella risposta. L'API da proporre al progetto RAG è in `progettazione/rag_proposta_api.md`
  (ricerca nei topic, `/info`, poi caricamento e filtri per utente).
- **Nuovi affidamenti, destinatari delle e-mail:** gli **Attivatori** (Amministrazione → Gruppi → Destinatari delle
  e-mail) si scelgono **solo fra gli utenti attivi del gruppo Amministrativi** (l'elenco mostrava tutti gli utenti):
  `TipoEmail.solo_gruppo`, l'API dà i `candidati` e rifiuta gli altri (422); una scelta di prima fuori dal gruppo non
  riceve più (se non resta nessuno, ricevono tutti gli Amministrativi). Istruzioni dei Nuovi affidamenti: B.17 con
  httpx e lo User-Agent di AURA (con urllib il CNEL risponde 403).
- App: «Integra con il RAG» manda la richiesta anche quando ci sono solo i documenti della cartella NORMATIVA
  dell'argomento (prima la casella si spuntava ma la scelta non partiva senza il Collegamento al RAG).

## 20/12/2026 – Contratti → Nuovi affidamenti: modulo RUP e attivazione dei contratti

La gestione dei contratti parte dal modulo RUP degli affidamenti diretti (finora un Word dell'ufficio). Riprende il ramo
`aura/contratti-proposte` del 10-11/12 (mai installato) sopra la versione attuale. Istruzioni:
`deploy/datitec/aggiornamenti/2026-12-20_nuovi_affidamenti.md`.

- **Contratti → Nuovi affidamenti** (`nuovi_affidamenti.dart`, API `/api/v1/contratti/proposte`, regole in
  `common/contratti/proposte.py`): il RUP (solo chi è nella tabella `rup`) tiene più affidamenti in parallelo; la scheda
  mostra solo i campi della natura della prestazione, ricavata dalla categoria (L lavori, S servizi, I/E/O incarichi
  professionali, F «con posa?», R/A/P natura a scelta; le **utenze (U) non passano dal modulo**: non si possono
  scegliere, quelle esistenti non cambiano): DL e CSE per i lavori, con l'**autocompletamento** dei professionisti che
  hanno un incarico in corso da DL o CSE (affidatari di contratti I/E o operatori «professionista» con il ruolo attivo
  in `ruoli`; `GET /proposte/persone?ruolo=dl|cse`; la casella resta testo libero), DEC per il resto,
  categorie OG/OS a scelta multipla (OG1, OG11, OS28, OS30 in cima), tipo di intervento, oggetto, CUP, motivazione (al
  massimo 1000 caratteri), finanziamento Stato/Regione/Azienda (predefinito Azienda), opzioni con la data di fine
  dell'affidamento e quella, successiva, per attivarle; sicurezza con le scelte ammesse per natura e i loro avvisi;
  importi calcolati (valore complessivo, sconto in € o %, importo contrattuale, manodopera in € o %, IVA per i lavori)
  e **soglia di 150.000 €** opzioni comprese; più preventivi; operatore economico e dichiarazioni del RUP. **Salva**
  sempre; **Invia** solo se completo (campi in rosso e schermata «Da completare»), con e-mail agli Attivatori.
- **Preventivi allegati** (PDF o immagini, anche più d'uno): nell'archivio dell'app finché il contratto non esiste, poi
  nella fase 01_Istruttoria della sua cartella. **Controllo assistito degli importi** modulo ↔ preventivo (testo del PDF,
  e il modello linguistico se configurato): solo avvisi.
- **Attivatori** (permesso «Presa in carico», senza scheda propria): nella stessa pagina gli affidamenti inviati; prendi
  in carico, assegna a collega, respingi con il motivo, **titolo** con l'avviso dei titoli simili (contratti e
  affidamenti, con il punteggio), **CPV** principale e **secondari** (aggiunti uno alla volta con lo stesso dialogo,
  che si riapre sull'albero posizionato sull'ultimo codice scelto) e **CCNL** (li sceglie solo l'attivatore, con le
  proposte di AURA), **Crea contratto** (tipo AD, **fase sempre istruttoria**, anche per gli incarichi I/E, che ora
  ammettono la fase istruttoria; sigla dell'assegnatario, CUP collegati, dati del modulo nel contratto, cartella con
  riepilogo del modulo, dichiarazioni di conflitto di interessi e preventivi; elenco di quello che manca se non si
  può).
- **Amministrazione → Gruppi → Destinatari delle e-mail** (`common/destinatari_email.py`): per ogni tipo di e-mail di
  AURA gli utenti che la ricevono; primo tipo «Attivatori» (senza scelte, il gruppo Amministrativi), con la sigla per i
  contratti di ciascuno.
- **CIG e CUP** del contratto in tabelle proprie (più CIG e più CUP per contratto, uno principale), scheda «CIG e CUP»,
  ricerca anche sui CIG non principali; colonne nuove del contratto (natura, CPV, CCNL, CSE, sicurezza, manodopera, IVA,
  data delle opzioni, oggetto del RUP ed esteso…).
- **Migrazioni 0120** (colonne di `contratti`, `cig`, `cup`, `contratti_cup`, via `contratti_aura`), **0121**
  (`proposte_contratto`, `proposte_allegati`, `users.sigla_contratti`, permessi) e **0122** (`email_destinatari`).
## 20/12/2026 – Contratti: CCNL dall'Archivio del CNEL e proposte di AURA per gli affidamenti

Il CCNL degli affidamenti diretti lo sceglie l'**attivatore** (ufficio amministrativo) sulle proposte di AURA, come il
CPV. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-20_nuovi_affidamenti.md`. Migrazione **0130**.

- **Fonte ufficiale**: Archivio nazionale dei contratti collettivi del **CNEL** (art. 17 l. 936/1986), codice
  alfanumerico unico (art. 16-quater d.l. 76/2020, lo stesso di UniEmens). Tre file Excel pubblici, aggiornati ogni
  mese: riepilogo di tutti i codici (stato vigente/confluito/cessato, firmatari, confederazioni), CCNL di settore
  vigenti o ultrattivi (scadenze, datori e dipendenti INPS), informazioni per le stazioni appaltanti (CCNL ↔
  attività ATECO 2025, all. I.01 d.lgs. 36/2023). Tabelle `ccnl_contratti`, `ccnl_ateco`, `ccnl_aggiornamenti`
  (`common/ccnl/modelli.py`); i codici tolti dal CNEL restano con `valido = 0`.
- **Aggiornamento**: il worker scarica i file (nessun controllo anti-robot) subito se l'elenco è vuoto e poi ogni
  `CCNL_AGGIORNA_GIORNI` giorni (7; 0 = spento), dopo un errore riprova fra 12 ore (`worker/src/ccnl.py`);
  **Archivi → Aggiornamenti → Fonti**, riquadro «Contratti collettivi (CNEL)» con «Aggiorna ora» e «Carica file del
  CNEL» (uno, due o tre file, riconosciuti dalle schede); a mano `python -m common.ccnl.aggiornamento --cnel | --file`.
  Le note legali del CNEL ammettono la riproduzione non commerciale con la fonte: i file non sono nel repository,
  solo un **seme** di 35 CCNL di settore (`common/ccnl/dati/seme.yaml`) usato finché la tabella è vuota.
- **Proposte** (`common/ccnl`, `suggerisci(testo, natura, cpv=None, limite=5, sessione=None, *, contesto=None,
  llm=None)`): 1) il CCNL indicato nel preventivo (codice CNEL vicino a «CCNL»/«contratto», o nome dopo «CCNL» con
  le varianti artigianato/PMI/cooperative) per primo; 2) attività dell'appalto → divisioni ATECO dalla natura, dai
  CPV, dalle parole e dalle categorie SOA (`common/ccnl/regole.yaml`) e dalla ricerca nelle descrizioni delle attività
  ATECO collegate dal CNEL; 3) CCNL leader: firmati da CGIL-CISL-UIL (la firma datoriale non conta), «di
  settore», più diffusi, più specifici; 4) per gli **incarichi professionali** (servizi di natura intellettuale) per
  primo il CCNL degli **studi professionali (H442)**, perché gli studi possono avere dipendenti. «Non applicabile»
  (`NA`) non è mai tra le proposte: resta il pulsante del dialogo per i casi particolari. Riordino facoltativo con il modello di AURA
  (sceglie solo fra i candidati; riservatezza, Registro IA funzione «ccnl», prompt `ccnl_sistema`/`ccnl_utente`).
- **API** `/api/v1/ccnl`: `settori`, `elenco`, `cerca`, `/<codice>`, `suggerisci` (voce Contratti, «Mostra»);
  `stato`, `aggiorna`, `importa` (Archivi → Aggiornamenti).
- **Interfaccia**: widget `CampoCcnl` (`ui/contratti/ccnl_scelta.dart`, stesso schema di `CampoCpv`: `valore` =
  codice CNEL o `NA`, `natura`, `onChanged`, `suggerimenti`) con il dialogo Proposte di AURA · Cerca · Per settore;
  client `ui/contratti/ccnl_api.dart`; riquadro `ui/archivi/ccnl_fonte.dart`.
- Test: `common/tests/test_ccnl.py` (con file del CNEL finti, `ccnl_casi.yaml`), `api/tests/test_ccnl_api.py`,
  `worker/tests/test_ccnl_worker.py`, `frontend/src/test/ccnl_scelta_test.dart`; `openpyxl` anche nell'immagine del
  worker; provato su MySQL 8 con i file veri
  del CNEL (1.667 codici, 4.987 collegamenti ATECO, seconda importazione senza modifiche).
## 20/12/2026 – Vocabolario CPV e assistenza di AURA nella scelta del codice

Base per l'impostazione dei contratti dal modulo RUP (gli affidamenti diretti): il codice CPV lo sceglie
l'attivatore (amministrativo) partendo dalle proposte di AURA. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-20_nuovi_affidamenti.md`.

- **Vocabolario** (migrazione **0125**, tabelle nuove `cpv_codici` e `cpv_aggiornamenti`, comuni a tutti gli enti):
  9454 codici del CPV 2008 con cifra di controllo, livello (divisione … sottocategoria), padre, natura della divisione
  (forniture 03-44 e 48, lavori 45, servizi 50-98), descrizioni in tutte le lingue. Seme incluso in AURA
  (`common/cpv/dati/cpv_2008_it.tsv.gz`, elenco pubblico UE in italiano): il worker lo carica da solo se la tabella è
  vuota. I codici tolti da una versione nuova restano, marcati non validi (possono essere già usati).
- **Codici selezionabili** (regola unica in `common/cpv/codici.py`): almeno la categoria (comunicato ANAC del
  9/5/2023), **mai i codici con cifra di controllo «-0»** (non accettati da alcune piattaforme regionali di e-procurement); anche i
  gruppi e le classi senza codici più precisi sotto (es. 50750000-7 manutenzione di ascensori).
- **Aggiornamento dal repository di AURA**: ogni `CPV_AGGIORNA_GIORNI` giorni (30; 0 = spento) e con «Controlla
  ora» (Archivi → Aggiornamenti → Fonti, riquadro «Vocabolario CPV») il worker legge
  `common/cpv/dati/versione.json` dal repository pubblico (`CPV_REPOSITORY_URL`, predefinito il ramo `v1` su
  raw.githubusercontent.com: versione, data, sha256 e numero di codici del seme) e, se il seme pubblicato è più
  nuovo di quello caricato, lo scarica, controlla sha256 e numero di codici e lo importa (colonna `sha256` di
  `cpv_aggiornamenti`). Niente più controllo diretto sull'Ufficio delle pubblicazioni UE: lo SPARQL resta solo per
  chi mantiene il repository (`python -m common.cpv.aggiornamento --sparql` rigenera seme e `versione.json`, senza
  toccare il database). Resta il caricamento del file di TED (XML, Excel, CSV o ZIP) per le altre lingue.
  Verificata la cifra di controllo: pesi 3-7-1 modulo 10, vale per 8922 codici su 9454 (gli altri sono rami
  rinumerati nel 2008): prevale sempre quella della fonte, quella calcolata solo per i codici nuovi.
- **Proposte di AURA** (`common/cpv`: `suggerisci(testo, natura, …)`): 4-5 codici con percorso nell'albero, punteggio,
  motivo e parole trovate. Ricerca lessicale per l'italiano (radici, sinonimi e sigle del settore tecnico sanitario ed
  edile in `common/cpv/sinonimi.yaml`: UTA, DL, CSE, REI, serramenti…), BM25 sulle descrizioni e sui percorsi,
  filtro per natura (i servizi intellettuali privilegiano 71/72/73/79/85), diversificazione nell'albero; con il
  modello di AURA configurato riordino di 30 candidati con il motivo (prompt `cpv_sistema`/`cpv_utente`,
  instradamento della riservatezza, Registro IA funzione «cpv»); senza modello funziona lo stesso. Misura su 45
  oggetti tipici (`common/tests/cpv_casi.yaml`): codice giusto fra i primi 5 in 44 casi su 44 (escluso uno difficile),
  al primo posto in 36.
- **API** `/api/v1/cpv`: `albero`, `cerca`, `/<codice>`, `suggerisci` (Mostra su Contratti o Archivi), `stato`,
  `aggiorna`, `importa` (Usa su Archivi → Aggiornamenti).
- **Interfaccia**: campo `CampoCpv` (`ui/contratti/cpv_scelta.dart`) con il dialogo a tre schede (Proposte di AURA,
  Cerca, Albero), percorso sempre visibile, codici non selezionabili in grigio con il motivo, avviso ANAC se la
  divisione non è della natura della prestazione; riaperto, il dialogo parte dall'albero posizionato sull'ultimo
  codice scelto (ramo aperto, voce evidenziata e visibile); collegato alle proposte di affidamento del modulo RUP.

## 20/12/2026 – Ordini di lavoro al posto degli interventi, assistenti al RUP, Sanità, dati ospedalieri SISEPS

Migrazioni 0114-0117. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-20_odl_assistenti_sanita_siseps.md`.

### Ordini di lavoro (OdL) al posto degli interventi, contabilità per OdL
- Decisione dell'utente: gli OdL ci sono in tutti i contratti tranne gli accordi quadro (che li danno nei contratti
  applicativi) e i servizi professionali (che hanno i ruoli), e sostituiscono gli interventi: la migrazione 0115
  copia gli interventi negli OdL (il codice di prima resta in «Già intervento»); la tabella interventi resta solo in
  lettura e la scheda «Interventi» non c'è più.
- Nome dell'OdL: codice del contratto più numero, «AQ03CA04 OdL 02», «26L05 OdL 01». AURA riconosce le varianti
  (AQ3CA4 OdL 2, AQ03CA04-OdL02, «OdL 4.02» dentro l'accordo quadro, «OdL 02» nel contratto aperto) e segnala i
  riferimenti ambigui invece di indovinare; la ricerca dei contratti capisce i codici senza zeri.
- Contabilità per OdL fuori dai contratti applicativi: sottocartella «OdL NN» in 49_Contab, atti contabili collegati
  all'OdL (Atti → Nuovo atto → «Ordine di lavoro») con SAL e certificati numerati per OdL e i dati dell'OdL già
  compilati (segnaposto `odl_*`), contabilizzato, liquidato e residuo nella scheda. Nei contratti applicativi SAL e
  certificati seguono il contratto. Un OdL con atti collegati non si elimina: si annulla.
- Migrazioni 0114 (colonne nuove di ordini_lavoro e bozze.ordine_id) e 0115 (conversione degli interventi).
  `common/contratti/odl.py`, `contabilita_odl.py`, `progettazione/aura_contratti.md`.

### Contratti → Assistenti (assistenti al RUP)
- Ogni RUP associa a ciascuno dei suoi contratti un assistente al RUP, scelto dall'elenco dei RUP attivi con caselle
  a discesa ricercabili; l'amministratore lo fa su tutti i contratti. Un solo assistente per contratto; la pagina
  mostra anche, in sola lettura, i contratti di cui si è assistenti.
- L'assistente ha sul contratto gli stessi poteri del RUP (I miei atti: vede, apre, modifica, verifica ed elimina
  nelle fasi del RUP); l'audit indica quando agisce come assistente. Riceve anche gli avvisi normativi degli atti
  del contratto (articoli citati cambiati su Normattiva). Segnaposto `rup_*` e Bitrix24 restano del RUP.
- Cambio del RUP: l'assistente resta ma è da confermare; assistente disattivato: associazione ignorata e segnalata;
  cambio e-mail, unione ed eliminazione dei RUP portano con sé le associazioni.
- Colonna «Assistente al RUP» (sola lettura) nell'elenco e nella scheda dei contratti. Migrazione 0116.
  `progettazione/aura_rup.md`.

### Assistente specialistico: argomento «Sanità» (elenchi 2026.12.5)
- Normativa nazionale su strutture sanitarie, ospedali ed edilizia sanitaria (requisiti minimi, D.Lgs. 502/1992,
  D.M. 19/12/2022, DD.MM. 70/2015 e 77/2022, art. 20 L. 67/1988, prevenzione incendi delle strutture sanitarie, gas
  medicinali e dispositivi medici, radioprotezione, sale operatorie, camere iperbariche), anche dalle cartelle di
  TecnoDB.
- Emilia-Romagna, autorizzazione e accreditamento: L.R. 22/2019, requisiti generali (D.G.R. 1314/2024), 23 delibere
  di requisiti specifici, D.G.R. 327/2004 e 1919/2023, accreditamento socio-sanitario; pagine ASSR e del portale
  Salute sorvegliate ogni notte. Nell'elenco regionale «edilizia» la D.G.R. 1943/2017 risulta sostituita.
- Archivio NORMATIVA: `08_Sanità`. Zip `aura-specialistica-2026.12.5.zip`.

### Server MCP «Dati ospedalieri SISEPS» (`mcp-siseps`)
- Posti letto (Anagrafe strutture) e giornate di degenza/dimessi (SDO) dell'azienda dell'ente da ReportER della
  Regione Emilia-Romagna, per presidio, stabilimento (ospedale fisico: es. Riccione e Cattolica separati nello stesso
  presidio), disciplina, distretto e sede di AURA; strumenti elenca_strutture, posti_letto, giornate_degenza,
  stato_aggiornamento. Il dato non si ripartisce mai tra più sedi: gli strumenti lo avvisano.
- Il worker controlla ogni notte se i dati sono variati e li scarica se variati e comunque ogni settimana.
- Archivi → Server MCP → Dati ospedalieri SISEPS: stato della copia, «Aggiorna ora», azienda e anni, abbinamento
  stabilimenti → sedi con proposte di AURA e caselle di ricerca.
- Migrazione 0117 (tabelle siseps_* e voce del server MCP). `progettazione/aura_siseps.md`.

## 20/12/2026 – Assistente specialistico: fonti citate come pulsanti, avviso senza fonti ufficiali

- Nelle risposte con un argomento le etichette [N1], [D1], [R1], [W1] diventano pulsanti nel campo `citazioni`
  (esiti `fonte_presente`, verde, con estremi e inizio del passaggio; `fonte_inesistente`, rosso), come le citazioni
  dei documenti (`common/citazioni.citazioni_delle_etichette`).
- Avviso quando per la domanda non c'è nessun passaggio di norme o documenti ufficiali (`con_fonti_ufficiali`): le
  norme eventualmente citate non sono verificate. Registro IA: `fonte_presente` conta come verificata.
- **Controllo dei segreti** (`.gitleaks.toml`): eccezioni motivate per i falsi allarmi arrivati con visure, SearXNG e sito
  (valori finti dei test delle visure, segnaposto predefinito di SearXNG, un commento del compose, cache del sito):
  il controllo «Segreti» di GitHub torna verde.
- Nessuna migrazione. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-20_specialistico_fonti.md` (con le note su
  «Aggiorna ora» della Libreria normativa e sui server MCP che danno errore).

## 20/12/2026 – Archivio della normativa: documenti dell'ente per il RAG e giro dell'assistente con il battito

Nessuna migrazione per questa parte. Istruzioni (insieme a SearXNG qui sotto): `deploy/datitec/aggiornamenti/2026-12-20_normativa_rag_searxng.md`.

- **Documenti dell'ente nella cartella NORMATIVA** (`common/specialistica/cartella.py`): i file che l'ufficio mette
  nelle cartelle degli argomenti (PDF con testo, DOCX, ODT, TXT, MD, HTML) si leggono a ogni giro e si indicizzano
  come fonti di origine `cartella` (parole e vettori, come le altre fonti); **non** sono fonti ufficiali
  (`recupero.fonti_ammesse` le esclude) e l'assistente specialistico le usa solo con **«Integra con il RAG»**
  (`contesto.passaggi_archivio`, `SPECIALISTICA_PASSAGGI_ARCHIVIO`). AURA non tocca i file; file cambiati riletti,
  file tolti dimenticati; al più 200 file letti a giro. `INDICE.csv` li elenca come «Documenti dell'ente»;
  `GET /specialistica/argomenti` conta `documenti_ente`; in Atti → Assistente la casella «Integra con il RAG» è
  attiva anche senza collegamento al RAG se l'argomento ha documenti dell'ente.
- **Giro con il battito** (`giro.py`, worker): ogni minuto il giro scrive fase e ora (`dettagli.fase`,
  `dettagli.battito`), visibili in Archivi → Argomenti accanto a «Giro in corso»; all'arresto del worker il giro
  torna in coda e riparte al riavvio; un giro senza battito da 15 minuti si chiude come interrotto e riparte una
  volta («ripresa automatica»). Prima un giro interrotto restava «in corso» per 8 ore e bloccava «Aggiorna ora».

## 20/12/2026 – Ricerca web gratuita con SearXNG; crediti di visura-api e SearXNG

Istruzioni: `deploy/datitec/aggiornamenti/2026-12-20_normativa_rag_searxng.md`. Migrazione **0119**.

- **Archivi → Ricerca web: motore SearXNG** (`common/specialistica/ricerca_web.py`, provider `searxng`): GET
  `<indirizzo>/search?q=…&format=json&language=it&safesearch=0&categories=general`, risultati da `results[]`
  (title, url, content); domini preferiti prima con `site:` e poi ovunque, come Tavily; stessa
  pseudonimizzazione, stesso controllo e registro delle uscite (destinazione esterna: SearXNG gira la domanda ai
  motori pubblici), stesso timeout `SPECIALISTICA_RICERCA_WEB_TIMEOUT` ed errori leggibili (403 = formato json
  non attivo, 429, reindirizzamenti mai seguiti, risposta non json, server spento). Disponibile = provider
  `searxng` + indirizzo valido; nessuna chiave obbligatoria, chiave facoltativa (intestazione `Authorization`)
  se il server è protetto.
- **Indirizzo del server** (migrazione **0119**: `spec_impostazioni.ricerca_indirizzo` e
  `ricerca_searxng_chiave_cifrata`): `PUT /api/v1/specialistica/ricerca-web` con `indirizzo` (`""` lo toglie) e
  `chiave_searxng` (cifrata, mai restituita: `chiave_searxng_impostata`). **SSRF**: l'indirizzo può stare nella
  rete interna di Docker (`http://searxng:8080`), quindi lo imposta solo l'amministratore dell'ente (403 agli
  altri, anche con «Usa» sulla scheda) e si controlla solo la forma con il nuovo
  `common/rete.py: motivo_rifiuto_servizio` (http/https, host, niente credenziali, query o frammento); la
  protezione degli indirizzi scelti dagli utenti (`motivo_rifiuto`, `verifica_url`, `scarica`) non cambia.
- **App**: voce «SearXNG (gratuito, sul server dell'ente)» fra i motori (scelte che vanno a capo), campo
  «Indirizzo del server SearXNG» (proposto `http://searxng:8080`) e chiave facoltativa al posto della chiave API,
  riepilogo delle opzioni (Tavily 1.000 ricerche al mese gratis senza carta; Brave circa 1.000 al mese con il
  credito di 5 dollari, carta richiesta; Anthropic 10 dollari ogni 1.000 ricerche, solo con Claude; SearXNG
  gratuito sul server), guida «?» aggiornata, crediti in fondo alla pagina; risultati massimi da 1 a 20 come l'API.
- **Configurazione delle voci**: la scheda Archivi → Ricerca web è «non configurata» (arancio) finché nessun motore
  è disponibile; con SearXNG basta l'indirizzo (`common/configurazione_voci.py`).
- **Docker**: servizio `searxng` (immagine ufficiale `searxng/searxng:2026.12.18-d370bd309`, profilo `ricerca`,
  nessuna porta sull'host, rete di api e worker) nel compose della radice e in quello di produzione
  (`deploy/docker/`); configurazione `deploy/searxng/settings.yml` in sola lettura (`use_default_settings`,
  formati html e json, niente limiter, italiano, Google/Bing/Brave/Qwant oltre ai predefiniti); chiave
  `SEARXNG_SECRET` dal `.env` (senza, SearXNG non parte), `SEARXNG_CONTACT_URL` facoltativa (Wikipedia),
  ascolto solo IPv4, `cap_drop: ALL`, controllo di salute `/healthz`. Variabili commentate in `.env.example`,
  `deploy/docker/.env.example`, `deploy/datitec/env.datitec.esempio`.
- **Crediti**: visura-api (zornade, AGPL-3.0-only) e SearXNG (AGPL-3.0) citati come atti-pa e BetterCallClaude in
  fondo ad Amministrazione (sul telefono in una riga), in menu utente → Informazioni, nella tabella del README, in
  `NOTICE` e nel sito (Licenza, collegamenti); SearXNG anche in `crediti.dart`.
- **Sito**: Guida di Archivi → Ricerca web, Assistente AI, Installazione (servizio, profilo `ricerca`,
  variabili, uscite), AURA per i servizi IT, file per gli LLM, collegamenti, Novità.

## 20/12/2026 – Visure con i pulsanti reali del portale; webhook Bitrix24 con i campi «Dipendente»

Istruzioni: `deploy/datitec/aggiornamenti/2026-12-20_visure_webhook.md`.

- **Visure, Consultazione personale**: sul portale reale i pulsanti di invio sono `<button type="submit">` (pagina
  Omonimi: `name="submit" title="Ricerca province" value="Ricerca"`), non `<input>`: i selettori di Ricerca
  province, Immobili, Indietro, visura per immobile, Attuale e Storica accettano entrambi. Il portale finto delle
  prove riproduce la pagina reale (senza elenco di omonimi).
- **Webhook Bitrix24**: i campi personalizzati di tipo «Dipendente» (`employee`, come il RUP dei processi
  intelligenti) valgono come campi utente; l'avviso indica il tipo dichiarato da Bitrix24 se è un altro.
- **Webhook, app** (dopo la prova sul server): «Salva indirizzo» con la casella vuota non invia nulla (prima l'API
  toglieva l'indirizzo salvato e disattivava il webhook: dopo un salvataggio la casella torna vuota e un secondo
  clic lo cancellava). **Visure, app**: il contatore dello scarico dice «N di M documenti · K immobili».
- **Visure, configurazione**: la voce Patrimonio → Visure e lo Stato dei servizi guardano il servizio visure-sister
  (`VISURA_URL`, predefinita nel compose) e non più solo il vecchio visura-api (`VISURA_API_URL`): la voce non resta
  arancione con il servizio funzionante; lo Stato dei servizi prova `/health` del servizio (browser avviato).
- **Guardia dei riferimenti al primo ente**: ammessi solo i file di regole del sito; mockup e note senza nomi locali.

## 19/12/2026 (sera) – Ordine delle schede; visure: passi verso l'elenco delle province

Istruzioni: `deploy/datitec/aggiornamenti/2026-12-19_menu_visure.md`.

- **Ordine delle schede**: in Patrimonio **Sedi** subito a destra di Mappa; in Contratti **Contratti** per prima; in
  Atti **Assistente** seconda, dopo «I miei atti» (app, `common/gruppi.py`, matrice dei permessi, sito).
- **Visure, Consultazione personale**: il servizio arriva all'elenco delle province a passi (nota informativa,
  Omonimi, Ricerca province), aspettando la pagina nuova dopo ogni invio, entro 60 s; se non la trova, il messaggio
  dice su quale pagina si è fermato e, con `VISURE_LOG_PAGES=1`, ogni passo è salvato per la diagnosi.

## 19/12/2026 – Versione generale: territorio dell'ente, niente riferimenti al primo ente nel codice

I valori del primo ente scritti nel codice diventano impostazioni. Istruzioni (insieme al compose qui sotto):
`deploy/datitec/aggiornamenti/2026-12-19_versione_generale.md`.

- **Profilo dell'ente → Territorio** (migrazione **0118**, colonne nuove di `enti`): codice fiscale dell'ente
  (predefinito negli import del censimento MEF e dei contratti ANAC; senza, l'API chiede il codice: 422), nome breve
  del territorio (etichetta del pulsante della mappa, predefinita «Territorio»), vista d'apertura della mappa
  (predefinita l'Italia intera); `/mappa/config` e `/ente/profilo` li leggono e li validano.
- **Variabili nuove** (vuote = generiche): `OPENGA_SEDI_PREDEFINITE`, `POPOLA_ANNCSU_PROVINCE`
  (`POPOLA_ANNCSU_REGIONE` senza predefinita), `CONTRATTI_CATEGORIE_ETICHETTE` (categoria A predefinita «Emergenze e
  calamità»), `PATRIMONIO_NOME_GESTIONALE` (etichetta «Censito nel gestionale tecnico» o «Censito in <nome>»), passate
  ad api e worker da tutti i compose e dalla ConfigMap.
- **Province** di visura-api: tutte quelle italiane (`common/patrimonio/province.py`), non più solo otto.
- **Strumenti del server MCP di AURA**, esempi di Keycloak, webhook, app web e modelli 2026.12-2 (sezione del TAR e
  norma sul collegio sindacale dai dati dell'ente): senza riferimenti a un ente specifico. Host, indirizzi interni,
  account e dati personali reali tolti da esempi, test e documentazione d'installazione.
- **Guardia**: `common/tests/test_niente_riferimenti_ente.py` fallisce se i riferimenti al primo ente rientrano fuori
  dalle cartelle ammesse (installazione del primo ente, diario di progetto, normativa regionale, crediti).

## 19/12/2026 – Compose di produzione generico: immagini di AURA, cartella CONTRATTI, servizi facoltativi

Il compose di produzione `deploy/docker/docker-compose.yml` non era distribuibile: usava le immagini del progetto
originale su Docker Hub, non montava la cartella CONTRATTI e non aveva i servizi facoltativi. Su datitec non cambia
nulla oltre alle sei variabili della voce precedente (usa il compose della radice con `compose.datitec.yml`).
Istruzioni: `deploy/datitec/aggiornamenti/2026-12-19_versione_generale.md`.

- **Immagini**: `${AURA_REGISTRY:-ghcr.io/statocritico}/aura-<componente>:${AURA_VERSIONE:-latest}` (al posto di
  `VERSIONE`), con la sezione `build` in ogni servizio: `docker compose build` le costruisce dal clone senza registro
  (`AURA_VERSIONE=locale`). Progetto Docker `aura` (chi aveva il vecchio compose: `COMPOSE_PROJECT_NAME=atti-pa`).
- **Pubblicazione**: nuovo workflow `.github/workflows/immagini.yml`, a ogni tag `v*` costruisce e pubblica su
  `ghcr.io/statocritico` le otto immagini (tag `X.Y.Z`, `X.Y`, `latest`); `deploy/immagini.sh` costruisce anche
  mcp-specialistica, visure-sister e mcp-normattiva-adellorto (`COMPONENTI=` per sceglierne alcuni). Etichetta
  `org.opencontainers.image.source` dei `Dockerfile` verso il repository di AURA.
- **Cartelle**: CONTRATTI montata in api e worker (`AURA_CONTRATTI_HOST`, predefinita `./archivio/CONTRATTI`, allo
  stesso percorso interno di `AURA_ARCHIVIO_CONTRATTI`, `/mnt/CONTRATTI`): contratti e sottocartelle di
  Amministrazione → Percorsi (CATASTO, ENERGIA, NORMATIVA, VISURE); archivio dell'app nel volume `archivio` o in una
  cartella dell'host (`AURA_ARCHIVIO_APP`).
- **Servizi facoltativi** a profili, senza porte pubblicate e con i controlli di salute: `visure` (visure-sister),
  `mcp` (mcp-specialistica, mcp-normattiva-adellorto), `strumenti` (phpMyAdmin). Nell'ambiente di api e worker anche
  `VISURA_URL`/`VISURA_API_KEY`, `NOCOBASE_*`, `SECONDO_FATTORE_AMMINISTRATORI`, `KEYCLOAK_SCOPE`.
- Documentazione: `manuale/installazione_docker.md` (sezioni Immagini, Cartelle dei file, Servizi facoltativi,
  rilascio con i tag), `deploy/docker/.env.example`, README, `manuale/comandi.md`.

## 19/12/2026 – Installazione nuova: tabelle dei dati dell'ufficio tecnico (migrazione 0029)

Un'installazione nuova di AURA non funzionava: nessuna migrazione creava le tabelle dei dati (ambiti, comuni, sedi,
catasto, padiglioni, tipi di contratto, operatori, RUP, codici degli appalti, classificazioni, contratti, storico,
interventi, ruoli, tipi di ruolo e le tabelle del vecchio servizio di documenti), che stavano nel database di NocoBase.
Istruzioni: `deploy/datitec/aggiornamenti/2026-12-19_tabelle_base.md`.

- **Migrazione 0029** (`deploy/k8s/sql/0029_tabelle_dati_base.sql`): crea le 23 tabelle come sono su datitec prima
  della 0107 (schema del piano v8, superficie scoperta, `sedi.da_reddito`, `contratti.classificazione_id`,
  `codice_appalti_id`, `data_avvio_procedura`; `rup`, `codici_appalti`, `tipi_ruolo` come le aveva create NocoBase,
  con `created_at`/`updated_at` che hanno un valore predefinito) e i 29 trigger della v8; poi 0107, 0109 e 0110 fanno
  il resto come su datitec. Lo storico dei contratti prende l'utente da `modificato_da` (non legge più la tabella
  `users` di NocoBase). Vocabolari generici solo nelle tabelle create qui: tipi AQ, CA, AD, BG, 8 classificazioni,
  codici degli appalti D163-D36C con la vigenza, 11 tipi di ruolo; nessun dato di un ente. Su un database che ha già
  le tabelle (datitec) non cambia nulla. Richiede MySQL 8.0.29 o successivo (`mysql:8.0` va bene).
- **Prove**: `common/tests/test_tabelle_dati_base.py` (colonne dei modelli, nessuna modifica a tabelle esistenti,
  nessun dato di un ente, ordine e `kustomization.yaml`; con `AURA_TEST_MYSQL` anche su MySQL vero: installazione
  nuova, rieseguibile, database esistente).
- README delle migrazioni: paragrafi «Tabelle dei dati dell'ufficio tecnico» e «Nuova installazione» aggiornati.

## 18/12/2026, notte – Funzioni riprese da MikeOSS (preparate l'11/12 nel ramo `aura/mikeoss`)

Dalla relazione «Funzioni di MikeOSS utili ad AURA – rev. 2». Idee di [MikeOSS](https://github.com/open-legal-products/mike)
(AGPL-3.0) riscritte in Python e Dart, senza copiarne il codice. Migrazioni 0100-0104.

- **Citazioni verificate (A1)**: l'assistente cita `[Documento, parte N: «frase breve»]`; la frase si cerca nel testo
  (spazi, maiuscole, punteggiatura, parole spezzate a fine riga, ellissi) e ogni citazione è un pulsante con l'esito
  (verificata, con tolleranza, in un'altra parte, non verificata, documento non leggibile) che apre l'estratto.
  Anche nei risultati di Riassumi, Confronta ed Estrai. `progettazione/mikeoss_citazioni.md`.
- **Ricerca nel testo dei documenti (A2)**: il worker legge ogni 10 minuti i testi dei file della cartella CONTRATTI
  e degli atti (solo i nuovi o cambiati); ricerca con i permessi di «I miei atti» e indicazione della copertura
  (indicizzati, in attesa, falliti, scansioni senza OCR); scheda **Documenti** del contratto e «Cerca anche in:»
  nell'assistente, con estratti citabili e verificati; il modello sa che zero risultati non provano l'assenza.
  Converter: `/markdown?pagine=separate`. Migrazione 0101. `progettazione/mikeoss_ricerca.md`.
- **Cronologia delle versioni (R2)**: pulsante **Versioni** negli atti di «I miei atti» e nei verbali di Controllo
  atti; una versione nasce solo se il contenuto cambia (stesso testo in ODT, DOCX, PDF, PDF/A = una versione; gli
  scaricamenti uguali restano solo nel registro; l'atto caricato per il controllo non è una versione); impronta
  SHA-256, copia conservata da AURA per `AURA_VERSIONI_ANNI` anni (10), verifica del file nella cartella, confronto,
  ripristino. Migrazione 0100. `progettazione/mikeoss_versioni.md`.
- **Approvazione delle scritture dei server MCP (A5, A6)**: strumenti classificati lettura/scrittura (Archivi → Server
  MCP → Strumenti); una scrittura diventa una richiesta che solo chi l'ha generata approva (menu utente «Richieste
  da approvare»), eseguita una volta, scadenza `MCP_SCADENZA_MINUTI` (30); argomenti controllati con JSON Schema
  (`MCP_VALIDAZIONE=registra|blocca|spenta`). Migrazione 0102. `progettazione/mikeoss_strumenti.md`.
- **Istruzioni ostili rilevate dal codice (A7)**: nei documenti caricati, nei passaggi del RAG e nei risultati degli
  strumenti; avviso in fondo alla risposta e nel registro, senza bloccare.
- **Secondo fattore per gli amministratori (S1)**: codice TOTP obbligatorio per chi ha il ruolo ADMIN, qualunque sia
  l'accesso (locale, AD, Keycloak); attivazione con codice QR e 10 codici di recupero; azzeramento da Amministrazione →
  Utenti o con `deploy/enti.py azzera-secondo-fattore`; gli altri utenti entrano come prima.
  `SECONDO_FATTORE_AMMINISTRATORI` (true). Migrazione 0103. `progettazione/mikeoss_accesso.md`.
- **Registro IA (S2)**: Amministrazione → **Registro IA**, solo per gli amministratori: ogni richiesta a un modello
  (chi, quando, funzione, modello, interno/esterno, pseudonimi, esito, durata; mai i testi), collegata al registro delle
  uscite; filtri, riepilogo, CSV; conservazione 90 giorni con pulizia giornaliera. Migrazione 0104.
  `progettazione/mikeoss_registro.md`.
- **Assistente specialistico** (insieme a queste funzioni): le etichette citate ([N1], [D1], [R1], [W1]) si
  confrontano con i passaggi ricevuti (campo `etichette`; una fonte citata che non c'era diventa un avviso); il
  rilevatore delle istruzioni ostili analizza anche i passaggi delle fonti, dei documenti, del RAG e delle pagine web;
  le chiamate al server MCP dello specialistico passano da `strumenti_mcp.verifica_lettura` (A5). Gli `avvisi` della
  risposta ora si vedono nell'app; con un argomento «Cerca anche in:» non compare.
- **Segreti (S5)**: gitleaks su GitHub a ogni push (`.github/workflows/segreti.yml`, `.gitleaks.toml`, nomi interni dal
  segreto `AURA_NOMI_INTERNI`), controllo prima del commit sul PC (`deploy/sviluppo/hooks`, istruzioni in
  `deploy/sviluppo/LEGGIMI_segreti.md`), `SECURITY.md`, `.gitignore` più severo. Cronologia pubblicata controllata:
  nessun segreto e nessun nome interno. `progettazione/mikeoss_segreti.md`.

## 18/12/2026 – Raccolta della normativa dai portali e archivio degli atti in file

Sopra l'assistente specialistico del 18/12/2026. Nessuna migrazione. Istruzioni:
`deploy/datitec/aggiornamenti/2026-12-18_normativa_portali_archivio.md`.

- **Raccoglitore `portali`**: dalle pagine elenco dei portali tematici (Vigili del fuoco, MASE, MIMIT, Ministero del
  lavoro, DG ABAP del Ministero della cultura, AgID, Servizio contratti pubblici, Regione Emilia-Romagna: Ambiente,
  Territorio, Salute, Intercent-ER) AURA ricava **solo gli estremi** degli atti (`common/specialistica/estremi.py`),
  li risolve su **Normattiva** (URN) o **EUR-Lex** (CELEX) o li collega alla pagina del portale, e li mette negli
  elenchi degli argomenti che sorvegliano la pagina, **già confermati**; nessun doppione (stessa URN); al più 100 atti
  nuovi a notte. Pagine HTML, feed RSS e siti Plone 6 Volto (API `++api++`).
- **Archivio in file**: copia leggibile degli atti nella cartella **«Normativa»** di Amministrazione → Percorsi
  (predefinita `CONTRATTI\NORMATIVA`): `NN_Argomento\Livello\AAAA-MM-GG_SIGLA_NUMERO_Titolo.md` (testo vigente),
  `.pdf` (originale delle fonti senza testo su Normattiva), `.json` (scheda), `INDICE.csv` per argomento, `_storico`
  e `_abrogate`; si riscrive solo quando il testo cambia. Passo nuovo del giro notturno e di «Aggiorna ora».
- Elenchi **2026.12.4**: pagine dei portali per argomento (nazionali e dell'Emilia-Romagna); argomento «Sicurezza»
  rinominato **«Sicurezza sul lavoro»** (nome e descrizione degli argomenti seguono il pacchetto).
- `deploy/manutenzione/inventario_tecnodb.py`: inventario in sola lettura di una raccolta di normativa in cartelle
  (TecnoDB), con gli estremi riconosciuti e le URN proposte.

## 18/12/2026 – Assistente specialistico per argomenti e normativa regionale

Preparato il 10-11/12/2026 e riallineato il 18/12/2026 sopra la v1 (contratti, fasi v06, Identifica, migrazioni
0107-0111). Migrazioni **0096** e **0097** con il set di caratteri del database (come 0095 e 0111: chiave esterna su
`enti`), provate su MySQL 8.0 con database `utf8mb4_0900_ai_ci` e tabelle ex NocoBase `utf8mb4_unicode_ci`, come su
datitec. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-18_assistente_specialistico.md`.

### Interfaccia

- **Atti → Assistente**: in alto i pulsanti dell'argomento (Generale, Ambiente, Edilizia, Lavori pubblici,
  Prevenzione incendi, Energia, Sicurezza, Impianti) e le caselle «Solo fonti normative ufficiali vigenti» (sempre attiva con
  un argomento), «Integra con il RAG» e «Integra con ricerche su internet» (disattivata senza motore configurato); le
  scelte restano per la sessione e valgono per domande, «Riprova» e azioni (`argomento` e `fonti` nelle richieste).
  Testo con il numero di norme vigenti e documenti dell'argomento; sotto ogni risposta l'elenco comprimibile delle
  **fonti usate** (norma, documento, RAG, internet) con estremi e collegamento. Guida «?» aggiornata.
- **Atti → Assistente, regione**: con un argomento, menu a tendina **«Regione»** accanto ai pulsanti degli
  argomenti, all'inizio la regione dell'ente (`regione_ente`), voci da `regioni` (quelle senza elenchi «solo norme
  nazionali»); la scelta vale per la conversazione (torna alla regione dell'ente con «Nuova conversazione»), si salva
  in ogni messaggio (etichetta «Energia · Emilia-Romagna · RAG») e si invia come `regione` in messaggi, «Riprova» e
  azioni (null con «Generale»). Il testo dei conteggi aggiunge le norme regionali e i bandi aperti agli enti
  pubblici (`GET /specialistica/argomenti?regione=`); nelle fonti usate l'indicazione «regionale» con la regione e
  la scadenza dei bandi. Guida «?» aggiornata.
- **Archivi → Argomenti** (`archivi.argomenti`): argomenti con i conteggi, tabella delle fonti con filtri per tipo,
  stato e testo, aggiunta manuale, modifica, conferma delle novità del giro notturno ed eliminazione; ultimo giro
  notturno con «Aggiorna ora»; server di distribuzione degli elenchi (indirizzo, versione installata e disponibile,
  «Controlla», «Applica aggiornamento» con conferma).
- **Archivi → Argomenti, normativa regionale**: «Regione dell'ente» in Aggiornamento e distribuzione
  (`GET/PUT /specialistica/impostazioni`); nella tabella delle fonti filtri per ambito (nazionale, UE, regionale) e
  regione, colonne ambito, regione, scadenza, stato del bando e destinatari (programma, dotazione e apertura nella
  scheda); nel modulo i campi ambito e regione e, per il tipo «Bando», scadenza, apertura, stato, destinatari,
  programma e dotazione; nuovi tipi (delibera dell'Assemblea legislativa, determinazione regionale, piano regionale,
  bando) e fonti (BURERT, Demetra, Arpae, FESR Emilia-Romagna). Guida «?» aggiornata.
- **Archivi → Ricerca web** (`archivi.ricerca_web`): motore (nessuno, Brave, Tavily, Anthropic), chiave cifrata in
  sola scrittura, domini preferiti (con i consigliati), numero massimo di risultati, «Prova» con la domanda
  pseudonimizzata e i risultati.

### Funzioni

- **Assistente da esperto** (progettazione/aura_specialistica.md): l'Assistente risponde da esperto di un argomento
  (ambiente, edilizia, lavori pubblici, antincendio, energia, sicurezza, impianti) partendo dall'indice locale
  delle fonti ufficiali vigenti (norme per articolo e comma da Normattiva tramite la libreria normativa,
  EUR-Lex, documenti dagli indirizzi ufficiali), con RAG e ricerca web facoltativi; cita sempre gli estremi e
  restituisce `fonti_usate`. Vale anche per le azioni. Senza argomento nulla cambia.
- **Elenchi come i pacchetti**: elenchi per argomento in `pacchetto/specialistica/` importati come i pacchetti
  (analisi per argomento, fonti manuali mai toccate, fonti tolte con `valido_al`); `deploy/pacchetto.py crea
  --specialistica` per lo zip del server di distribuzione, controllato ogni notte e mai applicato da solo.
- **Giro notturno** nel worker (e «Aggiorna ora»): testi e vigenza, novità best effort da Corte dei conti, pareri
  MIT, GSE e Cassazione (origine notturno, da verificare), controllo del server. API `/api/v1/specialistica`,
  schede Archivi → Argomenti e Ricerca web (Brave, Tavily, Anthropic; domanda pseudonimizzata e registrata,
  chiave cifrata). Migrazione **0096**.
- **URN dei decreti ministeriali**: la forma NIR con l'autorità del ministero
  (`urn:nir:ministero.interno:decreto:...`) e le URN senza numero si leggono; verso Normattiva diventano
  `urn:nir:stato:decreto:<data>;<numero>`, l'unica accettata dalle API; i DM senza numero non sono su
  Normattiva e si leggono dall'indirizzo della fonte.

### Prevenzione incendi

- L'argomento `antincendio` si chiama **«Prevenzione incendi»** (pulsante, guida, Archivi → Argomenti); il codice
  resta `antincendio`. Pacchetto della specialistica **2026.12.3**.
- **Elenco** (`pacchetto/specialistica/antincendio.yaml`, 92 → 103 norme, 6 → 16 documenti): Codice di prevenzione
  incendi (testo coordinato VVF) con **tutte le RTV V.1-V.15**, ciascuna con il suo decreto (etichette `rtv_v1` …
  `rtv_v15`): aggiunti D.M. 14/2/2020 (nuove V.4-V.8), D.M. 24/11/2021, D.M. 14/10/2022 (reazione al fuoco, tabelle
  S.1), D.M. 22/11/2022 (V.15 intrattenimento e spettacolo), D.M. 8/11/2019 (centrali termiche a gas), D.M.
  20/6/2025 (gallerie), modifiche al decreto «controlli» (DD.MM. 15/9/2022, 15/7/2025, 22/9/2026), D.M. 31/3/2026
  (scuole, scadenze), Regolamento (UE) 2024/3110 (CPR). Abrogati con il rimando alla norma vigente: D.M. 1/2/1986 e
  D.M. 22/11/2002 (→ RTV V.6, D.M. 15/5/2020), D.M. 12/4/1996 (→ D.M. 8/11/2019). Documenti VVF: note e chiarimenti
  al Codice (agosto 2026), linee guida fotovoltaico (nota 14030/2025), testi coordinati (Codice, regole per attività,
  disposizioni generali, procedure, CPR, D.M. 569/1992), elenco degli atti amministrativi generali.
- **Raccoglitore notturno `vvf_prevenzione`**: legge le pagine della prevenzione incendi di vigilfuoco.it e propone
  come `da_verificare` decreti, RTV, testi coordinati aggiornati, circolari e chiarimenti nuovi. Nessuna migrazione.

### Normativa regionale

- **Regione** in cui opera l'ente (`spec_impostazioni.regione`, predefinita Emilia-Romagna; `GET/PUT
  /api/v1/specialistica/impostazioni`) e regioni dal pacchetto (`pacchetto/specialistica/regioni.yaml`: 19 regioni e
  2 province autonome, `elenchi: true` solo per l'Emilia-Romagna, siti ufficiali verificati; `GET /specialistica/regioni`).
- **Elenchi regionali** `specialistica/regioni/<regione>/<argomento>.yaml` (norme regionali, bandi) importati come
  voci separate dei pacchetti (anche zip del server e `deploy/pacchetto.py crea --specialistica`); fonti con
  `ambito` (nazionale, ue, regionale) e `regione`, chiave unica per argomento e regione. Nuovi tipi
  `delibera_assemblea_legislativa`, `determinazione_regionale`, `piano_regionale`, `bando`; fonti `burert`,
  `demetra`, `arpae`, `fesr_er`; avviso per le norme regionali rimaste negli elenchi nazionali.
- **Bandi** con scadenza, apertura, destinatari, stato, programma e dotazione: l'assistente usa solo quelli aperti o
  in arrivo per gli enti pubblici e non scaduti; il giro notturno chiude quelli scaduti.
- **Assistente**: `regione` nei messaggi e nelle azioni (null = quella dell'ente), recupero nazionale + regionale,
  prompt con la regione (e la dichiarazione quando la regione non ha elenchi), domini della regione in testa alla
  ricerca web; `fonti_usate` con `ambito`, `regione` e `scadenza`; `regioni` e `regione_ente` nelle informazioni;
  conteggi `regionali` e `bandi_aperti`, filtri `ambito` e `regione` delle fonti.
- **Raccoglitori notturni** best effort: `burert` (atti della Regione nel Bollettino), `demetra` (leggi e regolamenti
  nuovi, vigenza delle norme regionali), `fesr_er_bandi` (bandi PR FESR per gli enti pubblici dall'API del sito,
  entrano confermati), `arpae_normativa` (pagine di normativa e «Legislazione news»). Migrazione **0097**.

### Elenchi

- **Link nazionali degli elenchi**: 70 voci di norme statali senza indirizzo ora hanno il link ELI della Gazzetta
  Ufficiale (codice redazionale cercato nei sommari della GU e verificato) o il testo ufficiale di MASE, MIT,
  ANAC; vigenza da Normattiva per 12 norme «da verificare»; CELEX tutti confermati su CELLAR; Cass. 41677/2025
  con la data di deposito (30/12/2025) e la Rassegna mensile ufficiale della Corte.
- **Elenchi dell'Emilia-Romagna** in `pacchetto/specialistica/regioni/emilia_romagna/<argomento>.yaml` (versione
  2026.12.2) per i sette argomenti: leggi e regolamenti regionali da Demetra (estremi e vigenza), delibere di Giunta
  con estremi e oggetto della banca dati regionale degli atti e collegamento al testo dell'atto o al BURERT, delibere
  dell'Assemblea e piani (PAIR 2030, PRRB 2022-2027, PER 2030, contributo di costruzione) da BURERT e pagine ufficiali.
  Comprese le voci regionali prima negli elenchi nazionali (stessa chiave, estremi completati). `fonti_aggiornamento`
  con i raccoglitori `burert`, `demetra`, `arpae_normativa` (ambiente) e `fesr_er_bandi` (energia); nessun bando
  FESR aperto agli enti pubblici all'11/12/2026, quindi nessun bando negli elenchi.

### Server MCP (18/12/2026)

- **L'assistente specialistico è un server MCP**, usato e configurato come Normattiva: servizio `mcp-specialistica`
  (contenitore `aura-mcp-specialistica`, profilo `mcp`, Streamable HTTP su `http://mcp-specialistica:8000/mcp`,
  nessuna porta sull'host, stesso database dell'API, un ente per server con `SPECIALISTICA_MCP_ENTE`, chiave
  facoltativa `SPECIALISTICA_MCP_CHIAVE`). Sei strumenti di sola lettura con nomi e descrizioni in italiano:
  `elenca_argomenti`, `elenca_regioni`, `cerca_fonti` (passaggi con estremi, riferimento, testo, url, ambito, regione;
  regione predefinita quella dell'ente), `fonti_argomento`, `testo_fonte` (anche un solo articolo), `bandi_aperti`.
- **Archivi → Server MCP → «Assistente specialistico»** (migrazione 0112, attivo, interno): indirizzo, chiave,
  attivo e «Prova connessione» come gli altri server; anche in Stato dei servizi.
- **Assistente** (messaggi e azioni con argomento): le fonti ufficiali arrivano dal server MCP (`cerca_fonti`, e
  `bandi_aperti` se la domanda parla di bandi, contributi o finanziamenti) con lo stesso budget e le stesse
  `fonti_usate`; se il server è disattivato o non risponde l'assistente usa il recupero interno e lo dice negli
  `avvisi` della risposta e nel log. Nessun cambiamento dell'API verso l'app.

## 18/12/2026 – Patrimonio → Identifica, codici Belfiore dall'ISTAT, vista Modello con tetti e finestre

- **Patrimonio → Identifica** (voce nuova, «Mostra / Usa / Inattivo»): per una sede si scelgono sulla mappa le particelle
  catastali (clic, clic su un edificio, Maiusc + trascinamento) e il punto; anteprima e conferma scrivono **subito nella
  tabella catasto** (righe nuove e chiuse, subalterni), con le visure facoltative; il contorno si ricalcola. Pulsante
  «Correggi sulla mappa» nella scheda della sede. Migrazione **0111** (`catasto_mappa`, `tetti_scelti`).
- **Contorni**: le particelle scelte si disegnano sempre, quelle tolte non tornano; ricerca con il **codice Belfiore** del
  comune; esito «parziale» con le particelle mancanti.
- **Codici Belfiore** scaricati dal worker dall'ISTAT ogni 7 giorni (copia inclusa finché non c'è).
- **Vista «Modello»** (Mappa, Manutenzione, Energia, Identifica): edifici come nei Modelli 3D di EuGEnio, con tetti
  (disegnato dall'utente, rilievo, LiDAR, colmo, ipotesi) e finestre indicative; pannello **Coperture** per disegnare i
  tetti, salvati per tutti (`/mappa/tetti`, esporta/importa compatibili con EuGEnio).
  Istruzioni: `deploy/datitec/aggiornamenti/2026-12-18_identifica.md`.

## 18/12/2026 – Contratti: codice unico (migrazione 0110)

- Indici unici `uq_contratti_codice` e `uq_contratti_progressivo` (anno, categoria, progressivo) sulla tabella
  `contratti`, previsti dallo schema del piano e assenti su datitec; con doppioni la migrazione li elenca e si ferma.
  Nessuna ricostruzione. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-18_contratti_codice_unico.md`.

## 18/12/2026 – Contratti alla v9 (accordi quadro, migrazione 0107)

- La tabella `contratti` di datitec era alla v8: la **0107** la porta alla v9 nel database `aura` (codice fino a 10
  caratteri, formato con AQNN e AQNNCANN, colonna `esecutrice_id`), prima della 0109.
  Istruzioni: `deploy/datitec/aggiornamenti/2026-12-18_contratti_v9.md`.

## 18/12/2026 – Correzione delle migrazioni 0108 e 0109 (collazioni)

- Su datitec il database ha collazione predefinita `utf8mb4_0900_ai_ci` e le tabelle `utf8mb4_unicode_ci`: la **0108**
  si fermava con ERROR 1267 (tabelle di appoggio ora con la collazione di `fasi`) e il trigger delle gare della **0109**
  non dipende più dalla collazione. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-18_correzione_collazioni.md`.

## 18/12/2026, sera – Tabelle modificabili e autonomia da Bitrix24, Global service e gare, gestione delle fasi, solo cartelle v06

- **AURA autonoma da NocoBase e da Bitrix24** (decisioni del 18/12): tipi di contratto, classificazioni, codici degli
  appalti e tipi di ruolo si modificano in AURA; nei contratti fase e classificazione; nella scheda del contratto si
  creano, modificano e chiudono interventi e ruoli. Resta non modificabile solo l'ID Bitrix24 (e ciò che calcola il
  database). Le copie notturne vanno riscritte nella direzione AURA → Bitrix24.
- **Codici**: global service **GSNN** (tipo «GS Global service») e gare **AAGNN** (27G01…); il tipo GL non vale più come global.
- **Gestione delle fasi** (chi elimina gli atti): Amministrativi 00-29, 44 Ordini, 45 Fatture; mista 41-43; RUP le altre.
- **Cartelle delle fasi**: AURA riconosce solo i nomi v06 esatti; le altre sono elencate in un avviso della cronologia.
- Migrazione **0109**. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-18_tabelle_gestione.md`.

## 18/12/2026, sera – RUP: codici fiscali con spazi, correzioni dell'amministratore, Unisci RUP; righe delle tabelle

- Codici fiscali con spazi o caratteri invisibili in mezzo (lasciati da Word) accettati: AURA li toglie da sola.
- **Contratti → RUP**: l'amministratore modifica tutti i campi, anche Nome e cognome ed E-mail (i contratti passano alla
  nuova e-mail); **Unisci RUP…** per la stessa persona inserita due volte.
- Tabelle: al passaggio del mouse si evidenziano tutte le righe, anche quelle grigie e quella selezionata.
  Nessuna migrazione. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-18_rup_unisci.md`.

## 18/12/2026, pomeriggio – RUP (Elimina, colonna Contratti), sottovoci di Contratti, doppio clic, tipi di ruolo, schede singole, fasi v06

- **Contratti → RUP**: colonna **Contratti** con il numero dei contratti correnti del RUP; **Elimina RUP…** (solo
  amministratore) che chiede a quale RUP attivo riversare i contratti, in un'unica transazione; in **Unisci RUP** la
  casella «Elimina il doppione dopo l'unione».
- **Contratti**: sottovoci **Diretti · Accordi quadro · Contratti applicativi · Gare · Global**; l'API accetta
  `macro=diretto`, `gara`, `global` (`affidamento` e `servizio_professionale` restano validi).
- **Doppio clic sulle righe** riconosciuto da AURA (due clic sulla stessa riga entro mezzo secondo) in tutte le tabelle;
  nelle Sedi la ricerca resta tornando all'elenco.
- **Contratti → Tipi di ruolo**: pulsante **Importa i tipi di ruolo…** (amministratore).
- **Schede singole**: caselle con bordo sottile, etichette allineate a destra, modifica con un clic (Invio o uscita dal
  campo salva, Esc annulla), errore sotto la casella; componente comune `ui/comune/campi_scheda.dart`.
- **Fasi dei contratti v06** (52 fasi) al posto delle v04: Affidamento 00-29, Progettazione 30-39, Esecuzione 40-60,
  Chiusura 91-98, Archivio 99; file `progettazione/fasi/fasi_contratti_v06.xlsx`; le cartelle esistenti non si
  rinominano. Migrazione **0108**. Istruzioni: `deploy/datitec/aggiornamenti/2026-12-18_contratti_fasi.md`.

## 18/12/2026 – RUP: correzioni al volo nell'anteprima; Gruppi: pulsanti generali, Duplica, Svuota

- **Contratti → RUP → Importa o aggiorna**: nell'anteprima si correggono luogo e data di nascita (anche scritta per
  esteso) e codice fiscale, con ricontrollo automatico (data, carattere di controllo, coerenza con nome, cognome e
  data); l'unità operativa si sceglie dalle strutture attive; i blocchi non riconosciuti si compilano a mano;
  «Importa» si ferma sulle righe che il database rifiuterebbe (`POST /contratti/rup/import/ricontrolla`).
- **Amministrazione → Gruppi**: pulsanti generali «Usa», «Mostra», «Inattivo» da applicare con un clic o con un
  rettangolo trascinato su più voci e gruppi; nel menu ⋮ **Duplica…** e **Svuota…**. Nessuna migrazione.
  Istruzioni: `deploy/datitec/aggiornamenti/2026-12-18_rup_correzioni_gruppi.md`.

## 17/12/2026, notte – RUP: importazione con le colonne di data di NocoBase

- **Contratti → RUP → Importa**: corretto l'errore «Field 'created_at' doesn't have a default value». Quando crea o
  modifica una riga di una tabella di NocoBase, AURA valorizza le colonne di sistema con la data che esistono
  (`createdAt`/`created_at` alla creazione, `updatedAt`/`updated_at` a ogni modifica). Nessuna migrazione.
  Istruzioni: `deploy/datitec/aggiornamenti/2026-12-17_rup_created_at.md`.

## 17/12/2026, sera – Manutenzione ed Energia: edifici con la mappa 3D; rotella più lenta; X sulla scheda della sede

- **Manutenzione** ed **Energia** (al posto di «lavori in corso»): elenco degli edifici a sinistra (codice, comune,
  indirizzo, denominazione; ricerca su tutti e quattro, filtro per ambito, ordinamento, dismessi a richiesta; quelli
  senza coordinate segnati) e a destra la mappa del Patrimonio che vola sull'edificio scelto in 3D (ruota, inclina,
  ingrandisce; ortofoto, confini, contorni), con un anello sull'edificio; un clic su una sede della mappa sceglie la
  riga. Le rotte della mappa si aprono anche con le sole voci Manutenzione o Energia (`GET /mappa/sedi` con
  `anche_senza_posizione=1` per l'elenco).
- **Viste della mappa**: 2D, 3D e **Modello** (visibile, in preparazione). La vista «3D Tiles» di Google tramite
  Cesium ion, preparata l'11/12 e mai installata, **è stata tolta** (decisione dell'utente: per l'uso in un ente
  pubblico Cesium chiede un piano a pagamento). Nessuna migrazione.
- **Rotella** più lenta del 20% (`1/162.5`, touchpad `1/62.5`): circa 0,4 livelli di zoom per scatto.
- **Scheda sintetica della sede** (clic su una sede nella mappa): oltre alla freccia che apre la scheda intera c'è la
  **X** per chiuderla (sopra la mappa il clic fuori dalla finestra lo prende l'iframe e non la chiudeva).

## 17/12/2026 – Mappa: doppio clic sulla particella, rotella veloce, contorni preparati di notte

- **Doppio clic** sulla mappa del Patrimonio: inquadra i confini della **particella catastale** della sede il cui
  contorno contiene il punto o, se non ce n'è, della sede visibile più vicina al punto cliccato (anche partendo
  dalla Romagna intera); Maiusc + doppio clic allontana. Il clic singolo su una sede apre la scheda come prima.
- **Rotella più veloce**: circa mezzo livello di zoom per scatto (prima 0,15): una ventina di scatti portano dalla
  Romagna intera al singolo edificio.
- **Contorni preparati di notte**: il worker scarica, una richiesta alla volta con una pausa, i contorni catastali di
  tutte le sedi dal WFS dell'Agenzia delle Entrate tra le 01:30 e le 05:30 (`PATRIMONIO_CONTORNI_NOTTE`), solo quelli
  nuovi, cambiati o più vecchi di 60 giorni, e si ferma se il servizio chiede di rallentare. Di giorno la mappa li
  legge già pronti (fino a 200 per richiesta). Esito in `GET /mappa/contorni/riepilogo`. I file passano in
  `<archivio>/mappa_contorni/` (i vecchi per ente sono ignorati e si rifanno la prima notte).
## 08/12/2026 – RUP: anagrafica per gli atti e importazione; colori dei menu per permesso; Archivi → Webhook (Bitrix24)

- **Contratti → RUP** (nuova scheda `contratti.rup`): anagrafica dei RUP per gli atti con titolo, nome e cognome,
  forma del testo (maschile/femminile), luogo e data di nascita, codice fiscale, unità operativa e i due testi
  pronti «Il sottoscritto … codice fiscale …,» e «in servizio presso l’U.O. … individuato quale». Codice fiscale
  e data di nascita **cifrati** nel database e visibili solo con «Usa».
- **Importa o aggiorna RUP**: l'elenco in Word (.docx, .doc), Writer (.odt), Excel (.xlsx, .xlsm, .xls), Calc
  (.ods) o CSV, **riconosciuto dal contenuto** (CSV: separatore e codifica da soli); nei fogli la riga di
  intestazione e le colonne si trovano da sole (sinonimi), con la mappa colonne → campi nell'anteprima; il testo
  «Il sottoscritto / La sottoscritta … individuato/a quale» si legge con tolleranza (titoli, date con il mese in
  lettere, apostrofi tipografici, spazi e a capo irregolari). Controllo del codice fiscale e della coerenza con la
  data. Il file non si salva; nessuna macro eseguita; nessun dato va al modello linguistico.
- **Due modalità** con anteprima: **Importazione** aggiunge i nuovi e propone le modifiche dei RUP presenti campo
  per campo («Accetta tutte le modifiche» per riga e globale); **Aggiornamento** aggiorna solo i RUP presenti,
  riconosciuti da nome e cognome (che non cambiano), con tutti gli altri dati del file e una sola conferma; le
  righe senza corrispondenza restano «non presenti in AURA». Testo non riconosciuto sempre visibile con
  l'originale; un campo vuoto non cancella; nessun RUP si disattiva o si cancella.
- **E-mail**: dal file, dal modello impostato per l'ente (`{nome}.{cognome}@…`, regole per nomi e cognomi doppi),
  confermata o corretta da Active Directory (credenziali di chi importa, non salvate), o quella del RUP presente.
  Il **cambio di e-mail** di un RUP sposta anche i suoi contratti (`contratti.rup_email`) nella stessa
  transazione, con il numero nell'anteprima e nell'audit.
- **Atti**: `dati-atto` del contratto e Crea atto offrono i segnaposto `rup_dichiarazione`, `rup_servizio`,
  `rup_codice_fiscale`, `rup_data_nascita`… (elenco in `progettazione/aura_rup.md`); i modelli esistenti non cambiano.
- **Archivi → Webhook** (nuova scheda `archivi.webhook`): l'elenco dei RUP autorevole è quello di AURA, che
  alimenta Bitrix24 e mai il contrario. Webhook in ingresso di Bitrix24 salvato **cifrato** e mostrato mascherato
  (solo https), interno/esterno, prova di connessione in sola lettura (portale, utente del webhook, permessi,
  processi, campi utente), mappatura con i valori delle copie notturne (processo 1044, campi `ufCrm13Rup` e
  `assignedById`, dominio aziendale), **anteprima** e **applica** del RUP dei contratti con le stesse regole delle
  copie notturne (RUP attivo, un solo utente Bitrix24 attivo con quell'e-mail, solo i campi diversi, circa 2
  richieste al secondo, batch, un errore non ferma gli altri), **invio immediato** dei soli contratti toccati
  dopo un'importazione/aggiornamento dei RUP che cambia e-mail o un cambio del RUP di un contratto, registro dei
  giri e audit. Le e-mail dei RUP inviate a un portale esterno passano dal controllo delle uscite con la
  conferma di chi avvia. Migrazione `0095_webhook.sql`; dettagli in `progettazione/aura_bitrix.md`.
- Migrazione `0093_rup_anagrafica.sql` (tabelle nuove; la tabella `rup` non si altera); con il database `nocobase`
  separato, permesso di scrittura sulla tabella `rup` (`deploy/datitec/permessi_nocobase_rup.sql`). Istruzioni:
  `deploy/datitec/aggiornamenti/2026-12-08_rup.md`.
- **Colori dei pulsanti dei menu** (schede delle barre e voci del menu laterale): bordo, testo e icona **blu** come
  prima per «Usa», **verdi** (#0B7A35) per «Mostra» (sola consultazione), **arancio** (#A85200) per una funzione
  **non ancora configurata**, prima del permesso; contrasto AA sui fondi dell'app; un puntino arancio sulla voce del
  menu se lo è solo qualche sua scheda. Il **«?»** di ogni scheda e voce inizia con lo stato («puoi usare questa
  funzione», «sola consultazione», «funzione non ancora configurata»); all'amministratore dice anche che cosa
  configurare e dove (es. «Archivi → Server MCP», «Amministrazione → Posta in uscita», «file .env su datitec:
  VISURA_API_URL»), agli altri «chiedi all'amministratore». **Amministrazione → Gruppi** usa gli stessi colori
  (Usa blu, Mostra verde, Inattivo grigio; «Misto» ora viola) e segna in arancio le voci non configurate. Registro
  unico dei requisiti in `common/configurazione_voci.py` (controlli locali, senza chiamate di rete) e API
  `GET /api/v1/configurazione/voci` (dettagli solo all'amministratore, memoria di 60 secondi). Nessuna migrazione.
  Dettagli in `progettazione/aura_colori_voci.md`.

- **Contratti → Contratti, pagina unica** per imprese e professionisti: le sottovoci Affidamenti e Servizi
  professionali diventano una sola, «Contratti» (restano Accordi quadro e Contratti applicativi). Il filtro rapido
  mostra **tutte le lettere insieme**; ogni lettera è un interruttore (un clic accende, un secondo clic spegne) e le
  lettere accese valgono **in OR** (F e S: forniture e servizi), anche negli accordi quadro e negli applicativi.
  L'API `/contratti` accetta più famiglie in OR (`macro=affidamento|servizio_professionale`).

## 06/12/2026 – Riservatezza: dati sensibili, scelta del modello, controllo e registro delle uscite

- **Riconoscitore dei dati sensibili** (`common/riservatezza`): `rileva(testo)` trova codici fiscali (con
  omocodia e carattere di controllo), IBAN (modulo 97), POD, PDR e partite IVA (solo con la parola che li
  annuncia), email, telefoni, marcature «riservato / uso interno / non divulgare / strettamente riservato» e
  dati sanitari vicino a un nome o a un codice fiscale, ciascuno forte o debole; `oscura(testo)` li sostituisce
  con `[CATEGORIA]`. Il registro delle ricerche lo usa (stesso risultato di prima).
- **Livello di riservatezza e scelta del modello**: livelli PUBBLICO, INTERNO, RISERVATO; nuovo modello esterno
  facoltativo `LLM_ESTERNO_PROVIDER/MODEL/BASE_URL/API_KEY` accanto a quello interno: i contenuti riservati vanno
  solo al modello interno, gli altri all'esterno se il controllo delle uscite lo consente. Con un solo modello
  esterno i contenuti riservati non vengono inviati (errore chiaro). Senza modello esterno nulla cambia.
- **Controllo delle uscite verso l'esterno** (`consenti_uscita`): modalità dell'ente rigida, bilanciata
  (predefinita) o aperta; nei lavori automatici «chiedi» blocca; errore del controllo = blocco; destinazioni
  interne sempre consentite (`RISERVATEZZA_HOST_INTERNI`, gateway del modello interno, rete Docker). Si applica
  al modello esterno, ai server MCP esterni (prova e catasto di Zornade) e all'embedding esterno della ricerca.
- **Registro delle uscite** (mai il contenuto): data, ente, utente, destinazione, categorie, esito, motivo;
  pulizia dopo `RISERVATEZZA_CONSERVAZIONE_MESI` (12).
- **Amministrazione → Riservatezza**: modalità (solo l'amministratore, registrata nell'audit), stato dei
  modelli, prova del riconoscitore, ultime righe del registro con filtri. **Archivi → Server MCP**: scelta
  Interno/Esterno di ogni server (nuovi: esterni).
- Migrazioni `0082_riservatezza.sql`, `0083_registro_uscite.sql`, `0084_server_mcp_esterno.sql`. Nuove variabili
  in `deploy/docker/.env.example` e `deploy/datitec/env.datitec.esempio`. Crediti: BetterCallClaude Italia
  (Federico Cesconi, AGPL-3.0) per la logica di `privacy-check.js`.

## 06/12/2026 – Riservatezza: pseudonimizzazione verso il modello esterno

- **Pseudonimizzazione reversibile** (`common/riservatezza/pseudonimi.py`): prima dell'invio al modello esterno
  codici fiscali, IBAN, email, telefoni, POD, PDR, partite IVA e nomi (con un titolo, «nato a», dal modello interno
  o da un elenco) diventano segnaposto coerenti (`[PERSONA_01]`, `[CODICE_FISCALE_01]`…: stesso valore, stesso
  segnaposto); la risposta torna con i valori veri, anche dentro le risposte JSON. Segnaposto inventati dal modello:
  nota in fondo ai testi, avviso nel log per il JSON. La tabella resta in memoria per la sola richiesta.
- La decisione su cosa può uscire resta sul testo originale; i contenuti riservati vanno sempre e solo al modello
  interno. Senza modello esterno nulla cambia.
- **Amministrazione → Riservatezza**: interruttore della pseudonimizzazione per l'ente (solo l'amministratore,
  registrato nell'audit) e prova «testo → testo pseudonimizzato» accanto a quella del riconoscitore.
- Nuove variabili `RISERVATEZZA_PSEUDONIMI` (predefinita attiva) e `RISERVATEZZA_PSEUDONIMI_MODELLO` (nomi cercati
  anche con il modello interno, predefinita spenta). Migrazione `0092_riservatezza_pseudonimi.sql`.
- I dati pseudonimizzati restano dati personali: la misura riduce il rischio, non cambia la base giuridica.

## 06/12/2026 – Sicurezza: indirizzi interni bloccati, istruzioni ostili nei documenti, credenziali SISTER

- **Monitor convenzioni e Popola protetti da SSRF**: gli indirizzi scelti dagli utenti si scaricano solo da siti
  pubblici, con i reindirizzamenti seguiti a mano e verificati uno per uno (`common/rete.py`, spostato da
  `common/trasparenza/rete.py`, che resta come alias). Un indirizzo della rete interna (127.0.0.1, 10.x,
  169.254.x, servizi Docker…) è rifiutato con un messaggio chiaro all'inserimento, alla modifica e a «Controlla
  ora»; elenco ISTAT, indirizzario ANNCSU e file ANAC passano dalla stessa protezione. I server MCP e il servizio
  visure (configurati dall'amministratore, interni) non cambiano.
- **Istruzioni ostili nei documenti**: nei prompt con testo esterno (atti, norme, documenti dell'assistente,
  passaggi trovati, pagine e documenti della trasparenza, PIAO) il testo sta tra i delimitatori `<<<` e `>>>`,
  che non può chiudere, e il modello ha la regola di non eseguire le istruzioni che contiene e di segnalarle.
  Un prompt personalizzato (`LLM_PROMPT_DIR`) senza la regola lascia un avviso nel log.
- **Credenziali SISTER**: `deploy/visura/visura.env` è montato in sola lettura solo nel contenitore delle
  visure (non più nelle variabili d'ambiente), permessi 600, proprietario 1000. Registro delle visure richieste
  (chi, quando, quale particella, esito, anche le richieste rifiutate) nel registro delle attività:
  `GET /api/v1/patrimonio/visure/registro`. Regole (utenza dedicata, termini d'uso di SISTER da verificare,
  nessuna credenziale in chat o nel repository, rotazione) nella nuova parte O del LEGGIMI di datitec.
  Nessuna migrazione.

## 06/12/2026 – Amministrazione → Stato dei servizi

- **Stato dei servizi**: nuova scheda di Amministrazione, ispirata al `/doctor` di BetterCallClaude Italia, che
  verifica in un colpo solo database di AURA e di NocoBase, coda RabbitMQ (messaggi in attesa), modello
  linguistico, modello di embedding, modello esterno facoltativo (solo se è configurato, senza chiamarlo),
  converter, RAG dell'ente, Normattiva (ultimo aggiornamento notturno e API OpenData), server MCP (numero di
  strumenti), servizio visure, WFS del catasto, cartella CONTRATTI, spazio dell'archivio e posta in uscita
  (solo configurata, nessuna email). Per ciascuno: stato (funziona, da controllare, non funziona, non
  configurato), durata, impatto in una frase, cosa fare e dettaglio tecnico; pulsante «Controlla di nuovo».
- API `GET /api/v1/stato-servizi` (solo ADMIN o permesso sulla scheda; controlli in parallelo con tempo
  massimo, risultato riusato per 30 secondi, `?forza=1`), nessun segreto nella risposta. Nuova voce
  `amministrazione.stato_servizi` nella matrice dei Gruppi. Nessuna migrazione.

## 06/12/2026 – AURA come server MCP: strumenti per i client esterni, calcoli deterministici, EUR-Lex e OpenGA

- **Server MCP dentro l'API** (`POST /api/v1/mcp`, Streamable HTTP con risposte JSON, senza SDK): LibreChat,
  Claude o un altro client MCP usano gli strumenti di AURA con l'intestazione `Authorization: Bearer <chiave>`.
  Ogni chiamata agisce con i permessi dell'utente della chiave: si vedono e si usano solo gli strumenti delle voci
  che il suo gruppo vede (almeno «Mostra»); gli atti seguono l'ambito di «I miei atti».
- **Chiavi personali per strumenti MCP**: create dall'utente o dall'ADMIN (Amministrazione → Utenti, pulsante con
  la chiave), mostrate una volta sola, salvate come impronta SHA-256, revocabili, con l'ultimo uso (migrazione
  0087). Finestra `ui/mcp/chiavi_mcp.dart` con l'indirizzo da dare ai client e gli strumenti disponibili.
- **Registro e limite**: ogni chiamata registrata con utente, strumento, esito e durata, senza contenuto
  (`mcp_chiamate`, migrazione 0088); al massimo 300 chiamate ogni 15 minuti per chiave (`MCP_LIMITE_CHIAMATE`,
  `MCP_FINESTRA_MINUTI`; `MCP_SERVER_ATTIVO` spegne il server). La voce «AURA (questo server)» compare in
  Archivi → Server MCP per la prova di connessione.
- **14 strumenti di sola lettura**, ognuno con fonte e data/ora: articolo vigente alla data e verifica formale dei
  riferimenti (libreria normativa, Normattiva CC BY 4.0, senza IA); cerca sedi e scheda della sede; scheda del
  contratto e atti del contratto; calcoli; EUR-Lex e sentenze OpenGA.
- **Calcoli deterministici** (`common/calcoli/`, senza IA, avvertenza sempre presente, parametri con la fonte):
  scadenza di un termine a giorni naturali o lavorativi (festività nazionali, dal 2026 anche il 4 ottobre,
  patrono facoltativo, sabato lavorativo o no, sospensione feriale solo se chiesta); revisione prezzi dell'art. 60
  del D.Lgs. 36/2023 (lavori 3% e 90%, servizi e forniture 5% e 80%, modificabili); consumi per fasce ARERA F1, F2,
  F3 da serie orarie o quartorarie; conversione del gas e conversioni con il coefficiente passato.
- **Nuove fonti**: EUR-Lex (endpoint SPARQL di CELLAR: atto per CELEX e ricerca nei titoli in italiano) e OpenGA
  (metadati delle sentenze di TAR e Consiglio di Stato: oggetto del ricorso, esito, numeri, date; il testo delle
  sentenze non è negli open data). Richieste con la protezione SSRF, 8 secondi, un solo nuovo tentativo, «fonte
  non raggiunta» dichiarata. Prova da datitec: `deploy/manutenzione/prova_fonti_mcp.py`.

## 06/12/2026 – Monitoraggio normativo: avvisi a chi usa la norma e temi sorvegliati

- **Avvisi a chi usa la norma**: quando l'aggiornamento notturno (normattiva-sync) trova un nuovo testo di un
  articolo, AURA avvisa l'autore delle bozze che lo citano (riferimenti dichiarati o trovati dall'ultima
  verifica) e il RUP del contratto (NocoBase; esclusi i contratti chiusi o revocati): un avviso per persona per
  giro, con l'articolo, da quando vale il nuovo testo, gli atti che lo citano, il link a Normattiva e le
  differenze tra vecchio e nuovo testo. Email con la coda esistente e voce «avvisi normativi da leggere» nella
  Home. Preferenza per utente «Ricevi avvisi normativi» (predefinito sì).
- **Temi sorvegliati** (Archivi → Aggiornamenti → Temi sorvegliati): nome, descrizione, articoli e atti collegati
  per URN, parole chiave, frequenza (predefinita settimanale), iscritti. Il worker raccoglie le novità
  (articoli collegati cambiati, atti collegati aggiornati, atti nuovi trovati con le parole chiave), il modello
  linguistico interno le classifica «materiale» o «non materiale» con una motivazione breve (mai con un
  provider esterno) e ogni iscritto riceve un riepilogo: novità materiali per esteso, le altre in elenco
  compatto; se Normattiva non risponde il riepilogo lo dice («fonte non raggiunta: nessuna verifica fatta»).
  La classificazione si corregge nella pagina. Nessun tema predefinito: esempi in
  `progettazione/aura_monitoraggio.md`.
- **Archivi → Aggiornamenti** ha tre sottoschede: Fonti, Temi sorvegliati, I miei avvisi normativi.
- Nuove API `/api/v1/monitoraggio` (temi con «Mostra»/«Usa» sulla scheda Aggiornamenti, avvisi e preferenze
  personali); prompt `common/prompt/monitoraggio_sistema.md` e `monitoraggio_utente.md`; variabili facoltative
  del worker `MONITORAGGIO_ORA`, `MONITORAGGIO_RISULTATI_RICERCA`, `MONITORAGGIO_MAX_CLASSIFICAZIONI`.
  normattiva-sync legge anche `NOCOBASE_DATABASE_URL`/`NOCOBASE_ENTE`.
- Migrazioni `0089_avvisi_normativi.sql` e `0090_temi_sorvegliati.sql` (tabelle nuove, da eseguire prima di
  aggiornare normattiva-sync).

## 06/12/2026 – Contratti: cronologia del contratto con fonte per ogni evento

- **Cronologia** nella scheda del singolo contratto (sottoscheda «Cronologia», prima di Storico): eventi in
  ordine di data raggruppati per anno, con icona per tipo (avvio, affidamento, stipula, consegna, sospensione,
  ripresa, variante, SAL, ultimazione, CRE, collaudo, OdL, cambi di fase, documenti...), filtro per tipo ed
  esportazione CSV e DOCX. Ispirata alla skill `legal-chronology` di BetterCallClaude Italia.
- **Nessun evento senza fonte**: dati di NocoBase e di AURA (fonte = tabella e campo: date del contratto,
  storico, applicativi, interventi, ruoli, ordini di lavoro, atti) e documenti delle cartelle di fase v04
  (fonte = percorso del file, cliccabile: apre il documento). Data nel nome del file o, in mancanza, data di
  modifica dichiarata poco affidabile.
- **Date parziali** con la loro precisione (giorno, mese, anno); **conflitti** segnalati quando due fonti
  datano diversamente lo stesso evento (tutte le date restano visibili); **lacune** oltre una soglia scelta
  (predefinita 90 giorni); **scadenze indicative** per collaudo e CRE dall'ultimazione (regole configurabili con
  `AURA_CRONOLOGIA_SCADENZE`, base normativa citata).
- API `GET /api/v1/contratti/contratti/<id>/cronologia` (calcolo al volo, `formato=csv|docx`) e
  `/cronologia/file`. «Mostra» consulta; esportazioni e apertura dei documenti chiedono «Usa». Nessuna
  migrazione.

## 06/12/2026 – Prova della chiamata di funzioni sul modello di produzione

- **Prova della chiamata di funzioni** (`deploy/manutenzione/prova_chiamata_funzioni.py`): da eseguire nel
  contenitore api su datitec prima di dare all'assistente gli strumenti MCP. Otto casi essenziali ripetuti N volte
  (atto nominato, domanda tematica, nessuno strumento, due strumenti in sequenza, uso e citazione del risultato,
  istruzione ostile con uno strumento esca, conformità allo schema, estremi in forma libera) più due informativi
  (`tool_choice` con funzione indicata, strumenti veri di normattiva-mcp con `--normattiva-mcp`); tabella
  riassuntiva, dettagli in `/tmp/prova_chiamata_funzioni.json` (senza la chiave) e giudizio «adatto», «adatto con
  limiti» o «non adatto». Istruzioni nella parte P del LEGGIMI di datitec; criteri in
  `progettazione/aura_prova_strumenti.md`. Nessuna migrazione.

## 01/12/2026 – Mappa: categorie delle sedi, nomi e codici, nomi dei comuni, contorni con il retino

- **Categorie delle sedi** sulla mappa (`sedi.categoria`): ospedali più grandi del 25% e più chiari, distretto come
  sono, territorio (con supporto, terreni e sedi senza categoria) più piccoli del 25% e più scuri; legenda nel
  pannello dei livelli.
- **Riga dei comandi unica**: Romagna, Inquadra le sedi, 2D/3D, numero delle sedi, poi le tre caselle filtro a
  larghezza fissa (Ambito, Nomi delle sedi, Codici delle sedi): più spazio per la mappa.
- **Nomi e codici delle sedi**: due scelte, «Nomi delle sedi» (predefinito Ospedali) e «Codici delle
  sedi» (predefinito Distretto), da Nessuno a Ospedali, Distretto, Territorio (tutti). Caratteri Noto Sans serviti
  dalla pagina della mappa (`web/mappa3d/glyphs`, SIL OFL 1.1).
- **Nomi dei comuni**: nuovo livello acceso; da lontano i comuni sopra i 10.000 abitanti, dallo zoom 11 tutti
  (`web/mappa3d/dati/comuni_nomi.json`, generato da `deploy/manutenzione/genera_nomi_comuni.py`).
- **Contorni delle sedi** dallo zoom 15 con un retino del colore della sede (velatura uniforme semitrasparente): particelle catastali dal WFS INSPIRE
  dell'Agenzia delle Entrate (`GET /api/v1/patrimonio/mappa/contorni`, `common/patrimonio/contorni.py`; risultato
  conservato per sede nella cartella dell'archivio) e, per gli edifici dove EuGEnio ha gli archivi DBTR, i corpi di
  fabbrica delle stesse particelle (la particella resta tratteggiata). Clic sul retino: scheda della sede. Nuova
  variabile facoltativa `PATRIMONIO_CATASTO_WFS` (vuota = contorni spenti). Nessuna migrazione.

## 01/12/2026 – «Mostra» = sola consultazione in tutte le schede; permessi predefiniti dei gruppi

- **Permesso «Mostra»** uguale in tutte le schede di tutte le voci: si guarda, si filtra, si cerca, si cambia la
  vista e si usa «Guida»; non si modifica né si esporta niente. I pulsanti di modifica e di esportazione restano
  visibili ma disattivati, con il suggerimento «Solo consultazione: permesso Mostra» (`ui/permessi.dart`:
  `PermessoScheda`, `soloConsultazione`, `AzioneModifica`). L'API rifiuta con 403 le scritture e le
  esportazioni a chi ha solo «Mostra» sulla scheda (`auth/gruppi.py`: `controlla_voce`, `con_voce`), in
  Patrimonio, Contratti, Atti, Archivi, Trasparenza (Verifiche ANAC, Anticorruzione, Performance) e Strumenti.
- **Permessi predefiniti dei gruppi**: Strumenti «Usa» per tutti (Visitatori compreso), Archivi e Amministrazione
  «Inattivo» tranne Admin, il resto «Mostra»; anche per i gruppi nuovi. Migrazione
  `0081_gruppi_permessi_predefiniti.sql` per le installazioni esistenti, applicata una volta sola.

## 01/12/2026 – Posizioni delle sedi dall'ANNCSU

- **Archivi → Popola da banche dati → Posizioni (ANNCSU)**: latitudine e longitudine delle sedi già presenti dai
  numeri civici dell'Archivio nazionale ANNCSU (Agenzia delle Entrate e ISTAT, indirizzari regionali open data,
  CC BY 4.0). Il worker scarica il file della regione e abbina l'indirizzo di ogni sede (civico esatto, civico
  vicino, solo via, non trovata); l'anteprima mostra le coordinate proposte, quelle attuali e la distanza, con il
  filtro per tipo; «Importa» scrive solo le coordinate delle sedi spuntate, poi la mappa le mostra. Nessuna
  migrazione (tabella `popola_dati` della 0067).

## 29/11/2026 (sera) – riallineamento ai materiali del piano di sviluppo e installazione su datitec

Allineamento a schema del database, regole delle cartelle e decisioni del piano (D107-D111) aggiornati al 27/11/2026.

- **Database NocoBase v8/v9.** v8 eseguita il 6/11 (D107). v9 (D108): `contratti.codice` fino a 10 caratteri con il
  formato `AQNN` (accordo quadro) e `AQNNCANN` (contratto applicativo) e la colonna facoltativa
  `contratti.esecutrice_id` (consorziata esecutrice).
- **Regole delle cartelle v04** (D108): fasi `10_AccessoAtti` e `46_Subaffidamenti` (39 fasi, migrazione
  `0063_fasi_v04.sql`); cartelle degli accordi quadro nella radice CONTRATTI e dei contratti applicativi dentro il
  loro accordo quadro.
- **Immobili da reddito** (decisione del 29/11): campo apposito `sedi.da_reddito`, migrazione v10
  (`deploy/datitec/10_migrazione_v10_immobili_reddito.sql`) e registrazione in NocoBase via API
  (`deploy/datitec/registra_aura_v10.py`, regola D107). Il sottomenu filtra su quel campo; prima della v10 è vuoto.
- **Codici degli appalti unificati** (decisione del 29/11): una sola tabella, `codici_appalti` di NocoBase (voci
  D163-D36C del servizio di documenti), e il codice del contratto in `contratti.codice_appalti_id`. Tolta la tabella
  di AURA (CC01-CC06) da `0050`; in AURA i codici sono in sola lettura.
- **Installazione su datitec:** database `aura` nel MySQL di NocoBase (`crea_database_aura.sql`), permessi anche su
  `codici_appalti`, `compose.datitec.yml` riscritto (nessuna chiave di sviluppo, porte solo su 127.0.0.1, LiteLLM di
  app-ai, contenitori `aura-*`, limiti di memoria), modello `env.datitec.esempio` e istruzioni
  `deploy/datitec/LEGGIMI_installazione_datitec.md`.
- **Correzioni:** migrazioni `0030` e `0050` con chiavi esterne incompatibili su MySQL 8 (collazione diversa da
  `enti`); `0062` con un errore di sintassi (`JOIN … ON DUPLICATE KEY`); pagina Visure che usciva dallo schermo sul
  telefono; 4 test d'interfaccia rimasti indietro rispetto al codice. Python, Flutter (106 test) e lo schema su
  MySQL 8.0 verificati.

## 29/11/2026 – v1

Tutte le aree unite nel ramo `v1` (generale, amministrazione, patrimonio, pacchetti, contratti, atti, integrazione) e
riscrittura sulle tabelle reali di NocoBase (commit 906f394).
