# Aggiornamento del 18/12/2026 (sera) – Tabelle modificabili e autonomia da Bitrix24, Global service e gare, gestione delle fasi, solo cartelle v06 – istruzioni passo per passo

**Cosa contiene**

- **AURA autonoma da NocoBase e da Bitrix24** (decisioni del 18/12): le tabelle di Contratti si modificano in AURA
  (tipi di contratto, classificazioni, codici degli appalti, tipi di ruolo); nei contratti si cambiano **fase** e
  **classificazione**; nella scheda del contratto si creano, modificano e chiudono **interventi** e **ruoli**. La fase
  di interventi e ruoli si sceglie dallo stesso elenco dei contratti. Resta non
  modificabile a mano solo l'ID Bitrix24 (e ciò che calcola il database: codice, progressivo, anno e categoria dei
  contratti; le categorie, che sono un vincolo del database).
- **Codici nuovi**: global service **GSNN** (GS01, GS02…, numerati come gli AQ; tipo «GS Global service» creato
  dall'aggiornamento; il GS04 esistente si può registrare con il suo codice) e gare **AAGNN** (27G01…, progressivo per
  anno tra le gare). Le sottovoci Global e Gare riconoscono anche il codice. Il tipo GL non vale più come global.
- **Gestione delle fasi** (chi elimina gli atti): Amministrativi per 00-29, 44 Ordini e 45 Fatture; mista (Amministrativi
  e RUP del contratto) per 41 Modifiche, 42 Opzioni, 43 Varianti; RUP per le altre. Colonna «Gestione» nel file
  `progettazione/fasi/fasi_contratti_v06.xlsx`.
- **Cartelle delle fasi**: AURA riconosce **solo i nomi v06 esatti**; le cartelle con altri nomi (v04, v05, nomi liberi)
  non si leggono e la cronologia le elenca in un avviso. Le parole chiave restano nel file Excel, ma AURA non le usa.

Una migrazione (**0109**). Cambiano le immagini di **frontend** e **api**. Nessun cambio al file `.env`.

**Prima:** va applicato l'aggiornamento del 18/12 pomeriggio (`AURA_contratti_fasi_1812.patch`, file
`2026-12-18_contratti_fasi.md`). Se non l'hai ancora installato su datitec: sul PC applica le due patch una dopo l'altra
(parte A di entrambe), poi su datitec fai la parte B di quello (migrazione 0108) e da qui solo i passi B.6-B.9; la
ricostruzione e il riavvio (B.10-B.14) una volta sola.

**Copie notturne**: d'ora in poi nessun dato va da Bitrix24 verso AURA; le copie notturne vanno riscritte nella
direzione AURA → Bitrix24 (elenco dei campi in `progettazione/aura_contratti.md`, «Da fare nelle copie notturne»).
Finché non le cambi, **non farle girare**, o riporterebbero i valori di Bitrix24 sopra quelli di AURA.

**Tempo:** circa 40 minuti.

**Regole:** un comando per passo; esegui il passo successivo solo se l'esito è quello giusto; se qualcosa va male,
fermati e mandami il testo che vedi.

---

## Parte A – Sul PC: applicare e pubblicare

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Scarica `AURA_tabelle_gestione_1812.patch` dalla chat e lascialo nella cartella **Download**.
- **Esito giusto:** il file è in `Download`.

**A.2 Entra nella cartella del progetto**
```powershell
cd $env:USERPROFILE\Documents\claude\pj\AURA
```
- **Esito giusto:** il prompt finisce con `pj\AURA>`.

**A.3 Controlla che la cartella sia pulita**
```powershell
git status
```
- **Esito giusto:** `On branch v1`, `Your branch is up to date with 'origin/v1'`; fra i non seguiti possono esserci
  `CIG PROGETTAZIONE_SITAR.zip`, `cig/`, `modelli/`: lasciali.
- **Se va male:** file **modificati** o «You are in the middle of an am session»: fermati e mandami l'uscita.

**A.4 Controlla il punto di partenza**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** `… (HEAD -> v1, origin/v1, …) Aggiornamento del 18/12 pomeriggio: …`.
- **Se va male:** se c'è `RUP: codici fiscali con caratteri in mezzo …`, applica prima la patch del pomeriggio (parte A
  di `2026-12-18_contratti_fasi.md`) e torna qui; altrimenti fermati e mandami la riga.

**A.5 Applica**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_tabelle_gestione_1812.patch"
```
- **Esito giusto:** `Applying: Aggiornamento del 18/12 sera: …`, senza errori.
- **Se va male:** esegui `git am --abort` e mandami il messaggio che avevi visto.

**A.6 Pubblica su GitHub**
```powershell
git push
```
- **Esito giusto:** l'ultima riga contiene `v1 -> v1`.
- **Se va male:** mandami il messaggio (non usare `--force`).

---

## Parte B – Su datitec: migrazione, immagini e riavvio, con verifica

Tutti i passi in **SSH su datitec**, nella cartella `/srv/aura`.

**B.1 Collegati a datitec** (da PowerShell sul PC)
```powershell
ssh biancop@docker-app1-rn.auslromagna.it
```
- **Esito giusto:** il prompt di datitec.

**B.2 Entra nella cartella di AURA**
```bash
cd /srv/aura
```
- **Esito giusto:** nessun messaggio.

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
- **Esito giusto:** in alto `… Aggiornamento del 18/12 sera: …`, sotto `… Aggiornamento del 18/12 pomeriggio: …`.

**B.6 Copia di sicurezza delle tabelle toccate** (prima della migrazione)
```bash
sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --triggers aura contratti tipi_contratto interventi ruoli' > ~/aura_prima_0109.sql && ls -lh ~/aura_prima_0109.sql
```
- **Esito giusto:** l'avviso sulla password (da ignorare) e un file di qualche centinaio di kB.
- **Se va male:** file vuoto o errore: fermati e mandami il messaggio.

**B.7 Controllo prima** (sola lettura: i trigger devono essere quelli della v9)
```bash
echo "SELECT TRIGGER_NAME, IF(ACTION_STATEMENT LIKE '%''AQ''%', IF(ACTION_STATEMENT LIKE '%''GS''%', 'gia 0109', 'v9'), 'ALTRO') AS versione FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = 'aura' AND TRIGGER_NAME LIKE 'trg_contratti_codice%'; SELECT sigla, denominazione FROM tipi_contratto ORDER BY sigla;" | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura'
```
- **Esito giusto:** `trg_contratti_codice_ins v9` e `trg_contratti_codice_upd v9` (o `gia 0109` se la rilanci); i tipi AD, AQ, BG, CA (e altri se
  ci sono). Se c'è già un tipo **GL** dimmelo: AURA non lo considera più un global service.
- **Se va male:** una riga `ALTRO` o nessuna riga: fermati e mandami l'uscita (i trigger non sono quelli attesi).

**B.8 Applica la migrazione 0109**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0109_contratti_global_gare.sql && echo "ok 0109"
```
- **Esito giusto:** `tabelle dell archivio`; una tabella con **BG** e **GS** (GS «Global service», valido, 0 contratti);
  i conteggi dei codici (0 GS e 0 gare la prima volta); `formato_codice_con_GS_e_G OK`; `interventi YES`, `ruoli YES`;
  i due trigger `OK 0109`; poi `ok 0109`.
- **Se va male:** «Tabella contratti non alla v9…» o un altro errore: fermati e mandami il messaggio (la migrazione si
  può rieseguire; la copia di B.6 permette di tornare indietro).

**B.9 (facoltativo) Registra il GS04 che esiste già** – solo se non è già nella tabella e prima di crearne altri.
Sostituisci anno, categoria, oggetto breve (max 40 caratteri, senza spazi) e titolo con quelli veri; RUP facoltativo
(un'e-mail della tabella RUP):
```bash
echo "INSERT INTO contratti (codice, anno, categoria, oggetto_breve, titolo, tipo_contratto_id, origine, creato_da, modificato_da) SELECT 'GS04', 2024, 'S', 'OggettoBreve', 'Titolo del global service', id, 'aura', 'migrazione 0109', 'migrazione 0109' FROM tipi_contratto WHERE sigla = 'GS'; SELECT id, codice, anno, categoria, titolo FROM contratti WHERE codice LIKE 'GS%';" | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura'
```
- **Esito giusto:** una riga `GS04` con i dati scritti.
- **Se va male:** `Duplicate entry 'GS04'`: c'è già, va bene così; un altro messaggio: mandamelo.

**B.10 Ricostruisci le immagini di frontend e api** (alcuni minuti)
```bash
sudo docker compose build frontend api
```
- **Esito giusto:** `Built` (o `naming to …`) per i due servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.11 Riavvia i servizi con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** righe `Recreated` / `Started` per frontend e api.

**B.12 Aspetta due minuti, poi controlla che siano accesi**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`.

**B.13 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`.

**B.14 (solo se B.12 o B.13 vanno male) Salva i messaggi e torna indietro**
```bash
sudo docker compose logs --tail 300 api frontend > ~/aura_1812c.log; grep -n -i "error\|traceback\|exception" ~/aura_1812c.log | tail -40
```
Mandami l'uscita, poi torna alla versione di prima:
1. `sudo git checkout HEAD~1` → `HEAD is now at … Aggiornamento del 18/12 pomeriggio: …`
2. `sudo docker compose build frontend api` → `Built`
3. `sudo docker compose up -d` → `Recreated` / `Started`
4. La migrazione 0109 resta (la versione di prima funziona lo stesso); per toglierla serve la copia di B.6: dimmelo.

---

## Parte C – Nel browser

Apri AURA e premi **Ctrl+F5**. Come utente con «Usa» su Contratti (l'amministratore va bene), salvo dove indicato.

### Tabelle e dati di Contratti

**C.1 Tipi di contratto**
- Contratti → Tipi di contratto: c'è **GS – Global service** con sottovoce «Global». Pulsanti **Nuova voce** ed
  **Elimina**. Prova: Nuova voce `PROVA` / «Prova», poi clic sulla denominazione e cambiala, poi **Elimina** →
  «Valido» spento (chiusa, non cancellata).
- Su AQ, CA, BG o GS: cambiare la sigla o eliminare dà un messaggio («…non si cambia» / «…non si chiude»).
- **Se va male:** mandami il messaggio.

**C.2 Classificazioni, Codici, Tipi di ruolo**
- Le celle si modificano con un clic (Invio salva); **Nuova voce** crea; **Elimina** sul codice D36C (usato dai
  contratti) dà «Codice assegnato a N contratti: non si elimina».
- Tipi di ruolo: una riga «Da importare» non si modifica (messaggio «aggiungila con Nuova voce o Importa»).
- Categorie: lucchetto «Valori fissi del database», nessun pulsante.

**C.3 Fase e classificazione dei contratti**
- Contratti → Diretti: le colonne si chiamano **Fase** e **Classificazione** e si cambiano dal menu; il cambio compare
  nella scheda → Storico.

**C.4 Interventi e ruoli**
- Scheda di un contratto → Interventi: **Nuovo intervento** (titolo, categoria) → la riga compare con «ID Bitrix24»
  vuoto; si modifica con un clic; la **Fase** si sceglie da un menu con le fasi dei contratti (pianificazione …
  revoca); **Elimina** la toglie dall'elenco.
- Ruoli: **Nuovo ruolo** (ruolo, titolo, collega) → compare; la **Fase** ha lo stesso menu; Elimina lo toglie.

**C.5 Global e Gare**
- Contratti → Global: vuota (o con il GS04 se hai fatto B.9) con il testo «Nessun global service con questi filtri…».
- Contratti → Gare: le gare di tipo BG di prima, con il loro codice di prima.

**C.6 Utente con «Mostra»** (facoltativo): tabelle e schede visibili, nessuna modifica (caselle grigie, pulsanti spenti).

### Gestione delle fasi e cartelle

**C.7 Atti → Fasi**
- **Esito giusto:** sotto 23 Aggiudicazione «Gestione: Amministrativi (eliminano gli atti)»; sotto 41 Modifiche,
  42 Opzioni, 43 Varianti «Gestione: mista (…)»; sotto 44 Ordini e 45 Fatture «Gestione: Amministrativi…»; sotto 48
  Esecuzione «Gestione: RUP del contratto…».

**C.8 Cestino da Amministrativo** (con un utente del gruppo Amministrativi, **Atti → I miei atti**)
- **Esito giusto:** hanno il cestino gli atti nelle fasi 00-29 e 41-45; **non** ce l'hanno quelli in 33, 48, 49, 95.

**C.9 Cestino da RUP** (con un RUP, su un suo contratto)
- **Esito giusto:** hanno il cestino gli atti nelle fasi 41, 42, 43 e 48; **non** ce l'hanno quelli in 23, 44, 45.
- **Se va male:** mandami fase e utente.

**C.10 Cronologia di un contratto con cartelle vecchie** (es. con `45_Contab` o `09_Atto`)
- **Esito giusto:** in alto l'avviso «Cartelle non nell'elenco delle fasi, non lette: …» con i nomi delle cartelle
  vecchie; i documenti delle cartelle v06 (es. `49_Contab`) compaiono, quelli delle cartelle vecchie no.

---

## Cosa mandarmi

| Passo | Cosa |
|---|---|
| A.6 | l'ultima riga di `git push` |
| B.7 | l'uscita (trigger e tipi) |
| B.8 | le tabelle di controllo |
| B.9 | la riga del GS04 (se l'hai fatto) |
| B.12-B.13 | lo stato dei contenitori e il codice `200` |
| C.1-C.10 | solo ciò che non va come descritto |

## Decisioni già prese (risposte del 18/12, 12:35)

- Cartelle: GS nella radice di CONTRATTI come gli AQ, gare in `AA\G\` come gli affidamenti.
- Categoria dei GS: libera.
- Fase di interventi e ruoli: si sceglie dallo stesso elenco dei contratti (pianificazione … revoca), anche vuota.
- Tipo GL: tolto, il global service è solo GS.

## Domanda ancora aperta

4. **Codice degli interventi** (scheda di un contratto → scheda **Interventi**: le righe che prima arrivavano dagli
   Interventi di Bitrix24 e ora si creano anche con **Nuovo intervento**): il codice lo scrivete voi (testo libero, come
   adesso) o lo assegna AURA in automatico, per esempio `I27-1`, `I27-2`… per anno, come prevedeva il piano?
