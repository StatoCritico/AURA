# Aggiornamento del 18/12/2026 – Correzione delle migrazioni 0108 e 0109 (collazioni) – istruzioni passo per passo

**Cosa corregge**

Su datitec la tabella `fasi` e le tabelle dei contratti usano la collazione `utf8mb4_unicode_ci`, mentre il database
`aura` ha come predefinita `utf8mb4_0900_ai_ci`. Per questo:
- la **0108** si fermava con `ERROR 1267 … Illegal mix of collations` (passo B.7 dell'aggiornamento del pomeriggio):
  le tabelle di appoggio ora prendono la collazione della tabella `fasi`;
- la **0109** si sarebbe installata senza errori, ma poi la creazione di una **gara** si sarebbe fermata con lo stesso
  errore: il trigger dei codici ora non dipende più dalla collazione del database.

La 0108 si era fermata prima di toccare i dati: aveva solo aggiunto tre colonne vuote alla tabella `fasi`
(`parole_chiave`, `bitrix_lavori`, `bitrix_servizi`). Si rilancia così com'è.

Provate su MySQL 8.0.46 con le stesse collazioni di datitec: 0108 da fasi v04 (52 fasi: 21/7/18/5/1, codici dei
modelli di atto convertiti), 0109 e poi gare 27G01 e 27G02, GS04 a mano e GS05, 27L01, AQ01, AQ01CA01; tutte e due
rilanciate una seconda volta senza errori.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami
il testo che vedi.

---

## Parte A – Sul PC

In **PowerShell**, nella cartella `pj\AURA`.

**A.1 Salva il file** `AURA_correzione_collazioni_1812.patch` nella cartella **Download**.

**A.2 Controlla il punto di partenza**
```powershell
git --no-pager log --oneline -2
```
- **Esito giusto:** in alto `… Aggiornamento del 18/12 sera: …`, sotto `… Aggiornamento del 18/12 pomeriggio: …`.
- **Se va male:** se in alto c'è il pomeriggio, applica prima la patch della sera (passo 4 del messaggio precedente) e
  torna qui; altrimenti mandami le righe.

**A.3 Applica**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_correzione_collazioni_1812.patch"
```
- **Esito giusto:** `Applying: Migrazioni 0108 e 0109: collazioni di datitec …`.
- **Se va male:** `git am --abort` e mandami il messaggio.

**A.4 Pubblica**
```powershell
git push
```
- **Esito giusto:** l'ultima riga contiene `v1 -> v1`.

---

## Parte B – Su datitec

In **SSH su datitec**, cartella `/srv/aura`.

**B.1 Scarica la correzione**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con i file `0108_fasi_v06.sql`, `0109_contratti_global_gare.sql` e questo file.

**B.2 Controlla il commit**
```bash
sudo git log --oneline -3
```
- **Esito giusto:** in alto `… Migrazioni 0108 e 0109: collazioni di datitec …`, poi la sera e il pomeriggio.

**B.3 Rilancia la migrazione 0108** (la copia di sicurezza `~/aura_prima_0108.sql` fatta alle 13:10 resta valida:
non rifarla)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0108_fasi_v06.sql && echo "ok 0108"
```
- **Esito giusto:** l'avviso sulla password, una tabella con `affidamento 21`, `progettazione 7`, `esecuzione 18`,
  `altre 0`, `chiusura 5`, `archivio 1`, `attive 52`, poi `ok 0108`.
- **Se va male:** fermati e mandami il messaggio.

**B.4 Prosegui** dal passo **B.8** del file `2026-12-18_contratti_fasi.md` (controllo degli atti per fase) fino al
B.9; poi, dal file `2026-12-18_tabelle_gestione.md`, i passi **B.6-B.9** (copia di sicurezza e migrazione 0109) e
infine **B.10-B.14** (ricostruzione, riavvio e verifica: una volta sola).

**Per tornare indietro** (solo se B.3 dà numeri diversi da quelli attesi): mandami l'uscita prima di fare altro; la
copia `~/aura_prima_0108.sql` riporta le tabelle `fasi`, `bozze` e `modelli` a com'erano.
