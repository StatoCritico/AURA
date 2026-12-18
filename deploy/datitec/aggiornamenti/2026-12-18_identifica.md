# Aggiornamento del 18/12/2026 – Patrimonio → Identifica, codici Belfiore dall'ISTAT, vista Modello (tetti e finestre, tetti disegnati dagli utenti) – istruzioni passo per passo

**Cosa contiene**
- **Patrimonio → Identifica** (voce nuova del menu, permesso «Mostra / Usa / Inattivo» come le altre): si sceglie una
  sede (anche una senza punto, come 6OCA), la mappa carica le particelle catastali attorno e le colora (azzurro = della
  sede, verde = da aggiungere, rosso = da togliere, arancio = di un'altra sede). **Clic** su una particella la aggiunge
  o la toglie, **clic su un edificio** sceglie la sua particella, **Maiusc + trascinamento** ne sceglie tante insieme,
  il **segnaposto** si trascina per spostare il punto della sede. Per le particelle da aggiungere si scrivono i
  subalterni (es. `1-5, 8`; vuoto = una riga senza subalterno). **Anteprima e conferma** elenca le operazioni con le
  caselle e le scrive **subito nella tabella catasto** (righe nuove, righe chiuse), con la facoltà di chiedere le
  visure delle particelle aggiunte. Il contorno della sede si ricalcola subito. Nella scheda di una sede c'è anche il
  pulsante **«Correggi sulla mappa»**.
- **Contorni più giusti:** le particelle scelte con Identifica si disegnano sempre, anche lontane dal punto; quelle
  tolte non tornano più (neanche come «particella del punto»); le particelle della tabella catasto si cercano con il
  **codice Belfiore** del loro comune (niente più particelle omonime di un comune vicino); se alcune non si trovano,
  l'esito è «parziale» e Identifica le elenca.
- **Codici Belfiore dall'ISTAT:** il worker scarica l'elenco ufficiale dei comuni dell'ISTAT **ogni 7 giorni**; finché
  non l'ha scaricato vale una copia inclusa in AURA (7.896 comuni al 18/12/2026).
- **Vista «Modello»** (Mappa, Manutenzione, Energia, Identifica): da vicino (zoom 15) gli edifici disegnati come nei
  «Modelli 3D» di EuGEnio, con i **tetti** e le **finestre** indicative (**1/8 della superficie in pianta per piano**,
  1,20 × 1,50 m sui lati esposti), ombre e luci di notte. Tetti, in ordine: quello **disegnato da un utente**, poi le
  stime di EuGEnio: rilievo, **LiDAR** (oggi la costa da Cesenatico a Cattolica: falde e tetti piani misurati), colmo del
  DB topografico, tetto ipotizzato (22° in pianura, 32° in montagna; piani capannoni e corpi grandi). Pulsante «Tetti»:
  scelti e stimati / solo scelti / tutti piani; casella «Finestre».
- **Coperture: tetti disegnati dagli utenti** (pannello in alto a destra nella vista Modello): **Tegola**, forma
  (automatica, a capanna, a padiglione, a una falda, piano) e inclinazione; clic su un edificio = gli dà quel tetto,
  secondo clic = torna alla stima. **AURA li salva e li ricorda** per tutti gli utenti, in tutte le mappe; **Esporta** e
  **Importa** (anche i file esportati da EuGEnio). Per disegnare serve «Usa» su Mappa, Identifica, Manutenzione o
  Energia.

**Migrazione:** **0111** (tabelle nuove `catasto_mappa` e `tetti_scelti`, nessuna modifica alle altre).

**Ramo:** `aura/identifica`, **non pubblicato** (decisione dell'utente del 18/12: si pubblica solo dopo il via). La
patch `AURA_identifica_1812.patch` è un commit sopra **12603e4** (v1 di GitHub, «Migrazione 0110 …»).

**Per l'IT:** il contenitore **worker** deve raggiungere `https://www.istat.it` (elenco dei comuni); i PC devono già
raggiungere `eugenio.statocritico.it` (edifici 3D, ora anche per la vista Modello).

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami
il testo che vedi.

---

## Parte A – Sul PC: il ramo locale, senza pubblicarlo (adesso)

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Scarica `AURA_identifica_1812.patch` dalla chat e lasciala nella cartella **Download**.
- **Esito giusto:** il file è in `Download`.

**A.2 Entra nella cartella del progetto**
```powershell
cd $env:USERPROFILE\Documents\claude\pj\AURA
```
- **Esito giusto:** il prompt finisce con `pj\AURA>`.

**A.3 Controlla lo stato della cartella**
```powershell
git status
```
- **Esito giusto:** `On branch v1` e nessun file modificato (i file **non tracciati**, come `cig/` o `modelli/`, non
  danno fastidio): salta ad A.6.
- **Se compaiono file modificati** (`modified: …`): vai ad A.4.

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

**A.6 Controlla da dove partiamo**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** inizia con `12603e4 Migrazione 0110: codice unico dei contratti`.
- **Se va male:** un altro codice: fermati e mandamelo.

**A.6b (solo se avevi già applicato la patch delle 17:15)** Se `git branch --list aura/identifica` stampa il ramo,
toglilo con `git branch -D aura/identifica`: la patch nuova (delle 18:45, con i tetti disegnati) lo sostituisce.

**A.7 Crea il ramo locale**
```powershell
git switch -c aura/identifica
```
- **Esito giusto:** `Switched to a new branch 'aura/identifica'`.

**A.8 Applica la patch**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_identifica_1812.patch"
```
- **Esito giusto:** `Applying: Patrimonio → Identifica …`, senza errori.
- **Se va male:** `git am --abort`, poi `git switch v1` e `git branch -D aura/identifica`, e mandami il messaggio.

**A.9 Controlla il commit**
```powershell
git --no-pager log --oneline -2
```
- **Esito giusto:** in alto `… Patrimonio → Identifica …`, sotto `12603e4 …`.

**A.10 Torna su v1** (il ramo resta sul PC; **non** fare `git push`)
```powershell
git switch v1
```
- **Esito giusto:** `Switched to branch 'v1'`.

Fine della parte A. **Le parti B e C si fanno solo dopo il tuo via**, quando il ramo sarà unito a v1 e pubblicato
(ti darò io i passi dell'unione, insieme agli altri rami aperti).

---

## Parte B – Su datitec (dopo l'unione in v1): migrazione, immagini, riavvio

Tutti i passi in **SSH su datitec**, nella cartella `/srv/aura`.

**B.1 Entra nella cartella di AURA**
```bash
cd /srv/aura
```

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `deploy/k8s/sql/0111_identifica.sql`.

**B.3 Esegui la migrazione 0111**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0111_identifica.sql && echo "ok 0111"
```
- **Esito giusto:** due tabelline, con `catasto_mappa` e con `tetti_scelti`, e poi `ok 0111`.
- **Se va male:** mandami il messaggio (la migrazione si può rilanciare).

**B.4 Ricostruisci le immagini di frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.5 Riavvia**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Recreated` / `Started` per frontend, api e worker.

**B.6 Controlla che siano accesi** (aspetta un minuto)
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`.
- **Se va male:** `sudo docker compose logs --tail 80 api worker` e mandami l'uscita.

**B.7 Controlla che il worker abbia scaricato i codici dei comuni** (due minuti dopo il riavvio)
```bash
sudo docker compose logs worker | grep -i "belfiore"
```
- **Esito giusto:** `Codici Belfiore dei comuni aggiornati dall'ISTAT: 7896 comuni, …`.
- **Se va male:** se compare `non aggiornati` con un errore di rete, il worker non raggiunge `www.istat.it`: Identifica
  funziona lo stesso con la copia inclusa; mandami la riga (va chiesto all'IT di aprire il dominio).

---

## Parte C – Nel browser: prove

Apri **https://aura.auslromagna.it** e ricarica con **Ctrl+F5**.

**C.1 La voce c'è**
Apri **Patrimonio**.
- **Esito giusto:** dopo «Mappa» c'è la scheda **Identifica**. In **Amministrazione → Gruppi** la voce
  «Patrimonio → Identifica» ha il suo permesso (all'inizio «Mostra» per i gruppi diversi da Admin: dai «Usa» a chi
  deve correggere).

**C.2 Una sede con il punto: Cesenatico (4MAR)**
In Identifica scrivi `4MAR` nella casella in alto e scegli la sede.
- **Esito giusto:** la mappa va sulla sede, compare il segnaposto rosso, e dopo 5-20 secondi le particelle attorno
  (bordi bianchi con foglio/numero da vicino); quelle della sede in azzurro. A destra: righe del catasto della sede e
  l'esito del contorno (se «parziale», l'elenco delle particelle non trovate).
- **Se va male:** mandami il testo sotto la riga dei comandi («Particelle non caricate: …»).

**C.3 Scelta delle particelle**
Fai clic su una particella che manca (diventa verde), su una sbagliata della sede (diventa rossa), poi tieni
**Maiusc** e trascina un rettangolo su altre particelle.
- **Esito giusto:** a destra si riempiono «Da aggiungere» e le righe barrate «da togliere».

**C.4 Anteprima** (non confermare ancora, se non vuoi)
Scrivi i subalterni di una particella (es. `1-3`) e premi **Anteprima e conferma…**.
- **Esito giusto:** l'elenco delle operazioni con le caselle (righe nuove del catasto con i subalterni, righe da
  chiudere, particelle nel contorno o fuori) e gli avvisi (es. particella anche di un'altra sede). Con «Mostra» il
  pulsante Conferma è spento.

**C.5 Conferma** (con «Usa»)
Togli le caselle che non vuoi e premi **Conferma**.
- **Esito giusto:** un messaggio «Fatto: …», il contorno della sede si ridisegna e in **Patrimonio → Catasto** (sede
  4MAR) compaiono le righe nuove (origine «aura»); quelle chiuse non compaiono più.

**C.6 Una sede senza punto: Cattolica (6OCA)** (se 6OCA ha già il punto, prova un'altra sede «senza punto»)
Scegli `6OCA`.
- **Esito giusto:** la mappa va sul comune; porta la mappa sull'ospedale, premi **Punto al centro della mappa**,
  sistema il segnaposto trascinandolo, poi scegli le particelle e conferma (l'operazione «Sede: punto spostato» è
  nell'anteprima).

**C.7 Vista Modello**
In **Patrimonio → Mappa** vai su un ospedale, avvicinati (zoom 15 o più) e premi **Modello**.
- **Esito giusto:** dopo qualche secondo (la prima volta si scarica three.js, 2 MB) gli edifici vicini hanno muri,
  tetti (piani o a falde) e finestre; in basso «Modello: ☑ Finestre · Tetti: stimati». Di sera le finestre sono
  accese.
- **Se va male:** mandami l'avviso in alto a sinistra sulla mappa.

**C.8 Tetti disegnati** (con «Usa» su Mappa)
Sempre nella vista Modello, nel riquadro **Coperture** in alto a destra scegli «a padiglione» e `30`, premi **Tegola** e
fai clic su un edificio piano.
- **Esito giusto:** l'edificio prende il tetto a padiglione e sotto compare «Tetto a padiglione di 30°, salvato in
  AURA». Ricarica la pagina (Ctrl+F5), torna lì in vista Modello: il tetto c'è ancora; lo vede anche un collega. Un
  secondo clic con la stessa scelta lo riporta alla stima. **Esc** spegne la tegola.
- **Se va male:** mandami il testo sotto i pulsanti del riquadro.

**C.9 Costa: tetti dal LiDAR**
Vai sul centro di Cattolica (o sull'ospedale 6OCA) in vista Modello.
- **Esito giusto:** molti tetti a falde e alcuni piani misurati dal rilievo LiDAR della costa, senza disegnarli.

---

## Variabili facoltative (in `.env`, non servono)

| Variabile | Predefinita | Significato |
|---|---|---|
| `PATRIMONIO_ISTAT_COMUNI_URL` | elenco dei comuni dell'ISTAT | indirizzo del CSV con codici ISTAT e Belfiore |
| `PATRIMONIO_ISTAT_GIORNI` | `7` | ogni quanti giorni il worker lo riscarica; `0` lo spegne (resta la copia inclusa) |

## Se dopo l'aggiornamento qualcosa non va

La migrazione 0111 crea solo una tabella nuova: senza di essa la mappa funziona come prima e Identifica lo dice
(«manca la migrazione 0111»). Mandami il messaggio che vedi.
