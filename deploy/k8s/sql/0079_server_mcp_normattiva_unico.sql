-- AURA - un solo server MCP Normattiva (decisione del 30/11/2026): resta normattiva-mcp
-- (adellorto, MIT); il server di AURA (mcp-normattiva/) e' tolto. URN e citazioni restano nella
-- libreria interna (common/normattiva). Si puo' rilanciare.
DELETE FROM server_mcp WHERE codice = 'normattiva-aura';
