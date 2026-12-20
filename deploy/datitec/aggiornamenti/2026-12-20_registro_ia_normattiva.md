# Aggiornamento del 20/12/2026 – Registro IA a sei mesi; norme aggiornate ogni notte – istruzioni passo per passo

**Cosa contiene**
- **Registro IA conservato sei mesi** (184 giorni) invece di 90: è il minimo che l'AI Act (regolamento UE
  2024/1689, art. 26 par. 6) chiede per i log dei sistemi di IA ad alto rischio. In **Amministrazione → Registro IA →
  Conservazione…**, se si sceglie meno di sei mesi, compare un avviso. Se l'ente aveva già scelto un numero di giorni,
  resta quello (passo B.4 e prova C.2).
- **Norme aggiornate ogni notte alle 03:30 anche su datitec**: il servizio `normattiva-sync` (Libreria normativa e
  avvisi normativi agli autori e ai RUP) finora su datitec partiva **solo** con Archivi → Aggiornamenti → Normattiva →
  «Aggiorna ora». Ora parte con gli altri servizi, come nel compose di produzione: un piccolo programma
  (`deploy/docker/pianifica.py`, ora italiana) lo esegue ogni notte alle 03:30. «Aggiorna ora» funziona come prima.

**Migrazioni:** nessuna. **Ricostruzione:** api, worker e normattiva-sync. Sito aggiornato (Guida, Assistente AI,
AURA per i servizi IT, Novità).

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male (anche una riga
`ALTRO` o `MANCA` dove non è prevista), fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude

Quando gli dai il via, Claude controlla che v1 su GitHub sia ancora **1355df5** (RAG degli archivi), pubblica il
commit di questo aggiornamento su v1 e riallinea il clone `pj\AURA` del PC se è acceso. Ti comunica il codice del
commit pubblicato.

**Prerequisito:** su datitec è installato `2026-12-20_rag_mcp.md` (versione 1355df5).

---

## Parte B – Su datitec

Tutti i passi in **SSH su datitec**.

**B.1 Entra nella cartella di AURA**
```bash
cd /srv/aura
```

**B.2 Annota la versione di adesso** (serve solo per tornare indietro, passo B.13)
```bash
sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `1355df5`: **scrivila da parte**.
- **Se va male:** un altro codice: fermati e mandami la riga.

**B.3 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `deploy/docker/compose.datitec.yml` e `common/registro_ia.py`.
- **Se va male:** un conflitto o `HEAD detached`: fermati e mandami l'uscita.

**B.4 Guarda se l'ente ha scelto i giorni del Registro IA** (sola lettura)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -t aura -e "SELECT ente_id, conservazione_giorni, modificata_da FROM registro_ia_enti"'
```
- **Esito giusto:** l'avviso sulla password (da ignorare) e **nessuna riga**, oppure righe con `conservazione_giorni`
  = `NULL`: l'ente usa i predefiniti e passerà da solo a sei mesi.
- **Se c'è un numero** (es. `90`): l'ente lo aveva scelto e resta quello. Annotalo: alla prova C.2 premi
  «Predefiniti (184)».

**B.5 Controlla la configurazione** (non avvia niente)
```bash
sudo docker compose config --services | sort | tr '\n' ' '; echo
```
- **Esito giusto:** `api converter converter-consumatore frontend normattiva-sync rabbitmq worker` (ora compare
  anche `normattiva-sync`).
- **Se va male:** un errore o `normattiva-sync` assente: fermati e mandami l'uscita.

**B.6 Ricostruisci le immagini di api, worker e normattiva-sync** (alcuni minuti)
```bash
sudo docker compose build api worker normattiva-sync
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime 30 righe.

**B.7 Riavvia i servizi con le immagini nuove**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Recreated` / `Started` per api e worker e **`Created` + `Started` per `aura-normattiva-sync`**.
- **Se va male:** mandami l'uscita.

**B.8 Aspetta due minuti, poi controlla che siano accesi**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`, `aura-api` con `(healthy)`, e c'è la riga **`aura-normattiva-sync Up …`**.
- **Se va male:** vai al passo B.12.

**B.9 Controlla la programmazione delle norme**
```bash
sudo docker logs aura-normattiva-sync 2>&1 | tail -3
```
- **Esito giusto:** `Prossima esecuzione: 21/12/2026 03:30` (o la notte dopo, se lanci il comando dopo le 03:30).
- **Se va male:** un errore (es. `ZoneInfoNotFoundError`) o il contenitore che si riavvia: mandami le ultime 30 righe
  (`sudo docker logs aura-normattiva-sync 2>&1 | tail -30`).

**B.10 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`.
- **Se va male:** vai al passo B.12.

**B.11 Passo di ritorno pronto** – niente da fare se B.8, B.9 e B.10 sono andati bene. Vai alla parte C.

**B.12 (solo se B.8 o B.10 vanno male) Salva i messaggi**
```bash
sudo docker compose logs --tail 80 api worker normattiva-sync > ~/aura_errore_registro_normattiva.txt 2>&1; echo fatto
```
- Mandami il file `~/aura_errore_registro_normattiva.txt`, poi fai B.13.

**B.13 (solo dopo B.12) Torna alla versione di prima**
1. `sudo docker compose stop normattiva-sync && sudo docker compose rm -f normattiva-sync`
2. `sudo git checkout <codice di B.2>`
3. `sudo docker compose build api worker && sudo docker compose up -d`
4. `curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready` → `200`
5. `sudo git checkout v1` (per il prossimo aggiornamento)

---

## Parte C – Nel browser: prove

Apri **https://aura.auslromagna.it** come **amministratore** e ricarica con **Ctrl+F5**.

**C.1 Conservazione del Registro IA**
Apri **Amministrazione → Registro IA**.
- **Esito giusto:** sotto la tabella la conservazione dice **184 giorni** (se in B.4 non c'erano numeri).

**C.2 Avviso sotto i sei mesi**
Premi **Conservazione…**, scrivi `30` e **Salva**.
- **Esito giusto:** compare in rosso «Meno di sei mesi: … almeno sei mesi …».
- Poi premi di nuovo **Conservazione…** e **Predefiniti (184)**: l'avviso sparisce e torna 184 giorni.

**C.3 (domani mattina) Aggiornamento notturno delle norme**
1. In SSH: `sudo docker logs aura-normattiva-sync 2>&1 | tail -5`
   - **Esito giusto:** `Esecuzione terminata con codice 0` (o `1` = parziale: alcuni atti non letti, si riprova la
     notte dopo) e `Prossima esecuzione: 22/12/2026 03:30`.
2. In AURA, **Archivi → Aggiornamenti → Normattiva**: l'ultimo aggiornamento è di stanotte, poco dopo le 03:30.
- **Se va male:** codice diverso da 0 e 1: mandami le ultime 40 righe del passo 1.

**Cosa mandarmi:** esiti di B.4, B.8, B.9, C.1-C.2 e, domani, C.3.

**Esecuzione a mano** (se serve, oltre a «Aggiorna ora»):
```bash
sudo docker compose run --rm normattiva-sync python /app
```
