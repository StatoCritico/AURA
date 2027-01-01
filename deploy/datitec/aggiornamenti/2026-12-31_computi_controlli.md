# Aggiornamento del 31/12/2026 (1 di 4) – Computi, controlli e dati per la gara – istruzioni passo per passo

**Che cosa cambia**

- **Contabilità → Computi e SAL**, pulsante **Controlli e gara**: prezzi contro il prezzario, passaggio a un altro prezzario, TOL per la revisione dei prezzi, categorie SOA e manodopera.
- I messaggi si leggono anche sopra una finestra aperta.

Serie di quattro aggiornamenti: questo è il primo. Si installano **uno alla volta, in ordine**: il successivo solo dopo aver provato questo.
Prime versioni, da rivedere con chi le usa. Nessuna riga nuova nel `.env`. Si ricostruiscono **api, worker e frontend**. Tempo: circa 40 minuti, di cui pochi con AURA ferma.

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
- **Esito giusto:** la riga inizia con `467cd25`.
- **Con** `e36a376`**:** manca `2026-12-31_nove_funzioni.md`. Fai prima quello, poi torna qui.
- **In ogni altro caso:** fermati e mandami la riga.

**B.2 Copia di sicurezza del database**
```bash
(set -o pipefail; sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers aura' | gzip > /srv/aura-copie/aura_prima_computi_controlli.sql.gz) && ls -lh /srv/aura-copie/aura_prima_computi_controlli.sql.gz
```
- **Esito giusto:** una riga con il file, di qualche MB almeno. L'avviso sulla password si ignora.
- **Se leggi** `No space left` **o il file non compare:** fermati e mandami il testo.

**B.3 Controlla che la copia sia intera**
```bash
gzip -t /srv/aura-copie/aura_prima_computi_controlli.sql.gz && zcat /srv/aura-copie/aura_prima_computi_controlli.sql.gz | tail -c 60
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

**B.6 Ferma il worker (lascia memoria alla compilazione; i lavori in coda aspettano)**
```bash
sudo docker compose stop worker
```
- **Esito giusto:** `Stopped`.
- **Se va male:** ripeti il comando; se non cambia, mandami il testo.

**B.7 Ricostruisci api e worker (alcuni minuti; lascialo finire)**
```bash
sudo docker compose build api worker
```
- **Esito giusto:** due righe `Built`, senza `ERROR`.
- **Se va male:** in AURA non è cambiato niente. Mandami le ultime 30 righe e fai `sudo docker compose start worker`.

**B.8 Ricostruisci il frontend, da solo (15-25 minuti, comprende i test; lascialo finire)**
```bash
sudo docker compose build frontend
```
- Durante «Compiling lib/main.dart» resta alcuni minuti senza scrivere niente: è normale.
- **Esito giusto:** `Built`, senza `ERROR`.
- **Se va male:** in AURA non è cambiato niente. Mandami le ultime 30 righe e fai `sudo docker compose start worker`.

**B.9 Ferma api (da qui AURA non risponde, un paio di minuti: è normale)**
```bash
sudo docker compose stop api
```
- **Esito giusto:** `Stopped`.
- **Se va male:** ripeti il comando; se non cambia, mandami il testo.

**B.10 Esegui la migrazione**
```bash
for f in deploy/k8s/sql/0274_computi_classificazioni.sql; do echo "== $f"; sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < "$f" || { echo "FERMATA QUI"; break; }; done
```
- **Esito giusto:** una riga `== deploy/k8s/sql/…`, con le tabelle `OK`, senza `ERROR` e senza `FERMATA QUI`.
- **Se vedi** `ERROR`, `MANCA` **o** `FERMATA QUI`: fai `sudo docker compose start api worker` e mandami il testo.
- **Se sembra ferma** da più di un minuto: **non** premere Ctrl+C. Scrivimi.

**B.11 Conta le tabelle nuove (solo lettura)**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' <<< "SELECT COUNT(*) AS tabelle FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('contab_classificazioni');"
```
- **Esito giusto:** `1`.
- **Con un numero più basso:** fai `sudo docker compose start api worker` e mandami il testo.

**B.12 Avvia la versione nuova**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Started` per frontend, api e worker.
- **Se va male:** mandami il testo e fai la parte D.

**B.13 Aggiorna i server MCP accesi (ricostruisce solo quelli accesi)**
```bash
sudo docker compose --profile mcp ps --services --status running | grep -E '^mcp-(energia|siseps|bim|acdat)$' | xargs -r sudo docker compose --profile mcp up -d --no-deps --build
```
- **Esito giusto:** `Built` e `Started` per ognuno di quelli accesi. Se non scrive niente, nessuno è acceso: va bene.
- **Se va male:** AURA funziona lo stesso. Mandami le ultime righe e prosegui.

**B.14 Dopo due minuti, controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up` e in fondo `200`.
- **Se il numero non è `200`:** aspetta un altro minuto e ripeti. Se resta diverso, fai la parte D.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Controlla i prezzi**: Contabilità → Computi e SAL, apri un file XPWE → **Controlli e gara** → **Controlla i prezzi**.
- **Esito giusto:** un esito per articolo; i totali del riepilogo sommano il totale del file.

**C.2 Altro prezzario**: **Passa a un altro prezzario**, scegli un'altra edizione → **Crea il computo nuovo**.
- **Esito giusto:** un computo nuovo con il totale dell'anteprima; il file di prima non cambia.

**C.3 TOL**: **TOL per la revisione dei prezzi** → **Conferma le proposte**, completa le altre.
- **Esito giusto:** «Somma dei pesi: 100,00%».

**C.4 Categorie**: **Categorie SOA e manodopera** → apri una categoria → **Assegna alla categoria**.
- **Esito giusto:** prevalente, scorporabili e classifiche si aggiornano.

**Cosa mandarmi:** gli esiti di B.10, B.11 e B.14, e quello che non torna nella parte C. Poi passiamo all'aggiornamento successivo.

---

## Parte D – Tornare alla versione di prima (solo se lo dice B.12 o B.14)

Le tabelle nuove restano: la versione di prima non le usa. La copia del database **non** ripristinarla da solo: scrivimi.

**D.1**
```bash
cd /srv/aura && sudo git checkout 467cd25
```
- **Esito giusto:** `HEAD is now at 467cd25`. **Se va male:** mandami il testo.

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

**D.4**
```bash
cd /srv/aura && sudo docker compose up -d
```
- **Esito giusto:** `Started`; dopo un minuto AURA si apre. Scrivimi prima di fare altro. **Se va male:** mandami il testo.
