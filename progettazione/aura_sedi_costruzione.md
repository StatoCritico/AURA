# Sedi e padiglioni in costruzione (26/12/2026, padiglioni e promemoria 30/12/2026)

Richiesta dell'utente (26/12/2026): segnare una sede come in costruzione; resta abilitata a tutte le funzioni in tutte le pagine, ma non entra nelle
rendicontazioni (amministrazione trasparente, Regione, documento del SGSA…).

## Dati
- Migrazione **0231**: `sedi.in_costruzione` (predefinito 0) e `sedi.fine_lavori_prevista` (data, facoltativa, solo informativa: alla data il segno non si
  toglie da solo). Le colonne sono facoltative e *differite* nel modello: senza la migrazione nessuna sede è in costruzione e tutto funziona come prima.
- **Non insieme a «Dismessa»**: lo rifiutano l'API (409) e il vincolo `ck_sedi_costruzione`. Una casella vuota vale «no».
- Mettere o togliere il segno lascia una riga nel registro delle attività (`sedi`, `IN_COSTRUZIONE` / `FINE_COSTRUZIONE`). Tolto il segno, la sede entra nelle
  rendicontazioni **da quel momento**: quelle dell'anno prima non si ricalcolano, un documento di strategia firmato resta com'era.

## Padiglioni (0232, decisione dell'utente: «anche il padiglione potrebbe essere un cantiere»)
- `padiglioni.in_costruzione` e `padiglioni.fine_lavori_prevista`, colonne facoltative come quelle della sede. Il padiglione in costruzione si usa
  ovunque; restano fuori dalle rendicontazioni lui e ciò che ha il suo `padiglione_id` (contatori e i loro POD, impianti e produzioni, APE,
  diagnosi, interventi, emissioni, strutture antincendio con squadre, lotti e interventi, attività). La sede resta dentro con il resto.
- **Quello che è solo per la sede non si scompone**, il valore resta intero: superfici e posti letto della sede (soglie di APE e diagnosi, documento
  SGSA), catasto e censimento MEF, contratti di affitto, piani di emergenza, abbinamento con SISEPS: quelle tabelle non hanno il padiglione.
- Con tutta la sede in costruzione i suoi padiglioni non si contano a parte.

## Regola unica
`common/patrimonio/in_costruzione.py`: `esclusioni(sessione)` → `tiene(sede_id, padiglione_id)` / `filtra(righe)` (che legge `padiglione_id` dalla riga, se
c'è) e `come_dict()` per il conto; `condizione(sessione, sede, padiglione)` in SQL; `rendicontabile(sede, padiglione)` su oggetti già letti. L'esclusione vale per tutto ciò che è legato alla sede (padiglioni, impianti e le loro produzioni, contatori, POD,
contratti di affitto, strutture antincendio con lotti, interventi e incarichi). Le righe senza sede restano.
Ogni rendicontazione che esclude sedi risponde anche `in_costruzione: {numero, codici, sedi, padiglioni, testo}` e la pagina lo mostra («1 sede e 2 padiglioni in costruzione esclusi: …»);
nei file e nei documenti ufficiali non se ne parla. `GET /api/v1/patrimonio/in-costruzione` dà l'elenco di sedi e padiglioni e la tabella qui sotto.

## Uscite di AURA
Chi aggiunge un'uscita la decide qui, in `RENDICONTAZIONI` e in `common/tests/test_sedi_costruzione.py` (il test fallisce finché manca).

| Uscita | Sedi in costruzione | Perché | Dove |
|---|---|---|---|
| Patrimonio – censimento MEF: confronto delle sedi | esclusa | il censimento annuale riguarda gli immobili in uso; la sede abbinata non si completa e non si segnala | `common.archivi.mef:confronta_sedi` |
| Patrimonio – censimento MEF: confronto del catasto | esclusa | come sopra, per le unità | `common.archivi.mef:confronta_catasto` |
| Affitti – canoni per Amministrazione trasparente (art. 30) | esclusa | dati degli immobili pubblicati sul sito | `common.affitti.analisi:trasparenza` |
| Energia – ARERA, dati annuali di produzione | esclusa | comunicazione annuale ad ARERA | `common.energia.arera:produzioni` |
| Energia – ARERA, potenza e soglia di esonero | esclusa | stessa base dei dati comunicati | `common.energia.arera:riepilogo` |
| Energia – CER, riepilogo di POD e potenze | esclusa | riepilogo delle configurazioni per il GSE | `common.energia.cer:riepilogo` |
| Energia – copertura APE e diagnosi | esclusa | l'obbligo comincia con l'uso dell'edificio (stesso calcolo per la chat e per mcp-energia) | `common.energia.edifici:copertura` |
| Energia – risparmi degli interventi | esclusa | risparmi dichiarati per gli edifici in uso | `common.energia.interventi:riepilogo` |
| Energia – elenco delle agevolazioni (accise e IVA) | esclusa | elenco per fornitori e Agenzia delle dogane | `api.src.routers.energia_forniture:agevolazioni` |
| Prev. incendi – documento di strategia (SGSA), segnaposto, tabelle e controlli | esclusa | strutture, squadre, piani, lotti, interventi, incarichi e attività della sede; un'edizione firmata resta com'era | `common.prevenzione_incendi.documento:carica` |
| Prev. incendi – fabbisogno e confronto con le stime comunicate | esclusa | stesse somme del documento | `common.prevenzione_incendi.fabbisogno:leggi` |
| Prev. incendi – riepilogo delle squadre | esclusa | stessi totali del documento | `api.src.routers.prevenzione_sgsa:squadre` |
| Prev. incendi – controllo dei piani di emergenza | esclusa | stesso elenco di sedi del documento | `api.src.routers.prevenzione_sgsa:piani` |
| Manutenzione – riepilogo delle emissioni (AUA) | esclusa | base delle domande e comunicazioni per l'AUA | `common.manutenzione.emissioni:riepilogo` |
| SISEPS – proposte automatiche di abbinamento | esclusa | SISEPS descrive strutture attive; l'abbinamento a mano resta possibile | `common.siseps.abbinamento:proposte` |
| SISEPS – posti letto e degenze | inclusa | dati che arrivano da fuori, AURA non li comunica | `common.siseps.strumenti:posti_letto` |
| Contratti – pubblicazione per CIG e obblighi di trasparenza | inclusa | l'obbligo nasce dal contratto (art. 28 D.Lgs. 36/2023), non dalla sede: anche i lavori di un cantiere si pubblicano | `common.trasparenza_sito.confronto` |
| Affitti – quadro, scadenze, morosità, ISTAT, rendimento, indagini | inclusa | pagine di lavoro interne | `common.affitti.analisi:quadro` |
| Energia – moduli di adesione alle convenzioni | inclusa | è un ordine di fornitura, non una rendicontazione: anche un cantiere ha bisogno del contatore; i punti li sceglie l'utente | `api.src.routers.energia_forniture:compila` |
| Energia – convenzioni GSE, conto termico, CAR | inclusa | registri di lavoro: nessun dato composto da AURA | `common.energia.gse:scheda_sede` |
| Energia – Rendicontazioni (Regione) | non pertinente | registro di scadenze e invii senza contenuto; la pagina ricorda le sedi da lasciare fuori | `common.energia.rendicontazioni:prepara` |
| Patrimonio – Rendicontazioni | non pertinente | pagina ancora in arrivo; mostra le sedi da lasciare fuori | `frontend:RendicontazioniPatrimonio` |
| Prev. incendi – finanziamenti, spese e formazione | inclusa | conti interni: togliere un intervento darebbe un residuo sbagliato | `common.prevenzione_incendi.sgsa:impegni` |
| Prev. incendi – scadenze ed e-mail del lunedì | inclusa | promemoria interni: gli adempimenti di un cantiere sono veri | `common.prevenzione_incendi.attivita:scadenze` |
| Manutenzione – scadenze, stato e fascicolo della sede | inclusa | adempimenti veri; il fascicolo si crea per una sede scelta dall'utente | `common.manutenzione.fascicolo:raccogli` |
| Manutenzione – registri F-gas, CRITER, scarichi, autorizzazioni | inclusa | righe scritte dall'utente impianto per impianto: AURA non compone dichiarazioni | `common.manutenzione.registri` |
| Manutenzione – registro degli eventi di legionella | inclusa | obbligo sanitario della singola sede, scelta dall'utente | `common.manutenzione.registro_eventi:foglio` |
| OpenGA e altre fonti esterne | non pertinente | dati in arrivo; le «sedi» sono i tribunali | `common.fonti_esterne.openga` |
| Relazioni (RPCT, PIAO, performance) | non pertinente | non usano le sedi | `api.src.routers.relazioni` |

Le esportazioni delle griglie («Scarica») sono copie di lavoro: hanno tutte le sedi e la colonna «In costruzione».

## Pagine di lavoro
Nessun filtro toglie la sede. Si riconosce da:
- «(in costruzione)» dopo il nome nelle scelte delle sedi (il nome si riconosce con e senza, nelle importazioni);
- filtro Tutte / In uso / In costruzione in Patrimonio → Sedi e nella pagina degli edifici con la mappa;
- scheda sintetica, scheda della sede, albero dell'adeguamento, elenchi delle scadenze;
- mappa: contorno arancione tratteggiato e casella «Sedi in costruzione» fra i livelli.
Chat e server MCP leggono i due campi; lo strumento `sede` aggiunge una nota sul significato.
Un testo del documento di strategia che nomina una sede in costruzione dà un avviso nei controlli prima della firma: i testi li scrive l'ufficio.

## Fine lavori passata: avviso al RUP (30/12/2026)
`common/patrimonio/cantieri.py`, `GET /api/v1/patrimonio/cantieri/scadenze` e `POST …/visti`, finestra `ui/patrimonio/cantieri_scaduti.dart` all'apertura di AURA
(dopo quella delle sigle, se c'è).
- **Quando** (decisioni del 31/12/2026): 1, 2 e 3 giorni dopo la data, poi ogni 30 contati dalla data (30, 60, 90…). Se quel giorno il RUP non apre AURA, alla prima
  apertura successiva compare **un avviso solo con l'elenco cumulato**: tutti i suoi cantieri scaduti e, per ognuno, i giorni saltati (`arretrati`); mai due volte nello stesso giorno. Con una data nuova si ricomincia. `cantieri_avvisi` (0232) ricorda, per utente e
  cantiere, l'ultimo giorno in cui è comparso; senza la tabella l'avviso non compare.
- **A chi**: sempre al **RUP dei lavori** (`contratti.rup_email` dei contratti di categoria L collegati). Sede: ordini di lavoro, modelli BIM, interventi e incarichi
  antincendio, nuovi impianti. Padiglione: prima i lavori collegati a lui, altrimenti quelli della sua sede. Se non se ne
  ricava uno, o il RUP non è attivo o non ha un utente di AURA, ad Amministrativi e Admin, con «Nessun contratto di lavori collegato dice chi è il RUP».
- **Che cosa si può fare**: «Vai a scheda», «Aggiorna la data», «Chiudi il cantiere» (procedura guidata con il cantiere già scelto). Gli ultimi due solo con il
  permesso di modifica su Sedi o Padiglioni.
- **Chiusura con dati mancanti**: la procedura li elenca e avvisa, decide l'utente. Vale per sedi e padiglioni.

## Ambiti da 1 a 99 e codici delle sedi (0233, 30/12/2026)
Codice della sede = numero dell'ambito + 3 caratteri: `1ABC` (ambiti 1-9), `12ABC` (10-99). I codici di oggi non cambiano.
- `common/patrimonio/codici_sede.py` è l'unico punto che lo dice: l'ambito è `codice[:-3]`, mai il primo carattere (`12AB` è l'ambito 1, `12ABC` il 12).
  Padiglione: codice della sede + 3 caratteri. Asset: codice della sede + `_YYY0000`. Sede di ambito: `1XXX`, `12XXX`.
- Nelle cartelle, nei file e nei riferimenti di altre fonti un codice vale solo se è di una sede che c'è: un codice a 5 caratteri di un ambito che non esiste non si
  riconosce. «1 2ABC» è la sede `2ABC` con un numero davanti, non `12ABC`.
- La 0233 allarga vincoli e trigger, cercando i vincoli da ciò che dicono. I trigger si tolgono solo per nome: se in un'installazione ne resta uno vecchio con un altro
  nome, il controllo in fondo lo elenca.
- Gli elenchi ordinati per codice restano in ordine alfabetico: `10ABC` viene prima di `2ABC`.
- BIM → Codici: i formati li scrive l'ente; con ambiti da 10 il segmento «Ambito» va portato a 2 cifre (l'esempio lo è già).
