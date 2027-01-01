# BIM: gestione informativa e qualità dei modelli (31/12/2026)

Due parti: **BIM → Gestione informativa** (obbligo, capitolato informativo, offerte, piano, consegne) e la sottoscheda **Qualità** in BIM →
Verifica progetto.

## Gestione informativa

Pagina `frontend/src/lib/ui/bim/informativa.dart` (con i file `informativa_*.dart`), router `api/src/routers/bim_informativa.py`, regole
`common/bim/informativa.py`, tabelle `common/bim/modelli_informativa.py` (migrazione 0268), testi e soglie `common/bim/dati/informativa.yaml`.

Si parte da un contratto o da un intervento che non ne ha ancora uno (oggetto e costo presunto), come nel quadro economico. Il contratto si
collega anche dopo. Un contratto ha una sola gestione informativa. Non serve una sede.

### Il BIM è obbligatorio?

| Caso | Esito | Riferimento |
|---|---|---|
| Fornitura o servizio senza progettazione né lavori | non obbligatorio | D.Lgs. 36/2023, art. 43, c. 1 |
| Procedura avviata prima dell'1/1/2025 | non verificabile: valevano altre regole (d.m. 560/2017) | art. 43, c. 1 |
| Manutenzione ordinaria o straordinaria su un'opera non eseguita con la gestione digitale | non obbligatorio | art. 43, c. 1 |
| Costo presunto dei lavori fino a 2.000.000 euro | non obbligatorio, facoltativo | art. 43, c. 1 e 2 |
| Costo superiore | obbligatorio | art. 43, c. 1 |
| Edificio bene culturale (art. 10, c. 1, D.Lgs. 42/2004) | come sopra, con la soglia europea dell'art. 14, c. 1, lett. a) | art. 43, c. 1 |
| Procedimento sopra la soglia europea, già avviato con il documento di fattibilità al 31/12/2024 | non obbligatorio (deroga) | art. 225-bis, c. 2 |
| Come sopra, ma fra 2 milioni e la soglia europea | non verificabile: decide il RUP | art. 225-bis, c. 2 |

- **Dati mancanti.** AURA prova tutti i valori che un dato ignoto può avere. Se la risposta non cambia la dà; altrimenti dice «non verificabile»
  ed elenca solo i dati che la possono cambiare.
- **Costo dei lavori**: è quello dell'intervento intero. Dal contratto si propone solo se è di lavori: per un incarico di progettazione l'importo
  del contratto non c'entra.
- **Soglie europee** per periodo in `informativa.yaml`, con la fonte: 5.538.000 (2024-2025, Reg. UE 2023/2495), 5.404.000 (2026-2027, Reg. UE
  2025/2152). Dal 2028 l'esito per i beni culturali è «non verificabile» finché non si aggiunge la riga nuova.

**Adempimenti** (allegato I.9, art. 1): dell'ente (formazione, strumenti, atto di organizzazione, gestore dell'ambiente dei dati, gestori dei
processi digitali, ambiente di condivisione) e dell'intervento (coordinatore dei flussi, capitolato, offerta, piano, modelli di fine lavori).
Ognuno ha stato, atto, data, persona, nota e un file. «Non dovuto» vuole il motivo.

### Capitolato

- La bozza nasce dal modello generico del file YAML: 16 sezioni scritte per AURA, con riferimento. La struttura segue i contenuti minimi
  dell'allegato I.9 (commi 8-11); i testi delle norme UNI non sono riportati. Sezioni e testi si cambiano, si spostano e si aggiungono.
- `[da completare: …]` segna ciò che solo l'ente sa. Resta evidenziato nel Word e impedisce di approvare, come una sezione o la tabella dei livelli vuota.
- **Livelli di fabbisogno informativo**: una riga per classe dell'ontologia. La geometria usa una scala di AURA in parole (non richiesto, ingombro,
  definito, di dettaglio, come costruito) per quattro fasi; le informazioni sono le proprietà obbligatorie, proprie ed ereditate. La proposta è
  uguale per tutte le classi e va adattata. «Aggiungi le classi dell'ontologia» non cambia le righe già scritte.
- **IDS**: dall'ontologia o dall'archivio. Il capitolato tiene una **copia** del file con l'impronta SHA-256: il documento di gara non cambia se
  cambia l'archivio.
- **Versioni**: bozza → approvato → superato. Una versione approvata non si modifica: se ne crea una nuova da quella. È un registro interno, non una
  firma digitale.
- Esportazioni: Word (`common/prevenzione_incendi/documento_docx.py`, riusato), livelli in Excel, LibreOffice o CSV.

### Offerte

Per ogni concorrente le risposte alle sezioni che le chiedono, il file e «è l'affidatario» (uno solo). Le risposte si vedono affiancate; dove
manca c'è «Non risponde». Le note portano il nome del commissario e le cambia solo l'utente che le ha scritte. **Nessun punteggio**, né proposto né
calcolato. Le offerte non sono nel catalogo della Chat AI.

### Piano e consegne

- Versioni caricate dall'ufficio. Rispetto al capitolato e all'offerta dell'affidatario si segna, sezione per sezione: da esaminare, corrisponde,
  diverso, manca, non serve. Una differenza vuole la nota. In una versione nuova si riparte da «da esaminare».
- **Approvazione**: il flusso di versioni e tavole (`common/bim/flussi.py`), con il tipo nuovo `piano`. L'autore è l'affidatario, che non è in AURA:
  la regola «chi carica non approva» quindi non ferma chi carica il file per lui.
- **Consegne**: per lo stesso modello si guardano in ordine di scadenza. Ognuna prende l'ultima versione caricata entro la data fra quelle non usate
  dalle precedenti; se non c'è, la prima caricata dopo, in ritardo. Se la scelta è sbagliata si indica la versione a mano. Senza modello la
  consegna è «non verificabile».

### Dati e permessi

Tabelle: `bim_informative`, `bim_inf_adempimenti`, `bim_inf_capitolati`, `bim_inf_offerte`, `bim_inf_offerte_note`, `bim_inf_piani`,
`bim_inf_consegne`, `bim_inf_documenti`. File in `BIM/_informativa/<intervento>/` (quelli dell'ente in `_informativa/ente/<id>/`).

Scheda `bim.informativa`: «Mostra» legge; «Usa» scrive, esporta e scarica i file. Con un contratto si scrive solo se è visibile all'utente, come in
Procedimento. `revisione` cresce a ogni salvataggio: chi parte da una vecchia riceve 409.

## Qualità dei modelli

Sottoscheda **Qualità** (`frontend/src/lib/ui/bim/qualita.dart`, `api/src/routers/bim_qualita.py`, `common/bim/qualita.py`). Nessuna tabella nuova:
legge `bim_verifiche`, gli stati degli esiti e le segnalazioni.

| Colonna | Che cosa conta |
|---|---|
| Dati mancanti | proprietà obbligatorie assenti o con un valore non ammesso secondo l'ontologia |
| IDS non rispettati | specifiche non superate, sommando gli IDS diversi provati |
| Codici da correggere | elementi con il codice errato, mancante o doppio |
| Interferenze da guardare | esiti ancora «nuovi»: accettati, ignorati e risolti non contano. La stessa interferenza trovata da due controlli conta una volta |
| Segnalazioni aperte | quelle collegate a una versione del modello, adesso |

- **Stati**: mai controllato (nessun numero), da ripetere (una versione precedente, o l'IDS è cambiato dopo), controllato, non riuscito, in corso.
- La data è quella del controllo più vecchio fra quelli che compongono il numero. L'andamento arriva alle ultime 6 versioni.
- Una verifica su più modelli si divide fra loro dagli esiti. Fuori: matrici personali degli altri, coppie tolte, IDS tolti dall'archivio.
- **Nessun voto unico**: sommare interferenze e dati mancanti non direbbe niente.
- «Fai i controlli che mancano» mette in coda ontologia, codici, IDS e matrici scelti, con le funzioni che c'erano già. Non ripete ciò che è fatto o
  in coda, salvo «Ripeti anche quelli già fatti».

**Limiti.** Se cambiano l'ontologia o i formati dei codici AURA non se ne accorge: si usa «Ripeti». Con più di 400 verifiche da aprire l'andamento
delle versioni più vecchie non si calcola, e la pagina lo dice.

## Norme

Lette il 31/12/2026: art. 43 e allegato I.9 (codiceappalti.it e la copia del Servizio contratti pubblici), art. 225-bis comma 2 (estratti e pareri
del Ministero n. 3416 e 3480 del 2025), soglie europee 2026-2027 (ANCE, Regione Veneto). **Non lette**: UNI 11337 e UNI EN ISO 19650 (a pagamento),
linee guida del Ministero del 2026 sulla gestione informativa digitale, d.m. 560/2017. Da verificare con l'ufficio legale: la deroga
dell'art. 225-bis fra 2 milioni e la soglia europea, e la prevalenza contrattuale dei modelli (all. I.9, c. 10, lett. g-i), che il capitolato
lascia da completare.
