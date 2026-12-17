# Aggiornamento del 18/12/2026 (sera) – RUP: codici fiscali con spazi, correzioni dell'amministratore, Unisci RUP; righe delle tabelle – istruzioni passo per passo

**Cosa contiene**

- **Codici fiscali giusti segnati come sbagliati** (es. `MNTLSN61P57C574X`): il documento aveva spazi o caratteri
  invisibili in mezzo (Word ne lascia: spazio unificatore, trattino morbido, spazio a larghezza zero). Ora AURA li
  toglie da sola, sia leggendo il documento sia nella correzione al volo: non serve più copiarli e incollarli.
- **Scheda Contratti → RUP**:
  - **l'amministratore** modifica tutti i campi, anche **Nome e cognome** (della tabella RUP) e **E-mail**; cambiando
    l'e-mail, i contratti del RUP passano alla nuova (e vanno subito a Bitrix24 se il webhook è attivo);
  - cambiando **Nome** o **Cognome** si aggiorna anche «Nome e cognome» (e il nome per i documenti);
  - nuovo pulsante **«Unisci RUP…»** (solo amministratore) per la stessa persona inserita due volte.
- **Tabelle (tutte le schede con elenco)**: al passaggio del mouse ora si evidenziano tutte le righe, anche quelle a
  fondo grigio e quella selezionata (prima su quelle l'evidenziazione non si vedeva).

Nessuna migrazione, nessun cambio al file `.env`. Cambiano le immagini di **frontend** e **api**.

**Prima:** devono essere applicate le patch del 17/12 (`AURA_rup_created_at_1712.patch`) e del 18/12
(`AURA_rup_correzioni_gruppi_1812.patch`).

**Tempo:** circa 20 minuti.

**Regole:** un comando per passo; esegui il passo successivo solo se l'esito è quello giusto; se qualcosa va male,
fermati e mandami il testo che vedi.

---

## Parte A – Sul PC: applicare e pubblicare

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Scarica `AURA_rup_unisci_1812.patch` dalla chat e lascialo nella cartella **Download**.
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
- **Esito giusto:** `… (HEAD -> v1, origin/v1, …) RUP: correzioni al volo nell'anteprima …`.
- **Se va male:** se è un'altra riga, fermati e mandamela.

**A.5 Applica**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_rup_unisci_1812.patch"
```
- **Esito giusto:** `Applying: RUP: codici fiscali con caratteri in mezzo, …`, senza errori.
- **Se va male:** esegui `git am --abort` e mandami il messaggio che avevi visto.

**A.6 Pubblica su GitHub**
```powershell
git push
```
- **Esito giusto:** l'ultima riga contiene `v1 -> v1`.
- **Se va male:** mandami il messaggio (non usare `--force`).

---

## Parte B – Su datitec: immagini e riavvio, con verifica

Tutti i passi in **SSH su datitec**, nella cartella `/srv/aura` (se sei già lì, salta B.1 e B.2).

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
- **Esito giusto:** in alto `… RUP: codici fiscali con caratteri in mezzo, …`, sotto `… RUP: correzioni al volo …`.

**B.6 Ricostruisci le immagini di frontend e api** (alcuni minuti)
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
sudo docker compose logs --tail 300 api frontend > ~/aura_unisci.log; grep -n -i "error\|traceback\|exception" ~/aura_unisci.log | tail -40
```
Mandami l'uscita, poi torna alla versione di prima:
1. `sudo git checkout HEAD~1` → `HEAD is now at … RUP: correzioni al volo …`
2. `sudo docker compose build frontend api` → `Built`
3. `sudo docker compose up -d` → `Recreated` / `Started`

---

## Parte C – Nel browser (come amministratore)

Apri AURA e premi **Ctrl+F5**.

**C.1 Righe delle tabelle**
- **Contratti → RUP**: passa con il mouse sulle righe, anche su quelle a fondo grigio.
- **Esito giusto:** ogni cella si evidenzia; un clic seleziona la riga (fondo azzurro), un doppio clic apre la scheda.

**C.2 Codice fiscale con spazi**
- **Importa o aggiorna RUP** con il file Word, **Rifai l'anteprima**.
- **Esito giusto:** il blocco con `MNTLSN61P57C574X` non è più «Da sistemare» per il codice fiscale (al più un avviso
  azzurro «scritto con spazi o altri caratteri in mezzo»). Chiudi senza importare se non serve.

**C.3 Unisci 7 e 59**
- Nella scheda RUP seleziona con un clic la riga che deve **restare** (di solito quella con i contratti: guarda la
  colonna ID; per esempio la **7**), poi premi **Unisci RUP…**.
- Nel campo «Doppione da unire» scegli la **59** (le righe con lo stesso cognome sono in cima).
- **Esito giusto:** compaiono i contratti di ciascuna (es. «id 7 → 4, id 59 → 0») e, campo per campo, i due valori
  con il pallino su quello proposto. Scegli i valori giusti (per esempio il nome completo con tutti i nomi).
  Se vuoi tenere l'**e-mail** della 59, premi **Scambia chi resta**.
- Premi **Unisci**.
- **Esito giusto:** il messaggio «RUP uniti: resta l'id 7; contratti spostati: …»; nell'elenco la 59 è **non attiva**
  e in «Importato da» c'è «unito nel RUP id 7»; la 7 ha i valori scelti.

**C.4 Modifica a mano di Nome e cognome ed e-mail**
- Seleziona un RUP di prova, fai clic sulla cella **Nome e cognome** e correggila (Invio per salvare); poi sulla cella
  **E-mail**.
- **Esito giusto:** i valori si salvano. Cambiando l'e-mail, i contratti del RUP passano alla nuova (nella scheda di un
  suo contratto il RUP resta lui). Un'e-mail già di un altro RUP viene rifiutata con «per unirli usa «Unisci RUP»».

**C.5 Utente non amministratore** (facoltativo, con un utente con «Usa» sui RUP)
- **Esito giusto:** non c'è il pulsante «Unisci RUP…»; Nome e cognome ed E-mail non si modificano; nome, cognome e gli
  altri campi sì.

**C.6 Riprendi le prove dell'8/12**
- Continua dal passo **C.6** di `2026-12-08_rup.md`.

## Cosa mandarmi

| Passo | Cosa |
|---|---|
| A.6 | l'ultima riga di `git push` |
| B.8-B.9 | lo stato dei contenitori e il codice `200` |
| C.3 | il messaggio dopo «Unisci» (solo i numeri) o l'errore |
| C.1-C.5 | solo ciò che non va come descritto |
