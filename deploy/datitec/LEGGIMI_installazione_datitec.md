# AURA – installazione di prova su datitec

> **Documento storico (29/11/2026).** Racconta la prima installazione, quando i dati stavano in un altro programma. Dal 25/12/2026 quel programma non
> c'entra più con AURA: i suoi script sono stati tolti dal repository e la variabile `ENTE_DATI` sostituisce quella vecchia. Per installare o aggiornare
> AURA si seguono la pagina Installazione del sito e `deploy/datitec/aggiornamenti/`.

*29 novembre 2026. Codice: https://github.com/StatoCritico/AURA, ramo `v1` (AGPL-3.0, fork di atti-pa della Provincia di Lucca). Server: datitec (<server>, <IP del server>).*

Scopo: **vedere AURA funzionare sui dati veri di NocoBase** (patrimonio, contratti, codici degli appalti) con l'accesso degli utenti locali. Non è ancora l'uso vero: niente Active Directory né Keycloak, nessun indirizzo `ai-` (si apre dal PC con un tunnel SSH).

| Scelta | Perché |
|---|---|
| Su **datitec**, cartella `/srv/aura`, progetto Docker `aura`, contenitori `aura-*` | accanto a NocoBase, che è la fonte dei dati; si toglie con un comando (parte J) |
| Database **`aura` nel MySQL di NocoBase** (`nocobase-mysql-1`, porta 3307) | nessun MySQL in più; AURA legge e scrive le tabelle di `nocobase` solo con i permessi di `permessi_nocobase.sql` (niente DELETE, niente modifiche della struttura) |
| App e API **solo su 127.0.0.1** (18410, 18411) | nessuna porta nuova verso la rete, nessuna richiesta all'IT; dal PC si apre con `ssh -L` (parte H) |
| **Mistral** (`risposte`) e **bge-m3** (`embedding`) **tramite LiteLLM di app-ai**, chiave `aura-prova` | come atti-pa e il portale Aura: nessun dato esce dall'ente |
| Immagini **costruite su datitec** dal codice di GitHub | il repository è pubblico; datitec esce su Internet dal 4/11 (D107) |
| Password e chiavi nel `.env` (permessi 600) | è una prova: in esercizio vanno in OpenBao (`stack-pa/aura-atti`) |

**Regole per la prova:** AURA scrive davvero nelle tabelle di NocoBase (sedi, contratti, operatori…) con `origine='aura'`: nella prova **non modificare né creare** sedi e contratti veri, guarda soltanto. Le copie notturne con Bitrix24 non vengono toccate.

**Nota sul nome:** il portale web del patrimonio installato su app-ai si chiama anch'esso **Aura** (D109, alias `ai-aura`). Questa è **AURA – atti e automazione** (fork di atti-pa): per ora restano due applicazioni distinte; il nome e l'eventuale unione sono da decidere.

Tempo: circa 1 ora e mezza (la costruzione delle immagini da sola richiede 20-40 minuti). Le parti A e H dal PC, le altre in SSH su datitec.

---

## Parte A — Chiave LiteLLM (browser, 5 minuti)

1. Apri `https://ai-gateway.ente.example/ui` ed entra con utente e password di amministrazione (OpenBao, `stack-pa/litellm`, campi `ui_username` e `ui_password`).
2. **Virtual Keys** → **+ Create New Key**: Key Name `aura-prova`; Models `risposte` **e** `embedding`; Rate limits **RPM 30**.
3. **Create Key**. Copia la chiave (`sk-…`) nel gestore delle password come «LiteLLM – aura-prova».

**Esito giusto:** la chiave compare tra le Virtual Keys con i due modelli.

---

## Parte B — Controlli su datitec (10 minuti)

Collegati: `ssh <utente>@<server>`, poi un blocco alla volta.

**B.1 Memoria e disco**
```bash
free -h | head -2
df -h /var/lib/docker /srv | tail -n +2
```
**Esito giusto:** `available` almeno **4 GB**; su `/var/lib/docker` almeno **15 GB** liberi (immagini di AURA circa 5 GB, più lo spazio per costruirle). Altrimenti **fermati** e mandami le uscite.

**B.2 Porte libere e MySQL di NocoBase**
```bash
sudo ss -ltn | grep -E ':1841[01] ' || echo "porte 18410-18411 libere"
sudo docker port nocobase-mysql-1
sudo docker ps --format '{{.Names}}' | grep -E '^aura-' || echo "nessun contenitore aura-"
```
**Esito giusto:** `porte 18410-18411 libere`; una riga del tipo `3306/tcp -> 0.0.0.0:3307`; `nessun contenitore aura-`.

**B.3 Docker Compose**
```bash
sudo docker compose version
```
**Esito giusto:** versione **2.24 o successiva**.

**B.4 LiteLLM da datitec** (la chiave non compare mentre la incolli)
```bash
read -rs -p "Chiave LiteLLM aura-prova: " K; echo
curl -s -o /dev/null -w 'ai-gateway: %{http_code}\n' -H "Authorization: Bearer $K" https://ai-gateway.ente.example/v1/models
curl -s -o /dev/null -w 'porta 4000: %{http_code}\n' -H "Authorization: Bearer $K" --max-time 5 http://<IP del gateway IA>:4000/v1/models
unset K
```
**Esito giusto:** almeno uno dei due dà **`200`**. Annota quale: è il `LLM_BASE_URL` del passo D.2. Se entrambi danno `000` o `403`, fermati e mandami le due righe (va aperto l'accesso a LiteLLM da datitec).

**B.5 Uscita verso GitHub, PyPI e Docker Hub**
```bash
for u in https://github.com https://pypi.org/simple/ https://registry-1.docker.io/v2/; do curl -s -o /dev/null -w "$u %{http_code}\n" --max-time 10 $u; done
```
**Esito giusto:** tre codici diversi da `000` (per Docker Hub di solito `401`).

**B.6 Relay di posta da datitec** (AURA manda gli avvisi con `smtp.ente.example`, porta 465, SSL, **con autenticazione** della casella `aura@ente.example`: senza, il relay risponde `554 5.7.1 Access denied`, provato il 30/11 da datitec e app-ai)
```bash
echo QUIT | timeout 10 openssl s_client -connect smtp.ente.example:465 -brief 2>&1 | grep -E "CONNECTION|Verification|220|error" | head -5
```
**Esito giusto:** `CONNECTION ESTABLISHED`, `Verification: OK` e una riga `220 ...` del server di posta. Se la connessione non si apre, il relay non è ancora raggiungibile da datitec (punto 3 della mail all'IT); se `Verification` non è OK, mandami le righe (il certificato del relay deve essere riconosciuto dai contenitori di AURA). Esito del 30/11: connessione e certificato OK, invio con autenticazione riuscito.

---

## Parte C — Codice (5 minuti)

```bash
sudo git clone --branch v1 https://github.com/StatoCritico/AURA /srv/aura
git config --global --add safe.directory /srv/aura   # la cartella è di root: git la legge anche col tuo utente
cd /srv/aura && git log --oneline -1 && ls deploy/datitec
ls deploy/k8s/sql/0*.sql | wc -l
```
**Esito giusto:** l'ultimo commit di `v1`; in `deploy/datitec` i file `10_migrazione_v10_immobili_reddito.sql`, `LEGGIMI_installazione_datitec.md`, `crea_database_aura.sql`, `env.datitec.esempio`, `permessi_nocobase.sql`, `registra_aura_v10.py`, `inventario_nocobase.sh` e la cartella `fusione`; il numero **`32`** (file dello schema di AURA).

---

## Parte D — Configurazione (10 minuti)

**D.1 Password e chiavi interne** (generate a caso):
```bash
cd /srv/aura
sudo cp deploy/datitec/env.datitec.esempio .env && sudo chmod 600 .env
for v in JWT_SECRET CHIAVE_CIFRATURA RABBITMQ_PASSWORD RABBITMQ_COOKIE; do
  sudo sed -i "s|^$v=.*|$v=$(openssl rand -hex 32)|" .env
done
PI="Prova-$(openssl rand -hex 8)"; sudo sed -i "s|^PASSWORD_INIZIALE=.*|PASSWORD_INIZIALE=$PI|" .env
PM="$(openssl rand -hex 24)"; sudo sed -i "s|SEGRETO_MYSQL_AURA|$PM|g" .env
echo "Password iniziale di admin: $PI"; echo "Password MySQL di aura: $PM"; unset PI PM
```
**Esito giusto:** due righe con le password. **Copiale nel gestore delle password** («AURA prova – admin» e «AURA – MySQL aura»): la seconda serve alla parte E.

**D.2 LiteLLM** (`LLM_BASE_URL` = quello che ha dato `200` al passo B.4):
```bash
read -rs -p "Chiave LiteLLM aura-prova: " K; echo
sudo sed -i "s|^LLM_API_KEY=.*|LLM_API_KEY=$K|; s|^EMBEDDING_API_KEY=.*|EMBEDDING_API_KEY=$K|" .env; unset K
# solo se al passo B.4 ha risposto la porta 4000:
# sudo sed -i "s|https://ai-gateway.ente.example/v1|http://<IP del gateway IA>:4000/v1|g" .env
sudo grep -c -E '^(JWT_SECRET|CHIAVE_CIFRATURA|RABBITMQ_PASSWORD|RABBITMQ_COOKIE|PASSWORD_INIZIALE|LLM_API_KEY|EMBEDDING_API_KEY)=.+' .env
sudo grep -E '^(COMPOSE_FILE|COMPOSE_PROJECT_NAME|NOCOBASE_ENTE|LLM_BASE_URL|LLM_MODEL|EMBEDDING_MODEL|COOKIE_SECURE)=' .env
```
**Esito giusto:** prima **`7`**, poi le righe con `docker-compose.yml:deploy/docker/compose.datitec.yml`, `aura`, `ausl`, l'indirizzo di LiteLLM, `risposte`, `embedding`, `false`.

**D.3 Controllo della configurazione Docker** (non avvia niente):
```bash
sudo docker compose config --services | sort | tr '\n' ' '; echo
sudo docker compose config | grep -E 'sviluppo|host_ip|published' | sort | uniq -c
```
**Esito giusto:** `api converter converter-consumatore frontend normattiva-sync rabbitmq worker` (senza `mysql` né `phpmyadmin`; dal 20/12/2026 `normattiva-sync` parte con gli altri e aggiorna le norme ogni notte alle 03:30); nella seconda parte **nessuna** riga con `sviluppo`, e le porte pubblicate solo con `host_ip: 127.0.0.1`. Se compare un errore, mandamelo.

---

## Parte E — Database (15 minuti)

**E.1 Copia di sicurezza del database `nocobase`** (prima di qualunque modifica):
```bash
sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers nocobase' | gzip > ~/nocobase_prima_aura_$(date +%F).sql.gz
ls -lh ~/nocobase_prima_aura_*.sql.gz
```
**Esito giusto:** un file di qualche MB (il dump del 26/10 era 19 MB non compresso).

**E.2 Database `aura` e utente** (password MySQL di aura del passo D.1):
```bash
cd /srv/aura/deploy/datitec
read -rs -p "Password MySQL di aura: " P; echo
sed "s|SOSTITUIRE_CON_PASSWORD_GENERATA|$P|" crea_database_aura.sql | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t'
unset P
```
**Esito giusto:** una tabella con `aura | utf8mb4_unicode_ci` e le GRANT con `ALL PRIVILEGES ON `aura`.*`.

**E.3 Permessi di `aura` sul database `nocobase`** (sola lettura e INSERT/UPDATE tabella per tabella, mai DELETE):
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t nocobase' < permessi_nocobase.sql
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -N -e "SHOW GRANTS FOR '"'"'aura'"'"'@'"'"'%'"'"'"' | grep -c nocobase
```
**Esito giusto:** nessun errore; un numero intorno a **30** (righe di permessi su `nocobase`). Se un GRANT dice che una tabella non esiste (es. `codici_appalti`), mandami la riga.

**E.4 Schema di AURA** (32 file, in ordine, nel database `aura`):
```bash
cd /srv/aura
for f in deploy/k8s/sql/0*.sql; do
  echo "== $f"
  sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < "$f" > /tmp/aura_sql.log 2>&1 || { tail -3 /tmp/aura_sql.log; break; }
done
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -N -e "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = '"'"'aura'"'"'"'
```
**Esito giusto:** 32 righe `== deploy/k8s/sql/…` senza messaggi di errore dopo l'ultima (`0081_gruppi_permessi_predefiniti.sql`) e il numero di tabelle **62**. Se si ferma con un errore, mandami le ultime righe.

---

## Parte F — Immagini e avvio (30-45 minuti)

**F.1 Costruzione** (lunga: Python, LibreOffice, Chromium e Flutter):
```bash
cd /srv/aura
sudo docker compose build 2>&1 | tail -5
```
**Esito giusto:** le ultime righe con `Built` (o `naming to docker.io/library/aura-…`) per api, worker, converter, converter-consumatore, frontend; nessun `ERROR`. Se si ferma, mandami le ultime 30 righe (`sudo docker compose build 2>&1 | tail -30`).

**F.2 Avvio**
```bash
sudo docker compose up -d
sleep 30; sudo docker compose ps --format 'table {{.Name}}\t{{.Status}}'
curl -s http://127.0.0.1:18411/api/v1/health; echo
```
**Esito giusto:** sei contenitori `aura-…` in stato `Up` (rabbitmq `healthy`); la risposta dell'API è `{"status":"ok"}`. Altrimenti mandami `sudo docker compose logs --tail 40 api worker`.

**F.3 Compatibilità con lo schema di NocoBase** (sola lettura):
```bash
sudo docker compose exec api python deploy/manutenzione/verifica_schema_nocobase.py
echo "esito: $?"
```
**Esito giusto:** `esito: 0`. Le **colonne facoltative assenti** (es. `sedi.da_reddito` «v10», `contratti.esecutrice_id` «v9» se la v9 non è stata fatta) sono normali: mandami comunque l'elenco, mi dice a che punto è il database.

---

## Parte G — Ente e amministratore (5 minuti)

```bash
cd /srv/aura
sudo docker compose exec api python enti.py crea ausl "AUSL della Romagna" ausl.localhost
sudo docker compose exec api python enti.py elenco
```
**Esito giusto:** l'ente `ausl` con il dominio `ausl.localhost` (quello del tunnel: AURA riconosce l'ente dal nome nella barra degli indirizzi, che deve contenere un punto; i browser mandano da soli `*.localhost` al PC) e tutti i moduli (redazione, trasparenza, anticorruzione, performance, assistente). Il codice **deve** essere `ausl`, come `NOCOBASE_ENTE`: solo quell'ente vede i dati di NocoBase.

---

## Parte H — Primo accesso dal PC (10 minuti)

1. Sul PC, in PowerShell (la finestra resta aperta finché usi AURA):
   ```powershell
   ssh -N -L 18410:127.0.0.1:18410 <utente>@<server>
   ```
2. Nel browser: **`http://ausl.localhost:18410`** (non `localhost` da solo: AURA non saprebbe di quale ente si tratta). Entra con `admin` e la password iniziale del passo D.1; AURA chiede subito di cambiarla (nuova password nel gestore come «AURA prova – admin»).
3. Prove, guardando senza modificare:
   - **H.1 Patrimonio → Sedi:** compaiono le sedi di NocoBase (313 edifici, 47 terreni); **Immobili da reddito** è vuoto finché non si fa la v10 (parte I).
   - **H.2 Contratti:** compaiono i contratti (affidamenti, servizi professionali; accordi quadro e applicativi se la v9 e l'inserimento degli AQ sono stati fatti); aprendone uno, il codice degli appalti (es. `D36C`) è quello della tabella di NocoBase.
   - **H.3 Atti → Fasi:** **39** fasi, con `10_AccessoAtti` e `46_Subaffidamenti`.
   - **H.4 Assistente:** una domanda qualsiasi («Che cos'è il RUP?»): risponde Mistral (dopo 10-30 secondi).
   - **H.5 Posta in uscita** (solo se B.6 è riuscita): Amministrazione → Posta in uscita: server `smtp.ente.example`, porta `465`, sicurezza **SSL/TLS**, utente **`aura@ente.example`** e la sua password (scritta solo lì: AURA la salva cifrata e non la mostra più; dopo il cambio della password provvisoria con Morigi, va riscritta anche qui), mittente `AURA – Ufficio tecnico <aura@ente.example>`; Salva, poi «Invia un'email di prova» (vuoto = al tuo indirizzo). Senza questa configurazione AURA non manda email e non prepara avvisi.

**Esito giusto:** le prove come descritto. Mandami cosa vedi (anche schermate) e gli eventuali messaggi di errore.

---

## Parte I — NocoBase: immobili da reddito e codici degli appalti (facoltativa, 15 minuti)

Decisioni del 29/11: campo apposito per gli immobili da reddito; una sola tabella dei codici degli appalti, quella di NocoBase. Si può fare anche dopo la prova: AURA funziona comunque.

**I.1 Migrazione v10 su datitec** (copia già fatta al passo E.1):
```bash
cd /srv/aura/deploy/datitec
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t nocobase' < 10_migrazione_v10_immobili_reddito.sql
```
**Esito giusto:** una tabella con `da_reddito | tinyint(1) | YES` e `dismessa`.

**I.2 Registrazione in NocoBase** (dal PC, rete aziendale o VPN; lo script è nella cartella `AURA\deploy\datitec` del PC):
```powershell
cd "C:\Users\ingpa\Documents\claude\pj\AURA\deploy\datitec"
python registra_aura_v10.py --url https://ai-patrimonio.ente.example --utente admin@nocobase.com --prova
python registra_aura_v10.py --url https://ai-patrimonio.ente.example --utente admin@nocobase.com
```
**Esito giusto:** nella prova le righe `[PROVA]` per il campo `da_reddito`, i due campi dei codici e le cinque voci D163-D36C; poi le stesse con `[OK]`. Infine in AURA: Patrimonio → Sedi → una sede → spunta «Immobile da reddito» (in NocoBase) → compare in **Immobili da reddito**.

---

## Parte J — Fermare o togliere

- **Fermare** (i dati restano): `cd /srv/aura && sudo docker compose down`
- **Riavviare:** `cd /srv/aura && sudo docker compose up -d`
- **Aggiornare** a una nuova versione di `v1`: `cd /srv/aura && sudo git pull && sudo docker compose build && sudo docker compose up -d` (più le eventuali nuove migrazioni, che ti indico io).
- **Aggiornamento del 30/11 sera** (menu, tabelle, guida, mappa, fasi, filtro RUP, Popola da banche dati): vedi «Aggiornare» con le due migrazioni nuove, poi le prove della parte K.
- **Togliere del tutto:** solo dopo avermelo chiesto, perché cancella il database `aura` (non tocca `nocobase`).

---

## Esiti da mandarmi

| Passo | Cosa mandare |
|---|---|
| B.1-B.5 | le uscite (in particolare quale indirizzo di LiteLLM risponde) |
| D.2, D.3 | il numero `7` e l'elenco dei servizi; eventuali righe con `sviluppo` |
| E.3, E.4 | il numero di permessi e di tabelle; eventuali errori |
| F.1, F.2 | le ultime righe della costruzione e lo stato dei contenitori |
| F.3 | l'uscita completa della verifica dello schema |
| H.1-H.4 | cosa vedi nelle quattro prove |
| I (se fatta) | le righe `[OK]` dello script e la prova sull'immobile da reddito |
| N.2, N.3, N.5 (aggiornamento del 6/12) | le righe `ok` delle migrazioni, lo stato dei contenitori e cosa vedi nelle prove |
| P (prova della chiamata di funzioni) | il testo della tabella e del giudizio e il file `prova_chiamata_funzioni.json` |


## Parte K — Aggiornamento del 30/11 sera (15-20 minuti)

**K.1 Codice e migrazioni nuove** (le 0064-0066 sono già fatte; si applicano solo `0067` e `0079`, rilanciabili):
```bash
cd /srv/aura && sudo git pull && git log --oneline -1
for f in deploy/k8s/sql/0067_popola_banche_dati.sql deploy/k8s/sql/0079_server_mcp_normattiva_unico.sql; do
  echo "== $f"
  sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < "$f"
done
```
**Esito giusto:** le due righe `== …` senza errori.

**K.2 Immagini e riavvio** (5-15 minuti per la costruzione):
```bash
cd /srv/aura && sudo docker compose build frontend api worker && sudo docker compose up -d
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
**Esito giusto:** tutti i contenitori `aura-…` `Up`. Nel browser ricarica la pagina con **Ctrl+F5** (altrimenti resta la versione vecchia in cache).

**K.3 Prove**
- Menu a sinistra: AURA-Home in alto (senza la «A»), Trasparenza con Verifiche ANAC / Anticorruzione / Performance, Assistente come ultima scheda di Atti, Ricerche e feedback in Strumenti.
- Patrimonio → Sedi: una sola riga con sottomenu, filtri, «Vai a scheda» ed Elenco/Scheda singola (triangolo sotto la vista attiva); barre di scorrimento sempre visibili; selezionando una riga «Vai a scheda» la apre.
- Un solo pulsante «Guida» per pagina, subito dopo l'ultima voce: cliccandolo il cursore diventa «?», poi un clic su una voce apre la guida.
- Patrimonio → Mappa: ortofoto della Romagna; sotto i comandi la riga di diagnosi (quante sedi hanno le coordinate). Mandami il testo della riga.
- Atti → Fasi raggruppate; I miei atti con il filtro RUP.
- Archivi → Popola da banche dati → Comuni: scegli Emilia-Romagna, Anteprima (scarica l'elenco ISTAT: mandami l'esito).
- Amministrazione → Posta in uscita: server, utente `aura@ente.example`, password, Salva, email di prova.


## Parte L — AURA su https://aura.ente.example (10 minuti)

L'alias DNS `aura.ente.example` → datitec l'ha creato l'IT (30/11). Finché manca il sito in Apache, il nome mostra la pagina predefinita di Apache.

**L.1 Sito in Apache** (stesso certificato star dei siti `ai-`):
```bash
cd /srv/aura && sudo git pull
sudo cp deploy/datitec/apache/aura.conf /etc/apache2/sites-available/aura.conf
sudo a2ensite aura
sudo apache2ctl configtest && sudo systemctl reload apache2
```
**Esito giusto:** `Syntax OK` e nessun errore.

**L.2 Nome dell'ente** (AURA riconosce l'ente dal nome nella barra degli indirizzi; si tiene anche quello del tunnel):
```bash
sudo docker compose exec api python enti.py domini ausl ausl.localhost aura.ente.example
sudo docker compose exec api python enti.py elenco
```
**Esito giusto:** l'ente `ausl` con i domini `ausl.localhost, aura.ente.example`.

**L.3 Cookie solo su HTTPS:**
```bash
sudo sed -i 's/^COOKIE_SECURE=.*/COOKIE_SECURE=true/' .env && grep -n '^COOKIE_SECURE' .env
sudo docker compose up -d api
```

**L.4 Prova:** dal PC apri **https://aura.ente.example** (anche `http://` porta lì): lucchetto chiuso, pagina di accesso di AURA, accesso con il tuo utente.


## Parte M — Aggiornamento del 1/12 (gruppi, mappa, posizioni ANNCSU)

**M.1 Codice e migrazioni nuove** (`0080` permessi per scheda, `0081` permessi predefiniti: Strumenti «Usa» per tutti, Archivi e Amministrazione «Inattivo» tranne Admin; la 0081 si applica una sola volta e non cancella le scelte fatte dopo):
```bash
cd /srv/aura && sudo git pull && git log --oneline -1
for f in deploy/k8s/sql/0080_gruppi_voci_secondarie.sql deploy/k8s/sql/0081_gruppi_permessi_predefiniti.sql; do
  sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < "$f" && echo "ok $f"
done
```
**M.2 Immagini e riavvio:**
```bash
sudo docker compose build frontend api worker && sudo docker compose up -d
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
Poi nel browser **Ctrl+F5**.

**M.3 Prove**
- Amministrazione → Gruppi: gruppi in colonna, voci in riga, Espandi/Comprimi tutto; Strumenti «Usa» per tutti, Archivi e Amministrazione «Inattivo» tranne Admin.
- «Mostra»: con un utente non Admin (es. il tuo utente di rete in Visitatori) si naviga, si filtra, si aprono le schede e la Guida funziona, ma i pulsanti di modifica ed esportazione sono disattivati («Solo consultazione: permesso Mostra»).
- Patrimonio → Mappa: rotella e trascinamento, confini (casella «Confini amministrativi»), 3D con Ctrl+trascinamento.
- Archivi → Popola da banche dati → Posizioni (ANNCSU): Scarica (Emilia-Romagna, circa 30 MB), poi Anteprima; mandami quante sedi sono «civico esatto», «civico vicino», «solo via», «non trovata».
- Atti: salvataggio di un atto nella cartella CONTRATTI.


## Parte N — Aggiornamento del 6/12 (riservatezza, sicurezza, stato dei servizi, server MCP, monitoraggio normativo, cronologia) (30-45 minuti)

**Per aggiornare segui il file dedicato `deploy/datitec/aggiornamenti/2026-12-06_aggiornamento.md`**, completo e passo per passo (PC, datitec, prove, prova della chiamata di funzioni). Qui sotto resta il riassunto.

*Novità descritte nel CHANGELOG del 6/12/2026. Il file `.env` non va cambiato: le variabili nuove sono tutte facoltative e senza valore lasciano il comportamento di oggi (un solo modello, interno). Le migrazioni vanno eseguite **prima** di ricostruire le immagini: senza la `0089` normattiva-sync non riesce a salvare un articolo cambiato.*

**N.1 Codice** (SSH su datitec):
```bash
cd /srv/aura && sudo git pull && git log --oneline -1
```
**Esito giusto:** l'ultima riga è il commit dell'aggiornamento del 6/12 (te lo indico io quando pubblico). **Se va male:** mandami l'uscita.

**N.2 Migrazioni** (SSH su datitec, dalla cartella `/srv/aura`; sono tutte rieseguibili, quindi se una va in errore si può ripetere il passo dopo averla corretta):
```bash
for f in deploy/k8s/sql/0082_riservatezza.sql deploy/k8s/sql/0083_registro_uscite.sql deploy/k8s/sql/0084_server_mcp_esterno.sql deploy/k8s/sql/0087_mcp_chiavi.sql deploy/k8s/sql/0088_mcp_chiamate.sql deploy/k8s/sql/0089_avvisi_normativi.sql deploy/k8s/sql/0090_temi_sorvegliati.sql deploy/k8s/sql/0092_riservatezza_pseudonimi.sql; do
  sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < "$f" && echo "ok $f"
done
```
**Esito giusto:** otto righe `ok deploy/k8s/sql/…` (l'avviso «Using a password on the command line» si può ignorare). **Se va male:** fermati e mandami la riga dell'errore con il nome del file.

**N.3 Immagini e riavvio** (SSH su datitec):
```bash
sudo docker compose build frontend api worker && sudo docker compose --profile job build normattiva-sync && sudo docker compose up -d
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
**Esito giusto:** tutti i contenitori `Up` (api e worker `healthy` dopo un minuto). **Se va male:** `sudo docker compose logs --tail 80 api worker` e mandami l'uscita.

**N.4 Browser**: apri AURA e premi **Ctrl+F5**.

**N.5 Prove** (browser, come Admin; mandami cosa vedi):
1. **Amministrazione → Stato dei servizi**: l'elenco dei servizi con lo stato. Mandami le righe che non sono «funziona» con il loro «Cosa fare».
2. **Amministrazione → Riservatezza**: modalità «bilanciata»; modelli: interno configurato, esterno «non configurato»; pseudonimizzazione attiva (senza effetto finché non c'è un modello esterno); nella prova del riconoscitore incolla una frase inventata con un codice fiscale di prova e controlla che venga riconosciuto. Il registro delle uscite deve essere vuoto (il gateway è interno).
3. **Archivi → Server MCP**: Normattiva risulta «Interno», gli altri «Esterno»; c'è la voce «AURA (questo server)», spenta.
4. **Archivi → Monitor convenzioni**: prova ad aggiungere `http://127.0.0.1/` → deve comparire il messaggio rosso «Indirizzo non consentito…»; non salvarla.
5. **Archivi → Aggiornamenti**: tre sottoschede (Fonti, Temi sorvegliati, I miei avvisi normativi).
6. **Contratti**: apri un contratto con cartella → sottoscheda **Cronologia**; guarda se le date e i tipi degli eventi hanno senso e mandami un esempio di evento sbagliato, se c'è.
7. **Menu utente** (in basso a sinistra): voci «Avvisi normativi» e «Chiavi per strumenti MCP».
8. Una verifica di un atto e una domanda all'assistente funzionano come prima.

**N.6 Permessi da decidere** (Amministrazione → Gruppi): con i permessi predefiniti Archivi è «Inattivo» per chi non è Admin. Per far vedere ai RUP e ai Tecnici i temi sorvegliati serve almeno «Mostra» su Archivi → Aggiornamenti: dimmi se vuoi che lo facciamo.

**N.7 Fonti esterne degli strumenti MCP (facoltativo)**: verifica che datitec raggiunga EUR-Lex e OpenGA (SSH su datitec):
```bash
cd /srv/aura && sudo docker compose exec api python deploy/manutenzione/prova_fonti_mcp.py
```
**Esito giusto:** EUR-Lex e OpenGA «raggiunti» con qualche risultato. **Se va male:** mandami l'uscita (se dice «fonte non raggiunta» probabilmente datitec non esce verso quei siti: lo chiediamo all'IT).


## Parte O — Servizio visure SISTER: credenziali e regole (facoltativa, 30 minuti più le verifiche)

*Dal 6/12/2026. Serve solo se si vuole usare Patrimonio → Visure con il servizio `visura` (vendor/visura-api), che entra nel portale SISTER dell'Agenzia delle Entrate con un'utenza dell'ente e scarica le visure al posto di una persona. Regole e motivazioni: `progettazione/aura_sicurezza.md`, parte C7.*

**Regole, da rispettare tutte:**
- **utenza dedicata**: un'utenza SISTER usata solo da questo servizio, non quella che una persona usa anche a mano; chi ne è intestatario lo sa e accetta che le consultazioni di AURA risultino a suo nome;
- **termini d'uso verificati prima**: l'accesso automatico (un programma che pilota il portale) va verificato sulla convenzione SISTER dell'ente e sulle condizioni d'uso del portale in vigore. Il README di visura-api avverte che l'automazione *potrebbe* violarle e che l'utenza è personale e non cedibile: **non è una verifica**, va fatta con chi gestisce la convenzione (ed eventualmente chiesta all'Agenzia). Finché non c'è un esito scritto, il servizio non si avvia;
- **nessuna credenziale in chat, email, ticket o nel repository**: si scrivono solo sul server, con un editor, nel file `deploy/visura/visura.env` (escluso da git), e nel gestore delle password;
- **rotazione**: password cambiata alla scadenza imposta dal portale, quando chi conosce la password cambia incarico e subito se si sospetta che sia stata vista (passo O.6).

**O.1 Verifiche preliminari (dal PC, senza comandi)**
1. Con chi gestisce la convenzione SISTER: c'è un'utenza utilizzabile solo per il servizio? Chi ne è intestatario? L'accesso automatico è ammesso dalla convenzione e dalle condizioni d'uso in vigore?
2. Scrivi l'esito (chi ha verificato, quando, su quale documento) e mandamelo: lo riporto in `progettazione/aura_sicurezza.md`.

**Esito giusto:** un'utenza dedicata e una risposta scritta che ammette l'accesso automatico. **Se va male** (risposta negativa o nessuna risposta): fermati qui; Patrimonio → Visure resta utilizzabile per archiviare e allineare le visure scaricate a mano (cartella del catasto).

**O.2 File delle credenziali** (SSH su datitec, cartella `/srv/aura`):
```bash
cd /srv/aura
sudo install -m 600 -o 1000 -g 1000 deploy/visura/visura.env.example deploy/visura/visura.env
sudo ls -l deploy/visura/visura.env
getent passwd 1000 || echo "nessun utente 1000 sul server"
git check-ignore deploy/visura/visura.env
```
**Esito giusto:** `-rw------- 1 <utente 1000> <gruppo 1000> … deploy/visura/visura.env`; poi il nome dell'utente 1000 o «nessun utente 1000 sul server»; infine il percorso `deploy/visura/visura.env` (= escluso da git). Il proprietario 1000 è l'utente `appuser` del contenitore visura, l'unico che deve leggere il file.
**Se va male:** se `getent` mostra l'account di una persona, quella persona può leggere il file: mandami il nome prima di proseguire (si valuta un utente diverso). Se `git check-ignore` non stampa nulla, **non** scrivere le credenziali e avvisami.

**O.3 Credenziali e chiave** (le credenziali le scrivi tu nell'editor, non in un comando):
```bash
sudo nano deploy/visura/visura.env      # compila SISTER_USERNAME e SISTER_PASSWORD, poi Ctrl+O, Invio, Ctrl+X
K="$(openssl rand -hex 32)"
sudo sed -i "s|^API_KEY=.*|API_KEY=$K|" deploy/visura/visura.env
sudo grep -q '^VISURA_API_KEY=' .env || echo 'VISURA_API_KEY=' | sudo tee -a .env >/dev/null
sudo sed -i "s|^VISURA_API_KEY=.*|VISURA_API_KEY=$K|" .env; unset K
sudo grep -c -E '^(SISTER_USERNAME|SISTER_PASSWORD|API_KEY)=.+' deploy/visura/visura.env
sudo stat -c '%a %u:%g' deploy/visura/visura.env
```
**Esito giusto:** `3`, poi `600 1000:1000` (nano non cambia permessi e proprietario). La chiave `API_KEY` non va copiata altrove: sta solo nei due file.
**Se va male:** un numero minore di `3` = un campo vuoto, riapri con `sudo nano`; permessi diversi: `sudo chown 1000:1000 deploy/visura/visura.env && sudo chmod 600 deploy/visura/visura.env`.

**O.4 Avvio e controlli**
```bash
sudo docker compose --profile visure build visura && sudo docker compose --profile visure up -d visura
sudo docker compose up -d api worker      # rileggono VISURA_API_KEY
sudo docker exec aura-visura ls -l /app/.env
sudo docker inspect aura-visura --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -c -E 'SISTER|API_KEY'
sudo docker exec aura-api env | grep -c -E 'SISTER_'
sleep 120; sudo docker exec aura-visura python -c "import urllib.request;print(urllib.request.urlopen('http://localhost:8000/health').read().decode())"
```
**Esito giusto:** `-rw------- 1 appuser appuser … /app/.env` (montato in sola lettura); poi `0` e `0` (le credenziali non sono nelle variabili d'ambiente di visura né dell'API); infine `{"status":"healthy","authenticated":true,…}`. In AURA, Patrimonio → Visure mostra il servizio raggiungibile e autenticato.
**Se va male:** `error while creating mount source path` o `no such file` = il file del passo O.2 manca; `Permission denied` nei log (`sudo docker compose logs --tail 50 visura`) = proprietario sbagliato (passo O.3); `authenticated: false` dopo 5 minuti = credenziali errate o utenza bloccata: **non riprovare più volte** (il portale può bloccare l'utenza), controlla le credenziali con nano e mandami le ultime righe del log **senza** copiare valori del file.

**O.5 Registro delle visure** (dopo la prima visura richiesta da AURA):
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' <<'SQL'
SELECT a.created_at, u.username, a.azione, JSON_UNQUOTE(JSON_EXTRACT(a.dettaglio, '$.comune')) AS comune,
       JSON_UNQUOTE(JSON_EXTRACT(a.dettaglio, '$.foglio')) AS foglio, JSON_UNQUOTE(JSON_EXTRACT(a.dettaglio, '$.particella')) AS particella
FROM audit_log a LEFT JOIN users u ON u.id = a.user_id WHERE a.entita = 'visura' ORDER BY a.id DESC LIMIT 10;
SQL
```
**Esito giusto:** una riga `RICHIESTA` per particella con il tuo utente, poi `COMPLETATA` o `ERRORE` dopo «Aggiorna» nella pagina; `RIFIUTATA` se il servizio non ha accettato la richiesta. Lo stesso elenco lo dà l'API `GET /api/v1/patrimonio/visure/registro` (permesso «Usa» su Patrimonio → Visure).
**Se va male:** nessuna riga = API non aggiornata (`sudo git pull` e `sudo docker compose build api && sudo docker compose up -d api`).

**O.6 Rotazione** (alla scadenza della password SISTER, quando chi la conosce cambia incarico, o subito se si sospetta che sia stata vista):
1. Cambia la password sul portale SISTER con la procedura del portale (dal browser, a mano).
2. Sul server:
```bash
cd /srv/aura
sudo nano deploy/visura/visura.env      # nuova SISTER_PASSWORD
K="$(openssl rand -hex 32)"             # nuova chiave tra AURA e il servizio
sudo sed -i "s|^API_KEY=.*|API_KEY=$K|" deploy/visura/visura.env; sudo sed -i "s|^VISURA_API_KEY=.*|VISURA_API_KEY=$K|" .env; unset K
sudo docker compose --profile visure up -d --force-recreate visura && sudo docker compose up -d api worker
sudo stat -c '%a %u:%g' deploy/visura/visura.env
```
3. Aggiorna il gestore delle password.

**Esito giusto:** `600 1000:1000` e, dopo due minuti, il controllo `health` del passo O.4 con `"authenticated":true`. **Se va male:** come al passo O.4.

**Fermare il servizio:** `cd /srv/aura && sudo docker compose --profile visure stop visura` (le credenziali restano nel file; per toglierle: `sudo shred -u deploy/visura/visura.env`).
## Parte P — Prova della chiamata di funzioni del modello (6/12, 20-30 minuti)

Serve a decidere se l'assistente di AURA potrà usare gli strumenti MCP (Normattiva e altri): lo script fa al
modello `risposte` del gateway LiteLLM domande preparate, con strumenti finti, e dà un giudizio: **«adatto»**,
**«adatto con limiti»** o **«non adatto»**. Non scrive nel database, non cambia AURA, non ricostruisce immagini: lo
script si prende da GitHub e si copia nel contenitore api già avviato (sparisce al primo riavvio del contenitore).
La chiave LiteLLM non viene mai mostrata. Criteri e casi: `progettazione/aura_prova_strumenti.md`.

Tutti i passi in SSH su datitec (`ssh <utente>@<server>`), un comando per passo.

**P.1 Cartella del progetto**
```bash
cd /srv/aura
```
**Esito giusto:** nessun messaggio. Tutti i comandi seguenti vanno dati da questa cartella.

**P.2 Contenitore api acceso**
```bash
sudo docker compose ps api --format '{{.Name}} {{.Status}}'
```
**Esito giusto:** `aura-api Up …`. Se non compare niente o lo stato non è `Up`: `sudo docker compose up -d api`, poi ripeti il passo.

**P.3 Scarica le novità da GitHub** (aggiorna solo l'elenco dei commit: non cambia i file di `/srv/aura`)
```bash
sudo git fetch origin v1
```
**Esito giusto:** nessun errore (possono comparire righe `From https://github.com/…`). Se dà errore di rete, mandami il messaggio.

**P.4 Estrai lo script in `/tmp` di datitec**
```bash
sudo git show origin/v1:deploy/manutenzione/prova_chiamata_funzioni.py > /tmp/prova_chiamata_funzioni.py
```
**Esito giusto:** nessun messaggio. Se dice `path 'deploy/manutenzione/prova_chiamata_funzioni.py' does not exist`, lo script non è ancora pubblicato in `v1`: fermati e avvisami.

**P.5 Copia lo script nel contenitore api**
```bash
sudo docker compose cp /tmp/prova_chiamata_funzioni.py api:/tmp/prova_chiamata_funzioni.py
```
**Esito giusto:** nessun errore (al massimo una riga `Copying …` / `Copied`).

**P.6 Controllo dello script nel contenitore**
```bash
sudo docker compose exec api python /tmp/prova_chiamata_funzioni.py --help
```
**Esito giusto:** l'aiuto che comincia con `usage: prova_chiamata_funzioni.py [-h] [--ripetizioni RIPETIZIONI]`. Se dice `No such file`, ripeti P.5.

**P.7 Prova breve** (2 casi, una volta sola: 1-2 minuti)
```bash
sudo docker compose exec api python /tmp/prova_chiamata_funzioni.py --ripetizioni 1 --casi atto_nominato,nessuno_strumento
```
**Esito giusto:** `Gateway raggiungibile (risposta in … s)`, due righe `atto_nominato 1/1: …` e `nessuno_strumento 1/1: …`, la tabella e una riga `GIUDIZIO: …` (qui il giudizio non conta: sono solo due casi). **Se va male:**
- `PROVA NON ESEGUITA: il gateway non risponde (HTTP 401)` o `403`: la chiave `aura-prova` non è accettata o non ha il modello `risposte` (parte A); mandami la riga.
- `PROVA NON ESEGUITA: … (rete)` o `(tempo scaduto)`: il contenitore non raggiunge LiteLLM; prova `sudo docker compose exec api python -c "import os; print(os.environ['LLM_MODEL'])"` e mandami le due uscite.
- righe con `chiamata non riuscita (HTTP 400)`: il gateway rifiuta gli strumenti: va bene lo stesso, prosegui con P.8 e P.9 (è proprio l'esito che serve).

**P.8 Server MCP Normattiva acceso?** (serve solo per il caso facoltativo con gli strumenti veri)
```bash
sudo docker compose --profile mcp ps mcp-normattiva-adellorto --format '{{.Name}} {{.Status}}'
```
**Esito:** se compare `aura-mcp-normattiva-adellorto Up …` usa al passo P.9 il comando **B**, altrimenti il comando **A**. Non avviarlo apposta.

**P.9 Prova completa** (10-30 minuti: circa 40 chiamate al modello, con una pausa fra l'una e l'altra per il limite di 30 al minuto; non chiudere la finestra SSH). Un solo comando, A **oppure** B:
```bash
# A – senza il server MCP
sudo docker compose exec api python /tmp/prova_chiamata_funzioni.py
# B – con il server MCP Normattiva acceso (aggiunge il caso con gli strumenti veri)
sudo docker compose exec api python /tmp/prova_chiamata_funzioni.py --normattiva-mcp http://mcp-normattiva-adellorto:8000/mcp
```
**Esito giusto:** una riga per tentativo (`OK` o `NO` con il motivo), poi la tabella con una riga per caso (`Riuscite` come `3/3`), la riga `GIUDIZIO: ADATTO` / `ADATTO CON LIMITI` / `NON ADATTO` con i motivi, e infine `Dettagli in /tmp/prova_chiamata_funzioni.json`. Qualunque giudizio è un esito valido: **copia tutto il testo dalla tabella in giù** per mandarmelo. Se la connessione SSH cade a metà, ricollegati e ripeti dal passo P.1 saltando P.3-P.6 (lo script è ancora nel contenitore, a meno che sia stato riavviato).

**P.10 Porta fuori dal contenitore il file dei dettagli**
```bash
sudo docker compose cp api:/tmp/prova_chiamata_funzioni.json /tmp/prova_chiamata_funzioni.json
```
**Esito giusto:** nessun errore. Se dice che il file non esiste, la prova P.9 non è arrivata in fondo: mandami le ultime righe che avevi a video.

**P.11 Rendi il file leggibile per il tuo utente**
```bash
sudo chmod 644 /tmp/prova_chiamata_funzioni.json
```
**Esito giusto:** nessun messaggio. Il file non contiene la chiave né l'indirizzo del gateway.

**P.12 Scarica il file sul PC** (in PowerShell sul PC, non in SSH)
```powershell
scp <utente>@<server>:/tmp/prova_chiamata_funzioni.json .
```
**Esito giusto:** il file `prova_chiamata_funzioni.json` nella cartella corrente di PowerShell. Mandamelo insieme al testo copiato al passo P.9.

**Cosa mandarmi:** il testo della tabella e del giudizio (P.9) e il file `prova_chiamata_funzioni.json` (P.12); se possibile, anche quale modello c'è oggi dietro `risposte` in LiteLLM (nome e versione di Mistral).
