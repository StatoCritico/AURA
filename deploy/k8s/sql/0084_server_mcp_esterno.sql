-- AURA - Riservatezza (06/12/2026): ogni server MCP e' interno (nella rete dell'ente, es. il
-- contenitore normattiva-mcp) o esterno (i dati inviati escono dall'ente e passano dal controllo
-- delle uscite, common/riservatezza). Predefinito: esterno, anche per i server nuovi. Interno solo
-- normattiva-mcp quando punta al suo contenitore nella rete Docker (0066, 0079). Si puo' rilanciare.
SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'server_mcp' AND COLUMN_NAME = 'esterno');
SET @sql := IF(@manca, 'ALTER TABLE server_mcp ADD COLUMN esterno BOOLEAN NOT NULL DEFAULT TRUE AFTER predefinito',
               'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

UPDATE server_mcp SET esterno = FALSE
 WHERE codice = 'normattiva' AND url LIKE 'http://mcp-normattiva-adellorto:%';
