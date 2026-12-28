# Aggiornamento del 26/12/2026 – BIM, seconda parte: tavole e stampe in PDF, lenti, matrici, automazioni, rilievi (migrazioni 0214-0219 e 0222) – istruzioni passo per passo

**Che cosa cambia**

- Scheda nuova **BIM → Tavole**: spazio carta con finestre in scala, cartigli, serie di tavole, revisioni e **stampa massiva in PDF** (fino a 1000 tavole).
- **Visualizzatore**: lenti (colori secondo regole), nuvole di punti dei rilievi, guide passo per passo.
- **Verifica progetto**: interferenze raggruppate, gruppi e matrici, «Ricontrolla», «Solo ciò che è cambiato», archivio degli IDS, controllo dei codici
  di locali e asset, controlli automatici a ogni versione nuova.
- **Modelli**: note e cronologia delle versioni, revisione e approvazione. **Segnalazioni**: assegnatario, avvisi per e-mail, bacheca, documenti (dall'archivio solo
  quelli della sede o del contratto della segnalazione), storico.
- **Chat AI**: legge anche i modelli BIM, con i permessi di chi scrive.
- **Database:** sette migrazioni. Tabelle nuove, cinque colonne nuove nelle tabelle BIM, un indice, quattro trigger che proteggono il registro delle
  approvazioni e le revisioni emesse. La 0221 (computo) e la 0223 (contesto 3D) sono già installate con gli aggiornamenti precedenti.
- Si ricostruiscono **api, worker, frontend e il servizio `bim`**, tutti e quattro. Nessuna riga nuova nel file `.env`.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il testo che vedi.
Le password e le chiavi non si mandano mai in chat.

---

## Parte A – La fa Claude

Controlla che v1 su GitHub sia ancora **c0f846d** (Computo), pubblica, riallinea `pj\AURA` e ti dà il codice nuovo.

---

## Parte B – Su datitec (SSH)

**B.1 Annota la versione di adesso** (serve per tornare indietro)
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** inizia con `c0f846d`. Scrivila da parte.
- **Con un altro codice:** fermati e mandami la riga. Prima vanno finite le prove del Computo (`2026-12-26_computo.md`).

**B.2 La prima parte del BIM è installata?** (solo lettura)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -N aura' <<< "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='aura' AND TABLE_NAME IN ('bim_modelli','bim_versioni','bim_segnalazioni','bim_esiti_stato');"; sudo grep -E '^BIM_URL=' .env
```
- **Esito giusto:** `4`, poi la riga `BIM_URL=` con un indirizzo. L'avviso sulla password si ignora.
- **Se l'indirizzo è** `http://bim:8080` il servizio sta su datitec: ti servirà il **percorso 2** della parte C. Se c'è il nome di app-ai, il **percorso 1**.
- **Se vedi un numero diverso da 4 o nessun indirizzo:** fermati: prima va fatta `2026-12-24_bim.md`.

**B.3 C'è spazio e memoria?**
```bash
free -h; df -h /var/lib/docker
```
- **Esito giusto:** almeno **8 GB** liberi sul disco di Docker (il worker cresce di circa 120 MB).
- **Se va male:** `sudo docker image prune -f` toglie solo le immagini senza nome; poi ripeti.

**B.4 Copia di sicurezza del database**
```bash
sudo mkdir -p /srv/aura-copie && sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers aura' | gzip | sudo tee /srv/aura-copie/aura_prima_bim2.sql.gz > /dev/null; sudo ls -lh /srv/aura-copie/aura_prima_bim2.sql.gz; sudo gzip -t /srv/aura-copie/aura_prima_bim2.sql.gz && sudo zcat /srv/aura-copie/aura_prima_bim2.sql.gz | tail -c 60
```
- **Esito giusto:** un file di qualche MB almeno e, in fondo, `-- Dump completed on …`.
- **Se manca quella riga:** la copia è a metà: ripeti.

**B.5 Scarica il codice nuovo**
```bash
sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward`; l'ultima riga inizia con il codice che ti ha dato Claude.
- **Se si ferma per** `bim/package.json`: `sudo git checkout bim/package.json bim/package-lock.json`, poi ripeti.

**B.6 Ricostruisci api e worker** (alcuni minuti; AURA intanto funziona). Lascialo finire; se cade SSH rientra e ripeti lo stesso comando.
```bash
cd /srv/aura && sudo docker compose build api worker
```
- **Esito giusto:** due righe `Built`, senza `ERROR`.
- **Se va male:** mandami le ultime righe; niente è cambiato in AURA.

**B.7 Ricostruisci il frontend, da solo** (15-25 minuti; comprende i test). Su «Compiling lib/main.dart» resta alcuni minuti senza scrivere niente: è normale.
```bash
sudo docker compose build frontend
```
- **Esito giusto:** `Built`.
- **Se si ferma con `ERROR`:** niente è cambiato in AURA. Mandami le ultime 30 righe.

**B.7a Hai acceso il server `mcp-bim`?** (facoltativo: quasi sempre no)
```bash
sudo docker compose --profile '*' ps --services | grep -x mcp-bim || echo "non c'è: vai avanti"
```
- **Se scrive** `mcp-bim`: `sudo docker compose --profile '*' build mcp-bim`, e in B.10 aggiungi `mcp-bim` in fondo al secondo comando.

Ora prepara anche il servizio `bim` con la **parte C**, passi fino a «immagine pronta»; poi torna qui a B.8.

**B.8 Ferma api e worker** (così nessuna transazione tiene ferme le migrazioni)
```bash
cd /srv/aura && sudo docker compose stop api worker
```
- **Esito giusto:** `Stopped` per tutti e due. Da qui a B.10 AURA non risponde: è normale, qualche minuto.

**B.9 Esegui le migrazioni.**
```bash
for n in 0214 0215 0216 0217 0218 0219 0222; do sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < $(ls deploy/k8s/sql/${n}_*.sql) && echo "ok $n" || { echo "FERMATI ALLA $n"; break; }; done
```
- **Esito giusto:** per ogni migrazione una tabellina con sole righe `OK`, poi `ok` e il numero, fino a `ok 0222`.
- **Se leggi** `FERMATI` o `MANCA`: non andare avanti. Riaccendi la versione di prima con `sudo docker compose start api worker` e mandami il testo. Le migrazioni si
  possono rilanciare.
- **Se dopo un minuto dice** `Lock wait timeout`: qualcuno sta usando quella tabella. Ricontrolla B.8 e rilancia.
- **Se sembra ferma** per più di un minuto: **non** premere Ctrl+C. Da una seconda finestra SSH mandami il risultato di
  `sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -t' <<< "SELECT * FROM sys.schema_table_lock_waits\G"`.

**B.10 Accendi la versione nuova del servizio `bim`** (ultimo passo della parte C), poi riavvia AURA:
```bash
cd /srv/aura && sudo docker compose --profile '*' up -d --no-deps frontend api worker
```
- **Esito giusto:** `Started` per frontend, api e worker.

**B.11 Dopo due minuti, controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && for u in api/v1/ready bim3d/index.html; do curl -s -o /dev/null -w "$u %{http_code}\n" https://aura.auslromagna.it/$u; done
```
- **Esito giusto:** tutti `Up`; in fondo due volte `200`.
- **Se va male:** `503` o `502` sulla riga `bim3d` riguarda solo il servizio `bim` (ripeti la parte C); se non risponde `api/v1/ready`, «Tornare indietro».

---

## Parte C – Il servizio `bim` (un solo percorso, quello visto in B.2)

### Percorso 1 – su app-ai

**C.1 Su datitec: prepara la cartella**
```bash
cd /srv/aura && sudo git archive --format=tar.gz -o /tmp/aura-bim.tar.gz HEAD bim deploy/docker/compose.bim.yml LICENSE NOTICE && sudo chmod 644 /tmp/aura-bim.tar.gz && ls -lh /tmp/aura-bim.tar.gz
```
- **Esito giusto:** un file di pochi MB. Non contiene chiavi né dati.

**C.2 Dal PC (PowerShell): portalo su app-ai**, un comando per volta, con i tuoi nomi al posto di quelli in maiuscolo
```powershell
scp UTENTE@NOME-DI-DATITEC:/tmp/aura-bim.tar.gz $env:TEMP\
```
```powershell
scp $env:TEMP\aura-bim.tar.gz UTENTE@NOME-DI-APP-AI:/tmp/
```
- **Esito giusto:** `100%` tutte e due le volte.

**C.3 Su app-ai: conserva l'immagine di adesso** (serve per tornare indietro)
```bash
sudo docker tag $(sudo docker inspect aura-bim --format '{{.Image}}') aura-bim:prima-bim2 && sudo docker images aura-bim
```
- **Esito giusto:** nell'elenco c'è `prima-bim2`.

**C.4 Su app-ai: sostituisci i file** (il file `.env` del servizio resta com'è)
```bash
sudo rm -rf /srv/aura-bim/bim && sudo tar -xzf /tmp/aura-bim.tar.gz -C /srv/aura-bim && sudo grep -cE '^BIM_API_KEY=[0-9a-f]{64}$' /srv/aura-bim/deploy/docker/.env
```
- **Esito giusto:** `1` (la chiave c'è ancora).

**C.5 Su app-ai: costruisci l'immagine**
```bash
cd /srv/aura-bim/deploy/docker && sudo docker compose -f compose.bim.yml build
```
- **Esito giusto:** `Built`: **immagine pronta**, torna a **B.8**.
- **Se l'errore parla di rete o di** `registry.npmjs.org`: costruiscila su datitec e copiala, come in fondo al percorso 1 di `2026-12-24_bim.md`.

**C.6 Su app-ai: accendilo** (quando lo dice B.10)
```bash
cd /srv/aura-bim/deploy/docker && sudo docker compose -f compose.bim.yml up -d
```
- **Esito giusto:** `Started` per `aura-bim`. Torna al comando di B.10.

### Percorso 2 – su datitec

**C.3 Conserva l'immagine di adesso**
```bash
sudo docker tag $(sudo docker inspect aura-bim --format '{{.Image}}') aura-bim:prima-bim2 && sudo docker images aura-bim
```
**C.5 Costruisci l'immagine**
```bash
cd /srv/aura && sudo docker compose --profile bim build bim
```
- **Esito giusto:** `Built`: **immagine pronta**, torna a **B.8**.

**C.6 Accendilo** (quando lo dice B.10)
```bash
sudo docker compose --profile bim up -d bim
```
- **Esito giusto:** `Started` per `aura-bim`. Torna al comando di B.10.

---

## Parte D – Nel browser (Ctrl+F5)

**D.1 Riconverti i modelli già caricati.** **BIM → Modelli**, apri la versione e premi **Riconverti**, un modello per volta.
- Serve perché la conversione nuova corregge gli elementi ruotati e registra dati che prima mancavano. Non fa partire controlli né e-mail.
- **Esito giusto:** torna **Pronto**. Fallo prima di giudicare le prove seguenti.

**D.2 Permessi.** **Amministrazione → Organizzazione → Gruppi**, voce BIM: la scheda **Tavole** ha per ogni gruppo il permesso di Patrimonio → Sedi. Cambialo se serve.

**D.3 Lenti.** **Visualizzatore → Colori → Lenti**, scegli «Per piano».
- **Esito giusto:** il modello si colora e compare la legenda.

**D.4 Una serie di tavole.** **Tavole → Serie → Nuova serie**, poi **Genera dai modelli** con due piani, formato A3 e scala 1:100.
- **Esito giusto:** due tavole; toccandone una si apre lo spazio carta con la pianta e il cartiglio.
- Se il disegno non ci sta AURA dice le misure: scegli un formato più grande o una scala diversa.

**D.5 La scala è giusta?** Nello spazio carta metti una quota su un muro che conosci, poi **Stampa in PDF** e stampa su carta **al 100%**, senza «adatta alla pagina».
- **Esito giusto:** a 1:100, dieci metri misurano 10 cm con il righello.
- **Se non torna:** mandami il PDF e la misura; non usare le tavole.

**D.6 Stampa massiva.** **Tavole → Stampe → Scegli e stampa**: scegli tutta la serie, un PDF unico con l'elenco degli elaborati.
- **Esito giusto:** l'avanzamento arriva in fondo e il PDF si scarica. Lascia aperta la scheda del browser: i disegni li calcola il tuo computer.

**D.6a Approvazione.** Sulla serie di prova: **Approvazione → Condividi → Manda in verifica**, scegliendo un collega avvisato prima.
- **Esito giusto:** il collega approva. Se poi sposti una quota in una tavola, AURA avverte e la serie torna in lavorazione.

**D.7 Una matrice.** **Verifica progetto → Gruppi e matrici**: due gruppi, una matrice, **Controlla tutto**.
- **Esito giusto:** ogni casella mostra i numeri. Controlla a mano qualche interferenza prima di fidarti.

**D.8 Un IDS che usavi già.** Eseguilo di nuovo dal server.
- **Attenzione:** alcune specifiche prima «superate» possono diventare «non eseguite»: prima AURA non diceva che non sapeva valutarle. Non è un errore nuovo del modello.

**D.9 Segnalazioni.** Assegnane una a un collega avvisato prima.
- **Esito giusto:** gli arriva un'e-mail. Con **Collega dall'archivio** si vedono solo le cartelle del contratto e della sede; per gli altri file c'è il caricamento. Ognuno spegne i propri avvisi dalla campana **I miei avvisi per e-mail**.

**D.10 Un rilievo** (se ne hai uno). **Modelli → Rilievi**: carica una nuvola LAS, LAZ, E57 o PLY, prima una piccola.
- **Esito giusto:** torna **Pronto** e si accende nel Visualizzatore, pannello **Rilievi**.

**D.11 Chat AI.** Con una sede scelta chiedi «quanti elementi ci sono nel modello, per classe?».
- **Esito giusto:** i numeri coincidono con quelli di **Esplora**.

---

## Tornare indietro

**Solo il BIM dà problemi:** `cd /srv/aura && sudo sed -i 's/^BIM_URL=.*/BIM_URL=/' .env && sudo docker compose up -d`. Il resto di AURA continua. Prima segnati
l'indirizzo che c'era.

**Tutta AURA dà problemi:** un comando per volta; al posto di `CODICE` quello di B.1.
```bash
cd /srv/aura && sudo git checkout CODICE
```
```bash
sudo docker compose build api worker
```
```bash
sudo docker compose build frontend
```
Il servizio `bim` di prima, percorso 1 (su app-ai):
```bash
cd /srv/aura-bim/deploy/docker && sudo env BIM_IMMAGINE=aura-bim:prima-bim2 docker compose -f compose.bim.yml up -d
```
oppure percorso 2 (su datitec):
```bash
cd /srv/aura && sudo env BIM_IMMAGINE=aura-bim:prima-bim2 docker compose --profile bim up -d bim
```
Infine su datitec:
```bash
cd /srv/aura && sudo docker compose up -d frontend api worker
```
```bash
sudo git checkout v1
```
Le tabelle nuove non danno fastidio alla versione vecchia. La copia di B.4 serve solo se i dati risultassero danneggiati: **non** ripristinarla da solo, scrivimi,
perché cancellerebbe il lavoro fatto dopo.

**Cosa mandarmi:** gli esiti di B.1, B.2, B.9 e B.11; la misura di D.5; tempo e numero di tavole di D.6; quello che non torna nel resto.
