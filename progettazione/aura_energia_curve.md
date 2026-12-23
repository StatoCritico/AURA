# Energia – curve quartorarie e portali con l'accesso dell'utente (23/12/2026)

Energia → Curve di carico: archivio delle misure ogni 15 minuti (attiva prelevata e immessa, reattiva, produzione di ogni
impianto), con scarico da e-distribuzione dopo l'accesso dell'utente. Migrazione 0144, servizio `portali-energia`.

## Archivio

- File `curve/<codice>/<grandezza>/<AAAA-MM>.csv.gz` nella cartella «energia» (Amministrazione → Percorsi); una riga per
  intervallo, `2026-10-25T02:00+02:00;12,5` = inizio in ora locale con lo scarto da UTC. `codice` = POD (14 caratteri) o
  `IMP<id>` per un impianto di produzione.
- `energia_curve` = indice, una riga per punto, grandezza e mese: intervalli attesi e presenti, totale, massimo, F1/F2/F3
  (`common/calcoli/energia.py`, festivi nazionali), fonte, impronta. Sola lettura dalla griglia.
- Un mese riscaricato **si unisce** a quello in archivio e i valori nuovi sostituiscono i vecchi (il distributore può
  rettificare); l'importazione dice quanti ne cambia. Un buco resta un buco, mai zero.
- **Fonte che prevale** (Energia → Collegamenti → Impostazioni; predefinito Ento, e-distribuzione, Portale Consumi, Elyx,
  file): se il mese in archivio viene da una fonte che prevale, un'altra aggiunge solo gli intervalli mancanti e l'esito dice
  quanti valori diversi non ha sostituito. Il file caricato a mano sostituisce sempre, dopo l'anteprima che lo segnala. La
  fonte si tiene per mese, non per intervallo: un mese di Ento completato da e-distribuzione resta «Ento», e le rettifiche
  successive di e-distribuzione su quegli intervalli non entrano da sole.
- **Cambio dell'ora**: 92 o 100 intervalli. Il CSV del portale ha per il giorno di ottobre due righe (ora legale fino alle
  03, ora solare dalle 02): AURA le tiene distinte (due ore 02), il totale è quello della somma. Nell'esportazione
  «un giorno per riga» le due ore si sommano. A marzo gli zeri dell'ora che non esiste non sono misure.
- Importazione a mano: CSV di e-distribuzione o elenco `data e ora di inizio;valore` ogni 15 minuti (es. produzione dal
  portale dell'inverter) oppure ogni ora. Il POD non è nel file: lo sceglie l'utente; se il nome del file ne porta un altro, si rifiuta.

### Misure orarie e archivi storici

- `passo_minuti` = 15 o 60. Un mese ha un passo solo: i quarti d'ora sostituiscono le ore; le ore non toccano un mese quartorario, salvo
  che questo abbia meno di metà delle ore. Un valore orario non si divide mai in quattro.
- A ottobre gli archivi orari hanno le due ore 02 già sommate: resta un'ora sola, il mese conta 744 intervalli e quell'ora non è la punta.
- «Importa più punti» (`POST /curve/importa-archivio`): ZIP di CSV con il POD nel nome del file o della cartella, o Excel con un'ora per riga
  e un POD per colonna. Nello ZIP vale il file più recente. Non sostituisce i valori di una fonte che prevale. Oltre 80 s si ferma e dà i
  punti `restanti`: la pagina rimanda il file, i punti già fatti sono salvati.
- Formati in più: `data;ORA;kWh` (ora 1-24); righe «giorno; matricola; ATTIVA; totale; H1…H24», accettate solo se i 24 valori danno il totale
  (nei file del distributore del 2023 il formato cambia da un mese all'altro nello stesso file).
- Scartati con un avviso: ore dalle 03 tutte a zero nel giorno del cambio di ottobre; mesi con misure solo in poche ore fisse (24 valori orari
  letti come quarti). Valori oltre 2,5 volte il 99° percentile: restano, segnalati.

## Servizio `portali-energia/`

Gemello di `visure-sister`, che **non cambia**: copia dei moduli generici (sessioni, schermo, comandi, tendine) e parti
nuove. Una libreria comune avrebbe legato il rilascio dei due servizi (contesti di build separati) e toccato quello in uso.
Differenze volute: nessuna modifica dell'agente utente del browser, ripresa dell'accesso nella stessa finestra se il
portale chiude la sessione, lavori in pausa, raccolta dei file scaricati dall'utente.

Le credenziali sono sempre dell'utente: scrive password e codici nella pagina, completa i CAPTCHA. Il servizio non li
chiede, non li digita, non li registra (test su log, risposte e registro delle attività).

| Rotta del servizio | |
|---|---|
| `POST /sessioni` `{"utente","canale"}`, `GET /sessioni?utente=`, `GET /sessioni/{id}`, `…/schermo?dopo=`, `…/input`, `…/esci` | come visure-sister; stato in più `attesa` (serve l'utente durante un lavoro), campo `raccolti` |
| `GET\|DELETE /sessioni/{id}/raccolti/{nome}` | file scaricati dall'utente con i pulsanti della pagina |
| `POST /sessioni/{id}/lavori` `{"elementi":[{"pod","grandezza","mesi":["AAAA-MM"]}]}` | 202 `{"lavoro_id","stato","totale"}` |
| `GET /lavori/{id}` | `stato`: in_coda, in_corso, **in_pausa** (`motivo`: captcha, accesso), completato, fermato, errore; `risultati` per POD, grandezza e mese (ok, non_disponibile, errore) con file e impronta; `ricognizione` |
| `POST /lavori/{id}/riprendi`, `POST /lavori/{id}/ferma`, `GET /lavori/{id}/file/{nome}`, `DELETE /lavori/{id}` | |

API di AURA: `/api/v1/energia/curve/{punti,copertura,serie,scarica,importa,importa-archivio}` e
`/api/v1/energia/portali/{servizio,accesso…,lavori…,raccolti}`; permesso della scheda `energia.curve` (Mostra = consultare,
Usa = accesso, scarichi, importazione). I mesi si archiviano quando l'app interroga il lavoro: se la pagina resta chiusa oltre
`CONSERVA_ORE` (24) i file del servizio scadono e vanno richiesti di nuovo.

## e-distribuzione

Percorso della skill `load-curve` dell'ufficio (visto sul portale vero, nel browser dell'utente): home → POD → «Ricerca e
gestisci forniture» → curve di carico → quattro tendine → «Modifica periodo» → un file per mese con «Successivo». Blocchi di
3 mesi, 18 indietro, attese 14 / 4,5 / 7,5 s, un mese alla volta se il periodo è rifiutato. Il mese che vale è quello scritto
nei dati: se arriva quello precedente si aspetta e si riprova, un file perso si richiede. Prima di scaricare si controlla
che la pagina mostri il POD giusto. Solo pulsanti della pagina, mai le API interne.

Le [condizioni dei servizi](https://www.e-distribuzione.it/content/dam/e-distribuzione/documenti/area-riservata/Condizioni_generali_servizi_offerti_Luglio2019.pdf)
(luglio 2019) descrivono anche «Misure GSE/Terna»: energia prodotta e immessa mese per mese, in CSV.

**DA VERIFICARE sul portale vero**
1. Se il portale accetta Chromium senza finestra dal server: può rifiutarlo o chiedere spesso il CAPTCHA. AURA non aggira
   il controllo; in quel caso si usano la skill o il browser dell'utente e si importano i CSV.
2. Come la pagina delle curve fa scegliere la grandezza: vedi sotto. Al primo uso controllare un mese di immessa e uno di
   reattiva con i totali che mostra il portale.
3. Riquadro del CAPTCHA (indirizzi) e pulsante di uscita.
4. Contenuto di «Misure GSE/Terna» (quartorario o solo totali mensili).

### Scelta della grandezza

L'ufficio conferma che nella pagina delle curve si scelgono anche immessa e reattiva (23/12/2026). Il codice della pagina non è
noto, quindi `portali-energia/src/voci.py` non ha selettori fissi:

- legge i comandi visibili, anche nei componenti: tendine, pulsanti radio, linguette, elenchi a comparsa, pulsanti; li riconosce
  dalle parole (attiva, reattiva, prelevata, immessa, induttiva, capacitiva), senza distinguere le maiuscole;
- vale sia un comando solo («Attiva immessa») sia due separati («Reattiva» + «Immessa»). «Reattiva prelevata» non accetta
  «induttiva» né «capacitiva»: sono altre grandezze;
- un pulsante si preme solo se il testo è fatto di sole parole dell'energia: mai «Attiva il servizio» o «Scarica energia immessa»;
- sceglie prima del periodo, ricontrolla dopo «Modifica periodo» e prima di ogni mese. La pagina deve mostrare la scelta come
  fatta e l'intestazione del CSV, se dice la grandezza, deve coincidere;
- se la voce non c'è o la pagina non la conferma: «voce non trovata sulla pagina: importa il CSV a mano», senza riprovare, con
  l'elenco delle voci viste (solo quelle con parole dell'energia; forniture e intestatari si contano soltanto);
- AURA rifiuta una curva identica all'attiva prelevata dello stesso mese: la pagina non avrebbe cambiato grandezza.

L'attiva prelevata resta quella che la pagina mostra da sola: se non ci sono comandi si scarica come prima. Una pagina che torna
all'attiva a ogni «Modifica periodo» non si scarica in automatico (non si può sapere quali dati mostra). Nella scheda «Scarica» si
scelgono una o più grandezze; per l'immessa si propongono, senza obbligo, i POD di sedi con impianti in allacciamento, in
esercizio o dismessi. Ogni grandezza riapre la fornitura: il tempo cresce in proporzione.

## Acquirente Unico – Portale Consumi

Dalle fonti (le pagine del portale rifiutano l'accesso dal nostro ambiente, quindi mai viste direttamente):
- accesso con SPID di livello 2 o CIE, forniture associate al codice fiscale o alla partita IVA di chi entra
  ([delibera 509/2024/R/com, allegato B](https://arera.it/fileadmin/allegati/docs/24/509-2024-R-com-ALLEGATO_B.pdf));
- la [pagina di accesso](https://www.consumienergia.it/portaleConsumi/) ha un'opzione per l'identità «Persona Giuridica»; un ente
  che ha posto la domanda sul [Forum Italia](https://forum.italia.it/t/portale-consumi-arera-quale-spid-per-persona-giuridica-o-professionale/30989)
  (2022) ha avuto come risposta, dalla configurazione del portale, SPID di tipo 2 o 4: nessuno riferisce di esserci entrato;
- granularità di riferimento (stesso allegato, tabella 1): quartoraria per i misuratori oltre 55 kW non 2G, solo da scaricare; giornaliera per i 2G
  fino a 55 kW; mensile per gli 1G; almeno CSV; fino a 36 mesi. Immissione citata, senza dettagli; reattiva non citata.

Realizzato: accesso assistito e raccolta dei file che l'utente scarica con i pulsanti della pagina; se il file ha il formato di
una curva riconosciuta si archivia, altrimenti si può scaricare. **Predisposto e DA VERIFICARE**: riconoscimento dell'area
privata, scarico automatico, formato del CSV.

## Produzione degli impianti

Il punto `IMP<id>` nasce da `energia_impianti`; si carica a mano (elenco data e ora). La fonte automatica sarà Ento (ufficio,
23/12/2026): il percorso di lettura e salvataggio è pronto (`common/energia/letture.py`, progetto dei collegamenti), mancano le API.
