-- AURA - Assistente specialistico come server MCP (18/12/2026, progettazione/aura_specialistica.md,
-- sezione «Server MCP»): voce «Assistente specialistico» in Archivi → Server MCP per il servizio
-- mcp-specialistica (profilo mcp di Docker Compose), raggiunto sulla rete interna. Con il server attivo
-- l'assistente prende da lì le fonti ufficiali (strumenti cerca_fonti e bandi_aperti); disattivato o
-- non raggiungibile, usa il recupero interno con un avviso. I server MCP sono dell'installazione
-- (server_mcp non ha ente_id): l'ente servito lo sceglie il servizio (SPECIALISTICA_MCP_ENTE).
-- Interno (esterno = FALSE): la domanda non esce dall'ente. Intestazione Authorization per l'eventuale
-- chiave (SPECIALISTICA_MCP_CHIAVE del servizio, da incollare nella scheda).
-- Richiede 0066 e 0084. Solo INSERT IGNORE: si puo' rilanciare e non tocca una voce gia' configurata.
INSERT IGNORE INTO server_mcp (id, codice, nome, descrizione, url, url_alternativo, intestazione, attivo, predefinito,
                               esterno, sorgente, licenza, note) VALUES
(UUID(), 'specialistica', 'Assistente specialistico',
 'Fonti ufficiali dell''assistente specialistico per argomento (norme nazionali, UE e regionali vigenti, sentenze, pareri, regole tecniche) e bandi aperti: elenca_argomenti, elenca_regioni, cerca_fonti, fonti_argomento, testo_fonte, bandi_aperti.',
 'http://mcp-specialistica:8000/mcp', NULL, 'Authorization', TRUE, TRUE,
 FALSE, 'mcp-specialistica/ (AURA)', 'AGPL-3.0',
 'Contenitore aura-mcp-specialistica (docker compose --profile mcp up -d mcp-specialistica), nessuna porta sull''host. Disattivato o non raggiungibile: l''assistente usa il recupero interno e lo dice nella risposta. Chiave solo se nel servizio c''e'' SPECIALISTICA_MCP_CHIAVE.');
