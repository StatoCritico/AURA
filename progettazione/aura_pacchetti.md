> **30/11/2026:** il server MCP di AURA (`mcp-normattiva/`) è stato **tolto**: resta solo normattiva-mcp di adellorto (Archivi → Server MCP), più completo (atto intero, elenco degli articoli, ricerca con filtri, modifiche fino a 12 mesi). URN e citazioni restano nella libreria `common/normattiva`.

# AURA – pacchetti esterni e Archivi (agente "pacchetti", ramo `aura/pacchetti`)

Data: 29/11/2026. Confronto pa-common / Pseudomania in [aura_pa_common.md](aura_pa_common.md).

## Decisioni

| # | Decisione | Perché |
|---|---|---|
| 1 | **pa-common**: resta la dipendenza upstream già usata da atti-pa (tag `v0.1.1`), nessun fork | è migliore di Pseudomania su tutte le funzioni in comune; Pseudomania fa altro (pseudonimizzazione reversibile). Proposte di PR in aura_pa_common.md, da decidere con l'utente |
| 2 | **visura-api** copiata senza modifiche in `vendor/visura-api` (commit `945ef3a`, AGPL-3.0-only, LICENSE e NOTICE conservati) e costruita dal sorgente come servizio `visura` del compose (profilo `visure`) | il clone locale è *shallow*: `git subtree add` non era possibile; le istruzioni per aggiornare (anche con subtree da un clone completo) sono in `vendor/README.md` |
| 3 | Credenziali SISTER/SPID solo in `deploy/visura/visura.env` (escluso da git, modello `visura.env.example`); AURA conosce solo `VISURA_URL` e `VISURA_API_KEY` | le credenziali sono personali dell'intestatario della convenzione SISTER |
| 4 | **MCP Normattiva**: atti-pa non ne aveva (grep: nessun "mcp"). Scritto un piccolo server MCP di AURA (`mcp-normattiva/`) sul client già esistente `common/normattiva`, servizio facoltativo (profilo `mcp`) | stesso client, stesse API OpenData, stessi test della libreria normativa; on-premise, in Python come il resto. Il migliore tra quelli su GitHub è indicato sotto |
| 5 | "Aggiorna ora" = lavoro nella tabella `archivi_lavori` + coda RabbitMQ `archivi`; il worker esegue in un processo separato **lo stesso programma** del CronJob (`normattiva-sync`, copiato nell'immagine del worker in `/app/normattiva_sync`) | nessuna logica duplicata, stesso registro `normattiva_sync`; il messaggio si conferma subito e il lavoro prosegue in un task (il `consumer_timeout` di RabbitMQ è 30 minuti) |
| 6 | Fonti di aggiornamento comuni a tutta l'installazione (`fonti_aggiornamento`, senza `ente_id`), Normattiva predefinita e non eliminabile; si possono aggiungere fonti "promemoria" (tipo `ALTRO`) senza aggiornamento automatico | la libreria normativa è comune; altri gestori si aggiungono con un nuovo `tipo` nel worker |
| 7 | Censimento MEF: lettura ripresa da EuGEnio (nomi brevi delle colonne, formato dell'identificativo catastale) ma senza pandas, in `common/patrimonio/import_mef.py`; righe dell'ente in `mef_immobili` (tabella mia), poi "Confronta sedi" e "Confronta catasto" con le tabelle REALI di NocoBase (29/11/2026, progettazione/aura_dati_ente.md) | solo proposte con anteprima e conferma: sedi abbinate per particella o indirizzo (si completano i dati mancanti), unità catastali nuove delle sedi abbinate; il censimento non crea sedi (codice NXXX deciso dall'ufficio) |
| 8 | Predefiniti MEF: anno 2023, file `Imm_Enti_Locali_del_Servizio_Sanitario_Nazionale_2023.zip` (1,8 MB), codice fiscale **02483810392** (AZIENDA USL DELLA ROMAGNA) | verificato sul file reale il 28/11/2026: 898 righe dell'AUSL (398 fabbricati, 500 terreni) su 43.217, come in EuGEnio → 247 sedi, 919 unità catastali |
| 9 | Una sede = un **compendio** MEF (es. «Ospedale "Maurizio Bufalini" di Cesena», 86 compendi); i beni senza compendio (302) si raggruppano per comune+indirizzo+civico. Il punto della sede è la media dei punti affidabili (centroide AdE o messo dall'utente), mai quello da indirizzo | il compendio è il raggruppamento dichiarato dall'ente stesso |
| 10 | Scheda "Pacchetti" di Archivi = la stessa `PacchettiPage` di Amministrazione (riuso del widget, nessuna copia del codice) | una sola implementazione da mantenere |
| 11 | Permessi: `richiede_voce('archivi', 'usa'/'mostra')` importato in modo tollerante; finché `api/src/auth/gruppi.py` non c'è vale l'amministratore dell'ente | regola comune del coordinamento |

### Server MCP per Normattiva trovati su GitHub (ricerca del 28/11/2026)

| Progetto | Linguaggio, licenza | Accesso | Note |
|---|---|---|---|
| [adellorto/normattiva-mcp](https://github.com/adellorto/normattiva-mcp) | TypeScript/Node ≥ 20, MIT | **API OpenData ufficiali** | solo Normattiva: `search_acts`, `list_articles`, `read_article`, `read_act`, `recent_updates`; stdio (`npx normattiva-mcp`) e Streamable HTTP. **Il migliore tra gli esterni** per uno scopo solo-Normattiva |
| [capazme/mcp-legal-it](https://github.com/capazme/mcp-legal-it) | Python, Apache-2.0 | Normattiva, EUR-Lex, Brocardi | 200+ strumenti (anche calcoli legali), Docker, SSE; molto più ampio del necessario |
| [SimonBerg255/gov-it-legal-mcp](https://github.com/SimonBerg255/gov-it-legal-mcp) | Python, MIT | Akoma Ntoso | Normattiva + sentenze TAR/Consiglio di Stato |
| avvocati-e-mac/normattiva-mcp, Ansvar-Systems/italian-law-mcp, matematicsolutions/it-eli-mcp | vari | vari | più piccoli o con database precompilato |

Scelta: **server AURA** (`mcp-normattiva/`), perché riusa il client e le regole della libreria normativa (URN NIR,
vigenza alla data, testo principale e ripubblicazioni, abbreviazioni "d.lgs."/"dpr") già provate da atti-pa. Se si
preferisce un server esterno, adellorto/normattiva-mcp si aggiunge al compose con un'immagine Node (`npx
normattiva-mcp`), senza toccare il resto.

## Cosa è fatto

| Area | File |
|---|---|
| Confronto pa-common | `progettazione/aura_pa_common.md` |
| visura-api | `vendor/visura-api/` (copia upstream), `vendor/README.md`, servizio `visura` in `docker-compose.yml`, `deploy/visura/visura.env.example`, `.gitignore`, client `common/visure.py` (stato, immobili T/F, intestati, attesa, errori) con `common/tests/test_visure.py` |
| MCP Normattiva | `mcp-normattiva/` (Dockerfile, requirements con `mcp==2.3.0`, `src/strumenti.py`, `src/server.py`, test), servizio `mcp-normattiva` nel compose (porta solo su 127.0.0.1:8010) |
| Migrazioni | `deploy/k8s/sql/0040_archivi_aggiornamenti.sql` (fonti_aggiornamento con Normattiva, archivi_lavori), `0041_censimento_mef.sql` (mef_immobili); aggiunte a `kustomization.yaml` e al README delle migrazioni |
| Libreria | `common/archivi/` (modelli ORM separati da `common/models.py`, `mef.py`), `common/patrimonio/import_mef.py` (senza `__init__.py`: pacchetto implicito, nessun conflitto se l'agente patrimonio lo crea), coda `ARCHIVI` in `common/coda.py` |
| API | `api/src/routers/archivi.py` (registrato in `main.py`): `GET/POST /archivi/fonti`, `PATCH|PUT/DELETE /archivi/fonti/<id>`, `POST /archivi/fonti/<id>/aggiorna`, `GET /archivi/lavori[/<id>]`, `GET /archivi/mef`, `POST /archivi/mef/carica` (ZIP/CSV), `POST /archivi/mef/scarica`, `POST /archivi/mef/sedi`, `POST /archivi/mef/catasto` |
| Worker | `worker/src/archivi.py` (consumatore della coda `archivi`), 4 righe in `worker/src/worker.py`, `worker/Dockerfile` copia `normattiva-sync/src` |
| Frontend | `frontend/src/lib/ui/archivi/archivi_page.dart`: `ArchiviPage` con le schede Pacchetti, Censimento MEF, Aggiornamenti, Percorsi (segnaposto con TODO per `PercorsiPanel`) |
| Test | `api/tests/test_archivi_api.py`, `worker/tests/test_archivi_worker.py`, `common/tests/test_import_mef.py`, `common/tests/test_visure.py`, `mcp-normattiva/tests/test_mcp_normattiva.py`; aggiunti in `.github/workflows/ci.yml` |

Esiti nel container: tutti i test nuovi passano; ripassati senza regressioni i test della libreria comune (117+),
del worker (tutti) e dell'API toccata (strumenti, multi-ente, caricamento atti).

### Colonne attese nelle tabelle del patrimonio (per l'agente patrimonio)

La scrittura usa il primo sinonimo presente (senza distinzione di maiuscole); le colonne non presenti si saltano
e la pagina le elenca. Se esistono, `id` testuale riceve un UUID ed `ente_id` l'ente.

- **`sedi`**: `codice_mef` (o `codice`; chiave contro i doppioni: `C<ID compendio>` o `A<impronta>`), `nome`
  (o `denominazione`/`descrizione`), `comune`, `comune_catastale` (o `codice_comune`/`belfiore`), `provincia`,
  `indirizzo`, `civico`, `lat`/`latitudine`, `lon`/`longitudine`, `tipologia`, `superficie_mq`, `cubatura_mc`,
  `n_beni`, `fonte`.
- **`catasto_unita`**: `codice_mef` (o `codice`; `<ID bene>-<n>`), `sede_id` (collegata alla sede con lo stesso
  codice), `id_bene_mef`, `catasto` (T/F), `natura`, `comune_catastale`, `comune`, `sezione`, `sezione_urbana`,
  `foglio`, `particella` (o `mappale`), `subalterno` (o `sub`), `identificativo`, `tipologia`, `superficie_mq`,
  `titolo`, `quota`, `indirizzo`, `lat`, `lon`, `fonte`.

Superato (29/11/2026): sedi e catasto sono le tabelle di NocoBase, che AURA non altera (niente `codice_mef`);
il confronto (`common/archivi/mef.py`) abbina per particella catastale o indirizzo e propone i soli dati mancanti
(`latitudine`, `longitudine`, `superficie_interna_mq`, `comune_id`) e le unità nuove (`catasto`: sede, comune
catastale, foglio, particella, subalterno), con anteprima e conferma.

## Cosa resta / non verificato

- **Dart non compilato** (Flutter assente nel container): `archivi_page.dart` è scritto sullo stile di
  `admin_page.dart`/`pacchetti.dart` (Dart 3.10, `BarraSchede`, `Sezione`, `Caricamento`) ma va passato a `flutter analyze`.
- **SQL non eseguito su MySQL** (nessun MySQL nel container; i test usano SQLite): la CI lo prova su MySQL 8.
- **Immagini Docker non costruite** (nessun demone Docker): `visura`, `mcp-normattiva`, worker con `normattiva_sync`.
- visura-api non provato contro SISTER (servono credenziali reali e convenzione); non ha endpoint per visure
  **storiche** né per soggetto: il client non li espone. Manca ancora un uso in AURA (es. pulsante "Visura" nella
  scheda di un'unità catastale, archivio dei PDF in Percorsi → catasto): da fare con l'agente patrimonio.
- Kubernetes: nessun manifest per `visura` e `mcp-normattiva` (solo compose); il worker in k8s non richiede nulla di
  nuovo oltre all'immagine ricostruita.
- Collegamento nel menu (`home_shell.dart`, agente generale/coordinatore): voce `archivi` → `ArchiviPage`. La scheda
  "Aggiornamenti Normattiva" di Amministrazione può essere tolta quando Archivi è nel menu.
- Concorrenza: "Aggiorna ora" mentre gira il CronJob notturno esegue due sincronizzazioni insieme (innocuo: salvano
  una versione solo se il testo cambia), da evitare eventualmente con un lock su `normattiva_sync`.

Domande aperte: [DOMANDE_pacchetti.md](../DOMANDE_pacchetti.md).

## Popola da banche dati (30/11/2026)

Scheda di Archivi con sottoschede Comuni, Sedi, Catasto, Contratti, Operatori
(`frontend/src/lib/ui/archivi/popola_banche_dati.dart`, `common/archivi/popola.py`, `istat.py`, `anac.py`,
`zornade.py`, router `/api/v1/archivi/popola...`, lavoro `POPOLA_SCARICA` del worker, tabella di appoggio
`popola_dati` con la migrazione `0067_popola_banche_dati.sql`). Schema del censimento MEF: il worker scarica,
l'API confronta con NocoBase per chiave naturale normalizzata (codice ISTAT; comune|foglio|particella|subalterno;
CIG; codice fiscale/partita IVA, righe chiuse comprese) e mostra nuovi / già presenti uguali / già presenti ma
diversi; «Importa» scrive solo i nuovi spuntati e aggiorna solo i diversi spuntati (origine `aura`, nessuna
cancellazione).

- **Comuni**: elenco ISTAT (xlsx del collegamento permanente, `POPOLA_URL_ISTAT`), doppio elenco regioni/province
  con frecce; l'ambito dei comuni nuovi (obbligatorio in NocoBase) si propone per provincia e si può cambiare.
- **Sedi**: è il censimento MEF esistente (stesso pannello).
- **Posizioni (ANNCSU)** (01/12/2026, decisione dell'utente: il MEF aggiorna l'ELENCO delle sedi, l'ANNCSU le
  POSIZIONI): `common/archivi/anncsu.py`. L'API prepara le sedi valide non dismesse con indirizzo e comune (province
  scelte, predefinite RA/FC/RN) e le passa al worker nella richiesta (il worker non legge NocoBase); il worker scarica
  l'indirizzario della regione (`getds.php?INDIR_EMIL`, ZIP ~29 MB, CSV `;` con `COORD_X_COMUNE`/`COORD_Y_COMUNE` in
  gradi ETRF2000 = WGS84 entro 1 m; `POPOLA_URL_ANNCSU` con `{regione}`, `POPOLA_ANNCSU_REGIONE`, file temporanei in
  `ARCHIVI_TMP`), tiene i civici dei soli comuni delle sedi e salva una riga per sede in `popola_dati` (tipologia
  `POSIZIONI`, chiave = id della sede). Abbinamento: via per chiave normalizzata (DUG per esteso, accenti, apostrofi,
  numeri romani), poi per parole compatibili (iniziali, «Asili Baldini» = «ASILI ALESSANDRO BALDINI», una sola via
  possibile), poi «simile» (altra DUG o errore di battitura, con avviso); civico esatto (numero ed esponente) →
  civico più vicino (con la differenza, a pari distanza lo stesso lato) → solo via (centro dei civici) → non trovata.
  Avviso se il punto è lontano dagli altri civici del comune (oltre il doppio del raggio del 95% dei civici, almeno
  3 km) o se l'indirizzo della sede è cambiato dopo lo scaricamento. Anteprima con le coordinate attuali e la
  distanza; spuntate all'inizio solo le sedi senza posizione con civico esatto (via esatta o per parole, senza
  avvisi); le sedi con posizione solo con «Proponi anche…». «Importa» scrive solo `latitudine`/`longitudine`
  (`scrittura.aggiorna_campi`, `modificato_da`), mai cancellazioni; la diagnosi della mappa le conta subito.
- **Catasto**: Zornade (`zornade_parcel_search` via MCP, chiave in Archivi → Server MCP): particelle per comune e
  fogli; le nuove si aggiungono alla sede scelta, delle presenti si propone solo la superficie se manca. Le visure
  SISTER (`vendor/visura-api`) restano lo strumento per subalterni, categorie e intestatari (dati personali).
- **Contratti / Operatori**: BDNCP di ANAC (CIG mensili dell'anno filtrati per `cf_amministrazione_appaltante`,
  aggiudicatari completi + aggiornamenti mensili): un solo scaricamento per le due schede. Contratti nuovi con
  categoria da `oggetto_principale_contratto` (L/F/S), sigla operatore `XX`, importo del lotto, codice dal trigger;
  dei presenti si completano solo importo e operatore mancanti.

Da fare: verificare dal server datitec che il portale ANAC risponda al client del worker (dal contenitore di sviluppo
il WAF ha respinto `curl`); valutare una cache dell'archivio aggiudicatari (circa 760 MB a ogni scaricamento).
