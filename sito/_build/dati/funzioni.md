# AURA – schede tecniche delle funzioni (per gli autori dei contenuti)

Inventario del 19/12/2026 (agente «inventario»). Serve a chi scrive Guida, Manuale, «AURA per…»,
Assistente AI e Installazione: **cosa fa davvero ogni voce**, con i nomi esatti di pulsanti e campi.
Tra parentesi la **fonte** di ogni affermazione (percorsi relativi a `/home/claude/aura`; «progetto» =
documenti del progetto AURA o conversazioni di consegna, non leggibili nel codice locale).
Voci, schede e sotto-schede con ancore: `sito/_build/dati/menu.json`.

Regole di scrittura per il sito (SPEC): versione **generale**; mai citare il primo ente, i suoi server,
persone o codici reali. Dove il codice ha un nome locale (es. pulsante del territorio della Mappa, categorie
«Alluvione» e «PNRR», ambiti «sei») scrivere in forma generica (vedi «Dubbi» in fondo).

---

## 0. Concetti comuni

### 0.1 Menu, schede, permessi
- Menu verticale a sinistra (voci), barra di schede orizzontale in alto (`BarraSchede`), dentro alcune schede
  una seconda riga (`BarraSecondaria`) con sotto-voci, filtri ed «Elenco / Scheda singola»
  (ui/comuni.dart, ui/patrimonio/pagina_tabella.dart).
- Ordine delle voci: AURA-Home, Patrimonio, Contratti, Atti, Manutenzione, Energia, Archivi, Trasparenza,
  Strumenti, Amministrazione (stato/voci_menu.dart; ui/home_shell.dart).
- **Gruppi** (un utente = un gruppo): Admin, Amministrativi, RUP, Tecnici, Energia, Provveditore, Visitatori
  (common/gruppi.py `PREDEFINITI`). Admin ha sempre tutto «Usa» e non si elimina; Visitatori non ha ruoli: chi
  entra la prima volta con Active Directory o Keycloak finisce lì (common/gruppi.py docstring).
- **Permesso per scheda**: `Usa` (usa per intero), `Mostra` (sola consultazione: le modifiche sono
  disattivate), `Inattivo` (la scheda non compare). Le voci senza schede (Home, Manutenzione, Energia) hanno il
  permesso sulla voce. Una voce principale compare se almeno una scheda compare; in Gruppi la cella principale
  mostra «Misto» se le schede hanno permessi diversi (common/gruppi.py; ui/admin/gruppi.dart).
- **Permessi iniziali** per i gruppi diversi da Admin: Strumenti «Usa» per tutti (Visitatori compresi),
  Archivi e Amministrazione «Inattivo», il resto «Mostra» (common/gruppi.py `PREDEFINITI_VOCI`).
- **Ruoli interni** derivati dal gruppo (ereditati da atti-pa): Amministrativi = redattore, trasparenza,
  referente anticorruzione, responsabile performance; RUP = redattore, controllore, referente anticorruzione;
  Tecnici ed Energia = redattore; Provveditore = redattore, controllore, gestore dei modelli
  (common/gruppi.py `PREDEFINITI`). I ruoli decidono alcune schede di Atti e Trasparenza (ui/atti_page.dart;
  ui/trasparenza_area_page.dart).
- **Colori dei pulsanti** delle voci e schede: Usa blu #35618E, Mostra verde #0B7A35, non configurata arancio
  #A85200, inattivo grigio #757575 (SPEC; ui/colori_voci.dart). Arancio = la funzione manca di
  configurazione: l'amministratore vede che cosa manca e dove si configura (stato/configurazione_voci.dart,
  `GET /api/v1/configurazione/voci`).
- **Modalità guida**: il pulsante «Guida» a destra dell'ultima scheda; poi un clic su una voce o un controllo
  ne apre la guida in una finestra mobile; Esc annulla, Invio apre la guida della sezione
  (ui/guida.dart). I suggerimenti compaiono dopo 0,2 s di sosta del puntatore (ui/guida.dart).
- **Elenco / Scheda singola**: elenco con tutte le colonne, ordinamento, un clic seleziona la cella e
  battendo si scrive, cambiando cella si salva; il doppio clic entra nel testo; copia, incolla, taglia, riempi, trascina, annulla in alto e nel tasto
  destro; filtro automatico dalla freccia dell'intestazione; «Nuovo» in basso a destra; «Vai a scheda» (in alto o tasto destro) apre la scheda singola con
  «Precedente» e «Successiva»; nella scheda Invio o il cambio di campo salvano, Esc annulla, caselle grigie in sola lettura
  (ui/comune/excel.dart, filtro_excel.dart, tabella_scheda.dart; ui/patrimonio/griglia.dart).
- **Un indirizzo per ogni pagina**: `/vai/<voce>/<scheda>/…`, con `?id=` la scheda di una riga; catena in alto a destra per copiarlo
  (lib/stato/percorso.dart; common/collegamenti.py per le e-mail).
- **Menu utente** (avatar in basso a sinistra): Il mio profilo, Avvisi normativi, Chiavi per strumenti MCP,
  Richieste da approvare, Assistenza (se configurata), Cambia la password (solo utenti locali), Secondo fattore
  (solo amministratori), Informazioni e licenza, Esci (ui/home_shell.dart righe 474-484).

### 0.2 Archivio dei file
- Cartella dei contratti montata sul server (`AURA_ARCHIVIO_CONTRATTI`); la radice contiene le cartelle dei
  contratti, struttura `AA\X\AAXNN_SIGLA_OggettoBreve\NN_Fase`; accordi quadro `AQNN_Oggetto` nella radice e
  applicativi `AQNN_Oggetto\AQNNCANN_Oggetto` (COORDINAMENTO_AGENTI.md; ui/admin/percorsi.dart).
- Sottocartelle configurabili in Amministrazione → Percorsi: catasto, visure (predefinita `VISURE`, per
  ambito `<numero>_<Nome>` e sede `<CODICE>_<Denominazione>`), energia, normativa (copia degli atti normativi)
  (progettazione/aura_visure_sister.md; CHANGELOG.md 18/12 «Archivio in file»).

---

## 1. AURA-Home
- Pagina iniziale dopo l'accesso: saluto, messaggio dell'amministratore dell'ente, «cose da fare» con la voce
  del menu dove si fanno, schede «I tuoi moduli» (solo voci attive) (ui/home_page.dart; ui/home_shell.dart).
- Se l'utente non ha altre voci, Home c'è comunque (ui/home_shell.dart `_voci`).
- Avvisi normativi: compaiono nella Home e nel menu utente quando cambia un articolo citato in un atto in
  lavorazione (progetto: conversazione OdL/assistenti, risposta «cosa sono gli avvisi normativi»;
  ui/home_shell.dart `_avvisiNormativi`).

## 2. Patrimonio (ui/patrimonio/)

Ordine delle schede (19/12/2026): Mappa, Sedi, Identifica, Ambiti, Comuni, Padiglioni, Catasto, Visure,
Rendicontazioni (Sedi subito a destra di Mappa; ui/patrimonio/navigazione.dart `paginePatrimonio`).

### 2.1 Mappa (`patrimonio.mappa`)
- Mappa MapLibre (pagina «Modelli 3D» di EuGEnio) in un riquadro; comandi a fianco, nessun controllo sopra la
  mappa (ui/patrimonio/mappa_page.dart).
- **Livelli** (pannello): Sfondo «Ortofoto AGEA» (tutta Italia, voli 2022-2024, 20 cm) e «Mappa
  (OpenStreetMap)»; «Confini amministrativi» (regioni; province da zoom 7; comuni da zoom 9, ISTAT); «Nomi dei
  comuni»; Sedi per tipo (edifici cerchi azzurri, ad anello da vicino; terreni rombi verdi), «Sedi dismesse»
  (grigio), «Contorni delle sedi» (retino su particelle catastali e corpi degli edifici); Catasto: «Particelle
  catastali», «Contorni degli edifici»; Vista 3D (mappa_page.dart righe ~300-370).
- **Categorie**: ospedali più grandi e chiari, distretto normale, territorio più piccoli e scuri; scelta di
  scrivere sulla mappa nomi e codici delle sedi fino a un livello (mappa_page.dart docstring).
- **Viste** 2D, 3D (edifici estrusi dallo zoom 15 dove ci sono gli archivi 3D; Ctrl + trascinamento ruota e
  inclina), **Modello** (tetti disegnati o stimati e finestre indicative) (mappa_page.dart).
- Comandi: «Filtra per ambito», pulsante di inquadramento del territorio (nome breve del territorio dal
  Profilo dell'ente; «Territorio» se vuoto), «Inquadra le sedi», contatore «N sedi sulla mappa»; sotto, il
  riepilogo delle sedi senza coordinate (mappa_page.dart).
- Clic su una sede → **scheda sintetica** con la freccia verso la scheda singola in Sedi e la X
  (ui/patrimonio/scheda_sintetica.dart).

### 2.2 Identifica (`patrimonio.identifica`)
Flusso (ui/patrimonio/identifica_page.dart docstring e testi):
1. «Sede da correggere (codice o nome)» (anche dalla scheda di una sede con «Correggi sulla mappa»).
2. AURA carica dal WFS dell'Agenzia delle Entrate le particelle attorno alla sede (±350 m). Colori: azzurro
   della sede, verde da aggiungere, rosso da togliere, arancio di un'altra sede.
3. Clic su una particella: aggiunge o toglie; clic su un edificio: la sua particella; Maiuscolo + trascinamento:
   rettangolo; il segnaposto si trascina per spostare il punto della sede («Punto al centro della mappa»).
4. Per le particelle aggiunte: «Subalterni (es. 1-5, 8)» (vuoto = una riga senza subalterno).
5. «Anteprima e conferma…»: elenco delle operazioni con caselle (righe nuove o chiuse del catasto, particelle
   incluse/escluse dal contorno, punto); facoltativo «Chiedi le visure delle particelle aggiunte». Serve «Usa».
6. «Annulla le scelte» per ripartire. Il contorno della sede si ricalcola subito.

### 2.3 Ambiti, Comuni, Padiglioni, Catasto
- Tabelle con Elenco/Scheda singola, «Vai a scheda» / «Vai a scheda…» (con una riga selezionata apre la sua
  scheda; senza, chiede l'oggetto anche di un'altra pagina), categoria superiore come filtro (Comuni: Ambito;
  Padiglioni: «Sede (solo divise in padiglioni)»; Catasto: Sede) (ui/patrimonio/patrimonio_page.dart;
  pagina_tabella.dart).
- Griglia come Excel: un clic attiva la cella, cambiando cella si salva; «Ricarica», «Filtri per colonna», «Annulla» (ultima modifica),
  «Elimina» (chiusura logica delle righe spuntate), «Nuovo» in basso a destra, completamento mentre si scrive, menu «Scarica» in Excel, LibreOffice o CSV, «Reimporta il
  foglio modificato…» con «Anteprima dell'importazione» e «Applica» (ui/patrimonio/griglia.dart).
- Nessuna riga si cancella: si chiude (validità) (COORDINAMENTO_AGENTI.md; common/dati_ente).

### 2.4 Sedi
- Sotto-voci: Immobili (edifici non dismessi), Terreni, Immobili da reddito (campo «da reddito»), Fabbricati
  dismessi; filtri Ambito e Comune (patrimonio_page.dart `SediPatrimonio`).
- Dalla scheda: «Catasto della sede», «Padiglioni», «Correggi sulla mappa» (patrimonio_page.dart `_azioni`).
- **Superfici** oggi nella sede: interna, pavimentata, verde, scoperta, catastale (la lorda è nascosta)
  (common/dati_ente/modelli.py righe 165-193). Il progetto ha una **proposta** di nomenclatura urbanistica
  (Superficie totale, sedime, viabilità, parcheggi, verde, netta interna, terrazze/balconi, portici; quadratura
  con il lotto) non ancora nel codice: nel sito presentarla solo se confermata (progetto:
  claude/AURA_superfici_sedi.md, conversazione «Superfici sedi Aura»).

### 2.5 Visure (`patrimonio.visure`)
Quattro schede e, sopra, la barra di stato della sessione (stato, scadenza) (ui/patrimonio/visure_page.dart).
- **Accedi**: «Canale» = SISTER dell'ente o Consultazione personale; «Apri l'accesso»: nel riquadro c'è la
  pagina dell'Agenzia; si entra con il proprio SPID (qualunque gestore) o la CIE come sul sito. Fare clic nel
  riquadro per usare mouse e tastiera; «Indietro», «Ricarica», «Esci» agiscono sulla pagina dell'Agenzia.
  Messaggio finale «Accesso riuscito: passa alla scheda Scarica». AURA e il servizio non chiedono né
  conservano credenziali; i tasti non sono registrati (ui/guida.dart guida «Accedi»; visure_accesso.dart;
  progettazione/aura_visure_sister.md).
- **Scarica**: 1. Sedi (filtri Ambito, Comune, In uso/Dismesse/Tutte); 2. Documenti (visura aggiornata e
  storica PDF e XML, planimetria, elaborato planimetrico, mappa, mappa vettoriale dove disponibile) e catasto
  (Fabbricati e terreni / Fabbricati / Terreni); 3. Scarico: «Scarica (N sedi)», «Scarica tutti i miei immobili»
  (Consultazione personale: file nella cartella `_prove` dell'utente), «Ferma», «Nuovo scarico», contatori ok /
  non disponibili / errori (visure_scarica.dart).
- **Archivio**: Ambito, Sede (o «Le mie prove (Consultazione personale)»), «Rileggi la cartella», file per
  sottocartella con «Scarica il file» (visure_archivio.dart).
- **Allinea dati**: «Leggi la cartella» → «Controlla le differenze» (unità nuove, modificate…) → «Avanti» →
  «Conferma» / «Aggiorna il catasto» (visure_page.dart `_Allinea`).
- Sessioni: una per utente, al massimo 4 insieme (`VISURE_SESSIONI_MASSIME`), chiusa dopo 30 minuti di
  inattività, file temporanei conservati 24 ore, pausa 3 s tra i documenti (docker-compose.yml servizio
  `visure`; aura_visure_sister.md).
- Registro delle visure nel registro delle attività (chi, quando, particella, esito, anche rifiutate)
  (progettazione/aura_sicurezza.md C7).
- Nota termini d'uso: l'automazione di SISTER va verificata con la convenzione dell'ente; il servizio non va
  avviato senza esito scritto (aura_sicurezza.md C7). Nel sito: «verificare la convenzione SISTER dell'ente».

### 2.6 Rendicontazioni — **in arrivo** («Lavori in corso», patrimonio_page.dart).

## 3. Contratti (ui/contratti/)

Ordine delle schede (19/12/2026): Contratti (prima scheda), Nuovi affidamenti, Tipi di contratto, Codici, Tipi di ruolo,
Classificazioni, Categorie, Operatori, RUP, Assistenti (ui/contratti/contratti_page.dart `schede`).

### 3.1 Codici dei contratti (common/dati_ente/modelli.py `FORMATO_CODICE_CONTRATTO`, `CATEGORIE_CONTRATTO`; progettazione/aura_contratti.md)
| Famiglia | Codice | Esempio |
|---|---|---|
| Contratto diretto / affidamento | `AAXNN`: anno a 2 cifre, lettera della categoria, progressivo (2-3 cifre) | 26L05 |
| Accordo quadro (tipo AQ) | `AQNN` | AQ03 |
| Contratto applicativo (tipo CA) | `AQNNCANN` | AQ03CA04 |
| Gara (tipo BG) | `AAGNN` (G solo nel codice, la categoria resta quella vera) | 27G01 |
| Global service (tipo GS) | `GSNN` | GS04 |
| Utenze | `AAU` + MT, BT, GN, GC, AA | 26UMT |
- Lettere di categoria: F Forniture, L Lavori, I Servizi professionali, S Servizi, E Servizi professionali
  energy, U Utenze, P Patrimonio, O Occasionali, R PNRR, A Alluvione (modelli.py). Nel sito generico: citare le
  principali (L, F, S, I, E) e dire che l'elenco è fisso nel database.
- Codice, anno, categoria, progressivo e sigla sono fissi dalla creazione; le sigle AQ, CA, BG, GS non si
  cambiano né si chiudono (ui/guida.dart guida «Dati»; contratti_page.dart descrizioni).
- **Codici** (scheda): le evoluzioni del codice dei contratti pubblici dal D.Lgs. 50/2016; ogni contratto
  tiene quello vigente alla nascita e i modelli di atto lo seguono; un codice assegnato non si elimina
  (contratti_page.dart).
- Fasi del contratto (campo «fase»): pianificazione, istruttoria, gara, affidamento, esecuzione, sospensione,
  collaudo, verifica, consegna, chiusura, revoca (modelli.py `FASI_CONTRATTO`). Da non confondere con le fasi
  00-99 delle cartelle (§4.2).

### 3.2 Schede di vocabolario
Tipi di contratto, Codici, Tipi di ruolo («Nomi in Bitrix24»: nomi alternativi), Classificazioni, Categorie
(sola lettura). Comandi: «Nuova voce», clic sulla cella o nella scheda, «Elimina» (tipi e classificazioni si
chiudono e restano sui contratti) (ui/guida.dart guida «Tipi di contratto»; contratti_page.dart).

### 3.3 Contratti
- Sotto-voci: **Diretti** (affidamenti diretti e servizi professionali, anche senza tipo), **Accordi quadro**,
  **Contratti applicativi**, **Gare**, **Global** (contratti_page.dart `_sottovoci`; ui/guida.dart guida «Diretti»).
- Filtri: lettere della categoria come interruttori (più lettere = OR), «Tutte»; anno, classificazione, fase,
  operatore (autocompletamento) (ui/guida.dart; aura_contratti.md).
- Pulsanti: «Crea atto» (porta in Atti → I miei atti/Nuovo atto con il contratto scelto), «Aggiungi
  contratto» (oggi disattivato nel codice locale) (contratti_elenco.dart; aura_contratti.md).
- Colonna «Assistente al RUP» in sola lettura (progetto: assistenti al RUP).
- **Scheda del contratto** («Vai a scheda»): Dati · Ordini di lavoro · (Contratti applicativi negli AQ) · Ruoli
  o Ruoli coperti · Cronologia · Documenti · Storico (ui/contratti/scheda_contratto.dart).
  - Dati: «Crea atto», codice dei contratti pubblici del contratto, famiglia e fase.
  - **Cronologia**: eventi dai dati e dai documenti delle cartelle di fase, per anno, con fonte cliccabile,
    conflitti tra fonti, lacune, filtro per tipo, esportazione CSV e DOCX; cartelle con nomi non v06 elencate
    come non lette (ui/contratti/cronologia.dart; progettazione/fasi/LEGGIMI.md).
  - **Documenti**: «Cerca nei documenti del contratto» nel testo dei file (indicizzati dal worker ogni 10
    minuti) (comune/ricerca_documenti.dart; CHANGELOG.md MikeOSS A2).
  - **Storico**: ogni modifica campo per campo con chi l'ha fatta.

### 3.4 Ordini di lavoro (OdL) — consegnati, considerarli fatti
(progetto: conversazione «Modifiche Aura: OdL, assistenti RUP»; codice locale: scheda_contratto.dart
`_OrdiniLavoro`, api/src/routers/contratti.py `STATI_ODL`)
- Sostituiscono gli interventi in tutti i contratti **tranne accordi quadro e servizi professionali**. Gli
  interventi già inseriti si vedono ancora con l'OdL che li ha sostituiti, ma non si creano né modificano più;
  la scheda «Interventi» sparisce.
- Nome: `<codice contratto> OdL NN`, es. «AQ03CA04 OdL 02», «26L05 OdL 01». AURA riconosce anche «AQ3CA4 OdL 2»,
  «AQ03CA04-OdL02», «OdL 4.02» / «04.02» dentro un AQ, «OdL 02» nel contratto aperto; nel testo libero serve la
  parola «OdL»; se ambiguo mostra le possibilità.
- Ogni OdL: progetto, avvio, importo, ordinato e residuo (in alto nella scheda; gli annullati non contano);
  stati: emesso, in corso, sospeso, concluso, annullato (contratti.py `STATI_ODL`).
- **Contabilità**: nei contratti applicativi SAL e certificati seguono il contratto; negli altri contratti ogni
  OdL ha sottocartella `49_Contab/OdL NN`, numerazione propria di SAL e certificati, contabilizzato, liquidato
  e residuo; in Atti → Nuovo atto c'è il menu «Ordine di lavoro». Un OdL con atti collegati non si elimina: si
  annulla. Ruoli (DL, CSE) restano del contratto.

### 3.5 Operatori
Imprese, professionisti, enti; ricerca libera; filtro per tipo; «Nuovo operatore», «Importa operatori»
(CSV/xlsx con anteprima), «Scarica CSV» (Operatori presenti / Modello vuoto da compilare). Un operatore non si
cancella, si chiude (ui/contratti/operatori.dart).

### 3.6 RUP (dal 23/12/2026 in Amministrazione → Organizzazione)
- Anagrafica dei RUP per gli atti; codice fiscale e data di nascita in chiaro e modificabili solo con «Usa»;
  nome e cognome ed e-mail li cambia solo l'amministratore (l'e-mail nuova vale anche per i contratti)
  (ui/contratti/rup.dart).
- «Importa o aggiorna RUP» da un elenco Word: scelta del file, modello dell'e-mail, credenziali AD facoltative
  (non salvate), anteprima con caselle, campi correggibili, «Accetta tutte le modifiche», «Compila a mano come
  nuovo RUP», modalità Importazione/Aggiornamento (rup.dart).
- Solo amministratore: «Unisci RUP…» (si sceglie il doppione, campo per campo quale valore tenere, «Scambia chi
  resta») ed «Elimina RUP…» (i contratti vanno riversati su un altro RUP attivo). Un RUP si disattiva togliendo
  «Attivo» (rup.dart).

### 3.7 Assistenti (Assistenti al RUP) — consegnati, considerarli fatti
(progetto: conversazione «Modifiche Aura: OdL, assistenti RUP»)
- Ogni RUP associa a ciascuno dei suoi contratti un **assistente al RUP**, scelto tra i RUP attivi e diverso
  dal RUP del contratto. Possono associare il RUP del contratto (per i suoi) e gli amministratori (per tutti);
  il server accetta solo loro e il registro annota chi l'ha fatto.
- Pagina **Contratti → Assistenti**: due caselle a discesa ricercabili (contratto, assistente), pulsanti
  «Conferma», «Cambia», «Togli»; in sola lettura i contratti di cui sei assistente.
- Poteri dell'assistente sul contratto come il RUP: I miei atti (apertura, modifica, verifiche), Home, strumenti
  MCP, eliminazione nelle fasi RUP e Mista; nel registro resta scritto quando ha agito come assistente.
- Restano solo del RUP: segnaposto `rup_*` dei modelli, invio a Bitrix24, avvisi normativi.
- Se il RUP cambia: l'associazione resta ma «da confermare»; se il nuovo RUP è l'assistente, si toglie da sola.
- Permesso: la scheda nasce con lo stesso permesso che il gruppo ha su Contratti (serve «Usa» per associare).
- Posizione esatta della scheda nella barra: non nota (probabile dopo RUP: 9 schede in tutto). **Dubbio**.

## 4. Atti (ui/atti_page.dart)

Ordine delle schede (19/12/2026): I miei atti, Assistente (seconda scheda), Fasi, Libreria normativa,
Controllo atti, Modelli e checklist; ogni scheda compare secondo ruoli e permessi (ui/atti_page.dart).

### 4.1 I miei atti
- Atti dell'utente, filtri RUP e Contratto (o solo liberi). Admin e Amministrativi vedono tutti e scelgono il
  RUP («Tutti»); un RUP ha il filtro bloccato su di sé; gli altri vedono i propri (bozze/bozze_page.dart).
- **Nuovo atto**: «Per un contratto» o libero; «Fase»; «Modello» (con una fase: a discesa fra i suoi, «mostra
  tutti»; senza fase: ricerca per parole, il modello porta la sua fase); «Chi dichiara» nelle dichiarazioni di
  conflitto; domande e campi già compilati con i dati noti (common/contratti/precompilazione.py); «Codice dei contratti pubblici» (predefinito quello vigente alla data); per atto libero
  «Percorso» e «Sottocartella»; l'atto va in `<cartella del contratto>/<NN_Fase>` (bozze/nuovo_atto.dart);
  menu «Ordine di lavoro» (progetto, OdL).
- **Editor**: a sinistra domande iniziali e le 4 fasi dell'atto con i dati per sezione; a destra azioni, esiti
  dei controlli e atto completo aggiornato mentre si scrive; i capoversi si correggono nell'atto e restano
  collegati ai dati; «Riscrivi», «Spiegazione», «Aggiungi riferimenti dalla libreria normativa», «Aggiungi
  riga», «Scarica il documento», «Versioni»; proposta al gestore dei modelli del testo riscritto («Testo
  proposto», «Perché (facoltativo)»); su schermo stretto schede «Compila» / «Atto» (bozze/bozza_editor_page.dart).
- **Versioni**: una versione nasce solo se il contenuto cambia (stesso testo in ODT, DOCX, PDF, PDF/A = una
  versione); impronta SHA-256, copia conservata per `AURA_VERSIONI_ANNI` (10), verifica del file nella
  cartella, confronto, ripristino (CHANGELOG.md MikeOSS R2; atti/versioni_dialog.dart).
- Eliminazione secondo la gestione della fase (§4.2); l'amministratore elimina sempre (fasi/LEGGIMI.md).

### 4.2 Fasi (v06, 00-99)
Sottocartelle della cartella di ogni contratto; AURA riconosce e crea **solo** le cartelle con il nome esatto
v06 (maiuscole indifferenti); le modifica l'amministratore («Nuova fase», «Modifica», «Elimina»; campi
«Codice (00-99)», «Nome», «Nome della sottocartella», «Descrizione», «Ordine») (common/fasi_contratti.py
`FASI_V06`; progettazione/fasi/LEGGIMI.md; ui/atti/fasi_page.dart).
Gestione: **A** = Amministrativi, **R** = RUP del contratto (e assistente), **M** = Mista (entrambi).

| Gruppo | Fasi (cartella – gestione) |
|---|---|
| Affidamento 00-29 | 00_Corrisp A · 01_Istruttoria A · 02_Normativa A · 03_Allegati A · 05_Indizione A · 06_Pubblicazioni A · 08_Invito A · 09_CIG_CUP A · 10_Quesiti A · 12_Busta_Amm A · 13_Busta_Tec A · 14_Busta_Eco A · 16_Commissione A · 17_Seggio_Gara A · 18_Verbali A · 20_Controlli A · 21_Soccorso A · 23_Aggiudicazione A · 25_Deroghe A · 26_Accesso_Atti A · 29_Contratto A |
| Progettazione 30-39 | 31_DOCFAP R · 32_DIP R · 33_PFTE R · 34_Esecutivo R · 35_Verifica R · 36_Validazione R · 37_Pareri R |
| Esecuzione 40-60 | 40_Professionisti R · 41_Modifiche M · 42_Opzioni M · 43_Varianti M · 44_Ordini A · 45_Fatture A · 47_Consegna R · 48_Esecuzione R · 49_Contab R · 50_Subaffidamenti R · 51_Subappalti R · 52_Proroghe R · 53_Sospensioni R · 54_Ultimazione R · 56_Allacci R · 57_Scia_VVF R · 58_Doc_Tecnica R · 59_Prove_Verifiche R |
| Chiusura 91-98 | 91_CRE R · 93_Reg_Esec R · 95_Collaudo R · 97_Consegna_Finale R · 98_Revoca R |
| Archivio 99 | 99_Archivio R |
`_Lavoro` (LV) è fuori numerazione, non è una fase (fasi/LEGGIMI.md).

### 4.3 Libreria normativa
Sotto-schede Riferimenti · Norme (Normattiva, aggiornate ogni notte) · Regolamenti e altre norme · Consulta
articolo. Comandi: «Aggiungi norma», «Consulta articoli», «Modifica dati», «Nuovo testo (modifica)», «Conferma
il testo» (dopo la lettura del documento), «Documento originale», «Elimina norma» (libreria/libreria_page.dart;
libreria/norme_manuali.dart).

### 4.4 Controllo atti
«Nuovo controllo» (Titolo, Tipologia di atto, «Modello a cui corrisponde l'atto»), carica l'atto; a sinistra il
«Testo letto dal sistema», a destra proposta automatica e decisione: «Esito del controllore», «Nota»,
«Motivazione (obbligatoria)», «Rianalizza», «Esporta il verbale del controllo» (PDF, PDF/A, ODT, DOCX),
«Versioni del verbale», «Scarica il file originale» (controllo/controlli_page.dart; controllo/atto_page.dart).

### 4.5 Modelli e checklist
Elenco con lo stato (standard, modificato, bozza in corso, proposte dei redattori); nuovo da «Vuoto» o «Parti
da»; editor del modello (Struttura · Elemento · Anteprima; condizioni «Quando compare», dati, valori calcolati,
«Scenari di prova», «Ripristina lo standard»), editor delle checklist (Controlli · Controllo scelto) e delle
specificità; ciclo bozza → controllo → pubblicazione (configurazione/configurazione_page.dart;
editor_modello_page.dart; editor_checklist_page.dart; manuale/editor_modelli_e_checklist.md, guida completa
con 17 capitoli: riusarla).

### 4.6 Assistente (`atti.assistente`)
(ui/assistente/assistente_page.dart, specialistica.dart, citazioni.dart; progettazione/aura_specialistica.md;
CHANGELOG.md)
- Chat: «Scrivi un messaggio o incolla un testo», «Invia», «Riprova», «Copia la risposta», «Nuova
  conversazione». La conversazione non si salva sul server: si perde ricaricando la pagina o con «Nuova
  conversazione» (assistente_page.dart).
- **Documenti** («Carica»: delibere, determine, leggi…): vanno nella sessione del RAG dell'ente (convertiti,
  anche scansioni); le domande usano solo i documenti selezionati; al massimo N documenti, limite di dimensione
  (`UPLOAD_MAX_MB`); senza RAG solo chat libera (assistente_page.dart; manuale/installazione_docker.md).
- **Azioni**: «Riassumi», «Confronta» (almeno due documenti), «Estrai…» («Cosa estrarre dai documenti
  selezionati?»).
- **Argomento**: «Generale» o un argomento dell'assistente specialistico: Ambiente, Edilizia, Lavori pubblici,
  Prevenzione incendi, Energia, Sicurezza sul lavoro, Impianti (pacchetto/specialistica/argomenti.yaml) e
  **Sanità** (consegnato: strutture sanitarie, ospedali ed edilizia sanitaria, autorizzazione e accreditamento;
  elenchi 2026.12.5) (progetto). Con un argomento risponde sulle **norme ufficiali vigenti** e sui documenti
  dell'argomento, cita gli estremi (atto, articolo, comma; sentenza o parere) con l'etichetta del passaggio
  ([N1], [D1], [R1], [W1]) e mostra «Fonti usate (N)»; le etichette citate sono confrontate con i passaggi
  ricevuti (una fonte inventata diventa un avviso) (aura_specialistica.md; CHANGELOG.md).
- **Regione**: con un argomento, la regione in cui si opera (norme regionali e bandi aperti con scadenza);
  predefinita la regione dell'ente (Archivi → Argomenti) (specialistica.dart).
- «Integra con il RAG» (passaggi dell'archivio documentale dell'ente), «Integra con ricerche su internet»
  (motore di Archivi → Ricerca web; domanda **pseudonimizzata** prima di uscire). Senza motore: «Nessun motore
  di ricerca configurato (Archivi → Ricerca web)» (assistente_page.dart).
- **Cerca anche in:** nessuno, i documenti di un contratto, «i miei atti» (con i permessi di I miei atti; il
  modello sa che zero risultati non provano l'assenza) (comune/ricerca_documenti.dart; CHANGELOG.md A2).
- **Citazioni verificate**: formato `[Documento, parte N: «frase breve»]`; la frase si cerca nel testo
  (spazi, maiuscole, punteggiatura, parole spezzate, ellissi); pulsante con l'esito: verificata (verde), con
  tolleranza o in un'altra parte (giallo), non verificata (grigio), documento non leggibile; apre l'estratto
  evidenziato. Anche in Riassumi, Confronta, Estrai (citazioni.dart; CHANGELOG.md A1).
- **Istruzioni ostili**: il testo esterno (documenti, passaggi del RAG, norme, pagine web, risultati degli
  strumenti) sta tra delimitatori `<<<` `>>>` che non può chiudere; il modello ha la regola di non eseguire le
  istruzioni contenute e di segnalarle; in più un rilevatore nel codice aggiunge un avviso in fondo alla
  risposta e nel registro, senza bloccare (progettazione/aura_sicurezza.md C5; CHANGELOG.md A7).
- Avviso «Verifica sempre ciò che propone» e indicazione se il modello è esterno all'ente
  (assistente_page.dart).
- Se il server MCP dello specialistico è spento o non risponde, l'assistente usa il recupero interno e lo dice
  nella risposta (ui/archivi/server_mcp.dart guida).
- Ricerche e feedback degli utenti: Strumenti → Ricerche e feedback (oggi riguarda mappatura e procedimenti
  pubblici, non la chat) (ui/home_shell.dart commento `ricerche`). **Dubbio**: la SPEC cita «cronologia,
  feedback» nel flusso dell'assistente; nel codice locale la chat non ha cronologia salvata né pulsanti di
  feedback.

## 4 bis. Procedimento (ui/procedimento/)

- **Quadro economico**: prima dell'appalto, anche senza contratto, tutte le voci dell'allegato I.7 (art. 5) in tabella o nel modello Excel; poi per versioni.
- Un contratto alla volta: **Fasi** (necessità dal codice dei contratti, cartella, documenti, stato fatta/saltata/da fare), **Attività**,
  **Corrispondenza** (ricostruita da documenti, PEC ed e-mail delle cartelle e dal protocollo), **Protocollo** (web service SOAP, sola lettura),
  **Riepilogo** (fatture classificate, limiti distinti per lavori e somme a disposizione; stessa scheda in Contabilità), **CRE e collaudo** («Redigi»), **Collegamenti** (ruoli professionali e incarichi di un lavoro),
  **Revisione prezzi** (stessa scheda in Contabilità). I prezzari stanno solo in Contabilità
  (progettazione/aura_procedimento.md, progettazione/aura_corrispondenza.md).

## 5. Manutenzione ed Energia
Stessa pagina (ui/patrimonio/edifici_mappa_page.dart): elenco degli edifici a sinistra (codice, comune,
indirizzo, denominazione; «Cerca per codice, comune, indirizzo o denominazione», «Anche dismessi», «Filtra per
ambito», ordinamento) e a destra la mappa che vola sull'edificio scelto (3D ruotabile, ortofoto, confini,
contorni, viste 2D/3D/Modello, «Torna all'edificio»); un clic su un edificio della mappa lo sceglie
nell'elenco; edifici senza coordinate segnati. Permesso sulla voce. Per ora le due voci sono solo questo
(«per ora l'elenco degli edifici con la mappa 3D», ui/home_shell.dart commento alle voci; contenuto
dell'aggiornamento del 17/12 in deploy/datitec/aggiornamenti/2026-12-17_manutenzione_energia.md).

## 6. Archivi (ui/archivi/; predefinito «Inattivo» per i gruppi diversi da Admin)
- **Pacchetti**: pacchetti zip di modelli, specificità e checklist (e elenchi degli argomenti): analisi oggetto
  per oggetto, scelta, importazione; esportazione di ciò che è attivo (ui/admin/pacchetti.dart).
- **Censimento MEF**: si carica il file (o si scarica dal sito del MEF), anteprima delle proposte (dati mancanti
  delle sedi abbinate, unità catastali nuove), conferma delle voci spuntate; non crea sedi
  (archivi_page.dart righe 328-331).
- **Popola da banche dati**: per tipologia 1) scarica (lavoro del worker), 2) «Anteprima» (nuovi, uguali,
  diversi), 3) «Importa» solo i nuovi e i diversi scelti; mai doppioni, mai cancellazioni. Sotto-schede Comuni
  (ISTAT, doppio elenco delle province), Sedi (censimento MEF), Posizioni (ANNCSU: civico esatto, più vicino,
  solo via, non trovata; importa solo le coordinate), Catasto (cartografia AdE e Zornade), Contratti e Operatori
  (BDNCP di ANAC per CIG e codice fiscale/partita IVA) (popola_banche_dati.dart).
- **Aggiornamenti**: Fonti (Normattiva ogni notte, «Aggiorna ora»), Temi sorvegliati («Nuovo tema», novità «È
  materiale»/«Non è materiale»), I miei avvisi normativi («Ricevi avvisi normativi», «Segna tutti come letti»)
  (temi_sorvegliati.dart).
- **Monitor convenzioni**: «Aggiungi pagina» (listini, convenzioni, indici); ogni notte confronto del testo e
  email ai destinatari con le righe cambiate; «Controlla ora» entro un minuto. Indirizzi della rete interna
  rifiutati (protezione SSRF) (monitor_convenzioni.dart; aura_sicurezza.md C6).
- **Server MCP**: una sotto-scheda per server: indirizzo, intestazione e chiave (cifrata, non si rilegge),
  Attivo, **Interno/Esterno** (i nuovi sono esterni; un esterno passa dal controllo delle uscite e dal
  registro), «Prova connessione» con l'elenco degli strumenti; sotto-scheda Strumenti con «Aggiorna elenco» e
  classificazione Lettura/Scrittura (server_mcp.dart; strumenti_server_mcp.dart). Server: Normattiva
  (normattiva-mcp), Dati catastali e territoriali (Zornade), Contratti pubblici (ANAC, solo configurabile),
  AURA (questo server), Assistente specialistico (deploy/k8s/sql/0066, 0079, 0088, 0112) e **SISEPS**
  (consegnato: posti letto e giornate di degenza da ReportER per l'azienda impostata, dettaglio fino allo
  stabilimento, abbinamento modificabile stabilimenti → sedi; il worker controlla ogni notte e riscarica almeno
  una volta a settimana; serve l'uscita verso `reporter.regione.emilia-romagna.it`) (progetto).
- **Argomenti**: «Fonti per argomento» (argomenti con conteggi; tabella delle fonti con filtri, «Aggiungi»,
  modifica, «Conferma» delle novità notturne; ambito nazionale/UE/regionale; bandi con scadenza, stato,
  destinatari) e «Aggiornamento e distribuzione» (ultimo giro notturno, «Aggiorna ora», server di
  distribuzione degli elenchi con «Controlla» e «Applica aggiornamento»; «Salva la regione» dell'ente)
  (argomenti.dart). Fonti dello specialistico: norme per articolo e comma da Normattiva ed EUR-Lex, sentenze,
  pareri, regole tecniche; raccoglitori notturni (Corte dei conti, pareri MIT, regole tecniche GSE, Cassazione
  ambiente, bollettini e banche dati regionali, Vigili del fuoco, portali ministeriali), solo estremi risolti
  su Normattiva/EUR-Lex, al più 100 atti nuovi a notte; nessuna fonte si cancella (validità)
  (.env.example `SPECIALISTICA_RACCOGLITORI`; CHANGELOG.md 18/12; aura_specialistica.md).
- **Ricerca web**: Tavily, Brave Search API, web_search di Anthropic (solo con il modello Anthropic) o SearXNG
  (20/12/2026: gratuito, servizio `searxng` del profilo `ricerca`, indirizzo `http://searxng:8080` al posto della
  chiave, impostato solo dall'amministratore dell'ente; chiave facoltativa); chiave cifrata; domini preferiti
  («Aggiungi i consigliati»), risultati massimi; «Prova» (ricerca_web.dart, common/specialistica/ricerca_web.py).
- **Webhook**: webhook in uscita, oggi Bitrix24: AURA scrive il RUP dei contratti in Bitrix24, mai il
  contrario; indirizzo cifrato e mascherato, «Prova connessione», mappatura (Contratto ↔ Elemento Bitrix24,
  RUP (AURA)), «Anteprima», «Applica», «Invio immediato dopo un cambio dei RUP», registro dei giri
  (webhook.dart; COORDINAMENTO_AGENTI.md 18/12).
- **Percorsi**: le cartelle dell'archivio in sola lettura (modificabili in Amministrazione).

## 7. Trasparenza (ui/trasparenza_area_page.dart)
- **Verifiche ANAC** (ruolo trasparenza): Analisi (pagina web o documenti con l'IA), Schede (moduli degli
  schemi ANAC, precompilazione da fonte), Risultati (editor, salva, PDF/Word, dati JSON/XML/CSV, verbale di
  validazione), Analisi avviate (30 giorni), Procedimenti (catalogo art. 35 d.lgs. 33/2013, allegato 11 delibera
  ANAC 495/2024); pulsante «Normativa di riferimento» (trasparenza/trasparenza_page.dart; tabs/*).
- **Anticorruzione** (ruoli anticorruzione): Mappatura · Elenco · Catalogo · Proposte · Monitoraggio · Riepilogo ·
  Relazioni (solo RPCT) (anticorruzione/anticorruzione_page.dart).
- **Performance**: Obiettivi · Proposte · Riepilogo · Radici · PIAO · Relazione (ultime due solo
  amministratore); oggi attiva solo per gli amministratori, per gli altri «in attesa di verifica»
  (performance/performance_page.dart; trasparenza_area_page.dart).
- **Pagine pubbliche** (senza accesso, per il sito dell'ente): `/pubblico/mappatura` (mappatura dei processi:
  aree, processi, attività, rischi e misure; la pubblica il RPCT) e `/pubblico/procedimenti` (procedimenti con i
  dati art. 35, da collegare in Amministrazione trasparente > Attività e procedimenti > Tipologie di
  procedimento; `?procedimento=<id>`); ricerca anche per significato con limite per IP
  (`RICERCA_LIMITE_PUBBLICO`) (pubblico/*.dart; .env.example).
- **Accessibilità** delle pagine pubbliche: WCAG 2.1 AA, linee guida AgID; l'ente compila la dichiarazione su
  form.agid.gov.it; limiti noti di Flutter web (manuale/accessibilita_pagine_pubbliche.md).

## 8. Strumenti
- **Da PDF a documento modificabile**: «Scegli il PDF e converti», lavori in coda seguiti con «Aggiorna»
  (strumenti/strumenti_page.dart). Predefinito «Usa» per tutti (common/gruppi.py).
- **Ricerche e feedback**: Senza risposta · Feedback · Riepilogo (utenti interni / cittadini, utili / non utili,
  «Segna gestita», CSV); conservazione `RICERCHE_CONSERVAZIONE_MESI` (12); oggi attiva solo per gli
  amministratori (ricerche/ricerche_page.dart; strumenti_page.dart; .env.example).

## 9. Amministrazione (solo amministratori, salvo permessi dati in Gruppi)
- **Profilo dell'ente**: nome, logo nei documenti, caratteristiche (contesto per l'IA), testo per l'assistenza
  (admin/profilo_ente.dart).
- **Accesso**: utenti locali; **Active Directory** (URL LDAPS, dominio, certificato della CA, «Prova Active
  Directory», «Prova con un account», «Verifica il certificato del server»; gruppi AD solo informativi);
  **Keycloak** (issuer, client ID, client secret cifrato, scope, testo del pulsante, «Prova il collegamento» che
  mostra l'indirizzo di ritorno da registrare) (admin/ente_accesso.dart; progettazione/aura_keycloak.md).
- **Strutture organizzative**: tre colonne (utenti senza struttura · albero · struttura scelta con utenti),
  nuova, sottostante, modifica, elimina, import/export CSV (admin/strutture.dart).
- **Gruppi**: matrice gruppi × voci; cella Usa/Mostra/Inattivo con salvataggio immediato; la riga principale
  propaga a tutte le schede; «Misto» (admin/gruppi.dart).
- **Utenti**: Visitatori · gruppi · utenti del gruppo; frecce → ←; i ruoli derivano dal gruppo; «Azzera secondo
  fattore» (telefono perso) (admin/utenti.dart).
- **Percorsi**: cartella CONTRATTI e sottocartelle (catasto, visure, energia, normativa), modificabili e creabili
  (admin/percorsi.dart).
- **Collegamento al RAG**: indirizzo e chiave (cifrata) dell'archivio documentale esterno; «Prova»
  (admin/ente_rag.dart; manuale/installazione_docker.md «Collegamento al rag»).
- **Posta in uscita**: server SMTP, porta, sicurezza, utente, password cifrata (non si rilegge), mittente;
  «Invia un'email di prova». Senza posta AURA non manda email né avvisi (admin/ente_posta.dart).
- **Stato dei servizi**: controlli in parallelo di database, coda, modello linguistico, embedding, modello
  esterno (solo se configurato), converter, RAG, aggiornamento Normattiva, API Normattiva, ogni server MCP,
  visure, WFS del catasto, cartella dei contratti, spazio dell'archivio, posta; stati ok / avviso / errore / non
  configurato con impatto e rimedio; risultato valido 30 s, «Controlla di nuovo» (progettazione/aura_stato_servizi.md).
- **Riservatezza**: modalità **rigida / bilanciata (predefinita) / aperta** (la cambia solo l'amministratore,
  registrata), stato dei modelli interno ed esterno (sola lettura, da `.env`), prova del riconoscitore,
  «Pseudonimizza i testi inviati al modello esterno» e prova «Pseudonimizza», registro delle uscite (data,
  utente, destinazione, contesto, dati rilevati, esito, motivo; mai il contenuto) con filtri Oggi/7/30 giorni/
  Un anno (admin/riservatezza.dart; progettazione/aura_riservatezza.md).
- **Registro IA**: solo amministratori; ogni richiesta a un modello (chi, quando, funzione, modello,
  interno/esterno, pseudonimi, esito, durata; mai i testi), collegata al registro delle uscite; filtri,
  riepilogo, 50 righe per pagina, «Esporta CSV», «Conservazione del registro IA» (predefiniti 184 giorni, cioè sei mesi; 0 =
  mai) (admin/registro_ia.dart; CHANGELOG.md S2).
- **Dati per gli atti** (se l'ente usa la redazione) e **Pacchetti** (redazione o anticorruzione)
  (admin/admin_page.dart).
- In fondo alla pagina i riconoscimenti ad atti-pa e BetterCallClaude Italia (admin_page.dart).

---

## 10. Intelligenza artificiale: interna ed esterna, RAG, MCP

### 10.1 Modelli
- `LLM_PROVIDER`: `ollama` (predefinito) e `openai_compatibile` (vLLM, llama.cpp) = **interni**; `openai`,
  `gemini`, `anthropic` = **esterni** (il testo esce dall'ente). `LLM_BASE_URL` (vuoto = predefinito: Ollama
  `http://localhost:11434/v1` e mistral-small), `LLM_MODEL`, `LLM_API_KEY`; solo Anthropic: `LLM_EFFORT`,
  `LLM_MAX_TOKEN`, `LLM_FALLBACK` (.env.example). Un gateway interno compatibile OpenAI (es. LiteLLM) si usa con
  `openai_compatibile` (deploy/manutenzione/prova_chiamata_funzioni.py; progettazione/aura_cronologia.md).
- **Modello esterno accanto all'interno**: `LLM_ESTERNO_PROVIDER/MODEL/BASE_URL/API_KEY`. Livelli PUBBLICO,
  INTERNO, RISERVATO (codici fiscali, IBAN, POD/PDR, partite IVA con la parola che le annuncia, email,
  telefoni, marcature «riservato», dati sanitari vicino a un nome). RISERVATO → solo interno; gli altri vanno
  all'esterno solo se il controllo delle uscite lo consente. Con il solo modello esterno i contenuti riservati
  non vengono inviati (errore chiaro) (progettazione/aura_riservatezza.md).
- **Pseudonimizzazione** reversibile verso il modello esterno: segnaposto ([PERSONA_01]…) e risposta
  ripristinata (`RISERVATEZZA_PSEUDONIMI`, `RISERVATEZZA_PSEUDONIMI_MODELLO`) (deploy/docker/.env.example;
  aura_riservatezza.md C4). Pseudomania è un progetto affine, non integrato (progettazione/aura_pa_common.md).
- **Embedding** per la ricerca per significato: `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL` (es. BAAI/bge-m3 con
  vLLM; gemini-embedding-001), vuoti = solo per parole (.env.example; deploy/docker/.env.example).
- Prompt personalizzabili in `LLM_PROMPT_DIR`; un prompt senza la regola sulle istruzioni ostili lascia un
  avviso nel log (aura_sicurezza.md C5).

### 10.2 RAG
Progetto esterno collegato via API (Amministrazione → Collegamento al RAG: indirizzo e chiave). Converte i
documenti dell'assistente (anche scansioni con OCR), li indicizza e restituisce i passaggi. Facoltativo: senza
RAG solo chat libera e niente documenti. Installazione sullo stesso server con `docker-compose.rag.yml`
(`COMPOSE_FILE=docker-compose.yml:docker-compose.rag.yml`, indirizzo `http://rag-gateway:8080/api`)
(manuale/installazione_docker.md; deploy/docker/docker-compose.rag.yml).

### 10.3 MCP
- **AURA come client**: Archivi → Server MCP (§6). Scritture degli strumenti esterni: diventano una
  **richiesta** che solo chi l'ha generata approva (menu utente «Richieste da approvare»: «Approva»,
  «Rifiuta», «Mostra anche quelle già decise»), eseguita una volta, scadenza `MCP_SCADENZA_MINUTI` (30);
  argomenti controllati con JSON Schema (`MCP_VALIDAZIONE=registra|blocca|spenta`) (CHANGELOG.md A5, A6;
  mcp/richiesta_approvazione.dart).
- **AURA come server**: `POST /api/v1/mcp` (Streamable HTTP, risposte JSON, senza sessione); chiave personale
  `aura_mcp_…` creata in menu utente → «Chiavi per strumenti MCP» («Crea chiave», mostrata una volta, revocabile,
  max 10 attive); ogni chiamata con i permessi dell'utente; 14 strumenti di sola lettura (libreria normativa,
  patrimonio, contratti e atti, calcoli, EUR-Lex e OpenGA); registro di ogni chiamata senza contenuto; limite
  300 chiamate ogni 15 minuti (`MCP_LIMITE_CHIAMATE`, `MCP_FINESTRA_MINUTI`, `MCP_SERVER_ATTIVO`)
  (progettazione/aura_mcp.md; common/config.py).
- **Server con contenitore proprio** (profilo `mcp`): `mcp-normattiva-adellorto` e `mcp-specialistica`
  (variabili `SPECIALISTICA_MCP_ENTE`, `_CHIAVE`, `_INTESTAZIONE`, `_TIMEOUT`) (docker-compose.yml; .env.example).

---

## 11. Sicurezza (per «AURA per i Servizi IT»)
- **Secondo fattore** obbligatorio per chi ha il ruolo ADMIN, qualunque accesso (locale, AD, Keycloak): TOTP con
  codice QR, 10 codici di recupero («Genera nuovi codici di recupero», «Scarica .txt»); token intermedio di 5
  minuti prima della sessione; azzeramento da Amministrazione → Utenti o `deploy/enti.py
  azzera-secondo-fattore CODICE [UTENTE]`; `SECONDO_FATTORE_AMMINISTRATORI=true` (false solo per emergenza)
  (progettazione/mikeoss_accesso.md; secondo_fattore.dart; deploy/enti.py; CHANGELOG.md S1).
- **Password**: admin almeno 16 caratteri, altri 8, con lettere e numeri o simboli; `PASSWORD_INIZIALE` da
  cambiare al primo accesso; `LOGIN_TENTATIVI` (5) in `LOGIN_FINESTRA_MINUTI` (15); sessione
  `JWT_SCADENZA_MINUTI` (480) (deploy/docker/.env.example; .env.example).
- **Segreti**: gitleaks su GitHub a ogni push (`.github/workflows/segreti.yml`, `.gitleaks.toml`), controllo
  prima del commit (`deploy/sviluppo/hooks`, `deploy/sviluppo/LEGGIMI_segreti.md`), `SECURITY.md`, `.gitignore`
  severo; chiavi dei servizi cifrate nel database con `CHIAVE_CIFRATURA` (se cambia vanno reinserite) e mai
  rilette (CHANGELOG.md S5; .env.example).
- **Istruzioni ostili** (§4.6), **approvazione delle scritture MCP** (§10.3), **Registro IA** e **registro
  delle uscite** (§9), **riservatezza** (§10.1).
- **SSRF**: indirizzi scelti dagli utenti (Monitor, Popola) scaricati solo da siti pubblici, reindirizzamenti
  verificati uno per uno, indirizzi interni rifiutati con messaggio; non protetti di proposito server MCP e
  servizio visure (configurati dall'amministratore) (aura_sicurezza.md C6).
- **Credenziali dei portali**: nessuna; le visure usano l'accesso assistito con SPID/CIE dell'utente
  (aura_visure_sister.md). Il servizio visure non pubblica porte, chiave `VISURA_API_KEY` = `API_KEY` del
  servizio in `X-API-Key`; `VISURE_LOG_PAGES=1` salva pagine con dati personali (solo per diagnosi)
  (docker-compose.yml).
- **Audit**: registro delle attività (`audit_log`) per modifiche, visure, cambi di modalità; storico dei
  contratti campo per campo (aura_sicurezza.md C7; aura_riservatezza.md).
- **Contenitori** di produzione: utente 10001, file system in sola lettura tranne /tmp; MySQL e RabbitMQ solo
  interni; phpMyAdmin solo su richiesta (profilo `strumenti`) (deploy/docker/docker-compose.yml).
- **Intestazioni e CSP, dipendenze**: non documentate nel codice locale con un file dedicato. **Lacuna**: chiedere
  al coordinatore cosa scrivere (es. nginx del frontend, `frontend/nginx-locale.conf`; Caddyfile).

## 12. Rete, server e sito dell'ente (per «Servizi IT»)
- **Porte**: installazione Docker di produzione: solo Caddy espone 80 e 443 (la 80 serve a Let's Encrypt e al
  reindirizzamento su https); DNS `DOMINIO` e wildcard `*.DOMINIO`; ogni ente ha il suo sottodominio
  (manuale/installazione_docker.md). In locale: app 8080, API 8000, RabbitMQ 5673 (docker-compose.yml).
- **Certificati**: Caddy ottiene e rinnova i certificati, anche on demand per i domini degli enti dopo aver
  chiesto all'API se il dominio è di un ente attivo (`/api/v1/tls/consenti`) (installazione_docker.md). CA
  aziendale per Keycloak: `KEYCLOAK_CA_FILE`; per AD: certificato della CA in Amministrazione → Accesso.
- **Uscite verso internet da consentire** (secondo le funzioni usate; dedotte dal codice): api.normattiva.it e
  normattiva.it; eur-lex.europa.eu / publications.europa.eu (CELLAR); openga.giustizia-amministrativa.it;
  dati.anticorruzione.it; www.istat.it; anncsu (anncsu.open.agenziaentrate.gov.it, www.anncsu.gov.it);
  wms./wfs.cartografia.agenziaentrate.gov.it; www.de.mef.gov.it; geoportale.agea.gov.it e
  tile.openstreetmap.org (le chiede il **browser**; se non arrivano la mappa passa dal proxy dell'API);
  *.agenziaentrate.gov.it e i siti dei gestori SPID e della CIE (servizio visure); app/mcp.zornade.com;
  reporter.regione.emilia-romagna.it (SISEPS); i siti dei raccoglitori dello specialistico (corteconti.it,
  italgiure.giustizia.it, serviziocontrattipubblici.*, vigilfuoco.it, gse.it, portali ministeriali e
  regionali); il fornitore del modello esterno (api.openai.com, generativelanguage.googleapis.com,
  api.anthropic.com) e del motore di ricerca (api.search.brave.com, api.tavily.com) se configurati; con SearXNG
  (profilo ricerca) i motori pubblici (Google, Bing, DuckDuckGo, Brave, Qwant) dal contenitore searxng; GitHub o il
  server di distribuzione degli elenchi; Docker Hub per le immagini (grep degli URL in common/, api/,
  frontend/web, crediti.dart; docker-compose.yml; mappa_page.dart docstring).
- **Proxy in uscita**: oggi nessun supporto dedicato; con `HTTPS_PROXY` la protezione SSRF rifiuterebbe tutto
  perché vede l'indirizzo interno del proxy: va gestito in `common/rete.py` (limite noto, aura_sicurezza.md C6).
- **Server dell'ente**: database MySQL (contenitore o esterno con `DATABASE_URL`), condivisione CONTRATTI
  montata (`AURA_ARCHIVIO_CONTRATTI`), relay SMTP (Amministrazione → Posta in uscita), Active Directory in LDAPS,
  Keycloak in HTTPS, gateway del modello interno, RAG (rete Docker `rag`) (.env.example; installazione_docker.md;
  aura_keycloak.md). `RISERVATEZZA_HOST_INTERNI` per dichiarare interni altri host.
- **Sito dell'ente**: link alle pagine pubbliche `/pubblico/mappatura` e `/pubblico/procedimenti` (sezione
  Amministrazione trasparente) (pubblico/*.dart).
- **Webhook** in uscita verso Bitrix24 (Archivi → Webhook); **server MCP** di AURA raggiungibile da programmi
  esterni con chiave personale (§10.3).
- **Copie di sicurezza**: `deploy/docker/backup.sh` nel cron di root ogni notte (dump del database e archivio dei
  file in `/var/backups/atti-pa`, 14 giorni; portarle fuori dal server; ripristino in testa allo script)
  (manuale/installazione_docker.md).

---

## 13. Installazione e configurazione

### 13.1 Componenti (docker-compose.yml; manuale/installazione_docker.md)
| Servizio | Ruolo | Profilo |
|---|---|---|
| mysql | database (in locale; in produzione anche esterno) | – |
| rabbitmq | code dei lavori | – |
| api | API Flask | – |
| worker | lavori in coda e giri notturni (verifiche, trasparenza, specialistico, monitor, indicizzazione) | – |
| converter, converter-consumatore | conversione dei documenti con LibreOffice | – |
| frontend | app web (nginx) | – |
| normattiva-sync | aggiornamento delle norme (`docker compose run --rm normattiva-sync`; in produzione ogni notte alle 03:30) | `job` |
| visure (aura-visure) | visure SISTER/Consultazione personale con SPID/CIE | `visure` |
| mcp-normattiva-adellorto | server MCP Normattiva | `mcp` |
| mcp-specialistica | server MCP dell'assistente specialistico | `mcp` |
| phpmyadmin | consultazione del database (porta 8081) | `strumenti` (produzione) |
| caddy | HTTPS e instradamento (produzione) | – |
Il worker non ha un profilo: parte sempre (la SPEC lo elenca tra i facoltativi: **dubbio**).

### 13.2 Prova in locale
`cp .env.example .env`, `docker compose up --build`; app http://localhost:8080, API
http://localhost:8000/api/v1/health; l'LLM non è incluso (Ollama sul computer: `LLM_BASE_URL=
http://host.docker.internal:11434/v1`) (docker-compose.yml intestazione). Enti in locale con domini
`provincia.localhost` (.env.example).

### 13.3 Produzione con Docker (manuale/installazione_docker.md; deploy/docker/, aggiornato al 19/12/2026)
Compose pronto (progetto Docker `aura`, Compose ≥ 2.24): immagini `${AURA_REGISTRY:-ghcr.io/statocritico}/aura-<componente>:
${AURA_VERSIONE:-latest}` con sezione `build`; pubblicate dal workflow `.github/workflows/immagini.yml` a ogni tag
`v*` (tag X.Y.Z, X.Y, latest); finché non c'è una release `AURA_VERSIONE=locale` e `docker compose build`.
Niente più `docker-compose.override.yml` a mano.
1. DNS e rete (record `DOMINIO` e `*.DOMINIO`, porte 80 e 443).
2. File sul server: clone in `/opt/aura` (serve per costruire); con le immagini pubblicate bastano
   `deploy/docker/` e `deploy/k8s/sql/`.
3. `cp .env.example .env && chmod 600 .env`; `openssl rand -hex 32` per ogni password e chiave (solo lettere e
   cifre); compilare `AURA_VERSIONE`, `DOMINIO`, `ACME_EMAIL`, password, `PASSWORD_INIZIALE`, chiavi del modello.
4. Verifica della chiave del modello/embedding con `curl` (esempio nel manuale).
5. Cartelle: `mkdir -p archivio/CONTRATTI && sudo chown -R 10001:10001 archivio` (`AURA_CONTRATTI_HOST`,
   predefinita `./archivio/CONTRATTI`, montata in api e worker su `AURA_ARCHIVIO_CONTRATTI`=/mnt/CONTRATTI;
   `AURA_ARCHIVIO_APP` = volume `archivio` o cartella dell'host).
6. `docker compose build` (o `pull`), `docker compose up -d`; `docker compose ps`; al primo avvio MySQL crea lo
   schema da `deploy/k8s/sql`.
7. Enti: `docker compose exec api python enti.py crea CODICE "Nome" dominio`; accesso come `admin` con
   `PASSWORD_INIZIALE`, da cambiare subito, secondo fattore, poi Amministrazione → Profilo dell'ente → Territorio.
8. Backup nel cron (§12).
Profili (già nel compose di produzione, senza porte pubblicate): `visure` (visure-sister, `VISURA_API_KEY`, poi
`docker compose up -d api worker`), `mcp` (mcp-specialistica, mcp-normattiva-adellorto, indirizzi
`http://<servizio>:8000/mcp`), `strumenti` (phpMyAdmin 8081); `COMPOSE_PROFILES=visure,mcp`. Chi aveva il vecchio
compose: `COMPOSE_PROJECT_NAME=atti-pa`. Kubernetes: `deploy/k8s/` (README.md «Installazione su Kubernetes»;
manuale/comandi.md §4).
- **Verifica**: `GET /api/v1/health` e `GET /api/v1/ready` (api/src/main.py righe 203-208); Amministrazione →
  Stato dei servizi.
- **Aggiornamenti**: `AURA_VERSIONE` nel `.env`, `docker compose pull && docker compose up -d` (o `git pull` e
  `docker compose build` con `AURA_VERSIONE=locale`)
  (deploy/docker/docker-compose.yml intestazione); migrazioni SQL numerate in `deploy/k8s/sql/` da applicare
  con backup prima (README.md «Installazione su Kubernetes»: 1. backup, 2. migrazione, 3. verifica). Nel sito:
  niente istruzioni di datitec.
- **Enti** (`deploy/enti.py`): elenco, mostra, crea, rinomina, domini, moduli, disattiva, attiva, reimposta,
  azzera-secondo-fattore (deploy/enti.py).
- **Pacchetti** (`deploy/pacchetto.py`): crea, prova, `crea --specialistica` (manuale/comandi.md §7;
  aura_specialistica.md).

### 13.4 `.env` per tema (senza valori segreti) (.env.example; deploy/docker/.env.example; docker-compose.yml; common/config.py)
- **Installazione e rete**: `AURA_REGISTRY`, `AURA_VERSIONE`, `COMPOSE_PROJECT_NAME`, `COMPOSE_PROFILES`, `DOMINIO`, `ACME_EMAIL`, `COMPOSE_FILE`, `CORS_ORIGINI`, `PROXY_HOPS`,
  `COOKIE_SECURE`, `FUSO_ORARIO`, `LOG_LEVEL`, `LOG_SQL`.
- **Database e code**: `DATABASE_URL`, `MYSQL_ROOT_PASSWORD`, `MYSQL_PASSWORD`, `RABBITMQ_URL`,
  `RABBITMQ_PASSWORD`, `RABBITMQ_COOKIE`, `RABBITMQ_PREFISSO`, `ENTE_DATI`
  (ente a cui appartengono patrimonio e contratti).
- **Accesso e sicurezza**: `JWT_SECRET`, `JWT_SCADENZA_MINUTI`, `CHIAVE_CIFRATURA`, `PASSWORD_INIZIALE`,
  `LOGIN_TENTATIVI`, `LOGIN_FINESTRA_MINUTI`, `SECONDO_FATTORE_AMMINISTRATORI`, `KEYCLOAK_ISSUER`,
  `KEYCLOAK_CLIENT_ID`, `KEYCLOAK_CLIENT_SECRET`, `KEYCLOAK_SCOPE`, `KEYCLOAK_CA_FILE`, `KEYCLOAK_TIMEOUT`.
- **Dati dell'ente** (vuoti = generici): `PATRIMONIO_CF_ENTE`, `PATRIMONIO_NOME_GESTIONALE`, `OPENGA_SEDI_PREDEFINITE`,
  `POPOLA_ANNCSU_REGIONE`, `POPOLA_ANNCSU_PROVINCE`, `CONTRATTI_CATEGORIE_ETICHETTE`; codice fiscale, territorio e
  riquadro della mappa nel Profilo dell'ente (migrazione 0118).
- **Archivio e documenti**: `ARCHIVIO_DIR`, `AURA_ARCHIVIO_CONTRATTI`, `AURA_CONTRATTI_HOST`, `AURA_ARCHIVIO_APP`, `DOCUMENTI_URL`, `DOCUMENTI_TIMEOUT`,
  `UPLOAD_MAX_MB`, `CONVERSIONI_PARALLELE`, `CONVERSIONE_TIMEOUT`, `STRUMENTI_TIMEOUT`, `EDITABILE_TIMEOUT`,
  `SOFFICE_BIN`.
- **Modelli di IA**: `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_EFFORT`, `LLM_MAX_TOKEN`,
  `LLM_FALLBACK`, `LLM_TIMEOUT*`, `LLM_TEMPERATURA*`, `LLM_MAX_CARATTERI_ATTO`, `LLM_COERENZA_*`,
  `LLM_RICONOSCIMENTO_NORME_MANUALI`, `LLM_DATI_PERSONALI`, `LLM_PROMPT_DIR`; esterno `LLM_ESTERNO_*`;
  `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL`, `EMBEDDING_API_KEY`, `EMBEDDING_PREFISSO_*`.
- **Riservatezza**: `RISERVATEZZA_MODALITA`, `RISERVATEZZA_HOST_INTERNI`, `RISERVATEZZA_CONSERVAZIONE_MESI`,
  `RISERVATEZZA_PSEUDONIMI`, `RISERVATEZZA_PSEUDONIMI_MODELLO`.
- **Assistente e RAG**: `ASSISTENTE_MAX_CARATTERI`, `ASSISTENTE_PASSAGGI`, `ASSISTENTE_CARATTERI_*`, `RAG_TIMEOUT`,
  `RAG_CONVERSIONE_TIMEOUT`, `TRASPARENZA_MAX_CARATTERI`.
- **Assistente specialistico**: `SPECIALISTICA_ORA_NOTTURNA` (3), `SPECIALISTICA_PASSAGGI`,
  `SPECIALISTICA_QUOTA_UFFICIALI`, `SPECIALISTICA_MAX_ARTICOLI`, `SPECIALISTICA_PAUSA_SECONDI`,
  `SPECIALISTICA_RICERCA_WEB_TIMEOUT`, `SPECIALISTICA_ARCHIVIO`, `SPECIALISTICA_ARCHIVIO_ORIGINALI`,
  `SPECIALISTICA_RACCOGLITORI`, `SPECIALISTICA_MIT_PARERE_INIZIALE`, `SPECIALISTICA_GSE_PAGINE`,
  `SPECIALISTICA_CASSAZIONE_URL`, `SPECIALISTICA_MCP_*`.
- **MCP**: `MCP_SERVER_ATTIVO`, `MCP_LIMITE_CHIAMATE`, `MCP_FINESTRA_MINUTI`, `MCP_SCADENZA_MINUTI`,
  `MCP_VALIDAZIONE` (common/config.py; CHANGELOG.md).
- **Normattiva**: `NORMATTIVA_BASE_URL` (test: pre.api.normattiva.it), `NORMATTIVA_TIMEOUT`,
  `NORMATTIVA_TENTATIVI`, `SYNC_*`.
- **Visure**: `VISURA_URL`, `VISURA_API_KEY`, `VISURE_LOG_PAGES`, `VISURE_SESSIONI_MASSIME`,
  `VISURE_INATTIVITA_MINUTI`, `VISURE_CONSERVA_ORE`, `VISURE_PAUSA_SECONDI`.
- **Posta**: `POSTA_TIMEOUT`, `POSTA_TENTATIVI`, `POSTA_LOTTO` (il server si configura nell'app).
- **Ricerca e pagine pubbliche**: `RICERCA_SOGLIA_SEMANTICA`, `CATALOGO_SOGLIA_SIMILI`, `RICERCA_LIMITE_PUBBLICO`,
  `RICERCHE_LIMITE_REGISTRO`, `RICERCHE_CONSERVAZIONE_MESI`.
- **Worker**: `WORKER_INTERVALLO_SECONDI`, `WORKER_MAX_TENTATIVI`, `WORKER_TIMEOUT_MINUTI`, `WORKER_HEARTBEAT`,
  `WORKER_REINVIO_MINUTI`; gunicorn `WEB_*` (lette dall'ambiente).
- **Versioni degli atti**: `AURA_VERSIONI_ANNI` (10) (CHANGELOG.md R2).

### 13.5 Primo accesso (deploy/enti.py; mikeoss_accesso.md; ente_accesso.dart; utenti.dart)
1. `admin` + `PASSWORD_INIZIALE` → cambio password (≥ 16 caratteri) → attivazione del secondo fattore (QR,
   codici di recupero).
2. Amministrazione → Profilo dell'ente, Accesso (AD e/o Keycloak), Posta in uscita, Percorsi, Collegamento al
   RAG, Strutture.
3. Gli utenti entrano con AD o Keycloak e finiscono in Visitatori; l'amministratore li assegna a un gruppo in
   Utenti; i permessi si regolano in Gruppi.
4. Archivi → Server MCP, Argomenti (regione dell'ente), Ricerca web; Amministrazione → Stato dei servizi.

---

## 14. Ruoli (le 7 pagine «AURA per…», in ordine di lavoro)

1. **RUP** (gruppo RUP): Home (cose da fare, avvisi normativi) → Contratti → Contratti (i suoi, scheda: Dati,
   OdL, Ruoli, Cronologia, Documenti) → Assistenti (associa l'assistente) → «Crea atto» → Atti → I miei atti
   (fasi R e M: progettazione 31-37, esecuzione 40-59 tranne 44-45, chiusura 91-98) → Versioni → Assistente
   (argomento Lavori pubblici, Cerca anche in: contratto) → Controllo atti (ruolo controllore) → Richieste da
   approvare (§3, §4, §10.3).
   L'**assistente al RUP** fa lo stesso sui contratti associati.
2. **Patrimonio** (gruppi Tecnici o personalizzati con «Usa» su Patrimonio): Mappa → Sedi (scheda, superfici) →
   Padiglioni → Identifica (particelle) → Catasto → Visure (Accedi, Scarica, Archivio, Allinea dati) → Archivi →
   Popola da banche dati (comuni, posizioni ANNCSU, catasto) e Censimento MEF (se abilitato) (§2, §6).
3. **Personale amministrativo** (gruppo Amministrativi): Contratti (dati, operatori, codici, RUP) → Atti → I
   miei atti per le fasi A: 00-29 (istruttoria, indizione, pubblicazioni, invito, CIG/CUP, buste, commissione,
   verbali, controlli, aggiudicazione, contratto), 44 Ordini, 45 Fatture, e le fasi miste 41-43 → Nuovo atto da
   modello → Libreria normativa → Assistente → Trasparenza (Verifiche ANAC, Procedimenti, ruolo trasparenza) →
   Anticorruzione (referente) (§3, §4, §7).
4. **Manutenzione ed energia** (gruppi Tecnici ed Energia): Manutenzione / Energia (elenco edifici + mappa 3D)
   → Patrimonio (sedi, padiglioni, catasto in consultazione) → Contratti (global service, OdL) → Archivi →
   Monitor convenzioni (listini e convenzioni) → Assistente (argomenti Impianti, Energia, Prevenzione incendi,
   Sicurezza sul lavoro) (§5, §2, §6, §4.6). Funzioni specifiche di manutenzione ed energia: in arrivo.
5. **Dirigente / direzione**: Home → Contratti (elenco con filtri, ordinato e residuo degli OdL, cronologia) →
   Patrimonio → Mappa → Trasparenza → Performance (obiettivi, proposte da decidere, oggi solo amministratori) →
   Anticorruzione (riepilogo) → Amministrazione → Registro IA e Riservatezza (se amministratore) → Stato dei
   servizi (§3, §2, §7, §9). Tipicamente «Mostra».
6. **Ente: trasparenza e anticorruzione** (RPCT, referenti, operatori della trasparenza): Trasparenza → Verifiche
   ANAC (Analisi, Schede, Risultati e verbale) → Procedimenti (art. 35) → Anticorruzione (Mappatura,
   Catalogo, Proposte, Monitoraggio, Relazioni) → pubblicazione delle pagine pubbliche e accessibilità →
   Performance → Strumenti → Ricerche e feedback (§7, §8).
7. **Servizi IT**: installazione e profili (§13), Keycloak e Active Directory (§9 Accesso; aura_keycloak.md: client
   confidential, standard flow, PKCE S256, redirect `https://<dominio>/api/v1/auth/oidc/callback`, scope openid
   profile email, issuer senza `/` finale; consigliato il Keycloak aziendale; logout solo di AURA; gruppi non
   assegnati da Keycloak/AD), sicurezza (§11), rete e sito dell'ente (§12), Stato dei servizi, copie di sicurezza.

---

## 15. Dubbi e lacune (per il coordinatore)
1. **Documenti del progetto non leggibili** da questo agente (nessuno strumento Projects): le funzioni
   consegnate (OdL, Assistenti, Sanità, SISEPS) vengono dalle conversazioni di consegna trovate con la ricerca
   nelle chat; mancano dettagli di interfaccia di Assistenti (posizione nella barra, permesso esatto
   `contratti.assistenti` ipotizzato) e di SISEPS (nome della sotto-scheda, eventuale pagina di abbinamento
   stabilimenti → sedi: dove?).
2. (Risolto il 19/12/2026 nel codice: territorio, categorie ed esempi sono impostazioni dell'ente.)
3. Flusso «Ricerca con l'assistente» della SPEC cita «cronologia, feedback»: nel codice locale la chat non salva
   la cronologia e non ha pulsanti di giudizio (feedback esiste solo per le ricerche pubbliche).
4. Superfici delle sedi: nomenclatura urbanistica solo proposta (non nel codice).
5. SPEC «profili opzionali (worker…)»: nel compose il worker non ha profilo.
6. Intestazioni HTTP/CSP e gestione delle dipendenze per la pagina Servizi IT: nessuna documentazione dedicata
   nel repository locale.
7. (Risolto il 21/12/2026: «Aggiungi contratto» attivo per i tipi diversi dall'affidamento diretto.)
8. mcp-anac (22/12): servizio di AURA, al posto del progetto esterno anac-mcp. Mockup e schermate da rifare.
