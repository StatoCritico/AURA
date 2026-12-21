# Aggiornamento del 21/12/2026 – Dichiarazione unica di conflitto di interessi, dipendente/esterno nel modulo RUP, «Aggiungi contratto» (migrazione 0131) – istruzioni passo per passo

**Che cosa cambia**

- **Modello unico della dichiarazione** di assenza di conflitto di interessi, di incompatibilità e di astensione
  obbligatoria di **RUP, DEC, DL e CSE**: riunisce le due dichiarazioni dell'ufficio (dipendenti; professionisti
  esterni). Arriva con un **pacchetto che contiene solo questo modello**:
  `aura-dichiarazione-conflitto-2026.12-1.zip` (da caricare nella parte C). Domande: il ruolo o i ruoli (chi ne ha
  più d'uno firma **una sola** dichiarazione), se è un professionista esterno (il RUP è sempre un dipendente), la
  forma («il sottoscritto», «la sottoscritta» o entrambe). In fondo le note sui rapporti da dichiarare e i testi
  richiamati, con l'elenco **aggiornato** degli articoli vigenti del codice penale (c'è l'art. 314-bis, non c'è più
  l'art. 323 abrogato nel 2024). Nel modello solo segnaposto, nessun dato personale.
- **Si crea liberamente**, come ogni modello: Atti → Crea atto (fase 01 Istruttoria). Con un contratto scelto, AURA
  compila oggetto, CIG, CUP e i dati del RUP del contratto.
- **Nuovi affidamenti → Crea contratto**: nella cartella `01_Istruttoria` AURA scrive **una dichiarazione per
  persona** con il modello: RUP, DEC o DL, CSE (se c'è), nella versione per i dipendenti o per gli esterni, con **i
  dati veri** che AURA conosce (dipendenti: anagrafica dei RUP, con luogo e data di nascita e codice fiscale;
  esterni: Operatori, con codice fiscale, ordine e numero di iscrizione). Quello che AURA non ha resta «……» e compare
  fra gli avvisi. Nomi dei file: `01_DichiarazioneConflittoRUP_<codice>.odt`, `…DEC_…`, `…DL_…`, `…CSE_…`, oppure
  `…RUP-DEC_…`, `…DL-CSE_…` per chi ha più ruoli.
- **Modulo RUP**: accanto a DEC/DL e a CSE la scelta **Dipendente / Professionista esterno**, obbligatoria per
  «Invia» quando il nome c'è; chi si sceglie fra i professionisti proposti è già segnato come esterno.
- **Contratti → «Aggiungi contratto» attivo**: accordi quadro, contratti applicativi (si sceglie l'accordo quadro),
  gare, global service e utenze, con la **cartella del contratto** (fase 01_Istruttoria). Gli affidamenti diretti
  non ci sono: nascono dal modulo RUP. Il codice lo assegna l'archivio; l'oggetto compatto, se resta vuoto, lo
  propone AURA.
- **Database:** migrazione **0131** (due colonne nuove e vuote in `proposte_contratto`: `dec_esterno`,
  `cse_esterno`). Si ricostruiscono **frontend, api e worker**. Sito aggiornato.

**Provato su** MySQL 8.0.46: tutte le migrazioni del repository in ordine su un database vuoto senza errori, poi la
0131 rilanciata senza cambiare nulla. Test: common, tutti i file api, Flutter.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male (anche una riga
`ALTRO` o `MANCA` dove non è prevista), fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude

Quando gli dai il via, Claude controlla che v1 su GitHub sia ancora **eaffff8** (Registro IA a sei mesi), pubblica il
commit di questo aggiornamento su v1 e riallinea il clone `pj\AURA` del PC se è acceso. Ti comunica il codice del
commit pubblicato.

**Prerequisito:** su datitec è installato `2026-12-20_registro_ia_normattiva.md` (versione eaffff8).

---

## Parte B – Su datitec

Tutti i passi in **SSH su datitec**.

**B.1 Entra nella cartella di AURA**
```bash
cd /srv/aura
```

**B.2 Annota la versione di adesso** (serve solo per tornare indietro, passo B.13)
```bash
sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `eaffff8`: **scrivila da parte**.
- **Se va male:** un altro codice: fermati e mandami la riga.

**B.3 Fai una copia di sicurezza della tabella dei moduli RUP** (pochi secondi)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction aura proposte_contratto' > ~/copia_proposte_2026-12-21.sql && ls -l ~/copia_proposte_2026-12-21.sql
```
- **Esito giusto:** l'avviso sulla password (da ignorare) e una riga con il file e la sua dimensione (più di 0).
- **Se va male:** mandami il messaggio.

**B.4 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `deploy/k8s/sql/0131_proposte_esterni.sql`,
  `common/contratti/dichiarazioni.py` e `pacchetto/aura_dichiarazioni/…`.
- **Se va male:** un conflitto o `HEAD detached`: fermati e mandami l'uscita.

**B.5 Esegui la migrazione 0131**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0131_proposte_esterni.sql && echo "ok 0131"
```
- **Esito giusto:** l'avviso sulla password, una tabella con due righe `dec_esterno | tinyint(1) | YES` e
  `cse_esterno | tinyint(1) | YES`, poi `ok 0131`.
- **Se va male:** mandami il messaggio (la migrazione si può rilanciare).

**B.6 Ricostruisci le immagini di frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.7 Riavvia i servizi con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** righe `Recreated` / `Started` per frontend, api e worker.

**B.8 Aspetta due minuti, poi controlla che siano accesi**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`; c'è anche `aura-normattiva-sync Up`.
- **Se va male:** vai al passo B.12.

**B.9 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`.
- **Se va male:** vai al passo B.12.

**B.10 Controlla che la cartella CONTRATTI sia raggiungibile dall'api** (serve alle cartelle e alle dichiarazioni)
```bash
sudo docker exec aura-api sh -c 'ls -d /mnt/contratti && touch /mnt/contratti/.prova_aura && rm /mnt/contratti/.prova_aura && echo scrivibile'
```
- **Esito giusto:** `/mnt/contratti` e `scrivibile`.
- **Se va male:** mandami l'uscita: AURA crea i contratti lo stesso, ma senza cartella né dichiarazioni (avviso).

**B.11 Passo di ritorno pronto** – niente da fare se B.8 e B.9 sono andati bene. Vai alla parte C.

**B.12 (solo se B.8 o B.9 vanno male) Salva i messaggi**
```bash
sudo docker compose logs --tail 80 api worker frontend > ~/aura_errore_dichiarazioni.txt 2>&1; echo fatto
```
- Mandami il file `~/aura_errore_dichiarazioni.txt`, poi fai B.13.

**B.13 (solo dopo B.12) Torna alla versione di prima** (le due colonne della 0131 restano: sono vuote e non danno
fastidio)
1. `sudo git checkout <codice di B.2>`
2. `sudo docker compose build frontend api worker && sudo docker compose up -d`
3. `curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready` → `200`
4. `sudo git checkout v1` (per il prossimo aggiornamento)

---

## Parte C – Nel browser

Apri **https://aura.auslromagna.it** come **amministratore** e ricarica con **Ctrl+F5**. Tieni a portata il file
`aura-dichiarazione-conflitto-2026.12-1.zip` (in Download o in `pj\Claude outputs`).

**C.1 Carica il pacchetto della dichiarazione**
Apri **Archivi → Pacchetti** (o Amministrazione → Pacchetti), carica `aura-dichiarazione-conflitto-2026.12-1.zip`.
- **Esito giusto:** l'analisi mostra **un solo oggetto**: il modello «Dichiarazione di assenza di conflitto di
  interessi (RUP, DEC, DL, CSE)» come **NUOVO**. Conferma l'importazione.
- Un avviso «manca la checklist» per il modello o per la tipologia DICHIARAZIONE è normale: il pacchetto contiene
  solo il modello.

**C.2 Scrivi l'indirizzo dell'informativa sulla privacy**
Apri **Amministrazione → Dati per gli atti**: c'è un campo nuovo, «Indirizzo della pagina dell'informativa sulla
privacy dell'ente». Scrivi l'indirizzo che usate nelle dichiarazioni e salva.
- **Esito giusto:** il valore resta dopo aver ricaricato la pagina. (Senza, nelle dichiarazioni resta «……».)

**C.3 Dichiarazione libera da Atti**
**Atti → I miei atti → Crea atto**: scegli un contratto di cui sei RUP (o uno qualsiasi), la fase 01 e il modello
«Dichiarazione di assenza di conflitto di interessi».
- **Esito giusto:** l'oggetto del contratto e i dati del RUP (nome, e, se l'anagrafica dei RUP li ha, luogo e data
  di nascita, codice fiscale, struttura) sono già compilati; ruolo «RUP». Cambiando ruolo in «DL» e «CSE» con
  «esterno» sì, il testo passa alla versione per i professionisti (albo, atto di incarico). Puoi eliminare l'atto.

**C.4 Modulo RUP: dipendente o esterno**
**Contratti → Nuovi affidamenti** (come RUP, o un RUP di prova): apri una bozza di lavori.
- **Esito giusto:** accanto a DL e a CSE la scelta «Dipendente / Professionista esterno»; scegliendo un DL dall'elenco
  dei professionisti proposti si accende «Professionista esterno»; **Invia** senza la scelta segna il campo in rosso.

**C.5 Creazione del contratto con le dichiarazioni** (quando c'è un affidamento vero da attivare, o una prova)
Da attivatore, crea il contratto da un affidamento inviato.
- **Esito giusto:** fra i documenti della risposta e nella cartella `01_Istruttoria` del contratto le dichiarazioni:
  una per il RUP e una per il DEC o il DL (e una per il CSE, se c'è), o una sola per chi ha più ruoli. Aprendo
  quella del RUP: la versione per i dipendenti con i dati dell'anagrafica dei RUP. Fra gli avvisi, chi non è stato
  trovato nell'anagrafica o in Operatori.

**C.6 Aggiungi contratto**
**Contratti → Contratti → Accordi quadro** (o un'altra sottovoce) → **Aggiungi contratto**.
- **Esito giusto:** il tipo della sottovoce è già scelto; l'affidamento diretto non è fra i tipi. Se fai una prova:
  tipo, anno, categoria, sigla, oggetto esteso, RUP → **Crea contratto** → messaggio «Contratto AQnn creato – cartella
  …» e la cartella nell'archivio CONTRATTI con `01_Istruttoria`. Se crei un contratto solo di prova, dimmi il codice:
  ti preparo il comando per chiuderlo (non si cancella, si chiude la validità).

**Cosa mandarmi:** esiti di B.2, B.5, B.8, B.10 e di C.1-C.6.
