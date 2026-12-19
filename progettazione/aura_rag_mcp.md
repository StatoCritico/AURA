# RAG degli archivi come server MCP collegabile (19/12/2026)

## 1. Perché

AURA non contiene un motore RAG e non deve contenerlo: un RAG serio (OCR, indice vettoriale, riordino, revisione dei
testi, modelli su GPU) è un prodotto a sé, con un ciclo di vita proprio, e ogni ente può averne uno diverso. Il RAG
di riferimento è quello di [francesco74/rag](https://github.com/francesco74/rag), collegato finora **solo per i
documenti della conversazione** (sessioni temporanee, `common/rag.py`, `progettazione/assistente_documenti.md`).

Mancava la cosa più utile: cercare negli **archivi permanenti** dell'ente (atti, contratti, normativa, documentazione
tecnica) quando si spunta «Integra con il RAG». Invece di legare AURA alle API di un solo RAG, il collegamento passa
da un **contratto di strumenti MCP**: qualunque server MCP che lo rispetti si registra in Archivi → Server MCP e
l'assistente lo usa. Per i RAG che non parlano MCP c'è un **ponte** (`mcp-rag`) con un adattatore per ciascuno.

## 2. Chi fa cosa

| Componente | Compito |
|---|---|
| **RAG** (esterno) | legge e indicizza i documenti (cartelle condivise, caricamenti, OCR), li tiene aggiornati, li fa correggere in revisione, **cerca i passaggi** pertinenti a una domanda. Non scrive le risposte di AURA. |
| **mcp-rag** (AURA, contenitore) | server MCP del contratto; traduce gli strumenti nelle API del RAG con un adattatore (`francesco74`, `memoria`); limita gli archivi consultabili; un ente per server. |
| **AURA** (api) | decide le fonti di ogni domanda, controlla le uscite (riservatezza), chiama `cerca_passaggi` dei server del RAG attivi, mette i passaggi nel prompt con le fonti ufficiali e il web, scrive la risposta con il proprio LLM, verifica citazioni ed etichette, registra (Registro IA). |
| **Indice delle fonti ufficiali** (AURA) | resta in AURA: elenchi, URN, vigenza, testi da Normattiva/EUR-Lex (`common/specialistica`). Il RAG da solo non sa se un atto è abrogato. |

```
            domanda + «Integra con il RAG»
                         │
                    ┌────▼─────┐   cerca_fonti        ┌──────────────────┐
                    │   AURA   │ ───────────────────► │ mcp-specialistica│  norme vigenti [N] [D]
                    │   (api)  │                      └──────────────────┘
                    │          │   cerca_passaggi     ┌─────────┐  API   ┌──────────────┐
                    │          │ ───────────────────► │ mcp-rag │ ─────► │ RAG dell'ente│  archivi [R]
                    │          │                      └─────────┘        └──────────────┘
                    │          │   cerca_passaggi     ┌──────────────────────────┐
                    │          │ ───────────────────► │ RAG di terze parti (MCP) │  archivi [R]
                    │          │                      └──────────────────────────┘
                    │          │   sessione           ┌──────────────┐
                    │          │ ───────────────────► │ RAG dell'ente│  documenti caricati [R]
                    └────┬─────┘   (common/rag.py)    └──────────────┘
                         ▼
             LLM di AURA → risposta con etichette e citazioni verificate
```

## 3. Il contratto (versione 1, `common/rag_archivi/contratto.py`)

Strumenti di sola lettura (`readOnlyHint`), ogni risultato con `ente`, `contratto` e `data_ora`:

| Strumento | Argomenti | Risultato |
|---|---|---|
| `descrivi` | – | `adattatore`, `capacita` {`ricerca_archivi`, `elenco_documenti`, `testo_documento`}, `strumenti` |
| `elenca_archivi` | – | `archivi`: [{`codice`, `descrizione`, `sottoarchivi`}] |
| `cerca_passaggi` | `domanda` (obbligatoria), `archivi`, `sottoarchivi`, `quanti` (≤ 20), `data_da`, `data_a` | `passaggi`: [{`archivio`, `sottoarchivio`, `documento_id`, `documento`, `sezione` (da 1), `titoli`, `testo`, `punteggio`, `metadati`, `url`}] |
| `elenca_documenti` | `archivio`, `sottoarchivio`, `pagina`, `per_pagina` | `totale`, `documenti`: [{`id`, `nome`, `sottoarchivio`, `metadati`}] |
| `testo_documento` | `archivio`, `documento_id`, `da`, `max_caratteri` | `testo` (a pezzi: `continua_da`), `metadati` |

Regole: **mai risposte generate** (i passaggi sono materiale, la risposta la scrive chi chiama); una capacità che
manca è un **errore dello strumento** (`isError`) che lo dice, mai un risultato vuoto inventato; `ente` dichiarato
se il server serve un ente (AURA scarta i passaggi di un altro ente). AURA tollera anche i nomi del RAG di francesco74
(`content`, `file_name`, `parent_index` da 0, `headings`, `score`): `normalizza_passaggio`.

## 4. In AURA

- **Archivi → Server MCP**: i server con codice **`rag`** (riga della migrazione **0105**, servizio mcp-rag, nasce
  disattivata) o **`rag-<nome>`** (aggiunti a mano, per esempio un secondo RAG o uno di terze parti). Attivi e con
  l'indirizzo: li usa l'assistente. «Esterno» se il RAG sta fuori dall'ente (la domanda passa dal controllo delle
  uscite e dal registro). Prova e strumenti (A5) come per gli altri server.
- **Assistente specialistico** (`common/specialistica/contesto.py`): con «Integra con il RAG», dopo i documenti della
  sessione e quelli dell'ente nella cartella NORMATIVA dell'argomento (`passaggi_archivio`), i passaggi degli
  archivi (`passaggi_rag_topic`), con l'etichetta **[R]** e l'intestazione «archivio «X»
  del RAG dell'ente», nella quota del RAG (`SPECIALISTICA_QUOTA_UFFICIALI`); `fonti_usate` con `tipo: rag` e
  `ambito` = archivio.
- **Assistente generale** (`api/src/routers/assistente.py`): con «Integra con il RAG» i passaggi degli archivi si
  aggiungono a quelli dei documenti selezionati (stesso prompt `assistente_documenti`); le fonti hanno `origine:
  "archivio"` e `archivio`; le citazioni si verificano sui passaggi ricevuti.
- **Informazioni** (`GET /api/v1/assistente`): `rag_archivi` = c'è un server del RAG attivo. L'app abilita «Integra
  con il RAG» anche senza documenti caricabili.
- **Avvisi**: un server spento non c'è; uno che non risponde, rifiuta o serve un altro ente dà un avviso sotto la
  risposta. Nessun ripiego interno: senza RAG non ci sono passaggi degli archivi.
- Impostazioni dell'API: `RAG_MCP_TIMEOUT` (20 s), `RAG_MCP_PASSAGGI` (8).

## 5. Il servizio mcp-rag

Contenitore `aura-mcp-rag` (profilo `mcp`, nessuna porta sull'host, `http://mcp-rag:8000/mcp`, `/healthz`, `/ready`
che elenca gli archivi). Configurazione:

| Variabile | Significato |
|---|---|
| `RAG_MCP_ADATTATORE` | `francesco74` (predefinito) o `memoria` (prova, con `RAG_MCP_FILE_MEMORIA`) |
| `RAG_MCP_URL`, `RAG_MCP_CHIAVE_RAG` | indirizzo e chiave del RAG; **vuoti = Amministrazione → Collegamento al RAG** dell'ente (chiave decifrata con `CHIAVE_CIFRATURA`, riletta ogni minuto): si configura una volta sola, nell'interfaccia |
| `RAG_MCP_ENTE` | ente servito (vuoto = `NOCOBASE_ENTE` o l'unico ente attivo) |
| `RAG_MCP_ARCHIVI` | archivi ammessi (vuoto = tutti quelli della chiave del RAG) |
| `RAG_MCP_CHIAVE`, `RAG_MCP_INTESTAZIONE` | chiave facoltativa d'accesso al server, da scrivere anche in Archivi → Server MCP |

Il registro dice strumento, esito e durata, mai argomenti né risultati. Trasporto e chiave da
`common/mcp_server/asgi.py` (come mcp-siseps).

**Adattatore `francesco74`** (`common/rag_archivi/adattatori/francesco74.py`): usa le rotte `/external/v1` del RAG
(topic, documenti, testo) e, per la ricerca, **`POST /external/v1/topics/<topic>/search`**, che il RAG oggi (v4.1)
**non ha**: è la prima delle API proposte in `progettazione/rag_proposta_api.md`. Finché manca, `cerca_passaggi`
risponde «non offre ancora la ricerca negli archivi» e l'assistente lo dice; elenco e testo dei documenti funzionano.

**Collegare un altro RAG**:
1. se parla già MCP con il contratto: Archivi → Server MCP → nuovo server con codice `rag-<nome>`, indirizzo, chiave,
   «esterno» se è fuori dall'ente; Prova; attivalo;
2. se ha un'API sua: un adattatore in `common/rag_archivi/adattatori/` (i cinque metodi di `Adattatore`), registrato
   in `crea`, e un mcp-rag con `RAG_MCP_ADATTATORE=<nome>` (un contenitore per RAG, ciascuno con il suo codice).

## 6. Sicurezza e riservatezza

- La domanda esce verso il server del RAG solo se il controllo delle uscite lo consente (`common/riservatezza`), con il
  contesto «assistente, RAG degli archivi» e l'utente; un server «esterno» segue le regole dei servizi esterni.
- Strumenti chiamati solo se attivi e classificati «lettura» quando l'elenco del server è stato letto (A5,
  `strumenti_mcp.verifica_lettura`).
- I passaggi passano dal rilevatore delle istruzioni ostili (A7) come quelli della sessione.
- **Permessi sul contenuto**: la chiave del RAG decide gli archivi consultabili per **tutti** gli utenti dell'ente
  (il RAG oggi non filtra per utente). Negli archivi del RAG collegati ad AURA vanno solo documenti che tutti gli
  utenti dell'assistente possono leggere; `RAG_MCP_ARCHIVI` restringe ancora. I filtri per utente sono tra le API
  proposte.

## 7. Limiti e prossimi passi

- Ricerca negli archivi: serve l'API del RAG (`rag_proposta_api.md`, da proporre con un fork o una pull request).
- Citazioni dei passaggi degli archivi: verificate sui passaggi ricevuti; il documento intero non si rilegge (si
  potrà con `testo_documento`).
- I documenti della conversazione restano sulle sessioni di `common/rag.py` (caricamento di file): non passano dal
  contratto MCP.
- La cartella NORMATIVA (archivio in file dell'assistente specialistico) può diventare un archivio del RAG: il RAG la
  legge come cartella condivisa; le fonti ufficiali dell'assistente restano nell'indice di AURA.
- Test: `mcp-rag/tests/test_servizio.py` (protocollo, adattatori, configurazione dal database, lato di AURA),
  `common/tests/test_rag_archivi.py` (contesto dello specialistico), `api/tests/test_rag_archivi_api.py`
  (assistente via HTTP), `frontend/src/test/assistente_test.dart` (casella senza documenti).
