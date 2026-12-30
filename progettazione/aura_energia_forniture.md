# AURA – Energia: contatori, consumi, convenzioni e moduli di adesione (23/12/2026)

Codice: `common/energia/forniture.py` (tabelle, regole, scheda della sede), `importa_forniture.py` (fogli dell'ufficio),
`consumi.py`, `moduli_adesione.py` e `.yaml`, `api/src/routers/energia_forniture.py`, `ui/energia/forniture.dart` e
`moduli_adesione.dart`; migrazione 0143.

## Tabelle
- `energia_contatori`: un punto di fornitura per riga, unico per vettore e codice. POD in maiuscolo senza spazi, PDR a 14
  cifre. La sede è facoltativa: molti elenchi non la indicano. Qui stanno anche i dati delle agevolazioni (IVA, accise,
  attività, licenza, ufficio delle dogane).
- `energia_consumi`: per contatore, anno, mese (0 = anno intero) e fonte; sola lettura nella griglia.
- `energia_convenzioni`, `energia_convenzioni_punti`: adesioni e contatori serviti. `mappatura` ricorda le scelte fatte per
  il modulo. Il contratto di AURA si indica con il codice (la griglia di Patrimonio non ha i contratti fra i riferimenti).
  Dal 30/12/2026 una convenzione «in adesione» o «attiva» passa a «scaduta» da sola quando la data di fine è passata (worker,
  `common/energia/forniture.scadi_convenzioni`, e a ogni salvataggio): niente conferma; il giorno della fine vale ancora.

## Importazioni
- «Importa da Excel o CSV» (rotta comune): contatori dal foglio dei consumi, da un modulo di adesione compilato, dagli elenchi
  delle agevolazioni del gas. Un POD o PDR ripetuto è un errore del file: resta la prima riga e l'avviso elenca le colonne
  diverse; nel modulo compilato un punto esce comunque una volta sola. Un testo al posto del codice si segnala.
- **Teleriscaldamento** (foglio TLR, un sito solo): tipo C caldo, F freddo, V vapore → contatori `TLR-CALDO`, `TLR-FREDDO`,
  `TLR-VAPORE`, kWh termici al mese. Solo Ann = 1; il costo è «€ parziale» (la somma delle parziali è il totale della
  fattura). Non si importano le righe E (energia elettrica del gestore, senza POD), annullate, di totale e senza dati: gli
  avvisi le contano. La sede si abbina una volta al riferimento «Teleriscaldamento (foglio TLR)».
- «Importa i consumi» (`/forniture/consumi/importa`, in blocco: sono decine di migliaia di righe). Le fatture si sommano
  come nelle formule del foglio: per i kWh solo le righe di tipo 1, per il costo tutte. **#N/D è il dato mancante**: nei file
  .xls la libreria lo legge come 42 (il codice dell'errore), ma un 42 vero è un consumo e si importa.
- I fogli di riepilogo mostrano un anno solo, quello scritto nell'intestazione: AURA legge le righe di dettaglio.

## Moduli Excel di adesione
L'utente sceglie i punti, carica il modulo (vuoto o dell'anno prima), controlla e scarica. Il file non si conserva.
- **Riconoscimento**: riga con POD o PDR e almeno sei intestazioni note (sinonimi in `moduli_adesione.yaml`); la riga sopra
  dà la sezione, che distingue l'indirizzo di fornitura da quello della fattura. Obbligo dalle istruzioni del modulo (riga
  «Obbligatorio…» o foglio con l'elenco delle colonne), altrimenti dal YAML (DA VERIFICARE con la centrale).
- **Scrittura**: openpyxl perde gli elenchi a discesa «estensione», presenti in tutti i moduli visti. Si modifica solo
  l'XML dei fogli compilati; le altre parti restano identiche, tranne `workbook.xml` (ricalcolo all'apertura) e
  `calcChain.xml`, tolto se cambia l'insieme delle formule (Excel lo ricrea). Non tutti i visualizzatori ricalcolano: le
  celle con formula possono apparire vuote in un'anteprima.
- **Regole**: le formule non si toccano, salvo quelle che leggono da un altro file (residui di copia e incolla, danno #N/D).
  Un valore che non è nell'elenco a discesa non si scrive e si segnala; quantità e date si scrivono comunque, con un avviso.
  I dati obbligatori mancanti si elencano prima dello scarico. Troppi punti per il modulo: errore, si divide.
- **Valore per tutti**: le colonne che AURA non conosce (mercato, pagamento, opzione verde…) prendono il valore scelto
  dall'utente; AURA propone quello uguale in tutte le righe del modulo dell'anno prima.
- **Volumi** (ufficio, 23/12/2026): volume scritto a mano sul punto della convenzione, poi l'ultimo anno completo, poi la
  stima del contatore con un avviso. Per i mesi: diviso 12 (predefinito) o mese per mese; con un volume scritto a mano il
  mese per mese ne ripartisce il totale con l'andamento dell'ultimo anno.
- **Classe di tensione del lotto** (`classe_tensione` della convenzione: BT, MT, AT, facoltativa): la scelta dei punti mostra
  solo i contatori di quella classe (filtro da togliere per vedere gli altri e quelli senza tensione) e il controllo elenca
  quelli di un'altra. La colonna Tensione del modulo resta quella del contatore.
- **Dati dell'ente**: nome e codice fiscale dal Profilo; il Profilo non ha partita IVA, indirizzo e PEC, che si scrivono una
  volta nella pagina Utenze.

## DA VERIFICARE
- Importi del foglio TLR: il file non dice se comprendono l'IVA.
- Classe di tensione (BT fino a 1 kV, MT fino a 35 kV) dove il modulo chiede AT/MT/BT.
- Distributore dal POD: solo IT001 = e-distribuzione.
- Apertura dei file compilati con Microsoft Excel (provati con openpyxl e LibreOffice).
