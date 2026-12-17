# Aggiornamento del 18/12/2026 – RUP: correzioni al volo nell'anteprima; Gruppi: pulsanti generali, Duplica, Svuota – istruzioni passo per passo

**Cosa contiene**

- **Importa o aggiorna RUP**, anteprima:
  - si correggono direttamente **luogo di nascita**, **data di nascita** (24/05/1979 o 24 maggio 1979) e **codice
    fiscale**, oltre ai campi di prima; ogni correzione si ricontrolla da sola dopo un attimo (data esistente,
    codice fiscale e carattere di controllo, coerenza con nome, cognome, data e forma): gli errori compaiono
    sotto il campo, lo stato della riga e i conteggi si aggiornano, una riga «Da sistemare» corretta viene
    proposta per l'importazione;
  - **Unità operativa**: si sceglie dall'elenco delle **strutture** (Amministrazione → Strutture, solo attive);
    se manca o non è fra le strutture il campo lo segnala e l'elenco si apre al clic;
  - un blocco «Non riconosciuto» si può **compilare a mano** come nuovo RUP;
  - «Importa» si ferma e dice quali righe scelte hanno ancora errori che il database rifiuterebbe.
- **Amministrazione → Gruppi**:
  - tre **pulsanti generali «Usa», «Mostra», «Inattivo»**: con uno acceso il cursore diventa una croce e il valore
    si applica con un **clic su una cella** o **tenendo premuto e trascinando un rettangolo** su più voci (righe) e
    più gruppi (colonne); al rilascio si salva. Esc o un secondo clic sul pulsante per tornare ai menu a tendina;
  - nel menu **⋮** del gruppo: **Duplica…** (nuovo gruppo con gli stessi permessi e ruoli interni, senza utenti) e
    **Svuota…** (con conferma: tutte le voci a «Inattivo»).

Nessuna migrazione, nessun cambio al file `.env`. Cambiano le immagini di **frontend** e **api**.

**Prima:** va applicata la correzione `AURA_rup_created_at_1712.patch` (file `2026-12-17_rup_created_at.md`),
almeno fino al passo A.6 (pubblicata su GitHub). Se la sua parte B non è finita, finiscila: qui la parte B
ricostruisce di nuovo frontend e api.

**Tempo:** circa 20 minuti.

**Regole:** un comando per passo; esegui il passo successivo solo se l'esito è quello giusto; se qualcosa va male,
fermati e mandami il testo che vedi.

---

## Parte A – Sul PC: applicare e pubblicare

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Scarica `AURA_rup_correzioni_gruppi_1812.patch` dalla chat e lascialo nella cartella **Download**.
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
- **Esito giusto:** `… (HEAD -> v1, origin/v1, …) RUP: importazione con le colonne di sistema di NocoBase …`.
- **Se va male:** se non c'è quella riga, applica prima la correzione del 17/12 (parte A del suo file) e torna qui.

**A.5 Applica**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_rup_correzioni_gruppi_1812.patch"
```
- **Esito giusto:** `Applying: RUP: correzioni al volo nell'anteprima …`, senza errori.
- **Se va male:** esegui `git am --abort` e mandami il messaggio che avevi visto.

**A.6 Pubblica su GitHub**
```powershell
git push
```
- **Esito giusto:** l'ultima riga contiene `v1 -> v1`.
- **Se va male:** mandami il messaggio (non usare `--force`).

---

## Parte B – Su datitec: immagini e riavvio, con verifica

Tutti i passi in **SSH su datitec**, nella cartella `/srv/aura` (se sei già lì dalla correzione del 17/12, salta
B.1 e B.2).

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
sudo git log --oneline -3
```
- **Esito giusto:** in alto `… RUP: correzioni al volo nell'anteprima …`, poi `… RUP: importazione con le colonne
  di sistema di NocoBase …`.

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
sudo docker compose logs --tail 300 api frontend > ~/aura_1812.log; grep -n -i "error\|traceback\|exception" ~/aura_1812.log | tail -40
```
Mandami l'uscita, poi torna alla correzione del 17/12:
1. `sudo git checkout HEAD~1` → `HEAD is now at … RUP: importazione con le colonne di sistema …`
2. `sudo docker compose build frontend api` → `Built`
3. `sudo docker compose up -d` → `Recreated` / `Started`

---

## Parte C – Nel browser

Apri AURA e premi **Ctrl+F5**.

### RUP

**C.1 Anteprima**
- **Contratti → RUP → Importa o aggiorna RUP**, Importazione, il file Word, **Rifai l'anteprima**.
- **Esito giusto:** in ogni riga, oltre a Titolo, Nome, Cognome, Forma, E-mail e Unità operativa, anche i campi
  **Luogo di nascita**, **Data di nascita** e **Codice fiscale**.

**C.2 Correggi una data**
- Filtro **Da sistemare**; in una riga con la data non riconosciuta scrivi la data giusta (es. `24/05/1979`).
- **Esito giusto:** dopo un attimo l'errore sulla data sparisce; se la data non esiste (es. `31/02/1979`) compare
  l'errore sotto il campo. La riga resta visibile anche se cambia stato.

**C.3 Correggi un codice fiscale**
- Scrivi il codice fiscale giusto (anche in minuscolo).
- **Esito giusto:** torna in maiuscolo; se il carattere di controllo non torna, l'errore resta sotto il campo; se
  il codice non corrisponde alla data o al nome compare un avviso arancio (non blocca).

**C.4 Unità operativa dalle strutture**
- In una riga senza unità operativa fai clic sul campo **Unità operativa**.
- **Esito giusto:** sotto il campo «scegli dall'elenco delle strutture» e si apre l'elenco delle strutture attive
  (Amministrazione → Strutture); scrivendo una parola si filtra; scegliendone una il campo si riempie.

**C.5 Riga sistemata**
- **Esito giusto:** quando una riga «Da sistemare» non ha più errori diventa «Nuovo» (o «Da aggiornare»), la casella
  si spunta da sola e «Righe selezionate» aumenta.

**C.6 Importa**
- **Importa le righe selezionate**.
- **Esito giusto:** il riepilogo (nuovi, aggiornati). Se una riga scelta ha ancora errori bloccanti, compare
  «Ci sono righe da correggere» con l'elenco: nulla è stato scritto; correggi e riprova.

### Gruppi

**C.7 Pulsanti generali, clic**
- **Amministrazione → Gruppi**, premi **Inattivo** (accanto a «Comprimi tutto»).
- **Esito giusto:** il pulsante si colora, compare la riga «Modalità «Inattivo»: …», sulle celle il cursore è una
  croce. Un clic su una cella di un gruppo di prova la porta a «Inattivo» e si salva.

**C.8 Rettangolo trascinato**
- Premi **Usa**; tieni premuto su una cella e trascina fino a due-tre righe più in basso e una colonna più a destra,
  poi rilascia.
- **Esito giusto:** mentre trascini le celle del rettangolo si evidenziano; al rilascio diventano tutte «Usa»; le
  celle di Admin non cambiano.

**C.9 Uscire**
- Premi **Esc** (o di nuovo il pulsante acceso).
- **Esito giusto:** la riga della modalità sparisce e le celle tornano al menu a tendina.

**C.10 Duplica**
- Menu **⋮** di un gruppo → **Duplica…** → lascia «Copia di …» → **Salva**.
- **Esito giusto:** una colonna nuova con gli stessi valori del gruppo di partenza e 0 utenti.

**C.11 Svuota**
- Menu **⋮** del gruppo appena creato → **Svuota…** → leggi la conferma → **Conferma**.
- **Esito giusto:** tutte le celle del gruppo a «Inattivo». Poi elimina il gruppo di prova (⋮ → Elimina).

## Cosa mandarmi

| Passo | Cosa |
|---|---|
| A.6 | l'ultima riga di `git push` |
| B.8-B.9 | lo stato dei contenitori e il codice `200` |
| C.6 | il riepilogo dell'importazione (solo i numeri) o il messaggio |
| C.1-C.11 | solo ciò che non va come descritto |
