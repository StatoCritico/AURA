# Controllo dei segreti – istruzioni passo per passo (proposta S5)

Il repository di AURA è **pubblico**: una password, una chiave o un nome interno finiti in un
commit restano leggibili da chiunque, anche dopo averli cancellati. Ci sono tre controlli
(spiegati in `progettazione/mikeoss_segreti.md`):

| Dove | Quando | Cosa fa |
|---|---|---|
| GitHub Actions (`.github/workflows/segreti.yml`) | a ogni push e pull request | gitleaks su tutta la cronologia + nomi interni dal segreto `AURA_NOMI_INTERNI` |
| PC (hook `deploy/sviluppo/hooks/pre-commit` e `commit-msg`) | prima di ogni commit | gitleaks sulle modifiche in stage e sul messaggio + nomi interni dalla lista locale |
| scansione manuale | una tantum o dopo un allarme | gitleaks sulla cronologia completa |

Il controllo del PC ferma il problema **prima** che esca; quello di GitHub è la rete di
sicurezza (vale anche se il controllo del PC non è installato o viene saltato).

Versione di riferimento di gitleaks: **8.30.1** (la stessa del controllo di GitHub). Impronte
SHA-256 del rilascio ufficiale (file `gitleaks_8.30.1_checksums.txt`):

| File | SHA-256 |
|---|---|
| `gitleaks_8.30.1_windows_x64.zip` | `d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e` |
| `gitleaks_8.30.1_linux_x64.tar.gz` | `551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb` |

Tutti i comandi di questa pagina si eseguono in **PowerShell sul PC** (non serve aprirlo come
amministratore), salvo dove è scritto diversamente.

---

## Parte A – Installare gitleaks su Windows

### Via 1: winget (consigliata)

1. **Cercare il pacchetto.**
   ```powershell
   winget search gitleaks
   ```
   *Se va bene*: compare una riga con Id `Gitleaks.Gitleaks`.
   *Se va male*: `winget` non è riconosciuto oppure il pacchetto non compare → usare la Via 2.

2. **Installare.**
   ```powershell
   winget install --id Gitleaks.Gitleaks -e
   ```
   *Se va bene*: finisce con «Installazione riuscita» (o «Successfully installed»).
   *Se va male*: leggere il messaggio; se l'installazione è bloccata dalle regole del PC aziendale
   usare la Via 2 (non richiede permessi di amministratore).

3. **Chiudere e riaprire PowerShell** (serve per leggere il nuovo PATH), poi controllare:
   ```powershell
   gitleaks version
   ```
   *Se va bene*: compare un numero di versione **8.19 o successivo** (meglio 8.30.1 o successivo).
   *Se va male*: «gitleaks non è riconosciuto» → riaprire PowerShell ancora una volta; se non basta,
   usare la Via 2. Con una versione più vecchia della 8.19: `winget upgrade --id Gitleaks.Gitleaks -e`.

### Via 2: rilascio da GitHub con verifica dell'impronta

1. **Scaricare l'archivio ufficiale.**
   ```powershell
   Invoke-WebRequest -Uri "https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_windows_x64.zip" -OutFile "$env:TEMP\gitleaks.zip"
   ```
   *Se va bene*: nessun messaggio. *Se va male*: errore di rete o del proxy aziendale → scaricare
   lo stesso file con il browser dalla pagina dei rilasci di gitleaks e salvarlo come
   `%TEMP%\gitleaks.zip`.

2. **Verificare l'impronta.**
   ```powershell
   (Get-FileHash "$env:TEMP\gitleaks.zip" -Algorithm SHA256).Hash
   ```
   *Se va bene*: compare esattamente
   `D29144DEFF3A68AA93CED33DDDF84B7FDC26070ADD4AA0F4513094C8332AFC4E`.
   *Se va male* (anche un solo carattere diverso): **non usare il file**; cancellarlo con
   `Remove-Item "$env:TEMP\gitleaks.zip"` e riscaricarlo; se resta diverso, fermarsi e segnalarlo.

3. **Estrarre in una cartella dell'utente.**
   ```powershell
   Expand-Archive "$env:TEMP\gitleaks.zip" -DestinationPath "$env:LOCALAPPDATA\Programs\gitleaks" -Force
   ```
   *Se va bene*: nessun messaggio; nella cartella c'è `gitleaks.exe`.

4. **Aggiungere la cartella al PATH dell'utente** (una volta sola).
   ```powershell
   [Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path", "User") + ";$env:LOCALAPPDATA\Programs\gitleaks", "User")
   ```
   *Se va bene*: nessun messaggio.

5. **Chiudere e riaprire PowerShell**, poi:
   ```powershell
   gitleaks version
   ```
   *Se va bene*: `8.30.1`. *Se va male*: «non è riconosciuto» → controllare con
   `Test-Path "$env:LOCALAPPDATA\Programs\gitleaks\gitleaks.exe"` (deve dire `True`) e ripetere il passo 4.

---

## Parte B – Attivare il controllo prima del commit nel clone di AURA

1. **Entrare nel clone** (la cartella `Documents\claude\pj\AURA` dell'utente).
   ```powershell
   cd "$env:USERPROFILE\Documents\claude\pj\AURA"
   ```

2. **Aggiornare il clone** al ramo che contiene `deploy/sviluppo/hooks` (dopo l'unione: `v1`).
   ```powershell
   git pull
   ```
   *Se va bene*: «Already up to date» o l'elenco dei file aggiornati.
   Controllo: `Test-Path deploy\sviluppo\hooks\pre-commit` deve dire `True`.
   *Se va male*: `False` → il ramo attuale non ha ancora la proposta S5; chiedere quale ramo usare.

3. **Attivare gli hook** (vale per questo clone).
   ```powershell
   git config core.hooksPath deploy/sviluppo/hooks
   ```
   *Se va bene*: nessun messaggio. Controllo: `git config --get core.hooksPath` risponde
   `deploy/sviluppo/hooks`.

4. **Controllare il fine riga degli hook** (con fine riga di Windows la bash di Git non li esegue).
   ```powershell
   git ls-files --eol deploy/sviluppo/hooks/pre-commit
   ```
   *Se va bene*: la riga contiene `w/lf`.
   *Se va male* (`w/crlf`): eseguire `Remove-Item deploy\sviluppo\hooks\*` e poi
   `git checkout -- deploy/sviluppo/hooks` e ripetere il controllo.

5. **Prova con una chiave finta** (generata al momento, non è una chiave vera).
   ```powershell
   Set-Content prova_segreti.txt ("LLM_API_KEY=" + [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N"))
   ```
   poi `git add prova_segreti.txt` e poi `git commit -m "Prova del controllo dei segreti"`.
   *Se va bene*: compaiono `RuleID: aura-variabile-segreta`, il valore come `REDACTED` e la riga
   **«BLOCCATO [segreti]»**; il commit non viene creato.
   *Se va male*:
   - compare «AVVISO [segreti]: gitleaks non è installato» → rifare la Parte A e riaprire il terminale
     (o l'editor da cui si fa il commit, che deve vedere il nuovo PATH);
   - il commit viene creato senza messaggi → l'hook non è attivo: ripetere i passi 3 e 4; poi
     annullare il commit di prova con `git reset HEAD~1` (il file resta, il commit sparisce).

6. **Togliere il file di prova.**
   ```powershell
   git restore --staged prova_segreti.txt
   ```
   poi `Remove-Item prova_segreti.txt`.

7. **Verifica con un commit normale.** Al prossimo commit vero si vedono le righe
   `no leaks found` prima della conclusione del commit: il controllo è attivo e il commit passa.

Se un valore segnalato è **finto** (dati dei test, esempi): non saltare il controllo, ma aggiungere
un'eccezione motivata in `.gitleaks.toml` (vedi `progettazione/mikeoss_segreti.md`, «Falsi
positivi»). In emergenza `git commit --no-verify` salta i controlli del PC ma **non** quello di
GitHub, che dopo il push fallirà lo stesso.

---

## Parte C – Nomi interni sul PC (facoltativo, consigliato)

La lista dei nomi interni da non pubblicare (domini, server, gruppi, cartelle di rete) **non sta
nel repository**. Sul PC si mette in un file privato del clone, che git non versiona mai.

1. **Creare il file della lista** dentro la cartella `.git` del clone.
   ```powershell
   notepad "$env:USERPROFILE\Documents\claude\pj\AURA\.git\aura_nomi_interni.txt"
   ```
   Blocco note chiede se creare il file: rispondere **Sì**. Scrivere **una espressione regolare per
   riga** (le stesse del segreto di GitHub della Parte D; maiuscole e minuscole sono equivalenti;
   le righe che cominciano con `#` sono commenti), salvare e chiudere.
   In alternativa il file può stare altrove: impostare la variabile d'ambiente dell'utente
   `AURA_NOMI_INTERNI_FILE` con il percorso scritto con le barre `/`
   (es. `C:/Users/<utente>/privato/aura_nomi_interni.txt`) e riaprire il terminale.

2. **Controllare che git non lo veda.**
   ```powershell
   git status --short
   ```
   *Se va bene*: il file **non** compare nell'elenco (sta dentro `.git`).

3. **Prova.** Creare un file `prova_nomi.txt` con una riga che contiene uno dei nomi della lista
   (con Blocco note), poi `git add prova_nomi.txt` e `git commit -m "Prova dei nomi interni"`.
   *Se va bene*: compare **«BLOCCATO [nomi interni]»** con il file e la riga (il nome è mascherato).
   Poi `git restore --staged prova_nomi.txt` e `Remove-Item prova_nomi.txt`.
   *Se va male*: nessun blocco → controllare che il file della lista sia salvato e non vuoto
   (`Get-Content .git\aura_nomi_interni.txt`) e che gitleaks sia installato (Parte A).

Gli hook controllano anche i **nomi dei file** in stage e il **messaggio del commit**.

---

## Parte D – Segreto `AURA_NOMI_INTERNI` in GitHub (nel browser)

1. **Aprire la pagina dei segreti** del repository (serve essere amministratori del repository):
   GitHub → repository `StatoCritico/AURA` → **Settings** → **Secrets and variables** →
   **Actions** → scheda **Secrets**.

2. **Creare il segreto**: pulsante **New repository secret**.
   - *Name*: `AURA_NOMI_INTERNI` (esattamente così).
   - *Secret*: incollare la lista, **una espressione regolare per riga** (la stessa della Parte C).
   - Pulsante **Add secret**.
   *Se va bene*: il segreto compare nell'elenco (il valore non è più leggibile, solo sostituibile).

3. **Verificare** dopo il prossimo push (oppure da **Actions** → **Segreti** → **Run workflow**,
   disponibile quando il flusso è nel ramo predefinito): aprire l'esecuzione e il riepilogo
   (*Summary*).
   *Se va bene*: «Nomi interni (N espressioni)» e «Nessun nome interno trovato».
   *Se va male*:
   - «Controllo SALTATO: il segreto AURA_NOMI_INTERNI non è impostato» → il nome del segreto è
     diverso: correggerlo al passo 2;
   - errore «gitleaks non è riuscito a eseguire la scansione» → una riga non è un'espressione
     regolare valida (sintassi RE2): correggerla con **Update** sul segreto;
   - «Trovati nomi interni» → vedere `progettazione/mikeoss_segreti.md`, «Quando scatta un allarme».

Il controllo è saltato (con avviso, senza errori) anche nelle pull request che arrivano da un fork,
perché GitHub non passa i segreti ai fork.

---

## Parte E – Segnalazioni private (una volta, nel browser)

1. GitHub → repository → **Settings** → **Advanced Security** (o *Code security*) → **Private
   vulnerability reporting** → **Enable**.
2. Scegliere l'indirizzo di posta per le segnalazioni e sostituire `<indirizzo da definire>` in
   `SECURITY.md`.
