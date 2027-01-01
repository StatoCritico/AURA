# Aggiornamento del 31/12/2026 (4 di 4) – BIM: gestione informativa, consegna, correzioni, piante e simulazione – istruzioni passo per passo

**Che cosa cambia**

- **BIM**: schede nuove **Gestione informativa** e **Consegna as built**.
- **BIM → Modelli**: Correzioni in Excel e Piante DXF. **Verifica progetto → Qualità**. **Visualizzatore → Simulazione** (4D e 5D).
- Segnalazioni dal giornale dei lavori; sedi con modelli BIM segnate sulla mappa.

È l'ultimo di quattro. Si installano **uno alla volta, in ordine**: il successivo solo dopo aver provato questo.
Prime versioni, da rivedere con chi le usa. Nessuna riga nuova nel `.env`. Si ricostruiscono **api, worker e frontend** su datitec e il servizio **bim** su app-ai. Tempo: circa un'ora, di cui pochi con AURA ferma.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il testo che vedi.
Se cade SSH: rientra, `cd /srv/aura` e ripeti lo stesso comando.

---

## Parte A – La fa Claude

Pubblica il codice su GitHub (ramo v1) e ti dice in chat il **codice** di questo aggiornamento.

---

## Parte B – Su datitec (SSH)

**B.1 Guarda la versione di adesso**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** la riga inizia con `6f1837c`.
- **Con un codice diverso:** manca l'aggiornamento 3 di 4 (`2026-12-31_computi_documenti_modelli.md`). Fai prima quello, poi torna qui.
- **In ogni altro caso:** fermati e mandami la riga.

**B.2 Copia di sicurezza del database**
```bash
(set -o pipefail; sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers aura' | gzip > /srv/aura-copie/aura_prima_bim_lavori.sql.gz) && ls -lh /srv/aura-copie/aura_prima_bim_lavori.sql.gz
```
- **Esito giusto:** una riga con il file, di qualche MB almeno. L'avviso sulla password si ignora.
- **Se leggi** `No space left` **o il file non compare:** fermati e mandami il testo.

**B.3 Controlla che la copia sia intera**
```bash
gzip -t /srv/aura-copie/aura_prima_bim_lavori.sql.gz && zcat /srv/aura-copie/aura_prima_bim_lavori.sql.gz | tail -c 60
```
- **Esito giusto:** `-- Dump completed on …`.
- **Se manca:** ripeti B.2; se manca ancora, fermati e mandami il testo.

**B.4 Scarica gli aggiornamenti da GitHub**
```bash
sudo git fetch origin
```
- **Esito giusto:** nessun `fatal`. Se non scrive niente va bene.
- **Se va male:** in AURA non è cambiato niente. Mandami il testo.

**B.5 Prendi solo questo aggiornamento**
```bash
sudo git merge --ff-only CODICE
```
- Al posto di `CODICE` metti il codice che ti ha dato Claude per questo aggiornamento. **Non usare** `git pull`: prenderebbe anche i successivi.
- **Esito giusto:** `Fast-forward` e l'elenco dei file.
- **Se va male:** in AURA non è cambiato niente. Mandami il testo.

**B.6 Prepara i file del servizio `bim`**
```bash
sudo git archive --format=tar.gz -o /tmp/aura-bim.tar.gz HEAD bim deploy/docker/compose.bim.yml LICENSE NOTICE && sudo chmod 644 /tmp/aura-bim.tar.gz && ls -lh /tmp/aura-bim.tar.gz
```
- **Esito giusto:** un file di pochi MB. Non contiene chiavi né dati.
- **Se va male:** mandami il testo. In AURA non è cambiato niente.

**B.7 Fai la parte E (servizio bim su app-ai) da E.1 a E.5, poi torna qui**
- Il servizio nuovo si accende solo dopo, quando lo dice un passo più avanti.

**B.8 Ferma il worker (lascia memoria alla compilazione; i lavori in coda aspettano)**
```bash
sudo docker compose stop worker
```
- **Esito giusto:** `Stopped`.
- **Se va male:** ripeti il comando; se non cambia, mandami il testo.

**B.9 Ricostruisci api e worker (alcuni minuti; lascialo finire)**
```bash
sudo docker compose build api worker
```
- **Esito giusto:** due righe `Built`, senza `ERROR`.
- **Se va male:** in AURA non è cambiato niente. Mandami le ultime 30 righe e fai `sudo docker compose start worker`.

**B.10 Ricostruisci il frontend, da solo (15-25 minuti, comprende i test; lascialo finire)**
```bash
sudo docker compose build frontend
```
- Durante «Compiling lib/main.dart» resta alcuni minuti senza scrivere niente: è normale.
- **Esito giusto:** `Built`, senza `ERROR`.
- **Se va male:** in AURA non è cambiato niente. Mandami le ultime 30 righe e fai `sudo docker compose start worker`.

**B.11 Ferma api (da qui AURA non risponde, un paio di minuti: è normale)**
```bash
sudo docker compose stop api
```
- **Esito giusto:** `Stopped`.
- **Se va male:** ripeti il comando; se non cambia, mandami il testo.

**B.12 Esegui le 6 migrazioni (un comando solo; si ferma da solo al primo errore)**
```bash
for f in deploy/k8s/sql/0268_bim_informativa.sql deploy/k8s/sql/0270_bim_giornale_segnalazioni.sql deploy/k8s/sql/0271_bim_consegna.sql deploy/k8s/sql/0272_bim_correzioni.sql deploy/k8s/sql/0273_bim_piante.sql deploy/k8s/sql/0280_bim_simulazione.sql; do echo "== $f"; sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < "$f" || { echo "FERMATA QUI"; break; }; done
```
- **Esito giusto:** 6 righe `== deploy/k8s/sql/…`, con le tabelle `OK`, senza `ERROR` e senza `FERMATA QUI`.
- **Se vedi** `ERROR`, `MANCA` **o** `FERMATA QUI`: fai `sudo docker compose start api worker` e mandami il testo.
- **Se sembra ferma** da più di un minuto: **non** premere Ctrl+C. Scrivimi.

**B.13 Conta le tabelle nuove (solo lettura)**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' <<< "SELECT COUNT(*) AS tabelle FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('bim_informative', 'bim_inf_adempimenti', 'bim_inf_capitolati', 'bim_inf_offerte', 'bim_inf_offerte_note', 'bim_inf_piani', 'bim_inf_consegne', 'bim_inf_documenti', 'bim_giornale_segnalazioni', 'bim_consegna_config', 'bim_consegne', 'bim_consegne_documenti', 'bim_correzioni', 'bim_piante', 'bim_simulazioni', 'bim_simulazioni_attivita', 'bim_simulazioni_elementi');"
```
- **Esito giusto:** `17`.
- **Con un numero più basso:** fai `sudo docker compose start api worker` e mandami il testo.

**B.14 Accendi il servizio bim nuovo: fai E.6 su app-ai, poi torna qui**
- Se E.6 va male, non andare avanti: fai `sudo docker compose start api worker` su datitec e mandami il testo.

**B.15 Avvia la versione nuova**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Started` per frontend, api e worker.
- **Se va male:** mandami il testo e fai la parte D.

**B.16 Aggiorna i server MCP accesi (ricostruisce solo quelli accesi)**
```bash
sudo docker compose --profile mcp ps --services --status running | grep -E '^mcp-(energia|siseps|bim|acdat)$' | xargs -r sudo docker compose --profile mcp up -d --no-deps --build
```
- **Esito giusto:** `Built` e `Started` per ognuno di quelli accesi. Se non scrive niente, nessuno è acceso: va bene.
- **Se va male:** AURA funziona lo stesso. Mandami le ultime righe e prosegui.

**B.17 Dopo due minuti, controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up` e in fondo `200`.
- **Se il numero non è `200`:** aspetta un altro minuto e ripeti. Se resta diverso, fai la parte D.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Permessi**: Amministrazione → Organizzazione → Gruppi, voce BIM.
- **Esito giusto:** ci sono **Gestione informativa** e **Consegna as built**. Cambia i permessi solo se vuoi.

**C.2 Obbligo del BIM**: BIM → Gestione informativa → **Nuovo intervento**, solo oggetto, importo e anno.
- **Esito giusto:** «Non verificabile», con i dati che mancano.

**C.3 Correzioni**: BIM → Modelli, ultima versione di un modello piccolo → **Correggi in Excel**, cambia un nome, ricarica → **Crea la versione**.
- **Esito giusto:** una versione nuova; in Cronologia cambia solo quel nome.

**C.4 Pianta DXF**: BIM → Modelli → Piante DXF → **Nuova pianta** → **Apri sotto il modello**.
- **Esito giusto:** le linee alla quota del piano.

**C.5 Simulazione**: BIM → Visualizzatore → **Simulazione**, contratto con un cronoprogramma vigente; collega due attività → **Avvia la simulazione** → **Riproduci**.
- **Esito giusto:** gli elementi compaiono nel tempo, con l'importo previsto.

**C.6 Consegna as built**: BIM → Consegna as built → **Nuova consegna** → **Controlla ed estrai**.
- **Esito giusto:** sette punti; quelli senza verifica dicono «non eseguito».

**C.7 Mappa**: Patrimonio → Mappa.
- **Esito giusto:** un segno viola sulle sedi con modelli; **Apri nel BIM** porta ai modelli.

**Cosa mandarmi:** gli esiti di B.12, B.13 e B.17, e quello che non torna nella parte C.

---

## Parte D – Tornare alla versione di prima (solo se lo dice B.15 o B.17)

Le tabelle nuove restano: la versione di prima non le usa. La copia del database **non** ripristinarla da solo: scrivimi.

**D.1**
```bash
cd /srv/aura && sudo git checkout 6f1837c
```
- **Esito giusto:** `HEAD is now at 6f1837c`. **Se va male:** mandami il testo.

**D.2**
```bash
sudo docker compose build api worker
```
- **Esito giusto:** due righe `Built`. **Se va male:** mandami il testo.

**D.3**
```bash
sudo docker compose build frontend
```
- **Esito giusto:** `Built`. **Se va male:** mandami il testo.

**D.4 Su app-ai**
```bash
cd /srv/aura-bim/deploy/docker && sudo env BIM_IMMAGINE=aura-bim:prima-4di4 docker compose -f compose.bim.yml up -d
```
- **Esito giusto:** `Started` per `aura-bim`. **Se va male:** mandami il testo.

**D.5 Su datitec**
```bash
cd /srv/aura && sudo docker compose up -d
```
- **Esito giusto:** `Started`; dopo un minuto AURA si apre. Scrivimi prima di fare altro. **Se va male:** mandami il testo.

---

## Parte E – Il servizio `bim` su app-ai

Non farla mentre app-ai sta costruendo altro: la memoria non basta per due compilazioni.

**E.1 Dal PC (PowerShell): copia il file da datitec al PC**
```powershell
scp UTENTE@NOME-DI-DATITEC:/tmp/aura-bim.tar.gz $env:TEMP\
```
- Metti i tuoi nomi al posto di quelli in maiuscolo.
- **Esito giusto:** `100%`.
- **Se va male:** fermati e mandami il testo.

**E.2 Dal PC (PowerShell): copialo su app-ai**
```powershell
scp $env:TEMP\aura-bim.tar.gz UTENTE@NOME-DI-APP-AI:/tmp/
```
- **Esito giusto:** `100%`.
- **Se va male:** fermati e mandami il testo.

**E.3 Su app-ai: conserva l'immagine di adesso**
```bash
sudo docker tag $(sudo docker inspect aura-bim --format '{{.Image}}') aura-bim:prima-4di4 && sudo docker images aura-bim
```
- **Esito giusto:** nell'elenco c'è `prima-4di4`.
- **Se va male:** fermati e mandami il testo.

**E.4 Su app-ai: sostituisci i file (il file `.env` del servizio resta com'è)**
```bash
sudo rm -rf /srv/aura-bim/bim && sudo tar -xzf /tmp/aura-bim.tar.gz -C /srv/aura-bim && sudo grep -cE '^BIM_API_KEY=[0-9a-f]{64}$' /srv/aura-bim/deploy/docker/.env
```
- **Esito giusto:** `1` (la chiave c'è ancora). Il servizio acceso continua a funzionare.
- **Se va male:** fermati e mandami il testo.

**E.5 Su app-ai: costruisci l'immagine**
```bash
cd /srv/aura-bim/deploy/docker && sudo docker compose -f compose.bim.yml build
```
- **Esito giusto:** `Built`. Torna a B.8.
- **Se va male:** fermati e mandami il testo.

**E.6 Su app-ai: accendila (solo quando lo dice B.14)**
```bash
cd /srv/aura-bim/deploy/docker && sudo docker compose -f compose.bim.yml up -d
```
- **Esito giusto:** `Started` per `aura-bim`. Torna a B.15.
- **Se va male:** fermati e mandami il testo.
