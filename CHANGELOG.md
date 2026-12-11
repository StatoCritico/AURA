# Novità di AURA

AURA – Azienda USL Risorse e Automazione: fork di [atti-pa](https://github.com/francesco74/atti-pa) per l'Ufficio
tecnico dell'AUSL della Romagna (AGPL-3.0). Ramo principale `v1`. Le novità di atti-pa a monte non sono elencate qui.

## 11/12/2026 – Contratti: CIG e CUP separati, proposte dei RUP e presa in carico (ramo `aura/contratti-proposte`)

- **Cambio di regola** (decisione dell'utente del 10/12): dal database unico AURA modifica la struttura di
  `contratti`, ma solo **aggiungendo colonne vuote** (migrazione 0098): oggetto del RUP ed esteso, ambito, DEC,
  referente amministrativo, importi (base, opzioni, sicurezza, incentivi, oneri %), procedura, operatori invitati,
  provvedimento, finanziamento, incentivi, stipula, durata, CUI, `data_avvio_procedura` se mancava. Trigger,
  storico e copie notturne continuano a funzionare.
- **Tre oggetti**: `oggetto_rup`, `oggetto_esteso` (il titolo ne prende i primi 255 caratteri) e
  `oggetto_compatto` (= `oggetto_breve`, nome della cartella).
- **CIG**: tabella `cig`, più CIG per contratto, un CIG in un solo contratto (409 se è di un altro), un solo
  principale (= `contratti.cig`); controllo del codice SmartCIG, SIMOG e PCP con le correzioni possibili.
- **CUP**: anagrafica `cup` e collegamento `contratti_cup` (più CUP per contratto, lo stesso CUP su più contratti
  del progetto), principale = `contratti.cup`.
- **Via `contratti_aura`**: la data di nascita è `contratti.data_avvio_procedura`.
- **Proposte RUP** (scheda `contratti.proposte`, migrazione 0099): il RUP compila uno o più moduli, **Salva** quando
  vuole e preme **Crea**: i campi mancanti o errati tornano in rosso; se è tutto giusto il modulo passa agli
  amministrativi, avvisati per e-mail.
- **Presa in carico** (scheda `contratti.presa_in_carico`): gli amministrativi prendono il modulo, validano o
  modificano oggetto esteso e compatto, lo respingono al RUP (con il motivo) o **creano il contratto** assegnandolo
  a sé o a un collega (sigla dell'assegnatario, `users.sigla_contratti`): codice dal database, cartella sul server
  (regole v04, anche AQ e contratti applicativi) con `01_Istruttoria` e `03_Invito`, **moduli RUP e DEC** in ODT
  (testi in bozza, da validare), e-mail al RUP e all'assegnatario.
- Accordi quadro e contratti applicativi solo di categoria L o S (controllo in AURA).
- Istruzioni: `deploy/datitec/aggiornamenti/2026-12-11_contratti_proposte.md`; ipotesi in `DOMANDE_contratti.md`.
- **Decisioni dell'utente dell'11/12 (ore 00:39)**, che cambiano quanto sopra:
  - le proposte le scrive **solo chi è già RUP** (tabella `rup`), per sé stesso: altrimenti 403 e un messaggio al
    posto di «Nuovo modulo»; se alla creazione il RUP non è più attivo → errore (niente contratti senza RUP);
  - il RUP scrive solo l'**oggetto con parole sue**; l'amministrativo modifica solo l'**oggetto esteso**
    (precompilato con quello del RUP) e lo **conferma** prima di creare; l'**oggetto compatto è generato** da AURA,
    con l'anteprima; niente più note dell'ufficio né **sedi** nel modulo;
  - **Presa in carico** si apre sulle proposte da prendere in carico; la proposta scelta ha tre pulsanti:
    **Prendi in carico**, **Assegna a collega** (e-mail al collega) e **Crea contratto**, che usa l'assegnatario già
    scelto e, se la proposta non è presa né assegnata, lo dice in un popup senza creare nulla;
  - al posto dei moduli RUP e DEC, le **dichiarazioni di assenza di conflitto di interessi** del RUP e del DEC (DL
    per i lavori), segnaposto senza codice fiscale né data di nascita, pronti per i modelli dell'ufficio
    (`AURA_MODELLI_DICHIARAZIONI`);
  - migrazione 0099 con la colonna `oggetto_confermato_il` (rieseguibile).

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
