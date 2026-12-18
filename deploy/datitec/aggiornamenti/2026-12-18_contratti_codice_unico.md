# Aggiornamento del 18/12/2026 – Codice unico dei contratti (migrazione 0110) – istruzioni passo per passo

**Perché**

Il GS04 inserito a mano (passo B.9 della sera) è entrato due volte: sulla tabella `contratti` di datitec mancano gli
indici unici previsti dallo schema del piano, sul **codice** e su **anno + categoria + progressivo**. Senza questi
indici anche due contratti creati nello stesso momento potrebbero prendere lo stesso numero. La riga in più (id 142)
è già stata tolta e il controllo delle 13:59 non ha trovato altri doppioni.

La migrazione **0110** aggiunge i due indici. Se trovasse doppioni li elencherebbe e si fermerebbe senza cambiare
nulla. Non cambiano le immagini di AURA: niente ricostruzione, niente riavvio.

Provata su MySQL 8.0.46: con un GS04 doppio si ferma e lo elenca; senza doppioni aggiunge i due indici (anche
rilanciata); dopo, un secondo GS04 viene rifiutato.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami
il testo che vedi.

---

## Parte A – Sul PC

In **PowerShell**, nella cartella `pj\AURA`.

**A.1 Salva il file** `AURA_contratti_codice_unico_1812.patch` nella cartella **Download**.

**A.2 Controlla il punto di partenza**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** `… Migrazione 0107: contratti alla v9 …`.

**A.3 Applica**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_contratti_codice_unico_1812.patch"
```
- **Esito giusto:** `Applying: Migrazione 0110: codice unico dei contratti …`.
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
- **Esito giusto:** `Fast-forward` con `0110_contratti_codice_unico.sql`.

**B.2 Esegui la migrazione 0110**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0110_contratti_codice_unico.sql && echo "ok 0110"
```
- **Esito giusto:** l'avviso sulla password; una tabella con `uq_contratti_codice` (codice, unico `SI`) e
  `uq_contratti_progressivo` (anno, categoria, progressivo, unico `SI`); poi `ok 0110`.
- **Se va male:** se compare una tabella di doppioni e «Ci sono codici di contratto doppi» (o «progressivi doppi»),
  mandamela: non è cambiato nulla. Per altri errori mandami il messaggio.

**B.3 Controllo nel browser** (facoltativo): AURA → Contratti → Global: c'è un solo GS04, con anno 2018 e oggetto
GEMMO.

**Per tornare indietro** (non dovrebbe servire): gli indici si tolgono con
`ALTER TABLE contratti DROP INDEX uq_contratti_codice, DROP INDEX uq_contratti_progressivo`; chiedimelo prima.
