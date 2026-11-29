# Domande aperte – pacchetti esterni e Archivi

1. **pa-common**: confermi di restare sull'upstream (`francesco74/pa-common`, nessun fork)? Vuoi che il
   coordinatore proponga le PR suggerite (rifiuto dei DOCX/XLSX con macro; OCR locale Tesseract)?
2. ~~**MCP Normattiva**~~ (risolto il 29/11: si integra anche `adellorto/normattiva-mcp` 0.1.4, contenitore
   `mcp-normattiva-adellorto`; restano configurabili tutti in Archivi → Server MCP, con Zornade e ANAC). Testo originale: va bene il server AURA (`mcp-normattiva/`, Python, sul client esistente) o preferisci
   adottare `adellorto/normattiva-mcp` (Node, MIT)? A chi va esposto (solo assistente interno, Claude Desktop degli
   uffici)? Oggi non ha autenticazione ed è pubblicato solo su 127.0.0.1.
3. **Visure**: con quale accesso? `SPID_PROVIDER=sister` (credenziali nominali della convenzione, senza secondo
   fattore) o SPID (va approvata la notifica a ogni login)? Chi è l'intestatario della convenzione SISTER
   dell'AUSL? Dove archiviare i risultati (Percorsi → catasto)?
4. **Sedi dal censimento**: va bene "una sede per compendio MEF, altrimenti per indirizzo" (247 sedi per l'AUSL
   della Romagna)? I terreni agricoli (453 righe) devono diventare sedi o solo unità catastali?
5. **Censimento**: oltre all'AUSL della Romagna (CF 02483810392, predefinito) servono altri enti o i beni in uso
   di altri enti (es. immobili in locazione dove il proprietario è un Comune)? Oggi si importano tutte le righe
   dichiarate dall'AUSL, sia in proprietà sia in detenzione.
6. **Fonti di aggiornamento**: oltre a Normattiva, quali siti vanno elencati (Gazzetta Ufficiale, BURERT, ANAC,
   prezzari regionali)? Oggi si possono aggiungere come promemoria; per aggiornarli davvero serve un gestore per
   ciascuno.
