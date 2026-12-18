# Aggiornamento del 19/12/2026 – Patrimonio → Visure: accesso con SPID/CIE e scarico delle visure nella cartella VISURE – istruzioni passo per passo

**Cosa contiene**
- **Patrimonio → Visure** rifatta, con quattro schede: **Accedi · Scarica · Archivio · Allinea dati** (Allinea dati
  come prima; le vecchie «Scarica aggiornate» e «Scarica storiche» sono sostituite da Scarica).
- **Accedi (accesso assistito):** si sceglie il canale (**SISTER dell'ente** o **Consultazione personale**) e si preme
  «Apri l'accesso»: nel riquadro compare la pagina dell'Agenzia aperta nel browser del server. Si entra **come sul sito
  dell'Agenzia**, con il proprio **SPID** (qualsiasi gestore) o la propria **CIE**. AURA non chiede, non salva e non
  registra le credenziali: i tasti passano solo verso la pagina. La barra in alto dice sempre lo stato (in accesso,
  pronta, occupata, scaduta, chiusa). Dopo 30 minuti senza lavoro la sessione si chiude da sola.
- **Scarica:** filtri ambito / comune / in uso–dismesse, scelta delle sedi, documenti: **aggiornata** (PDF, XML),
  **storica** (PDF, XML), **planimetrie**, **elaborato planimetrico**, **mappa**, **mappa vettoriale**; catasto
  Fabbricati / Terreni / entrambi. Con il canale personale c'è anche **«Scarica tutti i miei immobili»**. Avanzamento
  ogni 3 secondi, pulsante Ferma.
- **Archivio:** i file di una sede (o le proprie prove), divisi in aggiornata / storica / mappe, con data e dimensione.
- **Cartella nuova `VISURE`** (Amministrazione → Percorsi, chiave «Visure»), dentro la cartella CONTRATTI:
  `VISURE\1_Ravenna\1A23_Denominazione\aggiornata`, `\storica`, `\mappe`; il canale personale scrive in
  `VISURE\_prove\<utente>`. Nomi dei file come `H199_F12_P345_S1_F_attuale_20261219.pdf`; i file vecchi non si
  cancellano; ogni cartella di sede ha un `indice.json`.
- **Servizio nuovo `visure`** (contenitore `aura-visure`, cartella `visure-sister/`), derivato da visura-api di
  zornade (AGPL-3.0): sostituisce il servizio `visura` mai attivato. **Non contiene credenziali.**

**Cosa è provato e cosa no**
- Canale **Consultazione personale**: pagine vere viste il 19/12 notte con lo SPID dell'utente (elenco immobili,
  visura attuale, planimetria: consegnate in PDF). Lì esistono **solo PDF**: XML, elaborato planimetrico e mappa
  vettoriale risultano «non disponibili».
- Canale **SISTER dell'ente**: scritto su visura-api e su quanto noto di SISTER, **da provare con un operatore
  abilitato** sulla convenzione dell'AUSL (accesso per conto dell'ente, XML, storiche, planimetrie, elaborato, export
  mappe). Le pagine dell'Agenzia sono tutte in `visure-sister/src/portale.py` (correzioni di poche righe).
- Test automatici: servizio 20 (con Chromium vero su un portale finto), API e common 28 + 22, interfaccia 238 (tutta la suite).
  **Non provata la costruzione dell'immagine Docker** (passo B.6).

**Migrazione:** **0113** (tabelle nuove `visure_lavori` e `visure_documenti`, nessuna modifica alle altre).

**Ramo:** `aura/visure-sister`, **non pubblicato**. La patch `AURA_visure_sister_1912.patch` è un commit sopra
**709a066** (v1 di GitHub, «MikeOSS: citazioni verificate, …»).

**Per l'IT:** il contenitore `aura-visure` deve raggiungere `*.agenziaentrate.gov.it` (iampe, portale, telematici,
sister3) e i siti dei gestori SPID e della CIE (`idserver.servizicie.interno.gov.it` e i domini dei gestori usati).

**Termini d'uso:** resta aperta la verifica con chi gestisce la convenzione SISTER (parte O delle istruzioni di
installazione). La differenza di oggi: ogni operatore entra con la **propria** identità, nessuna utenza condivisa.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami
il testo che vedi.

---

## Parte A – Sul PC: il ramo locale, senza pubblicarlo (adesso)

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Copia `AURA_visure_sister_1912.patch` da `pj\Claude outputs` (o scaricalo dalla chat) nella cartella **Download**.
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
- **Se va male:** se stampa nomi di file, fermati e mandami l'uscita.

**A.5 (solo dopo A.4 senza righe) Togli le modifiche dei fine riga**
```powershell
git restore .
```
- **Esito giusto:** nessun messaggio.

**A.6 Controlla da dove partiamo**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** inizia con `709a066 MikeOSS: citazioni verificate`.
- **Se inizia con `8f08677 Raccolta della normativa`** (non hai ancora preso MikeOSS dal server): `git pull`, poi
  ripeti A.6.
- **Se va male:** un altro codice: fermati e mandamelo.

**A.7 Crea il ramo locale**
```powershell
git switch -c aura/visure-sister
```
- **Esito giusto:** `Switched to a new branch 'aura/visure-sister'`.

**A.8 Applica la patch**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_visure_sister_1912.patch"
```
- **Esito giusto:** `Applying: Patrimonio → Visure: accesso assistito …`, senza errori.
- **Se va male:** `git am --abort`, poi `git switch v1` e `git branch -D aura/visure-sister`, e mandami il messaggio.

**A.9 Controlla il commit**
```powershell
git --no-pager log --oneline -2
```
- **Esito giusto:** in alto `… Patrimonio → Visure: accesso assistito …`, sotto `709a066 …`.

**A.10 Torna su v1** (il ramo resta sul PC; **non** fare `git push`)
```powershell
git switch v1
```
- **Esito giusto:** `Switched to branch 'v1'`.

Fine della parte A. **Le parti B e C si fanno solo dopo il tuo via**, quando il ramo sarà unito a v1 e pubblicato.

---

## Parte B – Su datitec (dopo l'unione in v1): migrazione, chiave, immagini

Tutti i passi in **SSH su datitec**, nella cartella `/srv/aura`.

**B.1 Entra nella cartella di AURA**
```bash
cd /srv/aura
```

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `deploy/k8s/sql/0113_visure_sister.sql` e `visure-sister/…`.

**B.3 Esegui la migrazione 0113**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0113_visure_sister.sql && echo "ok 0113"
```
- **Esito giusto:** le tabelline con `visure_lavori` e `visure_documenti`, poi `ok 0113`.
- **Se va male:** mandami il messaggio (la migrazione si può rilanciare).

**B.4 Chiave tra AURA e il servizio** (se la parte O del 6/12 era già stata fatta, la riga c'è già: il comando la
lascia com'è)
```bash
sudo grep -q '^VISURA_API_KEY=.\+' .env || { K=$(openssl rand -hex 32); sudo sed -i '/^VISURA_API_KEY=/d' .env; echo "VISURA_API_KEY=$K" | sudo tee -a .env >/dev/null; unset K; }
sudo grep -c '^VISURA_API_KEY=.\+' .env
```
- **Esito giusto:** `1`. **Non** copiare il valore da nessuna parte.

**B.5 Se c'era il vecchio servizio `visura`, fermalo** (di solito non c'è)
```bash
sudo docker rm -f aura-visura 2>/dev/null; echo fatto
```
- **Esito giusto:** `fatto` (con o senza `aura-visura` sopra). Il file `deploy/visura/visura.env`, se esiste, non serve
  più: cancellalo con `sudo shred -u deploy/visura/visura.env` (contiene credenziali).

**B.6 Costruisci il servizio visure** (5-10 minuti la prima volta: scarica Chromium)
```bash
sudo docker compose --profile visure build visure
```
- **Esito giusto:** `Built` senza `ERROR`.
- **Se va male:** mandami le ultime 40 righe (questa costruzione non è stata provata nel mio ambiente).

**B.7 Avvia il servizio e controlla che risponda**
```bash
sudo docker compose --profile visure up -d visure
sleep 20; sudo docker exec aura-visure python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
```
- **Esito giusto:** `{"status":"ok","sessioni":0,"browser":true…}`.
- **Se va male:** `sudo docker compose logs --tail 60 visure` e mandami l'uscita.

**B.8 Controlla che il servizio esca verso l'Agenzia**
```bash
sudo docker exec aura-visure python -c "import urllib.request;print(urllib.request.urlopen('https://iampe.agenziaentrate.gov.it/sam/UI/Login?realm=/agenziaentrate',timeout=15).status)"
```
- **Esito giusto:** `200`.
- **Se va male:** un errore di rete o di nome = il contenitore non esce su Internet: mandami la riga (va chiesto all'IT).

**B.9 Ricostruisci frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker && sudo docker compose up -d
```
- **Esito giusto:** `Built` per i tre servizi, poi `Recreated` / `Started`.

**B.10 Controlla che siano accesi** (aspetta un minuto)
```bash
sudo docker compose --profile visure ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`; c'è anche `aura-visure`.
- **Se va male:** `sudo docker compose logs --tail 80 api` e mandami l'uscita.

---

## Parte C – Nel browser: prove con il tuo SPID (canale personale)

Apri **https://aura.auslromagna.it** e ricarica con **Ctrl+F5**.

**C.1 Permessi e cartella**
In **Amministrazione → Gruppi** dai «Usa» su «Patrimonio → Visure» al tuo gruppo (se non c'è già). In
**Amministrazione → Percorsi** controlla la riga **Visure** (predefinita `VISURE`).
- **Esito giusto:** la riga c'è. In **Patrimonio → Visure** compaiono le schede Accedi · Scarica · Archivio ·
  Allinea dati; in alto «servizio raggiungibile» e la cartella `…/VISURE` scrivibile.

**C.2 Accesso**
Scheda **Accedi**: canale **Consultazione personale**, **Apri l'accesso**. Nel riquadro scegli SPID, il tuo gestore,
ed entra come sul sito dell'Agenzia (clic nel riquadro per dargli il fuoco, poi scrivi; per la notifica usa il
telefono).
- **Esito giusto:** dopo l'accesso la barra in alto diventa **pronta**.
- **Se va male:** mandami lo stato e il messaggio della barra (non mandarmi schermate con i tuoi dati).

**C.3 Scarico dei tuoi immobili**
Scheda **Scarica** → **Scarica tutti i miei immobili** (lascia tutti i documenti spuntati).
- **Esito giusto:** l'avanzamento arriva in fondo; per ogni unità **ok** per aggiornata PDF, storica PDF, planimetria
  (fabbricati) o mappa (terreni), **non disponibile** per XML, elaborato e mappa vettoriale (il canale personale non
  li offre).
- **Se va male:** mandami gli esiti in errore (testo del messaggio).

**C.4 Archivio**
Scheda **Archivio** → nel menu **Sede** scegli «Le mie prove (Consultazione personale)».
- **Esito giusto:** i PDF divisi in aggiornata / storica / mappe; si aprono. Sulla condivisione:
  `CONTRATTI\VISURE\_prove\<tuo utente>\…`.

**C.5 Esci**
Scheda Accedi → **Esci**.
- **Esito giusto:** la barra diventa **chiusa**.

**C.6 (dopo, con un operatore della convenzione SISTER)** canale **SISTER dell'ente**, poche sedi, tutti i documenti:
mandami gli esiti e, per gli errori, il messaggio. Su quella base sistemo `visure-sister/src/portale.py`.

---

## Variabili facoltative (in `.env`)

| Variabile | Predefinita | Significato |
|---|---|---|
| `VISURE_SESSIONI_MASSIME` | `4` | utenti collegati insieme |
| `VISURE_INATTIVITA_MINUTI` | `30` | chiusura della sessione senza lavoro |
| `VISURE_PAUSA_SECONDI` | `3` | pausa tra due documenti |
| `VISURE_CONSERVA_ORE` | `24` | file temporanei nel servizio, se AURA non li ha copiati |
| `VISURE_LOG_PAGES` | `0` | `1` salva le pagine del portale per il debug (dati personali: solo per poco) |

## Se dopo l'aggiornamento qualcosa non va

Senza il servizio `visure` la pagina lo dice («servizio non raggiungibile») e Allinea dati funziona come prima.
Senza la migrazione 0113 le schede Scarica e Archivio non partono: mandami il messaggio che vedi.
