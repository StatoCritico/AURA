# Aggiornamento del 23/12/2026 – Normativa regionale: atti segnalati da Reteambiente e correzione del giro notturno – istruzioni passo per passo

**Che cosa cambia**

- **Correzione importante – «Aggiorna ora» e giro notturno**: dalla versione del 22/12 mancava su GitHub un file di certificati
  (`common/specialistica/ca_intermedi.pem`). Senza quel file il giro si ferma appena parte e i testi delle norme non si
  scaricano. Ora il file c'è e, se in futuro mancasse, si salterebbero solo i siti che ne hanno bisogno.
- **Elenchi 2026.12.8**: 7.249 voci (prima 6.789). Dalle pagine regionali che hai salvato entrano **401 atti nuovi** di 16
  tra regioni e province autonome. Dalle pagine sono presi solo tipo, data e numero; titolo e indirizzo vengono dai siti ufficiali.

**Database:** nessuna migrazione. Nessun cambio al file `.env`. Si ricostruiscono **api, worker e mcp-specialistica**. Gli elenchi
arrivano con il pacchetto `aura-specialistica-2026.12.8.zip` (parte C).

**Prima di cominciare:** su datitec devono essere già fatti gli aggiornamenti del 22/12 fino a `2026-12-22_trasparenza_obblighi.md`.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il testo
che vedi.

---

## Parte A – La fa Claude

Claude controlla che v1 su GitHub sia ancora **8f2e4ff**, pubblica il commit e ti comunica il suo codice.

---

## Parte B – Su datitec (SSH)

**B.1 Entra nella cartella di AURA**
```bash
cd /srv/aura
```

**B.2 Annota la versione di adesso** (serve per tornare indietro)
```bash
sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `8f2e4ff`: **scrivila da parte**.
- **Se va male:** un altro codice: fermati e mandami la riga.

**B.3 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `common/specialistica/ca_intermedi.pem`.
- **Se va male:** un conflitto: fermati e mandami l'uscita.

**B.4 Controlla che il file dei certificati ci sia**
```bash
grep -c "BEGIN CERTIFICATE" common/specialistica/ca_intermedi.pem
```
- **Esito giusto:** `9`.
- **Se va male:** `No such file`: fermati e mandami l'uscita.

**B.5 Ricostruisci le immagini** (alcuni minuti)
```bash
sudo docker compose build api worker && sudo docker compose --profile mcp build mcp-specialistica
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.

**B.6 Riavvia i servizi**
```bash
sudo docker compose up -d && sudo docker compose --profile mcp up -d mcp-specialistica
```
- **Esito giusto:** `Recreated` / `Started` per api, worker e mcp-specialistica.

**B.7 Prova che il worker carichi i certificati**
```bash
sudo docker compose exec -T worker python -c "from common.specialistica.raccoglitori import contesto_tls; contesto_tls(); print('ok certificati')"
```
- **Esito giusto:** `ok certificati`, senza righe di avviso prima.
- **Se va male:** mandami il messaggio.

**B.8 Aspetta due minuti, poi controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` e `aura-mcp-specialistica` con `(healthy)`.

**B.9 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`. Vai alla parte C.
- **Se va male:** fai B.10.

**B.10 (solo se B.8 o B.9 vanno male) Torna alla versione di prima**
```bash
sudo git checkout 8f2e4ff && sudo docker compose build api worker && sudo docker compose --profile mcp build mcp-specialistica && sudo docker compose up -d && sudo docker compose --profile mcp up -d mcp-specialistica
```
- Mandami anche l'uscita di `sudo docker compose logs --tail 80 api worker`.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Carica gli elenchi**
In **Archivi → Pacchetti** premi **Carica un pacchetto (.zip)**, scegli `aura-specialistica-2026.12.8.zip` e conferma l'importazione
proposta. Se non avevi ancora caricato la 2026.12.7, basta questa.
- **Esito giusto:** versione **2026.12.8**.
- **Se va male:** mandami il messaggio.

**C.2 Controlla una regione**
In **Archivi → Argomenti** apri **Ambiente** e scegli la regione **Toscana**.
- **Esito giusto:** tra le fonti c'è `D.G.R. Toscana 11 agosto 2025, n. 1267`.

**C.3 Avvia lo scaricamento dei testi** (meglio la sera)
In **Archivi → Argomenti** premi **«Aggiorna ora»**.
- **Esito giusto:** il giro passa a «in corso» e l'avanzamento sale. Il primo giro dura molte ore; non ricostruire il worker
  finché non è finito.
- **Se va male:** se si ferma subito o dà errore, mandami i dettagli del giro.

---

## Da sapere

- **Stato delle voci**: 4.807 vigenti, 1.929 da verificare, 513 abrogate. Le delibere e i decreti dei dirigenti nuovi sono «da
  verificare», perché nessun sito dice se valgono ancora; le delibere che un atto successivo revoca nel titolo sono «abrogate».
- **Senza collegamento**: le delibere di Lazio e Provincia di Trento, perché i loro archivi non danno un indirizzo stabile del
  singolo atto. AURA ne usa titolo ed estremi.
- **Lombardia**: i collegamenti alle delibere si aprono dal browser, ma AURA non ne scarica il testo (il sito usa un'autorità di
  certificazione non ancora riconosciuta).
- **Restano fuori 564 atti** non trovati sui siti ufficiali raggiunti finora, soprattutto delibere e decreti di Marche, Umbria,
  Friuli Venezia Giulia, Piemonte, Abruzzo, Lombardia, Basilicata e Molise, e **133 atti** trovati ma scartati: bandi e contributi, programmi annuali, accordi,
  nitrati, fitosanitari, dragaggi, ordinanze temporanee. Fuori anche 299 tra sentenze e ordinanze.
- **Le pagine regionali di Reteambiente mostrano solo i 10 atti più recenti per tema**: non sono l'elenco completo della regione.
- **Mancano le pagine** di Calabria, Campania (una ciascuna, senza atti) e Sicilia.
