-- AURA - un solo server MCP Normattiva (decisione del 30/11/2026): resta normattiva-mcp
-- (adellorto, MIT); il server di AURA (mcp-normattiva/) e' tolto. URN e citazioni restano nella
-- libreria interna (common/normattiva). Si puo' rilanciare.
DELETE FROM server_mcp WHERE codice = 'normattiva-aura';
-- Licenza degli open data ANAC: CC BY-SA 4.0 (dichiarata dal portale), non CC BY 4.0.
UPDATE server_mcp SET descrizione = REPLACE(descrizione, 'open data CC-BY 4.0', 'open data CC BY-SA 4.0')
 WHERE codice = 'anac';
