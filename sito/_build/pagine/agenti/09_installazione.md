## Installazione in breve

Procedura completa con i comandi: @/installazione.html · Percorso breve dai requisiti al primo atto:
@/avvio-rapido.html · Punti per i sistemisti: @/per/servizi-it.html

1. **Requisiti** (@/installazione.html#requisiti): server Linux a 64 bit con Docker Engine e Docker Compose
   v2, `git`, `openssl`; indicativamente 4-8 vCPU, 16 GB di RAM (minimo 8), 100 GB SSD più lo spazio dei
   file; un nome DNS. Per l'IA interna un server a parte con GPU (24-48 GB di memoria video per un modello di
   medie dimensioni). Browser recenti; sui PC non si installa niente.
2. **Scaricare**: `git clone {{REPO}}.git /opt/aura`, ramo `v1`.
3. **Provare su un PC** (@/installazione.html#prova-locale): `cp .env.example .env`, `docker compose up
   --build`; app su `http://localhost:8080`, API su `http://localhost:8000/api/v1/health`; il modello
   linguistico non è incluso (es. Ollama sul PC).
4. **Produzione** (@/installazione.html#docker-compose): il file di Compose pronto di `deploy/docker/` (progetto
   Docker `aura`), Caddy davanti a tutto (porte 80 e 443), `.env` con `chmod 600` e una chiave casuale per ogni
   segreto (`openssl rand -hex 32`). **Immagini** (@/installazione.html#immagini): `ghcr.io/statocritico/aura-*`
   con `AURA_REGISTRY` e `AURA_VERSIONE`; pubblicate a ogni tag `v*` (`docker compose pull`); finché non c'è una
   release si costruiscono dal clone con `AURA_VERSIONE=locale` e `docker compose build`. **Cartelle**
   (@/installazione.html#env-cartelle): CONTRATTI in `AURA_CONTRATTI_HOST` (predefinita `./archivio/CONTRATTI`,
   scrivibile da uid/gid 10001, montata in api e worker), archivio dell'app nel volume `archivio` o in
   `AURA_ARCHIVIO_APP`. Poi `docker compose up -d`; al primo avvio MySQL crea lo schema. Non serve più un
   `docker-compose.override.yml` scritto a mano.
5. **Ente**: `docker compose exec api python enti.py crea CODICE "Nome" dominio`; ogni ente ha il suo
   sottodominio.
6. **Primo accesso** (@/installazione.html#primo-accesso): utente `admin` con `PASSWORD_INIZIALE`, cambio
   password (almeno 16 caratteri), attivazione del secondo fattore; poi **Profilo dell'ente → Territorio**
   (@/guida/amministrazione.html#profilo-territorio: codice fiscale dell'ente proposto negli import MEF e ANAC, nome
   breve del territorio = etichetta del pulsante della mappa, vista d'apertura della mappa Sud/Ovest/Nord/Est; vuoti:
   «Territorio» e l'Italia intera); poi in Amministrazione: Profilo dell'ente (logo, caratteristiche, assistenza),
   Accesso (Active Directory e/o Keycloak), Posta in uscita, Percorsi, Collegamento al RAG, Strutture, Gruppi
   e Utenti; in Archivi: Server MCP, Argomenti (regione dell'ente), Ricerca web.
7. **Profili facoltativi** (@/installazione.html#profili), già nel file di Compose, senza porte pubblicate: `visure`
   (visure-sister, chiave `VISURA_API_KEY`), `mcp` (mcp-specialistica, mcp-normattiva-adellorto, da registrare in
   Archivi → Server MCP), `ricerca` (motore di ricerca SearXNG per le ricerche su internet dell'assistente,
   gratuito: chiave casuale `SEARXNG_SECRET`, configurazione `deploy/searxng/settings.yml`, poi Archivi → Ricerca
   web → SearXNG con l'indirizzo `http://searxng:8080`), `bim` (conversione degli IFC e visualizzatore: `BIM_URL` e
   `BIM_API_KEY`; può stare su un altro server con `deploy/docker/compose.bim.yml`, porta 8090; la libreria si aggiorna a mano con
   `bim/aggiorna.sh`; @/installazione.html#bim), `strumenti` (phpMyAdmin sulla porta 8081, solo quando
   serve); sempre attivi con `COMPOSE_PROFILES=visure,mcp,ricerca`.
8. **Verifica**: `/api/v1/ready` e Amministrazione → Configurazione → Stato dei servizi. **Copie di sicurezza**: lo script di
   backup nel cron ogni notte (@/installazione.html#copie-di-sicurezza). **Aggiornamenti**: nuova versione
   delle immagini e migrazioni SQL numerate, sempre con una copia prima (@/installazione.html#aggiornamenti).

Variabili del `.env` per tema (installazione e rete, database, cartelle dei file, accesso e sicurezza, IA,
riservatezza, servizi, dati dell'ente): @/installazione.html#configurazione. Valori propri dell'ente, tutti facoltativi
(@/installazione.html#env-ente): `PATRIMONIO_CF_ENTE` (codici fiscali dell'ente, separati da virgole: intestazione
delle unità catastali e codice proposto negli import se il profilo non ne ha), `PATRIMONIO_NOME_GESTIONALE` (casella
«Censito in <nome>» della sede; vuota: «Censito nel gestionale tecnico»), `OPENGA_SEDI_PREDEFINITE` (sedi della
giustizia amministrativa senza sede indicata; vuota: Consiglio di Stato), `POPOLA_ANNCSU_REGIONE` e
`POPOLA_ANNCSU_PROVINCE` (proposte in Archivi → Popola → Posizioni), `CONTRATTI_CATEGORIE_ETICHETTE` (es.
`A=Sisma 2016`; predefinita A = «Emergenze e calamità»). Vocabolari dei contratti (@/installazione.html#env-contratti):
`CPV_AGGIORNA_GIORNI` (30; 0 = mai), `CPV_REPOSITORY_URL` (vuota = repository pubblico di AURA su
raw.githubusercontent.com), `CCNL_AGGIORNA_GIORNI` (7; 0 = mai);
`AURA_MODELLI_DICHIARAZIONI` (modelli ODT delle dichiarazioni di conflitto di interessi). Il worker esce verso
`raw.githubusercontent.com` e `www.cnel.it`. Migrazioni dei Nuovi affidamenti: 0120, 0121, 0122, 0125, 0130. Rete in uscita: AURA oggi **non supporta un proxy HTTP in
uscita** (la protezione contro gli indirizzi interni rifiuterebbe le richieste): le uscite si consentono dal
firewall. @/installazione.html#rete-uscita

**BIM, tavole, controlli automatici e rilievi**: migrazioni 0214-0219 e 0222 prima delle versioni nuove; `api`, `worker`, `frontend` e `bim` si aggiornano insieme;
il worker va ricostruito (`numpy`, `lazrs`, `pye57`); nessuna variabile nuova. @/installazione.html#bim-aggiornamento

**ACDat esterni** (facoltativi): nessun servizio in più, migrazione `0213`, serve `CHIAVE_CIFRATURA`; `ACDAT_CA_FILE` per una CA interna,
`mcp-acdat` nel profilo `mcp`. @/installazione.html#acdat
