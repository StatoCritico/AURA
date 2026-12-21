# Aggiornamento del 21/12/2026 (pomeriggio) – Prev. incendi, Manutenzione → Padiglioni, permessi per singolo utente, doppio clic verso l'ospedale, elenco antincendio dell'assistente (migrazioni 0131 e 0132) – istruzioni passo per passo

Questo file **comprende anche l'aggiornamento della mattina** (`2026-12-21_dichiarazioni_aggiungi_contratto.md`:
dichiarazione unica di conflitto di interessi, migrazione 0131), che non è ancora installato: si parte da **eaffff8**
e si fa tutto qui. Della mattina servono solo le prove nel browser C.1-C.6 di quel file, richiamate qui alla parte C.

**Che cosa cambia (oltre a quanto descritto nel file della mattina)**

- **Voce nuova «Prev. incendi»**, fra Manutenzione ed Energia, con cinque schede:
  - **Sedi**: la stessa pagina di Manutenzione (elenco degli edifici e mappa 2D/3D);
  - **Attività soggette**: per ogni sede le attività del D.P.R. 151/2011 (una per tipo, padiglione facoltativo) con
    SCIA, DIA o CPI, riferimenti, data della SCIA, ultimo e **prossimo rinnovo** (calcolato: 5 anni, 10 per le
    attività 6, 7, 8, 64, 71, 72, 77); sottoscheda **Pratiche** con lo storico (sottoclasse e categoria di allora);
  - **Scadenze**: i rinnovi scaduti e in scadenza; ogni lunedì anche per e-mail ai destinatari «Scadenze antincendio»
    (Amministrazione → Gruppi → Destinatari delle e-mail; senza scelte, al gruppo Tecnici);
  - **Squadra antincendio**: componenti aggiuntivi (D.M. 19/3/2015, Titolo V, con i tuoi valori per le scale protette:
    0 fino a 24 m, 0,3 fino a 32 m, 1 oltre 32 m), classi H e P della RTV V.11, posti letto proposti da SISEPS,
    scadenze del piano di adeguamento (24/4/2027 e 24/4/2029, L. 152/2026);
  - **Elenco DPR 151**: le 80 attività per sottoclasse e categoria (es. 68.1.A … 68.5.C); le attività **68, 5, 49,
    74, 34, 71, 72, 75** si ripetono in cima alle scelte (★) e restano al loro posto nell'elenco.
  I gruppi ricevono la voce con il permesso che avevano su Manutenzione.
- **Sedi**: campi nuovi e vuoti `altezza_ai`, quota del piano più basso, `max_comparto`, `irai_full`, scale protette,
  posti letto, `num_pos` (numero di posizione VVF), regola tecnica, piano DM 19/3/2015 e fase, cartella VVF.
- **Manutenzione** ha le schede **Sedi** e **Padiglioni** (sedi con più padiglioni a sinistra, padiglioni della sede
  scelta a destra).
- **Amministrazione → Gruppi → Singoli utenti**: per ogni utente e ogni scheda «Da gruppo» (predefinito) oppure
  Usa, Mostra, Inattivo, che prevalgono sul gruppo.
- **Mappa**: da lontano (più comuni in vista) il doppio clic porta all'ospedale più vicino.
- **Assistente specialistico «Prevenzione incendi»**: l'elenco delle norme passa da 103 a 1.244 voci (circolari,
  lettere circolari, chiarimenti e decreti pertinenti alle aziende sanitarie; molte con vigenza «da verificare»).
  Arriva con il pacchetto `aura-specialistica-2026-12-21.zip` (parte C).
- **Database:** migrazioni **0131** (della mattina) e **0132** (campi delle sedi, tabelle della prevenzione incendi
  con le 172 sottoclassi dell'Allegato I, fasi del DM 19/3/2015, permessi personali). Si ricostruiscono **frontend,
  api e worker**. Sito aggiornato.

**Provato su** MySQL 8.0.46: tutte le migrazioni del repository in ordine su un database vuoto senza errori, poi la
0132 rilanciata senza cambiare nulla. Test: common, api, worker, Flutter.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male (anche una riga
`ALTRO` o `MANCA` dove non è prevista), fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude

Claude controlla che v1 su GitHub sia ancora **eaffff8**, pubblica su v1 i due commit (dichiarazioni della mattina e
questo) e riallinea il clone `pj\AURA` del PC se è acceso. Ti comunica il codice del commit pubblicato.

**Prerequisito:** su datitec è installato `2026-12-20_registro_ia_normattiva.md` (versione eaffff8).

---

## Parte B – Su datitec

Tutti i passi in **SSH su datitec**.

**B.1 Entra nella cartella di AURA**
```bash
cd /srv/aura
```

**B.2 Annota la versione di adesso** (serve solo per tornare indietro, passo B.14)
```bash
sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `eaffff8`: **scrivila da parte**.
- **Se va male:** un altro codice: fermati e mandami la riga.

**B.3 Fai una copia di sicurezza delle tabelle che le migrazioni toccano** (pochi secondi)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction aura proposte_contratto sedi' > ~/copia_aura_2026-12-21.sql && ls -l ~/copia_aura_2026-12-21.sql
```
- **Esito giusto:** l'avviso sulla password (da ignorare) e una riga con il file e la sua dimensione (più di 0).
- **Se va male:** mandami il messaggio.

**B.4 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `deploy/k8s/sql/0131_proposte_esterni.sql`,
  `deploy/k8s/sql/0132_prevenzione_incendi.sql` e `common/prevenzione_incendi/…`.
- **Se va male:** un conflitto o `HEAD detached`: fermati e mandami l'uscita.

**B.5 Esegui la migrazione 0131**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0131_proposte_esterni.sql && echo "ok 0131"
```
- **Esito giusto:** l'avviso sulla password, una tabella con due righe `dec_esterno | tinyint(1) | YES` e
  `cse_esterno | tinyint(1) | YES`, poi `ok 0131`.
- **Se va male:** mandami il messaggio (la migrazione si può rilanciare).

**B.6 Esegui la migrazione 0132**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0132_prevenzione_incendi.sql && echo "ok 0132"
```
- **Esito giusto:** l'avviso sulla password, una tabella con quattro righe: `pi_attivita | 172`, `pi_fasi_2015 | 4`,
  `colonne nuove di sedi | 11`, `utente_voci | 0`; poi `ok 0132`.
- **Se va male:** mandami il messaggio (la migrazione si può rilanciare).

**B.7 Ricostruisci le immagini di frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.8 Riavvia i servizi con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** righe `Recreated` / `Started` per frontend, api e worker.

**B.9 Aspetta due minuti, poi controlla che siano accesi**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`; c'è anche `aura-normattiva-sync Up`.
- **Se va male:** vai al passo B.13.

**B.10 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`.
- **Se va male:** vai al passo B.13.

**B.11 Controlla che la cartella CONTRATTI sia raggiungibile dall'api** (serve alle cartelle e alle dichiarazioni)
```bash
sudo docker exec aura-api sh -c 'ls -d /mnt/contratti && touch /mnt/contratti/.prova_aura && rm /mnt/contratti/.prova_aura && echo scrivibile'
```
- **Esito giusto:** `/mnt/contratti` e `scrivibile`.
- **Se va male:** mandami l'uscita: AURA crea i contratti lo stesso, ma senza cartella né dichiarazioni (avviso).

**B.12 Controlla che il worker abbia l'impostazione delle e-mail antincendio**
```bash
sudo docker exec aura-worker sh -c 'echo "PI_SCADENZE_GIORNI=$PI_SCADENZE_GIORNI"'
```
- **Esito giusto:** `PI_SCADENZE_GIORNI=180`. Vai alla parte C.
- **Se va male:** una riga vuota dopo `=`: mandamela (le e-mail partono lo stesso con 180 giorni).

**B.13 (solo se B.9 o B.10 vanno male) Salva i messaggi**
```bash
sudo docker compose logs --tail 80 api worker frontend > ~/aura_errore_prevenzione.txt 2>&1; echo fatto
```
- Mandami il file `~/aura_errore_prevenzione.txt`, poi fai B.14.

**B.14 (solo dopo B.13) Torna alla versione di prima** (colonne e tabelle delle migrazioni restano: sono vuote o
non usate e non danno fastidio)
1. `sudo git checkout <codice di B.2>`
2. `sudo docker compose build frontend api worker && sudo docker compose up -d`
3. `curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready` → `200`
4. `sudo git checkout v1` (per il prossimo aggiornamento)

---

## Parte C – Nel browser

Apri **https://aura.auslromagna.it** come **amministratore** e ricarica con **Ctrl+F5**. Tieni a portata
`aura-dichiarazione-conflitto-2026.12-1.zip` e `aura-specialistica-2026-12-21.zip` (in Download o in
`pj\Claude outputs`).

**C.1 Prove della mattina**
Fai le prove **C.1-C.6** di `2026-12-21_dichiarazioni_aggiungi_contratto.md` (pacchetto della dichiarazione,
informativa sulla privacy, dichiarazione da Atti, modulo RUP, creazione del contratto, Aggiungi contratto).

**C.2 Il menu**
- **Esito giusto:** fra **Manutenzione** ed **Energia** c'è **Prev. incendi** (icona della fiamma). Manutenzione ha
  le schede **Sedi** e **Padiglioni**; Prev. incendi ha **Sedi, Attività soggette, Scadenze, Squadra antincendio,
  Elenco DPR 151**.

**C.3 Elenco DPR 151**
**Prev. incendi → Elenco DPR 151**.
- **Esito giusto:** 172 righe nell'ordine dell'Allegato (1.1.A, 1.2.B, …); le righe delle attività 5, 34, 49, 68,
  71, 72, 74, 75 hanno «In evidenza» spuntato.

**C.4 Dati antincendio di una sede**
**Patrimonio → Sedi**, scheda singola di un ospedale: fra i campi ci sono Altezza antincendio, Compartimento
più grande, Rivelazione in tutti i locali, Scale protette, Posti letto, N. di posizione VVF… Scrivi i valori veri
(se li hai) e salva.
- **Esito giusto:** i valori restano dopo aver ricaricato.

**C.5 Attività soggetta e scadenza**
**Prev. incendi → Attività soggette → Attività delle sedi** → aggiungi una riga: la sede di C.4, attività **★ 68…**
(le preferite sono in cima alla casella), tipo di permesso SCIA, data SCIA (vera o di prova), salva.
- **Esito giusto:** «Numero» 68 e «Prossimo rinnovo» = data SCIA + 5 anni compilati da soli. Una seconda attività
  68 nella stessa sede viene rifiutata con un messaggio. In **Scadenze** (periodo «tutti») c'è la riga della sede.

**C.6 Squadra antincendio**
**Prev. incendi → Squadra antincendio**, scegli la sede di C.4.
- **Esito giusto:** con tutti i dati: «Componenti aggiuntivi della squadra: N», le classi della RTV V.11 e, se la sede
  è abbinata in SISEPS, i posti letto di SISEPS. Se manca un dato, la pagina dice quale. Le scadenze del piano DM
  19/3/2015 (24/04/2027, 24/04/2029) sono in fondo.

**C.7 Manutenzione → Padiglioni**
- **Esito giusto:** a sinistra solo le sedi con almeno due padiglioni; un clic su una sede mostra a destra i suoi
  padiglioni.

**C.8 Permessi di un singolo utente**
**Amministrazione → Gruppi → Singoli utenti**: scegli un utente non amministratore.
- **Esito giusto:** tutte le voci su «Da gruppo (…)». Cambia una scheda (es. Prev. incendi → Elenco DPR 151) in
  «Inattivo»: si salva subito. Al prossimo accesso di quell'utente la scheda non c'è; riportala a «Da gruppo».
  Scegliendo un utente del gruppo Admin il testo dice che non ci sono permessi personali e i menu sono spenti.

**C.9 Destinatari delle e-mail antincendio**
**Amministrazione → Gruppi → Destinatari delle e-mail**.
- **Esito giusto:** c'è il tipo **Scadenze antincendio**. Scegli chi deve ricevere l'e-mail del lunedì e salva
  (senza scelte la ricevono i Tecnici).

**C.10 Doppio clic sulla mappa**
**Patrimonio → Mappa**, allontanati finché si vedono più comuni, poi doppio clic vicino a un ambulatorio lontano
dagli ospedali.
- **Esito giusto:** la mappa va sull'**ospedale più vicino**. Da vicino (un solo comune) il doppio clic va ancora
  sulla sede più vicina.

**C.11 Elenco antincendio dell'assistente specialistico**
**Archivi → Pacchetti**, carica `aura-specialistica-2026-12-21.zip`.
- **Esito giusto:** l'analisi mostra l'elenco **antincendio** aggiornato alla versione 2026.12.5 (1.244 norme); gli
  altri elenchi invariati. Conferma l'importazione. Poi **Archivi → Argomenti → Aggiornamento e distribuzione →
  Aggiorna ora** (il giro scarica i testi che hanno un indirizzo: può durare a lungo).
- Le voci nuove hanno l'etichetta `censimento_2026_12`; quelle «da verificare» vanno confermate o corrette con
  calma.

**Cosa mandarmi:** esiti di B.2, B.5, B.6, B.9, B.11, B.12 e di C.1-C.11.
