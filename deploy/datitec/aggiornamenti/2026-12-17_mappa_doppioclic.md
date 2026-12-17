# Aggiornamento del 17/12/2026 – Mappa: doppio clic sulla particella, rotella veloce, contorni di notte – istruzioni passo per passo

**Cosa contiene** (solo la mappa del Patrimonio, nessuna migrazione del database):
- **Doppio clic** in un punto qualsiasi della mappa: la mappa inquadra i confini della **particella catastale** della
  sede più vicina al punto (o di quella su cui hai cliccato). Funziona anche dalla vista di tutta la Romagna.
  **Maiusc + doppio clic** allontana. Il clic singolo su una sede apre la scheda come prima.
- **Rotella più veloce:** circa mezzo livello di zoom per scatto; con una ventina di scatti (un paio di giri) si passa
  dalla Romagna intera al singolo edificio.
- **Contorni preparati di notte:** il worker scarica tra le **01:30 e le 05:30** i contorni catastali di **tutte le
  sedi** dal servizio WFS gratuito dell'Agenzia delle Entrate, **una richiesta alla volta con 3 secondi di pausa**,
  e li conserva sul server. Di giorno la mappa li trova già pronti e non aspetta più 5-20 secondi per sede.
  Le notti successive riscarica solo le sedi nuove o cambiate e quelle più vecchie di 60 giorni (pochi minuti).

**Rispetto dei limiti del servizio gratuito:** la cartografia catastale dell'AdE è in licenza CC BY 4.0 senza
limiti dichiarati; AURA cita la fonte sulla mappa e comunque: una sola richiesta alla volta, pausa tra le
richieste, solo di notte, al massimo 1500 richieste a notte, e **si ferma da sola** fino alla notte dopo se il
servizio risponde 403, 429 o 503. I corpi degli edifici vengono dagli archivi di EuGEnio (nessun limite di terzi)
e li conserva la cache del browser.

**Come arriva:** patch `AURA_mappa_doppioclic_1712b.patch`, un commit sopra **a6672fb** (v1 di GitHub). Rispetto
alla `AURA_mappa_doppioclic_1712.patch` delle 13:15 il codice è identico: cambiano solo queste istruzioni.
**Decisione dell'utente del 17/12 (13:50): si pubblica subito su v1** e si installa su datitec, prima degli altri
rami. Il ramo `aura/3dtiles` (non pubblicato) resta sul PC: la sua unione con questo aggiornamento è già stata
provata senza conflitti. Le vecchie modifiche dei contorni del 2/12 (`ddc713c`, mai applicate) sono superate da
questo aggiornamento e **non vanno applicate**.

**Tempo:** parte A 5 minuti; parte B 15 minuti; parte C 10 minuti; parte D il mattino dopo, 2 minuti.

**Regole:** un comando per passo; esegui il passo successivo solo se l'esito è quello giusto; se qualcosa va male,
fermati e mandami il testo che vedi. **Il file `.env` di datitec non va cambiato** (i valori predefiniti vanno bene;
le variabili facoltative sono in fondo).

---

## Parte A – Sul PC: applicare la patch su v1 e pubblicarla su GitHub

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Scarica `AURA_mappa_doppioclic_1712b.patch` dalla chat (quella **con la b**) e lasciala nella cartella **Download**.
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
- **Esito giusto:** `nothing to commit, working tree clean`: salta ad A.6.
- **Se compaiono file modificati:** vai ad A.4. **Se dice «You are in the middle of an am session»:** fermati e
  mandami l'uscita.

**A.4 (solo se A.3 mostrava file modificati) Controlla che siano solo fine riga**
```powershell
git --no-pager diff --ignore-all-space --ignore-cr-at-eol --stat
```
- **Esito giusto:** **nessuna riga** stampata: le modifiche sono solo fine riga (Windows) e si possono togliere (A.5).
- **Se va male:** se stampa nomi di file, fermati e mandami l'uscita (sono modifiche vere: non vanno perse).

**A.5 (solo dopo A.4 senza righe) Togli le modifiche dei fine riga**
```powershell
git restore .
```
- **Esito giusto:** nessun messaggio; `git status` ora dice `working tree clean`.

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
- **Se va male:** se compare un altro messaggio, fermati e mandamelo.

**A.8 Controlla da dove partiamo**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** inizia con `a6672fb Aggiornamento dell'8/12, seconda parte`.
- **Se va male:** un altro codice: fermati e mandamelo.

**A.9 Fai unire da solo CHANGELOG e indice degli aggiornamenti** (serve quando più rami aggiungono una riga in cima
agli stessi due file; se l'avevi già fatto, ripeterlo non fa danni)
```powershell
Add-Content .git\info\attributes "CHANGELOG.md merge=union`ndeploy/datitec/aggiornamenti/README.md merge=union"
```
- **Esito giusto:** nessun messaggio.

**A.10 Applica la patch su v1**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_mappa_doppioclic_1712b.patch"
```
- **Esito giusto:** una riga `Applying: Mappa: doppio clic …`, senza errori.
- **Se va male:** esegui `git am --abort` e mandami il messaggio. Se dice che il file non esiste, cerca il percorso
  con `Get-ChildItem -Path $env:USERPROFILE -Recurse -Filter "*1712b.patch" -ErrorAction SilentlyContinue |
  Select-Object FullName` e usalo tra le virgolette.

**A.11 Controlla il commit**
```powershell
git --no-pager log --oneline -2
```
- **Esito giusto:** in alto `… Mappa: doppio clic …`, sotto `a6672fb …`.

**A.12 Pubblica su GitHub**
```powershell
git push origin v1
```
- **Esito giusto:** finisce con `a6672fb..xxxxxxx  v1 -> v1`. **Annota il codice `xxxxxxx`** e mandamelo.
- **Se va male:** se dice `rejected`, fermati e mandami l'uscita (qualcuno ha pubblicato nel frattempo).

**A.13 Guarda se avevi creato il ramo del 17/12 mattina** (con le istruzioni delle 13:15)
```powershell
git branch --list aura/mappa-doppioclic
```
- **Se non stampa niente:** la parte A è finita, passa alla parte B.
- **Se stampa `aura/mappa-doppioclic`:** vai ad A.14.

**A.14 (solo se A.13 ha stampato il ramo) Controlla che il ramo non abbia niente in più di v1**
```powershell
git --no-pager diff --stat v1 aura/mappa-doppioclic
```
- **Esito giusto:** un solo file, `deploy/datitec/aggiornamenti/2026-12-17_mappa_doppioclic.md` (le istruzioni
  vecchie), e `1 file changed`: vai ad A.15.
- **Se va male:** se compaiono altri file, **non** cancellare il ramo: fermati e mandami l'uscita.

**A.15 (solo dopo A.14 con un solo file) Togli il ramo vecchio, superato da v1**
```powershell
git branch -D aura/mappa-doppioclic
```
- **Esito giusto:** `Deleted branch aura/mappa-doppioclic (was …)`.

Il ramo `aura/3dtiles`, se ce l'hai, resta com'è: non toccarlo.

---

## Parte B – Su datitec (dopo la parte A): immagini e riavvio

Tutti i passi in **SSH su datitec**, nella stessa finestra. Nessuna migrazione.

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

**B.3 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** un elenco di file cambiati e `Fast-forward`.
- **Se va male:** se parla di modifiche locali o conflitti, fermati e mandami l'uscita.

**B.4 Controlla che ci sia il giro notturno**
```bash
ls common/patrimonio/contorni_notte.py worker/src/contorni.py
```
- **Esito giusto:** i due nomi, senza `No such file`.
- **Se va male:** il `git pull` non ha portato l'aggiornamento (la parte A non è stata pubblicata): fermati e
  mandami l'uscita di `sudo git log --oneline -1`.

**B.5 Ricostruisci le immagini di frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` (o `naming to …`) per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.6 Riavvia i servizi con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** righe `Recreated` / `Started` per frontend, api e worker.

**B.7 Controlla che siano accesi** (aspetta un minuto prima di darlo)
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`.
- **Se va male:** dai `sudo docker compose logs --tail 80 api worker` e mandami l'uscita.

**B.8 Controlla che il worker raggiunga il WFS dell'AdE**
```bash
sudo docker compose exec worker python -c "import httpx; print(httpx.get('https://wfs.cartografia.agenziaentrate.gov.it/inspire/wfs/owfs01.php?SERVICE=WFS&REQUEST=GetCapabilities&VERSION=2.0.0', timeout=60).status_code)"
```
- **Esito giusto:** `200`.
- **Se va male:** un numero diverso o un errore di rete: mandami l'uscita (il giro notturno non potrebbe partire; la
  mappa continuerebbe a chiedere i contorni dall'api, come oggi).

---

## Parte C – Nel browser: prove

Apri **https://aura.auslromagna.it**, poi **Patrimonio → Mappa**. Prima prova: ricarica la pagina con **Ctrl+F5**
(la pagina della mappa nuova deve sostituire quella in cache).

**C.1 Rotella**
Dalla vista di tutta la Romagna, metti il puntatore su Cesena e gira la rotella verso di te.
- **Esito giusto:** con una ventina di scatti arrivi alla scala di un edificio (la scala in basso a sinistra mostra
  20-50 m).
- **Se va male:** se è lenta come prima, la pagina è ancora quella vecchia: Ctrl+F5 e riprova; se ancora lenta,
  mandami il numero di scatti che servono.

**C.2 Doppio clic dalla Romagna intera**
Premi **Romagna**, poi fai doppio clic vicino al simbolo dell'ospedale di Cesena (non serve centrarlo).
- **Esito giusto:** la mappa va sull'ospedale e poi inquadra la sua particella catastale (il contorno colorato riempie
  quasi tutta la mappa). La prima volta, prima del giro notturno, può comparire per alcuni secondi l'avviso
  «Ricerca della particella di …».
- **Se va male:** mandami il testo dell'avviso che compare in alto.

**C.3 Doppio clic su un'altra sede, vicina**
Con la mappa ancora sull'ospedale, allontanati di un paio di scatti e fai doppio clic su un'altra sede vicina.
- **Esito giusto:** la mappa inquadra la particella di quella sede.

**C.4 Maiusc + doppio clic**
Tieni premuto Maiusc e fai doppio clic.
- **Esito giusto:** la mappa si allontana di un livello.

**C.5 Clic singolo**
Fai un clic singolo sul simbolo di una sede.
- **Esito giusto:** si apre la scheda della sede, come prima (con un piccolo ritardo, meno di mezzo secondo).
  Il doppio clic sul simbolo, invece, **non** apre la scheda.

**C.6 Ravenna**
Fai doppio clic vicino a una sede di Ravenna.
- **Esito giusto:** inquadra la particella. Se invece compare «particella catastale non trovata» o «non
  disponibile», annota il codice della sede e mandamelo (era il problema aperto di Ravenna).

---

## Parte D – Il mattino dopo: esito del giro notturno

**D.1 Guarda il riepilogo** (nel browser, con l'accesso ad AURA già fatto)
Apri **https://aura.auslromagna.it/api/v1/patrimonio/mappa/contorni/riepilogo**
- **Esito giusto:** un testo con `"finestra": "01:30-05:30"`, `"file_pronti"` vicino al numero delle sedi con
  coordinate e in `"ultimo_giro"` `"fermato": ""` (oppure `"fine della finestra notturna"` se le sedi sono molte:
  finirà la notte dopo).
- **Se va male:** se `"fermato"` cita 403, 429 o 503, il servizio dell'AdE ha chiesto di rallentare: mandami il
  riepilogo (si può aumentare la pausa). Se `"errori"` elenca delle sedi, mandami i codici e i motivi.

**D.2 (facoltativo) Le righe del worker**
```bash
sudo docker compose logs worker | grep "Contorni catastali"
```
- **Esito giusto:** `Contorni catastali: avviato il giro notturno` e poi una riga con le sedi scaricate.

---

## Variabili facoltative (in `.env`, non servono)

| Variabile | Predefinita | Significato |
|---|---|---|
| `PATRIMONIO_CONTORNI_NOTTE` | `01:30-05:30` | finestra del giro notturno; `spento` lo spegne (la mappa li chiede allora di giorno, come oggi) |
| `PATRIMONIO_CONTORNI_PAUSA` | `3` | secondi tra una richiesta e l'altra al WFS |
| `PATRIMONIO_CONTORNI_MASSIMO` | `1500` | richieste al massimo per notte |

Per cambiarle: aggiungi la riga al `.env` di datitec, poi `sudo docker compose up -d worker`.

## Se dopo l'aggiornamento la mappa non funziona

Ritorna alla versione precedente della pagina con `sudo git checkout HEAD~1 -- frontend/src/web/mappa3d/aura_mappa.js`
e `sudo docker compose build frontend && sudo docker compose up -d frontend`, poi mandami il messaggio che vedevi.
