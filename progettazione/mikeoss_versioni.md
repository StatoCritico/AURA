# R2 – Cronologia delle versioni con impronta SHA-256 (ramo `mikeoss/versioni`, 10-11/12/2026)

Proposta R2 della relazione «Funzioni di MikeOSS utili ad AURA – rev. 2». Idea presa da MikeOSS
(`docs/tamper-evident-exports.md`, `backend/src/lib/documentVersions.ts`): ogni volta che si
scrivono i byte di una versione se ne calcola l'impronta SHA-256; la cronologia conserva ogni
modifica; le versioni cancellate restano, segnate «cancellate»; le versioni senza impronta sono
dichiarate «non verificabili», mai «verificate». Nessuna parte sostanziale di codice di Mike è
stata copiata: solo le idee, riscritte in Python per AURA.

## Decisioni dell'utente dell'11/12/2026 (sostituiscono quelle del 10/12 dove diverse)

1. **È una versione solo se il documento cambia.** Il confronto è sull'**impronta del contenuto**
   (`impronta_contenuto`): SHA-256 del testo estratto (ODT, DOCX, PDF senza metadati) con forma
   Unicode NFC e tutti gli spazi e i fine riga ridotti a uno spazio; se il testo non si estrae,
   vale l'impronta dei byte. L'impronta SHA-256 dei **byte** resta, per verificare il file.
   Per i documenti prodotti da AURA il contenuto si calcola sulla **sorgente**, l'ODT composto
   prima della conversione: ODT, DOCX, PDF e PDF/A dello stesso testo sono una sola versione, che
   tiene l'elenco dei formati prodotti (`formati`).
2. **Scaricamenti**: nessuna versione se il contenuto è uguale all'ultima; restano nel registro
   attività (`DOCUMENTO`/`VERBALE`, ora con l'impronta `sha256` dei byte consegnati). Gli
   scaricamenti **con omissis** non sono mai versioni (sono un derivato da pubblicare). Se una
   versione nata da uno scaricamento viene poi salvata nella cartella con lo stesso contenuto,
   la versione prende quel file (percorso, impronta dei byte, dimensione, copia).
3. **Controllo atti**: l'atto caricato **non** è una versione (gancio tolto; le righe `atto` della
   prima forma vengono segnate «cancellate» dalla migrazione). Il **verbale**: versione 1 alla
   prima produzione, poi solo se il contenuto cambia (es. il controllore rivede un esito); il
   contenuto si confronta sul verbale composto con una data fissa, perché la riga «Verbale
   generato il …» cambierebbe ogni giorno.
4. **Bozze**: il primo «Salva nella cartella» è la versione 1, poi solo se il contenuto cambia
   (un secondo salvataggio uguale scrive il file « (2)» ma non crea una versione). Il ripristino
   resta, ma se il contenuto ripristinato è uguale all'ultima versione non ne crea una nuova
   (l'API risponde 200 con `nuova: false` invece di 201).
5. **Conservazione delle copie: 10 anni.** `AURA_VERSIONI_ANNI` (predefinito 10; 0 = per sempre).
   Il worker, una volta al giorno (`Worker.pulisci_versioni` → `common/versioni.pulisci_copie`),
   elimina solo la **copia** conservata da AURA delle versioni create da più di 10 anni, e solo se
   nessuna versione più recente usa la stessa copia (le copie sono condivise tra versioni con
   gli stessi byte, anche di atti diversi dello stesso ente). La riga resta con impronta, autore
   e data, segnata `copia_eliminata_il` («copia eliminata per scadenza»): non si scarica né si
   ripristina più; si verifica ancora il file nella cartella, se c'è. **I file nella cartella
   CONTRATTI non si toccano mai.**

## Cosa fa

- Ogni documento di un atto scritto o consegnato da AURA diventa una **versione** numerata
  (1, 2, 3… per documento) con impronta SHA-256, dimensione, formato, origine, autore, nota.
- AURA conserva una **copia** dei byte nella propria cartella dati: una versione si scarica, si
  confronta e si ripristina anche se il file nella cartella condivisa CONTRATTI viene cambiato o
  cancellato fuori da AURA.
- **Verifica**: ricalcola l'impronta del file nella cartella CONTRATTI e della copia → «identico»,
  «modificato fuori da AURA», «file mancante», «non verificabile».
- **Confronto** testuale tra due versioni (diff a righe, con le parti uguali lontane dalle
  modifiche riassunte).
- **Ripristino** = nuova versione con origine `sistema` e nota «ripristino della versione N».
- Nell'app: pulsante **Versioni** nella scheda dell'atto (I miei atti, barra delle azioni a
  destra) e **Versioni del verbale** in Controllo atti (barra in alto, quando c'è la verifica).

## Punti di aggancio (dove AURA scrive un documento di un atto)

Ricognizione del codice (v1 = a6672fb). Tutti passano dal gancio unico
`routers/versioni.registra_documento(...)` → `common/versioni.registra_versione_sicura(...)`.

| Punto | File | Oggetto | Origine | Percorso |
|---|---|---|---|---|
| «Salva nella cartella» (ODT, DOCX, PDF/A) – `POST /bozze/<id>/archivia` | `api/src/routers/bozze.py` | `bozza` | `utente` | file nella cartella del contratto/fase o dell'atto libero |
| Scaricamento del documento (ODT, DOCX, PDF, PDF/A, anche con omissis) – `GET /bozze/<id>/documento` | `api/src/routers/bozze.py` | `bozza` | `utente` | nessuno (solo copia); nota «scaricamento PDFA con omissis»… |
| Verbale del controllo (ODT, DOCX, PDF, PDF/A) – `GET /verifiche/<id>/verbale` | `api/src/routers/verifiche.py` | `verbale` (id della verifica) | `utente` | nessuno (solo copia) |
| Eliminazione della bozza / del controllo | `bozze.py`, `controllo.py` | – | – | le versioni (della bozza, dei verbali) restano, `cancellata_il` impostata (gancio `documento_cancellato`) |

L'atto caricato in Controllo atti non è più agganciato (decisione 3 dell'11/12).

Ricognizione senza aggancio (non sono documenti di un atto o non scrivono file): il salvataggio
automatico della bozza (`PUT /bozze/<id>`, solo dati JSON: il testo è composto dal modello a ogni
richiesta), «Espandi con l'IA» (restituisce testo che l'utente inserisce; diventa documento solo
al salvataggio o allo scaricamento), i documenti della Trasparenza, le norme caricate a mano,
le visure, gli strumenti PDF→documento, la cronologia del contratto (solo lettura della cartella),
gli strumenti MCP (solo lettura delle bozze). **Oggi nessun percorso fa scrivere all'IA un file
di un atto**: l'origine `ia` è prevista e accettata da `registra_versione` per quando
l'assistente scriverà documenti (es. riscrittura di un atto), senza modifiche allo schema.

Modifiche ai file esistenti (poche righe, commentate «R2»): `api/src/main.py` (import e
registrazione del router), `routers/bozze.py` (+6), `routers/controllo.py` (+8),
`routers/verifiche.py` (+3), `common/models.py` (blocco in fondo), `ui/bozze/bozza_editor_page.dart`
(pulsante), `ui/controllo/atto_page.dart` (menu).

## Dati

Colonne aggiunte l'11/12: `impronta_contenuto` CHAR(64), `formati` JSON, `copia_eliminata_il`
DATETIME (nel `CREATE TABLE` e, per chi aveva già la prima forma, con `ALTER TABLE` condizionati
dal catalogo in una procedura: MySQL 8 non ha `ADD COLUMN IF NOT EXISTS`). Le versioni pregresse
delle bozze (`ultimo_file`) nascono senza impronta dei byte e del contenuto: il primo salvataggio
dopo l'aggiornamento è la versione 2.

Migrazione `deploy/k8s/sql/0100_versioni_documento.sql` (MySQL 8 e MariaDB, rieseguibile):
tabella `versioni_documento` creata con `CREATE TABLE IF NOT EXISTS` in un'istruzione preparata
che legge **set di caratteri e collazione di `enti`** da `information_schema` (le chiavi esterne
CHAR(36) verso `enti` e `users` devono avere la stessa collazione). Colonne: `id`, `ente_id`,
`oggetto`, `oggetto_id`, `numero` (unico per ente+oggetto+id, mai riusato), `nome_file`,
`percorso` (file nella cartella CONTRATTI), `percorso_copia`, `sha256` CHAR(64) (NULL = non
verificabile, indice per cercare un file dall'impronta), `dimensione`, `formato`, `origine`
(`utente` | `ia` | `importazione` | `sistema`), `autore_id` (users.id, SET NULL), `nota`,
`created_at`, `cancellata_il`.

La migrazione registra anche, per le bozze che hanno già `ultimo_file`, una **versione 1 senza
impronta** («salvato prima della cronologia delle versioni: impronta non disponibile»): AURA non
può attestare che il file sia ancora quello scritto, quindi è «non verificabile» (come i
documenti di Mike scritti prima dell'introduzione delle impronte).

Modello `VersioneDocumento` in fondo a `common/models.py` (blocco «R2»).

### Cartella delle copie

`AURA_VERSIONI_DIR` se impostata, altrimenti **`<ARCHIVIO_DIR>/versioni`**: la cartella dati
dell'app già usata per gli atti caricati (`atti/`), le anteprime, i contorni della mappa
(`mappa_contorni/`) e le visure (`catasto/`), predefinita `/var/lib/atti-pa/archivio` (volume
dell'API). Le copie sono **indirizzate dal contenuto**: `<ente>/<sha[:2]>/<sha256>`; byte uguali =
una sola copia; una copia alterata si riconosce (l'impronta non corrisponde più) e non si scarica
né si ripristina. Scrittura atomica (temporaneo + rinomina). Se la copia non riesce (disco
pieno, permessi) la versione si registra lo stesso, verificabile sul file della cartella ma non
ripristinabile (`ripristinabile: false`), e il log lo segnala.

## Regole

- **Registrazione** (`common/versioni.registra_versione`): si confronta l'impronta del contenuto
  con quella dell'ultima versione non cancellata (per le versioni registrate prima della colonna
  la si ricava dalla copia e la si salva); uguale → nessuna versione, si aggiunge il formato;
  diversa → impronta dei byte scritti, copia, numero = massimo + 1 per (ente, oggetto, id).
  Il contenuto uguale a una versione più vecchia ma diverso dall'ultima è una versione nuova
  (A → B → A sono tre versioni).
- **Gancio sicuro** (`registra_versione_sicura`): la registrazione avviene in un punto di
  salvataggio (SAVEPOINT); se fallisce (es. migrazione 0100 non eseguita) si annota nel log e il
  salvataggio/scaricamento dell'atto prosegue. Provato anche su SQLite.
- **Verifica**: esito = stato del file nella cartella CONTRATTI se la versione ne ha uno (un
  percorso uscito dalle radici dell'archivio conta come «file mancante»), altrimenti stato della
  copia; si restituiscono entrambi gli stati e le impronte calcolate.
- **Ripristino** (solo per le bozze di I miei atti): byte presi dalla copia, controllata.
  - versione con file nella cartella (dentro l'archivio): il file si riscrive al suo posto;
    se nel frattempo era stato cambiato fuori da AURA, il contenuto trovato si registra prima
    come versione `importazione` («contenuto trovato nella cartella prima del ripristino della
    versione N»), così non si perde nulla;
  - versione senza file (uno scaricamento): file nuovo nella cartella dell'atto con
    `salva_documento` (mai sovrascrivere, « (2)», « (3)»…);
  - poi versione nuova `sistema`, «ripristino della versione N»; `bozze.ultimo_file` aggiornato.
  - Non si ripristinano versioni cancellate, senza impronta o con la copia alterata/mancante.
- **Cancellate**: `DELETE` su una versione la segna «cancellata» (resta nell'elenco con data;
  non si scarica né si ripristina; il file nella cartella non si tocca). Eliminare la bozza o il
  controllo segna cancellate tutte le versioni dell'atto (e dei verbali delle sue verifiche).
- **Confronto**: testo estratto con gli strumenti di AURA – ODT con `common/odt.estrai_testo`,
  DOCX leggendo `word/document.xml`, PDF con pypdf (già dipendenza dell'API); altri formati
  (DOC) con il converter (`documenti.markdown`). Diff a righe con `difflib`, 2 righe di contesto,
  al massimo 4000 righe mostrate (`troncato`).

## API (`api/src/routers/versioni.py`)

| Metodo e percorso | Permesso | Note |
|---|---|---|
| `GET /api/v1/versioni/<oggetto>/<id>` | vedere l'oggetto | `{oggetto, oggetto_id, versioni: [...]}` dalla più recente, cancellate comprese |
| `GET …/<n>/file` | vedere + «Usa» sulla scheda | copia integra; 409 se cancellata, senza copia o alterata; registro `VERSIONE_SCARICATA` |
| `GET …/<n>/verifica` | vedere | `{numero, sha256, esito, file, copia, sha256_file, sha256_copia, messaggio}`; registro `VERSIONE_VERIFICATA` se l'esito non è «identico» |
| `GET …/<n>/confronto?con=m` | vedere | predefinita: la precedente non cancellata con copia; 409 se non c'è o il formato non si legge |
| `POST …/<n>/ripristina` | modificare + «Usa» | 201 con la nuova versione (`nuova: true`) o 200 con l'ultima se il contenuto è lo stesso (`nuova: false`); registro `VERSIONE_RIPRISTINATA`; 409 per il verbale |
| `DELETE …/<n>` | eliminare l'atto + «Usa» | segna «cancellata»; registro `VERSIONE_CANCELLATA` |

Ogni versione: `id, numero, oggetto, oggetto_id, nome_file, percorso, formato, formati, sha256,
verificabile, ripristinabile, dimensione, origine, autore_id, autore, nota, created_at,
cancellata, cancellata_il, copia_eliminata, copia_eliminata_il`.

Permessi = quelli dell'oggetto, con le regole già esistenti:
- `bozza`: ruolo Redattore (o Admin) e ambito di «I miei atti» (`ambito_bozze.accessibile`, cioè
  `common/atti_aura.ambito_atti`: Admin/Amministrativi tutte, RUP quelle dei suoi contratti più
  le proprie libere, gli altri le proprie); scaricare/ripristinare chiedono «Usa» su
  `atti.miei_atti` come il documento; cancellare una versione segue `puo_eliminare`;
- `verbale`: ruolo Controllore (o Admin), stesso ente; «Usa» su `atti.controllo` per
  scaricare e cancellare. (`atto` non è più un oggetto: 404.)
Un oggetto che l'utente non vede risponde 404 (non si rivela l'esistenza), come le bozze.

## Interfaccia (Flutter)

- `frontend/src/lib/ui/atti/versioni_api.dart` – `VersioniApi` (elenco, scarica, verifica,
  confronta, ripristina, cancella).
- `frontend/src/lib/ui/atti/versioni_dialog.dart` – `mostraVersioni(context, oggetto:, oggettoId:,
  ripristino:)`: tabella con N., data (e nota), autore e origine, impronta abbreviata (12 cifre;
  intera nel suggerimento, selezionabile), dimensione, azioni Scarica / Verifica / Confronta con
  la precedente / Ripristina (con conferma che spiega cosa succede); esito della verifica sotto
  l'impronta (verde «identico», rosso negli altri casi); confronto in una finestra con righe
  tolte in rosso e aggiunte in verde. Ripristina sotto `AzioneModifica` (sola consultazione).
- Pulsante «Versioni» in `bozza_editor_page.dart` (barra delle azioni) e menu «Versioni» in
  `controllo/atto_page.dart` (atto caricato; verbale se c'è la verifica; senza ripristino).

## Test

- 11/12: `common/tests/test_versioni.py` 15 test (in più: due PDF identici con metadati diversi =
  una versione; ODT e PDF dello stesso testo = una versione con i due formati, poi salvata nella
  cartella prende il file; testo cambiato = versione nuova; impronta del contenuto delle versioni
  pregresse dalla copia; pulizia delle copie scadute con la copia condivisa e 0 = per sempre;
  `AURA_VERSIONI_ANNI`). `api/tests/test_versioni_api.py` 3 test (in più: scaricamenti uguali
  solo nel registro con `sha256`; atto caricato in controllo = nessuna versione; verbale invariato
  anche il giorno dopo = nessuna versione, esito rivisto = versione 2). Esistenti rieseguiti:
  api (atti_aura, caricamento_atti, verbale, editor, mostra, multi_ente, home, atti_rup, mcp),
  worker (tutti), common (341) e `flutter test` (172): tutti OK; `flutter analyze` senza
  avvisi nuovi.
- `common/tests/test_versioni.py` (9 test del 10/12, SQLite in memoria): impronta e copia indirizzata dal
  contenuto, numeri per oggetto, niente doppioni, copia non riuscita, cartella predefinita, verifica
  nei 4 casi (anche copia alterata e percorso fuori dall'archivio), ripristino (contenuto cambiato
  fuori da AURA conservato, file mancante), ripristino di uno scaricamento, rifiuti, confronto
  (ODT, DOCX, salti), cancellate e numeri non riusati, gancio sicuro senza tabella.
- `api/tests/test_versioni_api.py` (2 test): giro completo sulla bozza (salvataggi, scaricamenti,
  elenco, scaricamento della copia, verifica con registro attività, confronto, ripristino,
  ripristino di uno scaricamento, file mancante, cancellazione, permessi, eliminazione dell'atto)
  e atto caricato in Controllo atti.
- `frontend/src/test/versioni_test.dart`: finestra con elenco, verifica e confronto.
- Esistenti: tutti i test di `api/tests` verdi tranne `test_registro_ricerche_api` (fallisce
  anche su v1 a6672fb senza le modifiche: dipende dall'ora, «ieri» vicino alla mezzanotte UTC);
  `common/tests` 335 OK; `flutter test` 171 + 1 OK; `flutter build web` riuscito (Flutter 3.50.3).

## Limiti

- La migrazione non è stata provata su un MySQL/MariaDB reale (nel container non c'è): da
  provare su datitec (istruzione preparata e `INSERT … SELECT` delle versioni pregresse).
- Le copie occupano spazio nel volume dell'archivio per 10 anni; eliminare l'atto non le
  cancella prima (le versioni restano «cancellate»).
- L'impronta del contenuto guarda solo il testo: un cambiamento di sola impaginazione o di
  immagini (carta intestata, logo) non è una versione nuova.
- Il contenuto di un file cambiato fuori da AURA in un formato diverso dalla sorgente (es. PDF/A
  modificato) si confronta sul testo del PDF, non sull'ODT: nel ripristino può risultare una
  versione «importazione» anche se il testo è lo stesso a meno di intestazioni e piè di pagina.
- Le copie contengono anche i documenti con i dati personali (non gli «omissis» soltanto): stessa
  protezione dell'archivio degli atti caricati, ma conservazione più lunga.
- Numerazione: due salvataggi davvero contemporanei dello stesso atto possono scontrarsi sul
  vincolo unico; il secondo si perde con un avviso nel log (gancio sicuro), il file è comunque
  salvato.
- Un file nella cartella CONTRATTI rinominato o spostato fuori da AURA risulta «file mancante».
- Il ripristino vale solo per le bozze di I miei atti: per l'atto caricato l'originale è
  nell'archivio dell'app e l'analisi è legata a quei byte; il verbale si rigenera.
- Nessun manifesto esportabile firmato (Mike: `GET /projects/:id/export` con digest e firma
  Ed25519): possibile passo successivo.

## Domande aperte

1. (Decisa l'11/12: versioni solo se il contenuto cambia; scaricamenti uguali solo nel registro.)
2. Conservazione: decisa (10 anni, `AURA_VERSIONI_ANNI`). Resta: serve un'impostazione per ente
   invece che d'installazione? Serve una voce in Amministrazione → Stato dei servizi con lo
   spazio occupato dalle copie? Le copie degli atti eliminati vanno cancellate prima dei 10 anni?
3. Serve una **verifica di un file qualsiasi** dall'impronta («questo PDF è uscito da AURA?»):
   l'indice su `sha256` lo permette con un endpoint `POST /api/v1/versioni/impronta`.
4. Serve un controllo periodico (worker) che verifichi tutte le versioni e avvisi dei file
   modificati fuori da AURA?
5. Il nome della colonna dell'autore è `autore_id` (users.id): va bene o si preferisce `user_id`?
6. Manifesto esportabile del fascicolo dell'atto (impronte + digest + firma), come in Mike?
