# Aggiornamento del 17/12/2026, sera – Manutenzione ed Energia; rotella più lenta; X sulla scheda – istruzioni passo per passo

**Cosa contiene:**
- **Manutenzione** ed **Energia**: a sinistra l'elenco degli edifici (codice, comune, indirizzo, denominazione;
  ricerca, filtro per ambito, ordinamento), a destra la mappa che vola in 3D sull'edificio scelto, con un anello rosso;
- viste della mappa **2D · 3D · Modello** («Modello» è visibile ma in preparazione);
- la **rotella** della mappa più lenta del **20%** rispetto al doppio clic di stamattina;
- la **X** che chiude la scheda della sede aperta con un clic sulla mappa.

**Cosa NON contiene:** la vista «3D Tiles» di Google tramite Cesium ion (preparata l'11/12, mai installata) è stata
**tolta**: per un ente pubblico Cesium chiede un piano a pagamento, e le regole di Google vietano di conservare i
tile sul server. **Niente token, niente migrazione 0105.** La patch `AURA_3dtiles_1112.patch` e la patch
`AURA_unione_3dtiles_1712.patch` del pomeriggio sono superate: **non applicarle**.

**Come arriva:** patch `AURA_manutenzione_energia_1712.patch`, **un commit** sopra **c882a21** (v1 di GitHub, il doppio
clic). **Nessuna migrazione.**

**Prima di cominciare:** su datitec deve funzionare la versione **c882a21** (la reinstallazione di stasera, passi 7-9
dei messaggi in chat: tutti `Up`, `/api/v1/ready` = `200`, pagine senza errore). Se c882a21 non funziona, **non**
fare questo aggiornamento: mandami i messaggi del passo 10.

**Tempo:** parte A 5 minuti; parte B 15 minuti; parte C 10 minuti.

**Regole:** un comando per passo; esegui il passo successivo solo se l'esito è quello giusto; se qualcosa va male,
fermati e mandami il testo che vedi. **Il file `.env` di datitec non va cambiato.**

---

## Parte A – Sul PC: applicare la patch su v1 e pubblicarla su GitHub

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Scarica `AURA_manutenzione_energia_1712.patch` dalla chat e lasciala nella cartella **Download**.
- **Esito giusto:** il file è in `Download`.

**A.2 Entra nella cartella del progetto**
```powershell
cd $env:USERPROFILE\Documents\claude\pj\AURA
```
- **Esito giusto:** nessun messaggio; il prompt finisce con `pj\AURA>`.

**A.3 Controlla lo stato della cartella**
```powershell
git status
```
- **Esito giusto:** `On branch v1` e `nothing to commit, working tree clean`: salta ad A.6.
- **Se compaiono file modificati:** vai ad A.4. **Se dice «You are in the middle of an am session»** (hai iniziato la
  patch del pomeriggio): esegui `git am --abort`, poi ripeti A.3. **Se dice un altro ramo** (`On branch aura/…`):
  vai ad A.6.

**A.4 (solo se A.3 mostrava file modificati) Controlla che siano solo fine riga**
```powershell
git --no-pager diff --ignore-all-space --ignore-cr-at-eol --stat
```
- **Esito giusto:** **nessuna riga** stampata: vai ad A.5.
- **Se va male:** se stampa nomi di file, fermati e mandami l'uscita (sono modifiche vere: non vanno perse).

**A.5 (solo dopo A.4 senza righe) Togli le modifiche dei fine riga**
```powershell
git restore .
```
- **Esito giusto:** nessun messaggio.

**A.6 Vai su v1**
```powershell
git switch v1
```
- **Esito giusto:** `Switched to branch 'v1'` oppure `Already on 'v1'`.

**A.7 Scarica le novità da GitHub**
```powershell
git pull
```
- **Esito giusto:** `Already up to date.`

**A.8 Controlla da dove partiamo**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** inizia con `c882a21 Mappa: doppio clic`.
- **Se va male:** un altro codice: fermati e mandamelo (se vedi `… Mappa: vista 3D Tiles …` o `… Mappa: rotella …`,
  la patch del pomeriggio è stata applicata: fermati).

**A.9 Applica la patch**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_manutenzione_energia_1712.patch"
```
- **Esito giusto:** una riga `Applying: Manutenzione ed Energia: …`, senza errori.
- **Se va male:** esegui `git am --abort` e mandami il messaggio. Se dice che il file non esiste, cerca il percorso
  con `Get-ChildItem -Path $env:USERPROFILE -Recurse -Filter "*manutenzione_energia*.patch" -ErrorAction
  SilentlyContinue | Select-Object FullName` e usalo tra le virgolette.

**A.10 Controlla il commit**
```powershell
git --no-pager log --oneline -2
```
- **Esito giusto:** in alto `… Manutenzione ed Energia: …`, sotto `c882a21 …`.

**A.11 Pubblica su GitHub**
```powershell
git push origin v1
```
- **Esito giusto:** finisce con `c882a21..xxxxxxx  v1 -> v1`. **Mandami il codice `xxxxxxx`.**
- **Se va male:** se dice `rejected`, fermati e mandami l'uscita.

**A.12 Guarda se hai ancora il ramo dell'11/12 con Cesium**
```powershell
git branch --list aura/3dtiles
```
- **Se non stampa niente:** la parte A è finita, passa alla parte B.
- **Se stampa `aura/3dtiles`:** vai ad A.13.

**A.13 (solo se A.12 ha stampato il ramo) Togli il ramo dei 3D Tiles, non più usato**
```powershell
git branch -D aura/3dtiles
```
- **Esito giusto:** `Deleted branch aura/3dtiles (was …)`. Se un giorno servisse, la patch
  `AURA_3dtiles_1112.patch` resta nella cartella `pj\Claude outputs`.

---

## Parte B – Su datitec: immagini e riavvio, con verifica

Tutti i passi in **SSH su datitec**, nella stessa finestra.

**B.1 Collegati a datitec** (da PowerShell sul PC)
```powershell
ssh biancop@docker-app1-rn.auslromagna.it
```
- **Esito giusto:** il prompt di datitec.

**B.2 Entra nella cartella di AURA**
```bash
cd /srv/aura
```
- **Esito giusto:** nessun messaggio. Tutti i comandi seguenti vanno dati da qui.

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
- **Se va male:** se parla di modifiche locali o conflitti, fermati e mandami l'uscita.

**B.5 Controlla il commit**
```bash
sudo git log --oneline -2
```
- **Esito giusto:** in alto `… Manutenzione ed Energia: …`, sotto `c882a21 …`.

**B.6 Ricostruisci le immagini di frontend e api** (alcuni minuti; il worker non cambia)
```bash
sudo docker compose build frontend api
```
- **Esito giusto:** `Built` (o `naming to …`) per i due servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.7 Riavvia i servizi con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** righe `Recreated` / `Started` per frontend e api.

**B.8 Aspetta due minuti, poi controlla che siano accesi**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`.

**B.9 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`.

**B.10 (solo se B.8 o B.9 vanno male) Salva i messaggi e torna indietro**
```bash
sudo docker compose logs --tail 300 api frontend > ~/aura_manutenzione.log; grep -n -i "error\|traceback\|exception\|upstream\|connect" ~/aura_manutenzione.log | tail -40
```
Mandami l'uscita, poi torna alla versione del doppio clic:
1. `sudo git checkout c882a21` → `HEAD is now at c882a21 …`
2. `sudo docker compose build frontend api` → `Built`
3. `sudo docker compose up -d` → `Recreated` / `Started`

---

## Parte C – Nel browser: prove

Apri **https://aura.auslromagna.it** con **Chrome o Edge** e ricarica con **Ctrl+F5**.

**C.1 Home e pagine**
Apri la Home, poi Patrimonio, Contratti e Atti.
- **Esito giusto:** nessun errore «Failed to fetch».
- **Se va male:** fai B.10.

**C.2 Viste della mappa**
Patrimonio → Mappa.
- **Esito giusto:** sulla riga dei comandi **2D · 3D · Modello**; «Modello» è grigio («in preparazione»); **non** c'è
  «3D Tiles» né il pulsante con la chiave.

**C.3 Rotella**
Dalla vista di tutta la Romagna, metti il puntatore su Cesena e gira la rotella verso di te.
- **Esito giusto:** ogni scatto avvicina un po' meno di stamattina (circa 25 scatti invece di 20 fino alla scala di un
  edificio).

**C.4 X sulla scheda della sede**
Clic singolo sul simbolo di una sede.
- **Esito giusto:** la scheda sintetica con, in alto a destra, la **freccia** (scheda intera) e la **X**; la **X** la
  chiude e resti sulla mappa.

**C.5 Manutenzione: l'elenco degli edifici**
Apri **Manutenzione**.
- **Esito giusto:** a sinistra l'elenco degli edifici con Codice, Comune, Indirizzo, Denominazione e il conteggio
  («N edifici (M senza coordinate)»); a destra la mappa sulla Romagna.

**C.6 Ricerca e filtri**
Scrivi `bufalini` (o una via) nella casella di ricerca; poi scegli un **Ambito**; poi premi le intestazioni delle
colonne.
- **Esito giusto:** l'elenco si riduce mentre scrivi (senza badare a maiuscole e accenti); l'ambito filtra; un clic
  sull'intestazione ordina, un secondo clic inverte. «Anche dismessi» aggiunge gli edifici dismessi.

**C.7 Scegli un edificio**
Clic su una riga.
- **Esito giusto:** la mappa vola sull'edificio, inclinata, con un **anello rosso** sul simbolo; sopra la mappa
  «codice · denominazione». Le righe con l'icona del segnaposto barrato non hanno coordinate: un clic dice che non
  sono sulla mappa. Un clic su un'altra sede **sulla mappa** la sceglie nell'elenco; «Torna all'edificio» riporta la
  mappa sull'edificio scelto.

**C.8 Energia**
Apri **Energia**.
- **Esito giusto:** la stessa pagina di Manutenzione.

### Cosa mandarmi

| Passi | Cosa |
|---|---|
| A.11 | il codice del commit pubblicato |
| B.5-B.9 | solo ciò che non va come descritto (con l'uscita di B.10) |
| C.1-C.8 | solo ciò che non va come descritto |
