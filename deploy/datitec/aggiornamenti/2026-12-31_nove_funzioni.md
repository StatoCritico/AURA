# Aggiornamento del 31/12/2026 – Nove funzioni e sette macro nuove (migrazioni 0240-0249) – istruzioni passo per passo

**Che cosa cambia**

- **Programmazione** (voce nuova): Cruscotto e Finanziamenti.
- **AURA-Home → Scadenzario**.
- **Contratti**: Garanzie e polizze, Subappalti.
- **Contabilità**: Incentivi tecnici.
- **Atti**: Tabelle, Linee guida, Relazioni (RUP, variante, parere, DOCFAP, DIP, dossier dell'immobile), Accesso agli atti; pulsante **Prima della firma** negli atti.
- Il sito e la guida sono aggiornati.

Sono **prime versioni**, da rivedere con chi segue ogni materia. Nessuna riga nuova nel `.env`. Si ricostruiscono **api, worker e frontend**. Tempo: circa 40 minuti, di cui
pochi con AURA ferma.

**Si fa dopo** `2026-12-31_macro_sedi_in_costruzione_inail.md` (macro, sedi in costruzione, INAIL).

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
- **Esito giusto:** la riga inizia con `e36a376`.
- **Con** `aaaabf3`**:** manca l'aggiornamento delle macro e INAIL. Fai prima quello, poi torna qui.
- **Con un altro codice:** fermati e mandami la riga.

**B.2 Copia di sicurezza del database**
```bash
(set -o pipefail; sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers aura' | gzip > /srv/aura-copie/aura_prima_nove_funzioni.sql.gz) && ls -lh /srv/aura-copie/aura_prima_nove_funzioni.sql.gz
```
- **Esito giusto:** una riga con il file, di qualche MB almeno. L'avviso sulla password si ignora.
- **Se leggi** `No space left` **o il file non compare:** fermati e mandami il testo.

**B.3 Controlla che la copia sia intera**
```bash
gzip -t /srv/aura-copie/aura_prima_nove_funzioni.sql.gz && zcat /srv/aura-copie/aura_prima_nove_funzioni.sql.gz | tail -c 60
```
- **Esito giusto:** `-- Dump completed on …`.
- **Se manca:** ripeti B.2; se manca ancora, fermati e mandami il testo.

**B.4 Scarica il codice nuovo**
```bash
sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward`; l'ultima riga inizia con il codice che ti ha dato Claude.
- **Se va male:** in AURA non è cambiato niente. Mandami il testo.

**B.5 Ferma il worker** (lascia memoria alla compilazione; i lavori in coda aspettano, non si perdono)
```bash
sudo docker compose stop worker
```
- **Esito giusto:** `Stopped`.
- **Se va male:** ripeti il comando; se non cambia, mandami il testo.

**B.6 Ricostruisci api e worker** (alcuni minuti; lascialo finire)
```bash
sudo docker compose build api worker
```
- **Esito giusto:** due righe `Built`, senza `ERROR`.
- **Se va male:** in AURA non è cambiato niente. Mandami le ultime 30 righe e fai `sudo docker compose start worker`.

**B.7 Ricostruisci il frontend, da solo** (15-25 minuti, comprende i test; lascialo finire)
```bash
sudo docker compose build frontend
```
- Durante «Compiling lib/main.dart» resta alcuni minuti senza scrivere niente: è normale.
- **Esito giusto:** `Built`, senza `ERROR`.
- **Se va male:** in AURA non è cambiato niente. Mandami le ultime 30 righe e fai `sudo docker compose start worker`.

**B.8 Ferma api** (da qui a B.11 AURA non risponde: è normale, un paio di minuti)
```bash
sudo docker compose stop api
```
- **Esito giusto:** `Stopped`.
- **Se va male:** ripeti il comando; se non cambia, mandami il testo.

**B.9 Esegui le dieci migrazioni** (un comando solo; si ferma da solo al primo errore)
```bash
for f in deploy/k8s/sql/024[0-9]_*.sql; do echo "== $f"; sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < "$f" || { echo "FERMATA QUI"; break; }; done
```
- **Esito giusto:** dieci righe `== deploy/k8s/sql/…`, da `0240` a `0249`, senza `ERROR` e senza `FERMATA QUI`. Le tabelle con `OK` fra una riga e l'altra sono normali.
- **Se vedi** `ERROR`, `MANCA` **o** `FERMATA QUI`: fai `sudo docker compose start api worker` e mandami il testo.
- **Se sembra ferma** da più di un minuto: **non** premere Ctrl+C. Scrivimi.

**B.10 Conta le tabelle nuove** (solo lettura)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' <<< "SELECT COUNT(*) AS tabelle FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('accesso_controinteressati', 'accesso_documenti', 'accesso_lettere', 'accesso_richieste', 'controlli_firma', 'cruscotto_impostazioni', 'finanziamenti', 'finanziamenti_documenti', 'finanziamenti_fatture', 'finanziamenti_riparto', 'finanziamenti_scadenze', 'garanzie', 'garanzie_esami', 'incentivi_aliquote', 'incentivi_fondi', 'incentivi_funzioni', 'incentivi_incarichi', 'incentivi_limiti', 'incentivi_liquidazioni', 'incentivi_persone', 'incentivi_regolamenti', 'incentivi_riduzioni', 'linee_guida', 'linee_guida_revisioni', 'linee_guida_versioni', 'relazioni_guidate', 'relazioni_versioni', 'scadenzario_impostazioni', 'scadenzario_libere', 'scadenzario_seguiti', 'subappalti', 'subappalti_documenti', 'subappalti_tipi_documento', 'tabelle_estrazione', 'tabelle_estrazione_celle', 'tabelle_estrazione_modelli', 'tabelle_estrazione_righe');"
```
- **Esito giusto:** `37`.
- **Con un numero più basso:** fai `sudo docker compose start api worker` e mandami il testo.

**B.11 Avvia la versione nuova**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Started` per frontend, api e worker.
- **Se va male:** mandami il testo e fai la parte D.

**B.12 Aggiorna i server MCP accesi** (usano lo stesso codice; ricostruisce solo quelli accesi)
```bash
sudo docker compose --profile mcp ps --services --status running | grep -E '^mcp-(energia|siseps|bim|acdat)$' | xargs -r sudo docker compose --profile mcp up -d --no-deps --build
```
- **Esito giusto:** `Built` e `Started` per ognuno di quelli accesi. Se non scrive niente, nessuno dei quattro è acceso: va bene.
- **Se va male:** AURA funziona lo stesso. Mandami le ultime righe e prosegui.

**B.13 Dopo due minuti, controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up` e in fondo `200`.
- **Se il numero non è `200`:** aspetta un altro minuto e ripeti. Se resta diverso, fai la parte D.

---

## Parte C – Nel browser (Ctrl+F5)

Entra come amministratore.

**C.1 Modelli dei subappalti**: Amministrazione → Pacchetti → importa `aura_subappalti-modelli-2026.12-1.zip` (in Download) e conferma.
- **Esito giusto:** tre modelli nuovi: richiesta di integrazione, autorizzazione, diniego.

**C.2 Permessi**: Amministrazione → Organizzazione → Gruppi, gruppo **RUP**.
- **Esito giusto:** ci sono la voce **Programmazione** e le schede nuove. **Incentivi tecnici** è **Inattivo**. Cambia i permessi solo se vuoi.

**C.3 Cruscotto**: Programmazione → Cruscotto.
- **Esito giusto:** l'elenco dei contratti con tre semafori. Molti «non valutabile» sono normali: mancano i dati.

**C.4 Scadenzario**: AURA-Home → Scadenzario.
- **Esito giusto:** le scadenze che oggi vedi nelle varie pagine. Se in alto c'è scritto che un modulo manca, mandami il nome.

**C.5 Garanzie**: Contratti → Garanzie e polizze → **Esame delle polizze**, carica una polizza vera e scegli il contratto.
- **Esito giusto:** dopo qualche minuto l'elenco dei punti in verde, giallo o rosso; con un clic la frase e la pagina.

**C.6 Relazione del RUP**: Atti → Relazioni → **Nuova relazione**, tipo **Relazione del RUP**, scegli un contratto che conosci bene.
- **Esito giusto:** AURA fa le domande e scrive una sezione per volta. Leggila: è la prima prova con il modello vero.

**C.7 Prima della firma**: Atti → I miei atti, apri un atto di prova e premi **Prima della firma**.
- **Esito giusto:** l'esito e l'elenco dei controlli, con quelli che non si sono potuti fare.

**Cosa mandarmi:** esiti di B.9, B.10, B.13 e quello che non torna in C.1-C.7.

---

## Parte D – Tornare alla versione di prima (solo se lo dice B.11 o B.13)

Le tabelle nuove restano: la versione di prima non le usa.

**D.1**
```bash
cd /srv/aura && sudo git checkout e36a376
```
- **Esito giusto:** `HEAD is now at e36a376`. **Se va male:** fermati e mandami il testo.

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
- **Esito giusto:** `Started`; dopo un minuto AURA si apre. Scrivimi prima di fare altro.
