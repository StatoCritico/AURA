# AURA – Energia: CER, GSE, ARERA e rendicontazioni (23/12/2026)

Migrazioni 0145 (CER), 0146 (GSE), 0147 (ARERA e rendicontazioni), dopo la 0142 (impianti) e la 0143 (contatori).
Codice: `common/energia/{cer,gse,arera,rendicontazioni,riferimenti}.py`, `api/src/routers/energia_{gse,arera}.py`,
`frontend/src/lib/ui/energia/{cer,gse,arera,sottoschede}.dart`. Le tabelle si leggono e si scrivono con la griglia di Patrimonio.

## Cosa fa

- **CER**: comunità, cabine primarie, ruoli dell'ente (più d'uno, con periodo), POD. Il «Quadro» riassume ogni CER con i link a
  atto, documenti e sito. Il POD si salva in maiuscolo; contatore, impianto e sede vuoti si compilano se un solo contatore o
  impianto ha quel POD. Lo stesso POD in due CER nello stesso periodo si salva e si segnala; due volte nella stessa CER no.
- **GSE**: convenzioni (all'apertura solo quelle attive; filtro istituzionale/commerciale/da indicare), domande di Conto termico,
  pratiche CAR (una per impianto e anno; l'anno di avvio vuoto si prende dall'impianto).
- **ARERA**: anagrafica operatori (termine = variazione + 15 giorni; un codice fiscale di persona viene rifiutato), indagini,
  dati di produzione, contributo e separazione contabile. «Prepara le righe mancanti» crea una riga vuota per ogni impianto in
  esercizio; i controlli non bloccano il salvataggio; l'Excel esportato non è il formato di caricamento di ARERA.
- **Rendicontazioni → Regione**: solo il registro. Contenuto e modello li deve indicare l'ufficio.

## Scelte

- `impianto_id` e `contatore_id` dichiarano il riferimento solo per la griglia (`riferimenti.rif`), senza `ForeignKey` nel modello:
  un'area non importa l'altra. La chiave esterna vera è nella migrazione.
- Contributo: (A1 + A5) × aliquota, ricalcolato quando cambiano ricavi o aliquota, salvo che si scriva l'importo a mano.
- Le scadenze 2026 di ARERA sono righe iniziali modificabili con stato «da verificare»: AURA non sa se sono state fatte.

## Fonti consultate (23/12/2026)

- Indagine 2026: comunicato «Indagine annuale sui settori regolati» (produttori: 19/3 – 9/4/2026); manuale 2026 dei produttori.
- Contributo 2026: deliberazione 382/2026/A e comunicato (0,24 per mille, 14/12/2026; comunicazione entro 1/2/2027 anche fino a 100 €).
- Anagrafica: allegato A alla deliberazione 102/2022/R/com, «Manuale AO 2026».
- Cabine primarie: il codice dell'area convenzionale ha 11 caratteri (articoli sulla mappa del GSE).

## DA VERIFICARE

- Che la base del contributo per un ente in contabilità economica sia proprio A1 + A5 del settore elettrico: il manuale 2026 parla
  di ricavi complessivi meno le esclusioni, e rinvia alle istruzioni tecniche.
- Obbligo e regime della separazione contabile: nessuna scadenza inserita.
- Potenza per l'esonero (100 kW): AURA somma `potenza_kw` degli impianti in esercizio (per il fotovoltaico i kWp).
- L'indagine chiede anche i dati per fonte, tecnologia e destinazione dell'energia ceduta: qui c'è un solo valore di cessioni.
- Codici degli interventi del Conto termico: testo libero, non controllato.
