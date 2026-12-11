# A2 – Ricerca testuale in tutti i documenti accessibili (ramo mikeoss/ricerca)

Proposta A2 della relazione «Funzioni di MikeOSS utili ad AURA – rev. 2», ispirata a MikeOSS
(`docs/document-text-search.md`, AGPL-3.0): idee riprese e riscritte in Python, nessuna parte
sostanziale di codice copiata. Stato al 11/12/2026: fatto e provato (vedi «Test»).

## Cosa fa

- Per ogni documento dell'ente si conserva il **testo estratto** con le pagine e l'impronta SHA-256
  del contenuto (la «versione»): tabella `testi_documenti` (migrazione `0101_testi_documenti.sql`,
  modello `TestoDocumento` in fondo a `common/models.py`, blocco «A2»).
- Due origini:
  - `contratti`: i file della cartella CONTRATTI (`AURA_ARCHIVIO_CONTRATTI`), sotto la cartella di
    ogni contratto valido di NocoBase (`contratti.percorso_cartella`, o quella ricavata da codice,
    sigla e oggetto breve, `common/atti_aura.py`); la `fase` è la sottocartella `NN_Fase`. Le
    cartelle dei contratti applicativi dentro quella del loro accordo quadro vanno all'applicativo.
  - `atto`: il testo degli atti di AURA (`bozze.contenuto_testo`).
- **Indicizzazione nel worker** (`worker/src/ricerca_documenti.py` → `common/testi_documenti.py`):
  la manutenzione di ogni minuto avvia, ogni `RICERCA_DOCUMENTI_INTERVALLO_MINUTI` (10), un giro in
  un task (non blocca le code; il primo un minuto dopo l'avvio; uno alla volta; all'arresto si
  interrompe e riprende al giro dopo):
  1. elenco dei file in un thread; nuovi o cambiati (data di modifica e dimensione) → `in_attesa`,
     spariti → righe tolte (mai se la radice non è montata o una cartella non si legge);
  2. atti nuovi o modificati (`updated_at`; quelli toccati negli ultimi 10 minuti si confrontano
     con l'impronta, perché `updated_at` ha la precisione del secondo); atti eliminati → tolti;
  3. estrazione di al più `RICERCA_DOCUMENTI_MAX_FILE` (200) documenti in attesa: impronta
     invariata → si riprende l'esito precedente senza rileggere; altrimenti converter
     (`/markdown?pagine=separate`, nuovo parametro: pagine dei PDF e delle presentazioni separate
     da `\f`) o lettura diretta per txt/md/csv.
- Stati: `in_attesa`, `indicizzato`, `fallito` (errore definitivo o 3 errori temporanei),
  `ocr_incompleto` (pagine scansionate o immagini senza OCR), `troppo_grande`
  (`RICERCA_DOCUMENTI_MAX_MB`, 25), `escluso` (formati non leggibili, es. dwg). File temporanei e di
  sistema (`~$…`, `.~lock…`, `Thumbs.db`, `desktop.ini`, `.tmp`, cartelle `#recycle`, `@eaDir`…)
  non si registrano. Testo oltre `RICERCA_DOCUMENTI_MAX_CARATTERI` (4 milioni, entro i 16 MB di
  `max_allowed_packet` di MariaDB) troncato e segnalato come «letto solo in parte».
- **OCR**: il converter non ha OCR. Le scansioni si leggono con l'OCR del RAG dell'ente
  (`common/scansioni.py`, già usato per gli atti caricati) solo con `RICERCA_DOCUMENTI_OCR_RAG=1`
  (spento di serie: decine di migliaia di scansioni caricherebbero il RAG); altrimenti
  `ocr_incompleto`, dichiarato nella copertura.
- **Ricerca** (`common/ricerca_documenti.py`): testo letterale 2-500 caratteri, senza maiuscole
  (e, con le collazioni `*_ai_ci`, senza accenti), spazi e punteggiatura compresi, `%` e `_` non
  sono jolly. Ordine: **permessi → ambito → testo → estratti**. Per ogni documento il primo
  estratto con pagina, scostamento (caratteri Unicode da 0) ed evidenza; paginazione per
  documento (1-20, `prossimo`). Ogni risposta ha la **copertura** (totale, indicizzati, parziali,
  in attesa, falliti, OCR incompleto, troppo grandi, esclusi, `completa`, avviso «Zero risultati
  non provano che un testo manchi»).
- **Permessi** = regole di «I miei atti» (`ambito_atti`, `api/src/ambito_bozze.py`): Admin e
  Amministrativi tutto; RUP (gruppo RUP e/o e-mail nella tabella `rup`) i file dei contratti di cui
  è RUP, gli atti di quei contratti e i propri atti senza contratto; gli altri gruppi (e un RUP non
  in tabella) solo i propri atti. Gli atti visibili si leggono al momento dalla tabella `bozze`
  (contratto e autore attuali). Un documento non visibile risponde come inesistente (404).

## API (`api/src/routers/ricerca_documenti.py`, voce `atti`, «Mostra» basta)

```
GET /api/v1/documenti/cerca?testo=&ambito=&contratto_id=&fase=&documento_id=&offset=&limite=
GET /api/v1/documenti/copertura?ambito=&contratto_id=&fase=
GET /api/v1/documenti/contratti            contratti con documenti visibili, con l'etichetta
GET /api/v1/documenti/<id>/testo?pagina=   anteprima (una pagina, o i primi 100.000 caratteri)
```
`ambito`: `tutti` (predefinito), `atti`, `contratto`, `fase` (codice `09` o `09_Atto`),
`documento`. Registro attività (`audit`): `CERCA` con ambito e numero di risultati (mai il testo
cercato), `LEGGE_TESTO`, `CERCA_ASSISTENTE`. Errori: 422 parametri, 503 ricerca oltre
`RICERCA_DOCUMENTI_TIMEOUT` (30 s, solo MySQL: `MAX_EXECUTION_TIME`).

## Assistente (`api/src/ricerca_assistente.py`, poche righe delimitate in `routers/assistente.py`)

- `POST /api/v1/assistente/messaggi` accetta `ambito_ricerca`: `{"contratto_id": …[, "fase": …]}`,
  `{"documento_id": …}`, `"miei_atti"`, `"tutti"`.
- La ricerca è letterale: dalla domanda si prendono i termini (frasi tra virgolette, codici e
  numeri, parole significative ridotte alla radice italiana, al più 6), si cerca ciascuno e si
  tengono i 5 documenti con più termini; estratti non sovrapposti fino a
  `RICERCA_DOCUMENTI_CARATTERI_ASSISTENTE` (8000, non oltre `ASSISTENTE_CARATTERI_PASSAGGI`).
- Gli estratti si aggiungono ai passaggi del RAG tra `<<< >>>` (`neutralizza_delimitatori`):
  `<<< Determina.pdf, parte 2 — pagina 2 · contratto 1 · fase 09_Atto >>>`. «Parte» = pagina, così
  le citazioni verificate di A1 (che riconoscono «parte N») funzionano anche sull'archivio. In
  fondo ai passaggi la riga della copertura con l'avviso; nei prompt `assistente_documenti` e
  `assistente_sistema` (entrambi con la regola contro le istruzioni ostili) la regola «zero
  risultati non provano che una clausola manchi».
- Riservatezza: nessuna scorciatoia; il testo passa da `ClientInstradato` (livello, interno/esterno,
  controllo delle uscite, pseudonimi) e in più, se ci sono estratti, il contenuto è dichiarato
  almeno INTERNO (RISERVATO se il rilevatore lo dice).
- Risposta: `fonti` con `origine: "archivio"`, `pagina`; `copertura`; `ricerca` (termini, ambito);
  `documenti_archivio` = {id: {nome, origine, contratto_id, fase, percorso, sezioni: [{parte,
  pagina, inizio, fine, termine, testo, etichetta}]}} (gli estratti dati al modello).
- **Citazioni (A1)**, unione con aura/mikeoss fatta: `EstrattiArchivio.testi` contiene il testo delle
  pagine da cui vengono gli estratti; in `messaggio()` A7 controlla i passaggi del RAG e gli
  estratti (`ra.passaggi_per_controlli`), poi A1 verifica le citazioni con
  `altre_fonti=ra.altre_fonti(archivio)`; nessun ritorno anticipato quando c'è `archivio`;
  chiusura con `ra.completa`.
- **Registro IA (S2)**: con l'archivio, la chiamata al modello ha il compito `assistente_ricerca`
  (`contesto_ia`) e la segnalazione `documenti_trovati` (solo il conteggio).

## Frontend

- `frontend/src/lib/ui/comune/ricerca_documenti.dart` (nuovo): API, `IndicatoreCopertura`,
  `CercaNeiDocumenti` (casella, risultati con documento, fase, pagina ed estratto evidenziato,
  «Altri documenti», anteprima con pagine scorribili), `SelettoreCercaAncheIn`.
- Scheda del contratto: nuova scheda «Documenti» (una riga in `scheda_contratto.dart`).
- Assistente: «Cerca anche in:» (nessuno / un contratto… / i miei atti) sopra la casella del
  messaggio, `ambito_ricerca` nella richiesta, copertura sotto la risposta, fonti «pag. N».

## Scelta FULLTEXT / LIKE (provata su MySQL 8.4 e MariaDB 11.4 in container)

- **MariaDB non ha il parser ngram**; il parser predefinito (parole intere) non serve per un testo
  letterale con punteggiatura. Su MariaDB: indici normali e `LIKE '%…%'`.
- **MySQL con ngram**: la migrazione crea `FULLTEXT … WITH PARSER ngram` solo se il plugin è
  attivo e il server non è MariaDB (istruzioni dinamiche: MariaDB non le analizza), **con le parole
  vuote disattivate** (il parser ngram scarta ogni bigramma che *contiene* una parola vuota come
  «a» o «i»: con l'elenco predefinito perderebbe gran parte dell'italiano). Si usa solo come
  prefiltro (`MATCH … AGAINST ('"tratto"' IN BOOLEAN MODE)` sul tratto alfanumerico più lungo), e
  il `LIKE` conferma sempre: nessun risultato perso, nessun falso positivo.
  `RICERCA_DOCUMENTI_FULLTEXT=no` lo spegne; `ALTER TABLE testi_documenti DROP INDEX
  ft_testi_documenti_testo` lo toglie.
- Collazione della tabella = quella di `enti.id` letta da information_schema (chiave esterna
  sempre compatibile): `utf8mb4_0900_ai_ci` su MySQL 8.4, `utf8mb4_uca1400_ai_ci` su MariaDB 11.
  `LIKE` ignora maiuscole e accenti, `LOCATE` no: quando non trova la posizione la si calcola in
  Python (normalizzazione senza accenti) – «perche» trova «PERCHÉ» con l'estratto.
- Permessi in **UNION ALL** (file dei contratti, atti) invece di un OR: con l'OR MySQL scorreva
  tutto l'ente (0,64 s → 0,14 s nella prova).

### Prestazioni misurate (5.000 documenti × 40 KB = 200 MB di testo, container locali)

| Caso | MySQL 8.4 | MariaDB 11.4 |
|---|---|---|
| inserimento (con FULLTEXT ngram su MySQL) | 40,8 s | 5,2 s |
| Admin, tutto l'ente, LIKE | 1,5-2,3 s | 1,2-2,4 s |
| Admin, FULLTEXT, termine raro / assente | 0,5-0,6 s | – |
| Admin, FULLTEXT, termine comune | 3,5 s | – |
| RUP con 10 contratti | 0,14 s | 0,11 s |

Stima per **decine di migliaia di file** (es. 30.000 × 40 KB ≈ 1,2 GB): ricerca di un RUP o in un
contratto sotto il secondo; ricerca dell'Admin su tutto l'ente 8-15 s con il solo LIKE (oltre 30 s
interrotta su MySQL con un messaggio), circa 1-3 s con FULLTEXT per i termini rari. Il FULLTEXT
rallenta le scritture di circa 8 volte e occupa spazio (indice di bigrammi più grande del testo):
accettabile per un caricamento iniziale notturno, da valutare su datitec. Indicizzazione iniziale:
200 estrazioni per giro ogni 10 minuti ≈ 29.000 al giorno, limitata dal converter (secondi per PDF).
Il giro elenca la condivisione ogni 10 minuti (stat di ogni file): su SMB con 50.000 file circa
1-2 minuti, da misurare; si può allungare l'intervallo.

## Variabili d'ambiente (lette nel modulo, non in `common/config.py`)

`RICERCA_DOCUMENTI_ATTIVA` (1), `_INTERVALLO_MINUTI` (10), `_MAX_FILE` (200), `_MAX_MB` (25),
`_MAX_CARATTERI` (4.000.000), `_OCR_RAG` (0), `_TIMEOUT_OCR` (900 s), `_FULLTEXT` (auto / no),
`_TIMEOUT` (30 s), `_CARATTERI_ASSISTENTE` (8000).

## File

- `deploy/k8s/sql/0101_testi_documenti.sql`; `common/models.py` (blocco A2)
- `common/testi_documenti.py`, `common/ricerca_documenti.py`; `common/documenti.py`
  (`pagine_separate`); `converter/src/main.py` (`pagine=separate`)
- `worker/src/ricerca_documenti.py`; `worker/src/worker.py` (4 righe)
- `api/src/routers/ricerca_documenti.py`, `api/src/ricerca_assistente.py`; `api/src/main.py`
  (2 righe); `api/src/routers/assistente.py` (righe marcate A2)
- `common/prompt/assistente_documenti.md`, `assistente_sistema.md`, `README.md`
- frontend: `ui/comune/ricerca_documenti.dart`, `ui/contratti/scheda_contratto.dart`,
  `ui/assistente/assistente_page.dart`
- `.github/workflows/ci.yml` (due test)

## Test

- `common/tests/test_ricerca_documenti.py` (16): indicizzazione da cartella temporanea, esclusi,
  pagine, file cambiati/toccati/tolti, condivisione non montata, errori temporanei e limite,
  troncamento, OCR del RAG, atti, applicativi dentro l'AQ, permessi per gruppo, estratto e
  scostamento, caratteri speciali, ambiti e paginazione, copertura, estratti per l'assistente.
- `api/tests/test_ricerca_documenti_api.py` (7, uno saltato senza A1), `api/tests/test_assistente_api.py`
  (+1), `worker/tests/test_ricerca_documenti_worker.py` (3), `converter/tests/test_converter.py` (+1).
- Frontend: `test/ricerca_documenti_test.dart` (4); suite completa 175 verde, `flutter analyze` senza
  errori né avvisi.
- Migrazioni 0001-0101 eseguite su MySQL 8.4 e MariaDB 11.4; 0101 rieseguita; ricerca vera
  (LIKE, LOCATE, FULLTEXT, tempo massimo) su entrambi.

## Limiti

- Niente coda per modifica (MikeOSS accoda a ogni salvataggio): aggiornamento entro un giro
  (10 minuti). Un salvataggio di un atto dalla redazione non sveglia il worker.
- Un PDF con anche una sola pagina scansionata non dà testo (il converter rifiuta tutto il
  documento): `ocr_incompleto` finché non si attiva l'OCR del RAG. Le pagine vuote iniziali di un
  PDF possono spostare di uno la numerazione (il converter toglie i separatori ai bordi).
- La ricerca dell'assistente è letterale sui termini della domanda, non semantica.
- Atti liberi salvati fuori dalle cartelle dei contratti: indicizzati solo dal testo della bozza.
- Più enti senza `NOCOBASE_ENTE`: i file dei contratti si indicizzano per ogni ente (duplicati).

## Domande aperte

1. Database di produzione: MySQL 8.4 o MariaDB su datitec? Con MySQL, tenere il FULLTEXT ngram
   (scritture ~8× più lente) o toglierlo?
2. Attivare l'OCR del RAG per la ricerca (quante scansioni ci sono nella cartella CONTRATTI)?
3. Tecnici, Energia, Provveditore vedono le schede dei contratti ma, con le regole di «I miei
   atti», non ne cercano i file: va bene o devono cercare nei file di tutti i contratti?
4. Il worker deve vedere la cartella CONTRATTI (anche in sola lettura) allo stesso percorso di
   `AURA_ARCHIVIO_CONTRATTI`: volume da aggiungere nel compose/Kubernetes (coordinatore).
5. Intervallo del giro e limite per giro adeguati alla condivisione reale (misurare l'elenco).
6. Registro: basta ambito e numero di risultati, o serve anche il testo cercato (oggi mai)?
