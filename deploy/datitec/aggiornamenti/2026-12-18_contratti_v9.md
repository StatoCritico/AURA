# Aggiornamento del 18/12/2026 – Contratti alla v9 (accordi quadro) prima della migrazione 0109 – istruzioni passo per passo

**Perché**

Al passo B.8 dell'aggiornamento della sera la 0109 si è fermata con «Tabella contratti non alla v9 (accordi
quadro)». Il controllo di sola lettura delle 13:24 ha mostrato che su datitec la tabella `contratti` è ancora alla
**v8**: codice di 6 caratteri, formato del codice senza AQ, trigger della v8. La v9 del piano di sviluppo
(`09_migrazione_v9.sql`, 9/11/2026) non era mai stata eseguita: era scritta per il database `nocobase`, che ora non
si usa più.

La nuova migrazione **0107** porta la tabella alla v9 nel database `aura`:
- codice fino a 10 caratteri (stessa collazione di prima);
- formato del codice con gli accordi quadro (AQNN) e i contratti applicativi (AQNNCANN);
- colonna della consorziata esecutrice (`esecutrice_id`).

I trigger dei codici li sostituisce poi la 0109, che contiene già le regole degli AQ. La 0109 si era fermata al primo
controllo, prima di cambiare qualsiasi cosa; la copia di sicurezza del passo B.6 (`~/aura_prima_0109.sql`) resta
valida.

Provata su MySQL 8.0.46 con lo schema della v8 e le collazioni di datitec, due volte di seguito: dopo 0107 e 0109 il
contratto già presente resta com'era; si creano 27G01, GS04 (a mano), GS05, 25L02, AQ01 e AQ01CA01; lo storico
registra le modifiche.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male (anche una riga
`ALTRO` o `MANCA` dove non è prevista), fermati e mandami il testo che vedi.

---

## Parte A – Sul PC

In **PowerShell**, nella cartella `pj\AURA`.

**A.1 Salva il file** `AURA_contratti_v9_1812.patch` nella cartella **Download**.

**A.2 Controlla il punto di partenza**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** `… Migrazioni 0108 e 0109: collazioni di datitec …`.
- **Se va male:** mandami la riga.

**A.3 Applica**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_contratti_v9_1812.patch"
```
- **Esito giusto:** `Applying: Migrazione 0107: contratti alla v9 …`.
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
- **Esito giusto:** `Fast-forward` con `0107_contratti_accordi_quadro_v9.sql`.

**B.2 Esegui la migrazione 0107**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0107_contratti_accordi_quadro_v9.sql && echo "ok 0107"
```
- **Esito giusto:** l'avviso sulla password; `lunghezza_codice 10` con `utf8mb4_unicode_ci`; `formato_codice_con_AQ OK`;
  `colonna_esecutrice_id OK`; poi `ok 0107`.
- **Se va male:** fermati e mandami il messaggio (la copia `~/aura_prima_0109.sql` contiene la tabella `contratti` di
  prima).

**B.3 Rilancia la migrazione 0109** (stesso comando del passo B.8 della sera)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0109_contratti_global_gare.sql && echo "ok 0109"
```
- **Esito giusto:** una tabella con BG e GS (GS «Global service»); i conteggi dei codici; `formato_codice_con_GS_e_G OK`;
  `interventi YES`, `ruoli YES`; i due trigger `OK 0109`; poi `ok 0109`.
- **Se va male:** fermati e mandami il messaggio.

**B.4 Prosegui** con il file `2026-12-18_tabelle_gestione.md` dal passo **B.9** (GS04, facoltativo), poi **B.10-B.14**
(ricostruzione di frontend e api, riavvio, `docker compose ps`, `ready` = 200), e infine la **parte C** nel browser
(prima le prove C del pomeriggio, poi C.1-C.10 della sera).

**Per tornare indietro** dalla 0107 e dalla 0109 (solo se B.2 o B.3 non danno gli esiti attesi): mandami l'uscita
prima di fare altro.
