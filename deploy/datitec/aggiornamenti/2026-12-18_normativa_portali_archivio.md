# Aggiornamento del 18/12/2026 – Raccolta della normativa dai portali e archivio degli atti in file – istruzioni passo per passo

**Cosa contiene**
- **Raccolta dai portali**: ogni notte (e con «Aggiorna ora») AURA legge le pagine elenco dei portali ufficiali
  (Vigili del fuoco, MASE, MIMIT, Ministero del lavoro, Ministero della cultura – DG ABAP, AgID, Servizio contratti
  pubblici; Regione Emilia-Romagna: Ambiente, Territorio, Salute, Intercent-ER) e ne ricava **solo gli estremi**
  degli atti (tipo, data, numero). Leggi e decreti si cercano su **Normattiva** (testo vigente e vigenza), le
  direttive e i regolamenti UE su **EUR-Lex**, gli altri atti (circolari, decreti direttoriali, delibere) restano
  **collegati alla pagina del portale**. Gli atti entrano **subito confermati** negli argomenti che sorvegliano la
  pagina, senza doppioni; al più **100 atti nuovi a notte** (la prima volta ne servono alcune).
- **Archivio in file**: gli atti di tutti gli argomenti si salvano anche nella cartella **`NORMATIVA`** dentro
  CONTRATTI (configurabile in **Amministrazione → Percorsi → Normativa**), così si aprono a mano, restano disponibili
  se un sito non risponde e si potranno usare per il RAG:
  ```
  NORMATIVA\
    LEGGIMI.txt
    06_Sicurezza_sul_lavoro\
      INDICE.csv
      2_Nazionale\2008-04-09_DLGS_81_Testo_unico_salute_e_sicurezza_sul_lavoro.md  (+ .json)
      4_Prassi\...pdf (circolari, con l'originale)
      ...\_storico\  (versioni superate)   ...\_abrogate\  (atti abrogati)
  ```
  Livelli: `1_UE`, `2_Nazionale`, `3_Regionale_Emilia-Romagna`, `4_Prassi`, `5_Giurisprudenza_e_pareri`, `6_Bandi`.
  Un file si riscrive solo quando il testo cambia su Normattiva; la versione di prima va in `_storico`.
- **Elenchi 2026.12.4**: le pagine dei portali per ogni argomento; «Sicurezza» diventa **«Sicurezza sul lavoro»**.
- `deploy/manutenzione/inventario_technodb.py`: lo script di inventario di TechnoDB (già usato il 18/12).

**Prima di cominciare:** deve essere già installato l'aggiornamento **`2026-12-18_assistente_specialistico.md`**
(parti A, B e C). Se non l'hai ancora fatto, fai prima quello: questa patch va sopra.

**Migrazioni:** nessuna. **Immagini da ricostruire:** frontend (testo della guida di Archivi → Argomenti), api, worker,
mcp-specialistica.

**Per l'IT:** il contenitore **worker** deve raggiungere, oltre ai siti dell'aggiornamento precedente:
`www.mase.gov.it`, `www.mimit.gov.it`, `www.lavoro.gov.it`, `dgabap.cultura.gov.it`, `www.agid.gov.it`,
`www.serviziocontrattipubblici.it`, `ambiente.regione.emilia-romagna.it`, `territorio.regione.emilia-romagna.it`,
`salute.regione.emilia-romagna.it`, `intercenter.regione.emilia-romagna.it`. Il worker deve poter **scrivere** nella
cartella CONTRATTI (già così dal 1/12: uid/gid 10001).

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male (anche una riga
`ALTRO` o `MANCA` dove non è prevista), fermati e mandami il testo che vedi.

---

## Parte A – Sul PC

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Scarica `AURA_normativa_portali_1812.patch` dalla chat e lasciala nella cartella **Download**.
- **Esito giusto:** il file è in `Download`.

**A.2 Entra nella cartella del progetto**
```powershell
cd $env:USERPROFILE\Documents\claude\pj\AURA
```
- **Esito giusto:** il prompt finisce con `pj\AURA>`.

**A.3 Controlla di essere su v1 senza modifiche**
```powershell
git status
```
- **Esito giusto:** `On branch v1` e nessun file modificato (i file **non tracciati** non danno fastidio).
- **Se va male:** un altro ramo o file modificati (`modified: …`): fermati e mandami l'uscita.

**A.4 Controlla che l'assistente specialistico ci sia**
```powershell
git --no-pager log --oneline -5 --grep "Assistente specialistico per argomenti"
```
- **Esito giusto:** una riga `… Assistente specialistico per argomenti, normativa regionale e server MCP`.
- **Se va male:** nessuna riga: manca l'aggiornamento precedente. Fermati e dimmelo.

**A.5 Applica la patch**
```powershell
git am -3 $env:USERPROFILE\Downloads\AURA_normativa_portali_1812.patch
```
- **Esito giusto:** `Applying: Raccolta della normativa dai portali e archivio degli atti in file` senza errori.
- **Se va male:** `patch failed` o `conflict`: esegui `git am --abort` e mandami l'uscita.

**A.6 Pubblica su GitHub**
```powershell
git push origin v1
```
- **Esito giusto:** `v1 -> v1`.

---

## Parte B – Su datitec

Tutti i passi in **SSH su datitec**, nella cartella `/srv/aura`.

**B.1 Entra nella cartella di AURA**
```bash
cd /srv/aura
```

**B.2 Annota la versione di adesso** (serve solo per tornare indietro, parte D)
```bash
sudo git log --oneline -1
```
- **Esito giusto:** una riga che inizia con un codice e `Assistente specialistico per argomenti…` (o l'ultimo
  aggiornamento installato): **scrivi da parte il codice**.

**B.3 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `common/specialistica/archivio.py` e
  `common/specialistica/raccoglitori/portali.py`.
- **Se va male:** un conflitto o `HEAD detached`: fermati e mandami l'uscita.

**B.4 Ricostruisci le immagini** (alcuni minuti)
```bash
sudo docker compose build frontend api worker && sudo docker compose --profile mcp build mcp-specialistica
```
- **Esito giusto:** `Built` per i quattro servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.5 Riavvia i servizi**
```bash
sudo docker compose up -d && sudo docker compose --profile mcp up -d mcp-specialistica
```
- **Esito giusto:** righe `Recreated` / `Started` per frontend, api, worker e mcp-specialistica.

**B.6 Aspetta due minuti, poi controlla**
```bash
sudo docker compose --profile mcp ps --format '{{.Name}} {{.Status}}'; curl -s -o /dev/null -w "ready %{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up` (`aura-api` e `aura-mcp-specialistica` con `(healthy)`), poi `ready 200`.
- **Se va male:** vai alla parte D.

**B.7 Il worker scrive nella cartella CONTRATTI e raggiunge i portali?** (prova, non cambia nulla)
```bash
sudo docker compose exec -T worker python -c "
import os, urllib.request as u
r = os.environ.get('AURA_ARCHIVIO_CONTRATTI', '/mnt/contratti'); p = os.path.join(r, '.prova_aura_normativa')
try:
    open(p, 'w').write('x'); os.remove(p); print('CARTELLA OK', r)
except OSError as e:
    print('CARTELLA NON SCRIVIBILE', r, e)
for s in ['https://www.vigilfuoco.it/', 'https://www.mase.gov.it/portale/circolari', 'https://www.mimit.gov.it/it/', 'https://www.lavoro.gov.it/', 'https://territorio.regione.emilia-romagna.it/', 'https://www.normattiva.it/']:
    try:
        print('OK   ', u.urlopen(u.Request(s, headers={'User-Agent': 'AURA-assistente-specialistico/1.0'}), timeout=15).status, s)
    except Exception as e:
        print('MANCA', s, type(e).__name__, str(e)[:80])
"
```
- **Esito giusto:** `CARTELLA OK /mnt/contratti` e sei righe `OK    200 …`.
- **Se va male:** `CARTELLA NON SCRIVIBILE`: l'archivio non si può scrivere (il resto funziona): mandami la riga.
  Righe `MANCA`: quei siti sono bloccati verso Internet (vedi «Per l'IT»): mandami le righe e prosegui.

---

## Parte C – Nel browser

Apri **https://aura.auslromagna.it** come **amministratore** e ricarica con **Ctrl+F5**. Prima salva sul PC lo zip
**`aura-specialistica-2026.12.4.zip`** che ti mando in chat.

**C.1 Carica gli elenchi 2026.12.4**
In **Archivi → Pacchetti** premi **Carica un pacchetto (.zip)** e scegli `aura-specialistica-2026.12.4.zip`, poi
conferma l'importazione proposta.
- **Esito giusto:** versione **2026.12.4**; in **Archivi → Argomenti** l'argomento si chiama **«Sicurezza sul
  lavoro»** (anche nei pulsanti di Atti → Assistente).

**C.2 Controlla la cartella dell'archivio**
In **Amministrazione → Percorsi** c'è la riga nuova **«Normativa (archivio degli atti dell'assistente specialistico,
per argomento)»** con la sottocartella **`NORMATIVA`**. Se vuoi un altro nome o un'altra posizione dentro CONTRATTI,
cambiala qui e premi **Salva**; poi premi **Crea le cartelle mancanti**.
- **Esito giusto:** la riga «Normativa» risulta esistente.

**C.3 Avvia il giro**
In **Archivi → Argomenti** premi **«Aggiorna ora»**. Il primo giro dura a lungo (anche più di un'ora: ogni atto
nuovo si scarica da Normattiva articolo per articolo).
- **Esito giusto:** l'ultimo giro passa a «in corso» e poi a **OK** o **PARZIALE** (PARZIALE è normale se qualche
  sito non risponde o qualche documento originale non si scarica).

**C.4 Guarda il risultato**
In Archivi → Argomenti apri **«Dettagli per argomento e raccoglitore»** dell'ultimo giro:
- `raccoglitori → portali`: **esito OK** e il numero di **novità** (al massimo 100 per giro);
- `archivio`: `scritti` (file scritti), `invariati`, `storico`, `originali` (PDF scaricati), `senza_testo`.

Poi apri in **Esplora risorse** la cartella CONTRATTI → **NORMATIVA**:
- **Esito giusto:** `LEGGIMI.txt` e le cartelle `01_Ambiente` … `07_Impianti` con dentro `INDICE.csv` (si apre con
  Excel) e le sottocartelle `2_Nazionale`, `4_Prassi`… con i file `.md` (si aprono con il Blocco note) e `.json`.
- **Se va male:** nessuna cartella `NORMATIVA`: mandami i dettagli dell'ultimo giro (la voce `archivio`).

**C.5 Notti seguenti:** il giro notturno (dopo le 3) prosegue da solo con gli atti rimasti (100 a notte) e riscrive
solo i file degli atti cambiati su Normattiva. Gli atti nuovi compaiono negli argomenti già confermati, con
«raccoglitore: portali».

---

## Parte D – Tornare indietro (solo se serve)

**D.1** Su datitec, torna alla versione annotata al passo B.2 e ricostruisci:
```bash
cd /srv/aura && sudo git checkout <CODICE-ANNOTATO-B.2> && sudo docker compose build frontend api worker && sudo docker compose --profile mcp build mcp-specialistica && sudo docker compose up -d && sudo docker compose --profile mcp up -d mcp-specialistica
```
**D.2** Gli atti già raccolti restano negli argomenti (si possono eliminare da Archivi → Argomenti) e la cartella
`NORMATIVA` resta sul disco: puoi cancellarla da Esplora risorse. Nessuna tabella del database è cambiata.

---

**Note**
- Le pagine dei portali di ogni argomento sono nelle voci «portali» delle fonti da sorvegliare (Archivi → Argomenti
  e `pacchetto/specialistica/*.yaml`); si possono aggiungere pagine, anche feed RSS, con o senza parole chiave.
- La **Gazzetta Ufficiale** non è tra le pagine: i titoli del suo feed hanno solo l'emettitore e la data e non
  bastano per scegliere l'argomento.
- `www.lavoro.gov.it` chiede (robots.txt) che i contenuti non si usino per addestrare modelli: AURA li usa solo come
  riferimento; se l'ente preferisce, si toglie la pagina dall'argomento «Sicurezza sul lavoro».
- Variabili facoltative nel `.env`: `SPECIALISTICA_ARCHIVIO=false` spegne l'archivio in file,
  `SPECIALISTICA_ARCHIVIO_ORIGINALI=false` non scarica i PDF originali.
