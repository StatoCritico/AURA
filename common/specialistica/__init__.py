"""Assistente specialistico per argomenti (AURA, 10/12/2026, progettazione/aura_specialistica.md).

L'Assistente (Atti → Assistente) può rispondere da esperto di un argomento (ambiente, edilizia,
lavori pubblici, antincendio, energia, sicurezza, impianti, sanità, urbanistica, fisco) partendo dalle fonti ufficiali vigenti
dell'argomento, con l'obbligo di citarne gli estremi. Moduli:

- `modelli`: tabelle spec_* (deploy/k8s/sql/0096_specialistica.sql);
- `formato`: lettura e controllo degli elenchi (pacchetto/specialistica/*.yaml);
- `importa`: importazione degli elenchi nel database, integrata con common/pacchetti.py;
- `testo`: suddivisione dei testi in passaggi (articolo e comma, paragrafi) e conversione di
  HTML e PDF in testo;
- `indicizza`: testo vigente delle norme (Normattiva con la libreria normativa, EUR-Lex) e dei
  documenti (scaricamento dall'indirizzo), passaggi in spec_passaggi;
- `recupero`: ricerca dei passaggi (BM25 sulle radici + semantica se c'è il modello di embedding);
- `ricerca_web`: motori di ricerca configurabili (Brave, Tavily, web_search di Anthropic) con la
  domanda pseudonimizzata e registrata nel registro delle uscite;
- `server`: controllo del server di distribuzione degli elenchi (indice.json), mai applicato da solo;
- `raccoglitori`: novità notturne dai siti ufficiali (Corte dei conti, pareri MIT, GSE, Cassazione),
  best effort;
- `giro`: il giro notturno (nel worker) e «Aggiorna ora»;
- `contesto`: il contesto dell'assistente (fonti ufficiali, RAG, web) con il budget di caratteri.

RAG degli archivi (19/12/2026): con «Integra con il RAG» il contesto aggiunge anche i passaggi degli
archivi permanenti dell'ente, dai server MCP del RAG (common/rag_archivi, `contesto.passaggi_rag_topic`).
Le fonti ufficiali restano nell'indice di AURA (vigenza, estremi, URN); la cartella NORMATIVA può essere
anche un archivio del RAG.
"""

# Argomenti previsti dal contratto comune (codice, nome, ordine); l'elenco vero sta in
# pacchetto/specialistica/argomenti.yaml
ARGOMENTI = (
    ("ambiente", "Ambiente", 10),
    ("edilizia", "Edilizia", 20),
    ("lavori_pubblici", "Lavori pubblici", 30),
    ("antincendio", "Antincendio", 40),
    ("energia", "Energia", 50),
    ("sicurezza", "Sicurezza sul lavoro", 60),
    ("impianti", "Impianti", 70),
    ("sanita", "Sanità", 80),  # decisione dell'utente del 19/12/2026
    ("urbanistica", "Urbanistica", 90),  # richiesta dell'utente del 22/12/2026
    ("fisco", "Fisco", 100),  # richiesta dell'utente del 22/12/2026
)
