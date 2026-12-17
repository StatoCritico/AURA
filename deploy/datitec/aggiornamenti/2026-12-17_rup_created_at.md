# Correzione del 17/12/2026 – Importazione dei RUP: «Field 'created_at' doesn't have a default value» – istruzioni passo per passo

**Il problema (prova C.5 dell'8/12):** premendo «Importa le righe selezionate» compare «Importazione non eseguita –
Il database ha rifiutato i RUP: Field 'created_at' doesn't have a default value». La tabella `rup` è stata creata da
NocoBase con le colonne `created_at` e `updated_at` obbligatorie e senza valore predefinito (le riempie NocoBase dal
suo codice); AURA conosceva solo i nomi `createdAt`/`updatedAt` e non le valorizzava. L'importazione è tutto o
niente: **non è stato scritto nulla**, né nei RUP né nei contratti.

**La correzione:** quando crea o modifica una riga di una tabella di NocoBase, AURA valorizza da sé le colonne di
sistema con la data che esistono (`createdAt`/`created_at` alla creazione, `updatedAt`/`updated_at` a ogni modifica).
Nessuna migrazione, nessuna modifica alla struttura della tabella `rup`, nessun cambio al file `.env`. Cambiano solo
le immagini di **api** e **worker**.

**Ordine con MikeOSS:** questa correzione si applica sia sopra `704338b` sia sopra l'aggiornamento MikeOSS del 17/12
(se l'hai già pubblicato). Per non creare conflitti tocca solo il codice, il test e questo file: la voce del
`CHANGELOG.md` e la riga nell'indice `README.md` degli aggiornamenti arriveranno con il prossimo aggiornamento.

**Tempo:** circa 15 minuti.

**Regole:** un comando per passo; esegui il passo successivo solo se l'esito è quello giusto; se qualcosa va male,
fermati e mandami il testo che vedi.

---

## Parte A – Sul PC: applicare e pubblicare

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Scarica `AURA_rup_created_at_1712.patch` dalla chat e lascialo nella cartella **Download**.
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
- **Esito giusto:** `On branch v1`, `Your branch is up to date with 'origin/v1'`. Possono comparire tra i file non
  seguiti `CIG PROGETTAZIONE_SITAR.zip`, `cig/`, `modelli/`: vanno bene, lasciali.
- **Se va male:** se compaiono file **modificati** o «You are in the middle of an am session», fermati e mandami
  l'uscita.

**A.4 Controlla il punto di partenza**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** una di queste due:
  - `704338b (HEAD -> v1, origin/v1, …) Manutenzione ed Energia: …` (MikeOSS non ancora applicato);
  - `… (HEAD -> v1, origin/v1, …) …MikeOSS…` (aggiornamento MikeOSS già pubblicato).
- **Se va male:** se è un'altra riga, fermati e mandamela.

**A.5 Applica la correzione**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_rup_created_at_1712.patch"
```
- **Esito giusto:** `Applying: RUP: importazione con le colonne di sistema di NocoBase created_at / updated_at …`,
  senza errori.
- **Se va male:** esegui `git am --abort` e mandami il messaggio che avevi visto.

**A.6 Pubblica su GitHub**
```powershell
git push
```
- **Esito giusto:** l'ultima riga contiene `v1 -> v1`.
- **Se va male:** mandami il messaggio (non usare `--force`).

---

## Parte B – Su datitec: controllo della tabella, immagini e riavvio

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

**B.3 Guarda quali colonne della tabella `rup` sono obbligatorie senza valore predefinito** (sola lettura, non
cambia nulla)
```bash
echo "SELECT column_name, column_type FROM information_schema.columns WHERE table_schema='aura' AND table_name='rup' AND is_nullable='NO' AND column_default IS NULL AND extra NOT LIKE '%auto_increment%';" | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -N aura'
```
- **Esito giusto:** l'avviso «Using a password on the command line…» (da ignorare) e al più le righe
  `created_at datetime` e `updated_at datetime` (o `timestamp`): sono quelle che AURA ora valorizza.
- **Se va male:** se compaiono **altre** colonne, fermati e mandami l'elenco: vanno gestite prima di riprovare.
  Se compare «Unknown database» o nessuna tabella, mandami l'uscita.

**B.4 Controlla di essere su v1**
```bash
sudo git status | head -1
```
- **Esito giusto:** `Sul branch v1` (o `On branch v1`).
- **Se va male:** se dice «HEAD scollegato» (o `HEAD detached`), esegui `sudo git checkout v1` e ripeti B.4.

**B.5 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** un elenco di file cambiati e `Fast-forward`.
- **Se va male:** se parla di modifiche locali o conflitti, fermati e mandami l'uscita.

**B.6 Controlla il commit**
```bash
sudo git log --oneline -2
```
- **Esito giusto:** in alto `… RUP: importazione con le colonne di sistema di NocoBase …`, sotto la riga vista al passo A.4.

**B.7 Ricostruisci le immagini di api e worker** (alcuni minuti; il frontend non cambia; se insieme installi anche
MikeOSS, segui invece la sua parte B, che ricostruisce già tutto)
```bash
sudo docker compose build api worker
```
- **Esito giusto:** `Built` (o `naming to …`) per i due servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.8 Riavvia i servizi con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** righe `Recreated` / `Started` per api e worker.

**B.9 Aspetta due minuti, poi controlla che siano accesi**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`.

**B.10 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`.

**B.11 (solo se B.9 o B.10 vanno male) Salva i messaggi e torna indietro**
```bash
sudo docker compose logs --tail 300 api worker > ~/aura_rup.log; grep -n -i "error\|traceback\|exception" ~/aura_rup.log | tail -40
```
Mandami l'uscita, poi torna alla versione di prima (quella annotata al passo B.6, seconda riga):
1. `sudo git checkout HEAD~1` → `HEAD is now at … ` con la riga del passo A.4
2. `sudo docker compose build api worker` → `Built`
3. `sudo docker compose up -d` → `Recreated` / `Started`

---

## Parte C – Nel browser: riprendere la prova C.5 dell'8/12

Apri AURA e premi **Ctrl+F5**.

**C.1 Rifai l'anteprima**
- **Contratti → RUP → Importa o aggiorna RUP**, modalità **Importazione**, scegli di nuovo il file Word
  (`ArchivioDati.docx`), poi **Rifai l'anteprima**.
- **Esito giusto:** come prima: Nuovo, Da aggiornare, Da sistemare con gli stessi numeri (36 blocchi: 10 nuovi,
  23 da aggiornare, 3 da sistemare), perché nulla era stato scritto.

**C.2 Importa**
- Controlla le righe selezionate (le «Da sistemare» restano escluse finché non le sistemi) e premi
  **Importa le righe selezionate**.
- **Esito giusto:** il riepilogo dell'importazione (RUP aggiunti e aggiornati), nessun errore; l'elenco dei RUP
  mostra i nuovi.
- **Se va male:** mandami il testo esatto del messaggio (senza codici fiscali né date di nascita).

**C.3 Riprendi le prove dell'8/12**
- Continua dal passo **C.6** di `2026-12-08_rup.md`.

---

## Cosa mandarmi

| Passo | Cosa |
|---|---|
| A.6 | l'ultima riga di `git push` |
| B.3 | le colonne elencate (nomi e tipi, nessun dato) |
| B.9-B.10 | lo stato dei contenitori e il codice `200` |
| C.2 | il riepilogo dell'importazione (solo i numeri) o il messaggio d'errore |
