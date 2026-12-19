# Aggiornamento del 20/12/2026 – Ordini di lavoro, assistenti al RUP, Sanità, dati ospedalieri SISEPS – istruzioni passo per passo

**Cosa contiene** (dettagli nel `CHANGELOG.md` alla data 20/12/2026):
- **Ordini di lavoro (OdL) al posto degli interventi.** Gli OdL ci sono in tutti i contratti tranne gli accordi
  quadro (che li danno nei contratti applicativi) e i servizi professionali (che hanno i ruoli). Gli interventi
  esistenti diventano OdL (migrazione 0115; il codice di prima resta visibile come «Già intervento»); la scheda
  «Interventi» non c'è più. Nome **«AQ03CA04 OdL 02»** / **«26L05 OdL 01»**; AURA riconosce anche AQ3CA4 OdL 2,
  AQ03CA04-OdL02, «OdL 4.02» dentro l'accordo quadro. Fuori dai contratti applicativi ogni OdL ha la sua
  contabilità: sottocartella `49_Contab\OdL NN`, SAL e certificati numerati per OdL, contabilizzato/liquidato/residuo.
  Nei contratti applicativi SAL e certificati seguono il contratto. (`progettazione/aura_contratti.md`)
- **Contratti → Assistenti.** Il RUP di un contratto (o l'amministratore, su tutti) associa al contratto un
  assistente al RUP preso dall'elenco dei RUP; l'assistente ha sul contratto gli stessi poteri del RUP e riceve anche
  gli **avvisi normativi** degli atti del contratto. Colonna «Assistente al RUP» nell'elenco dei contratti.
  (`progettazione/aura_rup.md`)
- **Assistente specialistico: argomento «Sanità»** (normativa su strutture sanitarie, ospedali ed edilizia
  sanitaria, anche da TechnoDB) e norme dell'Emilia-Romagna su **autorizzazione e accreditamento**; elenchi
  **2026.12.5** (zip `aura-specialistica-2026.12.5.zip`). (`progettazione/aura_specialistica.md`)
- **Server MCP «Dati ospedalieri SISEPS»** (servizio nuovo `mcp-siseps`): posti letto e giornate di degenza
  dell'AUSL della Romagna da ReportER della Regione, per presidio e **stabilimento** (Riccione e Cattolica separati),
  abbinati alle sedi di AURA. Il worker controlla ogni notte se i dati sono cambiati e li scarica almeno ogni
  settimana. (`progettazione/aura_siseps.md`)

**Come arriva:** patch `AURA_odl_assistenti_sanita_siseps_2012.patch`, **un commit sopra f562dfb** (v1 di GitHub:
fonti citate come pulsanti, sopra SearXNG, archivio della normativa, visure e versione generale). Sostituisce la
`AURA_odl_assistenti_sanita_siseps_2012.patch` del 19/12, **da non applicare**: le sue migrazioni 0113-0117
si scontravano con la 0113 delle visure. Migrazioni nuove: **0114, 0115, 0116, 0117** (la voce del server MCP
SISEPS è ora dentro la 0117). Comprende anche il **sito** (Guida di Contratti e Archivi, Installazione, Novità,
Assistente AI, file per gli LLM, schermate). La patch, questo file
(`AURA_aggiornamento_2026-12-20_odl_assistenti_sanita_siseps.md`) e lo zip `aura-specialistica-2026.12.5.zip`
sono già nella cartella **Download** del PC.

**Prima di cominciare:** su datitec deve funzionare **f562dfb** (tutti `Up`, `/api/v1/ready` = `200`), con le
migrazioni fino alla 0113 (visure), 0118 e 0119 eseguite: l'ultimo aggiornamento installato deve essere
`2026-12-20_specialistico_fonti.md`. Se non è così, fermati: prima si completano quelli (indice in
`deploy/datitec/aggiornamenti/README.md`).

**Per l'IT (prima della parte C, non blocca le parti A e B):** il **worker** deve uscire in HTTPS (443) verso
**`reporter.regione.emilia-romagna.it`** (unico dominio nuovo). Se datitec esce tramite proxy, va impostato
`HTTPS_PROXY` anche nel worker.

**Tempo:** parte A 5 minuti; parte B 25-30 minuti (cinque immagini); parte C 30 minuti, più l'attesa del primo
scaricamento SISEPS (circa un'ora, si può lasciare alla notte).

**Regole:** un comando per passo; esegui il passo successivo solo se l'esito è quello giusto; se qualcosa va male
(in particolare se un controllo dice **MANCA** o un valore diverso da quello atteso), **fermati** e mandami il testo
che vedi. Non mandarmi mai password o chiavi.

**Il file `.env` di datitec non va cambiato.** Le variabili nuove sono facoltative e hanno già il valore giusto
(`SISEPS_GIORNI`=7, `SISEPS_ORA`=2, `SISEPS_ANNI`=5, `SISEPS_AZIENDA` vuota = ricavata dal nome dell'ente;
`SISEPS_MCP_CHIAVE` facoltativa).

---

## Parte A – Sul PC: applicare la patch su v1 e pubblicarla su GitHub

Tutti i passi in **PowerShell sul PC**.

**A.1 Controlla i file**
Controlla che nella cartella **Download** ci siano `AURA_odl_assistenti_sanita_siseps_2012.patch` e
`aura-specialistica-2026.12.5.zip` (li ha già salvati Claude).
- **Esito giusto:** i due file sono in `Download`.

**A.2 Entra nella cartella del progetto**
```powershell
cd $env:USERPROFILE\Documents\claude\pj\AURA
```
- **Esito giusto:** il prompt finisce con `pj\AURA>`.

**A.3 Controlla lo stato della cartella**
```powershell
git status
```
- **Esito giusto:** `On branch v1` e `nothing to commit, working tree clean` (i file non seguiti `CIG PROGETTAZIONE_SITAR.zip`,
  `cig/`, `modelli/` vanno bene).
- **Se dice «You are in the middle of an am session»:** esegui `git am --abort` e ripeti A.3. **Se compaiono file
  modificati:** fermati e mandami l'uscita.

**A.4 Scarica le novità da GitHub**
```powershell
git pull
```
- **Esito giusto:** `Already up to date.`

**A.5 Controlla da dove partiamo**
```powershell
git --no-pager log --oneline -2
```
- **Esito giusto:** in alto `f562dfb Assistente specialistico: fonti citate come pulsanti …`, sotto `4329229 Ricerca web gratuita con SearXNG …`.
- **Se va male:** un altro codice in alto: fermati e mandamelo.
  Un altro codice: fermati e mandamelo.

**A.6 Applica la patch**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_odl_assistenti_sanita_siseps_2012.patch"
```
- **Esito giusto:** una riga `Applying: Ordini di lavoro al posto degli interventi, …`, senza errori.
- **Se va male:** esegui `git am --abort` e mandami il messaggio.

**A.7 Controlla il commit**
```powershell
git --no-pager log --oneline -2
```
- **Esito giusto:** in alto `… Ordini di lavoro al posto degli interventi, …`, sotto `f562dfb Assistente specialistico: fonti citate come pulsanti …`.

**A.7a Controlla i fine riga**
```powershell
git --no-pager diff --ignore-cr-at-eol --stat
```
- **Esito giusto:** nessuna riga. Se `git status` mostra file modificati, sono solo i fine riga (CRLF): esegui
  `git restore .` (non tocca i file non seguiti).
- **Se va male:** se stampa nomi di file, fermati e mandami l'uscita.

**A.8 Pubblica su GitHub** (ripubblica anche il sito aura.statocritico.it, in automatico)
```powershell
git push origin v1
```
- **Esito giusto:** finisce con `xxxxxxx..yyyyyyy  v1 -> v1`. **Mandami il codice `yyyyyyy`.**
- **Se va male:** se dice `rejected`, fermati e mandami l'uscita.

---

## Parte B – Su datitec: copia di sicurezza, migrazioni, immagini e riavvio, con verifica

Tutti i passi in **SSH su datitec**, nella stessa finestra.

**B.1 Collegati a datitec** come di consueto.
- **Esito giusto:** il prompt di datitec.

**B.2 Entra nella cartella di AURA**
```bash
cd /srv/aura
```
- **Esito giusto:** nessun messaggio. Tutti i comandi seguenti vanno dati da qui.

**B.3 Controlla di essere su v1**
```bash
sudo git status | head -1
```
- **Esito giusto:** `Sul branch v1` (o `On branch v1`).
- **Se va male:** se dice «HEAD scollegato» (o `HEAD detached`), esegui `sudo git checkout v1` e ripeti B.3.

**B.4 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** un elenco di file cambiati e `Fast-forward`.

**B.5 Controlla il commit**
```bash
sudo git log --oneline -2
```
- **Esito giusto:** in alto `yyyyyyy … Ordini di lavoro al posto degli interventi, …` (il codice di A.8), sotto `f562dfb Assistente specialistico: fonti citate come pulsanti …`.

**B.6 Controlla che ci siano le migrazioni nuove**
```bash
ls deploy/k8s/sql/011[3-7]*
```
- **Esito giusto:** quattro file: `0114_ordini_lavoro_unici.sql`, `0115_interventi_in_ordini_lavoro.sql`,
  `0116_assistenti_rup.sql`, `0117_siseps.sql`.

**B.7 Copia di sicurezza delle tabelle che cambiano** (la 0115 scrive gli OdL a partire dagli interventi)
```bash
sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction aura ordini_lavoro bozze interventi contratti' > ~/aura_prima_0114.sql; ls -l ~/aura_prima_0114.sql
```
- **Esito giusto:** una riga con `aura_prima_0114.sql` e una dimensione maggiore di zero.
- **Se va male:** fermati e mandami il messaggio (senza copia non si va avanti).

**B.8 Migrazione 0114** (colonne nuove degli OdL e degli atti)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0114_ordini_lavoro_unici.sql
```
- **Esito giusto:** una tabella con **8 righe, tutte `OK`** (colonne di `ordini_lavoro`, indice `uq_odl_intervento`,
  `bozze.ordine_id`). L'avviso «Using a password on the command line interface can be insecure» va ignorato.
- **Se va male:** una riga `MANCA` o un `ERROR`: fermati e mandamela.

**B.9 Migrazione 0115** (gli interventi diventano OdL)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0115_interventi_in_ordini_lavoro.sql
```
- **Esito giusto:** una tabella di controlli; le **due ultime righe `OK`** («ogni intervento valido con contratto (non
  di servizi professionali) ha il suo OdL» e «nessun numero di OdL doppio nello stesso contratto»). Le righe con i
  numeri (collegati, creati, chiusi, senza contratto, servizi professionali, su un accordo quadro, contratto
  inesistente) servono a me: **mandami tutta la tabella.** Se è «nessuna tabella interventi: niente da convertire |
  OK», va bene lo stesso.
- **Se dice «Ente «?» non trovato o più enti»:** nella tabella `enti` c'è più di un ente. Rilancia indicando quello
  dell'ufficio tecnico (il valore di `NOCOBASE_ENTE` nel `.env`, di solito `ausl`):
  `(echo "SET @aura_0115_ente = 'ausl';"; cat deploy/k8s/sql/0115_interventi_in_ordini_lavoro.sql) | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura'`
- **Se va male:** un `ERROR` o una riga `MANCA`: fermati e mandamela (si può tornare indietro con la copia di B.7).

**B.10 Migrazione 0116** (assistenti al RUP)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0116_assistenti_rup.sql
```
- **Esito giusto:** `database_0116 | OK`; due righe per le colonne `assistente_rup_conferma` e
  `assistente_rup_email` con `OK` e la collazione **uguale a quella di `rup_email`** (`utf8mb4_unicode_ci`); poi
  `colonne_assistente | OK` e `indice_assistente | OK`.

**B.11 Migrazione 0117** (dati SISEPS e voce del server MCP)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0117_siseps.sql
```
- **Esito giusto:** sei righe `siseps_… | OK` (impostazioni, versioni, strutture, abbinamenti, posti_letto, degenze),
  poi `server_mcp siseps | OK`.

**B.12 Ricostruisci le immagini** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` (o `naming to …`) per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.12a Ricostruisci normattiva-sync** (manda gli avvisi normativi, ora anche all'assistente al RUP; il worker ne ha
già una copia per «Aggiorna ora», ricostruita in B.12)
```bash
sudo docker compose --profile job build normattiva-sync
```
- **Esito giusto:** `Built` (o `naming to …`), senza `ERROR`.

**B.13 Ricostruisci i due server MCP** (quello specialistico per la descrizione aggiornata, quello nuovo SISEPS)
```bash
sudo docker compose --profile mcp build mcp-specialistica mcp-siseps
```
- **Esito giusto:** `Built` per i due servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe (`… build mcp-siseps 2>&1 | tail -30`).

**B.14 Riavvia i servizi con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** righe `Recreated` / `Started` per frontend, api e worker.

**B.15 Avvia i server MCP**
```bash
sudo docker compose --profile mcp up -d mcp-specialistica mcp-siseps
```
- **Esito giusto:** `Container aura-mcp-specialistica Started` (o `Recreated`) e `Container aura-mcp-siseps Started`.

**B.16 Aspetta due minuti, poi controlla che siano accesi**
```bash
sudo docker compose --profile mcp ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api`, il worker, `aura-mcp-specialistica` e `aura-mcp-siseps` con `(healthy)`.

**B.17 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`.

**B.18 Il server SISEPS risponde nella rete di Docker**
```bash
sudo docker compose exec api python -c "import urllib.request as u;print(u.urlopen('http://mcp-siseps:8000/ready',timeout=10).read().decode())"
```
- **Esito giusto:** `{"status": "ok", "ente": "…"}` (i dati arrivano col primo scaricamento, non servono qui).
- **Se va male:** `HTTP Error 503` o un errore di connessione: mandami le ultime 20 righe di
  `sudo docker compose --profile mcp logs --tail 20 mcp-siseps`.

**B.19 Il worker raggiunge ReportER della Regione** (serve l'apertura chiesta all'IT)
```bash
sudo docker compose exec worker python -c "import httpx;print(httpx.get('https://reporter.regione.emilia-romagna.it/ReportERHomeService/methods/viewer/ViewerWizard?id=1002',timeout=30).status_code)"
```
- **Esito giusto:** `200`.
- **Se va male** (errore di connessione o di tempo): il resto funziona; manda all'IT la richiesta per
  `reporter.regione.emilia-romagna.it` (443) e mandami il messaggio. Le prove C.9-C.11 si fanno dopo l'apertura.

**B.20 (solo se B.16 o B.17 vanno male) Salva i messaggi e torna indietro**
```bash
sudo docker compose logs --tail 300 api worker frontend > ~/aura_1912.log; grep -n -i "error\|traceback\|exception" ~/aura_1912.log | tail -40
```
Mandami l'uscita, poi torna alla versione di prima (le colonne e tabelle nuove restano, non danno fastidio; gli OdL
creati dalla 0115 restano anch'essi):
1. `sudo git checkout f562dfb` → `HEAD is now at f562dfb …`
2. `sudo docker compose build frontend api worker` → `Built`
3. `sudo docker compose up -d` → `Recreated` / `Started`
4. `curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready` → `200`

---

## Parte C – Nel browser: prove

Apri **https://aura.auslromagna.it** con **Chrome o Edge** e ricarica con **Ctrl+F5**.

### Ordini di lavoro

**C.1 Affidamento con gli ex interventi**
1. Contratti → Diretti → apri un affidamento che aveva interventi.
2. **Esito giusto:** non c'è più la scheda «Interventi»; in **Ordini di lavoro** ci sono gli ex interventi con nome
   «26L05 OdL 01…», la colonna «Già intervento» col codice di prima, inizio e fine lavori, importo. In alto
   «Contabilità: per OdL» e le colonne Contabilizzato, Liquidato, Residuo, Atti contabili, Cartella
   («49_Contab/OdL 01»).

**C.2 Contratto applicativo**
1. Contratti → Contratti applicativi → un CA → **Ordini di lavoro** → «Nuovo ordine di lavoro».
2. **Esito giusto:** l'OdL si chiama «AQ03CA04 OdL 01» (col codice del tuo CA); in alto «Contabilità: del contratto»,
   nessuna colonna contabile. Un accordo quadro non ha la scheda Ordini di lavoro.

**C.3 Servizio professionale**
- Apri un contratto di servizi professionali (categoria I o E). **Esito giusto:** nessuna scheda «Ordini di lavoro»,
  solo i Ruoli coperti.

**C.4 Atto contabile per OdL**
1. Atti → I miei atti → Nuovo atto, per l'affidamento di C.1, fase **49 Contab**.
2. **Esito giusto:** compare il menu **«Ordine di lavoro»**; scelto un OdL, la cartella in fondo finisce con
   `49_Contab\OdL 0N`. Con il modello della liquidazione del SAL, «Numero dello stato di avanzamento» e «del
   certificato» = 1; un secondo SAL dello stesso OdL propone 2. Per un CA il menu «Ordine di lavoro» non compare.
3. Tornando all'OdL: «Atti contabili» = 1 e, dopo aver compilato gli importi del SAL, Contabilizzato/Liquidato/Residuo
   aggiornati. «Elimina» sull'OdL dice che ha atti collegati e va annullato.

**C.5 Riconoscimento dei nomi**
- Contratti → ricerca libera **AQ3CA4** (con i numeri di un tuo CA, senza zeri). **Esito giusto:** trova AQ03CA04.
  Nella **Cronologia** di un contratto gli OdL compaiono col nome nuovo e nessun evento «Intervento» doppio.

### Assistenti al RUP

**C.6 Permessi**
- Da amministratore, Amministrazione → Gruppi: sotto Contratti c'è la riga **«Assistenti»**. Per il gruppo dei RUP
  mettila a **«Usa»** se non lo è già (con «Mostra» i RUP vedono ma non associano).

**C.7 Associazione**
1. Un RUP (A) apre **Contratti → Assistenti**: nella casella «Contratto» vede solo i suoi contratti; nella casella
   «Assistente al RUP» i RUP attivi tranne sé (scrivendo, l'elenco si filtra). Associa un collega (B) a un contratto.
2. **Esito giusto:** la riga compare; nell'elenco dei contratti la colonna «Assistente al RUP» mostra B.
3. B entra: in I miei atti vede, apre e modifica gli atti di quel contratto (anche di altri autori); in Contratti →
   Assistenti lo vede tra «Contratti di cui sei assistente». Un terzo utente (C) non vede quegli atti.

**C.8 Amministratore e cambio del RUP**
1. L'amministratore apre Assistenti: vede tutte le associazioni e può associare su qualunque contratto.
2. Cambia il RUP del contratto di C.7: in Assistenti la riga dice **«da confermare»**; il nuovo RUP preme «Conferma»
   e la segnalazione sparisce. Infine «Togli l'assistente»: B non vede più gli atti.
- **Avvisi normativi all'assistente:** si vedono solo quando Normattiva cambia un articolo citato in un atto del
  contratto (dopo «Aggiorna ora» di Archivi → Aggiornamenti → Normattiva): l'avviso arriva anche a B, con «tu sei:
  assistente al RUP del contratto». Non serve provarlo adesso.

### Sanità

**C.9 Elenchi 2026.12.5**
1. Archivi → **Pacchetti** → importa `aura-specialistica-2026.12.5.zip`.
2. **Esito giusto:** nell'analisi `argomento:sanita` NUOVO, `elenco_regionale:emilia_romagna/sanita` NUOVO,
   `elenco_regionale:emilia_romagna/edilizia` AGGIORNABILE (la D.G.R. 1943/2017). Applica.
3. Archivi → **Argomenti**: compare «Sanità» (circa 45 norme nazionali, 61 regionali, 8 documenti). Premi
   **«Aggiorna ora»** (il giro gira anche di notte).

**C.10 Domanda all'assistente**
1. Atti → Assistente → argomento **Sanità**, regione Emilia-Romagna.
2. Chiedi: «Quali sono i requisiti generali di accreditamento di una struttura sanitaria in Emilia-Romagna e quale
   delibera li ha approvati? Valgono ancora quelli della DGR 1943/2017?»
3. **Esito giusto:** cita la D.G.R. 1314/2024 (confermata dalla 691/2025), dice che la 1943/2017 è sostituita, cita
   la L.R. 22/2019.
- **Mandami:** eventuali avvisi in rosso sotto la risposta.

### Dati ospedalieri SISEPS (dopo B.19 riuscito)

**C.11 Server MCP**
1. Archivi → **Server MCP**: c'è «Dati ospedalieri SISEPS», Interno, Attivo. **Prova connessione** → 4 strumenti
   (elenca_strutture, posti_letto, giornate_degenza, stato_aggiornamento).
2. Nella stessa scheda, «Copia dei dati SISEPS»: azienda **ROMAGNA (080114)**; premi **«Aggiorna ora»**. Dopo qualche
   minuto (ricarica la pagina) i posti letto risultano «Scaricato» con la data di aggiornamento di ReportER; le
   degenze arrivano dopo (circa 10 minuti per anno; con 5 anni circa un'ora).

**C.12 Stabilimenti e sedi**
1. Sezione «Stabilimenti e sedi di AURA»: sotto «PRESIDIO OSPEDALIERO RICCIONE-CATTOLICA» ci sono «OSPEDALE
   CATTOLICA» e «OSPEDALE RICCIONE», con comune e distretto.
2. Premi **«Proponi abbinamenti»**: compaiono le sedi proposte con «?». Tocca una proposta per confermarla, la «x»
   per toglierla, la casella «Aggiungi una sede…» per aggiungerne un'altra.
- **Mandami:** quante proposte erano giuste e quali stabilimenti sono rimasti senza sede.

**Cosa mandarmi alla fine:** il codice di A.8, la tabella di B.9, l'esito di B.19 e di ogni prova C (giusto / non
giusto), le risposte di C.10 e C.12.
