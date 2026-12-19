# Aggiornamento del 20/12/2026 – Nuovi affidamenti (modulo RUP), CPV, CCNL e destinatari delle e-mail (migrazioni 0120, 0121, 0122, 0125, 0130) – istruzioni passo per passo

**Che cosa cambia**

- **Contratti → Nuovi affidamenti** (scheda nuova): il **RUP** prepara gli affidamenti diretti con il modulo RUP
  (finora il Word dell'ufficio), anche più bozze insieme; la scheda mostra solo i campi della natura della prestazione
  (lavori: DL, CSE, categorie OG/OS, tipo di intervento, IVA; servizi, servizi intellettuali, fornitura mera o con
  posa), calcola valore complessivo, sconto, importo contrattuale e manodopera, controlla la soglia di 150.000 €
  (opzioni comprese) e accetta i preventivi (PDF o immagini). **Salva** sempre; **Invia** controlla tutto (campi in
  rosso e l'elenco di quello che manca) e manda un'e-mail agli **Attivatori**. Le **utenze (U)** non passano dal
  modulo. DL e CSE hanno l'**autocompletamento** con i professionisti che hanno un incarico in corso da DL o CSE (la
  casella resta libera). Gli **attivatori** (gruppo Amministrativi), con «Da attivare», prendono in carico o assegnano
  a un collega, confermano il **titolo** (con i titoli simili), scelgono **CPV** (principale e secondari, uno alla
  volta: il dialogo si riapre sull'ultimo codice scelto) e **CCNL**, respingono al RUP con il motivo o **creano il
  contratto**: codice AAXNN, **fase istruttoria** (sempre, anche per gli incarichi I/E), cartella con la fase
  **01_Istruttoria** con il riepilogo del modulo, le dichiarazioni di conflitto di interessi di RUP e DEC/DL e il
  preventivo. CIG e CUP passano in tabelle proprie (più d'uno per contratto).
- **CPV:** vocabolario CPV 2008 nel database (9454 codici, **seme** incluso in AURA, caricato dal worker al primo
  giro). Selezionabili le categorie e le sottocategorie (ANAC) e i gruppi e le classi senza codici più precisi sotto,
  **mai i codici «-0»** (alcune piattaforme regionali di e-procurement non li accettano). **Ogni mese** il worker
  controlla se nel **repository di AURA su GitHub** c'è una versione più nuova (`common/cpv/dati/versione.json`) e la
  importa; niente più controllo diretto sull'Ufficio delle pubblicazioni UE. **Proposte di AURA:** 4-5 codici con il
  percorso nell'albero e il motivo (con il modello di AURA configurato: Registro IA «Assistenza nella scelta del CPV»).
- **CCNL:** elenco dall'**Archivio nazionale dei contratti collettivi del CNEL** (codice unico del CNEL, stato,
  firmatari, scadenza, attività ATECO per le stazioni appaltanti; circa 1.700 codici), scaricato dal worker subito e
  poi **ogni 7 giorni**, o caricato a mano. **Proposte di AURA** (le sceglie l'attivatore): il CCNL scritto nel
  preventivo per primo; per gli **incarichi professionali** per primo **H442** (studi professionali); «Non
  applicabile» mai fra le proposte (resta il pulsante del dialogo). Finché l'elenco non c'è vale un seme di 35 CCNL.
- **Archivi → Aggiornamenti → Fonti:** riquadri nuovi **«Vocabolario CPV»** («Controlla ora», «Carica il file di
  TED») e **«Contratti collettivi (CNEL)»** («Aggiorna ora», «Carica file del CNEL»).
- **Destinatari delle e-mail** (Amministrazione → Gruppi): chi riceve ogni tipo di e-mail di AURA; il primo tipo è
  «Attivatori» (senza scelte: tutto il gruppo Amministrativi), con la **sigla** per i contratti di ciascuno.
- **Database:** 0120 colonne nuove (vuote) di `contratti`, tabelle `cig`, `cup`, `contratti_cup` con i CIG e i CUP di
  oggi, toglie `contratti_aura` dopo averne copiato la data di nascita in `contratti.data_avvio_procedura`; 0121
  `proposte_contratto`, `proposte_allegati`, `users.sigla_contratti` e i permessi `contratti.proposte` («Nuovi
  affidamenti») e `contratti.presa_in_carico`; 0122 `email_destinatari`; 0125 `cpv_codici`, `cpv_aggiornamenti`; 0130
  `ccnl_contratti`, `ccnl_ateco`, `ccnl_aggiornamenti`. Si ricostruiscono **frontend, api e worker**.

**Provate su** MySQL 8.0.46: tutte le migrazioni del repository in ordine su un database vuoto, poi 0120-0122 e 0125
rilanciate senza cambiare nulla, 0125 rifiutata sul database `nocobase`; con un CIG usato da due contratti e un CUP
scritto male la 0120 li elenca e va avanti. Seme CPV e importazione di un file con tre lingue (9454 codici in meno di 3
secondi); controllo del repository con un repository finto (seme uguale: «Nessuna versione nuova»; più nuovo:
importato; sha256 o numero di codici sbagliati: rifiutato). CCNL con i file veri del CNEL (1.667 codici, 4.987
collegamenti ATECO, seconda importazione senza modifiche); il sito del CNEL non ha controlli anti-robot (provato il
19/12). Test automatici CPV: common 17 (codice giusto fra i primi 5 in 44 casi su 44), API 3, worker 1, interfaccia 4.
**Non provato** con il file XML vero di TED (si scarica solo dal browser): prova C.10.

**Per l'IT:** il contenitore `aura-worker` esce in HTTPS verso `raw.githubusercontent.com` (controllo mensile del
CPV) e `www.cnel.it` (CCNL). Se non può, funziona lo stesso: seme CPV e file di TED, file del CNEL caricati a mano.

**Tempo:** circa un'ora (A 5 minuti, B 30, C 25).

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se compare **ALTRO** o **MANCA**, o
qualcosa va male, fermati e mandami il testo che vedi. Non scrivere mai password o chiavi nei messaggi.

---

## Parte A – La fa Claude

**La parte A la fa Claude** (regola del 20/12): controlla che v1 su GitHub sia ancora **1348ad0** (OdL, assistenti
al RUP, Sanità, SISEPS), pubblica il commit dei Nuovi affidamenti su v1 e riallinea il clone `pj\AURA` del PC se è
acceso. Ti comunica il codice del commit pubblicato: da quel momento `common/cpv/dati/versione.json` è sul
repository pubblico (serve al passo B.18).

**Prerequisito:** su datitec deve essere già installato l'aggiornamento `2026-12-20_odl_assistenti_sanita_siseps.md`
(migrazioni 0114-0117): le migrazioni di questo aggiornamento vengono dopo.

---

## Parte B – Su datitec

Tutti i passi in **SSH su datitec**, nella cartella `/srv/aura`.

**B.1 Entra nella cartella di AURA e annota la versione attuale** (serve per tornare indietro, parte D)
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `1348ad0` (Ordini di lavoro…): **annotala**. Se è un altro codice,
  fermati e mandami la riga.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, fra gli altri, `0120_contratti_cig_cup.sql`, `0121_proposte_contratto.sql`,
  `0122_email_destinatari.sql`, `0125_cpv.sql`, `0130_ccnl.sql`.
- **Se va male:** se segnala file modificati, fermati e mandami l'uscita.

**B.3 Controlla che le cinque migrazioni ci siano**
```bash
for f in 0120_contratti_cig_cup 0121_proposte_contratto 0122_email_destinatari 0125_cpv 0130_ccnl; do [ -f deploy/k8s/sql/$f.sql ] && echo "OK $f" || echo "MANCA $f"; done
```
- **Esito giusto:** cinque righe `OK …`.

**B.4 Copia di sicurezza dell'intero database `aura`** (una sola, per tutto l'aggiornamento)
```bash
sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers aura' | gzip > ~/aura_prima_nuovi_affidamenti.sql.gz && ls -lh ~/aura_prima_nuovi_affidamenti.sql.gz
```
- **Esito giusto:** l'avviso sulla password (da ignorare) e un file di qualche MB.
- **Se va male:** file vuoto o errore: fermati e mandami il messaggio (senza copia non si va avanti).

**B.5 Controllo di sola lettura dello schema** (CIG doppi, CUP scritti male, tabelle che non devono esserci ancora)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' <<'SQL'
SELECT DATABASE() AS db, @@collation_database AS collazione;
SELECT UPPER(TRIM(cig)) AS cig_doppio, GROUP_CONCAT(codice ORDER BY id) AS contratti FROM contratti
 WHERE TRIM(COALESCE(cig,'')) <> '' GROUP BY UPPER(TRIM(cig)) HAVING COUNT(*) > 1;
SELECT cup AS cup_non_valido, GROUP_CONCAT(codice ORDER BY id) AS contratti FROM contratti
 WHERE TRIM(COALESCE(cup,'')) <> '' AND NOT (UPPER(TRIM(cup)) REGEXP '^[A-Z][0-9]{2}[A-Z][0-9]{11}$') GROUP BY cup;
SELECT COUNT(*) AS righe_contratti_aura, SUM(data_nascita IS NOT NULL) AS con_data FROM contratti_aura;
SELECT COUNT(*) AS tabelle_gia_presenti FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'aura'
 AND TABLE_NAME IN ('cig','cup','contratti_cup','proposte_contratto','proposte_allegati','email_destinatari',
                    'cpv_codici','cpv_aggiornamenti','ccnl_contratti','ccnl_ateco','ccnl_aggiornamenti');
SQL
```
- **Esito giusto:** `aura` con la collazione (di solito `utf8mb4_0900_ai_ci`); le tabelle dei CIG doppi e dei CUP non
  validi vuote o con poche righe (mandamele: si correggono dopo, a mano, la 0120 va avanti lo stesso); il numero di
  righe di `contratti_aura`; `tabelle_gia_presenti` = **0**.
- **Se va male:** `tabelle_gia_presenti` diverso da 0, o «Table 'aura.contratti_aura' doesn't exist»: mandami
  l'uscita prima di andare avanti.

**B.6 Migrazione 0120** (colonne nuove di `contratti`, CIG e CUP)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0120_contratti_cig_cup.sql && echo "ok 0120"
```
- **Esito giusto:** le tabelle di B.5 (CIG doppi e CUP non validi, se c'erano), `colonne_nuove_contratti` = **31**,
  i conteggi di `righe_cig`, `righe_cup`, `righe_contratti_cup`, `contratti_aura_presente` = **0**; poi `ok 0120`.
- **Se va male:** mandami il messaggio e non andare avanti (la copia di B.4 permette di tornare indietro).

**B.7 Migrazione 0121** (modulo RUP, sigle, permessi)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0121_proposte_contratto.sql && echo "ok 0121"
```
- **Esito giusto:** `tabelle_nuove` = 2, `sigla_contratti` = 1, poi l'elenco dei permessi: `contratti.proposte`
  «usa» per ADMIN, RUP e AMMINISTRATIVI, «inattivo» per gli altri; `contratti.presa_in_carico` «usa» per ADMIN e
  AMMINISTRATIVI, «inattivo» per gli altri; poi `ok 0121`.

**B.8 Migrazione 0122** (destinatari delle e-mail)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0122_email_destinatari.sql && echo "ok 0122"
```
- **Esito giusto:** `tabella_email_destinatari` = 1, poi `ok 0122`.

**B.9 Migrazione 0125** (vocabolario CPV)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0125_cpv.sql && echo "ok 0125"
```
- **Esito giusto:** la tabellina con `cpv_aggiornamenti` e `cpv_codici`, poi `codici_cpv` = **0**, poi `ok 0125`.

**B.10 Migrazione 0130** (CCNL)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0130_ccnl.sql && echo "ok 0130"
```
- **Esito giusto:** la tabellina con `ccnl_aggiornamenti`, `ccnl_ateco`, `ccnl_contratti`, poi `ccnl` = **0**, poi
  `ok 0130`.
- **Se va male** (B.7-B.10): mandami il messaggio; tutte si possono rilanciare.

**B.11 Variabili nuove del `.env`** (sola lettura: vanno bene i valori predefiniti, non serve scriverle)
```bash
sudo grep -E '^(CPV_AGGIORNA_GIORNI|CPV_REPOSITORY_URL|CCNL_AGGIORNA_GIORNI|AURA_MODELLI_DICHIARAZIONI)=' .env || echo "nessuna: valgono i predefiniti"
```
- **Esito giusto:** `nessuna: valgono i predefiniti` (oppure righe che hai già scritto tu: mandamele).

| Variabile | Predefinita | Significato |
|---|---|---|
| `CPV_AGGIORNA_GIORNI` | `30` | ogni quanti giorni il worker controlla se nel repository di AURA c'è un vocabolario CPV più nuovo; `0` = mai (solo seme e file di TED) |
| `CPV_REPOSITORY_URL` | vuota | cartella del seme da controllare; vuota = `https://raw.githubusercontent.com/StatoCritico/AURA/v1/common/cpv/dati/` |
| `CCNL_AGGIORNA_GIORNI` | `7` | ogni quanti giorni il worker riscarica i file del CNEL; `0` = mai (solo «Aggiorna ora» o i file caricati) |
| `AURA_MODELLI_DICHIARAZIONI` | vuota | cartella con i modelli ODT delle dichiarazioni di conflitto di interessi forniti dall'ufficio (es. `/mnt/contratti/_MODELLI`); vuota = modelli segnaposto di AURA |

Le prime tre passano dal `docker-compose.yml` della radice, la quarta da `deploy/docker/compose.datitec.yml`. Se
vuoi cambiarne una, aggiungila al `.env` con `sudo nano .env` prima di B.13; il passo B.16 mostra i valori in uso.

**B.12 Ricostruisci frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.13 Riavvia con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** righe `Recreated` / `Started`.

**B.14 Aspetta due minuti, poi controlla che siano accesi**
```bash
sleep 120; sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`.

**B.15 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`.
- **Se va male** (B.14 o B.15): `sudo docker compose logs --tail 80 api worker` e mandami l'uscita; poi, se te lo
  dico, parte D.

**B.16 Variabili in uso nel worker**
```bash
sudo docker compose exec worker sh -c 'env | grep -E "^(CPV_|CCNL_|AURA_MODELLI)" | sort'
```
- **Esito giusto:** `AURA_MODELLI_DICHIARAZIONI=` (vuota o la cartella scelta), `CCNL_AGGIORNA_GIORNI=7`,
  `CPV_AGGIORNA_GIORNI=30`, `CPV_REPOSITORY_URL=` (vuota), o i valori scritti nel `.env`.
- **Se va male:** una riga **manca**: mandami l'uscita.

**B.17 Il worker raggiunge il CNEL**
```bash
sudo docker compose exec worker python -c "import httpx;from common.ccnl.aggiornamento import AGENTE;print(httpx.get('https://www.cnel.it/media/docs/default-source/archivio-contratti---cartelle-excel/documento-riepilogativo-testi-depositati.xlsx',headers={'User-Agent':AGENTE},timeout=30,follow_redirects=True).status_code)"
```
(Con `urllib` il CNEL risponde `403`: respinge lo User-Agent «Python-urllib»; il comando usa httpx con lo User-Agent
di AURA, come il worker.)
- **Esito giusto:** `200`.
- **Se va male:** un errore di rete o di nome: il worker non esce verso `www.cnel.it`. Non è bloccante: salta B.20 e
  carica i file a mano (C.12); lo segnali all'IT.

**B.18 Il worker raggiunge il repository di AURA** (`versione.json` c'è sul repository pubblico solo dopo la
pubblicazione della parte A)
```bash
sudo docker compose exec worker python -c "from common.cpv import aggiornamento as A;import httpx;r=httpx.get(A.url_repository()+'versione.json',timeout=60);print(r.status_code, r.json().get('versione'), r.json().get('codici')) if r.status_code==200 else print(r.status_code)"
```
- **Esito giusto:** `200 2008 (2026-05-20) 9454`.
- **Se va male:** `404` = la patch non è ancora su v1 pubblico (chiedimi il codice pubblicato e riprova); un errore di rete o di nome
  = il worker non esce verso `raw.githubusercontent.com`: nessun problema per oggi (seme e file di TED); per il
  controllo mensile va chiesto all'IT, altrimenti `CPV_AGGIORNA_GIORNI=0` nel `.env` e `sudo docker compose up -d
  worker`.

**B.19 Il seme CPV è stato caricato dal worker**
```bash
sudo docker compose logs worker | grep -i "vocabolario cpv"
```
- **Esito giusto:** `Vocabolario CPV (seme): 9454 codici validi, 9454 aggiunti, 0 modificati, 0 ritirati` (può
  seguire una riga `Vocabolario CPV (repository): … 0 aggiunti, 0 modificati, 0 ritirati`).
- **Se dopo cinque minuti non compare nulla:** caricalo a mano (scrive solo nelle due tabelle `cpv_…`):
  ```bash
  sudo docker compose exec worker python -m common.cpv.aggiornamento --seme
  ```
  **Esito giusto:** `fatto: versione 2008 (2026-05-20), 9454 codici validi, 9454 aggiunti, …`.

**B.20 Controllo di sola lettura dei codici CPV e del primo scarico dei CCNL**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' <<'SQL'
SELECT COUNT(*) AS codici, SUM(proponibile) AS selezionabili, SUM(controllo = '0' AND proponibile) AS meno_zero_selezionabili FROM cpv_codici;
SELECT codice, controllo, livello, proponibile, descrizione_it FROM cpv_codici WHERE codice IN ('45331000','50750000','03115130','45000000');
SELECT fonte, stato, versione, contratti, collegamenti, messaggio FROM ccnl_aggiornamenti ORDER BY id DESC LIMIT 3;
SQL
```
- **Esito giusto:** `9454`, `7608`, `0`; poi 45331000 `6` livello 4 proponibile `1`; 50750000 `7` livello 3 `1`;
  03115130 `0` livello 5 `0` (codice «-0»); 45000000 `7` livello 1 `0`; poi una riga `cnel | fatto | CNEL 2026-11-30`
  (o una data più recente) con circa `1667` contratti e `4987` collegamenti.
- **Se va male:** nessuna riga `cnel`: aspetta due minuti e ripeti; `stato = errore`: mandami il `messaggio` (intanto
  vale il seme di 35 CCNL) e carica i file a mano (C.12).

**B.21 Permessi delle voci nuove** (sola lettura)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' <<'SQL'
SELECT g.codice, gv.voce, gv.permesso FROM gruppi g JOIN gruppo_voci gv ON gv.gruppo_id = g.id
 WHERE gv.voce IN ('contratti.proposte','contratti.presa_in_carico') AND gv.permesso <> 'inattivo' ORDER BY g.codice, gv.voce;
SQL
```
- **Esito giusto:** ADMIN e AMMINISTRATIVI con le due voci «usa», RUP solo con `contratti.proposte` «usa». Se un
  gruppo di attivatori diverso da Amministrativi deve prendere in carico, dagli «usa» su «Presa in carico» in
  Amministrazione → Gruppi (B.22).

**B.22 Attivatori e sigle** (nel browser, come amministratore; apri AURA e premi **Ctrl+F5**)
**Amministrazione → Gruppi → Destinatari delle e-mail**: spunta gli attivatori e premi **Salva** (se non scegli
nessuno ricevono tutti gli Amministrativi). Accanto a ogni utente **Sigla: —**: assegna a ogni attivatore la sigla per
i contratti (2-4 lettere, es. quella usata finora nelle cartelle).
- **Esito giusto:** il messaggio di salvataggio e la sigla accanto a ogni attivatore. Senza sigla «Crea contratto» si
  ferma con l'elenco di quello che manca.

---

## Parte C – Prove nel browser

Apri AURA e premi **Ctrl+F5**.

### RUP

**C.1 Nuovo affidamento** (come un utente presente in Contratti → RUP)
Contratti → **Nuovi affidamenti** → **Nuovo affidamento**.
- **Esito giusto:** nell'elenco delle categorie **non c'è U** (utenze). Con la categoria L compaiono DL, CSE,
  categorie OG/OS (OG1, OG11, OS28, OS30 in cima), tipo di intervento e IVA.

**C.2 Autocompletamento di DL e CSE**
Fai clic nel campo **DL**, poi nel campo **CSE**.
- **Esito giusto:** se in Contratti → Ruoli ci sono incarichi in corso da direttore dei lavori (o da CSE), l'elenco dei
  professionisti (scrivendo si filtra); puoi anche scrivere un nome che non c'è.

**C.3 Importi e controlli**
Base d'asta 100.000, oneri 5.000, sconto 10%; **Salva**, poi **Invia** senza preventivo.
- **Esito giusto:** valore complessivo 105.000,00 €, importo contrattuale 95.000,00 €; dopo Invia si apre «Da
  completare» con l'elenco e i campi diventano rossi. Una seconda bozza: la prima resta nell'elenco a sinistra.

**C.4 Invio**
Allega un PDF di preventivo, completa il modulo e premi **Invia**.
- **Esito giusto:** l'affidamento diventa «Inviata» e gli attivatori scelti in B.22 ricevono l'e-mail «nuovo
  affidamento … si può procedere».

### Attivatori

**C.5 Presa in carico e titolo** (come attivatore)
Contratti → Nuovi affidamenti → **Da attivare**: apri l'affidamento, **Prendi in carico**, premi **Titoli simili**,
correggi il titolo e **Conferma il titolo**.
- **Esito giusto:** l'elenco dei titoli simili con il punteggio; il titolo confermato resta.

**C.6 Respingi**
Su un altro affidamento inviato: **Respingi** con un motivo.
- **Esito giusto:** il RUP riceve l'e-mail e lo ritrova modificabile.

### CPV

**C.7 Proposte e scelta**
Nell'affidamento preso in carico premi **Scegli** nel campo **Codice CPV**.
- **Esito giusto:** il dialogo **Proposte di AURA · Cerca · Albero**; nelle proposte 4-5 codici con il percorso e il
  motivo (per una manutenzione di impianti di climatizzazione, ad esempio 50730000-1 o 50712000-9). Nessun codice
  «-0» è selezionabile. Scegli un codice (es. 45261000-4).

**C.8 CPV secondari, uno alla volta**
**Aggiungi CPV secondario**, scegline uno vicino; poi di nuovo **Aggiungi CPV secondario**.
- **Esito giusto:** il dialogo si apre sull'**Albero** con il ramo dell'ultimo codice scelto aperto e la voce
  evidenziata, ogni volta sull'ultimo scelto. Con il modello di AURA configurato, in Amministrazione → Registro IA una
  riga «Assistenza nella scelta del CPV».

### CCNL

**C.9 Proposte nel campo CCNL**
Premi il pulsante del campo **CCNL**.
- **Esito giusto:** il dialogo **Proposte di AURA · Cerca · Per settore**: 4-5 CCNL con il motivo (per un intervento
  edile ad esempio F012, F015, F018; se il preventivo nomina il CCNL, quello per primo con «Indicato nel preventivo»);
  **Cerca** trova «vigilanza» e «F012». Scelto un CCNL, nel campo compare «codice — titolo». Con un **incarico
  professionale** (categoria I o E) la prima proposta è **H442** e «Non applicabile» non è fra le proposte (solo il
  pulsante in fondo al dialogo). Con il modello configurato, nel Registro IA «Proposte di CCNL (affidamenti)».

**C.10 Crea contratto**
**Salva**, poi **Crea contratto**.
- **Esito giusto:** nasce il contratto AAXNN in fase **istruttoria**; nella cartella CONTRATTI\AA\L\…\01_Istruttoria
  il riepilogo del modulo, le due dichiarazioni e il preventivo. Con un incarico (categoria I) il contratto nasce
  anch'esso in istruttoria.

### Archivi → Aggiornamenti

**C.11 Riquadri delle fonti**
**Archivi → Aggiornamenti → Fonti**, in fondo.
- **Esito giusto:** **Vocabolario CPV**: `Versione: 2008 (2026-05-20) del 20/05/2026 · 9454 codici validi su 9454,
  7608 selezionabili` e «Ultimo: … seme incluso in AURA · 9454 aggiunti…» (o il controllo del repository).
  **Contratti collettivi (CNEL)**: «Versione: CNEL 2026-11-30 · 1667 CCNL validi, 362 di settore, 4987 collegamenti
  ATECO» (numeri simili), «Aggiornamento automatico: ogni 7 giorni».

**C.12 (solo se B.17 o B.20 sono andati male) Carica i file del CNEL**
Dalla pagina del CNEL indicata nel riquadro (Informazioni per le stazioni appaltanti) e da «Entra nell'archivio»
scarica «CCNL di settore vigenti e ultrattivi – info per stazioni appaltanti», «CCNL di settore vigenti e ultrattivi»
e «Documento riepilogativo dei testi depositati»; poi **Carica file del CNEL** e scegli i tre file insieme.
- **Esito giusto:** il messaggio con i numeri e la riga «file caricati … riuscito».

**C.13 Aggiorna ora (CCNL)**
- **Esito giusto:** «Scaricamento dal CNEL in coda…»; entro un minuto (Ricarica) una riga «sito del CNEL · riuscito ·
  0 aggiunti, 0 modificati, 0 ritirati» (nessuna novità se il CNEL non ha pubblicato nel frattempo).

**C.14 Controlla ora (CPV)** (solo se B.18 era giusto)
- **Esito giusto:** «Controllo del repository di AURA in coda: lo esegue il worker»; entro un paio di minuti
  (ricarica) `Ultimo: … repository di AURA · 0 aggiunti, 0 modificati, 0 ritirati` e «Nessuna versione nuova nel
  repository di AURA».
- **Se va male:** il messaggio rosso sotto «Ultimo» (es. `HTTPStatusError: … 404`): vedi B.18.

**C.15 Carica il file di TED** (consigliato: porta tutte le lingue; prova del formato non ancora fatta)
Nel browser apri `https://ted.europa.eu/it/simap/cpv`, scarica il vocabolario principale **in XML** (`cpv_2008_xml`,
anche se è uno ZIP va bene così); nel riquadro Vocabolario CPV premi **Carica il file di TED** e scegli il file.
- **Esito giusto:** «Vocabolario CPV importato da …» e nel riquadro `Ultimo: … file di TED (…) · 0 aggiunti, N
  modificati, 0 ritirati` con le lingue (24). Pochi «modificati» sono normali (descrizioni corrette dalla UE).
- **Se va male:** mandami il messaggio rosso (es. «Colonna dei codici non trovata»): il vocabolario resta quello del
  seme e sistemo la lettura del formato.

**C.16 Proposte dopo il file di TED**
Riapri il campo **Codice CPV** di un affidamento (C.7) e cerca «ascensori».
- **Esito giusto:** le stesse proposte e descrizioni in italiano di prima; 50750000-7 selezionabile.

### Gruppi

**C.17 Destinatari delle e-mail**
Amministrazione → Gruppi → **Destinatari delle e-mail**.
- **Esito giusto:** il tipo «Attivatori» con gli utenti spuntati in B.22 e le loro sigle; nei gruppi le voci «Nuovi
  affidamenti» e «Presa in carico» con i permessi di B.21.

---

## Parte D – Per tornare indietro (solo se serve, in ordine inverso)

**D.1 Salva i messaggi**
```bash
sudo docker compose logs --tail 300 api worker frontend > ~/aura_2012.log; grep -n -i "error\|traceback\|exception" ~/aura_2012.log | tail -40
```
- Mandami l'uscita.

**D.2 Torna al codice di prima** (il codice annotato in B.1)
```bash
cd /srv/aura && sudo git checkout <CODICE-ANNOTATO-B.1>
```
- **Esito giusto:** `HEAD is now at …` con il codice annotato.

**D.3 Ricostruisci e riavvia**
```bash
sudo docker compose build frontend api worker && sudo docker compose up -d
```
- **Esito giusto:** `Built`, poi `Recreated` / `Started`; ripeti B.14 e B.15.

**D.4 Database:** le tabelle e le colonne nuove possono restare: la versione precedente non le legge. Solo
`contratti_aura` non c'è più (la versione precedente la usa per la data di nascita, ora in
`contratti.data_avvio_procedura`). **Non fare nulla da solo: scrivimi.** Se te lo dico, prima togli le tabelle nuove
in ordine inverso (0130, 0125, 0122, 0121, 0120):
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" aura -e "SET FOREIGN_KEY_CHECKS=0; DROP TABLE IF EXISTS ccnl_ateco, ccnl_aggiornamenti, ccnl_contratti, cpv_codici, cpv_aggiornamenti, email_destinatari, proposte_allegati, proposte_contratto, contratti_cup, cup, cig; SET FOREIGN_KEY_CHECKS=1;"' && echo tolte
```
- **Esito giusto:** `tolte`.

**D.5 Ripristino dalla copia di B.4** (riporta `contratti`, `users`, `gruppo_voci` e `contratti_aura` com'erano prima
di B.6; **si perde** quello che è stato scritto in AURA dopo B.4)
```bash
zcat ~/aura_prima_nuovi_affidamenti.sql.gz | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" aura' && echo ripristinato
```
- **Esito giusto:** l'avviso sulla password e `ripristinato`; poi ripeti B.14 e B.15.

---

## Cosa mandarmi

| Passo | Cosa |
|---|---|
| B.5 | le righe dei CIG doppi e dei CUP non validi, se ce ne sono |
| B.6-B.10 | solo se l'esito non è quello scritto |
| B.14-B.15 | lo stato dei contenitori e il codice `200` |
| B.17-B.18 | i due codici (`200` o l'errore) |
| B.20 | le tre tabelline |
| C.1-C.17 | solo ciò che non va come descritto, e l'esito di C.15 (file di TED) |
