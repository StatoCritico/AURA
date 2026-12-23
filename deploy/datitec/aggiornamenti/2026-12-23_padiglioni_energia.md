# Aggiornamento del 23/12/2026 – Padiglioni con APE e diagnosi propri; esterni sulla carta intestata (migrazione 0152) – istruzioni passo per passo

**Che cosa cambia**

- **Padiglioni autonomi per l'energia**: un padiglione con contatori, APE e diagnosi suoi si segna in Patrimonio → Padiglioni, con la sua superficie.
  Nella copertura di APE e Diagnosi ha una riga sua sotto la sede; i suoi documenti non valgono più per la sede, e viceversa.
- Il **Padiglione** si può scegliere anche negli Interventi (in APE, Diagnosi, Contatori e Impianti c'era già).
- **Importazione da CSV** in tutte le schede di Energia, con i modelli vuoti da scaricare; i tuoi Excel sono già pronti in CSV.
- **Dichiarazioni di conflitto di interessi**: anche quelle dei professionisti esterni sono sulla carta intestata dell'unità operativa.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude

Controlla che v1 sia ancora **acb16b4**, pubblica il commit su GitHub e riallinea `pj\AURA`.

---

## Parte B – Su datitec (SSH)

**B.1 Entra nella cartella di AURA e annota la versione**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `acb16b4` oppure con `4b68eac`: scrivila da parte. Va bene anche se la costruzione di Energia si era fermata
  su `telefono_test`: questo aggiornamento comprende la correzione, e B.4 costruisce tutto. Le migrazioni 0140-0151 non vanno ripetute.
- **Se vedi** `df13ea9`, `3c67b58` o `8f2e4ff`: non hai ancora iniziato Energia. **Lascia questo file** e segui `2026-12-23_energia.md`, che comprende
  anche questo aggiornamento; torna qui solo per la parte C.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con `deploy/k8s/sql/0152_padiglioni_energia.sql`.

**B.3 Esegui la migrazione**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0152_padiglioni_energia.sql
```
- **Esito giusto:** tre righe, tutte `OK`. L'avviso sulla password si ignora. Si può rilanciare.

**B.4 Ricostruisci i servizi** (alcuni minuti)
```bash
sudo docker compose build frontend api worker && sudo docker compose --profile portali-energia build portali-energia && sudo docker compose --profile mcp build mcp-energia mcp-specialistica
```
- **Esito giusto:** `Built` per i sei servizi, senza `ERROR`.
- **Se va male:** mandami le ultime righe e **non** fare B.5: AURA continua a girare con la versione di prima.

**B.5 Riavvia**
```bash
sudo docker compose up -d && sudo docker compose --profile portali-energia up -d portali-energia && sudo docker compose --profile mcp up -d mcp-energia mcp-specialistica
```
- **Esito giusto:** `Recreated` / `Started`, senza errori.

**B.6 Aspetta un minuto e controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up`, `aura-api` `(healthy)`; poi `200`.
- **Se va male:** `sudo git checkout CODICE` (quello di B.1), rifai B.4 e B.5, poi `sudo git checkout v1`, e mandami
  `sudo docker compose logs --tail 80 api`. Le colonne nuove non danno fastidio alla versione vecchia.

**B.7 Se non l'avevi ancora fatto**, completa Energia: **B.10** di `2026-12-23_energia.md` (rete verso e-distribuzione). La sua parte C si fa dopo
quella di questo file.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Segna i padiglioni autonomi**
**Patrimonio → Padiglioni**: per il padiglione con i contatori dedicati (se manca, aggiungilo con **Riga** e la sede giusta) scrivi **CSM** nel nome, spunta
**Autonomo per l'energia** e metti la **Superficie interna** (la superficie utile è nel file delle diagnosi). Fai lo stesso per gli altri.
- **Esito giusto:** la riga si salva e la spunta resta.

**C.2 Importa le diagnosi con il padiglione**
**Energia → Diagnosi → Importa da Excel o CSV**: `Elenco_diagnosi_2026-12-23.xlsx` (versione nuova, con la colonna «padiglione»). Fallo **dopo** C.1.
- **Esito giusto:** se le avevi già importate risultano aggiornate (percorsi dei file nuovi), senza doppioni; nessun avviso «Padiglione «CSM» non trovato».
- **Se compare l'avviso:** la riga entra lo stesso, sulla sede. Correggi C.1 e reimporta, oppure scegli il padiglione nella tabella.

**C.3 Contatori del padiglione**
**Energia → Contatori**: nei contatori dedicati al padiglione scegli il **Padiglione**.

**C.4 Controlla la copertura**
**Diagnosi → Copertura delle sedi**, cerca il codice della sede.
- **Esito giusto:** una riga per l'ospedale e, rientrata sotto, una per il CSM, ciascuna con la sua data.

**C.5 Copia i file delle diagnosi sul server**
Dal PC copia le cartelle di `pj\autoCET\APE_DE` nella cartella **energia** dell'archivio (Amministrazione → Configurazione → Percorsi), dentro `APE_DE`.
- **Esito giusto:** `energia\APE_DE\1_Ravenna`, `2_Faenza`, `3_Lugo`, `4_Cesena`, `5_Forli`, `6_Rimini`.

**C.6 Importa i dati con i CSV** (al posto dei passi C.3, C.4 e C.10 di `2026-12-23_energia.md`; se li hai già fatti con gli Excel, salta questo passo)
Apri lo zip `AURA_energia_CSV_2026-12-23.zip` in una cartella e carica i file **in ordine di numero**. Per ognuno controlla l'anteprima e premi **Importa**.
Non aprirli e salvarli con Excel: i PDR perderebbero gli zeri iniziali.

| File | Dove | Righe |
|---|---|---|
| `01_codici_sede.csv` | Contatori → Importa da Excel o CSV | 95: i codici vecchi, da caricare per primi |
| `02_contatori.csv` | Contatori → Importa da Excel o CSV | 612 |
| `03_consumi.csv` | Contatori → **Importa i consumi** | 21.927 |
| `04_ape.csv` | APE → Importa da Excel o CSV | 26 |
| `05_diagnosi.csv` | Diagnosi → Importa da Excel o CSV | 82: le vecchie e le nuove (prima fai C.1) |
| `06_interventi.csv` | Interventi → Importa da Excel o CSV | 44 |
| `07_impianti.csv` | Autoproduzione → Importa da Excel o CSV | 51 |
| `08_clienti_nascosti.csv` | Clienti nascosti → Importa da Excel o CSV | 32 |
| `09_curve_MT_2018-2025.csv`, `10_curve_bT_2018-2025.csv` | Curve di carico → **Importa più punti** | 18 POD ciascuno, poi il file `Curve_quartorarie_2023-2026.zip` |

- **Esito giusto:** ricaricando lo stesso file le righe risultano invariate. Le sedi che AURA non trova si abbinano nell'anteprima, come con gli Excel.

**Cosa mandarmi:** esiti di B.1 e B.3; una schermata di C.4.
