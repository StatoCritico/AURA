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
| Riepilogo (anche in Procedimento) | `contabilita.riepilogo` | fatture |
| Fatture | `contabilita.fatture` | fatture |
| Liquidazione | `contabilita.liquidazione` | liquidazione |
| Computi e SAL | `contabilita.computi` | computi |
| Certificati di pagamento | `contabilita.certificati` | computi |
| Revisione prezzi (anche in Procedimento) | `contabilita.revisione` | revisione |
| Prezzari | `contabilita.prezzari` | prezzari |
| Gestionale contabile | `contabilita.collegamento` (solo Admin) | collegamento |

## Migrazioni
0170 computi, SAL, certificati · 0171 prezzari · 0172 fatture e quadro economico · 0173 gestionale contabile e voce in
`server_mcp` · 0174 revisione prezzi · 0175 liquidazione · 0177 fonti dei prezzari · 0176 adeguamenti e indici TOL (Procedimento) · 0178 quadro senza contratto, incarichi del quadro, `contratti.prezzario_id`. Libera 0179 · 0221 computi in preparazione · 0274 TOL e categorie SOA dei computi (`aura_computi_controlli.md`).

## Prezzari ad albero, adeguamento e revisione (23/12, 17:29; posizione decisa il 24/12)
Richiesta dell'utente: nel menu Procedimento i prezzari regionali ad albero e una pagina Prezzi con adeguamento e revisione secondo le regole del 2026, partendo da un file di contabilità
xlsx, csv, xpwe o OpenOffice. Dal 24/12 l'albero sta in Contabilità → Prezzari → Categorie e la pagina Prezzi si chiama Revisione prezzi, uguale in Contabilità e in Procedimento. Fonti lette il 23/12: L. 199/2025, cc. 490-494; circolare MIT 22107/2026; allegato II.2-bis
(tabelle B e C); D.D. MIT 743/2026. Scelte: il saldo si calcola per ogni calcolo salvato, senza compensare SAL diversi (la circolare non lo prevede in modo esplicito); una voce senza prezzo
aggiornato conta con differenza zero ed è segnalata; la sicurezza non ha ribasso; lavorazioni prima del 2026 e contratti RFI/ANAS rifiutati. Per le procedure del 31/12/2024-26/4/2026
il parere MIT 3312/2025 (3%, 90%) e l'art. 16 dell'allegato non coincidono: AURA lo dice e decide la clausola.

## File
- **XPWE**: `xpwe.py` legge e scrive. Riga = prodotto dei fattori a 2 decimali (metà per eccesso), voce = somma delle righe, importo al centesimo («%» divide per 100): su un computo
  reale il totale coincide con il PDF firmato. Il formato (specifica ACCA 5.05) **non contiene SAL, ribasso, ritenute né certificati**: `sal.py` li ricava dalla posizione delle voci.
- **Fonti dei prezzari**: catalogo `fonti_prezzari.yaml`, una voce per Regione con la pagina e i modelli dei collegamenti; se un sito cambia si corregge lì. `fonti_prezzari.py`
  confronta indirizzo, ETag/Last-Modified e SHA-256, perché le Regioni correggono i file senza cambiare indirizzo. L'API scrive solo le scelte, lavora il worker. Mai sovrascrivere un
  prezzario, mai importare una lettura incerta, nemmeno su richiesta. Niente aggiramenti: siti che escludono i programmi hanno `automatica: false`. Una fonte alla volta, 10 s fra le
  richieste allo stesso sito. Controllo una notte alla settimana (`PREZZARI_GIORNO`, `PREZZARI_ORA`) per tutte le fonti: quelle accese si scaricano, delle altre si avvisa.
- **Prezzario del contratto**: `contratti.prezzario_id`; un applicativo senza il suo prende quello dell'accordo quadro (`prezzari.applicabili`). Un prezzario usato non si toglie né si
  riscrive. L'adeguamento propone invece l'edizione in vigore della stessa Regione, perché la legge vuole i prezzi aggiornati.
- **Conti**: `certificati.py` (`calcola`, funzione pura), `revisione.py`, `quadro.py`, `analisi_prezzi.py`; `norme.py` ha i riferimenti con le date di validità.
- **Fatture**: `fatturapa.py` (lettura), `fattura_pdf.py`, `controlli_fatture.py`, `fatture.py` (`registra`, unica porta d'ingresso per tutte le origini, idempotente).
- **Scansioni**: `ocr.py` (pypdfium2 e Tesseract, nessun servizio esterno), `fattura_stampa.py` per la stampa del gestionale. Al massimo due letture insieme e 45 secondi per file caricato.
- **Liquidazione**: `liquidazione*.py`, `firma.py`. Le firme si fanno sempre fuori da AURA. Liquida solo chi è fra i destinatari «Liquidazioni» (`Ambito.liquida`). Di una firma si controllano integrità, firmatario e scadenza; mai catena di fiducia, elenco eIDAS o revoca, e l'interfaccia lo dice.
- **Gestionale**: `gestionale/` (soap, wsdl, mappatura, adattatore, sincronizza). Funzioni neutre di AURA abbinate alle operazioni del fornitore dalla scheda. AURA non
  scrive mai nel gestionale: la liquidazione in NFS la fanno a mano gli Amministrativi (decisione del 24/12/2026).
- **Server MCP** `mcp-contabilita`: sola lettura; niente IBAN né codici fiscali di persone.

## Computo in preparazione e pianta DXF (25/12/2026)
Richiesta dell'utente: funzioni di computo dal prezzario e da una planimetria. Sviluppo indipendente: norme di misurazione dall'Elenco prezzi 2026 dell'Emilia-Romagna, formato DXF pubblico,
elenco delle funzioni da pagine pubbliche di programmi i cui termini non lo vietano. Decisione: la documentazione, i risultati e gli accessi di computometrico.ai non si usano (art. 6 dei suoi termini).
- `computo_bozza.py` (puro): bozza JSON → `DocumentoXpwe`, quindi conti, controlli, prospetti ed esportazione sono quelli dei file di PriMus. `contab_bozze.versione` evita le sovrascritture (409).
- Un computo usa un prezzario solo; un prezzario usato in una bozza non si toglie né si riscrive. Le voci del prezzario si copiano nella bozza a ogni salvataggio.
- Abbinamento: indice delle parole in memoria (un solo prezzario per processo, circa 3 s per 24.000 voci), pesate per rarità; penalità se una voce è demolizione, sovrapprezzo o riparazione e la
  lavorazione no. «Probabile» da 0,75 con la stessa unità. Sono sempre proposte.
- `planimetria.py`: regole fisse, nessun modello. Ruolo dei layer dal nome, modificabile. Il locale dalle due parti di una porta e lo spessore del muro si trovano lungo la perpendicolare al muro.
  Muri fino a 15 cm: si detraggono tutti i vani; oltre: solo quelli oltre 4 mq (A08, A20). Pavimenti: si detraggono i pilastri oltre 0,50 mq (A15). Rivestimenti: superficie effettiva (A16).
- Prova: `common/tests/planimetria_prova.py` disegna un poliambulatorio inventato su due piani e dà le quantità attese dalle misure di disegno, non dal lettore.
- Limiti: servono i contorni chiusi dei locali (AURA non li ricostruisce dalle linee dei muri); una sola altezza per i muri demoliti e nuovi; vani porta interrotti nel disegno non contati; niente DWG.
- Non fatti: importazione di un computo in PDF, bozza di capitolato, documenti in Word.

## Limiti noti
- Nessun XPWE di contabilità scritto da PriMus è stato letto e nessun XPWE di AURA è stato aperto in PriMus: da provare.
- Web service del gestionale, software di firma, server di posta e condivisioni Windows: provati solo con sostituti.
