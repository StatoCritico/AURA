# Aggiornamento dell'11/12/2026 – Contratti: CIG e CUP, proposte dei RUP e presa in carico – istruzioni passo per passo

**Cosa contiene:**
- **CIG e CUP separati dal contratto**: un contratto può avere più CIG (uno principale) e più CUP (uno principale);
  un CIG appartiene a un solo contratto; lo stesso CUP può servire più contratti dello stesso progetto. Il CIG si
  controlla mentre si scrive (codice di controllo SmartCIG, SIMOG e PCP) con le correzioni possibili.
- **Tre oggetti** del contratto: oggetto del RUP, oggetto esteso, oggetto compatto (quello della cartella).
- **Contratti → Proposte RUP**: solo chi è già **RUP** (la sua e-mail è nella tabella dei RUP) compila un modulo
  di proposta, per sé stesso; scrive l'oggetto con parole sue, **salva** quando vuole e preme **Crea**: se mancano
  campi diventano rossi e un popup li elenca; se è tutto giusto il modulo va agli amministrativi, che ricevono
  un'e-mail. Chi non è RUP vede il messaggio «Il tuo utente non è registrato come RUP…». Niente sedi nel modulo.
- **Contratti → Presa in carico** (si apre sulle proposte da prendere in carico): l'amministrativo seleziona una
  proposta, che si evidenzia e mostra tre pulsanti: **Prendi in carico** (a sé), **Assegna a collega** (il collega
  riceve un'e-mail) e **Crea contratto**. Modifica solo l'**oggetto esteso** (parte da quello del RUP) e lo
  **conferma**; l'oggetto compatto lo genera AURA (si vede l'anteprima). Può anche respingere la proposta al RUP.
  Crea contratto: codice, **cartella sul server** con `01_Istruttoria` e `03_Invito` e le **dichiarazioni di
  assenza di conflitto di interessi** del RUP e del DEC (o DL per i lavori), documenti ODT con la scritta «BOZZA –
  modello da sostituire con quello fornito dall'ufficio», senza codice fiscale né data di nascita.
- **Cambio di regola** (tua decisione del 10/12): la migrazione 0098 **aggiunge colonne vuote** alla tabella
  `contratti` del database `aura` (nessuna colonna tolta o rinominata: trigger, storico e copie notturne non
  cambiano) e toglie la tabella `contratti_aura` (la data di nascita passa in `contratti.data_avvio_procedura`).

Dettagli in `CHANGELOG.md` (11/12/2026), `progettazione/aura_contratti.md` («CIG, CUP e proposte dei RUP») e
`DOMANDE_contratti.md` (ipotesi da confermare, anche quelle nuove dell'11/12).

**Tempo:** circa 1 ora (parte A 5 minuti, parte B 25 minuti, parte C 40 minuti).

**Regole:** un comando per passo; esegui il passo successivo solo se l'esito è quello giusto; se qualcosa va male,
fermati e mandami il testo che vedi. Non mandarmi mai password, chiavi, codici fiscali o date di nascita.

**Attenzione:** è un **ramo dedicato** (`aura/contratti-proposte`), già pubblicato su GitHub, **non ancora in
`v1`**: **non unirlo a `v1`** (niente `git merge`) finché non lo decidi tu dopo le prove. Dopo la migrazione 0098 la
versione `v1` **non funziona più** sulla scheda Contratti (cerca la tabella `contratti_aura`, che non c'è più):
per tornare indietro serve la copia del database del passo B.4 (parte D).

---

## Parte A – Sul PC: scaricare il ramo da GitHub (senza unirlo a v1)

Tutti i passi in **PowerShell sul PC**. Il ramo `aura/contratti-proposte` è già su GitHub: non c'è nessuna patch da
applicare, lo si scarica e basta.

**A.1 Entra nella cartella del progetto**
```powershell
cd $env:USERPROFILE\Documents\claude\pj\AURA
```
- **Esito giusto:** nessun messaggio; il prompt finisce con `pj\AURA>`.
- **Se va male:** se dice che il percorso non esiste, mandami il messaggio.

**A.2 Controlla che la cartella sia pulita**
```powershell
git status
```
- **Esito giusto:** `nothing to commit, working tree clean` (il ramo indicato in prima riga di solito è `v1`).
- **Se va male:** se compaiono file modificati, fermati e mandami l'uscita.

**A.3 Scarica le novità da GitHub** (non cambia i tuoi file)
```powershell
git fetch origin
```
- **Esito giusto:** nessun errore; può comparire una riga con `aura/contratti-proposte -> origin/aura/contratti-proposte`
  (`[new branch]` la prima volta).
- **Se va male:** mandami il messaggio.

**A.4 Passa al ramo dedicato**
```powershell
git switch aura/contratti-proposte
```
- **Esito giusto:** `Switched to a new branch 'aura/contratti-proposte'` e `branch 'aura/contratti-proposte' set up
  to track 'origin/aura/contratti-proposte'`, oppure `Switched to branch 'aura/contratti-proposte'` se l'avevi già.
- **Se va male:** se parla di modifiche locali, fermati e mandami l'uscita.

**A.5 Solo se il ramo c'era già sul PC: portalo all'ultima versione**
```powershell
git pull --ff-only
```
- **Esito giusto:** `Fast-forward …` oppure `Already up to date.`
- **Se va male:** se dice `Not possible to fast-forward`, fermati e mandami l'uscita (non usare altre opzioni).

**A.6 Controlla l'ultima versione**
```powershell
git --no-pager log --oneline -3
```
- **Esito giusto:** la prima riga comincia con un codice di 7 caratteri seguito da «Istruzioni dell'11/12 aggiornate
  alle decisioni delle 00:39».

**A.7 Torna su v1 sul PC** (il ramo resta su GitHub; **non unirlo a v1**)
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
- **Esito giusto:** una riga con `aura/contratti-proposte -> origin/aura/contratti-proposte` (`[new branch]` la
  prima volta).
- **Se va male:** mandami l'uscita.

**B.9 Passa al ramo nuovo**
```bash
sudo git switch aura/contratti-proposte
```
- **Esito giusto:** `Switched to a new branch 'aura/contratti-proposte'` e `… set up to track 'origin/aura/contratti-proposte'`
  (oppure `Switched to branch …` se c'era già: in quel caso dai anche `sudo git pull --ff-only`, esito `Fast-forward`
  o `Already up to date.`).
- **Se va male:** se parla di modifiche locali, fermati e mandami l'uscita. **Non** unire il ramo a `v1`.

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
- **Esito giusto:** (il file si può rieseguire: se la tabella c'era già da una prova, aggiunge solo la colonna
  `oggetto_confermato_il`) una tabella con i gruppi e i permessi delle due schede nuove (Admin `usa` su entrambe,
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
  ogni amministrativo (almeno per te e per un collega, per le prove C.6 e C.8).

**B.16 Controlla che l'utente RUP della prova sia nella tabella dei RUP** (solo lettura)
Solo chi ha l'e-mail nella tabella `rup` (attivo) può scrivere proposte. Al posto di `EMAIL` metti l'e-mail AURA
dell'utente RUP con cui farai le prove.
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura -e "SELECT id, nome, attivo FROM rup WHERE LOWER(email) = LOWER('\''EMAIL'\'');"'
```
- **Esito giusto:** una riga con `attivo` uguale a `1` (o vuoto).
- **Se va male:** nessuna riga = quell'utente non è RUP: aggiungilo in **Contratti → RUP** (o scegli un altro utente
  RUP); `attivo` = `0` = RUP disattivato. Non mandarmi l'e-mail.

**B.17 (Facoltativo, più avanti) Modelli delle dichiarazioni dell'ufficio**
Per ora non serve: senza modelli AURA scrive un segnaposto «BOZZA». Quando l'ufficio fornisce i modelli ODT, te
ne darò le istruzioni (cartella indicata da `AURA_MODELLI_DICHIARAZIONI` nel file `.env`).

---

## Parte C – Nel browser: prove

Apri AURA e premi **Ctrl+F5**. Per le prove servono: un utente del gruppo **RUP** presente nella tabella dei RUP
(passo B.16), un utente del gruppo **Amministrativi** con la sigla e un collega amministrativo con la sigla (passo
B.15). L'amministratore vede tutto, ma scrive proposte solo se è anche nella tabella dei RUP.

**C.1 Le schede nuove**
- Apri **Contratti**.
- **Esito giusto:** nella riga delle schede, dopo **Contratti**, ci sono **Proposte RUP** e **Presa in carico**
  (come amministratore le vedi entrambe; un RUP vede solo Proposte RUP; un amministrativo le vede entrambe,
  Proposte RUP in sola consultazione).
- **Se va male:** premi Ctrl+F5; se mancano ancora, mandami un'immagine della riga delle schede.

**C.2 Un utente che non è RUP** (per esempio l'amministrativo)
- Apri **Proposte RUP**.
- **Esito giusto:** al posto del pulsante «Nuovo modulo» c'è il riquadro rosso «Il tuo utente non è registrato come
  RUP: chiedi all'ufficio amministrativo di aggiungerti».

**C.3 Nuovo modulo** (come utente RUP)
- In **Proposte RUP** premi **«Nuovo modulo»**.
- **Esito giusto:** si apre il modulo vuoto, con le sezioni Oggetto (solo «Descrizione del contratto (scritta dal
  RUP)»: niente oggetto esteso né compatto), Esigenza, Classificazione, Importi, Finanziamento (con i CUP), Luogo
  (solo l'ambito: **niente sedi**), DEC, Tempi, Note (niente note dell'ufficio) e i pulsanti **Salva** e **Crea**.

**C.4 Salva un modulo incompleto e Crea con campi mancanti**
- Scrivi solo «Prova» nella descrizione e premi **Salva**; poi premi **Crea**.
- **Esito giusto:** dopo Salva «Modulo salvato (per inviarlo mancano ancora … dati)», stato **bozza**. Dopo Crea i
  campi obbligatori mancanti hanno il **bordo rosso** con il messaggio sotto (es. «Descrivi l'oggetto (almeno 20
  caratteri)») e si apre il **popup** «Mancano alcuni dati». Lo stato resta bozza.

**C.5 Completa e crea**
- Compila: categoria (es. L), descrizione (almeno 20 caratteri), esigenza, importo stimato, procedura,
  finanziamento «Bilancio aziendale», ambito, DEC. Premi **Crea**.
- **Esito giusto:** finestra «Proposta inviata all'ufficio amministrativo», stato **inviata**, modulo in sola
  lettura. Gli amministrativi ricevono l'e-mail «AURA – nuova proposta di contratto da …» (se la posta in uscita è
  configurata).
- **Prova facoltativa:** con il finanziamento «PNRR» senza CUP, Crea segna in rosso il campo CUP.

**C.6 Presa in carico: i tre pulsanti** (come amministrativo)
- Apri **Presa in carico**.
- **Esito giusto:** il filtro è su **«Da prendere in carico»** e c'è la proposta del passo C.5. Cliccala: si
  **evidenzia** e in alto compaiono «Non ancora assegnata» e i pulsanti **Prendi in carico**, **Assegna a collega**,
  **Crea contratto** (più Conferma oggetto e Respingi). Tutti i dati sono in sola lettura tranne l'**oggetto
  esteso**, già scritto con la descrizione del RUP; sotto c'è l'**oggetto compatto** generato (non modificabile).
- Premi **Crea contratto** subito.
- **Esito giusto:** popup «Prima prendi in carico la proposta o assegnala a un collega»; nessun contratto creato.

**C.7 Assegna a collega**
- Premi **Assegna a collega**.
- **Esito giusto:** una finestra con i colleghi del gruppo Amministrativi (tu non ci sei) con la sigla accanto al
  nome; chi non ha la sigla è grigio e non si può scegliere. Scegli il collega: messaggio «Proposta assegnata a …»,
  in alto «Assegnata a <collega>», stato **presa in carico**; il collega riceve l'e-mail «AURA – ti è stata
  assegnata una proposta di contratto». La proposta non è più nel filtro «Da prendere in carico» ma in «Prese in
  carico».
- Poi premi **Prendi in carico**: in alto «Assegnata a <te>» (riassegnare si può fino alla creazione).

**C.8 Oggetto esteso, respingi e correggi**
- Cambia l'oggetto esteso (es. aggiungi «dell'Ospedale di …»): l'**anteprima dell'oggetto compatto** cambia mentre
  scrivi. Premi **Crea contratto**.
- **Esito giusto:** popup «Conferma o scrivi l'oggetto esteso…»; il campo è rosso.
- Premi **Respingi** e scrivi un motivo (es. «Prova: manca la durata»).
- **Esito giusto:** stato **respinta**; il RUP riceve l'e-mail con il motivo; in Proposte RUP il modulo del RUP
  mostra il motivo in evidenza ed è di nuovo modificabile. Come RUP aggiungi la durata e premi di nuovo **Crea**:
  la proposta torna fra quelle «Da prendere in carico».

**C.9 Crea il contratto**
- Come amministrativo riapri la proposta, premi **Prendi in carico**, controlla l'oggetto esteso e premi **Conferma
  oggetto** (messaggio «Oggetto esteso confermato: <OggettoCompatto>»). Premi **Crea contratto** e conferma.
- **Esito giusto:** una finestra con il **codice** del contratto (es. `26L20`), la **cartella**
  (es. `CONTRATTI\26\L\26L20_XX_OggettoCompatto`, con la sigla dell'assegnatario), i **documenti**
  `01_DichiarazioneConflittoRUP_26L20.odt` e `01_DichiarazioneConflittoDL_26L20.odt` (`…DEC…` se la categoria non è
  L) ed eventuali avvisi.
- **Se va male:** «non ha una sigla per i contratti» = rifai il passo B.15 per l'assegnatario; «non è più fra i RUP
  attivi» = rifai il passo B.16; un messaggio che parla del **database** o del trigger su un accordo quadro di
  categoria S: mandamelo insieme al file del passo B.7.

**C.10 La cartella sul server**
- Apri la condivisione **CONTRATTI** dal PC (Esplora file) e vai alla cartella del passo C.9.
- **Esito giusto:** ci sono `01_Istruttoria` (con le due dichiarazioni ODT, che si aprono in Word o LibreOffice,
  cominciano con «BOZZA – modello da sostituire con quello fornito dall'ufficio» e riportano codice, oggetto esteso,
  nome del dichiarante, luogo e data, firma, **senza codice fiscale né data di nascita**) e `03_Invito`.
- **Se va male:** se la cartella non c'è e la finestra del passo C.9 diceva «Cartella non creata», la cartella
  CONTRATTI non è montata nel contenitore: mandami l'avviso.

**C.11 Il contratto nuovo**
- In **Contratti → Contratti** cerca il codice del passo C.9 e apri la scheda.
- **Esito giusto:** i tre oggetti (del RUP, esteso, compatto), procedura, finanziamento, ambito, DEC, importo a base,
  RUP (l'e-mail del RUP che ha scritto la proposta), referente amministrativo (l'e-mail dell'assegnatario), fase
  «istruttoria».

**C.12 CIG**
- Nella scheda del contratto, sezione **CIG**: aggiungi un CIG scritto con un carattere sbagliato.
- **Esito giusto:** AURA dice che il codice di controllo non torna e propone le correzioni possibili. Scrivi il CIG
  giusto: si aggiunge ed è il **principale**; il campo CIG del contratto è aggiornato. Aggiungi lo stesso CIG a un
  altro contratto: **errore** «è già del contratto …».

**C.13 CUP**
- Sezione **CUP**: aggiungi un CUP (nuovo o cercato), poi un secondo, e rendi principale il secondo.
- **Esito giusto:** due CUP nella tabella, il principale segnato; il campo CUP del contratto è quello principale.
  Lo stesso CUP si può aggiungere anche a un altro contratto dello stesso progetto.

**C.14 Funzioni di sempre**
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
| A.6 | la prima riga di `git log` |
| B.7 | il testo del trigger (`~/trigger_codice_ins.txt`) |
| B.10-B.11 | le righe `ok 0098` e `ok 0099`, gli elenchi `cig_su_piu_contratti` e `cup_non_valido` se ci sono (o l'errore) |
| B.14 | lo stato dei contenitori |
| B.16 | solo se l'utente RUP non c'è (senza mandarmi l'e-mail) |
| C.2-C.9 | se il messaggio per chi non è RUP, i campi rossi, i popup, i tre pulsanti, l'anteprima del compatto, le e-mail e la finestra di Crea contratto sono come descritto |
| C.10 | se cartella e dichiarazioni ci sono; quando li hai, i modelli ODT dell'ufficio |
| C.12-C.13 | se il controllo del CIG e i CUP multipli funzionano |
| — | le risposte alle domande di `DOMANDE_contratti.md`, sezioni «10/12/2026 – proposte dei RUP» e «11/12/2026» (ipotesi 17-21) |
