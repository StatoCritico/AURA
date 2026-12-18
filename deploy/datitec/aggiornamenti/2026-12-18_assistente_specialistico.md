# Aggiornamento del 18/12/2026 – Assistente specialistico per argomenti e normativa regionale – istruzioni passo per passo

**Cosa contiene**
- **Atti → Assistente da esperto di un argomento**: in alto i pulsanti **Generale, Ambiente, Edilizia, Lavori
  pubblici, Prevenzione incendi, Energia, Sicurezza, Impianti**. Con un argomento l'assistente risponde dai **testi
  vigenti** delle norme del suo elenco (Normattiva, EUR-Lex, siti ufficiali), dai documenti (sentenze della Corte dei
  conti, pareri del MIT, regole tecniche del GSE, sentenze della Cassazione, documenti dei Vigili del fuoco), cita
  sempre gli estremi (atto, articolo, comma) e sotto la risposta elenca le **fonti usate**. Caselle: «Solo fonti
  normative ufficiali vigenti» (sempre attiva con un argomento), «Integra con il RAG», «Integra con ricerche su
  internet». Con «Generale» tutto resta come prima.
- **Regione**: accanto agli argomenti il menu **«Regione»** (all'inizio la regione dell'ente, **Emilia-Romagna**):
  l'assistente usa anche le leggi, i regolamenti, le delibere e i piani regionali e i **bandi FESR aperti agli enti
  pubblici**. Per ora gli elenchi regionali ci sono solo per l'Emilia-Romagna.
- **Archivi → Argomenti** (scheda nuova): gli elenchi di norme e documenti di ogni argomento (gestiti come i pacchetti
  di modelli), la **regione dell'ente**, l'ultimo **giro notturno** con **«Aggiorna ora»** e il server di
  distribuzione degli elenchi (da creare).
- **Archivi → Ricerca web** (scheda nuova): il motore di ricerca per «Integra con ricerche su internet» (nessuno,
  Brave, Tavily, Anthropic), la chiave (cifrata), i domini preferiti e la prova.
- **Server MCP «Assistente specialistico»** (come Normattiva): argomenti, regioni, fonti e bandi si consultano con
  sei strumenti MCP; si configura e si prova in **Archivi → Server MCP**; l'assistente lo usa e, se è spento, cerca
  da solo e lo avvisa.
- **Giro notturno** nel worker (dopo le 3): testi e vigenza delle norme da Normattiva, novità dai siti ufficiali
  (Corte dei conti, MIT, GSE, Cassazione, Vigili del fuoco, BURERT, Demetra, FESR, Arpae) da verificare in Archivi →
  Argomenti, bandi scaduti chiusi.

**Migrazioni:** **0096** (tabelle nuove `spec_argomenti`, `spec_fonti`, `spec_passaggi`, `spec_aggiornamenti`,
`spec_impostazioni` e i permessi delle due schede nuove) e **0097** (normativa regionale: tabelle nuove
`spec_regioni`, `spec_elenchi_regionali` e colonne nuove delle tabelle della 0096). Nessuna modifica alle tabelle
esistenti, salvo due righe nuove per gruppo in `gruppo_voci` (Admin «Usa», gli altri «Inattivo»). Si possono
rilanciare.

**0112**: una riga nuova in `server_mcp` («Assistente specialistico», interno, attivo). Servizio nuovo
`mcp-specialistica` (profilo `mcp`, nessuna porta sull'host), come quello di Normattiva.

**Elenchi:** si caricano dopo, dal browser, con lo zip **`aura-specialistica-2026.12.3.zip`** (parte C).

Provate su MySQL 8.0.46 con il database in `utf8mb4_0900_ai_ci` e le tabelle ex NocoBase in `utf8mb4_unicode_ci`, come
su datitec: tutte le migrazioni fino alla 0111, poi 0096 e 0097 due volte ciascuna, senza errori; importazione dello
zip (7 argomenti, 21 regioni, 7 elenchi dell'Emilia-Romagna) senza errori di collazione; prove dell'API sullo stesso
MySQL.

**Per l'IT:** il contenitore **worker** deve raggiungere `www.normattiva.it`, `eur-lex.europa.eu`,
`publications.europa.eu`, `www.corteconti.it`, `www.serviziocontrattipubblici.com`, `www.gse.it`,
`www.italgiure.giustizia.it`, `www.vigilfuoco.it`, `bur.regione.emilia-romagna.it`,
`demetra.regione.emilia-romagna.it`, `fesr.regione.emilia-romagna.it`, `www.arpae.it`; il contenitore **api** il
motore di ricerca scelto (`api.search.brave.com`, `api.tavily.com` o `api.anthropic.com`), solo se si configura.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male (anche una riga
`ALTRO` o `MANCA` dove non è prevista), fermati e mandami il testo che vedi.

---

## Parte A – Sul PC

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Scarica `AURA_specialistica_1812.patch` dalla chat e lasciala nella cartella **Download**.
- **Esito giusto:** il file è in `Download`.

**A.2 Entra nella cartella del progetto**
```powershell
cd $env:USERPROFILE\Documents\claude\pj\AURA
```
- **Esito giusto:** il prompt finisce con `pj\AURA>`.

**A.3 Controlla di essere su v1 senza modifiche**
```powershell
git status
```
- **Esito giusto:** `On branch v1` e nessun file modificato (i file **non tracciati**, come `cig/` o `modelli/`, non
  danno fastidio).
- **Se va male:** un altro ramo o file modificati (`modified: …`): fermati e mandami l'uscita.

**A.4 Controlla da dove partiamo**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** inizia con `672d8f4 Patrimonio → Identifica: …`.
- **Se va male:** un altro codice (per esempio `12603e4 Migrazione 0110 …`): fermati e mandamelo.

**A.5 Applica la patch**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_specialistica_1812.patch"
```
- **Esito giusto:** una riga `Applying: Assistente specialistico per argomenti, normativa regionale e server MCP`,
  senza errori.
- **Se va male:** `git am --abort` e mandami il messaggio.

**A.6 Controlla i commit**
```powershell
git --no-pager log --oneline -3
```
- **Esito giusto:** in alto `… Assistente specialistico per argomenti, normativa regionale e server MCP`, sotto
  `672d8f4 Patrimonio → Identifica: …`.

**A.7 Pubblica**
```powershell
git push
```
- **Esito giusto:** l'ultima riga contiene `v1 -> v1`.
- **Se va male:** `rejected`: fermati e mandami il messaggio (non usare `--force`).

---

## Parte B – Su datitec: migrazioni, immagini, riavvio

Tutti i passi in **SSH su datitec**, nella cartella `/srv/aura`.

**B.1 Entra nella cartella di AURA**
```bash
cd /srv/aura
```

**B.2 Annota la versione di adesso** (serve solo per tornare indietro, passo B.15)
```bash
sudo git log --oneline -1
```
- **Esito giusto:** una riga con un codice (es. `672d8f4 …`): **scrivilo da parte**.

**B.3 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `deploy/k8s/sql/0096_specialistica.sql` e
  `deploy/k8s/sql/0097_specialistica_regioni.sql`.
- **Se va male:** `HEAD scollegato` / `HEAD detached` o un conflitto: fermati e mandami l'uscita.

**B.4 Controllo prima** (sola lettura: collazione della tabella `enti`, tabelle dell'assistente, migrazione 0111)
```bash
echo "SELECT IF(s.DEFAULT_COLLATION_NAME = t.TABLE_COLLATION, 'OK', 'ALTRO') AS collazione_enti, t.TABLE_COLLATION AS enti, (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME LIKE 'spec\_%') AS tabelle_spec, IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catasto_mappa'), 'OK', 'MANCA') AS migrazione_0111 FROM information_schema.SCHEMATA s JOIN information_schema.TABLES t ON t.TABLE_SCHEMA = s.SCHEMA_NAME AND t.TABLE_NAME = 'enti' WHERE s.SCHEMA_NAME = DATABASE();" | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura'
```
- **Esito giusto:** l'avviso sulla password (da ignorare) e una riga `OK | utf8mb4_0900_ai_ci | 0 | OK`.
- **Se va male:**
  - `ALTRO` nella prima colonna: la tabella `enti` non ha la collazione del database e le chiavi esterne delle
    tabelle nuove non si creerebbero (`ERROR 3780`): fermati e mandami la riga;
  - `MANCA` nell'ultima: manca la migrazione 0111 (aggiornamento `2026-12-18_identifica.md`): fermati e dimmelo;
  - `tabelle_spec` maggiore di 0: le migrazioni sono già state eseguite (vanno bene lo stesso, si possono rilanciare):
    dimmelo e prosegui.

**B.5 Esegui la migrazione 0096**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0096_specialistica.sql && echo "ok 0096"
```
- **Esito giusto:** l'avviso sulla password, una tabellina `Tables_in_aura (spec_%)` con 5 righe
  (`spec_aggiornamenti`, `spec_argomenti`, `spec_fonti`, `spec_impostazioni`, `spec_passaggi`), poi `ok 0096`.
- **Se va male:** `ERROR 3780` o `ERROR 1267` (collazioni) o un altro errore: fermati e mandami il messaggio (la
  migrazione si può rilanciare).

**B.6 Esegui la migrazione 0097**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0097_specialistica_regioni.sql && echo "ok 0097"
```
- **Esito giusto:** l'avviso sulla password, una tabellina con la riga `regione | varchar(40) | NO`, poi `ok 0097`.
- **Se va male:** fermati e mandami il messaggio (la migrazione si può rilanciare).

**B.7 Controllo dopo** (sola lettura: tabelle nuove con la collazione di `enti` e permessi delle schede nuove)
```bash
echo "SELECT TABLE_NAME AS tabella, IF(TABLE_COLLATION = (SELECT TABLE_COLLATION FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti'), 'OK', 'ALTRO') AS collazione FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME LIKE 'spec\_%' ORDER BY 1; SELECT voce, SUM(permesso = 'usa') AS usa, SUM(permesso = 'inattivo') AS inattivo FROM gruppo_voci WHERE voce IN ('archivi.argomenti', 'archivi.ricerca_web') GROUP BY voce ORDER BY voce;" | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura'
```
- **Esito giusto:** 7 righe `spec_…` tutte con `OK` (`spec_aggiornamenti`, `spec_argomenti`, `spec_elenchi_regionali`,
  `spec_fonti`, `spec_impostazioni`, `spec_passaggi`, `spec_regioni`); poi `archivi.argomenti` e
  `archivi.ricerca_web` con `usa` = 1 (il gruppo Admin) e `inattivo` = il numero degli altri gruppi.
- **Se va male:** meno di 7 righe o un `ALTRO`: fermati e mandami l'uscita.

**B.8a Esegui la migrazione 0112**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0112_server_mcp_specialistica.sql && echo "ok 0112"
```
- **Esito giusto:** solo `ok 0112` (la migrazione aggiunge una riga e non stampa tabelle).
- **Se va male:** mandami il messaggio (la migrazione si può rilanciare: non tocca una voce già configurata).

**B.8b Controlla la voce**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -t aura -e "SELECT codice, url, attivo, esterno FROM server_mcp WHERE codice = '\''specialistica'\''"'
```
- **Esito giusto:** una riga `specialistica | http://mcp-specialistica:8000/mcp | 1 | 0`.

**B.9 Ricostruisci le immagini di frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` (o `naming to …`) per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.10 Ricostruisci l'immagine di normattiva-sync** (legge anche le URN nuove dei decreti ministeriali)
```bash
sudo docker compose --profile job build normattiva-sync
```
- **Esito giusto:** `Built` senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe (AURA funziona lo stesso: prosegui).

**B.11 Riavvia i servizi con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** righe `Recreated` / `Started` per frontend, api e worker.

**B.12 Aspetta due minuti, poi controlla che siano accesi**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`.
- **Se va male:** vai al passo B.14.

**B.13 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`. Prosegui con la parte C.
- **Se va male:** vai al passo B.14.

**B.13a–B.13d – Server MCP dell'assistente specialistico** (servizio nuovo `mcp-specialistica`, come quello di Normattiva)

**B.13a Costruisci l'immagine del server** (qualche minuto)
```bash
sudo docker compose --profile mcp build mcp-specialistica
```
- **Esito giusto:** `Built` (o `naming to docker.io/library/aura-mcp-specialistica`), senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe (`sudo docker compose --profile mcp build mcp-specialistica 2>&1 | tail -30`).

**B.13b Avvialo**
```bash
sudo docker compose --profile mcp up -d mcp-specialistica
```
- **Esito giusto:** `Container aura-mcp-specialistica Started`. Gli altri contenitori non cambiano (se compare anche
  `aura-mcp-normattiva-adellorto`, era già nel profilo `mcp`: va bene).

**B.13c Controlla che sia acceso** (aspetta un minuto)
```bash
sudo docker compose --profile mcp ps mcp-specialistica --format '{{.Name}} {{.Status}}'
sudo docker compose --profile mcp logs --tail 20 mcp-specialistica
```
- **Esito giusto:** `aura-mcp-specialistica Up … (healthy)`; nel log nessun `ERROR`/`Traceback`.
- **Se va male:** mandami le due uscite.

**B.13d Prova dal contenitore api** (rete interna; l'immagine dell'API non ha `curl`, si usa Python)
```bash
sudo docker compose exec -T api python -c "
import json, urllib.request as u
def rpc(m, p=None):
    r = u.Request('http://mcp-specialistica:8000/mcp', json.dumps({'jsonrpc':'2.0','id':1,'method':m,'params':p or {}}).encode(), {'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
    return json.load(u.urlopen(r, timeout=20))['result']
print('pronto:', u.urlopen('http://mcp-specialistica:8000/ready', timeout=10).read().decode())
print('strumenti:', [t['name'] for t in rpc('tools/list')['tools']])
r = rpc('tools/call', {'name':'elenca_argomenti','arguments':{}})
print('errore:' if r['isError'] else 'argomenti:', r['structuredContent'].get('errore') or [(a['codice'], a['fonti']['norme']) for a in r['structuredContent']['argomenti']])
"
```
- **Esito giusto:** tre righe: `pronto: {"status": "ok", "ente": "ausl"}`, `strumenti: ['elenca_argomenti',
  'elenca_regioni', 'cerca_fonti', 'fonti_argomento', 'testo_fonte', 'bandi_aperti']`, `argomenti: [('ambiente', …),
  ('edilizia', …), …]` (i numeri sono le norme di ogni argomento; `[]` se il pacchetto degli elenchi non è ancora
  importato).
- **Se va male:** `Name or service not known` / `Connection refused` = il contenitore non è acceso (B.13b-B.13c);
  `HTTP Error 401` = nel `.env` c'è `SPECIALISTICA_MCP_CHIAVE` (vedi «Chiave del server MCP» in fondo); `pronto: … 503` o `errore: …` = mandami la
  riga (es. tabelle `spec_*` mancanti: passi B.5-B.6).

**B.14 (solo se B.12 o B.13 vanno male) Salva i messaggi**
```bash
sudo docker compose logs --tail 300 api worker frontend > ~/aura_1812_specialistica.log; grep -n -i "error\|traceback\|exception" ~/aura_1812_specialistica.log | tail -40
```
- Mandami l'uscita, poi fai il passo B.15.

**B.15 (solo dopo B.14) Torna alla versione di prima**
Un comando alla volta, con il codice annotato al passo B.2 al posto di `CODICE`:
1. `sudo git checkout CODICE` → `HEAD is now at CODICE …`
2. `sudo docker compose build frontend api worker` → `Built`
3. `sudo docker compose up -d` → `Recreated` / `Started`
4. `curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready` → `200`

5. `sudo docker compose --profile mcp stop mcp-specialistica`

Le tabelle delle migrazioni 0096 e 0097 e la riga della 0112 restano: la versione di prima non le usa e funziona lo stesso. Poi
`sudo git checkout v1` solo quando ti mando la correzione.

---

## Parte C – Nel browser: prove

Apri **https://aura.auslromagna.it** come **amministratore** e ricarica con **Ctrl+F5**. Prima salva sul PC lo zip
**`aura-specialistica-2026.12.3.zip`** che ti mando in chat.

**C.1 Le schede nuove ci sono**
Apri **Archivi**.
- **Esito giusto:** ci sono le schede **Argomenti** e **Ricerca web**. In **Amministrazione → Gruppi** le voci
  «Archivi → Argomenti» e «Archivi → Ricerca web» sono «Usa» per Admin e «Inattivo» per gli altri gruppi (dai «Usa» o
  «Mostra» a chi deve gestire gli elenchi).
- **Se va male:** le schede mancano: mandami cosa vedi (forse il frontend non è stato ricostruito).

**C.2 Carica gli elenchi**
In **Archivi → Pacchetti** premi **Carica un pacchetto (.zip)** e scegli `aura-specialistica-2026.12.3.zip`.
- **Esito giusto:** l'analisi «Elenchi dell'assistente specialistico AURA 2026.12.3» con **15 voci «Nuovo»**: 7
  «Argomento» (Ambiente, Edilizia, Lavori pubblici, Prevenzione incendi, Energia, Sicurezza, Impianti), 7 «Elenco
  regionale» (Emilia-Romagna) e 1 «Regioni».
- **Se va male:** mandami il messaggio (per esempio un elenco di errori del pacchetto).

**C.3 Importa**
Premi **Importa**.
- **Esito giusto:** la finestra «Importato: …» con **15 applicati** e nessun errore; il pacchetto compare in
  «Pacchetti caricati».
- **Se va male:** mandami il testo della finestra (soprattutto righe con `1267` o `3780`).

**C.4 Fonti per argomento**
In **Archivi → Argomenti**, sottoscheda **Fonti per argomento**, scegli **Energia**.
- **Esito giusto:** i 7 argomenti con i conteggi; per Energia la tabella delle fonti (es. `L. 9 gennaio 1991, n. 10`,
  `D.P.R. 26 agosto 1993, n. 412`) con le colonne ambito (nazionale, UE, regionale) e regione; filtrando l'ambito
  «regionale» compaiono le norme dell'Emilia-Romagna. Scegliendo **Prevenzione incendi** compaiono il Codice di
  prevenzione incendi e le RTV.
- **Se va male:** tabella vuota o messaggio di errore: mandami il messaggio.

**C.5 Regione dell'ente**
Nella sottoscheda **Aggiornamento e distribuzione**, riquadro **Regione dell'ente**: controlla che sia scelta
**Emilia-Romagna** e premi **Salva la regione**.
- **Esito giusto:** il messaggio «Regione dell'ente salvata».
- **Se va male:** «Regioni non disponibili…» o un errore: mandami il testo.

**C.6 Aggiorna ora** (il primo giro scarica da Normattiva tutti gli articoli: può durare **alcune ore**)
Nella stessa sottoscheda premi **Aggiorna ora**.
- **Esito giusto:** subito «Giro in corso, iniziato il …»; a giro finito (premi **Ricarica** ogni tanto, anche il
  giorno dopo) «Ultimo giro: … · OK» oppure «· Parziale» con i **Dettagli per argomento e raccoglitore**. «Parziale»
  va bene se l'errore è di un raccoglitore (siti che rifiutano le richieste automatiche, es. Corte dei conti o GSE).
- **Se va male:** «Errore», oppure «Parziale» con errori su Normattiva per molte norme: apri i dettagli e mandami il
  testo.

**C.7 Ricerca web** (facoltativa: solo se l'ente ha la chiave di un motore)
In **Archivi → Ricerca web**, riquadro **Motore di ricerca**, scegli il motore, scrivi la chiave e premi **Salva**;
nel riquadro **Domini preferiti** premi **Aggiungi i consigliati** e **Salva**; nel riquadro **Prova** scrivi
`obblighi di formazione antincendio negli ospedali` e premi **Prova**.
- **Esito giusto:** «Domanda inviata (pseudonimizzata): …» e un elenco di risultati con titolo e indirizzo. Senza
  chiave lascia «nessuno»: nell'assistente la casella «Integra con ricerche su internet» resta spenta.
- **Se va male:** «Prova non riuscita: …»: mandami il testo.

**C.8 Assistente con un argomento** (meglio dopo la fine del giro di C.6: prima l'indice è vuoto o incompleto)
In **Atti → Assistente** premi **Energia**.
- **Esito giusto:** accanto agli argomenti il menu **Regione** con **Emilia-Romagna**; le caselle «Solo fonti
  normative ufficiali vigenti» (accesa e bloccata), «Integra con il RAG», «Integra con ricerche su internet» (spenta
  se il motore non c'è); sotto il testo con il numero di norme vigenti, norme regionali e documenti di Energia.

**C.9 Una domanda**
Scrivi `Quali requisiti di prestazione energetica valgono per la ristrutturazione importante di un edificio pubblico
in Emilia-Romagna?` e invia.
- **Esito giusto:** una risposta che cita gli estremi (atto, articolo, comma, es. `[N1]`) e sotto **Fonti usate (n):
  … norme …** con almeno una «regionale»; aprendo l'elenco ogni fonte ha estremi, riferimento e collegamento.
- **Se va male:** nessuna fonte usata o un messaggio di errore: mandami il testo (e dimmi se il giro di C.6 era
  finito).

**C.10 Prevenzione incendi e «Generale»**
Premi **Prevenzione incendi** e chiedi `Quale RTV del Codice di prevenzione incendi si applica alle strutture
sanitarie?`; poi premi **Generale** e fai una domanda qualsiasi.
- **Esito giusto:** con Prevenzione incendi la risposta cita la RTV V.11 (strutture sanitarie, D.M. 29 marzo 2021)
  tra le fonti usate; con «Generale» il menu Regione sparisce, «Solo fonti normative ufficiali vigenti» si spegne e
  l'assistente risponde come prima, senza «Fonti usate» dagli elenchi.

**C.11 Archivi → Server MCP: Assistente specialistico** (Ctrl+F5 su https://aura.auslromagna.it)
Apri la sottoscheda **Assistente specialistico** (icona del cappello) e premi **Prova connessione**.
- **Esito giusto:** esito OK, «aura-specialistica 1.0: 6 strumenti» e l'elenco dei sei strumenti; Attivo acceso,
  «Interno». Poi in **Atti → Assistente**, con un argomento (es. Energia), una domanda: la risposta **non** ha l'avviso
  «Server MCP dell'assistente specialistico …». Facoltativo: spegni «Attivo», rifai la domanda → compare l'avviso
  «… disattivato in Archivi → Server MCP: fonti ufficiali cercate con il recupero interno»; riaccendilo.

---

## Variabili facoltative (in `.env`, non servono)

| Variabile | Predefinita | Significato |
|---|---|---|
| `SPECIALISTICA_ORA_NOTTURNA` | `3` | ora dopo cui il worker fa il giro notturno |
| `SPECIALISTICA_RACCOGLITORI` | tutti | raccoglitori notturni attivi, separati da virgole |
| `SPECIALISTICA_PAUSA_SECONDI` | `0.3` | pausa tra le chiamate a Normattiva nel giro |
| `SPECIALISTICA_MAX_ARTICOLI` | `600` | articoli al massimo per norma scaricati da Normattiva |

Le altre (`SPECIALISTICA_PASSAGGI`, `SPECIALISTICA_QUOTA_UFFICIALI`, `SPECIALISTICA_RICERCA_WEB_TIMEOUT`,
`SPECIALISTICA_MIT_PARERE_INIZIALE`, `SPECIALISTICA_GSE_PAGINE`, `SPECIALISTICA_CASSAZIONE_URL`) sono in
`deploy/datitec/env.datitec.esempio`.

## Chiave del server MCP (facoltativa)

Solo se si vuole una chiave anche sulla rete interna:
`openssl rand -hex 24` → nel `.env` `SPECIALISTICA_MCP_CHIAVE=<valore>` (con `sudo nano .env`), poi
`sudo docker compose --profile mcp up -d mcp-specialistica`, e incolla lo stesso valore nel campo **Chiave API** della
scheda (intestazione `Authorization`) e premi Salva e **Prova connessione**.

## Se dopo l'aggiornamento qualcosa non va

Le migrazioni 0096 e 0097 creano solo tabelle nuove: con «Generale» l'assistente funziona come prima anche se gli
elenchi non sono caricati o il giro non è finito. Mandami il messaggio che vedi.
