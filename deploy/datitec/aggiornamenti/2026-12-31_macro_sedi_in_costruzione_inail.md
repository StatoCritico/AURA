# Aggiornamento del 31/12/2026 – Procedure guidate, macro, sedi in costruzione e pratiche INAIL (migrazioni 0230-0235) – istruzioni passo per passo

**Che cosa cambia**

- **Pulsante «Procedure»** in tutte le voci, fra «Guida» e «Chat AI»: 1.025 lavori già pronti in 425 pagine. AURA esegue i passi e si ferma quando le serve un
  dato, una scelta o un file. Prima di eliminare, inviare o pubblicare chiede sempre conferma. Firme, approvazioni e password restano a mano.
- **Strumenti → Macro**: le macro dell'ufficio, l'elenco delle procedure, le esecuzioni da riprendere.
- **Chat AI**: fino a 10 procedure della pagina prima della prima domanda, al massimo 3 sotto una risposta. Le avvia sempre l'utente.
- **Gruppi**: in fondo a ogni voce la riga **Macro** decide chi usa le procedure di quella voce.
- **Sedi e padiglioni in costruzione**: si usano in tutte le pagine, restano fuori dalle rendicontazioni. Passata la fine lavori, AURA avvisa il RUP dei
  lavori: 1, 2, 3 giorni dopo la data e poi a 30, 60, 90…; al rientro da un'assenza un avviso solo, con tutti i cantieri scaduti.
- **Ambiti fino a 99**. I codici di oggi non cambiano.
- **Pratiche INAIL**: ogni pratica ha i suoi impianti, uno o più, della stessa tipologia; un impianto può stare in più pratiche, la vecchia scaduta e la nuova. Il controllo
  guarda ogni impianto e raggruppa il risultato per sede.
- **BIM**: un proprio commento si manda per e-mail.
- **Importazione di strutture e operatori**: scrive solo dopo l'anteprima e la conferma.
- **Tasto destro sulle tabelle**: non si apre più anche il menu del browser.

Nessuna riga nuova nel `.env`. Si ricostruiscono **api, worker e frontend**, sempre insieme: le importazioni nuove non funzionano con uno solo dei due aggiornato.
Tempo: circa un'ora, di cui pochi minuti con AURA ferma.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il testo che vedi.
Se cade SSH: rientra, `cd /srv/aura` e ripeti lo stesso comando.

---

## Parte A – La fa Claude

Pubblica il codice su GitHub (ramo v1) e ti dà il codice nuovo.

---

## Parte B – Su datitec (SSH)

**B.1 Guarda la versione di adesso**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** la riga inizia con `aaaabf3`.
- **Con un altro codice:** fermati e mandami la riga.

**B.2 Controlla la cartella delle copie e lo spazio**
```bash
sudo install -d -m 700 -o "$USER" /srv/aura-copie && df -h /srv/aura-copie /var/lib/docker
```
- **Esito giusto:** nella colonna dello spazio libero almeno **5 GB** per `/srv/aura-copie` e **8 GB** per `/var/lib/docker`.
- **Se è meno:** fermati e mandami il testo.

**B.3 Copia di sicurezza del database**
```bash
(set -o pipefail; sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers aura' | gzip > /srv/aura-copie/aura_prima_macro.sql.gz) && ls -lh /srv/aura-copie/aura_prima_macro.sql.gz
```
- **Esito giusto:** una riga con il file, di qualche MB almeno. L'avviso sulla password si ignora.
- **Se leggi** `No space left` **o il file non compare:** fermati e mandami il testo.

**B.4 Controlla che la copia sia intera**
```bash
gzip -t /srv/aura-copie/aura_prima_macro.sql.gz && zcat /srv/aura-copie/aura_prima_macro.sql.gz | tail -c 60
```
- **Esito giusto:** `-- Dump completed on …`.
- **Se manca:** la copia non è valida. Ripeti B.3; se manca ancora, fermati e mandami il testo.

**B.5 Scarica il codice nuovo**
```bash
sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward`; l'ultima riga inizia con il codice che ti ha dato Claude.
- **Se va male:** in AURA non è cambiato niente. Mandami il testo.

**B.6 Ferma api e worker** (così nessuna transazione di AURA tiene ferme le migrazioni)
```bash
sudo docker compose stop api worker
```
- **Esito giusto:** `Stopped` per api e worker. Fino a B.14 AURA non risponde: è normale, qualche minuto.
- **Se va male:** ripeti il comando; se non cambia, mandami il testo.

> **Se una migrazione va male** (B.7-B.13: vedi `MANCA`, `-`, `RIGHE FUORI DAL FORMATO`, `ERROR` o un numero diverso): non fare le successive. Fai
> `sudo docker compose start api worker`, così AURA riparte com'era, e mandami il testo. Ogni migrazione si può rilanciare.
> **Se sembra ferma** da più di un minuto: **non** premere Ctrl+C. Scrivimi.

**B.7 Migrazione 0230** (tabelle delle macro)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0230_macro.sql
```
- **Esito giusto:** tre righe con `OK`: `macro_procedure`, `macro_esecuzioni`, `macro_file`.
- **Se va male:** vale il riquadro sopra B.7.

**B.8 Migrazione 0231** (sedi in costruzione)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0231_sedi_costruzione.sql
```
- **Esito giusto:** `sedi_in_costruzione` con `OK`.
- **Se va male:** vale il riquadro sopra B.7.

**B.9 Migrazione 0232** (padiglioni in costruzione e avvisi della fine lavori)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0232_padiglioni_costruzione.sql
```
- **Esito giusto:** una riga con `OK` e `OK` (`padiglioni_in_costruzione`, `avvisi`).
- **Se va male:** vale il riquadro sopra B.7.

**B.10 Migrazione 0233** (ambiti fino a 99)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0233_ambiti_fino_a_99.sql
```
- **Esito giusto:** una riga con `OK`, `0` e `0` (`vincoli_0233`, `vincoli_vecchi`, `trigger_vecchi`).
- **Se va male:** vale il riquadro sopra B.7.
- **Se solo l'ultimo numero non è `0`** (accanto c'è un nome): prosegui e mandami la riga. Riguarda solo gli ambiti da 10 in su.

**B.11 Migrazione 0234** (pratica INAIL di ogni impianto)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0234_impianti_pratica_inail.sql
```
- **Esito giusto:** `impianti_pratica_inail` con `OK`.
- **Se va male:** vale il riquadro sopra B.7.

**B.12 Migrazione 0235** (impianti di ogni pratica INAIL)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0235_inail_pratiche_impianti.sql
```
- **Esito giusto:** una riga con `OK` e `0` (`impianti_delle_pratiche`, `colonne_vecchie`).
- **Se va male:** vale il riquadro sopra B.7.

**B.13 Conta quello che hanno creato** (solo lettura)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' <<< "SELECT (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('macro_procedure', 'macro_esecuzioni', 'macro_file', 'cantieri_avvisi', 'mt_inail_impianti')) AS tabelle, (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('sedi', 'padiglioni') AND COLUMN_NAME IN ('in_costruzione', 'fine_lavori_prevista')) AS colonne_cantieri, (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_inail_pratiche' AND COLUMN_NAME = 'n_impianti') AS colonna_inail, (SELECT COUNT(*) FROM sedi WHERE in_costruzione = 1) + (SELECT COUNT(*) FROM padiglioni WHERE in_costruzione = 1) AS in_costruzione;"
```
- **Esito giusto:** `5`, `4`, `1`, `0`.
- **Se va male:** vale il riquadro sopra B.7.

**B.14 Fai ripartire api** (ancora la versione di prima: con le tabelle nuove funziona)
```bash
sudo docker compose start api
```
- **Esito giusto:** `Started`. AURA risponde di nuovo dopo circa un minuto.
- **Se va male:** mandami il testo.
- Il worker resta fermo fino a B.17, per lasciare memoria alla compilazione: i lavori in coda aspettano, non si perdono.

**B.15 Ricostruisci api e worker** (alcuni minuti; lascialo finire)
```bash
sudo docker compose build api worker
```
- **Esito giusto:** due righe `Built`, senza `ERROR`.
- **Se va male:** in AURA non è cambiato niente. Mandami le ultime 30 righe e fai `sudo docker compose start worker`.

**B.16 Ricostruisci il frontend, da solo** (15-25 minuti, comprende i test; lascialo finire)
```bash
sudo docker compose build frontend
```
- Durante «Compiling lib/main.dart» resta alcuni minuti senza scrivere niente: è normale.
- **Esito giusto:** `Built`, senza `ERROR`.
- **Se va male:** in AURA non è cambiato niente. Mandami le ultime 30 righe e fai `sudo docker compose start worker`.

**B.17 Avvia la versione nuova**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Started` per frontend, api e worker.
- **Se va male:** mandami il testo e fai la parte D.

**B.18 Aggiorna i server MCP accesi** (energia, siseps, bim, acdat: usano lo stesso codice delle sedi; ricostruisce solo quelli accesi)
```bash
sudo docker compose --profile mcp ps --services --status running | grep -E '^mcp-(energia|siseps|bim|acdat)$' | xargs -r sudo docker compose --profile mcp up -d --no-deps --build
```
- **Esito giusto:** `Built` e `Started` per ognuno di quelli accesi. Se non scrive niente, nessuno dei quattro è acceso: va bene.
- **Se va male:** AURA funziona lo stesso. Mandami le ultime righe e prosegui.

**B.19 Dopo due minuti, controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up` e in fondo `200`.
- **Se il numero non è `200`:** aspetta un altro minuto e ripeti. Se resta diverso, fai la parte D.

---

## Parte C – Nel browser (Ctrl+F5)

Entra come amministratore. Le prove da C.3 a C.8 usano una sede inventata, `1ZZZ`, che alla fine si elimina.

**C.1 Tasto destro**: Patrimonio → Sedi, tasto destro su una cella.
- **Esito giusto:** si apre solo il menu di AURA («Vai a scheda», «Copia», «Ordina in modo crescente»…), non quello del browser. Esc lo chiude.

**C.2 Pulsante «Procedure»**: premilo in Patrimonio → Sedi, poi passa a **Contratti** e a **Energia → ARERA**.
- **Esito giusto:** il pulsante è fra «Guida» e «Chat AI»; l'elenco cambia con la pagina e non è mai vuoto.

**C.3 Una sede nuova in costruzione**: Patrimonio → Sedi → Procedure → **Registra una sede nuova in costruzione** → **Avvia**.
- Rispondi: ambito 1, codice `1ZZZ`, denominazione «Prova cantiere», categoria territorio; il resto vuoto. Poi **Continua** alla conferma.
- **Esito giusto:** «Sede 1ZZZ – Prova cantiere creata in costruzione».

**C.4 Si usa, ma non entra nelle rendicontazioni**: nella riga di 1ZZZ scrivi `1000` in **Superficie interna**; poi apri **Energia → APE → Copertura delle sedi**.
- **Esito giusto:** 1ZZZ non è nell'elenco; sopra si legge «1 sede in costruzione esclusa: 1ZZZ» (con altre sedi in costruzione il numero è più alto).
- **Se compare nell'elenco:** fermati e dimmelo. È la prova più importante.

**C.5 Avviso della fine lavori**: in Patrimonio → Sedi scrivi la data di **5 giorni fa** in **Fine lavori prevista** di 1ZZZ, poi premi F5.
- **Esito giusto:** si apre **«Fine lavori passata»** con 1ZZZ, la riga «Avvisi non visti:» con tre date e i pulsanti **Vai a scheda**, **Aggiorna la data** e **Chiudi il cantiere**. Lo vedi tu perché la sede non ha
  contratti di lavori; di solito lo vede il RUP dei lavori. Compare una volta al giorno: premi **Chiudi il cantiere** adesso e prosegui con C.6.

**C.6 Fine del cantiere**: si apre **Chiudi il cantiere di una sede o di un padiglione**. Premi **Avvia**, lascia vuoto ciò che chiede, poi **Continua** alla conferma.
- **Esito giusto:** una tabella «Manca ancora», poi «Cantiere chiuso»; ora 1ZZZ compare in Energia → APE → Copertura delle sedi.

**C.7 Padiglione in costruzione**: Patrimonio → Padiglioni → **Nuovo**: codice `1ZZZ001`, sede 1ZZZ, nome «Prova». Poi Procedure → **Segna un padiglione come in
costruzione** e scegli solo quello.
- **Esito giusto:** «Fatto: 1ZZZ001 in costruzione»; il filtro **Lavori** su «In costruzione» lo mostra.

**C.8 Togli la prova**: spunta la riga 1ZZZ001 in Padiglioni e premi **Elimina**, poi lo stesso con 1ZZZ in Sedi.
- **Esito giusto:** le due righe spariscono dagli elenchi. Se dà un errore, mandami il messaggio.

**C.9 Riga «Macro» nei gruppi**: Amministrazione → Organizzazione → Gruppi, apri **Energia**: l'ultima riga è **Macro**. Per i Visitatori è «Inattivo». Nella colonna Tecnici
segnati il valore, metti **Inattivo** e poi rimetti quello di prima.
- **Esito giusto:** cambia solo quella casella, la riga di Energia non diventa «Misto» per questo.

**C.10 Scelta e ripresa**: Patrimonio → Sedi → Procedure → **Riepilogo di una sede** → **Avvia**. Scrivi una parte del nome, premi **Continua** e, quando chiede quale sede,
**chiudi il browser**. Rientra in AURA e apri Procedure.
- **Esito giusto:** c'è **In sospeso** con quella procedura; **Riprendi** riparte dalla scelta e, scelta la sede, mostra i dati, i padiglioni e il catasto.

**C.11 Un file**: Strumenti → Da PDF a documento modificabile → Procedure → **Trasforma uno o più PDF in documenti modificabili**, con un PDF di una pagina senza dati riservati.
- **Esito giusto:** dopo un'attesa compare **Scarica** con il documento Word, che si apre.
- **Se resta fermo più di cinque minuti:** premi **Annulla la procedura** e mandami il messaggio.

**C.12 Conferma rossa**: nella stessa pagina, Procedure → **Cancella subito i documenti convertiti**, lascia spuntato solo il file di C.11.
- **Esito giusto:** si ferma su **«Controlla prima di continuare»** in rosso. **Annulla**: il documento c'è ancora. Ripeti e premi **Sì, esegui**: sparisce.

**C.13 Chat AI**: in Patrimonio → Sedi apri la Chat AI. Poi scrivi «devo registrare una sede in costruzione, codice 1YYY».
- **Esito giusto:** prima della domanda c'è «Attività guidate in questa pagina: …» con al massimo 10 pulsanti **Avvia**; sotto la risposta al massimo 3, fra cui «Registra una
  sede nuova in costruzione». Premilo: 1YYY è già proposto. Poi **Annulla la procedura**.
- **Se risponde senza pulsanti:** ripeti una volta, poi mandami domanda e risposta. Dipende dal modello.

**C.14 Importazione degli operatori**: Contratti → Operatori → **Importa operatori**, con un foglio di una riga: titoli `denominazione` e `partita_iva`, un operatore che c'è
già, scritto uguale.
- **Esito giusto:** si apre **«Importa gli operatori»** e dice che non c'è niente da scrivere. Cambia il nome nel foglio e riprova: vedi «da … a …». Premi **Annulla**: in AURA non
  è cambiato niente.

**C.15 Commento BIM per e-mail**: BIM → Cantiere → Segnalazioni, apri una segnalazione e aggiungi il commento «prova». Accanto premi la busta **Invia come e-mail**; in
**Aggiungi un destinatario** scegli te stesso, togli gli altri con la X e premi **Invia**.
- **Esito giusto:** l'e-mail ti arriva e l'invio è nello storico della segnalazione.
- **Se il pulsante Invia resta grigio:** nella finestra c'è scritto perché; mandamelo.

**C.16 Impianti di una pratica**: Manutenzione → Impianti meccanici → INAIL → Pratiche CIVA, apri una pratica in **Scheda singola** e scorri fino a **Impianti della pratica**. Premi **Scegli gli
impianti…**.
- **Esito giusto:** vedi solo impianti della stessa sede e tipologia. Spuntane due e premi **Salva**: compaiono nella scheda e «Impianti collegati» diventa 2.
- **Se l'elenco è vuoto:** la finestra dice perché. Prova con un'altra pratica.

**C.17 Dal lato dell'impianto**: accanto a uno dei due premi **Vai a scheda**.
- **Esito giusto:** si apre l'impianto e in **Pratiche INAIL** c'è la pratica di C.16.

**C.18 Rinnovo**: Manutenzione → Impianti meccanici → INAIL → Procedure → **Rinnova una pratica INAIL** → **Avvia**, scegli la pratica di C.16 e conferma gli impianti proposti.
- **Esito giusto:** «Pratica nuova registrata, da presentare». Nella scheda dell'impianto ci sono due pratiche. Se era una prova, elimina quella nuova.

**C.19 Controllo per sede**: Manutenzione → Impianti meccanici → INAIL → Procedure → **Impianti senza una pratica INAIL**.
- **Esito giusto:** una riga per sede; gli impianti di C.16 non ci sono più.

**C.20 Utente non amministratore**: entra con un utente che in Patrimonio ha solo «Mostra».
- **Esito giusto:** in Patrimonio → Sedi avvia **Riepilogo di una sede**; **Registra una sede nuova in costruzione** non parte e c'è scritto perché.

**Cosa mandarmi:** esiti di B.13, B.18, B.19, C.4, C.5, C.13, C.16, C.18 e C.20, e di quello che non torna.

---

## Parte D – Tornare alla versione di prima (solo se lo dice B.17 o B.19)

**D.1**
```bash
cd /srv/aura && sudo git checkout aaaabf3
```
- **Esito giusto:** `HEAD is now at aaaabf3`. **Se va male:** fermati e mandami il testo.

**D.2**
```bash
sudo docker compose build api worker
```
- **Esito giusto:** due righe `Built`. **Se va male:** mandami le ultime 30 righe.

**D.3**
```bash
sudo docker compose build frontend
```
- **Esito giusto:** `Built`. **Se va male:** mandami le ultime 30 righe.

**D.4**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Started` per frontend, api e worker. **Se va male:** mandami il testo.

**D.5**
```bash
sudo git checkout v1
```
- **Esito giusto:** `Switched to branch 'v1'`. Poi scrivimi. **Se va male:** mandami il testo.

Le migrazioni restano: la versione di prima non usa le tabelle e le colonne nuove. **Non** ripristinare la copia di B.3 da solo: cancellerebbe il lavoro fatto dopo.
La versione di prima non conosce i cantieri: sedi e padiglioni già segnati rientrano nelle rendicontazioni.
