# Chat AI: domande sui dati di AURA da ogni pagina (25/12/2026)

Richiesta dell'utente del 25/12/2026: un pulsante «Chat AI» con il walkie-talkie in tutti i menu, all'estrema destra oltre il «?», che apre un
riquadro flottante su circa il 25% destro della pagina, con l'assistente pronto a rispondere sui dati presenti in AURA.

## In breve

- **App**: `frontend/src/lib/ui/chat_ai.dart` (stato, pulsante, riquadro), montato una volta sola in `home_shell.dart`. `BarraSchede` mette il
  pulsante nella barra di primo livello della voce; se la barra non c'è (AURA-Home, pagine di dettaglio) o i nomi delle schede non ci starebbero
  più, lo mostra la barra con il nome della voce. Un pulsante solo per pagina: test `frontend/src/test/chat_ai_test.dart`.
- **API**: `GET /api/v1/chat-ai` (si può usare?), `POST /api/v1/chat-ai/messaggi` {messaggi, pagina} → {testo, dati, avvisi}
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
- L'assistente sa quale voce del menu è aperta, non quale riga è selezionata.
