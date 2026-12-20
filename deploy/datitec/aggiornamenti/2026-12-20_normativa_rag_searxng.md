# Aggiornamento del 20/12/2026 – Documenti dell'ente nell'archivio della normativa, giro con il battito, ricerca web con SearXNG – istruzioni passo per passo

**Cosa contiene**
- **Giro dell'assistente specialistico che non si blocca più.** Il giro rimasto «in corso» il 20/12 era morto con
  la ricostruzione del worker. Ora ogni minuto scrive la **fase** e l'ora (in Archivi → Argomenti accanto a «Giro in
  corso», per esempio «testi delle fonti: Energia 34/94»); se il worker viene fermato o ricostruito il giro torna in
  coda e riparte da solo; un giro senza segni di vita da 15 minuti si chiude e riparte una volta.
- **Documenti dell'ente per il RAG.** Nella cartella di un argomento dentro `NORMATIVA` (anche in sottocartelle
  vostre) si possono mettere documenti propri: PDF con testo, DOCX, ODT, TXT, MD, HTML (norme tecniche di cui l'ente
  ha la licenza, guide, manuali, documenti di TechnoDB...). Al giro successivo AURA li legge **senza toccarli** e
  l'assistente specialistico li usa con **«Integra con il RAG»** (non come fonti ufficiali). Compaiono nell'`INDICE.csv`
  come «Documenti dell'ente». In Atti → Assistente la casella «Integra con il RAG» si attiva anche senza
  collegamento al RAG, se l'argomento ha documenti dell'ente.
- **Ricerca su internet gratuita con SearXNG**: motore di ricerca libero in un contenitore sul server (servizio
  `searxng`, profilo `ricerca`, nessuna porta aperta, nessuna chiave esterna). In Archivi → Ricerca web la pagina
  riassume anche le altre scelte (Tavily gratuito fino a 1.000 ricerche al mese, Brave, Anthropic).
- **Crediti**: visura-api (zornade) e SearXNG citati come atti-pa in fondo ad Amministrazione, in Informazioni, nel
  README, in NOTICE e nel sito.
- **Sito** (`sito/`): Guida di Archivi (Argomenti, Ricerca web), Assistente AI, Installazione, Licenza, Novità.

**Migrazione:** **0119** (due colonne nuove di `spec_impostazioni` per l'indirizzo di SearXNG; si può rilanciare).
**Variabile nuova:** `SEARXNG_SECRET` nel `.env` (passo B.5). **Immagini da ricostruire:** frontend, api, worker,
mcp-specialistica; **servizio nuovo:** searxng.

**Ordine:** la patch va sopra la v1 attuale (`739f32d Visure: la voce risulta configurata con VISURA_URL …`).

**Per l'IT:** il contenitore `searxng` deve poter uscire in HTTPS (porta 443) verso i motori di ricerca (Google,
Bing, DuckDuckGo, Brave, Qwant, Wikipedia).

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male fermati e mandami
il testo.

---

## Parte A – Sul PC (PowerShell, cartella `pj\AURA`)

**A.1 Punto di partenza**
```powershell
cd $env:USERPROFILE\Documents\claude\pj\AURA; git status --short; git --no-pager log --oneline -1
```
- **Esito giusto:** nessun file modificato e l'ultima riga `739f32d Visure: la voce risulta configurata con VISURA_URL …`.
- **Se va male:** file modificati solo nei fine riga dopo un `git am` precedente: `git restore .` e ripeti; un altro
  codice: fermati e mandamelo.

**A.2 Applica la patch** (due commit: archivio e giro, poi SearXNG e crediti)
```powershell
git am -3 --whitespace=nowarn "..\Claude outputs\AURA_normativa_rag_searxng_2012.patch"
```
- **Esito giusto:** due righe `Applying: Archivio della normativa: documenti dell'ente per il RAG …` e
  `Applying: Ricerca web gratuita con SearXNG …`.
- **Se va male:** `git am --abort` e mandami il messaggio.

**A.3 Pubblica**
```powershell
git push
```
- **Esito giusto:** `v1 -> v1`. Il sito aura.statocritico.it si ripubblica da solo.

---

## Parte B – Su datitec (SSH, cartella `/srv/aura`)

**B.1 Annota la versione di adesso** (per tornare indietro, parte D)
```bash
cd /srv/aura && sudo git log --oneline -1
```
- **Esito giusto:** `739f32d …`: **scrivilo da parte**.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `common/specialistica/cartella.py`,
  `deploy/k8s/sql/0119_ricerca_searxng.sql` e `deploy/searxng/settings.yml`.

**B.3 Esegui la migrazione 0119**
```bash
cd /srv/aura && sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0119_ricerca_searxng.sql && echo "ok 0119"
```
- **Esito giusto:** una tabellina con `ricerca_indirizzo` e `ricerca_searxng_chiave_cifrata`, poi `ok 0119`.
- **Se va male:** mandami il messaggio (la migrazione si può rilanciare: le colonne si aggiungono solo se mancano).

**B.4 Chiave segreta di SearXNG nel `.env`** (se la riga c'è già, il comando la lascia com'è)
```bash
sudo grep -q '^SEARXNG_SECRET=.\+' .env || { K=$(openssl rand -hex 32); sudo sed -i '/^SEARXNG_SECRET=/d' .env; echo "SEARXNG_SECRET=$K" | sudo tee -a .env >/dev/null; unset K; }
```
- **Esito giusto:** nessun messaggio.
- **Se va male:** `openssl: command not found` → mandami il messaggio (si genera la chiave in un altro modo).

**B.5 Controlla che la chiave ci sia**
```bash
sudo grep -c '^SEARXNG_SECRET=.\+' .env
```
- **Esito giusto:** `1`. **Non** copiare il valore da nessuna parte.
- **Se va male:** `0` → ripeti B.4; `2` o più → mandami il numero (ci sono righe doppie da togliere).

**B.6 Ricostruisci le immagini** (alcuni minuti; se un giro dell'assistente è in corso non importa: ora riparte da solo)
```bash
sudo docker compose build frontend api worker && sudo docker compose --profile mcp build mcp-specialistica
```
- **Esito giusto:** `Built` per i quattro servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.7 Riavvia i servizi**
```bash
sudo docker compose up -d && sudo docker compose --profile mcp up -d mcp-specialistica
```
- **Esito giusto:** righe `Recreated` / `Started` per frontend, api, worker e mcp-specialistica.

**B.8 Aspetta due minuti, poi controlla**
```bash
sudo docker compose --profile mcp ps --format '{{.Name}} {{.Status}}'; curl -s -o /dev/null -w "ready %{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up` (`aura-api` e `aura-mcp-specialistica` con `(healthy)`), poi `ready 200`.
- **Se va male:** vai alla parte D.

**B.9 Avvia SearXNG** (la prima volta scarica l'immagine, circa 1-2 minuti)
```bash
sudo docker compose --profile ricerca up -d searxng
```
- **Esito giusto:** `Container aura-searxng Started` (prima, la prima volta, le righe del download `Pulled`).
- **Se va male:** `no such service: searxng` → il `git pull` non ha portato il nuovo `docker-compose.yml`: mandami
  `git --no-pager log --oneline -1`. Un altro errore → mandami il testo.

**B.10 Controlla lo stato di SearXNG** (aspetta un minuto)
```bash
sudo docker compose --profile ricerca ps searxng --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** `aura-searxng Up … (healthy)`.
- **Se va male:** `Restarting` o `(unhealthy)` → mandami l'uscita di
  `sudo docker logs --tail 30 aura-searxng`. Se dice `server.secret_key is not changed`, la chiave di B.4 non è
  arrivata al contenitore: controlla B.5 e ripeti B.9.

**B.11 Prova SearXNG dal contenitore dell'API**
```bash
sudo docker compose exec -T api python -c "import json,urllib.request as u; o=u.build_opener(u.ProxyHandler({})); d=json.load(o.open('http://searxng:8080/search?q=prova&format=json', timeout=30)); print(len(d['results']), 'risultati'); print('motori senza risposta:', d.get('unresponsive_engines'))"
```
- **Esito giusto:** un numero maggiore di zero seguito da `risultati` (per esempio `25 risultati`); la seconda riga
  può elencare qualche motore senza risposta, va bene se i risultati ci sono.
- **Se va male:**
  - `HTTP Error 403: Forbidden` → SearXNG non ha il formato json: il file `deploy/searxng/settings.yml` non è
    quello del repository (mandami `git status --short deploy/searxng`);
  - `Name or service not known` / `Connection refused` → il contenitore non è acceso o non è sulla rete di api:
    ripeti B.10 e mandami l'uscita;
  - `0 risultati` e tutti i motori nella seconda riga (`timeout`, `SSL`…) → il server non riesce a uscire verso i
    motori di ricerca (Google, Bing, DuckDuckGo, Brave, Qwant): mandami la seconda riga, va aperto il firewall in
    uscita (HTTPS, porta 443) per il contenitore.

**B.12 (facoltativo) SearXNG sempre acceso con `docker compose up -d`**
`COMPOSE_PROFILES=…`, aggiungi `ricerca` alla fine dopo una virgola (per esempio `COMPOSE_PROFILES=visure,ricerca`);
se non ce l'ha, non serve: il contenitore riparte da solo anche dopo un riavvio del server
(`restart: unless-stopped`).
```bash
sudo grep -n '^COMPOSE_PROFILES=' .env || echo "nessuna riga COMPOSE_PROFILES: non serve fare nulla"
```
- **Esito giusto:** la riga con i profili (da modificare con `sudo nano .env`) oppure il messaggio «non serve fare
  nulla».

---

## Parte C – Nel browser (Ctrl+F5, utente amministratore)

**C.1 Ricerca web con SearXNG**
1. scegli **SearXNG (gratuito, sul server dell'ente)**;
2. nel campo **Indirizzo del server SearXNG** lascia (o scrivi) `http://searxng:8080`; la chiave del server SearXNG
   resta vuota;
3. **Salva**;
4. in **Prova** scrivi `conto termico 3.0 regole applicative` e premi **Prova**.
- **Esito giusto:** «Configurazione salvata»; la scheda Ricerca web non è più arancione; la prova mostra la domanda
  inviata e un elenco di risultati con i siti (prima quelli dei domini preferiti, per esempio `gse.it`).
- **Se va male:**
  - «L'indirizzo del server SearXNG lo imposta solo l'amministratore dell'ente» → entra con l'utente amministratore;
  - «Prova non riuscita: … HTTP 403» → vedi B.11 (formato json);
  - «non raggiungibile» o «non ha risposto entro 15 s» → ripeti B.10 e B.11 e mandami le uscite.

**C.2 Giro con la fase:** in **Archivi → Argomenti → Aggiornamento e distribuzione** premi **«Aggiorna ora»**.
- **Esito giusto:** «Giro in corso, iniziato il … · bandi» e, dopo un minuto, la fase che cambia (per esempio
  «testi delle fonti: Ambiente 12/109 (ultimo segno di vita 20/12/2026 10:31)»). Se il giro del 20/12 delle 02:17 era
  ancora in corso al passo B.7, dopo il riavvio riparte da solo: vedi la fase o «ripresa automatica».

**C.3 Documenti dell'ente** (prova facoltativa, a giro finito)
1. In Esplora risorse apri `CONTRATTI\NORMATIVA\05_Energia` e crea una cartella `Documenti ufficio` con dentro un
   PDF con testo (per esempio una guida tecnica da TechnoDB, `Energia\cogenerazione`).
2. Archivi → Argomenti → **«Aggiorna ora»** e aspetta la fine del giro.
3. Nei dettagli del giro, alla voce `archivio`, c'è `documenti_ente: letti: 1 …`; nell'`INDICE.csv` di
   `05_Energia` il file compare come «Documenti dell'ente».
4. In **Atti → Assistente** scegli **Energia**, spunta **«Integra con il RAG»** e fai una domanda sul contenuto del
   PDF.
- **Esito giusto:** nelle fonti usate compare «archivio NORMATIVA: 05_Energia/Documenti ufficio/…pdf».
- **Se va male:** `senza_testo: 1` = il PDF è una scansione senza testo (serve un PDF con testo selezionabile).

---

## Parte D – Tornare indietro (solo se serve)

**D.1** Su datitec, alla versione annotata in B.1:
```bash
cd /srv/aura && sudo git checkout <CODICE-B.1> && sudo docker compose build frontend api worker && sudo docker compose --profile mcp build mcp-specialistica && sudo docker compose up -d && sudo docker compose --profile mcp up -d mcp-specialistica && sudo docker compose --profile ricerca stop searxng
```
**D.2** Le colonne della 0119 possono restare (la versione precedente non le legge); i documenti dell'ente letti
restano tra le fonti con origine «cartella» (la versione precedente non li usa).
