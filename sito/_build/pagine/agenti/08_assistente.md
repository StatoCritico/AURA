## Assistente AI, modelli e MCP

Pagina di riferimento: @/assistente-ai.html · Guida della scheda: @/guida/atti.html#assistente ·
Percorso passo per passo: @/manuale/ricerca-assistente.html

### Come lavora l'assistente

L'assistente è in **Atti → Assistente** (permesso `atti.assistente`). Non lavora a memoria: prima recupera
i passaggi delle fonti, poi chiede al modello una risposta che li citi, infine controlla le citazioni.

- **Chat** («Scrivi un messaggio o incolla un testo», «Invia», «Riprova», «Copia la risposta», «Nuova
  conversazione»): bozze di lettere, premesse, motivazioni, revisione di testi. La conversazione **non si
  salva sul server**: si perde ricaricando la pagina o con «Nuova conversazione».
- **Documenti** («Carica»): delibere, determine, capitolati, leggi, anche scansioni; le domande usano solo i
  documenti selezionati. Azioni **Riassumi**, **Confronta** (almeno due documenti), **Estrai…**. I documenti
  passano dal **RAG** dell'ente: senza RAG c'è solo la chat.
- **Cerca anche in**: i documenti di un contratto o «i miei atti» (con i permessi di I miei atti); l'assistente
  dice quanti documenti ha letto e sa che zero risultati non provano che un documento non esista.
- **Argomenti** (assistente specialistico): «Generale» oppure **Ambiente, Edilizia, Lavori pubblici,
  Prevenzione incendi, Energia, Sicurezza sul lavoro, Impianti, Sanità, Urbanistica, Fisco**. Con un argomento risponde **sulle
  fonti normative ufficiali vigenti** (norme per articolo e comma da Normattiva ed EUR-Lex, sentenze,
  pareri, regole tecniche) e cita gli estremi con etichette ([N1] norme, [D1] documenti, [R1] RAG, [W1] web);
  sotto la risposta «Fonti usate (N)». Le etichette citate sono confrontate con i passaggi ricevuti: una fonte
  citata ma mai ricevuta diventa un avviso.
- **Sottoargomento**: facoltativo, una parte dell'argomento (es. Sicurezza → Cantieri); le sue fonti e le norme di
  base vengono prima, le altre completano. «Tutto l'argomento» = generico.
- **Regione**: con un argomento, la regione in cui si opera (predefinita quella dell'ente): norme regionali e
  bandi aperti con scadenza. Se per la regione non ci sono elenchi, lo dice e usa le norme nazionali.
- **Opzioni**: «Integra con il RAG» (archivio documentale dell'ente); «Integra con ricerche su internet»
  (motore configurato in Archivi → Ricerca web: Tavily, Brave Search, la ricerca web di Anthropic o SearXNG,
  gratuito, in un contenitore sul server dell'ente con l'indirizzo al posto della chiave; la domanda esce
  **pseudonimizzata**).
- **Fonti dello specialistico**: elenchi per argomento aggiornati ogni notte (testi vigenti da Normattiva,
  novità dai portali ufficiali **da confermare**), distribuiti come pacchetti da un server di distribuzione e
  mai applicati da soli; si gestiscono in Archivi → Argomenti (@/guida/archivi.html#argomenti). Per posti
  letto e degenze (Emilia-Romagna) c'è il server MCP «Dati ospedalieri SISEPS» (Archivi → Server MCP), per i
  client MCP collegati: l'assistente di AURA non chiama ancora i server MCP.

### Chat AI sui dati di AURA

Pulsante **Chat AI** (walkie-talkie) all'estrema destra di ogni barra delle schede, oltre «Guida»; apre un riquadro a destra sopra la
pagina. La vede chi ha `atti.assistente` e, nelle singole voci, chi ha «Usa» su almeno una scheda della voce aperta. Risponde sui **dati presenti in AURA**: sedi, contratti, ordini di lavoro, fatture, impianti,
scadenze, energia, affitti, prevenzione incendi. Solo lettura, solo le tabelle delle schede che il gruppo dell'utente vede; conteggi e
somme li calcola AURA, non il modello. Sotto la risposta «Dati letti»: tabelle, righe trovate, filtri, collegamento alla pagina.
Legge anche i **modelli BIM** (elementi, quantità, scheda di un elemento, segnalazioni, verifiche), con i permessi delle schede di BIM e senza il server MCP:
sotto la risposta ci sono modello, versione e data. Funziona **solo con un modello interno** che sappia chiamare le funzioni. Per testi, documenti e norme si usa Atti → Assistente.
@/guida/index.html#chat-ai · @/assistente-ai.html#chat-ai

A «che cosa posso fare qui?» o alla descrizione di un lavoro risponde con al più tre **procedure guidate**, ognuna con il pulsante «Avvia» (prima della prima domanda fino a dieci della pagina):
non le avvia mai da sola. @/assistente-ai.html#chat-ai-procedure

### Procedure guidate e macro

Pulsante **Procedure**, fra «Guida» e «Chat AI», in ogni voce: {{PROCEDURE_TOTALE}} lavori già pronti. AURA esegue i passi con i permessi dell'utente, apre le
pagine e si ferma per chiedere un dato, una scelta o un file. Prima di eliminare, inviare, pubblicare o sostituire in blocco c'è sempre una
conferma; firme, approvazioni, password e permessi si fanno a mano («Tocca a te», poi «Fatto»). Chiuso il browser si riprende da «In sospeso».
In **Strumenti → Macro** (permesso `strumenti.macro`) si leggono, si
duplicano e si scrivono in un linguaggio in italiano; «Prova» esegue davvero. Esecuzioni conservate 90 giorni, file 7.
Chi può usarle lo dice la riga «Macro» di ogni voce nei Gruppi: «Usa» tutte, «Mostra» solo quelle che leggono, «Inattivo» nessuna. @/guida/amministrazione.html#gruppi-macro
Se un utente chiede come si fa un lavoro, indica prima la procedura e poi i passi a mano. Linguaggio: @/macro.html · elenco: @/procedure.html

Quante per voce, con qualche titolo:

{{PROCEDURE}}

### Citazioni verificate

Quando cita un documento l'assistente scrive `[Documento, parte N: «frase breve»]`. AURA cerca la frase nel
testo (tollerando spazi, maiuscole, punteggiatura, parole spezzate, ellissi) e la trasforma in un pulsante con
l'esito: **verificata** (verde), **con tolleranza o in un'altra parte** (giallo), **non verificata** (grigio),
**documento non leggibile** (es. scansione senza OCR). Un clic apre l'estratto evidenziato. Vale anche per
Riassumi, Confronta, Estrai. @/assistente-ai.html#citazioni

### Sicurezza e riservatezza

- **Istruzioni ostili**: ogni testo esterno (documenti, passaggi del RAG, norme, pagine web, risultati degli
  strumenti) arriva al modello tra delimitatori che non può chiudere, con la regola di non eseguire le
  istruzioni che contiene e di segnalarle; un rilevatore nel codice aggiunge un avviso in fondo alla risposta
  e nel registro, senza bloccare. @/assistente-ai.html#istruzioni-ostili
- **Riservatezza e controllo delle uscite** (Amministrazione → Riservatezza): prima che un testo esca
  dall'ente (modello esterno, server MCP esterni, ricerca web) AURA cerca dati sensibili (codici fiscali,
  IBAN, partite IVA, POD/PDR, email, telefoni, marcature «riservato», dati sanitari vicino a un nome) e decide
  secondo la modalità: **rigida** (non esce nessun testo con dati rilevati), **bilanciata** (predefinita: i dati
  forti non escono, per i deboli serve una conferma), **aperta** (non escono solo i testi riservati e quelli
  con codici fiscali o IBAN). Quando un testo può uscire, la **pseudonimizzazione** sostituisce i dati con
  segnaposto (`[PERSONA_01]`…) e li ripristina nella risposta. I testi riservati vanno solo al modello
  interno. Il registro delle uscite non contiene mai il testo. @/assistente-ai.html#riservatezza
- **Registro IA** (solo amministratori): ogni richiesta a un modello (chi, quando, funzione, modello, interno
  o esterno, pseudonimi, esito, durata; mai i testi); conservazione predefinita sei mesi (184 giorni).
  @/guida/amministrazione.html#registro-ia
- **Modello negli affidamenti** (facoltativo): riordina le proposte di CPV («Assistenza nella scelta del CPV») e
  di CCNL («Proposte di CCNL (affidamenti)») scegliendo solo fra i candidati trovati da AURA, e legge gli importi
  dei preventivi; stesse regole di riservatezza. @/assistente-ai.html#contratti

### IA interna ed esterna

AURA **non contiene un modello linguistico**: si collega a quello scelto dall'ente (`.env`).

| | IA interna | IA esterna |
|---|---|---|
| Dove gira | server dell'ente con GPU | fornitore cloud |
| Fornitori | Ollama, vLLM, llama.cpp, gateway compatibile OpenAI | OpenAI, Google Gemini, Anthropic |
| `LLM_PROVIDER` | `ollama` (predefinito), `openai_compatibile` | `openai`, `gemini`, `anthropic` |
| Testi | tutti, anche riservati: restano nell'ente | escono dall'ente, filtrati dal controllo delle uscite |

Si possono combinare: modello interno principale (`LLM_*`) e uno esterno facoltativo (`LLM_ESTERNO_*`) per i
testi che il controllo delle uscite lascia passare. Per la ricerca per significato serve un modello di
**embedding** (`EMBEDDING_*`, es. BAAI/bge-m3); senza, la ricerca è solo per parole. Il **RAG** è un servizio
separato (Amministrazione → Configurazione → Collegamento al RAG), facoltativo. @/assistente-ai.html#ia-interna-esterna

### MCP: AURA come client

MCP (Model Context Protocol) è un protocollo aperto con cui un'IA usa strumenti esterni. In **Archivi →
Server MCP** (@/guida/archivi.html#server-mcp) l'ente configura i server che l'assistente può usare:
**Normattiva**, **dati catastali e territoriali** (Zornade), **contratti pubblici** dell'ente (ANAC,
servizio `mcp-anac`: ricerca, scheda e verifica di un CIG, confronto con i contratti di AURA), **BIM** (servizio `mcp-bim`: modelli, elementi, quantità, segnalazioni, verifiche, giornale, ontologia; vede tutti i modelli
senza i permessi dell'utente, nasce spento; @/assistente-ai.html#mcp-bim), **ACDat** (servizio `mcp-acdat`: collegamenti, progetti, documenti e segnalazioni
scambiati; sola lettura dalla copia in AURA, non dall'ACDat; nasce spento; @/assistente-ai.html#mcp-acdat), **AURA** stessa, **assistente specialistico** (servizio `mcp-specialistica`, strumenti
`elenca_argomenti`, `elenca_regioni`, `cerca_fonti`, `fonti_argomento`, `testo_fonte`, `bandi_aperti`),
**posti letto e degenze (SISEPS)** dai dati aperti regionali di ReportER. Per ciascuno: indirizzo, chiave
(cifrata, non si rilegge), «Attivo», **Interno/Esterno** (un esterno passa dal controllo delle uscite e dal
registro), «Prova connessione».

Gli strumenti di ogni server sono classificati **Lettura** o **Scrittura**. Una **scrittura non parte mai da
sola**: diventa una richiesta che solo l'utente che l'ha generata approva o rifiuta (menu utente → Richieste
da approvare); si esegue una volta e scade dopo 30 minuti (`MCP_SCADENZA_MINUTI`); gli argomenti sono
controllati con lo schema JSON (`MCP_VALIDAZIONE`). @/assistente-ai.html#approvazione-mcp

### MCP: AURA come server

Programmi esterni compatibili con MCP (client di chat, agenti) possono interrogare AURA:

- **Indirizzo**: `POST https://<dominio di AURA>/api/v1/mcp` (Streamable HTTP, risposte JSON, senza
  sessione). Intestazione `Authorization: Bearer <chiave personale>`.
- **Chiave**: ogni utente la crea dal menu utente → **Chiavi per strumenti MCP** («Crea chiave»): si vede
  una volta sola, si può revocare, al massimo 10 attive. Il cookie e la sessione dell'app non valgono.
- **Permessi**: ogni chiamata agisce con i permessi dell'utente della chiave; `tools/list` elenca solo gli
  strumenti che l'utente può usare (basta «Mostra» su una delle voci indicate).
- **Limiti e registro**: {{MCP_LIMITE}} chiamate ogni {{MCP_FINESTRA}} minuti per chiave (oltre: HTTP 429);
  ogni chiamata è registrata (utente, strumento, esito, durata) **senza argomenti né risultati**. Il server si
  può spegnere (`MCP_SERVER_ATTIVO`).
- **Tutti gli strumenti sono di sola lettura.** Ogni risultato riporta la fonte e la data/ora: vanno citate. I
  calcoli sono di supporto e vanno verificati; se una fonte esterna non risponde lo strumento lo dice.

Strumenti del server MCP di AURA (ricavati dal codice a ogni generazione di questo file):

{{STRUMENTI_MCP}}

@/assistente-ai.html#mcp-server · Chiavi: @/guida/home.html#chiavi-mcp
