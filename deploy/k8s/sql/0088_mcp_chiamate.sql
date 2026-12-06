-- AURA - server MCP (06/12/2026, progettazione/aura_mcp.md): registro delle chiamate agli strumenti
-- (utente, chiave, strumento, esito, durata in millisecondi; NIENTE argomenti ne' risultati, che
-- possono contenere dati personali). Serve anche al limite di chiamate per chiave
-- (MCP_LIMITE_CHIAMATE ogni MCP_FINESTRA_MINUTI). Esiti: OK, ERRORE, NEGATO, NON_RAGGIUNTA, LIMITE.
-- Con INSERT IGNORE il server MCP di AURA stesso compare in Archivi -> Server MCP (spento: per
-- provarlo si incolla nella voce una chiave personale creata nel menu utente). Si puo' rilanciare.
CREATE TABLE IF NOT EXISTS mcp_chiamate (
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id     CHAR(36),
    user_id     CHAR(36),
    chiave_id   CHAR(36),
    strumento   VARCHAR(60) NOT NULL,
    esito       VARCHAR(20) NOT NULL,
    durata_ms   INT NOT NULL DEFAULT 0,
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_mcp_chiamate_chiave (chiave_id, created_at),
    KEY ix_mcp_chiamate_ente (ente_id, created_at)
) ENGINE=InnoDB;

INSERT IGNORE INTO server_mcp (id, codice, nome, descrizione, url, url_alternativo, intestazione, predefinito,
                               sorgente, licenza, note) VALUES
(UUID(), 'aura', 'AURA (questo server)',
 'Strumenti di sola lettura di AURA: articoli vigenti e verifica dei riferimenti normativi, sedi, contratti e atti, calcoli (termini, revisione prezzi, fasce ARERA, gas), EUR-Lex e sentenze OpenGA.',
 'http://api:8000/api/v1/mcp', NULL, 'Authorization', TRUE,
 'progettazione/aura_mcp.md', 'AGPL-3.0',
 'Indirizzo interno di Docker Compose. Dall''esterno: https://<dominio di AURA>/api/v1/mcp. Serve una chiave personale (menu utente o Amministrazione -> Utenti): gli strumenti sono quelli permessi all''utente della chiave.');
