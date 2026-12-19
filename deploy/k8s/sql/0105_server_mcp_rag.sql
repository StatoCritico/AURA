-- AURA - RAG degli archivi come server MCP (19/12/2026, progettazione/aura_rag_mcp.md): voce «RAG degli
-- archivi» in Archivi → Server MCP per il servizio mcp-rag (profilo mcp di Docker Compose), raggiunto sulla
-- rete interna. Con il server attivo e «Integra con il RAG» spuntato, l'assistente aggiunge alla risposta i
-- passaggi degli archivi dell'ente (strumento cerca_passaggi); spento o non raggiungibile, la risposta si
-- scrive senza, con un avviso. Nasce DISATTIVATA: si attiva quando il RAG è collegato (Amministrazione →
-- Collegamento al RAG, o RAG_MCP_URL nel servizio) e la prova del server riesce.
-- Interno (esterno = FALSE): il servizio sta nella rete dell'ente; se il RAG collegato è un servizio di terze
-- parti fuori dall'ente va segnato «esterno» nella scheda (la domanda passa dal controllo delle uscite).
-- Altri RAG che espongono lo stesso contratto si aggiungono a mano con il codice «rag-<nome>».
-- Richiede 0066 e 0084. Solo INSERT IGNORE: si puo' rilanciare e non tocca una voce gia' configurata.
-- Numero 0105 (libero): non dipende dalle migrazioni dopo la 0084.
INSERT IGNORE INTO server_mcp (id, codice, nome, descrizione, url, url_alternativo, intestazione, attivo, predefinito,
                               esterno, sorgente, licenza, note) VALUES
(UUID(), 'rag', 'RAG degli archivi',
 'Archivi documentali dell''ente nel RAG (atti, contratti, normativa, documentazione tecnica): descrivi, elenca_archivi, cerca_passaggi, elenca_documenti, testo_documento. Restituisce passaggi, non risposte.',
 'http://mcp-rag:8000/mcp', NULL, 'Authorization', FALSE, TRUE,
 FALSE, 'mcp-rag/ (AURA)', 'AGPL-3.0',
 'Contenitore aura-mcp-rag (docker compose --profile mcp up -d mcp-rag), nessuna porta sull''host. Usa il Collegamento al RAG dell''ente (o RAG_MCP_URL e RAG_MCP_CHIAVE_RAG). Chiave solo se nel servizio c''e'' RAG_MCP_CHIAVE.');
