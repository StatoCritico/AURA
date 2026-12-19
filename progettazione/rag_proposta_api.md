# Proposta di API per il RAG (github.com/francesco74/rag) – ricerca negli archivi per i sistemi esterni

Stato: **proposta** (19/12/2026), da portare al progetto RAG con un fork e una pull request. Riferimento: RAG v4.1
(f45340b, 14/12/2026). Lato AURA è già pronto l'adattatore (`common/rag_archivi/adattatori/francesco74.py`) che usa
queste rotte appena esistono; il contratto MCP è in `progettazione/aura_rag_mcp.md`.

## 1. Cosa manca oggi

Le API per i sistemi esterni (`/external/v1`, `api/src/external_routes.py`) danno l'elenco dei topic della chiave,
l'elenco e il testo dei documenti, la conversione e le **sessioni** di documenti temporanei con la ricerca dei
passaggi. **Negli archivi permanenti (i topic) la ricerca c'è solo dentro la chat del RAG**, che genera la risposta:
un sistema esterno che scrive le risposte con il proprio LLM (atti-pa, AURA) non può avere i passaggi.

Principio, come per le sessioni: **il RAG cerca, non genera**. La risposta la scrive il sistema esterno.

## 2. Priorità 1 – `POST /external/v1/topics/<topic>/search`

Passaggi pertinenti di un topic abilitato per la chiave.

Richiesta (JSON):

| Campo | Tipo | Note |
|---|---|---|
| `query` | stringa, obbligatoria | al più 2000 caratteri |
| `top_k` | intero 1-20 | predefinito 8; una voce per sezione (parent) |
| `sub_topic_ids` | lista di stringhe | facoltativa: solo queste sottocategorie (stesso filtro della chat) |
| `date_from`, `date_to` | `AAAA-MM-GG` | facoltative: filtro sulla data di catalogo (come la ricerca per data della v4.1) |
| `include_undated` | booleano | predefinito `true`, come la chat |

Risposta `200`:

```json
{
  "topic_id": "atti",
  "passages": [
    {
      "document_id": "<id come in /topics/<topic>/documents>",
      "sub_topic_id": "delibere",
      "file_name": "Delibera_45.pdf",
      "parent_index": 1,
      "content": "testo della sezione intera",
      "headings": {"Header 1": "…", "Header 2": "…"},
      "metadata": {"numero": "45", "data": "2025-03-01"},
      "score": 0.83
    }
  ],
  "reranker": "vllm | onnx | lexical"
}
```

Errori: `401` chiave, `403` topic non abilitato, `400` richiesta non valida, `503` indice o embedding non
disponibili. `document_id` deve essere lo stesso di `/topics/<topic>/documents/<id>` (così il chiamante rilegge il
documento intero) e i `metadata` filtrati come in `_useful_metadata`.

Realizzazione suggerita (nel RAG):
- nuova rotta in `external_routes.py` (stessa autenticazione e `_check_topic`), ricerca nell'API come
  `session_search.py` (che gira nell'API e non nel worker per non far aspettare);
- recupero sulla collection degli archivi (`document_chunks`) con il filtro su `topic_id` messo dal server, poi le
  sottocategorie e le date: si possono riusare i pezzi di `rag/retrieval.py` (ricerca vettoriale + parole chiave +
  riordino, selezione dei parent) **senza** riscrittura della domanda, generazione, grader e cache semantica;
- il riordino come per le sessioni (vLLM se configurato, altrimenti lessicale);
- log senza il testo della domanda (come le sessioni); limite di frequenza per chiave se serve.

## 3. Priorità 1 – `GET /external/v1/info`

Versione e capacità, per i client che si adattano:

```json
{"version": "4.2", "capabilities": {"topic_search": true, "sessions": true, "convert": true,
                                    "topic_upload": false, "user_filters": false}}
```

Senza questa rotta AURA scopre le capacità provando (`404` = non c'è).

## 4. Priorità 2 – caricamento e rimozione nei topic per API

Oggi i documenti entrano dalla cartella condivisa, dal caricamento della revisione o da Sicr@Web. Per tenere un
archivio allineato da un sistema esterno (per esempio la cartella NORMATIVA di AURA, con i testi vigenti e gli atti
abrogati) servirebbero, con una chiave abilitata alla **scrittura** sul topic:

| Rotta | Funzione |
|---|---|
| `POST /external/v1/topics/<topic>/documents` | multipart `file` + `metadata` (JSON: `source` stabile scelto dal chiamante, `sub_topic_id`, dati di catalogo come numero, data, URN, `vigente`) → `202` con `document_id` e stato |
| `GET /external/v1/topics/<topic>/documents/<id>/status` | `queued`, `converting`, `indexing`, `ready`, `failed` |
| `PUT /external/v1/topics/<topic>/documents/<id>` | sostituisce il file (nuova versione), stessa pipeline |
| `PATCH /external/v1/topics/<topic>/documents/<id>/metadata` | solo i dati di catalogo (es. `vigente: false`), senza rielaborare il testo |
| `DELETE /external/v1/topics/<topic>/documents/<id>` | rimozione completa: chunk, parent, cache semantica (è anche il «diritto all'oblio» del §9.5 del README-TECH) |

Permessi delle chiavi: lettura e scrittura separate per topic (`external_api_key_topics` con una colonna `scrittura`).

## 5. Priorità 2 – filtri per utente

La chiave apre i topic a tutto il sistema esterno; il RAG non sa chi è l'utente. Proposta minima: un campo
facoltativo `sub_topic_ids_allowed` (o `allowed_sources`) nella ricerca, che il chiamante calcola dai propri permessi
e il RAG applica come filtro obbligatorio lato server, oltre al filtro del topic. Più avanti: identità dell'utente
firmata dal sistema esterno e archivi riservati applicati anche alle risposte (§9.5 del README-TECH).

## 6. Facoltativo – server MCP nel RAG

Il RAG potrebbe esporre direttamente il contratto MCP di AURA (`descrivi`, `elenca_archivi`, `cerca_passaggi`,
`elenca_documenti`, `testo_documento`; `common/rag_archivi/contratto.py`) accanto alle API REST: allora il ponte
`mcp-rag` di AURA non servirebbe più e il RAG sarebbe usabile anche da altri client MCP (Claude Desktop degli uffici,
altri assistenti). Le API REST dei §2-§3 restano la base.

## 7. Prove che AURA farà

- `mcp-rag/tests/test_servizio.py` contiene già un RAG finto con le rotte dei §2-§3 (`RagFinto(proposte=True)`):
  la stessa batteria va ripetuta sul RAG vero (topic di prova con tre documenti, ricerca, filtri, `403` su un topic
  non abilitato, `401` con una chiave sbagliata, `document_id` riletto con `/documents/<id>`).
