# AURA – contratti pubblici da ANAC: copia locale, server MCP e confronto (22/12/2026)

## Perché una copia locale
ANAC non offre una ricerca sugli open data: pubblica file mensili (il DataStore del portale CKAN è spento). AURA tiene
nel suo database i soli dati dell'ente, li serve all'assistente con `mcp-anac` e li confronta con i contratti.

| Fonte | Che cosa dà | Uso in AURA |
|---|---|---|
| Open data (`dati.anticorruzione.it/opendata`, CC BY-SA 4.0) | CIG, SmartCIG e 15 tipi di scheda, ogni mese | copia locale |
| `api.anticorruzione.it/apicig/1.0.0/getSmartCig/<CIG>`, senza chiave | un CIG alla volta, con RUP e micro-affidamenti | `verifica_cig` |
| PDND: «APICIG» e «Consultazione BDNCP» | servizi ufficiali per gli enti | da valutare: la richiesta è dell'ente |

## Da sapere sui dati
- L'anno in corso non ha `cig-<anno>`: sta negli aggiornamenti `cig/AAAAMM01-cig_csv.zip`.
- Le API CKAN rispondono spesso «Request Rejected» con HTTP 200: si chiedono i file per nome, con `Range: bytes=0-0`
  per data e dimensione (HEAD è rifiutato), e si controlla che la risposta sia uno ZIP.
- Degli SmartCIG c'è solo l'anagrafica. I micro-affidamenti (scheda AD5) quasi mancano dagli open data, ma il servizio
  per singolo CIG li ha: un CIG assente dalla copia non è per forza sbagliato.
- Lo stesso CIG può avere più aggiudicazioni: in quel caso importo, date e operatore non si propongono.
- Il CPV arriva spesso senza cifra di controllo: si prende dal vocabolario di AURA, non si calcola.
- Il servizio per singolo CIG risponde in 2-20 secondi e a volte va oltre i 40.

## Componenti
- `common/anac/`: `lettura` (file), `aggiorna` (giro), `modelli` (tabelle, migrazione 0135), `confronto` (AURA/ANAC e
  scrittura), `in_linea` (singolo CIG), `strumenti` (MCP).
- Worker `worker/src/anac.py`: primo scaricamento solo con «Aggiorna ora» (circa 6,5 GB letti, un file alla volta, nessuno
  resta su disco); poi controllo ogni tre notti dopo `ANAC_ORA` e lettura dei soli file nuovi. Ogni file si salva da
  solo: un giro interrotto riprende. Oltre ai CIG dell'ente si tengono le schede dei CIG di AURA che ANAC non ha in anagrafica.
- API `/api/v1/anac` (stato, impostazioni, aggiorna) e pannello in Archivi → Server MCP → Contratti pubblici (ANAC).
- `mcp-anac` (profilo `mcp`, `http://mcp-anac:8000/mcp`): `cerca_contratti`, `scheda_cig`, `verifica_cig`,
  `confronta_registro`, `contratti_operatore`, `schede_mancanti`, `stato_aggiornamento`. Sola lettura.
- Popola da banche dati → Contratti e Operatori: con la copia il confronto è immediato, su tutti gli anni.

## Regole dell'importazione
- I dati mancanti si aggiungono con una spunta per CIG; ogni valore diverso ha la sua spunta e non c'è «Tutti».
- Importi, date, operatore e CUP solo se il contratto ha un solo CIG attivo.
- I CIG che AURA non ha si cercano per anno e parole dell'oggetto e non sono preselezionati: sono di tutto l'ente.
- Ogni scrittura lascia una nota sul contratto con CIG, data e campi.

## Riservatezza
I codici fiscali delle persone fisiche (professionisti aggiudicatari) stanno nella copia, servono ad abbinare gli
operatori e non escono dagli strumenti MCP. Dal servizio in linea si tengono solo ruolo e nome degli incaricati.

## Aperti
Confronto dei prezzi con altre aziende (oggi solo i contratti dell'ente); servizi sulla PDND.
