# Aggiornamento dell'11/12/2026 – Contratti: CIG e CUP, proposte dei RUP e presa in carico – istruzioni passo per passo

**Cosa contiene:**
- **CIG e CUP separati dal contratto**: un contratto può avere più CIG (uno principale) e più CUP (uno principale);
  un CIG appartiene a un solo contratto; lo stesso CUP può servire più contratti dello stesso progetto. Il CIG si
  controlla mentre si scrive (codice di controllo SmartCIG, SIMOG e PCP) con le correzioni possibili.
- **Tre oggetti** del contratto: oggetto del RUP, oggetto esteso, oggetto compatto (quello della cartella).
- **Contratti → Proposte RUP**: il RUP compila un modulo di proposta, lo **salva** quando vuole e preme **Crea**:
  se mancano campi diventano rossi e un popup li elenca; se è tutto giusto il modulo va agli amministrativi, che
  ricevono un'e-mail.
- **Contratti → Presa in carico**: gli amministrativi prendono in carico il modulo, validano o modificano l'oggetto,
  lo respingono al RUP (con il motivo) oppure **creano il contratto** assegnandolo a sé o a un collega: codice,
  **cartella sul server** con `01_Istruttoria` e `03_Invito` e i **moduli RUP e DEC** (documenti ODT con la scritta
  «BOZZA – testo da validare»).
- **Cambio di regola** (tua decisione del 10/12): la migrazione 0098 **aggiunge colonne vuote** alla tabella
  `contratti` del database `aura` (nessuna colonna tolta o rinominata: trigger, storico e copie notturne non
  cambiano) e toglie la tabella `contratti_aura` (la data di nascita passa in `contratti.data_avvio_procedura`).

Dettagli in `CHANGELOG.md` (11/12/2026), `progettazione/aura_contratti.md` («CIG, CUP e proposte dei RUP») e
`DOMANDE_contratti.md` (ipotesi da confermare).

**Tempo:** circa 1 ora (parte A 5 minuti, parte B 25 minuti, parte C 30 minuti).

**Regole:** un comando per passo; esegui il passo successivo solo se l'esito è quello giusto; se qualcosa va male,
fermati e mandami il testo che vedi. Non mandarmi mai password, chiavi, codici fiscali o date di nascita.

**Attenzione:** è un **ramo dedicato** (`aura/contratti-proposte`), non ancora in `v1`. Dopo la migrazione 0098 la
versione `v1` **non funziona più** sulla scheda Contratti (cerca la tabella `contratti_aura`, che non c'è più):
per tornare indietro serve la copia del database del passo B.4 (parte D).

---

## Parte A – Sul PC: applicare l'aggiornamento e pubblicarlo su GitHub

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Scarica `AURA_contratti_proposte_1112.patch` dalla chat e lascialo nella cartella **Download**.
- **Esito giusto:** il file è in `Download`.

**A.2 Entra nella cartella del progetto**
```powershell
cd $env:USERPROFILE\Documents\claude\pj\AURA
```
- **Esito giusto:** nessun messaggio; il prompt finisce con `pj\AURA>`.
- **Se va male:** se dice che il percorso non esiste, mandami il messaggio.

**A.3 Controlla che la cartella sia pulita**
```powershell
git status
```
- **Esito giusto:** `On branch v1` e `nothing to commit, working tree clean`.
- **Se va male:** se compaiono file modificati o «You are in the middle of an am session», fermati e mandami l'uscita.

**A.4 Crea il ramo dedicato** (parte da `v1`)
```powershell
git switch -c aura/contratti-proposte
```
- **Esito giusto:** `Switched to a new branch 'aura/contratti-proposte'`.
- **Se va male:** se dice che il ramo esiste già, dai `git switch aura/contratti-proposte` e mandami l'uscita di `git --no-pager log --oneline -3`.

**A.5 Applica l'aggiornamento**
```powershell
git am --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_contratti_proposte_1112.patch"
```
- **Esito giusto:** alcune righe `Applying: …` (migrazioni, modelli, API, documenti), senza errori.
- **Se va male:** esegui `git am --abort` e mandami il messaggio che avevi visto.

**A.6 Pubblica il ramo su GitHub**
```powershell
git push -u origin aura/contratti-proposte
```
- **Esito giusto:** l'ultima riga contiene `aura/contratti-proposte -> aura/contratti-proposte`.
- **Se va male:** mandami il messaggio (non riprovare con opzioni come `--force`).

**A.7 Torna su v1 sul PC** (il ramo resta su GitHub)
```powershell
git switch v1
```
- **Esito giusto:** `Switched to branch 'v1'`.

---

## Parte B – Su datitec: copia del database, migrazioni, immagini, riavvio

Tutti i passi in **SSH su datitec**, nella stessa finestra.

**B.1 Collegati a datitec** (da PowerShell sul PC, con il tuo utente come al solito)
```powershell
ssh <tuo utente>@<indirizzo di datitec>
```
- **Esito giusto:** il prompt di datitec.

**B.2 Entra nella cartella di AURA**
```bash
cd /srv/aura
```
- **Esito giusto:** nessun messaggio. Tutti i comandi seguenti vanno dati da qui.

**B.3 Controlla che AURA usi il database unico**
```bash
sudo grep -c '^NOCOBASE_DATABASE_URL=.' .env
```
- **Esito giusto:** `0` (database unico, fusione fatta).
- **Se va male:** se dà `1`, **fermati** e dimmelo: con il database `nocobase` separato le colonne nuove andrebbero
  aggiunte lì, e questo aggiornamento non lo prevede.

**B.4 Copia di sicurezza del database `aura`** (prima di qualunque modifica)
```bash
sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers aura' | gzip > ~/aura_prima_0098_$(date +%F).sql.gz
```
- **Esito giusto:** nessun messaggio, oppure solo l'avviso «Using a password on the command line interface can be
  insecure» (da ignorare).
- **Se va male:** se compare un altro errore, fermati e mandamelo.

**B.5 Controlla la copia**
```bash
ls -lh ~/aura_prima_0098_*.sql.gz
```
- **Esito giusto:** un file di qualche MB (non di pochi byte).
- **Se va male:** se il file è di meno di 100 KB, fermati e mandami la riga.

**B.6 Stampa il trigger che assegna il codice dei contratti** (sola lettura: serve a me per gli accordi quadro di
categoria S)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura -e "SHOW CREATE TRIGGER trg_contratti_codice_ins\G"' > ~/trigger_codice_ins.txt
```
- **Esito giusto:** nessun messaggio (a parte l'avviso sulla password).
- **Se va male:** se dice che il trigger non esiste, annotalo e vai avanti.

**B.7 Guarda il file del trigger**
```bash
cat ~/trigger_codice_ins.txt
```
- **Esito giusto:** il testo `SQL Original Statement: CREATE … TRIGGER trg_contratti_codice_ins …`. **Mandamelo**
  (non contiene password né dati personali): lo correggo perché accetti gli accordi quadro anche di categoria S.
  Fino ad allora AURA controlla da sé che accordi quadro e applicativi siano L o S, ma il database potrebbe
  rifiutare un accordo quadro di categoria S.

**B.8 Scarica il ramo nuovo**
```bash
sudo git fetch origin
```
- **Esito giusto:** una riga con `[new branch] aura/contratti-proposte -> origin/aura/contratti-proposte`.
- **Se va male:** mandami l'uscita.

**B.9 Passa al ramo nuovo**
```bash
sudo git switch aura/contratti-proposte
```
- **Esito giusto:** `Switched to a new branch 'aura/contratti-proposte'` e `… set up to track 'origin/aura/contratti-proposte'`.
- **Se va male:** se parla di modifiche locali, fermati e mandami l'uscita.

**B.10 Migrazione 0098: CIG, CUP e colonne nuove dei contratti**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0098_contratti_cig_cup.sql && echo "ok 0098"
```
- **Esito giusto:** in fondo `colonne_nuove_contratti 22`, una riga con il numero di `righe_cig`, `righe_cup`,
  `righe_contratti_cup` e `contratti_aura_presente 0`, poi `ok 0098`. Prima possono comparire due elenchi:
  `cig_su_piu_contratti` (lo stesso CIG scritto in più contratti: un errore nei dati, da correggere) e
  `cup_non_valido` (CUP scritti male, rimasti solo come testo). **Mandami questi due elenchi** se ci sono.
- **Se va male:** fermati (non andare oltre) e mandami la riga dell'errore. Il file si può rieseguire.

**B.11 Migrazione 0099: proposte dei RUP, sigle e permessi**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0099_proposte_contratto.sql && echo "ok 0099"
```
- **Esito giusto:** una tabella con i gruppi e i permessi delle due schede nuove (Admin `usa` su entrambe,
  Amministrativi `usa` su `contratti.presa_in_carico` e `mostra` su `contratti.proposte`, RUP `usa` su
  `contratti.proposte` e `inattivo` sull'altra, gli altri `inattivo`), poi `ok 0099`.
- **Se va male:** fermati e mandami la riga dell'errore.

**B.12 Ricostruisci le immagini di frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** l'ultima parte dell'uscita dice `Built` (o `naming to …`) per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.13 Riavvia i servizi con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** righe `Recreated` / `Started` per frontend, api e worker.

**B.14 Controlla che siano accesi** (aspetta un minuto prima di darlo)
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` e `aura-worker` con `(healthy)`.
- **Se va male:** dai `sudo docker compose logs --tail 80 api worker` e mandami l'uscita.

**B.15 Assegna la sigla a un amministrativo** (una volta per persona; serve per creare i contratti)
La sigla è quella di 2-4 lettere maiuscole che compare nel codice della cartella (es. `25L07_XX_…`). Al posto di
`NOMEUTENTE` metti il nome utente AURA della persona (quello con cui accede), al posto di `XX` la sua sigla.
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura -e "UPDATE users SET sigla_contratti = '\''XX'\'' WHERE username = '\''NOMEUTENTE'\''; SELECT username, sigla_contratti FROM users WHERE sigla_contratti IS NOT NULL;"'
```
- **Esito giusto:** l'elenco degli utenti con la sigla, compreso quello appena scritto.
- **Se va male:** `Duplicate entry` = la sigla è già di un'altra persona: scegline un'altra. Ripeti il passo per
  ogni amministrativo (almeno per te, per la prova C.8).

---

## Parte C – Nel browser: prove

Apri AURA e premi **Ctrl+F5**. Per le prove servono: un utente del gruppo **RUP** e uno del gruppo
**Amministrativi** (con la sigla del passo B.15). Se non li hai, accedi come **amministratore** (vede e usa tutto)
e, in **Amministrazione → Gruppi**, controlla i permessi delle due schede nuove.

**C.1 Le schede nuove**
- Apri **Contratti**.
- **Esito giusto:** nella riga delle schede, dopo **Contratti**, ci sono **Proposte RUP** e **Presa in carico**
  (come amministratore le vedi entrambe; un RUP vede solo Proposte RUP; un amministrativo le vede entrambe,
  Proposte RUP in verde, sola consultazione).
- **Se va male:** premi Ctrl+F5; se mancano ancora, mandami un'immagine della riga delle schede.

**C.2 Nuovo modulo** (come RUP o amministratore)
- In **Proposte RUP** premi **«Nuovo modulo»**.
- **Esito giusto:** si apre il modulo vuoto, con le sezioni Oggetto, Esigenza, Classificazione, Importi,
  Finanziamento (con i CUP), Luogo, DEC, Tempi, Note e i pulsanti **Salva** e **Crea**.

**C.3 Salva un modulo incompleto**
- Scrivi solo una parte dell'oggetto (es. «Prova») e premi **Salva**.
- **Esito giusto:** «salvato»; il modulo resta nell'elenco con stato **bozza**.

**C.4 Crea con campi mancanti**
- Premi **Crea**.
- **Esito giusto:** i campi obbligatori mancanti hanno il **bordo rosso** con il messaggio sotto (es. «Descrivi
  l'oggetto (almeno 20 caratteri)») e si apre un **popup** con l'elenco dei campi da sistemare. Lo stato resta bozza.

**C.5 Completa e crea**
- Compila: categoria (es. L), oggetto del RUP (almeno 20 caratteri), oggetto esteso, esigenza, importo stimato,
  procedura, finanziamento «Bilancio aziendale», ambito, DEC. Lascia vuoto l'oggetto compatto. Premi **Crea**.
- **Esito giusto:** stato **inviata**, modulo in sola lettura; l'oggetto compatto è stato proposto da AURA
  (parole dell'oggetto esteso attaccate, al massimo 25 caratteri). Gli amministrativi ricevono l'e-mail
  «AURA – nuova proposta di contratto da …» (se la posta in uscita è configurata).
- **Prova facoltativa:** con il finanziamento «PNRR» senza CUP, Crea segna in rosso il campo CUP.

**C.6 Presa in carico** (come amministrativo o amministratore)
- Apri **Presa in carico**.
- **Esito giusto:** la proposta del passo C.5 è nell'elenco (stato inviata). Aprila: dati in sola lettura,
  oggetto esteso e compatto modificabili, il menu **«Assegna a»** (tu per primo, con la sigla accanto ai nomi) e i
  pulsanti **Prendi in carico**, **Respingi**, **Crea contratto**.

**C.7 Respingi e correggi**
- Premi **Prendi in carico**, poi **Respingi** e scrivi un motivo (es. «Prova: manca la durata»).
- **Esito giusto:** stato **respinta**; il RUP riceve l'e-mail con il motivo; in Proposte RUP il modulo del RUP
  mostra il motivo in evidenza ed è di nuovo modificabile. Come RUP aggiungi la durata e premi di nuovo **Crea**:
  la proposta torna «inviata» agli amministrativi.

**C.8 Crea il contratto**
- In Presa in carico riapri la proposta, controlla oggetto esteso e compatto (correggili se serve), lascia
  **«Assegna a»** su di te e premi **Crea contratto**, poi conferma.
- **Esito giusto:** una finestra con il **codice** del contratto (es. `26L20`), la **cartella**
  (es. `CONTRATTI\26\L\26L20_XX_OggettoCompatto`, con la tua sigla), i **documenti** `01_ModuloRUP_26L20.odt` e
  `01_ModuloDEC_26L20.odt` ed eventuali avvisi (es. «non è nella tabella dei RUP» se il RUP non è ancora fra i RUP).
- **Se va male:** «non ha una sigla per i contratti» = rifai il passo B.15 per te; un messaggio che parla del
  **database** o del trigger su un accordo quadro di categoria S: mandamelo insieme al file del passo B.7.

**C.9 La cartella sul server**
- Apri la condivisione **CONTRATTI** dal PC (Esplora file) e vai alla cartella del passo C.8.
- **Esito giusto:** ci sono `01_Istruttoria` (con i due moduli ODT, che si aprono in Word o LibreOffice e
  cominciano con «BOZZA – testo da validare») e `03_Invito`.
- **Se va male:** se la cartella non c'è e la finestra del passo C.8 diceva «Cartella non creata», la cartella
  CONTRATTI non è montata nel contenitore: mandami l'avviso.

**C.10 Il contratto nuovo**
- In **Contratti → Contratti** cerca il codice del passo C.8 e apri la scheda.
- **Esito giusto:** i tre oggetti (del RUP, esteso, compatto), procedura, finanziamento, ambito, DEC, importo a base,
  il referente amministrativo (la tua e-mail), fase «istruttoria».

**C.11 CIG**
- Nella scheda del contratto, sezione **CIG**: aggiungi un CIG scritto con un carattere sbagliato.
- **Esito giusto:** AURA dice che il codice di controllo non torna e propone le correzioni possibili. Scrivi il CIG
  giusto: si aggiunge ed è il **principale**; il campo CIG del contratto è aggiornato. Aggiungi lo stesso CIG a un
  altro contratto: **errore** «è già del contratto …».

**C.12 CUP**
- Sezione **CUP**: aggiungi un CUP (nuovo o cercato), poi un secondo, e rendi principale il secondo.
- **Esito giusto:** due CUP nella tabella, il principale segnato; il campo CUP del contratto è quello principale.
  Lo stesso CUP si può aggiungere anche a un altro contratto dello stesso progetto.

**C.13 Funzioni di sempre**
- Apri un contratto vecchio: CIG e CUP di prima sono nella tabella dei CIG e dei CUP come principali; cambia e
  rimetti un campo; crea la bozza di un atto da un contratto (Crea atto).
- **Esito giusto:** funziona come prima; la «Nascita (avvio)» dei contratti che l'avevano in AURA è rimasta.

---

## Parte D – Solo se qualcosa è andato storto: tornare a prima

Solo se te lo dico io (o se AURA non riparte dopo B.14).

**D.1 Torna a v1**
```bash
sudo git switch v1
```
- **Esito giusto:** `Switched to branch 'v1'`.

**D.2 Rimetti il database com'era** (al posto di `AAAA-MM-GG` la data del file del passo B.5)
```bash
gunzip -c ~/aura_prima_0098_AAAA-MM-GG.sql.gz | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura'
```
- **Esito giusto:** nessun messaggio (a parte l'avviso sulla password), dopo qualche minuto.

**D.3 Ricostruisci e riavvia** (come B.12 e B.13)
```bash
sudo docker compose build frontend api worker && sudo docker compose up -d
```
- **Esito giusto:** `Started`/`Recreated` per i tre servizi.

---

## Cosa mandarmi alla fine

| Passo | Cosa |
|---|---|
| A.6 | l'ultima riga di `git push` |
| B.7 | il testo del trigger (`~/trigger_codice_ins.txt`) |
| B.10-B.11 | le righe `ok 0098` e `ok 0099`, gli elenchi `cig_su_piu_contratti` e `cup_non_valido` se ci sono (o l'errore) |
| B.14 | lo stato dei contenitori |
| C.4-C.8 | se i campi rossi, il popup, le e-mail e la finestra di Crea contratto sono come descritto |
| C.9 | se cartella e moduli ci sono; un parere sui testi dei moduli (sono una bozza da validare) |
| C.11-C.12 | se il controllo del CIG e i CUP multipli funzionano |
| — | le risposte alle domande di `DOMANDE_contratti.md`, sezione «10/12/2026 – proposte dei RUP» |
