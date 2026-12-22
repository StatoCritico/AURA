# Aggiornamento del 22/12/2026 – Modulo del RUP e percorso degli ambiti (migrazioni 0136 e 0137) – istruzioni passo per passo

**Che cosa cambia**

- **Nuovi affidamenti**: DL, CSE, DEC e operatore economico con i suggerimenti dall'anagrafica (l'operatore anche per
  categoria); l'e-mail trova il nome, la partita IVA o il codice fiscale trovano l'operatore; motivazione su quattro righe;
  oneri della sicurezza, sconto e manodopera in % (predefinita) o in euro; base d'asta «Oneri esclusi / Oneri inclusi».
- **Controlla gli importi con AURA**: dice «coerenti», «da verificare» o «non verificabili», che cosa manca e quali importi
  ha individuato nel preventivo.
- **Allegati**: un clic li apre nel browser, la freccia li scarica per aprirli con Acrobat o altro programma.
- **Patrimonio → Ambiti**: colonna «Percorso documenti manutenzione» (più ambiti possono avere lo stesso percorso).
- **Database:** migrazioni **0136** e **0137** (colonne nuove facoltative). Si ricostruiscono **frontend, api e worker**.
  Aggiornato anche il sito.

**Provato:** tutte le migrazioni su MySQL 8.0.46, 0136 e 0137 due volte; test common, api e Flutter.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; altrimenti fermati e mandami il testo.

---

## Parte A – La fa Claude

Claude controlla che v1 su GitHub sia ancora **26ca5c2**, pubblica e riallinea `pj\AURA` del PC.

---

## Parte B – Su datitec (SSH)

**B.1 Entra nella cartella di AURA e annota la versione**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `26ca5c2` oppure `8e846ef`: **scrivila da parte**.
- **Se va male:** un altro codice: fermati e mandami la riga.

**B.2 Copia di sicurezza delle tabelle che cambiano**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction aura proposte_contratto ambiti server_mcp' > ~/copia_rup_ambiti_2026-12-22.sql && ls -l ~/copia_rup_ambiti_2026-12-22.sql
```
- **Esito giusto:** l'avviso sulla password (da ignorare) e una riga con il file, dimensione più di 0.
- **Se va male:** mandami il messaggio.

**B.3 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `0136_proposte_oneri.sql` e `0137_ambiti_percorso.sql`.
- **Se va male:** fermati e mandami il messaggio.

**B.4 Solo se in B.1 c'era `8e846ef`** (contratti ANAC non ancora installati): esegui adesso il passo **B.4** di
`2026-12-22_mcp_anac.md` (migrazione 0135), poi torna qui a B.5.
- **Se in B.1 c'era `26ca5c2`:** passa a B.5.

**B.5 Esegui la migrazione 0136**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0136_proposte_oneri.sql && echo "ok 0136"
```
- **Esito giusto:** l'avviso sulla password (da ignorare), una tabella con tre righe (`oneri_sicurezza_tipo`, `oneri_sicurezza_percentuale`, `oneri_inclusi`), poi `ok 0136`.
- **Se va male:** mandami il messaggio (la migrazione si può rilanciare).

**B.6 Esegui la migrazione 0137**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0137_ambiti_percorso.sql && echo "ok 0137"
```
- **Esito giusto:** l'avviso sulla password (da ignorare), una tabella con una riga (`percorso_manutenzione | varchar(400)`), poi `ok 0137`.
- **Se va male:** mandami il messaggio (la migrazione si può rilanciare).

**B.7 Ricostruisci frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.8 Riavvia**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Recreated` / `Started` per frontend, api e worker.
- **Se va male:** mandami il messaggio.

**B.9 Aspetta un minuto e controlla**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`. Vai alla parte C.
- **Altro numero:** aspetta un altro minuto e ripeti; se non cambia vai a B.10.

**B.10 Solo per tornare indietro** (metti il codice di B.1 al posto di CODICE)
```bash
sudo git checkout CODICE && sudo docker compose build frontend api worker && sudo docker compose up -d; sudo git checkout v1
```
- Poi mandami `sudo docker compose logs --tail 80 api`. Le colonne nuove non danno fastidio alla versione vecchia.

**Dopo la parte B, se in B.1 c'era `8e846ef`:** completa l'aggiornamento ANAC con `sudo docker compose --profile mcp build
mcp-anac`, `sudo docker compose --profile mcp up -d mcp-anac` e i passi B.8-B.10 e la parte C di `2026-12-22_mcp_anac.md`.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Persone.** Contratti → Nuovi affidamenti → **Nuovo affidamento**, categoria **L**. Fai clic su **DL**, poi scrivi
qualche lettera.
- **Esito giusto:** compare l'elenco; scegliendo un nome si compilano l'e-mail (se nota) e «Dipendente / Professionista
  esterno». Con nome vuoto, l'e-mail aziendale di un RUP scritta per intero trova il nome.

**C.2 Operatore.** Fai clic su **Operatore economico**.
- **Esito giusto:** l'elenco parte da chi ha già contratti di categoria L. Con una partita IVA presente in Operatori,
  scritta per intero, si compilano nome e codice fiscale.

**C.3 Importi.** Oneri 5 %, sconto 10 %.
- **Esito giusto, «Oneri esclusi» con base d'asta 100000:** oneri 5.000,00 € in aggiunta, importo contrattuale **95.000,00 €**.
- **Esito giusto, «Oneri inclusi» con base d'asta 105000:** oneri 5.000,00 € a scorporo, importo ribassabile 100.000,00 €,
  importo contrattuale **95.000,00 €**.

**C.4 Controllo degli importi.** In una bozza senza importi allega un preventivo e premi **Controlla gli importi con AURA**.
- **Esito giusto:** «Importi non verificabili», con che cosa manca e gli importi individuati. Compilati gli importi e
  premuto **Salva**, l'esito si aggiorna.
- **Se dice che il modello linguistico non ha risposto:** il controllo sul testo vale lo stesso; mandami la riga.

**C.5 Allegati.** Fai clic sul preventivo allegato, poi prova la freccia **Scarica**.
- **Esito giusto:** il clic lo apre in una nuova scheda; la freccia lo scarica e, aprendo il file scaricato, parte Acrobat
  (o il programma che il computer usa per i PDF).
- **Per farlo partire da solo:** in Edge o Chrome, nell'elenco dei download, menu «…» del file PDF → **Apri sempre i file
  di questo tipo** (o con il visualizzatore di sistema).

**C.6 Ambiti.** Patrimonio → **Ambiti**: scrivi il percorso di due ambiti, anche uguale, e premi **Salva**.
- **Esito giusto:** dopo **Ricarica** i percorsi ci sono ancora.
