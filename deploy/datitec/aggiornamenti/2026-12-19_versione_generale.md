# Aggiornamento del 19/12/2026 – Versione generale distribuibile (compose di produzione, territorio dell'ente, niente riferimenti al primo ente) – istruzioni passo per passo

**Perché**

AURA si distribuisce come software open source riusabile da qualsiasi azienda sanitaria o ente. Due cose lo
impedivano:

1. **Compose di produzione** (`deploy/docker/docker-compose.yml`, per un server qualsiasi): usava le immagini del
   progetto originale (`francesco74/atti-pa-*`), non montava la cartella CONTRATTI e non aveva i servizi
   facoltativi. Ora: immagini `${AURA_REGISTRY:-ghcr.io/statocritico}/aura-<componente>:${AURA_VERSIONE:-latest}`
   con la sezione `build` (si costruiscono dal clone), workflow `.github/workflows/immagini.yml` che le pubblica a
   ogni tag `v*`, cartella CONTRATTI montata in api e worker (`AURA_CONTRATTI_HOST`), servizi facoltativi a profili
   (`visure`, `mcp`, `strumenti`), guida `manuale/installazione_docker.md` riscritta.
2. **Valori del primo ente scritti nel codice** (pulsante «Romagna» e vista della mappa sulla Romagna, codice
   fiscale dell'ente negli import MEF e ANAC, sedi del TAR, regione e province di ANNCSU, categoria «Alluvione»,
   «Infocad», esempi negli strumenti MCP e in Keycloak, host e persone reali in esempi e test). Ora sono
   **impostazioni**: Amministrazione → Profilo dell'ente → **Territorio** (codice fiscale, nome breve del territorio,
   vista d'apertura della mappa; migrazione **0118**) e variabili del `.env`. Un test di guardia
   (`common/tests/test_niente_riferimenti_ente.py`) impedisce che rientrino.

**Su datitec, dopo l'aggiornamento e prima delle impostazioni, la mappa si aprirebbe sull'Italia con il pulsante
«Territorio» e gli import MEF/ANAC chiederebbero il codice fiscale**: per questo le parti B.3 (`.env`) e C.1
(profilo) riportano i valori di prima. Il compose usato da datitec (radice + `compose.datitec.yml`) riceve solo
le sei variabili nuove.

**Ordine delle patch:** prima `AURA_visure_sister_1912.patch`, poi `AURA_tabelle_base_1912_dopo_visure.patch`,
poi questa (`AURA_versione_generale_1912.patch`).

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e
mandami il testo che vedi.

---

## Parte A – Sul PC

In **PowerShell**, nella cartella `pj\AURA`.

**A.1 Controlla il punto di partenza**
```powershell
git --no-pager log --oneline -3
```
- **Esito giusto:** in cima il commit «Migrazione 0029: tabelle dei dati…», sotto quello delle visure SISTER.
- **Se va male:** applica prima le due patch precedenti (le loro istruzioni, parte A).

**A.2 Applica**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_versione_generale_1912.patch"
```
- **Esito giusto:** `Applying: Versione generale distribuibile: …`.
- **Se va male:** `git am --abort` e mandami il messaggio.

**A.3 Pubblica**
```powershell
git push
```
- **Esito giusto:** l'ultima riga contiene `v1 -> v1`.

---

## Parte B – Su datitec

In **SSH su datitec**, cartella `/srv/aura`.

**B.1 Copia di sicurezza del database** (come negli aggiornamenti precedenti)
```bash
cd /srv/aura && sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers aura' | gzip > ~/aura_prima_versione_generale.sql.gz && ls -lh ~/aura_prima_versione_generale.sql.gz
```
- **Esito giusto:** un file di qualche MB.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con molti file, tra cui `deploy/k8s/sql/0118_ente_territorio.sql`.

**B.3 Aggiungi al `.env` i valori dell'AUSL** (prima erano scritti nel codice; se una riga c'è già, il comando non
la ripete)
```bash
for r in "OPENGA_SEDI_PREDEFINITE=tar-emilia-romagna-bologna,cds" "POPOLA_ANNCSU_REGIONE=EMIL" "POPOLA_ANNCSU_PROVINCE=FC,RA,RN" "CONTRATTI_CATEGORIE_ETICHETTE=A=Alluvione" "PATRIMONIO_NOME_GESTIONALE=Infocad" "PATRIMONIO_CF_ENTE=02483810392"; do k=${r%%=*}; sudo grep -q "^$k=" .env || echo "$r" | sudo tee -a .env; done; sudo grep -E "^(OPENGA|POPOLA_ANNCSU|CONTRATTI_CATEGORIE|PATRIMONIO_NOME|PATRIMONIO_CF)" .env
```
- **Esito giusto:** le sei righe (se `PATRIMONIO_CF_ENTE` c'era già con un altro valore, mandamelo).

**B.4 Esegui la migrazione 0118** (colonne nuove di `enti`; si può rilanciare)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0118_ente_territorio.sql && echo "ok 0118"
```
- **Esito giusto:** `ok 0118`.

**B.5 Ricostruisci e riavvia** (alcuni minuti)
```bash
sudo docker compose build frontend api worker && sudo docker compose --profile mcp build mcp-specialistica && sudo docker compose up -d && sudo docker compose --profile mcp up -d mcp-specialistica
```
- **Esito giusto:** nessun `ERROR`; alla fine i contenitori `Started` o `Running`.

**B.6 Controlla** (aspetta un minuto)
```bash
sudo docker compose --profile mcp ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** api e worker `healthy`, poi `200`.
- **Se va male:** `sudo docker compose logs --tail 80 api` e mandami l'uscita.

**B.7 Variabili arrivate ai contenitori**
```bash
sudo docker exec aura-api sh -c 'env | grep -E "^(OPENGA|POPOLA_ANNCSU|CONTRATTI_CATEGORIE|PATRIMONIO_NOME|PATRIMONIO_CF)" | sort'
```
- **Esito giusto:** le stesse sei righe di B.3.

---

## Parte C – Nel browser (come amministratore)

**C.1 Profilo dell'ente → Territorio**: Amministrazione → Profilo dell'ente, sezione **Territorio**:
- Codice fiscale dell'ente = `02483810392`
- Nome breve del territorio = `Romagna`
- Vista d'apertura della mappa: Sud `43.70`, Ovest `11.40`, Nord `44.80`, Est `12.85`

Salva. **Esito giusto:** messaggio di salvataggio, nessun errore.

**C.2 Mappa**: Patrimonio → Mappa (ricarica la pagina). **Esito giusto:** si apre sulla Romagna e il pulsante si
chiama «Romagna», come prima.

**C.3 Sede**: apri la scheda di una sede. **Esito giusto:** il campo si chiama «Censito in Infocad».

**C.4 Contratti**: nei filtri di categoria la lettera A si chiama «Alluvione».

**C.5 Webhook** (solo se usi la sincronizzazione dei RUP con Bitrix24): Archivi → Webhook → Bitrix24 → mappatura:
dominio delle e-mail dei RUP = `auslromagna.it` se non c'è già; salva.

**C.6 Modelli** (quando reimporti il pacchetto `pacchetto/aura`, versione 2026.12-2): nei dati dell'ente
`sezione_tar` = `Emilia-Romagna - Bologna` e `norma_collegio_sindacale` =
`dell'art. 18, comma 4, della L.R. Emilia-Romagna 1° giugno 2018, n. 9`.

**C.7 Assistente**: una domanda qualsiasi con l'argomento «Lavori pubblici». **Esito giusto:** risposta normale.

**Per tornare indietro:** `git revert` del commit, `sudo docker compose build frontend api worker && sudo docker
compose up -d`; le colonne della 0118 possono restare (nessuno le legge nella versione precedente).
