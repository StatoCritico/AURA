# AURA – Stato dei servizi (funzione B5, 06/12/2026)

Funzione B5 della relazione «Funzioni di BetterCallClaude Italia utili ad AURA – rev. 2»: una scheda
**Amministrazione → Stato dei servizi** che, come il comando `/doctor` di BCC (`commands/doctor.md`),
verifica in un colpo solo i servizi da cui dipende AURA e spiega in linguaggio semplice com'è ciascuno,
che cosa non funziona se manca (impatto) e che cosa fare. Da BCC è ripresa l'idea (tabella servizio /
stato / impatto, controlli leggeri, guida per ogni problema), non il codice: nessuna voce nei Crediti.

## Cosa è fatto

- **API** `GET /api/v1/stato-servizi` (`api/src/routers/stato_servizi.py`, registrata in `main.py`):
  solo ADMIN o chi ha almeno «Mostra» sulla scheda (`richiede_voce("amministrazione.stato_servizi",
  "mostra")`, senza modulo). Risposta: `controllato_il`, `durata_ms`, `riepilogo` (conteggi per stato),
  `servizi` (`codice`, `nome`, `gruppo`, `stato` = ok | avviso | errore | non_configurato, `durata_ms`,
  `dettaglio`, `impatto`, `rimedio` – solo se non è «ok»), `dalla_cache`, `validita_secondi`.
- **Controlli** (in parallelo con `asyncio.gather`, ognuno con un tempo massimo – 8 s, 20 s per il
  modello linguistico – e mai bloccanti tra loro; un'eccezione o il tempo scaduto diventano «errore»):

  | Codice | Cosa fa | Non configurato quando |
  |---|---|---|
  | `database` | `SELECT 1` sul database di AURA | – |
  | `nocobase` | `SELECT 1` sul database NocoBase | `NOCOBASE_DATABASE_URL` vuota |
  | `coda` | connessione a RabbitMQ e messaggi in attesa nelle code principali (dichiarazione passiva); avviso oltre 50 | – |
  | `llm` | chiamata minima al gateway (`llm.scrivi`, «rispondi OK») | – |
  | `embedding` | un vettore di prova | `EMBEDDING_BASE_URL` vuota |
  | `llm_esterno` | solo configurato sì/no (`LLM_ESTERNO_*` dalle impostazioni o dall'ambiente; tollera che non esistano), **non chiamato** | nessuna `LLM_ESTERNO_PROVIDER/BASE_URL/MODEL` |
  | `converter` | `GET <DOCUMENTI_URL>/health` (errore se manca LibreOffice) | – |
  | `rag` | `RagClient.topics()` come la «Prova» di Amministrazione | l'ente non ha `rag_json` |
  | `normattiva_sync` | ultima riga di `normattiva_sync`: avviso se esito ≠ OK, mai eseguito o più vecchia di 3 giorni | – |
  | `normattiva_api` | `ricerca/semplice` con 1 risultato e un solo tentativo | – |
  | `mcp_<codice>` | `mcp_client.prova` con la chiave decifrata (`intestazioni_mcp` di Archivi), numero di strumenti | server disattivato o senza indirizzo |
  | `visure` | `ClientVisure.salute()`; avviso se non autenticato su SISTER | `VISURA_API_URL` vuota («non attivo») |
  | `wfs` | `GetCapabilities` (solo lo stato HTTP, senza leggere tutto) | `PATRIMONIO_CATASTO_WFS` impostata vuota («spento») |
  | `cartella_contratti` | radice di `common/percorsi.py` esistente e leggibile | cartella assente e `AURA_ARCHIVIO_CONTRATTI` non impostata |
  | `archivio` | spazio libero di `ARCHIVIO_DIR`: errore sotto 1 GB, avviso sotto 5 GB o il 10% | – |
  | `posta` | solo configurata sì/no (`posta.config_ente`), **nessuna email** | l'ente non ha `smtp_json` |

- **Cache**: risultato in memoria per ente per 30 secondi (per processo dell'API); `?forza=1` rifà subito.
- **Segreti**: delle chiavi non esce nulla; dagli indirizzi si mostrano solo schema, host e porta; i
  messaggi di errore passano da `pulisci()` (toglie `utente:password@` e parametri `key=`/`token=`…,
  accorcia a 300 caratteri). Le letture dal database (ente, server MCP, normattiva_sync) si fanno prima
  dei controlli paralleli, con la sessione della richiesta.
- **Voce del menu** `amministrazione.stato_servizi` («Stato dei servizi») in `VOCI_MENU` e `vociMenu`,
  dopo «Posta in uscita». Nessuna migrazione (la 0086 non è servita): le righe della matrice dei gruppi le
  crea `assicura_gruppi`, con il permesso iniziale (Admin «Usa», gli altri «Inattivo» come il resto di
  Amministrazione). Il test della migrazione 0080 ora esclude le schede aggiunte dopo
  (`SCHEDE_DOPO_0080` in `common/tests/test_gruppi_voci.py`).
- **Frontend** `frontend/src/lib/ui/admin/stato_servizi.dart` (`StatoServiziPage`), riga in
  `admin_page.dart`: riepilogo per stato, «Controlla di nuovo», ora dell'ultimo controllo, servizi
  raggruppati in sezioni (Servizi di base, Modelli linguistici, Documenti, Normativa, Patrimonio e
  archivi, Server MCP); ogni riga ha icona di stato, nome, impatto, «Cosa fare» e il dettaglio tecnico
  con la durata che si apre con un clic.
- **Test**: `api/tests/test_stato_servizi_api.py` (aggiunto alla CI) con servizi finti
  (`httpx.MockTransport`): successo (converter, RAG, MCP, WFS, cartella, LLM finto), errore (Normattiva
  500, RabbitMQ irraggiungibile), tempo scaduto (visure che non risponde), non configurato (NocoBase,
  embedding, modello esterno, posta, MCP disattivato), avvisi (normattiva-sync in errore, visure non
  autenticato), nessun segreto nella risposta, cache e `forza`, permessi (403 senza voce, 200 con
  «Mostra»). `frontend/src/test/stato_servizi_test.dart`. Il test del menu portatile
  (`home_shell_test.dart`) cerca la pagina del profilo invece del testo della scheda: con una scheda in
  più la barra di Amministrazione, nel test, passa alle sole icone.

## Avviso del modello fermo (22/12/2026)

Richiesta dell'utente dopo un guasto rimasto nascosto un giorno e mezzo: `worker/src/modello_ia.py` prova ogni 5 minuti il
solo modello interno configurato e manda un'e-mail agli amministratori dopo 60 minuti senza risposta
(`MODELLO_AVVISO_MINUTI`), poi ogni 24 ore, e al ritorno. Destinatari: tipo `modello_fermo`.

## Scelte

- Soglie (50 messaggi in coda, 3 giorni per normattiva-sync, 1 GB / 5 GB / 10% di spazio) sono di buon
  senso e stanno in costanti all'inizio del router: si cambiano lì.
- Modello linguistico: una vera chiamata minima (pochi token) invece di `/models`, perché prova anche
  il modello configurato; con la cache di 30 s il costo è trascurabile.
- Server MCP: si elencano tutti quelli registrati; quelli disattivati compaiono come «non configurato»
  senza chiamarli.
- Modello esterno configurato: stato «ok» con la dicitura «non viene chiamato da questo controllo».
- Il permesso «Mostra» basta anche per «Controlla di nuovo»: non modifica nulla.

## Da verificare a mano su datitec

- Che il conteggio dei messaggi di RabbitMQ funzioni con il broker vero (nei test RabbitMQ non c'è:
  provata solo la connessione fallita).
- Che la chiamata al gateway LiteLLM risponda entro 20 s con il modello configurato.
- Che `GetCapabilities` del WFS dell'Agenzia delle Entrate risponda dal server (proxy).
- Nomi delle variabili `LLM_ESTERNO_*` quando l'altro agente le avrà aggiunte (si riconoscono
  `provider`, `base_url`/`url`, `model`/`modello`; i nomi con key/chiave/token/password/secret non si mostrano mai).

## Cosa resta / domande aperte

- Con più processi gunicorn la cache è per processo (al massimo un controllo ogni 30 s per processo).
- Si potrebbe aggiungere un controllo del worker (file di heartbeat condiviso) e dello stato di Keycloak.

## Per il CHANGELOG

## 06/12/2026 – Amministrazione → Stato dei servizi

- **Stato dei servizi**: nuova scheda di Amministrazione, ispirata al `/doctor` di BetterCallClaude Italia, che
  verifica in un colpo solo database di AURA e di NocoBase, coda RabbitMQ (messaggi in attesa), modello
  linguistico, modello di embedding, modello esterno facoltativo (solo se è configurato, senza chiamarlo),
  converter, RAG dell'ente, Normattiva (ultimo aggiornamento notturno e API OpenData), server MCP (numero di
  strumenti), servizio visure, WFS del catasto, cartella CONTRATTI, spazio dell'archivio e posta in uscita
  (solo configurata, nessuna email). Per ciascuno: stato (funziona, da controllare, non funziona, non
  configurato), durata, impatto in una frase, cosa fare e dettaglio tecnico; pulsante «Controlla di nuovo».
- API `GET /api/v1/stato-servizi` (solo ADMIN o permesso sulla scheda; controlli in parallelo con tempo
  massimo, risultato riusato per 30 secondi, `?forza=1`), nessun segreto nella risposta. Nuova voce
  `amministrazione.stato_servizi` nella matrice dei Gruppi. Nessuna migrazione.

## Per il README

- Tabella delle schede di Amministrazione (se presente): aggiungere «Stato dei servizi – verifica dei servizi
  da cui dipende AURA, con impatto e rimedio (`GET /api/v1/stato-servizi`)».
