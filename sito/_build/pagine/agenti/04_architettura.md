## Architettura e servizi

AURA è un insieme di contenitori Docker (Docker Compose; manifest per Kubernetes in `deploy/k8s/`)
installati sui server dell'ente. Immagini `ghcr.io/statocritico/aura-<componente>` (pubblicate a ogni release, tag `v*`), oppure costruite dal clone
con `docker compose build` (`AURA_VERSIONE=locale`). Gli utenti usano solo il browser: sui PC non si installa niente.
Un'installazione può servire più enti, ciascuno sul proprio sottodominio. Dettagli: @/installazione.html#architettura

| Servizio | A cosa serve | Profilo |
|---|---|---|
| `caddy` | unico servizio esposto (porte 80 e 443): HTTPS con certificati Let's Encrypt, `/api` all'API, il resto all'app | – |
| `frontend` | app web (Flutter, servita da nginx) | – |
| `api` | API di tutte le funzioni, pagine pubbliche, AURA come server MCP (`/api/v1/mcp`) | – |
| `worker` | lavori in coda e notturni: verifiche degli atti, trasparenza, assistente specialistico, monitor, indicizzazione dei documenti | – |
| `converter`, `converter-consumatore` | conversione dei documenti con LibreOffice (PDF, PDF/A, DOCX, testo) | – |
| `mysql`, `rabbitmq` | database e code dei lavori, solo nella rete interna | – |
| `normattiva-sync` | aggiornamento dei testi delle norme da Normattiva ogni notte alle 03:30 | – (profilo `job` solo nella prova su un PC) |
| `visure` | visure catastali da SISTER o Consultazione personale con SPID/CIE dell'utente | `visure` |
| `mcp-normattiva-adellorto` | server MCP di Normattiva | `mcp` |
| `mcp-istat` | server MCP dell'ISTAT di onData (MIT): indice FOI dei canoni di locazione | `mcp` |
| `mcp-specialistica` | server MCP dell'assistente specialistico (fonti per argomento) | `mcp` |
| `phpmyadmin` | consultazione del database, solo su richiesta | `strumenti` |

Servizi **esterni** che l'ente collega se vuole: un **modello linguistico** interno (Ollama, vLLM,
llama.cpp, gateway compatibile OpenAI) o esterno (OpenAI, Google Gemini, Anthropic), un modello di
**embedding** per la ricerca per significato, un **RAG** (archivio documentale con OCR, progetto separato
collegato via API), **Active Directory** (LDAPS) o **Keycloak** (OIDC) per l'accesso, un server di **posta**
(SMTP), la cartella condivisa **CONTRATTI** montata sul server.

Verifica di funzionamento: `GET /api/v1/health`, `GET /api/v1/ready` e, nell'app, Amministrazione → Stato
dei servizi (@/guida/amministrazione.html#stato-servizi), che controlla database, coda, modelli, RAG, server
MCP, visure, catasto, cartella dei contratti, spazio e posta, con impatto e rimedio.

Rete, porte e domini in uscita da consentire: @/installazione.html#rete e @/per/servizi-it.html#rete-server-sito
