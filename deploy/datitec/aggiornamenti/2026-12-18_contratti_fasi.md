# Aggiornamento del 18/12/2026 (pomeriggio) – RUP (Elimina, colonna Contratti), sottovoci di Contratti, doppio clic, tipi di ruolo, schede singole, fasi v06 – istruzioni passo per passo

**Cosa contiene**

- **Contratti → RUP**: colonna **Contratti** (a destra di «Attivo») con il numero dei contratti correnti di ogni RUP;
  **Elimina RUP…** (solo amministratore) che chiede a chi riversare i contratti; in **Unisci RUP** la casella
  «Elimina il doppione dopo l'unione».
- **Contratti**: sottovoci **Diretti · Accordi quadro · Contratti applicativi · Gare · Global** (Global vuota finché non
  esiste un tipo di contratto con sigla GS).
- **Doppio clic** che apre la scheda: ora funziona sempre, anche fatto con calma, con i filtri attivi, sulla riga già
  selezionata, in Contratti, Operatori, RUP, tabelle e Patrimonio → Sedi; nelle Sedi la ricerca resta tornando
  all'elenco.
- **Contratti → Tipi di ruolo**: la scheda non è più vuota; pulsante **Importa i tipi di ruolo…** (amministratore).
- **Schede singole** (sedi, contratti, RUP, tabelle): caselle con bordo sottile, etichette allineate a destra,
  **modifica con un clic dentro la casella** (Invio o clic fuori salva, Esc annulla).
- **Fasi v06** al posto delle v04: **Affidamento 00-29** (era «Amministrazione»), **Progettazione 30-39** (31 DOCFAP,
  32 DIP, 33 PFTE … 37 Pareri), **Esecuzione 40-60**, Chiusura 91-98, Archivio 99. Gli atti già classificati passano
  alla fase nuova; le cartelle esistenti non si rinominano (la migrazione delle cartelle si fa fuori da AURA; dalla
  patch successiva AURA riconosce solo i nomi v06). L'elenco di
  lavoro è nel repository: `progettazione/fasi/fasi_contratti_v06.xlsx` (vedi `progettazione/fasi/LEGGIMI.md`).

Una migrazione (**0108**). Cambiano le immagini di **frontend** e **api**. Nessun cambio al file `.env`.

**Tempo:** circa 45 minuti (A 5, B 15, C 25).

**Regole:** un comando per passo; esegui il passo successivo solo se l'esito è quello giusto; se qualcosa va male,
fermati e mandami il testo che vedi.

---

## Parte A – Sul PC: applicare e pubblicare

Tutti i passi in **PowerShell sul PC**.

**A.1 Salva il file della patch**
Scarica `AURA_contratti_fasi_1812.patch` dalla chat e lascialo nella cartella **Download**.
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
- **Esito giusto:** `… (HEAD -> v1, origin/v1, …) RUP: codici fiscali con caratteri in mezzo …` (l'aggiornamento di
  stanotte, «Unisci RUP»).
- **Se va male:** se è un'altra riga, fermati e mandamela.

**A.5 Applica**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_contratti_fasi_1812.patch"
```
- **Esito giusto:** `Applying: Aggiornamento del 18/12 pomeriggio: …`, senza errori.
- **Se va male:** esegui `git am --abort` e mandami il messaggio che avevi visto.

**A.6 Controlla che il file delle fasi ci sia**
```powershell
dir progettazione\fasi
```
- **Esito giusto:** `fasi_contratti_v06.xlsx` e `LEGGIMI.md`.

**A.7 Pubblica su GitHub**
```powershell
git push
```
- **Esito giusto:** l'ultima riga contiene `v1 -> v1`.
- **Se va male:** mandami il messaggio (non usare `--force`).

---

## Parte B – Su datitec: migrazione, immagini e riavvio, con verifica

Tutti i passi in **SSH su datitec**, nella cartella `/srv/aura`.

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
- **Esito giusto:** in alto `… Aggiornamento del 18/12 pomeriggio: …`, sotto `… RUP: codici fiscali con caratteri in
  mezzo …`.

**B.6 Fai una copia della tabella delle fasi e degli atti** (sicurezza, prima della migrazione)
```bash
sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction aura fasi bozze modelli' > ~/aura_prima_0108.sql && ls -lh ~/aura_prima_0108.sql
```
- **Esito giusto:** l'avviso sulla password (da ignorare) e il file con una dimensione di qualche centinaio di kB o più.
- **Se va male:** se il file è vuoto o c'è un errore, fermati e mandami il messaggio.

**B.7 Applica la migrazione delle fasi**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0108_fasi_v06.sql && echo "ok 0108"
```
- **Esito giusto:** una tabella con una riga per ente: `affidamento 21`, `progettazione 7`, `esecuzione 18`,
  `altre 0`, `chiusura 5`, `archivio 1`, `attive 52`, `disattivate 0` (con fasi aggiunte a mano o provvisorie
  vecchie possono esserci qualche attiva in più o qualche disattivata), poi `ok 0108`.
- **Se va male:** fermati e mandami il messaggio (la migrazione si può rieseguire; la copia del passo B.6 permette di
  tornare indietro).

**B.8 Controllo delle fasi e degli atti** (sola lettura)
```bash
echo "SELECT f.nome_sottocartella AS fase, f.attiva, COUNT(b.id) AS atti FROM fasi f JOIN bozze b ON b.fase_id = f.id GROUP BY f.id, f.nome_sottocartella, f.attiva ORDER BY f.codice;" | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura'
```
- **Esito giusto:** gli atti stanno nelle fasi v06 (es. `23_Aggiudicazione`, `49_Contab`), nessuno in nomi v04 come
  `09_Atto` o `45_Contab`.
- **Se va male:** mandami l'uscita.

**B.9 (facoltativo, sola lettura) Guarda la tabella dei tipi di ruolo**
```bash
echo "SHOW COLUMNS FROM tipi_ruolo; SELECT COUNT(*) AS tipi FROM tipi_ruolo; SELECT tipo_ruolo, COUNT(*) AS ruoli FROM ruoli GROUP BY tipo_ruolo;" | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura'
```
- **Esito giusto:** le colonne della tabella `tipi_ruolo`, quante voci ha e i tipi usati nei ruoli. Mandami l'uscita.
- **Se va male:** `Table 'aura.tipi_ruolo' doesn't exist`: mandamelo (la scheda funziona lo stesso, ma il pulsante
  d'importazione non potrà scrivere).

**B.10 Ricostruisci le immagini di frontend e api** (alcuni minuti)
```bash
sudo docker compose build frontend api
```
- **Esito giusto:** `Built` (o `naming to …`) per i due servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.11 Riavvia i servizi con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** righe `Recreated` / `Started` per frontend e api.

**B.12 Aspetta due minuti, poi controlla che siano accesi**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`.

**B.13 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`.

**B.14 (solo se B.12 o B.13 vanno male) Salva i messaggi e torna indietro**
```bash
sudo docker compose logs --tail 300 api frontend > ~/aura_1812b.log; grep -n -i "error\|traceback\|exception" ~/aura_1812b.log | tail -40
```
Mandami l'uscita, poi torna alla versione di prima:
1. `sudo git checkout HEAD~1` → `HEAD is now at … RUP: codici fiscali con caratteri in mezzo …`
2. `sudo docker compose build frontend api` → `Built`
3. `sudo docker compose up -d` → `Recreated` / `Started`
4. Le fasi restano v06 (la versione di prima le mostra senza problemi). Per riportarle alle v04 servirebbe la copia di
   B.6: non farlo da solo, dimmelo.

---

## Parte C – Nel browser (come amministratore)

Apri AURA e premi **Ctrl+F5**.

### RUP

**C.1 Colonna Contratti**
- **Dove:** Contratti → RUP. Guarda la colonna **Contratti**, subito a destra di **Attivo**.
- **Esito giusto:** per ogni RUP un numero (0 se non ne ha): tutti i tipi insieme (diretti, accordi quadro,
  applicativi, gare); i contratti chiusi non si contano.
- **Se va male:** mandami il nome del RUP e i due numeri (colonna e quelli che vedi in Contratti).

**C.2 Elimina la 59** (doppione rimasto dall'unione con la 7)
- Seleziona con un clic la riga con ID **59** (non attiva), premi **Elimina RUP…**.
- **Esito giusto:** «Non ha contratti: si può eliminare…». Premi **Elimina**: «RUP id 59 eliminato.»; la 59 non c'è più,
  la 7 resta con i suoi contratti.
- **Se va male:** se la finestra dice che ha dei contratti, premi Annulla e mandami il numero; se compare «Il database
  ha rifiutato l'eliminazione, nulla è cambiato…» mandami il testo.

**C.3 Unisci con eliminazione del doppione** (solo se hai un altro doppione vero, o con due RUP di prova)
- **Unisci RUP…**: sotto i campi c'è la casella **«Elimina il doppione dopo l'unione»**, già spuntata.
- **Esito giusto:** dopo **Unisci** il messaggio finisce con «L'id … è stato eliminato.» e il doppione sparisce.

**C.4 Elimina un RUP con contratti** (facoltativo, solo se serve davvero)
- **Esito giusto:** «Ha N contratti…: scegli a quale RUP riversarli»; **Riversa ed elimina** resta spento finché non
  scegli un RUP; dopo la conferma la colonna Contratti del RUP scelto ha N in più.

### Contratti e doppio clic

**C.5 Sottovoci**
- **Dove:** Contratti → Contratti.
- **Esito giusto:** nell'ordine **Diretti · Accordi quadro · Contratti applicativi · Gare · Global**. Diretti ha i
  contratti della vecchia «Contratti» tranne i bandi di gara (tipo BG), che ora sono in Gare. Global è vuota con il
  testo «Nessun global service…»: è giusto. In tutte ci sono le lettere della categoria.

**C.6 Doppio clic con i filtri**
- In **Diretti** accendi una lettera (es. L), poi fai doppio clic su una riga, anche con calma e anche su una riga già
  selezionata.
- **Esito giusto:** si apre sempre la scheda di quella riga. Un solo clic sulla riga selezionata apre la modifica della
  cella dopo mezzo secondo.

**C.7 Doppio clic nelle Sedi**
- **Patrimonio → Sedi**: scrivi nella casella **Cerca** e premi Invio; doppio clic su una riga; poi torna a **Elenco**.
- **Esito giusto:** si apre la scheda; tornando all'elenco la ricerca è ancora lì. Funziona anche dopo aver scorso
  l'elenco e con i filtri delle colonne.

**C.8 Tipi di contratto**
- **Contratti → Tipi di contratto**: la colonna «Sottovoce di Contratti» mostra Diretti per AD e Gare per BG.

### Tipi di ruolo

**C.9 Elenco**
- **Contratti → Tipi di ruolo**.
- **Esito giusto:** la tabella non è vuota: Codice, Tipo di ruolo, Nomi in Bitrix24, Ruoli, Dove, Fonte. «Tabella
  dell'archivio» = già presenti; «Da importare» e «Solo nei ruoli» = mancanti.

**C.10 Importa**
- Premi **Importa i tipi di ruolo…**.
- **Esito giusto:** «Colonne trovate: …» e l'elenco delle voci da aggiungere, spuntate, con la fonte. Togli la spunta a
  quelle che non vuoi, poi **Aggiungi N tipi di ruolo**: «Tipi di ruolo aggiunti: N»; riaprendo il pulsante: «Nessun
  tipo di ruolo da aggiungere».
- **Se va male:** un testo rosso nella finestra o un errore dopo «Aggiungi»: non riprovare, mandami il testo e l'uscita
  di B.9.

### Schede singole

**C.11 Aspetto**
- **Patrimonio → Sedi**, doppio clic su una sede.
- **Esito giusto:** ogni valore in una casella con bordo grigio sottile; le etichette senza riquadro, allineate a destra
  vicino alla casella; i campi che non si cambiano (ID, date, campi di Bitrix24) con il fondo grigio; niente pulsante
  «Salva» né matita.

**C.12 Modifica con un clic**
- Clic dentro un campo modificabile (es. Note), aggiungi una parola, **Invio**.
- **Esito giusto:** una rotellina per un attimo, poi resta il valore nuovo; la pagina resta allo stesso punto.
- Poi: clic in un campo, scrivi, **Esc** → torna il valore di prima. Clic in un campo, cambia, clic fuori (o Tab) → si
  salva. Rimetti i valori di prima.

**C.13 Errore sotto la casella**
- In una data scrivi `31/02/2026` e premi Invio.
- **Esito giusto:** il messaggio rosso sotto la casella e torna il valore di prima.

**C.14 Scheda del contratto**
- **Contratti → Diretti**, doppio clic su un contratto, sotto-scheda «Dati»: come C.11-C.12; le frecce
  «Precedente»/«Successiva» funzionano come prima e il numero «n / totale» non cambia dopo un salvataggio.

**C.15 Utente con solo «Mostra»** (facoltativo)
- **Esito giusto:** tutte le caselle grigie, non si scrive; nessun pulsante Unisci/Elimina RUP né Importa tipi di ruolo.

### Fasi v06

**C.16 Atti → Fasi**
- **Esito giusto:** i riquadri sono **Affidamento (00-29)**, **Progettazione (30-39)**, **Esecuzione (40-60)**,
  **Chiusura**, **Archivio**; non c'è più «Amministrazione». In Progettazione: 31 DOCFAP, 32 DIP, 33 PFTE … 37 Pareri.

**C.17 Atti già scritti**
- **Atti → I miei atti**: un atto che prima era nella fase «09 Atto» ora mostra «23 Aggiudicazione».

**C.18 Nuovo atto**
- **Nuovo atto** con un contratto: il menu «Fase» ha le intestazioni dei gruppi; con «23 Aggiudicazione» la destinazione
  finisce con `…\23_Aggiudicazione`.

**C.19 Cronologia del contratto** (aggiornato dopo la decisione delle 11:26: solo nomi v06)
- Contratti → scheda di un contratto → **Cronologia**: i documenti nelle cartelle con i nomi v06 compaiono; le
  cartelle con altri nomi (v04 come `45_Contab`, o nomi liberi) sono elencate in un avviso «Cartelle non nell'elenco
  delle fasi, non lette». Con l'aggiornamento della patch successiva (tabelle e gestione) è così; con la sola patch del
  mattino le cartelle v04 vengono ancora lette.

**C.20 Eliminazione da Amministrativo** (facoltativo, con un utente del gruppo Amministrativi)
- **Esito giusto:** un atto in fase 23 ha il cestino; uno in fase 48 no (lo elimina il RUP).

---

## Cosa mandarmi

| Passo | Cosa |
|---|---|
| A.7 | l'ultima riga di `git push` |
| B.7 | la tabella dei conteggi delle fasi |
| B.8 | solo se compaiono atti in fasi v04 |
| B.9 | l'uscita (colonne di `tipi_ruolo`, numero di voci, tipi usati) |
| B.12-B.13 | lo stato dei contenitori e il codice `200` |
| C.2 | il messaggio dopo «Elimina» |
| C.10 | il numero di tipi aggiunti |
| C.1-C.20 | solo ciò che non va come descritto |

## Domande aperte (rispondimi quando vuoi)

1. **Cartelle doppie**: un contratto che ha già la cartella v04 `09_Atto` riceverà i nuovi atti in `23_Aggiudicazione`.
   Va bene, o AURA deve salvare nella cartella vecchia della stessa fase quando esiste già?
2. **Eliminazione**: Modifiche, Opzioni, Varianti, Ordini e Fatture (ora 41-45) passano in Esecuzione: i loro atti li
   elimina il RUP e non più l'Amministrativo. Confermi?
3. **40 Professionisti** (progettista, CSE, DL): in Esecuzione o in Progettazione?
4. Alcune parole chiave per riconoscere le cartelle sono molto generiche (MAIL, RICHIESTA, NOTA, CERTIFICATO,
   PROGETTO): le restringiamo nel file Excel?
5. **Global service**: quando serve, va creato in NocoBase un tipo di contratto con sigla **GS** (in AURA la tabella dei
   tipi di contratto è in sola lettura).
