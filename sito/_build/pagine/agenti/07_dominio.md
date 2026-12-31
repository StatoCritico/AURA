## Regole di dominio

### Codici dei contratti

Ogni contratto ha un codice che dice famiglia, anno e categoria. Codice, anno, categoria, progressivo e
sigla sono **fissi dalla creazione**. Dettagli: @/guida/contratti.html#codici-contratto

| Famiglia | Forma del codice | Esempio | Sotto-voce di Contratti |
|---|---|---|---|
| Affidamento diretto e altri tipi (anche senza tipo) | `AAXNN`: anno a due cifre, lettera della categoria, progressivo | `26L05` | Diretti |
| Accordo quadro (tipo AQ) | `AQNN` | `AQ03` | Accordi quadro |
| Contratto applicativo (tipo CA) | `AQNNCANN`: accordo quadro + numero dell'applicativo | `AQ03CA04` | Contratti applicativi |
| Gara (tipo BG) | `AAGNN`: la G sta solo nel codice, la gara ha la sua categoria | `27G01` | Gare |
| Global service (tipo GS) | `GSNN` | `GS04` | Global |

- **Lettere della categoria** (valori fissi del database, scheda Categorie): **L** Lavori, **F** Forniture,
  **S** Servizi, **I** Servizi professionali, **E** Servizi professionali energy, **U** Utenze, **P** Patrimonio,
  **O** Occasionali, **R** PNRR, **A** Emergenze e calamità. Le lettere non si aggiungono; i nomi si possono
  adattare all'ente nell'installazione (`CONTRATTI_CATEGORIE_ETICHETTE`, es. la A con il nome dell'evento).
  @/guida/contratti.html#categorie
- Le sigle di tipo AQ, CA, BG, GS decidono il codice: non si cambiano né si chiudono.
- **Codici** (scheda): le versioni del codice dei contratti pubblici dal D.Lgs. 50/2016 in poi (es. D.Lgs.
  36/2023, con il correttivo). Ogni contratto tiene il codice vigente quando è nato e i modelli di atto lo
  seguono.
- **Fase del contratto** (campo «Fase», dice a che punto è): pianificazione, istruttoria, gara, affidamento,
  esecuzione, sospensione, collaudo, verifica, consegna, chiusura, revoca. **Non confonderla** con le fasi
  00-99, che sono le sottocartelle dei documenti. I contratti creati dai Nuovi affidamenti nascono sempre in
  **istruttoria**, anche gli incarichi professionali (I, E).
- Nell'elenco i filtri per categoria sono interruttori (più lettere = tutte quelle categorie); poi anno,
  classificazione, fase, operatore. «Crea atto» apre Atti → Nuovo atto con il contratto già scelto. Gli
  affidamenti diretti nascono dal modulo del RUP (Contratti → Nuovi affidamenti, sotto); il codice lo assegna
  l'archivio. «Aggiungi contratto» crea gli altri tipi (accordi quadro, applicativi, gare, global service,
  utenze), anche con la cartella. Alla creazione da un Nuovo affidamento AURA scrive in 01_Istruttoria una
  dichiarazione di assenza di conflitto di interessi per persona (RUP, DEC o DL, CSE; dipendente o esterno) dal
  modello unico AURA_DICH_CONFLITTO. Un contratto può avere più CIG e più CUP, uno
  principale ciascuno (scheda «CIG e CUP»); l'elenco ha l'oggetto esteso (titolo), l'oggetto compatto (nome della
  cartella) e l'oggetto scritto dal RUP.

### Nuovi affidamenti: modulo del RUP e attivazione

Flusso degli affidamenti diretti (@/guida/contratti.html#nuovi-affidamenti, @/manuale/contratto.html#nascita):
1. **Il RUP** (solo chi è nell'anagrafica dei RUP) compila il modulo in Contratti → Nuovi affidamenti, anche più
   bozze insieme. La **categoria** decide la **natura**: L lavori, S servizi, I/E/O servizi di natura intellettuale
   (incarichi a professionisti), F chiede «con posa?» (fornitura mera o con posa), R/A/P chiedono la natura;
   **U (utenze) non passa dal modulo**. Lavori: **DL e CSE** (CSE facoltativo con avviso), categorie **OG/OS**
   multiple (OG1, OG11, OS28, OS30 in cima), tipo di intervento; altre nature: **DEC**. **DEC/DL sempre obbligatorio.** DL/CSE/DEC sono testo
   libero, con i suggerimenti dell'anagrafica (prima chi ha un incarico in corso da DL o CSE, poi gli altri
   professionisti e i RUP; dall'e-mail si ricava il nome); l'operatore si suggerisce per categoria e si ricava dalla
   partita IVA. Motivazione al massimo 1000
   caratteri, con la **bozza dal preventivo** scritta dal modello («Proponi la motivazione dal preventivo»: il RUP la
   corregge e la accetta; «[DA COMPLETARE: …]» blocca l'invio); finanziamento Stato/Regione/Azienda (predefinito Azienda; CUP facoltativo per tutti);
   oggetto completo (fino a 2000 caratteri) e **CPV proposto** (obbligatorio); due date: quella entro cui eseguire le
   prestazioni, opzioni escluse, e, con le opzioni, la scadenza con le opzioni (successiva, durata totale); documento sulla sicurezza
   tra le scelte ammesse per la natura.
2. **Importi**: valore complessivo = base + oneri della sicurezza + opzioni; **soglia 150.000 €, opzioni
   comprese** (dal valore uguale o superiore l'invio è rifiutato); oneri e manodopera (obbligatori e maggiori di zero per lavori, servizi e forniture con posa, assenti
   negli altri casi) e sconto (sempre obbligatorio) in % (predefinita) o €; sconto anche da **offerta a PU** (totale offerto
   senza IVA, con gli oneri solo se li comprende la base d'asta: lo sconto si ricava); IVA 4, 5, 10 o 22% (predefinita 22);
   base d'asta con oneri esclusi o inclusi (% in aggiunta se esclusi, a scorporo se inclusi: 5% → base ribassabile = importo × 100/105);
   importo contrattuale = base ribassabile − sconto + oneri (senza opzioni). Allegato il preventivo
   (PDF o immagine) AURA compila gli importi ancora vuoti; il RUP li controlla. La congruità si dichiara sull'importo
   contrattuale calcolato. C'è il
   controllo degli importi (coerenti, da verificare, non verificabili): solo avvisi.
3. **Invia all'ufficio**: tutto controllato (schermata «Da completare»), e-mail agli **Attivatori** (scelti in
   Amministrazione → Organizzazione → Destinatari delle e-mail; se nessuno, il gruppo Amministrativi).
4. **L'attivatore** (permesso «Presa in carico», senza scheda propria) prende in carico o assegna, respinge con il
   motivo, conferma l'**oggetto completo** (con i titoli simili) e quello **compatto** proposto da AURA, conferma o cambia il **CPV** (principale e secondari) e sceglie il **CCNL**. **Il
   RUP può proporre il CPV, non sceglie il CCNL.** Un affidamento respinto torna al RUP per e-mail e in cima al suo elenco.
5. **Crea contratto**: tipo AD, fase istruttoria, sigla dell'attivatore, cartella con la fase **01_Istruttoria**
   (riepilogo del modulo, dichiarazioni di conflitto di interessi di RUP e DEC/DL, preventivi).

### CPV e CCNL

- **CPV** (vocabolario CPV 2008, @/guida/contratti.html#nuovi-affidamenti-cpv): selezionabili solo categorie e
  sottocategorie (comunicato ANAC del 9/5/2023), più gruppi e classi senza codici più precisi sotto; **mai i codici
  con cifra di controllo «-0»** (non accettati da alcune piattaforme regionali di e-procurement). Divisioni per
  natura: forniture 03-44 e 48, lavori 45, servizi 50-98; un codice di altra natura chiede conferma (es. i servizi
  di installazione di una fornitura con posa vanno come CPV secondario). Finestra: Proposte di AURA · Cerca ·
  Albero; riaperta, riparte dall'ultimo codice scelto. Aggiornamento: ogni mese dal repository di AURA, oppure
  file di TED caricato a mano (Archivi → Aggiornamenti → Fonti).
- **CCNL** (@/guida/contratti.html#nuovi-affidamenti-ccnl): codice dell'Archivio nazionale dei contratti
  collettivi del **CNEL** (4 caratteri, lo stesso di UniEmens), o `NA` «Non applicabile» (solo pulsante, mai
  proposto da AURA). Proposte: prima il CCNL indicato nel preventivo; per gli **incarichi professionali** per primo
  il CCNL degli **studi professionali** (H442); poi i CCNL che coprono le attività ATECO dell'appalto, firmati da
  CGIL, CISL e UIL, di settore. Il CCNL deve riguardare l'attività svolta nell'appalto (art. 11 d.lgs. 36/2023).
  Elenco aggiornato ogni settimana dal CNEL (Archivi → Aggiornamenti → Fonti).

### Scheda del contratto

«Vai a scheda», in alto o nel tasto destro. Schede: **Dati** · **Ordini di lavoro** (non negli accordi quadro né nei servizi
professionali) · **Contratti applicativi** (solo negli accordi quadro) · **Ruoli** (o **Ruoli coperti** nei
servizi professionali) · **Cronologia** (eventi ricostruiti dai dati e dai documenti delle cartelle di fase,
con fonte, conflitti e lacune; esportazione CSV e DOCX) · **Documenti** (ricerca nel testo dei file della
cartella, indicizzati dal worker ogni 10 minuti) · **Storico** (ogni modifica campo per campo, con l'autore).
@/guida/contratti.html#contratti-scheda-contratto

### Ordini di lavoro (OdL)

- Gli OdL **sostituiscono gli interventi** in tutti i contratti **tranne accordi quadro e servizi
  professionali**. Gli interventi già inseriti si vedono ancora, accanto all'OdL che li ha sostituiti, ma non
  si creano né modificano più.
- **Nome**: codice del contratto + «OdL» + numero a due cifre: `AQ03CA04 OdL 02`, `26L05 OdL 01`. AURA
  riconosce anche `AQ3CA4 OdL 2`, `AQ03CA04-OdL02`, «OdL 4.02» o «04.02» dentro un accordo quadro, «OdL 02»
  nel contratto aperto; nel testo libero serve la parola «OdL»; se il nome è ambiguo AURA mostra le
  possibilità.
- Ogni OdL ha progetto, avvio, importo; in alto il riepilogo con ordini validi, **ordinato**, importo del
  contratto e **residuo** (gli annullati non contano). **Stati**: emesso, in corso, sospeso, concluso,
  annullato.
- **Contabilità**: nei contratti applicativi SAL e certificati seguono il contratto; negli altri ogni OdL ha
  la sottocartella `49_Contab/OdL NN`, una numerazione propria di SAL e certificati, contabilizzato,
  liquidato e residuo. In Atti → Nuovo atto si sceglie l'«Ordine di lavoro».
- Un OdL con atti collegati **non si elimina: si annulla**. I ruoli (DL, CSE…) restano del contratto.
@/guida/contratti.html#contratti-scheda-contratto-ordini-lavoro

### RUP e assistenti al RUP

- **RUP** (Amministrazione → Organizzazione → RUP): anagrafica dei responsabili unici del progetto usata negli atti; importazione o
  aggiornamento da un elenco Word con anteprima; solo l'amministratore unisce i doppioni ed elimina (i
  contratti vanno prima riversati su un altro RUP). Un RUP si disattiva togliendo «Attivo».
  @/guida/amministrazione.html#rup
- **Assistente al RUP** (Contratti → Assistenti): ogni RUP associa a ciascun suo contratto un assistente,
  scelto tra i RUP attivi e diverso dal RUP del contratto. Possono associarlo il RUP del contratto (per i
  suoi) e gli amministratori (per tutti); serve «Usa» sulla scheda. Comandi «Conferma», «Cambia», «Togli».
- L'assistente ha sul contratto **gli stessi poteri del RUP** (I miei atti: apertura, modifica, verifiche;
  Home; strumenti MCP; eliminazione nelle fasi gestite dal RUP e miste); il registro annota quando ha agito
  come assistente. Riceve anche gli **avvisi normativi** degli atti del contratto. **Restano solo del RUP**: i
  segnaposto `rup_*` dei modelli e l'invio a Bitrix24.
- Se il RUP del contratto cambia, l'associazione resta ma «da confermare»; se il nuovo RUP è proprio
  l'assistente, l'associazione si toglie da sola. @/guida/contratti.html#assistenti

### Ruoli nei contratti

Tipi di ruolo (Contratti → Tipi di ruolo): direttore dei lavori (DL), direttore dell'esecuzione (DEC),
coordinatori della sicurezza (CSP, CSE), collaudatore, progettista, verificatore, assistente al RUP…, con i
nomi alternativi con cui vengono riconosciuti nei dati importati. Nella scheda del contratto, Ruoli: ruolo,
persona, fase, dal, al, compenso. @/guida/contratti.html#tipi-ruolo

### Fasi 00-99 (cartelle dei documenti)

Ogni contratto ha una cartella nell'archivio CONTRATTI dell'ente; dentro, una sottocartella per fase con il
nome esatto `NN_Nome` (AURA riconosce e crea **solo** le cartelle con il nome esatto, maiuscole indifferenti).
Gli atti di «I miei atti» vanno in `<cartella del contratto>/<NN_Fase>`. La colonna **Gestione** dice chi
gestisce, e quindi può eliminare, gli atti della fase: **Amministrativi** (di qualunque contratto), **RUP**
(il RUP del contratto e il suo assistente), **Mista** (entrambi). L'amministratore elimina sempre.
`_Lavoro` è una cartella di lavoro fuori numerazione, non una fase. Le fasi le modifica l'amministratore
(Atti → Fasi). @/guida/atti.html#fasi

{{FASI}}

### Atti

- **I miei atti** (@/guida/atti.html#miei-atti): atti dell'utente; Admin e Amministrativi vedono tutti, un RUP
  i propri e quelli dei suoi contratti, gli altri i propri. **Nuovo atto**: per un contratto o libero, fase,
  modello (con una fase: a discesa fra i suoi; senza: si cerca per parole e porta la sua fase), codice dei contratti pubblici (predefinito quello vigente),
  ordine di lavoro.
- **Editor**: a sinistra domande iniziali e le 4 fasi dell'atto con i dati; a destra azioni, esiti dei
  controlli e atto completo aggiornato mentre si scrive; «Riscrivi», «Spiegazione», «Aggiungi riferimenti
  dalla libreria normativa», «Scarica il documento», «Versioni». Un testo riscritto si può proporre al
  gestore dei modelli.
- **Versioni**: una versione nasce solo se il contenuto cambia (stesso testo in ODT, DOCX, PDF, PDF/A = una
  versione); impronta SHA-256, copia conservata 10 anni (`AURA_VERSIONI_ANNI`), verifica del file nella
  cartella, confronto, ripristino.
- **Controllo atti** (ruolo controllore): controllo successivo di regolarità amministrativa. Si carica
  l'atto, AURA verifica i punti della checklist e i riferimenti normativi e propone un esito per punto; il
  controllore decide («Esito del controllore», «Motivazione (obbligatoria)») ed esporta il verbale (PDF,
  PDF/A, ODT, DOCX). Esiti: Conforme, Conforme con rilievi, Non conforme.
- **Modelli e checklist**: modelli degli atti, specificità (testi comuni a più modelli) e checklist di
  controllo. Il gestore dei modelli prepara le bozze (condizioni «Quando compare», dati, valori calcolati,
  scenari di prova); **solo l'amministratore pubblica**. Gli atti già iniziati restano sulla versione del
  modello con cui sono nati.
- **Libreria normativa**: norme da Normattiva aggiornate ogni notte, regolamenti e norme caricate a mano,
  consultazione degli articoli vigenti.

### Patrimonio

- Gerarchia: **ambiti** → **comuni** → **sedi** (immobili, terreni, immobili da reddito, fabbricati
  dismessi) → **padiglioni**; per ogni sede le **unità catastali** (scheda Catasto) e le **superfici**
  (interna, pavimentata, verde, scoperta, catastale).
- **Sede in costruzione** (campo «In costruzione», con «Fine lavori prevista» facoltativa): si usa in tutte le pagine, ma con padiglioni,
  impianti e contatori resta fuori dalle rendicontazioni (canoni per la trasparenza, ARERA, CER, copertura APE e diagnosi, accise e IVA,
  documento di strategia antincendio, emissioni, censimento MEF). Il segno si toglie a mano; da allora la sede entra. Non può essere
  insieme «Dismessa». I contratti si pubblicano comunque. Anche un solo **padiglione** può esserlo: esce lui, la sede no. Passata la fine lavori,
  AURA avvisa il RUP dei lavori all'apertura (1, 2, 3 giorni dopo, poi ogni 30 dalla data). @/guida/patrimonio.html#sedi-in-costruzione
- **Codice della sede** = numero dell'ambito (1-99) + 3 caratteri: `1ABC`, `12ABC`. L'ambito è ciò che resta tolti gli ultimi 3.
- Nelle tabelle **nessuna riga si cancella: si chiude** (validità). Comandi comuni: Elenco/Scheda singola,
  filtri per colonna, esportazione `.ods`, `.xlsx`, CSV e reimportazione del foglio modificato con anteprima.
- **Mappa**: ortofoto, confini amministrativi, particelle catastali ed edifici; viste 2D, 3D e Modello. Si apre
  sulla vista del territorio impostata in Amministrazione → Organizzazione → Profilo dell'ente → Territorio (vuota: l'Italia intera);
  il pulsante che torna alla vista d'insieme porta il nome breve del territorio (vuoto: «Territorio»).
  @/guida/amministrazione.html#profilo-territorio
  **Identifica**: correzione delle particelle di una sede scegliendole sulla mappa catastale (WFS
  dell'Agenzia delle Entrate), con anteprima e conferma (serve «Usa»).
- **Popolare i dati**: Archivi → Popola da banche dati (comuni ISTAT, posizioni dai civici ANNCSU,
  particelle dal catasto, contratti e operatori dalla BDNCP di ANAC; mai doppioni, mai cancellazioni) e
  Archivi → Censimento MEF. Gli import MEF e ANAC propongono il codice fiscale del Profilo dell'ente (o
  `PATRIMONIO_CF_ENTE`); senza codice lo scaricamento non parte. @/guida/archivi.html#popola
- **Censito nel gestionale tecnico** (casella della sede): la sede è registrata nel software di gestione tecnica
  dell'ufficio; con `PATRIMONIO_NOME_GESTIONALE` diventa «Censito in <nome>».

### BIM

- La **sede** scelta vale per tutta la voce. Un **modello** = file IFC con titolo, disciplina (architettonico, strutturale, impianti, meccanico,
  elettrico, antincendio, idrico, coordinato, altro) e fase (stato di fatto, progetto, as built); padiglione e contratto facoltativi.
  Ogni caricamento è una **versione**; stati: in coda, conversione in corso, pronto, conversione non riuscita. L'originale non si
  modifica. @/guida/bim.html#modelli
- **Interferenze**: compenetrazione oltre una tolleranza, distanza minima, doppioni, fra due gruppi scelti per modello e classe; stati
  degli esiti: nuovo, accettato, risolto, ignorato. **IDS**: superata, non superata, **non eseguita** (mai data per superata).
  **Confronto** per GUID IFC. @/guida/bim.html#verifica
- **Gruppi e matrici**: coppie di gruppi di elementi controllate insieme; «Solo ciò che è cambiato». **Automazioni**: controlli a ogni versione
  nuova. **Codici** di locali e asset: formati dell'ente, controllo, confronto con l'elenco del gestionale. @/guida/bim.html#verifica-gruppi
- **Tavole**: una **serie** raccoglie i fogli; lo **spazio carta** compone un foglio con finestre sul modello, ognuna nella sua scala; una
  **revisione** emessa conserva il PDF e non si modifica; **Stampe** unisce fino a 1000 tavole, anche di sedi diverse, in un PDF, uno per serie o
  uno ZIP. La scheda del browser deve restare aperta mentre disegna; se si interrompe si riprende dal Registro. I file restano 7 giorni. @/guida/bim.html#tavole
- **Approvazioni** delle versioni: in lavorazione, condivisa, in verifica, approvata, respinta, superata. Registro interno, **non** una firma
  digitale. @/guida/bim.html#modelli-approvazioni
- **Rilievi**: nuvole di punti LAS, LAZ, PLY, E57 sopra il modello, con misure e allineamento; altri formati si convertono prima. @/guida/bim.html#modelli-rilievi
- **Segnalazioni** in BCF 2.1 e 3.0. **Giornale dei lavori**: uno per contratto; una pagina chiusa non si cambia, si aggiunge una
  rettifica; la chiusura non è una firma digitale. @/guida/bim.html#cantiere
- **ACDat** (ambiente di condivisione dei dati; CDE in inglese, è la stessa cosa): l'archivio dove enti, progettisti e imprese si
  scambiano i documenti di un'opera. AURA **non è** un ACDat: si collega a quelli che offrono **OpenCDE**, anche più di uno, e usa solo le
  funzioni verificate. Dall'ACDat: documenti scelti e segnalazioni; se una cambia da due parti si mostra il conflitto. Verso l'ACDat: solo
  IFC di versioni BIM e segnalazioni, con anteprima, conferma e registro. Segnalazioni provate solo con un servizio simulato.
  @/guida/bim.html#acdat
- I valori mancanti restano vuoti: AURA non li stima. Le verifiche non sostituiscono la verifica del progetto.

### Visure catastali

- Patrimonio → Visure (@/guida/patrimonio.html#visure), quattro schede: **Accedi**, **Scarica**,
  **Archivio**, **Allinea dati**.
- **Accedi**: canale «SISTER dell'ente» o «Consultazione personale»; con «Apri l'accesso» la pagina
  dell'Agenzia delle Entrate compare dentro AURA e l'utente entra con il **proprio SPID** (qualunque
  gestore) **o la CIE**. AURA e il servizio **non chiedono né conservano credenziali**; i tasti non sono
  registrati.
- **Scarica**: sedi (filtri ambito, comune, in uso/dismesse), documenti (visura aggiornata e storica in PDF
  e XML, planimetria, elaborato planimetrico, mappa) e tipo di catasto (fabbricati e/o terreni).
- **Archivio**: i file per sede, nella cartella delle visure (Amministrazione → Configurazione → Percorsi).
  **Allinea dati**: legge le visure, mostra le differenze con il catasto di AURA e lo aggiorna dopo conferma.
- Limiti: una sessione per utente, al massimo 4 insieme; chiusa dopo 30 minuti di inattività; file
  temporanei conservati 24 ore. Ogni visura è registrata (chi, quando, particella, esito). L'automazione di
  SISTER va **verificata con la convenzione SISTER dell'ente** prima di attivare il servizio.
- Percorso passo per passo: @/manuale/visure-catasto.html
