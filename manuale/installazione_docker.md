# Installazione su un server Docker

Installazione di produzione su un server con Docker, senza Kubernetes. I file sono in
`deploy/docker/`. Le immagini sono `ghcr.io/statocritico/aura-*`, pubblicate su GitHub Container
Registry dal workflow `.github/workflows/immagini.yml` a ogni tag di versione `v*`; **finché non
c'è una release** (o per installare il codice del proprio clone) si costruiscono sul server con
`docker compose build` (vedi «Immagini»). Ogni ente si raggiunge dal suo sottodominio, es.
`ente.aura.esempio.it`. Serve Docker Compose 2.24 o successivo.

| Servizio | Ruolo |
|---|---|
| caddy | unico esposto (porte 80 e 443): https con Let's Encrypt, `/api` all'API, il resto all'app |
| api, frontend | API Flask e app web |
| worker, converter, converter-consumatore | verifiche, trasparenza, conversione dei documenti |
| mysql, rabbitmq | database e code, solo all'interno |
| normattiva-sync | aggiornamento delle norme ogni notte alle 03:30 |
| bim | facoltativo (profilo `bim`): conversione dei modelli IFC e visualizzatore 3D |
| visure | facoltativo (profilo `visure`): visure catastali assistite con SPID o CIE (visure-sister) |
| mcp-specialistica, mcp-rag, mcp-normattiva-adellorto | facoltativi (profilo `mcp`): server MCP dell'assistente (fonti ufficiali, archivi del RAG, Normattiva) |
| phpmyadmin | solo su richiesta (profilo `strumenti`), sulla porta 8081 del server |

I servizi facoltativi non pubblicano porte: li raggiungono API e worker sulla rete interna del
progetto Docker.

## Immagini

Il compose usa `${AURA_REGISTRY}/aura-<componente>:${AURA_VERSIONE}` (nel `.env`; predefiniti
`ghcr.io/statocritico` e `latest`) e ha per ogni servizio anche la sezione `build`, quindi le
stesse immagini si possono:

- **scaricare** dal registro, quando c'è una release: `AURA_VERSIONE=1.0.0` (o `latest`), poi
  `docker compose pull`;
- **costruire dal clone**, senza registro: `AURA_VERSIONE=locale` (un tag mai pubblicato, così
  `docker compose pull` non le sostituisce), poi `docker compose build` (e
  `docker compose --profile visure --profile mcp build` per i facoltativi). In alternativa
  `deploy/immagini.sh locale --solo-build` con `REGISTRY=ghcr.io/statocritico PREFISSO=aura-`.

Con un registro interno: `AURA_REGISTRY=registro.interno/progetto` e le immagini pubblicate lì con
`REGISTRY=registro.interno/progetto PREFISSO=aura- deploy/immagini.sh VERSIONE`.

## Certificati

Caddy ottiene e rinnova da solo i certificati Let's Encrypt:

- per il dominio principale (`DOMINIO`) all'avvio;
- per il dominio di un ente alla prima visita ("on demand"). Prima di chiederlo, Caddy domanda
  all'API se il dominio è di un ente attivo (`/api/v1/tls/consenti`, bloccato dall'esterno):
  un nome inventato non genera richieste a Let's Encrypt.

Un nuovo ente funziona appena creato con `enti.py`, senza toccare Caddy. I certificati sono nel
volume `caddy_data`: non va cancellato (Let's Encrypt limita i certificati per settimana).

## Prima installazione

**1. DNS e rete.** Due record verso l'IP pubblico del server:

```
aura.esempio.it      A  <IP>
*.aura.esempio.it    A  <IP>
```

Porte 80 e 443 aperte da internet (la 80 serve a Let's Encrypt per la verifica e a
reindirizzare su https).

**2. File sul server.** Il modo più semplice è il clone del repository (serve comunque per
costruire le immagini):

```bash
sudo git clone https://github.com/StatoCritico/AURA.git /opt/aura
```

Con le immagini del registro bastano `deploy/docker/` e `deploy/k8s/sql/` (lo schema del
database), nella stessa disposizione (`rsync -a deploy/docker deploy/k8s utente@server:/opt/aura/deploy/`).

**3. Configurazione.**

```bash
cd /opt/aura/deploy/docker
cp .env.example .env && chmod 600 .env
openssl rand -hex 32     # una volta per ogni password e chiave
```

Compilare `.env`: `AURA_VERSIONE` (vedi «Immagini»), `DOMINIO`, `ACME_EMAIL`, password e chiavi (solo lettere e cifre: finiscono
negli URL di connessione), `PASSWORD_INIZIALE`, `LLM_API_KEY` ed `EMBEDDING_API_KEY` (la chiave
di Google AI Studio, la stessa per entrambi). I PDF scansionati li legge l'OCR del RAG
dell'ente (collegamento in Amministrazione): senza RAG vengono rifiutati.

**4. Verifica della chiave Gemini** (prima di avviare):

```bash
source .env
curl -s "$EMBEDDING_BASE_URL/embeddings" -H "Authorization: Bearer $EMBEDDING_API_KEY" \
  -H 'Content-Type: application/json' -d "{\"model\":\"$EMBEDDING_MODEL\",\"input\":[\"prova\"]}" | head -c 200
```

Deve rispondere con `"data":[{"embedding":[...`.

**5. Cartelle dei file** (vedi «Cartelle dei file» più sotto): almeno la cartella CONTRATTI.

```bash
mkdir -p archivio/CONTRATTI && sudo chown -R 10001:10001 archivio
```

**6. Avvio.**

```bash
docker compose build     # solo con AURA_VERSIONE=locale; altrimenti: docker compose pull
docker compose up -d
docker compose ps        # tutti "healthy" o "Up" dopo un minuto
```

Al primo avvio MySQL crea lo schema da `deploy/k8s/sql`.

**7. Enti.** Per ciascuno, con il suo dominio:

```bash
docker compose exec api python enti.py crea ente "Nome dell'ente" ente.aura.esempio.it
docker compose exec api python enti.py elenco
```

Si accede su `https://ente.aura.esempio.it` come `admin` con la `PASSWORD_INIZIALE`,
da cambiare subito. La prima apertura impiega qualche secondo: Caddy ottiene il certificato.
Gli altri comandi di `enti.py` (domini, moduli, disattiva, reimposta) sono descritti in testa al
file `deploy/enti.py`.

**8. Backup.** Nel cron di root (`crontab -e`):

```
0 2 * * * /opt/aura/deploy/docker/backup.sh >> /var/log/atti-pa-backup.log 2>&1
```

Ogni notte salva il dump del database e l'archivio dei file in `/var/backups/atti-pa`, tenendo
14 giorni. Le copie vanno portate anche fuori dal server. Il ripristino è descritto in testa a
`backup.sh`. La cartella CONTRATTI non è nel backup: è una cartella dell'host (di solito una
condivisione di rete con il suo backup).

## Cartelle dei file

API e worker usano due cartelle, impostate nel `.env` (percorsi relativi a `deploy/docker`):

| Variabile | Predefinito | Dentro i contenitori | Contenuto |
|---|---|---|---|
| `AURA_CONTRATTI_HOST` | `./archivio/CONTRATTI` | `AURA_ARCHIVIO_CONTRATTI` (`/mnt/CONTRATTI`) | radice di Amministrazione → Percorsi: contratti (`AA\X\AAXNN_…`, AQ e GS nella radice) e le sottocartelle `CATASTO`, `ENERGIA`, `NORMATIVA`, `VISURE` (nomi cambiabili per ente in Percorsi) |
| `AURA_ARCHIVIO_APP` | volume Docker `archivio` | `/var/lib/atti-pa/archivio` (`ARCHIVIO_DIR`) | originali degli atti, file della trasparenza, versioni, contorni della mappa, codici ISTAT; anche nel converter (sola lettura) |

La cartella CONTRATTI di solito è una condivisione di rete (CIFS/SMB) montata sull'host, es. in
`/mnt/contratti` con `uid=10001,gid=10001` nelle opzioni di mount, e indicata con
`AURA_CONTRATTI_HOST=/mnt/contratti`. Una cartella locale va creata prima dell'avvio e data
all'utente 10001 (`sudo chown -R 10001:10001`): se Docker la crea da sé appartiene a root e AURA
non può scriverci (Amministrazione → Stato dei servizi lo segnala). Per mettere anche l'archivio
dell'app in una cartella dell'host: `AURA_ARCHIVIO_APP=./archivio/app` (stesso `chown`; il
contenuto del volume `archivio` va copiato a mano, es. con `docker compose cp`).

## Servizi facoltativi

**Visure catastali** (profilo `visure`, progettazione/aura_visure_sister.md). Nel `.env` una
chiave casuale `VISURA_API_KEY` (`openssl rand -hex 32`), poi

```bash
docker compose --profile visure up -d visure     # con AURA_VERSIONE=locale prima: --profile visure build visure
docker compose up -d api worker                  # rileggono VISURA_API_KEY
```

Il servizio deve poter uscire verso `*.agenziaentrate.gov.it` e i siti dei gestori SPID e della
CIE. Le visure scaricate finiscono nella sottocartella `VISURE` della cartella CONTRATTI.

**Modelli BIM** (profilo `bim`, progettazione/aura_bim.md). Nel `.env` `BIM_URL=http://bim:8080` e una chiave casuale in
`BIM_API_KEY` (`openssl rand -hex 32`), poi:

```bash
docker compose --profile bim up -d bim          # con AURA_VERSIONE=locale prima: --profile bim build bim
docker compose up -d api worker frontend        # leggono BIM_URL e la chiave
```

Una conversione usa molta memoria (limite predefinito del contenitore 4 GB): su un server piccolo conviene mettere il solo servizio
altrove, con `compose.bim.yml` (istruzioni in testa al file), la stessa chiave e `BIM_URL=http://NOME:8090`. La libreria si
aggiorna a mano con `bim/aggiorna.sh`.

**Server MCP** (profilo `mcp`): `docker compose --profile mcp up -d` avvia `mcp-specialistica`
(fonti ufficiali dell'assistente specialistico, dal database di AURA) e
`mcp-normattiva-adellorto`; si registrano in Archivi → Server MCP con gli indirizzi
`http://mcp-specialistica:8000/mcp` e `http://mcp-normattiva-adellorto:8000/mcp`. Avvia anche `mcp-rag`
(archivi del RAG, voce «RAG degli archivi», vedi sotto).

Con un profilo attivo sempre, conviene scriverlo nel `.env`: `COMPOSE_PROFILES=visure,mcp`.

## Collegamento al rag

Il rag dà all'assistente i documenti della conversazione: caricamento, domande con citazioni,
Riassumi, Confronta ed Estrai. È facoltativo: senza rag l'assistente offre solo la chat libera.

**Rag sullo stesso server.** Va installato con la sua installazione Docker (repository `rag`,
`deploy/docker/README.md`), che crea la rete Docker `rag`. Poi, in `/opt/aura/deploy/docker`:

1. nel `.env` togliere il commento a
   `COMPOSE_FILE=docker-compose.yml:docker-compose.rag.yml`;
2. `docker compose up -d`: API e worker entrano nella rete `rag`;
3. nel rag creare la chiave: `docker compose exec api python -m utils.manage_api_keys add aura`
   (nella cartella `deploy/docker` del rag);
4. in AURA, Amministrazione → *Collegamento al RAG*: indirizzo `http://rag-gateway:8080/api`
   e la chiave; "Prova" verifica il collegamento.

Con `COMPOSE_FILE` attivo il rag va avviato prima di AURA: senza la rete `rag` AURA non
parte. Per tornare senza rag basta rimettere il commento e rifare `docker compose up -d`.

**Rag su un altro server.** Non serve `COMPOSE_FILE`: in AURA si indica l'indirizzo del gateway
del rag, raggiungibile dal server di AURA (vedi la guida del rag, `RAG_INDIRIZZO`).

**Archivi del rag** (`progettazione/aura_rag_mcp.md`). Con «Integra con il RAG» l'assistente cerca anche
negli archivi permanenti del rag tramite il server MCP `mcp-rag` (profilo `mcp`), che usa lo stesso
Collegamento al RAG: `docker compose --profile mcp up -d mcp-rag`, poi Archivi → Server MCP → «RAG degli
archivi» → Prova e Attiva. Un altro RAG che espone lo stesso contratto MCP si aggiunge lì con il codice
`rag-<nome>`. La ricerca negli archivi richiede che il rag offra l'API di ricerca nei topic
(`progettazione/rag_proposta_api.md`).

## Logo dell'installazione

Al posto del martelletto si può mostrare un proprio logo: pagina di accesso, sfondo, icona
della scheda del browser e dell'app installata. Il logo caricato da un ente in Amministrazione
resta prioritario dopo l'accesso. In `/opt/aura/deploy/docker`:

1. mettere il logo in `marchio/logo.png` (quadrato o quasi, almeno 512×512 px, fondo
   trasparente); la cartella `marchio` è montata nel frontend da `docker-compose.yml`;
2. `docker compose restart frontend`.

Le icone si generano all'avvio del container: `docker compose logs frontend` mostra
`logo dell'installazione, icone generate`, oppure l'errore se il file non è leggibile (in quel
caso restano le icone predefinite). Per cambiare logo basta sostituire il file e riavviare;
per tornare al martelletto, togliere il file e riavviare.

## Rilascio di una nuova versione

Si crea il tag `v0.3.0` sul repository (`git tag v0.3.0 && git push origin v0.3.0`): il workflow
`.github/workflows/immagini.yml` costruisce e pubblica tutte le immagini su
`ghcr.io/statocritico/aura-*` con i tag `0.3.0`, `0.3` e `latest`. Al primo rilascio i pacchetti
nascono privati: renderli pubblici da GitHub (Packages → Package settings → Change visibility).

Sul server: `AURA_VERSIONE=0.3.0` nel `.env`, poi

```bash
docker compose pull && docker compose up -d
```

Con le immagini costruite dal clone: `git pull`, poi
`docker compose build && docker compose up -d` (con i profili attivi, aggiungere `--profile …`
al build).

**Modifiche al database.** Lo schema in `deploy/k8s/sql` vale solo alla prima installazione.
Le modifiche di una nuova versione (indicate nelle note di rilascio) si applicano a mano, prima
di avviare la nuova versione:

```bash
docker compose exec -T mysql sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" atti_pa' < modifica.sql
```

Le immagini pubblicate contengono il codice, ma nessuna password o chiave (stanno solo nel
`.env` del server).

**Installazioni con la versione precedente di questo compose** (immagini di atti-pa su Docker Hub,
progetto Docker `atti-pa`): per conservare database, archivio e certificati mettere
`COMPOSE_PROJECT_NAME=atti-pa` nel `.env` (i volumi si chiamano `atti-pa_mysql`, `atti-pa_archivio`…),
sostituire `VERSIONE` con `AURA_VERSIONE` e aggiungere la cartella CONTRATTI.

## Consultazione del database

phpMyAdmin non parte con gli altri servizi. Avviato, ascolta sulla porta 8081 del server,
indipendente da Caddy: è raggiungibile da internet in HTTP, quindi password in chiaro e
protetto solo dalle password di MySQL. Va fermato appena finito; se il firewall lo
permette, conviene aprire la 8081 solo al proprio indirizzo.

```bash
docker compose --profile strumenti up -d phpmyadmin   # poi http://server:8081, utente root
docker compose stop phpmyadmin                        # finito
```

## Controllo e problemi

```bash
docker compose ps
docker compose logs -f api            # o worker, caddy, normattiva-sync, visure...
docker compose logs caddy | grep -i error    # certificati
```

- **Il sito di un ente non apre (errore di certificato).** Il dominio è registrato?
  (`enti.py mostra CODICE`). Il DNS punta al server e la porta 80 è aperta? Nei log di Caddy
  c'è il motivo; nei log dell'API la richiesta a `/api/v1/tls/consenti` deve avere esito 200.
- **Un container è "unhealthy".** Docker non lo riavvia da solo: `docker compose restart NOME`
  e guardarne i log.
- **Gemini.** Con `LLM_PROVIDER=gemini` il testo degli atti (con gli eventuali dati personali)
  e, per la ricerca, i testi di processi,
  procedimenti e delle domande vengono inviati a Google: l'ente ne deve tenere conto nel registro dei trattamenti. Senza `EMBEDDING_*` la
  ricerca funziona solo per parole.
