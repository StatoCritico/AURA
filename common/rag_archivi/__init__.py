"""RAG degli archivi dell'ente come server MCP collegabile (19/12/2026, progettazione/aura_rag_mcp.md).

AURA non contiene un motore RAG: lo usa. Gli archivi documentali permanenti dell'ente (atti, contratti,
normativa, documentazione tecnica) stanno in un servizio RAG esterno, che li legge, li indicizza e ne
cerca i passaggi; la risposta la scrive sempre l'LLM di AURA, con le sue regole (riservatezza, etichette,
citazioni verificate, Registro IA).

Il collegamento passa da un **contratto** di strumenti MCP di sola lettura (`contratto.py`): qualunque
server MCP che lo rispetti si registra in Archivi → Server MCP con il codice `rag` (o `rag-<nome>` se
sono più di uno) e l'assistente lo usa quando si spunta «Integra con il RAG». Moduli:

- `contratto`: nomi, schemi e forma dei risultati degli strumenti (versione del contratto);
- `adattatori`: traduzione del contratto nelle API di un RAG preciso (`francesco74`: il RAG di
  github.com/francesco74/rag; `memoria`: archivio in memoria per prove e test);
- `strumenti`: gli strumenti del contratto eseguiti con un adattatore (li espone il servizio mcp-rag);
- `sorgente`: il lato di AURA, che chiama i server MCP del RAG configurati e normalizza i passaggi.

Il servizio `mcp-rag/` è il server MCP di riferimento: un «ponte» tra il contratto e un RAG che non
parla MCP. Un RAG di terze parti che espone già il contratto si collega direttamente, senza mcp-rag.
"""
