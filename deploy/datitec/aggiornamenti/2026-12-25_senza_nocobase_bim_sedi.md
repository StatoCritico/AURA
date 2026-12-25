# Aggiornamento del 25/12/2026 – NocoBase tolto da AURA; BIM: filtri, interferenze dal modello, finestra a pieno schermo e contesto 3D; sottomenu su due righe – istruzioni passo per passo

**Che cosa cambia**

- **NocoBase sparisce da AURA**: dalla pagina Stato dei servizi, dalle impostazioni, dal codice e dal sito. Il collegamento a un secondo database non c'è più:
  sedi, catasto, contratti e operatori stanno nel database di AURA, come già adesso. Nel file `.env` la variabile `NOCOBASE_ENTE` diventa `ENTE_DATI`.
- **BIM → Sedi**: filtri per **comune** e **Ospedali / Distretto / Territorio** (in partenza tutti accesi, come in Energia). L'icona che apre i modelli c'è solo se la sede ne
  ha; altrimenti si legge «Modelli non presenti».
- **Modelli BIM**: disciplina nuova **«Impianti (tutti)»**, per i file che li contengono tutti insieme (MEP).
- **Interferenze più facili**: in **BIM → Verifica progetto** c'è il pulsante **Cerca le interferenze**, sia nel riquadro a destra sia nel pannello
  **Verifica → Interferenze** del modello. Quando la ricerca finisce gli esiti si aprono da soli. Nel menu **Nuova verifica** ora risponde tutta la riga, non
  solo il testo.
- **Visualizzatore a pieno schermo**: il primo pulsante a destra, prima di «Inquadra tutto», apre una finestra a parte con il nome della sede. Contiene solo la
  barra degli strumenti, il modello e le due tabelle laterali; si sposta anche su un altro schermo e resta aperta cambiando pagina in AURA.
- **Contesto 3D** (nuovo pulsante **Contesto** nel visualizzatore): attorno al modello compaiono gli edifici vicini con i tetti e l'ortofoto o la mappa a terra,
  con gli stessi dati della vista «Modello» di Patrimonio, fino a 600 metri. Serve che la sede abbia le coordinate. L'edificio della mappa che sta al posto del
  modello si nasconde da solo. Se il modello non è georeferenziato il suo centro va sul punto della sede: rotazione, posizione e quota si correggono a mano e si
  salvano per tutti.
- **Sottomenu su più righe**: quando le voci non stanno in una riga vanno a capo, invece di finire in una casella a discesa. Sul telefono resta l'elenco.
- **Procedimento**: nella scelta del contratto compaiono solo i **lavori**. Incarichi e servizi si aprono dalla scheda Collegamenti del loro lavoro.
- **Utente di un ruolo** (per esempio Prev. incendi → Riferimenti → Gruppo di lavoro): casella a discesa con nome e cognome; si cerca scrivendo il **cognome** e AURA
  registra il nome utente. Un testo che non è un utente di AURA non si salva. Lo stesso elenco per cognome aiuta nelle colonne con il nome di una persona.
- **Una migrazione, la 0223**: aggiunge una tabella vuota per le posizioni dei modelli. I dati esistenti non cambiano. Il servizio BIM su app-ai va ricostruito (parte C).

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude

Controlla che v1 sia ancora **b3faf92** (Tabelle come in Excel), pubblica il commit su GitHub, riallinea il clone del PC e ti dà il codice nuovo.

---

## Parte B – Su datitec (SSH)

**B.1 Annota la versione di adesso** (serve per tornare indietro)
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** la riga inizia con `b3faf92` (Tabelle come in Excel). Scrivila da parte.
- **Se inizia con `5263b97`:** manca l'aggiornamento `2026-12-25_correzioni_controlli.md`. Questo lo comprende già: vai avanti, ma dimmelo.
- **Con un altro codice:** fermati e mandami la riga.

**B.2 Il secondo database è spento?** (legge soltanto, non mostra password)
```bash
sudo grep -cE '^NOCOBASE_DATABASE_URL=.+' .env
```
- **Esito giusto:** `0`.
- **Se dice `1`:** fermati e dimmelo. AURA starebbe ancora leggendo il vecchio database e i dati vanno prima portati nel nuovo.

**B.3 Copia il file delle impostazioni**
```bash
sudo cp -p .env .env.prima_senza_nocobase && sudo ls -l .env.prima_senza_nocobase
```
- **Esito giusto:** il file c'è, con permessi `-rw-------`.

**B.4 Scarica il codice nuovo**
```bash
sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward`; l'ultima riga inizia con il codice che ti ha dato Claude.

**B.5 Cambia il nome della variabile**
```bash
sudo sed -i -e 's/^NOCOBASE_ENTE=/ENTE_DATI=/' -e '/^NOCOBASE_DATABASE_URL=/d' .env && sudo grep -c '^NOCOBASE' .env; sudo grep '^ENTE_DATI=' .env || echo "ENTE_DATI non indicato: va bene, l'ente è uno solo"
```
- **Esito giusto:** `0`, poi la riga `ENTE_DATI=…` oppure la frase «non indicato».

Le ricostruzioni di B.6 e B.7 vanno avanti anche se la connessione SSH cade. Se succede: rientra, `cd /srv/aura`, e ripeti solo il comando che guarda il file.

**B.6 Ricostruisci i servizi che leggono i dati** (tutti quelli accesi, uno alla volta: alcuni minuti)
```bash
sudo -v; sudo nohup bash -c 'for s in $(docker compose --profile "*" ps --services | grep -E "^(api|worker|normattiva-sync|mcp-(acdat|anac|bim|contabilita|energia|protocollo|rag|siseps|specialistica))\$"); do echo "== $s"; docker compose --profile "*" build "$s" || { echo "FERMATI A $s"; exit 1; }; done; echo FINITO' > ~/build_servizi.log 2>&1 &
```
Poi guarda a che punto è, ogni tanto:
```bash
tail -n 3 ~/build_servizi.log; grep -E '^(== |FERMATI|FINITO)' ~/build_servizi.log
```
- **Esito giusto:** in fondo `FINITO`, nessun `FERMATI`. Fra i nomi con `==` ci sono almeno `api` e `worker`.
- **Se va male:** AURA sta ancora andando con la versione di prima. Mandami le ultime 30 righe.

**B.7 Ricostruisci il frontend, da solo** (15-20 minuti; comprende i test)
```bash
sudo -v; sudo nohup bash -c 'docker compose build frontend && echo FINITO || echo FERMATI' > ~/build_frontend.log 2>&1 &
```
Poi guarda a che punto è, ogni tanto:
```bash
tail -n 3 ~/build_frontend.log
```
- **Esito giusto:** l'ultima riga è `FINITO`.
- **Se dice** `FERMATI`: mandami le ultime 30 righe (`tail -n 30 ~/build_frontend.log`). AURA va avanti con la versione di prima.

**B.7a Ferma api e worker** (così nessuna transazione di AURA tiene ferma la migrazione)
```bash
sudo docker compose stop api worker
```
- **Esito giusto:** `Stopped` per api e worker. Per un minuto AURA non risponde: è normale.

**B.7b Migrazione 0223**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0223_bim_posizioni.sql
```
- **Esito giusto:** una riga `bim_posizioni` con `OK`. L'avviso sulla password si ignora.
- **Se vedi** `MANCA` o `ERROR`: mandami il testo e vai comunque a B.7c, così AURA riparte. Si può rilanciare.
- **Se sembra ferma** per più di un minuto: **non** premere Ctrl+C e dimmelo.

**B.7c Riaccendi api e worker** (ancora con la versione di prima: serve al passo B.8)
```bash
sudo docker compose start api worker
```
- **Esito giusto:** `Started` per tutti e due.

**B.8 Riavvia con la versione nuova** (gli stessi servizi già accesi)
```bash
sudo docker compose --profile '*' up -d --no-deps $(sudo docker compose --profile '*' ps --services | grep -E '^(frontend|api|worker|normattiva-sync|mcp-(acdat|anac|bim|contabilita|energia|protocollo|rag|siseps|specialistica))$')
```
- **Esito giusto:** `Started` per ogni servizio ricostruito.

**B.9 Controlla che AURA risponda**
```bash
sleep 60; sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up` e in fondo `200`.

**B.10 (solo se qualcosa va male) Torna alla versione di prima**: al posto di CODICE scrivi quello annotato in B.1
```bash
sudo cp -p .env.prima_senza_nocobase .env && sudo git checkout CODICE && sudo docker compose build frontend api worker && sudo docker compose up -d && sudo git checkout v1
```
- Nessun dato da ripristinare: la tabella nuova può restare, la versione di prima non la guarda. Se in B.6 avevi ricostruito anche i servizi `mcp-…`, dimmelo: vanno
  ricostruiti anche loro.

---

## Parte C – Il servizio BIM su app-ai

Finché non la fai, AURA e il visualizzatore funzionano come prima: mancano solo il contesto 3D, la finestra a pieno schermo e la ricerca dal pannello del modello.

**C.1 Su datitec: prepara la cartella**
```bash
cd /srv/aura && sudo git archive --format=tar.gz -o /tmp/aura-bim.tar.gz HEAD bim deploy/docker/compose.bim.yml LICENSE NOTICE && sudo chmod 644 /tmp/aura-bim.tar.gz && ls -lh /tmp/aura-bim.tar.gz
```
- **Esito giusto:** un file di pochi MB. Non contiene chiavi né dati.

**C.2 Dal PC (PowerShell): scaricalo da datitec**
```powershell
scp UTENTE@NOME-DI-DATITEC:/tmp/aura-bim.tar.gz $env:TEMP\
```

**C.3 Dal PC (PowerShell): copialo su app-ai**
```powershell
scp $env:TEMP\aura-bim.tar.gz UTENTE@NOME-DI-APP-AI:/tmp/
```
- **Esito giusto:** `100%` in tutti e due i passi. Metti gli stessi nomi usati per l'installazione.

**C.4 Su app-ai: metti i file nuovi al posto dei vecchi** (il file `.env` con la chiave resta)
```bash
sudo tar -xzf /tmp/aura-bim.tar.gz -C /srv/aura-bim && sudo ls -l /srv/aura-bim/deploy/docker/.env
```
- **Esito giusto:** nessun errore e il file `.env` c'è ancora.

**C.5 Su app-ai: ricostruisci**
```bash
cd /srv/aura-bim/deploy/docker && sudo docker compose -f compose.bim.yml build
```
- **Esito giusto:** `Built`, senza `ERROR`. Se va male il servizio di prima continua a funzionare.

**C.6 Su app-ai: riavvia il servizio**
```bash
sudo docker compose -f compose.bim.yml up -d
```
- **Esito giusto:** `Started` per `aura-bim`.

**C.7 Su datitec: risponde?** (dopo mezzo minuto)
```bash
curl -s --noproxy '*' -m 10 "$(sudo grep '^BIM_URL=' /srv/aura/.env | cut -d= -f2)/versione"; echo
```
- **Esito giusto:** una riga che inizia con `{"servizio":`.

---

## Parte D – Nel browser (Ctrl+F5)

**D.1** **Patrimonio → Sedi** e **Contratti**: gli elenchi mostrano gli stessi numeri di prima.
- **Se sono vuoti:** fermati e dimmelo subito (B.10).

**D.2** **Amministrazione → Configurazione → Stato dei servizi → Controlla di nuovo**.
- **Esito giusto:** «Database NocoBase» non c'è più; «Database di AURA» è verde.

**D.3** **BIM → Sedi**: spegni **Distretto** e **Territorio**, poi scegli un comune.
- **Esito giusto:** l'elenco si restringe ogni volta. Dove non ci sono modelli si legge «Modelli non presenti» e l'icona non c'è.

**D.4** **BIM → Modelli**: dal menu del modello degli impianti cambia la disciplina in **Impianti (tutti)**.

**D.5** **BIM → Verifica progetto** con i due modelli Duplex aperti: **Cerca le interferenze**, gruppo A l'architettura, gruppo B gli impianti, tolleranza 10.
- **Esito giusto:** entro un minuto si apre l'elenco con 760 interferenze. Clic su una: nel modello restano i due elementi, rosso e blu.
- **Se resta «in coda»** per più di due minuti, o c'è un errore: mandami la scritta che vedi sotto la verifica.

**D.6** Da un'interferenza crea la segnalazione, poi aprila in **Cantiere e BCF → Segnalazioni**.

**D.7** **BIM → Visualizzatore**: premi il primo pulsante a destra (due frecce).
- **Esito giusto:** si apre una finestra con il nome della sede, le classi a sinistra e le proprietà a destra. Spostala, cambia pagina in AURA: resta.
- **Se dice che il browser l'ha bloccata:** nella barra dell'indirizzo consenti le finestre a comparsa per AURA e riprova.

**D.8** **BIM → Visualizzatore → Contesto → Mostra i dintorni della sede**, su una sede con le coordinate.
- **Esito giusto:** in 10-20 secondi compaiono l'ortofoto e gli edifici vicini, con il numero di edifici nel pannello. **Inquadra i dintorni** li fa vedere tutti.
- **Se dice che la sede non ha le coordinate:** si aggiungono in Patrimonio, nella scheda della sede.
- **Se dice che i file o gli edifici non arrivano:** mandami la scritta del pannello.

**D.9** Nel pannello **Contesto** cambia **Rotazione dal nord** e, se serve, **Est** e **Nord**; poi **Salva per tutti**, chiudi e riapri il modello.
- **Esito giusto:** «Posizione corretta a mano e salvata.» e il modello resta dove l'hai messo. **Torna alla posizione automatica** toglie la correzione.
- I Duplex di prova stanno in America: è giusto leggere che le loro coordinate sono lontane e non si usano.

**D.10** **Patrimonio → Mappa → Modello**: edifici e tetti si vedono come prima.

**D.11** **Archivi → Server MCP**: le voci sono su due righe, senza casella a discesa.

**D.12** **Procedimento → Fasi → Scegli** (o **Cambia**).
- **Esito giusto:** nell'elenco ci sono solo contratti di lavori. Lo stesso nella casella «Contratto» di **Quadro economico**.

**D.13** Da amministratore: **Prev. incendi → Riferimenti → Gruppo di lavoro**, clic sulla cella **Utente di AURA** e scrivi l'inizio di un cognome.
- **Esito giusto:** si apre l'elenco con cognome, nome e nome utente; scegliendo, si salva il nome utente.
- **Se una persona non c'è:** deve prima entrare una volta in AURA con il suo utente di rete.
- **Se un nome compare prima del cognome:** dimmi com'è scritto, serve a correggere la regola.

**Cosa mandarmi:** esiti di B.1, B.2, B.9, B.7b, C.7 e D.1-D.13.
