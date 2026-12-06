-- AURA - server MCP (06/12/2026, progettazione/aura_mcp.md): chiavi personali con cui un client MCP
-- esterno (LibreChat, Claude...) usa gli strumenti di AURA con i permessi del suo utente
-- (POST /api/v1/mcp, intestazione Authorization: Bearer <chiave>). La chiave si mostra una volta
-- sola: qui restano l'impronta SHA-256 e i primi caratteri (prefisso) per riconoscerla. Revocata =
-- revocata_il valorizzato (la riga resta per il registro). Tabella nuova: si puo' rilanciare.
CREATE TABLE IF NOT EXISTS mcp_chiavi (
    id            CHAR(36) PRIMARY KEY,
    ente_id       CHAR(36) NOT NULL,
    user_id       CHAR(36) NOT NULL,
    nome          VARCHAR(100) NOT NULL,
    prefisso      VARCHAR(20) NOT NULL,
    impronta      CHAR(64) NOT NULL,
    creata_da     CHAR(36),
    ultimo_uso    DATETIME NULL,
    revocata_il   DATETIME NULL,
    revocata_da   CHAR(36),
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_mcp_chiavi_impronta (impronta),
    KEY ix_mcp_chiavi_utente (user_id, revocata_il),
    CONSTRAINT fk_mcp_chiavi_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE,
    CONSTRAINT fk_mcp_chiavi_utente FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB;
