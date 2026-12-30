# Chat AI: domande sui dati di AURA da ogni pagina (25/12/2026)

Richiesta dell'utente del 25/12/2026: un pulsante «Chat AI» con il walkie-talkie in tutti i menu, all'estrema destra oltre il «?», che apre un
riquadro flottante su circa il 25% destro della pagina, con l'assistente pronto a rispondere sui dati presenti in AURA.

## In breve

- **App**: `frontend/src/lib/ui/chat_ai.dart` (stato, pulsante, riquadro), montato una volta sola in `home_shell.dart`. `BarraSchede` mette il
  pulsante nella barra di primo livello della voce; se la barra non c'è (AURA-Home, pagine di dettaglio) o i nomi delle schede non ci starebbero
  più, lo mostra la barra con il nome della voce. Un pulsante solo per pagina: test `frontend/src/test/chat_ai_test.dart`.
- **API**: `GET /api/v1/chat-ai` (si può usare?), `POST /api/v1/chat-ai/messaggi` {messaggi, pagina, sottopagina?} → {testo, dati, avvisi, procedure}
  (`api/src/routers/chat_ai.py`).
- **Dati**: `common/chat_dati.py`, catalogo di tabelle e interrogazioni di sola lettura. **Nessuna migrazione, nessuna variabile nuova.**

## Come risponde

Il modello interno riceve l'elenco delle tabelle che l'utente vede e gli strumenti; a ogni passo chiede uno strumento o risponde. AURA esegue lo
strumento con i permessi dell'utente e gli restituisce il risultato tra `<<<` e `>>>`. Al più 8 passi e 100 secondi, poi deve rispondere con ciò che
ha (nginx chiude a 180 secondi). Un errore («campo sconosciuto», «nessun elemento») torna al modello, che può correggersi; se un filtro di testo non
trova nulla gli si danno i valori presenti nella colonna.

| Strumento | Che cosa fa |
|---|---|
| `struttura_dati` | campi di una tabella: tipo, significato, valori ammessi |
| `interroga_dati` | righe con filtri e ordine, oppure conta, somma, media, minimo, massimo, anche per gruppi |
| `sede`, `contratto`, `atti_del_contratto`, `articolo_vigente`, `calcola_termine` | gli stessi del server MCP |
| `corrispondenza_del_contratto` | lettere e PEC, con la visibilità della scheda Corrispondenza; mai le registrazioni riservate |
| `cerca_nei_documenti` | estratti dal testo dei documenti visibili all'utente |
| `bim_elementi`, `bim_quantita`, `bim_elemento` | elementi, conteggi e somme, scheda di un elemento dei modelli BIM (schede Esplora o Visualizzatore) |
| `bim_segnalazioni`, `bim_verifiche` | segnalazioni BCF (Cantiere e BCF) e verifiche con gli esiti (Verifica progetto) |
| `cerca_procedure`, `procedura`, `proponi_procedura` | procedure guidate: cercarle, leggerne passi e domande, proporne una (sotto) |

Un filtro segue i riferimenti con il punto (`sede.comune`, `contratto.operatore`): AURA legge prima gli id della tabella collegata, così funziona anche
con due database separati.

## Modelli BIM (`api/src/strumenti_chat_bim.py`)

Gli elementi non sono righe del database: li leggono gli strumenti `bim_`, con le funzioni di `common/bim/strumenti.py`.
- **Sede e versione.** Se le sedi possibili sono più d'una lo strumento risponde quali sono e l'assistente chiede; di ogni modello si legge l'ultima
  versione pronta. Modello, versione e data stanno in `modelli_letti` per il modello di IA e in `dati[].fonte` per l'app, che li scrive sempre sotto la
  risposta. Se c'è una versione più nuova non ancora pronta, lo dice.
- **Elementi nel visualizzatore.** `dati[].bim` (sede, modelli, al più 500 GUID) apre BIM → Visualizzatore con gli elementi evidenziati; non va al modello di IA.
- **Limiti.** Al più 10 modelli, 30 righe, 40 secondi per lettura; gli indici sono nella stessa memoria di Esplora (`BIM_CACHE_MB`), letti in un thread a
  transazioni chiuse. La prima lettura di un indice già cominciata non si interrompe a metà.
- **Peso.** Descrizioni e istruzioni BIM (meno di 4.500 caratteri) si mandano solo a chi vede quelle schede. Il segnaposto `${bim}` è in `chat_dati_sistema.md`.
- `_BIM_ALTRE` in `common/chat_dati.py`: tabelle dei moduli BIM che possono non esserci; si mostrano solo le colonne elencate.

## Procedure guidate (26/12/2026)

L'utente vuole un'intelligenza artificiale «preaddestrata» sulle procedure. Il modello interno non si riaddestra: a ogni domanda AURA gli mette davanti il
pezzo giusto del catalogo (`api/src/macro_assistente.py`, `common/macro/proposte.py`).

- **Nel prompt**: fino a 6 procedure della pagina aperta e 5 adatte alla domanda, con codice, descrizione e nomi delle domande. Di solito bastano per
  proporre senza altri passi; le altre si trovano con `cerca_procedure`.
- **Pagina aperta**: `pagina` è la voce principale e decide il permesso; `sottopagina` (facoltativa, 200 caratteri) è la chiave completa, `energia.arera#Indagini`.
  Una chiave sconosciuta vale la scheda che la contiene e non arriva mai al modello.
- **Prima di ogni domanda** (30/12/2026) l'app mostra fino a 10 procedure della pagina aperta con «Avvia», lette da `GET /macro/procedure`, senza il modello.
  Nelle voci con la riga «Macro» dei permessi inattiva la chat non ne nomina e non ne propone.
- **`proponi_procedura` {codice, valori?} non esegue**: controlla e aggiunge a `procedure` `{codice, titolo, descrizione, valori}` (al più 3). L'app mostra
  «Avvia»; la avvia l'utente. Un codice inventato, non visibile o non eseguibile dall'utente torna al modello come errore.
- **Valori**: solo nomi di domande esistenti (`chiedi`, `scegli`; mai i file) e del tipo giusto; formato e scelte fisse controllati. Diventano i predefiniti
  della domanda, che si fa comunque. Le scelte lette dai dati si confrontano per codice o nome durante l'esecuzione (motore).
- **Citata ma non proposta**: se la risposta nomina il codice o il titolo intero di una procedura e il modello non ha usato lo strumento, il pulsante si mette lo stesso.
- **Ricerca senza modello** (`common/macro/ricerca.py`): radici italiane, sinonimi (`common/macro/sinonimi.yaml` per l'ufficio, più quelli di
  `ricerca_sinonimi.yaml`, che servono al cittadino e non si toccano), errori di battitura, premio alla pagina aperta. Una domanda generica («che cosa
  posso fare qui?») dà le procedure della pagina nell'ordine consigliato. Prove: `common/tests/procedure_domande.yaml`
  (domande su cui si scelgono pesi e sinonimi; chi aggiunge una procedura importante ne aggiunge una) e `procedure_domande_nuove.yaml` (di controllo: non si ritocca la
  ricerca per farle riuscire). Il 27/12/2026, con 982 procedure visibili: prima 37 volte su 60, fra le prime tre 50 su 60; circa 30 ms a domanda; prompt intero al
  più 12.000 caratteri. La prima richiesta di ogni processo legge le procedure in circa 4 secondi.

### Bozze delle macro

`POST /api/v1/macro/bozza` {richiesta, pagina?, sorgente?} → {sorgente, valida, errori, spiegazione, avvisi} (`api/src/routers/macro_bozza.py`,
`common/macro/bozza.py`). Permesso «Usa» su Strumenti → Macro.

- Il modello riceve una guida ridotta (`macro_sistema.md`), fino a 3 procedure da imitare (stesse tabelle, stessa pagina, di sola lettura se si chiede solo di leggere; 9.000 caratteri), le operazioni, le tabelle e le pagine pertinenti alla
  richiesta e permesse all'utente: circa 10.000 gettoni.
- Parser e catalogo controllano; gli errori tornano al modello con la riga e le operazioni vicine a quelle inventate, per al più 3 correzioni e finché non sono
  passati 100 secondi (150 in tutto). Si dà la versione migliore con gli errori rimasti.
- Non si salva e non si esegue. Le operazioni che si fanno solo a mano e le credenziali non passano il controllo; le conferme le impone il motore, qualunque cosa
  scriva il modello. La richiesta e il testo di partenza stanno tra i delimitatori; il rilevatore A7 guarda il testo di partenza (`avvisi`).
- Solo modello interno (503 con il motivo). Registro IA: funzione «Bozze delle macro».

## Decisioni

- **Niente SQL dal modello.** Sceglie tabella, filtri e funzione; la query la compone SQLAlchemy. I conti li fa il database, non il modello.
- **Permessi per scheda.** Ogni tabella ha le schede che la mostrano (`CATALOGO`). Una tabella non permessa risponde come una che non esiste, anche
  dentro un filtro con il punto. 
- **Chi vede la chat** (decisione dell'utente del 25/12/2026): chi ha Atti → Assistente, in tutte le voci («Usa» per scrivere, con «Mostra» il riquadro è in
  sola consultazione), e chi ha «Usa» nella voce del menu aperta, cioè su almeno una delle sue schede. La voce aperta apre la chat, non i dati. Con i
  permessi iniziali Strumenti è «Usa» per tutti i gruppi: lì la vedono tutti.
- **Fuori dal catalogo**: atti e corrispondenza (hanno strumenti con le regole riga per riga), moduli dei RUP, utenti, referenti, gruppo di lavoro
  antincendio, impostazioni. Colonne mai esposte: `_NASCOSTE` (credenziali, impronte, codici fiscali, contatti, percorsi tecnici).
- **Solo modello interno.** Con il solo modello esterno la chat è spenta (503 con il motivo); con tutti e due `ClientInstradato` usa quello interno,
  qualunque sia la modalità di riservatezza.
- **Il server MCP non cambia.** I nuovi strumenti stanno in `strumenti_chat.py`: una chiave personale data a un programma esterno non apre più dati di prima.
- **Dati letti sotto la risposta**, con righe trovate e filtri: è il controllo che l'utente può fare. Se non si è letto nulla, c'è scritto.
- **Transazioni chiuse prima di aspettare il modello** (`Contesto.libera`): il 25/12/2026 una transazione lunga aveva fermato una migrazione.
- **Istruzioni ostili**: il rilevatore A7 guarda i risultati degli strumenti e aggiunge l'avviso; il modello può solo leggere.
- Le conversazioni non si salvano; al modello vanno gli ultimi 12 messaggi. Registro IA: funzione `chat_ai`, con passi, strumenti ed errori.

## Aggiungere una tabella

Una riga in `CATALOGO` (o in `_TITOLI`, per Energia, Affitti e Prev. incendi) con modello, titolo, schede e una nota breve se il nome non basta. I registri di
Manutenzione entrano da soli. `test_ogni_tabella_del_catalogo_si_legge` la prova e controlla che non esponga colonne riservate.

## Limiti

- Serve un modello che sappia chiamare le funzioni. La prova del 7/12/2026 (`deploy/manutenzione/prova_chiamata_funzioni.py`) ha dato «adatto con limiti»
  per il modello in uso; con questi strumenti e i dati veri va provato sul server.
- La risposta arriva tutta insieme, non parola per parola.
- L'assistente sa quale pagina è aperta (sottoscheda compresa), non quale riga è selezionata.
