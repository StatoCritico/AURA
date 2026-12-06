# Aggiornamento del 6/12/2026 – istruzioni passo per passo

**Cosa contiene:** riservatezza (Amministrazione → Riservatezza), sicurezza (SSRF, prompt, credenziali SISTER),
Amministrazione → Stato dei servizi, AURA come server MCP con calcoli, EUR-Lex e OpenGA, monitoraggio normativo
(Archivi → Aggiornamenti e avvisi), cronologia del contratto, prova della chiamata di funzioni del modello.
Dettagli nel `CHANGELOG.md` alla data 06/12/2026.

**Tempo:** circa 1 ora in tutto (parte A 5 minuti, parte B 20-30 minuti, parte C 10 minuti, parte D 20-30 minuti).

**Regole:** un comando per passo; esegui il passo successivo solo se l'esito è quello giusto; se qualcosa va
male, fermati e mandami il testo che vedi. Non mandarmi mai password o chiavi.

**Il file `.env` di datitec non va cambiato:** tutte le impostazioni nuove sono facoltative e senza valore lasciano
il comportamento di oggi (un solo modello, quello interno del gateway).

---

## Parte A – Sul PC: applicare l'aggiornamento e pubblicarlo su GitHub

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Scarica `AURA_aggiornamento_0612.patch` dalla chat e lascialo nella cartella **Download**.
- **Esito giusto:** il file è in `Download` e pesa circa 1 MB.

**A.2 Entra nella cartella del progetto**
```powershell
cd $env:USERPROFILE\Documents\claude\pj\AURA
```
- **Esito giusto:** nessun messaggio; il prompt finisce con `pj\AURA>`.
- **Se va male:** se dice che il percorso non esiste, mandami il messaggio.

**A.3 Guarda lo stato della cartella**
```powershell
git status --short
```
- **Esito giusto:** al massimo queste cinque righe con ` M` (differiscono solo nei fine riga):
  `CHANGELOG.md`, `frontend/src/lib/ui/patrimonio/mappa_page.dart`, `frontend/src/test/mappa_patrimonio_test.dart`,
  `frontend/src/web/mappa3d/aura_mappa.js`, `progettazione/aura_patrimonio.md`. Se non compare nulla, salta al passo A.5.
- **Se va male:** se compaiono altri file, fermati e mandami l'elenco.

**A.4 Riporta quei cinque file com'erano**
```powershell
git restore CHANGELOG.md frontend/src/lib/ui/patrimonio/mappa_page.dart frontend/src/test/mappa_patrimonio_test.dart frontend/src/web/mappa3d/aura_mappa.js progettazione/aura_patrimonio.md
```
- **Esito giusto:** nessun messaggio.

**A.5 Controlla che la cartella sia pulita**
```powershell
git status
```
- **Esito giusto:** `On branch v1` e `nothing to commit, working tree clean`.
- **Se va male:** mandami l'uscita.

**A.6 Applica l'aggiornamento**
```powershell
git am --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_aggiornamento_0612.patch"
```
- **Esito giusto:** `Applying: Aggiornamento del 6/12: riservatezza, sicurezza, …`.
- **Se va male:** esegui `git am --abort` e mandami il messaggio che avevi visto.

**A.7 Controlla l'ultimo commit**
```powershell
git --no-pager log --oneline -2
```
- **Esito giusto:** prima riga `… Aggiornamento del 6/12: …`, seconda riga `897ccd6 Mappa: retino a velatura uniforme …`.
  **Annota il codice di 7 caratteri della prima riga:** serve al passo B.4.

**A.8 Pubblica su GitHub**
```powershell
git push
```
- **Esito giusto:** l'ultima riga contiene `v1 -> v1`.
- **Se va male:** mandami il messaggio (non riprovare con opzioni come `--force`).

---

## Parte B – Su datitec: migrazioni, immagini, riavvio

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

**B.3 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** un elenco di file cambiati e `Fast-forward`.
- **Se va male:** se parla di modifiche locali o conflitti, fermati e mandami l'uscita.

**B.4 Controlla il commit**
```bash
git log --oneline -1
```
- **Esito giusto:** lo stesso codice annotato al passo A.7, con `Aggiornamento del 6/12`.

**B.5 Esegui le migrazioni del database** (otto file, tutti rieseguibili)
```bash
for f in deploy/k8s/sql/0082_riservatezza.sql deploy/k8s/sql/0083_registro_uscite.sql deploy/k8s/sql/0084_server_mcp_esterno.sql deploy/k8s/sql/0087_mcp_chiavi.sql deploy/k8s/sql/0088_mcp_chiamate.sql deploy/k8s/sql/0089_avvisi_normativi.sql deploy/k8s/sql/0090_temi_sorvegliati.sql deploy/k8s/sql/0092_riservatezza_pseudonimi.sql; do sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < "$f" && echo "ok $f"; done
```
- **Esito giusto:** otto righe `ok deploy/k8s/sql/…`. L'avviso «Using a password on the command line interface can be
  insecure» va ignorato.
- **Se va male:** fermati (non andare a B.6) e mandami la riga dell'errore con il nome del file.

**B.6 Ricostruisci le immagini di frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** l'ultima parte dell'uscita dice `Built` (o `naming to …`) per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.7 Ricostruisci l'immagine di normattiva-sync**
```bash
sudo docker compose --profile job build normattiva-sync
```
- **Esito giusto:** `Built` senza `ERROR`.

**B.8 Riavvia i servizi con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** righe `Recreated` / `Started` per frontend, api e worker.

**B.9 Controlla che siano accesi** (aspetta un minuto prima di darlo)
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` e `aura-worker` con `(healthy)`.
- **Se va male:** dai `sudo docker compose logs --tail 80 api worker` e mandami l'uscita.

---

## Parte C – Nel browser: prove

Apri AURA, accedi come amministratore e premi **Ctrl+F5**. Per ogni prova annota cosa vedi.

**C.1 Amministrazione → Stato dei servizi**
- **Esito giusto:** l'elenco dei servizi con lo stato. Mandami le righe che non sono verdi, con il loro «Cosa fare».

**C.2 Amministrazione → Riservatezza**
- **Esito giusto:** modalità «bilanciata»; modello interno configurato, modello esterno «non configurato»;
  pseudonimizzazione attiva; registro delle uscite vuoto.
- Nella prova del riconoscitore incolla la frase inventata `Il sig. Mario Rossi, codice fiscale RSSMRA80A01H501U, chiede…`
  e premi «Prova»: deve riconoscere il codice fiscale.

**C.3 Archivi → Server MCP**
- **Esito giusto:** Normattiva «Interno», gli altri «Esterno»; c'è la riga «AURA (questo server)», spenta.

**C.4 Archivi → Monitor convenzioni**
- Prova ad aggiungere la pagina `http://127.0.0.1/`.
- **Esito giusto:** messaggio rosso «Indirizzo non consentito…». Non salvarla.

**C.5 Archivi → Aggiornamenti**
- **Esito giusto:** tre sottoschede: Fonti, Temi sorvegliati, I miei avvisi normativi.

**C.6 Contratti → apri un contratto che ha la cartella → sottoscheda Cronologia**
- **Esito giusto:** eventi divisi per anno, ognuno con la sua fonte.
- Mandami un esempio di evento con data o tipo sbagliati, se ne vedi.

**C.7 Menu utente** (in basso a sinistra)
- **Esito giusto:** ci sono le voci «Avvisi normativi» e «Chiavi per strumenti MCP».

**C.8 Funzioni di sempre**
- Verifica di un atto e una domanda all'assistente.
- **Esito giusto:** funzionano come prima.

---

## Parte D – Su datitec: prova della chiamata di funzioni del modello

Serve a decidere l'aggiornamento dell'assistente. Non scrive nel database e non cambia AURA. La chiave LiteLLM non
viene mai mostrata. Tutti i passi in **SSH su datitec**, dalla cartella `/srv/aura` (passo B.2).

**D.1 Prova breve** (1-2 minuti)
```bash
sudo docker compose exec api python deploy/manutenzione/prova_chiamata_funzioni.py --ripetizioni 1 --casi atto_nominato,nessuno_strumento
```
- **Esito giusto:** `Gateway raggiungibile (risposta in … s)`, due righe di casi, la tabella e una riga `GIUDIZIO: …`
  (qui il giudizio non conta).
- **Se va male:**
  - `PROVA NON ESEGUITA: … (HTTP 401)` o `403`: la chiave non è accettata; mandami la riga e fermati.
  - `PROVA NON ESEGUITA: … (rete)` o `(tempo scaduto)`: mandami la riga e fermati.
  - righe `chiamata non riuscita (HTTP 400)`: il gateway rifiuta gli strumenti; va bene, prosegui con D.2.

**D.2 Guarda se il server MCP Normattiva è acceso**
```bash
sudo docker compose --profile mcp ps mcp-normattiva-adellorto --format '{{.Name}} {{.Status}}'
```
- **Esito:** se compare `aura-mcp-normattiva-adellorto Up …` al passo D.3 usa il comando **B**, altrimenti il
  comando **A**. Non accenderlo apposta.

**D.3 Prova completa** (10-30 minuti; non chiudere la finestra SSH). Dai **un solo** comando, A oppure B.

Comando A (server MCP spento):
```bash
sudo docker compose exec api python deploy/manutenzione/prova_chiamata_funzioni.py
```
Comando B (server MCP acceso):
```bash
sudo docker compose exec api python deploy/manutenzione/prova_chiamata_funzioni.py --normattiva-mcp http://mcp-normattiva-adellorto:8000/mcp
```
- **Esito giusto:** una riga per tentativo, la tabella con una riga per caso, la riga `GIUDIZIO: ADATTO`,
  `ADATTO CON LIMITI` o `NON ADATTO`, e `Dettagli in /tmp/prova_chiamata_funzioni.json`. Qualunque giudizio va
  bene: **copia tutto il testo dalla tabella in giù** per mandarmelo.
- **Se la connessione cade a metà:** ricollegati (B.1, B.2) e ripeti D.3.

**D.4 Porta fuori dal contenitore il file dei dettagli**
```bash
sudo docker compose cp api:/tmp/prova_chiamata_funzioni.json /tmp/prova_chiamata_funzioni.json
```
- **Esito giusto:** nessun errore.
- **Se va male:** se dice che il file non esiste, D.3 non è arrivata in fondo: mandami le ultime righe che vedevi.

**D.5 Rendi il file leggibile**
```bash
sudo chmod 644 /tmp/prova_chiamata_funzioni.json
```
- **Esito giusto:** nessun messaggio.

**D.6 Esci da datitec**
```bash
exit
```

**D.7 Scarica il file sul PC** (in PowerShell sul PC)
```powershell
scp biancop@docker-app1-rn.auslromagna.it:/tmp/prova_chiamata_funzioni.json $env:USERPROFILE\Downloads\
```
- **Esito giusto:** il file `prova_chiamata_funzioni.json` nella cartella Download.

---

## Cosa mandarmi alla fine

| Passo | Cosa |
|---|---|
| A.8 | l'ultima riga di `git push` |
| B.5 | le otto righe `ok …` (o l'errore) |
| B.9 | lo stato dei contenitori |
| C.1-C.8 | cosa hai visto, in particolare le righe non verdi dello Stato dei servizi |
| D.3 | il testo dalla tabella in giù, con il giudizio |
| D.7 | il file `prova_chiamata_funzioni.json` |
| — | se lo sai: quale modello c'è oggi dietro `risposte` in LiteLLM (nome e versione) |

## Se dopo l'aggiornamento AURA non funziona

Tornare alla versione precedente (SSH su datitec, da `/srv/aura`). Le migrazioni aggiungono solo tabelle e colonne
e possono restare. Fallo solo se te lo dico io o se AURA è ferma.

1. `sudo git checkout 897ccd6`  → esito: `HEAD is now at 897ccd6 …`
2. `sudo docker compose build frontend api worker`  → esito: `Built`
3. `sudo docker compose up -d`  → esito: `Recreated` / `Started`
4. Mandami l'uscita di `sudo docker compose logs --tail 80 api worker` dell'aggiornamento non riuscito, se ce l'hai.

## Decisioni che restano aperte (non servono per l'aggiornamento)

- Dare almeno «Mostra» su Archivi → Aggiornamenti a RUP e Tecnici (Amministrazione → Gruppi).
- Servizio visure: resta spento fino a un esito scritto sui termini d'uso SISTER e su un'utenza dedicata
  (LEGGIMI datitec, parte O).
- Chiedere all'IT se datitec esce verso Internet attraverso un proxy.
- Con il responsabile della protezione dei dati: se, in modalità bilanciata, un testo con soli dati deboli possa
  andare a un modello esterno dopo la pseudonimizzazione.
