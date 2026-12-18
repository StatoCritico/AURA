# Scheda singola: caselle riquadrate e modifica diretta (18/12/2026)

Richiesta: «in tutte le schede singole le caselle di testo vanno riquadrate con linea sottile (le etichette invece
vanno senza riquadro come adesso, ma allineate a destra), le caselle devono essere modificabili anche direttamente
nella scheda, cliccandoci dentro, non solo con la matita.»

## Dove sono le schede singole

| Scheda singola | Componente | Prima |
|---|---|---|
| Patrimonio (Ambiti, Comuni, Sedi, Padiglioni, Catasto, Visure) | `frontend/src/lib/ui/patrimonio/scheda_singola.dart` (`SchedaSingola`) | caselle con l'etichetta dentro, modifiche raccolte e pulsante **Salva** |
| Ogni `TabellaScheda` (Contratti → Diretti/Accordi quadro, Operatori, RUP, tabelle di riferimento, ordini di lavoro, ruoli…) | `SchedaCampi`, prima in `comune/tabella_scheda.dart` | testo senza riquadro e **matita** che apriva una finestra |
| Contratti → scheda di un contratto, sotto-scheda «Dati» | `contratti/scheda_contratto.dart` usa `SchedaCampi` | come sopra |

## Cosa è fatto

- Nuovo file comune **`frontend/src/lib/ui/comune/campi_scheda.dart`**:
  - `RigaCampoScheda`: etichetta senza riquadro, **allineata a destra** in una colonna di 170 px (va a capo se
    lunga; il commento della colonna del database, se c'è, come suggerimento), poi la casella;
  - `decorazioneCasella`: bordo **1 px** `colorScheme.outline`, angoli 4 px (come gli altri campi di AURA), compatta
    (`isDense`, 10 px di margine interno); con il fuoco 2 px del colore primario (si vede bene dove si è);
    **sola lettura**: bordo `outlineVariant` (più tenue) e fondo grigio chiaro;
  - `CasellaScheda` (testo, numeri, importi, date, testo lungo): sempre un campo vero, quindi **il clic mette subito
    il cursore nel punto cliccato**. **Invio** o l'**uscita dal campo** (clic altrove, Tab) salvano quel solo campo;
    **Esc** rimette il valore di prima; nel testo lungo Invio va a capo e salvano Ctrl+Invio o l'uscita.
    Durante il salvataggio una rotellina nella casella; **l'errore del server va sotto la casella** (rosso) e il
    testo torna com'era. Le date hanno anche il calendario a destra (la data scelta si salva subito);
  - `SceltaScheda` (elenchi e sì/no): menu nella casella, si salva appena scelto; con un errore torna il valore di
    prima e il messaggio va sotto;
  - `SchedaCampi` (spostata qui da `tabella_scheda.dart`, che la riesporta: chi la importava da lì non cambia).
- **Patrimonio** (`SchedaSingola`): stesse caselle; ogni campo si salva da solo con la **stessa chiamata di prima**
  (`PUT /api/v1/patrimonio/<tabella>/<id>`, che l'API tratta come PATCH) con il solo campo cambiato e il testo così
  come scritto: controlli e conversioni restano quelli del server (`common/patrimonio/tabelle.py: converti`). I
  riferimenti (sede, comune…) restano il menu con ricerca e si salvano alla scelta. Dopo il salvataggio la riga si
  aggiorna con quella restituita dal server **senza ricaricare** la scheda: scorrimento e riga aperta restano. Le
  date si vedono gg/mm/aaaa (il server le accetta in entrambi i formati). Il pulsante **Salva** non c'è più.
- **TabellaScheda**: la scheda chiama `onSalvaCampo` come la modifica in tabella e aggiorna la riga nell'elenco
  (precedente/successiva, ordinamento e selezione restano); l'errore torna alla casella invece del solo avviso in
  basso. **La matita è tolta**: con la modifica diretta era un secondo modo per fare la stessa cosa (le finestre per
  il testo lungo e le scelte restano per la modifica nella griglia).
- **Contratto → Dati**: l'errore di `PUT` del contratto non è più intercettato dalla scheda (prima diventava un avviso
  in basso e la scheda non lo sapeva): ora va sotto la casella.
- **Sola lettura**: colonne non modificabili (`modificabile: false`, `sola_lettura` del Patrimonio: campi calcolati,
  colonne di sistema e di Bitrix24), `onSalvaCampo` nullo e permesso **«Mostra»** (`soloConsultazione`): caselle grigie,
  si possono selezionare e copiare ma non cambiare; nessuna chiamata parte.
- **Accessibilità**: ogni casella è un nodo a sé con l'etichetta della riga (`Semantics(container: true, label: …)`;
  senza `container` le caselle vicine si fondevano in un solo nodo, «Codice\nNome»); l'etichetta visibile è esclusa per
  non leggerla due volte; Tab passa da una casella all'altra nell'ordine della scheda (`FocusTraversalGroup`);
  i colori sono quelli del tema (testo `onSurface`, bordo `outline` ≥ 3:1 sul fondo).
- Guida (`guida.dart`, «Elenco e scheda»): una riga su come si modifica nella scheda.

## Test

- Nuovo `frontend/src/test/scheda_singola_test.dart` (11 prove): bordo 1 px, etichetta allineata a destra e a
  sinistra della casella, sola lettura con fondo, niente matita; clic → fuoco nella casella; Invio salva il solo
  campo con il valore convertito (`1.234,50` → `1234.5`); Tab salva; Esc annulla senza chiamate; errore sotto la
  casella e valore di prima; scelta salvata alla selezione; «Mostra» tutto in sola lettura; Tab tra le caselle;
  `TabellaScheda`: dopo il salvataggio stessa riga e stessa posizione («2 / 2»); Patrimonio: `PUT
  /api/v1/patrimonio/ambiti/1` con `{"nome": …}` e nessuna rilettura, errore 422 sotto la casella, «Mostra» senza `PUT`.
- `flutter test` tutta la suite: 191 prove passate. `flutter analyze`: nessun errore o avviso nuovo (solo le
  informazioni sulle importazioni di `material.dart` già presenti in tutti i file).

## Cosa resta / domande aperte

- Altre finestre con «scheda» (es. la finestra di modifica del RUP in `rup.dart`, le finestre delle anagrafiche)
  non sono schede singole con precedente/successiva e non sono state toccate.
- Il titolo della scheda del Patrimonio (es. «H01 – Ospedale») e l'elenco «da aprire» non si aggiornano subito se si
  cambia il campo che li compone: si aggiornano alla prossima apertura.

## Per il CHANGELOG

```markdown
## 18/12/2026 – Scheda singola: caselle riquadrate e modifica con un clic

- **Tutte le schede singole** (Patrimonio, Contratti e ogni elenco con «Scheda singola»): ogni valore è in una
  casella con bordo sottile; le etichette, senza riquadro, sono allineate a destra accanto alla casella; le caselle
  in sola lettura (permesso «Mostra», campi calcolati, di sistema o di Bitrix24) sono grigie.
- **Modifica diretta**: un clic nella casella e si scrive; Invio o il passaggio a un altro campo salvano quel campo
  (stessa chiamata e stessi controlli di prima), Esc annulla; l'errore compare sotto la casella e il valore torna
  com'era. Elenchi e sì/no si salvano appena scelti; le date anche con il calendario. Tolta la matita della scheda
  e, nel Patrimonio, il pulsante Salva. Salvando restano riga aperta, precedente/successiva e scorrimento.
- Nuovo componente comune `frontend/src/lib/ui/comune/campi_scheda.dart`. Nessuna migrazione.
```

## Per il file di aggiornamento

Nessuna migrazione, nessun cambio al file `.env`. Cambia solo l'immagine del **frontend**. Prove nel browser dopo
l'aggiornamento (svuota la cache con Ctrl+F5 la prima volta).

**P.1 Patrimonio → Sedi → Scheda singola: aspetto**
- **Dove:** Patrimonio → Sedi; doppio clic su una sede (o selezionala e premi «Scheda singola»).
- **Azione:** guarda i campi.
- **Esito giusto:** ogni valore è in una casella con bordo grigio sottile; le etichette sono a sinistra, senza
  riquadro, allineate a destra vicino alla casella; i campi che non si cambiano (es. ID, date di creazione,
  campi di Bitrix24) hanno il fondo grigio; in alto non c'è più il pulsante «Salva».
- **Se va male:** etichette dentro le caselle o pulsante «Salva» presente: la pagina è quella vecchia; premi Ctrl+F5.
  Se resta, mandami una schermata.

**P.2 Patrimonio → Sedi → Scheda singola: modifica e Invio**
- **Azione:** fai clic dentro un campo di testo modificabile (es. Note o Denominazione), aggiungi una parola, premi
  **Invio**.
- **Esito giusto:** per un attimo una rotellina nella casella, poi il valore resta quello nuovo; la pagina non si
  ricarica e resta allo stesso punto. Torna all'Elenco: la riga ha il valore nuovo (dopo l'aggiornamento della
  tabella). Rimetti il valore di prima allo stesso modo.
- **Se va male:** messaggio rosso sotto la casella: copialo e mandamelo (è l'errore del server; il valore torna
  quello di prima).

**P.3 Esc e uscita dal campo**
- **Azione:** clic in un campo, scrivi qualcosa, premi **Esc**. Poi clic in un altro campo, cambia il testo e fai
  clic fuori (o premi Tab).
- **Esito giusto:** con Esc torna il valore di prima e non si salva nulla; con il clic fuori (o Tab) si salva.
- **Se va male:** mandami quale dei due non va.

**P.4 Errore sotto la casella**
- **Azione:** in una data scrivi `31/02/2026` e premi Invio (o in un numero scrivi delle lettere).
- **Esito giusto:** sotto la casella compare in rosso il messaggio («… non è una data (gg/mm/aaaa)» o simile) e
  nella casella torna il valore di prima.
- **Se va male:** se il valore sbagliato resta o non compare nessun messaggio, mandami una schermata.

**P.5 Elenchi e riferimenti**
- **Azione:** in un campo a scelta (es. un elenco di valori o sì/no) scegli un altro valore; in un riferimento (es.
  Comune) scrivi parte del nome e scegli dall'elenco.
- **Esito giusto:** il valore si salva appena scelto, senza altri pulsanti. Rimetti quello di prima.

**P.6 Contratti → scheda singola di un contratto**
- **Dove:** Contratti → Diretti (o Accordi quadro); doppio clic su un contratto; sotto-scheda «Dati».
- **Azione:** controlla l'aspetto come in P.1; poi clic in un campo modificabile (es. Titolo o Note), cambia,
  premi Invio; usa le frecce «Precedente» / «Successiva» in alto.
- **Esito giusto:** caselle riquadrate, etichette allineate a destra, nessuna matita; il campo si salva, il
  numero «n / totale» in alto non cambia, le frecce portano alla riga prima e dopo come prima.
- **Se va male:** se compare un messaggio rosso sotto la casella, mandamelo.

**P.7 Utente con solo «Mostra»**
- **Dove:** entra con un utente che ha «Mostra» (non «Usa») su Patrimonio e su Contratti.
- **Azione:** apri la scheda singola di una sede e di un contratto; fai clic in una casella e prova a scrivere.
- **Esito giusto:** tutte le caselle grigie; il clic non permette di scrivere (si può solo selezionare e copiare);
  nessun salvataggio.
- **Se va male:** se riesci a scrivere o compare un errore di permesso, fermati e mandami una schermata.
