"""AURA come server MCP (Model Context Protocol, trasporto Streamable HTTP): progettazione/aura_mcp.md.

- [modelli]: chiavi personali per gli strumenti MCP (impronta SHA-256, revoca, ultimo uso) e registro
  delle chiamate (utente, strumento, esito, durata; niente contenuto);
- [chiavi]: creazione e riconoscimento delle chiavi;
- [protocollo]: JSON-RPC 2.0 senza SDK (initialize, notifications/initialized, ping, tools/list,
  tools/call) con un elenco di [protocollo.Strumento]; gli strumenti veri e i permessi stanno
  nell'API (api/src/strumenti_mcp.py, api/src/routers/mcp.py).
"""
