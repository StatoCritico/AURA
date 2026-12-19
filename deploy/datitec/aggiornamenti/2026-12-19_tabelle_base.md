# Aggiornamento del 19/12/2026 – Tabelle dei dati per le installazioni nuove (migrazione 0029) – istruzioni passo per passo

**Perché**

Un'installazione **nuova** di AURA non funzionava: nessun file di `deploy/k8s/sql/` creava le tabelle dei dati
dell'ufficio tecnico (ambiti, comuni, sedi, catasto, padiglioni, tipi di contratto, operatori, RUP, contratti,
classificazioni, ruoli, interventi, tipi di ruolo, codici degli appalti…). Stavano nel database di NocoBase, create
dallo «schema del piano», e su datitec sono arrivate nel database `aura` con la fusione del 29/11. Chi installava AURA
da zero si trovava Patrimonio e Contratti senza tabelle (e le migrazioni 0107, 0109, 0110 non facevano nulla).

La nuova migrazione **0029** le crea come sono su datitec prima della 0107 (schema del piano v8 con la superficie
scoperta, `sedi.da_reddito`, i campi dei contratti aggiunti dopo, `rup`, `codici_appalti`, `tipi_ruolo`), con i 29
trigger della v8; poi 0107, 0109 e 0110 fanno il resto come su datitec. Nelle tabelle che crea mette solo vocabolari
generici: tipi di contratto AQ, CA, AD, BG (GS lo aggiunge la 0109), 8 classificazioni, i codici degli appalti
D163, D50, D50C, D36, D36C con la vigenza, 11 tipi di ruolo. **Nessun dato dell'Azienda.**

**Su datitec la 0029 non cambia nulla**: le tabelle ci sono già (`CREATE TABLE IF NOT EXISTS`), i trigger ci sono già
(`CREATE TRIGGER IF NOT EXISTS`), i dati iniziali vanno solo nelle tabelle nate dalla 0029. La si esegue solo per
allineare datitec all'elenco delle migrazioni; i passi B.2 e B.4 lo dimostrano confrontando struttura, trigger e
contenuto delle 23 tabelle prima e dopo. Non cambiano le immagini di AURA: niente ricostruzione, niente riavvio.

Provata su MySQL 8.0.46 (database con collazione predefinita `utf8mb4_0900_ai_ci`, come datitec):
- installazione nuova, tutte le migrazioni in ordine come al primo avvio: 56 file, zero errori; seconda esecuzione
  di tutto: zero errori tranne 0001-0003 (non rieseguibili da sempre) e nessuna differenza nello schema e nei dati;
- database come datitec (schema del piano v8 + superficie scoperta + v10 + tabelle di NocoBase, con righe): 0029
  senza alcuna differenza (struttura, trigger, righe); dopo, le migrazioni 0030-0112 senza errori;
- API di AURA sul database nuovo: elenchi e creazione di ambiti, comuni, sedi, padiglioni, catasto; tipi, codici,
  classificazioni, tipi di ruolo, operatori, RUP, contratti AD, AQ, CA, GS e gara, storico, interventi, ruoli: 47
  chiamate, nessun errore; `verifica_schema_nocobase.py`: compatibile, 29 trigger.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami
il testo che vedi.

---

## Parte A – Sul PC

In **PowerShell**, nella cartella `pj\AURA`.

**A.1 Salva il file** `AURA_tabelle_base_1912.patch` nella cartella **Download**.

**A.2 Controlla il punto di partenza**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** l'ultimo commit del ramo `v1` (quello del 18/12 o una patch del 19/12 già applicata): va bene
  qualunque, la patch tocca solo file suoi più il README delle migrazioni e `kustomization.yaml`.

**A.3 Applica**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_tabelle_base_1912.patch"
```
- **Esito giusto:** `Applying: Migrazione 0029: tabelle dei dati dell'ufficio tecnico per le installazioni nuove`.
- **Se va male:** `git am --abort` e mandami il messaggio.

**A.4 Pubblica**
```powershell
git push
```
- **Esito giusto:** l'ultima riga contiene `v1 -> v1`.

---

## Parte B – Su datitec

In **SSH su datitec**, cartella `/srv/aura`.

**B.1 Scarica**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con `0029_tabelle_dati_base.sql`.

**B.2 Fotografia prima** (struttura e trigger delle 23 tabelle, poi il loro contenuto; sola lettura)
```bash
T="ambiti comuni sedi catasto padiglioni macro_categorie_asset categorie_asset asset tipi_contratto operatori rup codici_appalti classificazioni contratti contratti_storico interventi ruoli tipi_ruolo tipi_documento modelli richieste_documenti cartelle documenti"
```
```bash
sudo docker exec nocobase-mysql-1 sh -c "exec mysqldump -uroot -p\"\$MYSQL_ROOT_PASSWORD\" --no-data --skip-dump-date --triggers aura $T" > ~/schema_prima_0029.sql && sudo docker exec nocobase-mysql-1 sh -c "exec mysql -uroot -p\"\$MYSQL_ROOT_PASSWORD\" -N aura -e 'CHECKSUM TABLE $(echo $T | sed 's/ /, /g')'" > ~/righe_prima_0029.txt && wc -l ~/schema_prima_0029.sql ~/righe_prima_0029.txt
```
- **Esito giusto:** gli avvisi sulla password; poi due righe con i numeri di righe dei file, la seconda con **23**
  (una per tabella).
- **Se va male:** se compare «Table 'aura.xxx' doesn't exist», mandamelo e fermati: su datitec manca una tabella che
  la 0029 creerebbe (con i suoi dati iniziali), e va deciso prima.

**B.3 Esegui la migrazione 0029**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0029_tabelle_dati_base.sql && echo "ok 0029"
```
- **Esito giusto:** l'avviso sulla password; una tabella con `tabelle_prima` **23** e `tabelle_dopo` **23**, i trigger
  e i conteggi di tipi, classificazioni, codici e tipi di ruolo **come sono oggi** (la 0029 non ne aggiunge); poi
  `ok 0029`.
- **Se va male:** mandami il messaggio. Un errore «Unknown column … in 'NEW'» vorrebbe dire che su datitec manca uno
  dei trigger della v8 su una tabella con colonne diverse: non è cambiato nulla nelle tabelle esistenti.

**B.4 Fotografia dopo e confronto**
```bash
sudo docker exec nocobase-mysql-1 sh -c "exec mysqldump -uroot -p\"\$MYSQL_ROOT_PASSWORD\" --no-data --skip-dump-date --triggers aura $T" > ~/schema_dopo_0029.sql && sudo docker exec nocobase-mysql-1 sh -c "exec mysql -uroot -p\"\$MYSQL_ROOT_PASSWORD\" -N aura -e 'CHECKSUM TABLE $(echo $T | sed 's/ /, /g')'" > ~/righe_dopo_0029.txt && diff ~/schema_prima_0029.sql ~/schema_dopo_0029.sql && diff ~/righe_prima_0029.txt ~/righe_dopo_0029.txt && echo "NESSUNA DIFFERENZA"
```
(se la variabile `T` non c'è più, per esempio dopo una nuova connessione SSH, ripeti prima il primo comando di B.2)
- **Esito giusto:** gli avvisi sulla password e poi `NESSUNA DIFFERENZA`.
- **Se va male:** se `diff` mostra delle righe, mandamele (i file `~/schema_*_0029.sql` e `~/righe_*_0029.txt`
  restano nella tua cartella). Righe che iniziano con `>` con un `CREATE TRIGGER` = un trigger della v8 che su datitec
  mancava ed è stato aggiunto.

**B.5 Pulizia** (facoltativa)
```bash
rm ~/schema_prima_0029.sql ~/schema_dopo_0029.sql ~/righe_prima_0029.txt ~/righe_dopo_0029.txt
```

---

## Parte C – Prove

**C.1 Compatibilità dello schema** (sola lettura)
```bash
sudo docker compose exec api sh -c 'python deploy/manutenzione/verifica_schema_nocobase.py --url "$DATABASE_URL"'
```
- **Esito giusto:** `Compatibile con AURA: sì` (le righe «Facoltative assenti» e «Colonne … non note ad AURA» non
  sono errori); `Trigger:` con un numero (o il messaggio che non sono visibili all'utente di AURA).

**C.2 Nel browser** (facoltativo): AURA → Patrimonio → Sedi e Contratti → Contratti si aprono come prima.

**Per tornare indietro** (non serve: su datitec la 0029 non cambia nulla): `git revert` del commit della patch.
