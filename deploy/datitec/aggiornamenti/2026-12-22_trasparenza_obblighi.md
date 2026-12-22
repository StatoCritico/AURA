# Aggiornamento del 22/12/2026 – Trasparenza: obblighi, scadenze e contratti pubblicati; avviso se il modello di IA è fermo (migrazione 0134) – istruzioni passo per passo

**Che cosa cambia**

- **Trasparenza → Obblighi** (scheda nuova, la prima): i nove obblighi di pubblicazione dell'ufficio tecnico con norma,
  responsabile, scadenza, ultima pubblicazione e pagina del sito. Il worker rilegge le pagine ogni notte dalle 4, o
  subito con «Controlla ora il sito». Fuori per tua decisione: art. 41 e canoni di locazione.
- **Trasparenza → Contratti pubblicati** (scheda nuova): i CIG dei contratti di AURA dal 2024 confrontati con quelli del
  vecchio sito: non trovati, con segnalazioni, senza CIG, righe del sito da controllare; «Da non pubblicare» con il
  motivo; **Excel** con le colonne del nuovo portale.
- **E-mail del lunedì** con quello che è scaduto, in scadenza o da guardare: ai destinatari «Scadenze della trasparenza»
  (Amministrazione → Gruppi → Destinatari delle e-mail; senza scelte, al gruppo Amministrativi) e al responsabile
  scritto in ogni obbligo.
- **Chi la vede:** le due schede nascono con il permesso che ogni gruppo ha su Contratti e non chiedono il ruolo
  trasparenza. **La voce Trasparenza comparirà quindi anche a gruppi che oggi non la vedono** (solo con queste due
  schede). Si cambia in Amministrazione → Gruppi.
- **Avviso se il modello di IA interno è fermo**: il worker lo prova ogni 5 minuti; se non risponde da più di 60 minuti
  manda un'e-mail agli amministratori, la ripete ogni 24 ore e avvisa quando torna. Solo il modello interno, solo se è
  configurato. Destinatari: tipo «Modello di IA fermo» (senza scelte, gruppo Admin). La prova vede solo il modello
  linguistico, non embedding e reranker.
- **Archivi → Pacchetti**: nell'anteprima, «Applica lo standard» si chiama ora **«Applica il pacchetto»**. Fa la stessa
  cosa: la voce del pacchetto sostituisce quella dell'ente.
- Guida del sito: corretto l'esempio dell'art. 37, che non è fra gli schemi delle Verifiche ANAC.
- **Database:** migrazione **0134** (tre tabelle nuove, nessuna modifica a quelle esistenti). Si ricostruiscono
  **frontend, api e worker**. Nel `.env` non serve nulla (facoltative: `TRASPARENZA_ORA_CONTROLLO`, `TRASPARENZA_EMAIL`,
  `MODELLO_AVVISO_MINUTI`).

**Provato:** migrazione 0134 e file degli indirizzi su MySQL 8.0.46, anche ripetuti; test di common, api, worker e
Flutter; struttura e pagine dei due siti controllate dal browser del PC. **Da provare qui:** la lettura dei due siti da
datitec, che dal cloud non è possibile (passo B.8).

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male (anche un numero
diverso da quello atteso), fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude

Claude controlla che v1 su GitHub sia ancora **cdc032a**, pubblica il commit e riallinea `pj\AURA` del PC. Ti comunica
il codice del commit pubblicato.

---

## Parte B – Su datitec (SSH)

**B.1 Entra nella cartella di AURA e annota la versione**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `cdc032a` oppure con `c61f3f1`: **scrivila da parte**.
  - Con `c61f3f1` non hai ancora installato i «Modelli da verificare»: questa sequenza installa anche quelli (stesse
    immagini, nessuna migrazione in più). Alla fine fai la parte C di `2026-12-22_modelli_da_verificare.md`.
- **Se va male:** con un altro codice fermati e mandami la riga.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `deploy/k8s/sql/0134_trasparenza_sito.sql`.

**B.3 Esegui la migrazione 0134**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0134_trasparenza_sito.sql && echo "ok 0134"
```
- **Esito giusto:** l'avviso sulla password (da ignorare), una riga `tabelle della trasparenza | 3`, poi `ok 0134`.
- **Se va male:** mandami il messaggio (la migrazione si può rilanciare).

**B.4 Scrivi gli indirizzi delle pagine dell'AUSL**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/datitec/aggiornamenti/2026-12-22_trasparenza_indirizzi.sql && echo "ok indirizzi"
```
- **Esito giusto:** `obblighi con indirizzo | 9`, poi `ok indirizzi`. Si può ripetere: non cambia gli indirizzi corretti
  a mano.

**B.5 Ricostruisci frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.

**B.6 Riavvia**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Recreated` / `Started` per frontend, api e worker.

**B.7 Aspetta un minuto e controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up`, `aura-api` `(healthy)`; poi `200`.
- **Se va male:** `sudo git checkout <codice di B.1>`, rifai B.5-B.6, poi `sudo git checkout v1`, e mandami
  `sudo docker compose logs --tail 80 api worker`. Le tabelle della 0134 non danno fastidio alla versione vecchia.

**B.8 Controlla che il worker raggiunga i due siti**
```bash
sudo docker compose exec worker python -c "import httpx; [print(u, httpx.get('https://'+u, timeout=30, follow_redirects=True).status_code) for u in ('amministrazionetrasparente.auslromagna.it/amministrazione-trasparente','auslromagna.trasparenza-valutazione-merito.it/web/trasparenza')]"
```
- **Esito giusto:** due righe che finiscono con `200`.
- **Se va male:** mandami il messaggio: il server non esce verso quel sito, o il certificato non è riconosciuto. Il resto
  di AURA funziona lo stesso.

**B.9 Controlla che la prova del modello sia attiva**
```bash
sudo docker compose logs --since 15m worker | grep -i "modello di IA interno"
```
- **Esito giusto:** una riga «Controllo del modello di IA interno (…): e-mail se non risponde da più di 60 minuti» e una
  «Modello di IA interno (…): risponde».
- **Se dice «non risponde»:** il controllo funziona ma il modello è fermo: guarda i servizi sul DGX.
- **Se dice «spento (modello interno non configurato)»:** mandami la riga.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Obblighi**
**Trasparenza → Obblighi**, qualche minuto dopo B.6 (la prima lettura parte da sola; gli affidamenti sono circa 3.000).
- **Esito giusto:** nove righe con la data dell'ultimo controllo. Gli affidamenti diretti con circa 3.000 elementi.
  Mi aspetto **Pagina vuota** su «Tempi, costi e indicatori delle opere», e l'elenco **CUP** con ultima pubblicazione di
  gennaio 2026.
- **Se va male:** se una riga dice «Pagina non letta», mandami il motivo scritto sotto.

**C.2 Responsabili**
Con la matita scrivi il responsabile e la sua e-mail negli obblighi che vuoi seguire.
- **Esito giusto:** il nome compare nella riga.

**C.3 Contratti pubblicati**
**Trasparenza → Contratti pubblicati**.
- **Esito giusto:** i conteggi in alto e l'elenco «Non trovati sul sito». Prendi **tre** contratti dell'elenco e cerca il
  CIG con **Cerca sul sito**: non deve comparire.

**C.4 Excel per il portale**
Premi **Excel per il portale**.
- **Esito giusto:** si scarica un foglio con tipo di atto, oggetto, CIG, operatori, link. Tipo di atto, operatori
  consultati e link alla piattaforma sono da completare.

**C.5 Permessi**
**Amministrazione → Gruppi**: controlla, sotto Trasparenza, chi ha **Obblighi** e **Contratti pubblicati**; metti
**Inattivo** ai gruppi che non devono vederle.

**C.6 Pacchetti**
**Archivi → Pacchetti**: carica un pacchetto (per esempio quello dei modelli) e guarda l'anteprima.
- **Esito giusto:** nella casella dell'azione compare **«Applica il pacchetto»**. Se era solo una prova premi **Annulla**.

**C.7 Chi riceve l'avviso del modello fermo**
**Amministrazione → Gruppi → Destinatari delle e-mail**, tipo **«Modello di IA fermo»**.
- **Esito giusto:** il tipo c'è. Scegli gli utenti che devono riceverlo e premi **Salva**; se non scegli nessuno va al
  gruppo Admin: controlla che quegli utenti abbiano l'e-mail (l'utente locale `admin` può non averla).

**Cosa mandarmi:** esiti di B.1, B.3, B.4, B.7, B.8 e B.9, i conteggi di C.3 e una schermata di C.1.
