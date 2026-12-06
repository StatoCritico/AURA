"""Fonti esterne interrogate dagli strumenti MCP di AURA (funzione A3 della relazione rev. 2,
progettazione/aura_mcp.md): EUR-Lex (endpoint SPARQL di CELLAR) e OpenGA (catalogo CKAN degli open
data della Giustizia amministrativa).

Regole comuni ([rete]): richieste in uscita con la protezione SSRF di common/trasparenza/rete.py,
tempi massimi brevi, un solo nuovo tentativo, «fonte non raggiunta» dichiarata con
[FonteNonRaggiunta] (mai risultati inventati: un elenco vuoto vuol dire che la fonte ha risposto
senza risultati).
"""
