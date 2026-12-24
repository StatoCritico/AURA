# AURA – Contabilità (23/12/2026)

Richieste dell'utente (23/12, 15:46 e 15:48): menu Contabilità che, da una contabilità già esistente in un file XPWE di
PriMus, gestisce prezzari, importazione ed esportazione delle voci, certificati di pagamento dagli stati di avanzamento e
altri documenti; **non** un sistema di tenuta della contabilità. Inoltre fatture XML e PDF con i dati estratti, quadro
economico dell'affidamento collegato ai contratti (avanzamento, residui, quadratura) e server MCP per il gestionale
contabile (NFS di Dedalus, web service SOAP di cui mancano ancora i riferimenti).

## Principi
- Il file XPWE è la fonte: AURA lo archivia intatto, lo legge e non lo corregge. Gli XPWE che esporta sono file nuovi.
- Conti in `Decimal` (`common/contabilita/numeri.py`), arrotondamento commerciale al centesimo, ogni passaggio visibile con la
  sua provenienza (file, contratto, utente). Nessun importo da un modello di IA; l'IA può solo proporre dati letti da un
  PDF, che l'utente conferma.
- Un dato che manca si chiede o si segnala: mai uno zero al suo posto.
- Norme citate solo se verificate; le aliquote e le soglie sono valori modificabili con la fonte accanto.
- Un documento prodotto da AURA è una bozza finché non è firmato fuori da AURA.

## Schede e permessi
| Scheda | Permesso | Parte |
|---|---|---|
| Quadro economico | `contabilita.quadro` | fatture |
| Fatture | `contabilita.fatture` | fatture |
| Liquidazione | `contabilita.liquidazione` | liquidazione |
| Computi e SAL | `contabilita.computi` | computi |
| Certificati di pagamento | `contabilita.certificati` | computi |
| Revisione prezzi | `contabilita.revisione` | revisione |
| Prezzari | `contabilita.prezzari` | prezzari |
| Gestionale contabile | `contabilita.collegamento` (solo Admin) | collegamento |

## Migrazioni
0170 computi, SAL, certificati · 0171 prezzari · 0172 fatture e quadro economico · 0173 gestionale contabile e voce in
`server_mcp` · 0174 revisione prezzi · 0175 liquidazione. Libere 0176-0179.

## File
- **XPWE**: `xpwe.py` legge e scrive. Riga = prodotto dei fattori a 2 decimali (metà per eccesso), voce = somma delle righe, importo al centesimo («%» divide per 100): su un computo
  reale il totale coincide con il PDF firmato. Il formato (specifica ACCA 5.05) **non contiene SAL, ribasso, ritenute né certificati**: `sal.py` li ricava dalla posizione delle voci.
- **Conti**: `certificati.py` (`calcola`, funzione pura), `revisione.py`, `quadro.py`, `analisi_prezzi.py`; `norme.py` ha i riferimenti con le date di validità.
- **Fatture**: `fatturapa.py` (lettura), `fattura_pdf.py`, `controlli_fatture.py`, `fatture.py` (`registra`, unica porta d'ingresso per tutte le origini, idempotente).
- **Scansioni**: `ocr.py` (pypdfium2 e Tesseract, nessun servizio esterno), `fattura_stampa.py` per la stampa del gestionale. Al massimo due letture insieme e 45 secondi per file caricato.
- **Liquidazione**: `liquidazione*.py`, `firma.py`. Le firme si fanno sempre fuori da AURA. Liquida solo chi è fra i destinatari «Liquidazioni» (`Ambito.liquida`). Di una firma si controllano integrità, firmatario e scadenza; mai catena di fiducia, elenco eIDAS o revoca, e l'interfaccia lo dice.
- **Gestionale**: `gestionale/` (soap, wsdl, mappatura, adattatore, sincronizza). Funzioni neutre di AURA abbinate alle operazioni del fornitore dalla scheda. AURA non
  scrive mai nel gestionale: la liquidazione in NFS la fanno a mano gli Amministrativi (decisione del 24/12/2026).
- **Server MCP** `mcp-contabilita`: sola lettura; niente IBAN né codici fiscali di persone.

## Limiti noti
- Nessun XPWE di contabilità scritto da PriMus è stato letto e nessun XPWE di AURA è stato aperto in PriMus: da provare.
- Web service del gestionale, software di firma, server di posta e condivisioni Windows: provati solo con sostituti.
