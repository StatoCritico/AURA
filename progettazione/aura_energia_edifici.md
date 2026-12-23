# Energia: edifici e autoproduzione (23/12/2026)

Migrazioni 0141, 0142 e 0150. Codice: `common/energia/edifici.py`, `common/energia/interventi.py`, `common/energia/produzione.py`,
`api/src/routers/energia_edifici.py`, `frontend/src/lib/ui/energia/{edifici,produzione,tabella_energia}.dart`.

## Archivi
- **APE** (`energia_ape`) e **Diagnosi** (`energia_diagnosi`): più d'uno per sede, padiglione facoltativo. La scadenza
  vuota di un APE diventa redazione + 10 anni e segue la redazione finché nessuno la cambia a mano.
- **Diagnosi**: `stato` (Vigente, Da verificare, Superata), `revisione` e `data_revisione`. Due consegne possono avere lo stesso numero di
  revisione: la data le distingue. Superficie, volume e consumi sono quelli scritti nella diagnosi; i consumi sono i reali, non il modello.
- **Interventi** (`energia_interventi`): la sede è facoltativa (più sedi). Il risparmio prevalente è il maggiore fra termico ed elettrico e li
  segue finché non è scritto a mano. I due non si sommano in kWh: per il totale si usano i tep (0,086 e 0,187 per MWh). Nel riepilogo
  contano solo i realizzati.
- **Clienti nascosti** (`energia_clienti_nascosti`): utenze di terzi nelle sedi. La sede è facoltativa; il codice scritto
  nel file resta in «Codice nel file». Un testo al posto del POD va in «POD: indicazioni».
- **Autoproduzione** (`energia_impianti`): stati studio, progetto, lavori, allacciamento, esercizio, dismesso. La tipologia
  (tetto, terra, pensilina) vale solo per il fotovoltaico, l'anno della pratica CB solo per cogenerazione, trigenerazione e
  fuel cell. `geometria` non compare nella griglia: la scrive la mappa.
- **Officine** (`energia_officine`): si compilano dalla griglia (le fonti sono PDF). Il codice ditta ha 9 caratteri, o 13 con
  il prefisso IT00.

## Copertura delle sedi
`GET /api/v1/energia/edifici/copertura?tipo=ape|diagnosi`: gli edifici non dismessi, con obbligo e situazione. Soglie
dell'ufficio sulla superficie interna: APE da 250 m², diagnosi da 500 m² (costanti in `edifici.py`). Superficie mancante =
«da verificare». Per gli APE conta il migliore della sede, gli altri scaduti o da aggiornare si contano a parte; la data
vince sullo stato scritto (un «Valido» oltre la scadenza è scaduto). «In scadenza» = entro 12 mesi.

## Importatori
| File | Riconosciuto da | Chiave della riga |
|---|---|---|
| Elenco APE e diagnosi | COD, Data redazione e Codice_SACE oppure RT | codice SACE; per le diagnosi sede, descrizione, data ed eventuale revisione con la sua data |
| Interventi di efficientamento | Struttura sanitaria, Intervento efficientamento energetico, Anno di entrata in esercizio (facoltativa: Codice sede) | struttura, intervento, anno |
| Clienti finali nascosti | COD, OK, Uso, Destinatario, POD, Partic | codice nel file, uso, comune |
| Riepilogo fotovoltaico e cogenerazione | Edificio, Pot (kWp), Tipologia, anno costruzione | tipo e denominazione |
| Impianti in progetto | TIPO, CUP, RUP, Intervento, luogo, Potenza kWp, POD | tipo e denominazione |

- Una data illeggibile resta vuota, con un avviso che riporta il testo del file.
- Lo stato degli impianti non è una colonna dei file: si propone solo alla creazione («in corso» nelle note = lavori, data già
  passata = esercizio, altrimenti progetto). Reimportare un file vecchio non riporta indietro un impianto.
- Le altre colonne compilate nel file sovrascrivono quelle di AURA; l'anteprima dice quante righe cambiano. Con la casella
  «Riempi solo i campi vuoti» (`solo_vuoti=1`, spenta) le colonne già compilate restano; una sede di ambito vale come vuota.
- Rinominare un impianto in AURA e reimportare il file crea una riga nuova.

## Impianti senza sede: «Da associare»
Come le unità del catasto. La sede di ambito NXXX si crea con `common/patrimonio/sede_ambito.py`, usato anche dal catasto.
- Un impianto importato con una sede sconosciuta va sulla sede di ambito, con un avviso. L'ambito è quello del comune scritto
  nel luogo o nell'ubicazione («Via X» non conta, due comuni di ambiti diversi non decidono), poi quello della colonna Ambito:
  numero, nome, o provincia se ha un ambito solo. Se il luogo e la colonna discordano vince il luogo, con un avviso.
- Nella finestra si può scegliere prima la sede, o l'ambito se non si riconosce (`ambiti` = {riferimento: numero}). Senza né
  sede né ambito la riga non si salva. L'anteprima non crea nulla.
- `riferimento_sede` conserva il luogo scritto nel file. In Autoproduzione → «Da associare» si sceglie la sede vera
  (`GET /energia/impianti/da_associare`, `POST /energia/impianti/associa`). Il luogo si ricorda in `energia_codici_sede` solo
  quando nessun altro impianto con lo stesso luogo sta su una sede diversa o sull'ambito.
- Un impianto già su una sede vera ci resta anche reimportando il file: lo sposta solo un codice di sede scritto nel file.

## DA VERIFICARE
- Soglia di 20 kW e obbligo di officina per gli impianti in esercizio: oggi solo un avviso nella scheda della sede.
- La colonna «anno costruzione» del riepilogo è letta come data di entrata in esercizio.
