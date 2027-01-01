# AURA – Controlli di un computo e dati per la gara (31/12/2026)

Contabilità → Computi e SAL, pulsante «Controlli e gara» nella scheda di un file XPWE e di un computo in preparazione. Quattro funzioni:
controllo dei prezzi, passaggio a un altro prezzario, TOL per la revisione dei prezzi, categorie SOA con manodopera e sicurezza.

## Come è fatto
- File e bozza diventano lo stesso `DocumentoXpwe`: `api/src/computi_comune.py` (`computo`) legge l'uno o l'altra, i calcoli non sanno quale sia.
- Moduli puri in `common/contabilita/`: `verifica_prezzi.py`, `cambio_prezzario.py`, `classificazione.py` (meccanica comune di TOL e SOA), `tol_computo.py`,
  `categorie_soa.py`, `bozze_copia.py`. Rotte: `computi_verifiche.py` e `computi_tol.py`. Interfaccia: `ui/contabilita/computi_{controlli,prezzi,cambio,classifica,tol,soa}.dart`.
- Permesso: `contabilita.computi`. «Mostra» legge anche l'anteprima del cambio di prezzario; «Usa» conferma, crea e stampa. Conferme e bozze nuove solo sui contratti visibili
  all'utente, come in Procedimento (`computi_comune.computo(scrivi=True)`): le altre scritture di Contabilità non hanno questo limite.

## Controllo dei prezzi
- Stesso abbinamento del confronto fra edizioni (`prezzari_xpwe.esamina`): codice, poi `chiave`. Un articolo ha un solo esito, il più grave; la differenza di prezzo c'è ogni volta che l'unità è la stessa.
- Descrizione «molto diversa»: nel testo dell'altro sta meno della metà delle parole del più corto (`PAROLE_COMUNI`).
- **Ribasso già nei prezzi**: ogni prezzo è arrotondato al centesimo, quindi dà un intervallo di percentuali possibili. Se una sola percentuale spiega almeno il 90% degli articoli
  (almeno 5, senza la sicurezza) AURA lo dice, e l'effetto sul totale si conta sul prezzo ribassato. Non è una prova: un'edizione aumentata tutta della stessa percentuale dà lo stesso segno.
- Nuovo prezzo: voce segnata nella bozza, codice che comincia con NP, voce in un elenco «Nuovi prezzi» dell'ente, o con l'analisi nel file. Con analisi: nel file o in quell'elenco.

## Passaggio a un altro prezzario
- Il computo di partenza non cambia mai. Da sole passano solo le voci con stesso codice o stessa chiave, stessa unità, testo vicino e, con la chiave, stessa Regione.
  Le altre sono proposte da accettare; accettate, restano «da verificare». Una voce non trovata resta con il prezzo vecchio come nuovo prezzo (`NP.` davanti se il codice è del prezzario nuovo).
- Prima di scrivere la bozza si rifanno i conti: stessa quantità voce per voce e stesso totale dell'anteprima, altrimenti non si crea.
- «Vedi voce» diventa la quantità richiamata; una quantità del file diversa dalla somma delle misure ha la sua riga di differenza. WBS, date e prezzi 2-5 non passano.
- Voci con unità «%»: il prezzo cambia ma la quantità è un importo da ricalcolare, quindi sono sempre «da verificare».
- `bozze_copia.copia(dati)` è la copia di ogni bozza: nuovi identificativi di voci e righe, misure e `origine` intatte.

## TOL e categorie SOA
- `contab_classificazioni` (migrazione 0274): una riga per articolo o categoria del computo, con chi, quando e da dove veniva la proposta. L'articolo prevale sulla categoria.
  La chiave è un'impronta del codice (del testo, se manca), quindi le scelte seguono la bozza quando si archivia, si duplica o passa a un altro prezzario. Tolta = `valore` vuoto. 409 con `versione`.
- Proposte: stesso codice in altri computi dell'ente (due terzi d'accordo) → stesso capitolo (80%, almeno due voci) → parole fisse (`REGOLE`), prima nella descrizione e poi nel capitolo.
  Il modello interno solo se richiesto, solo per le voci rimaste, dichiarato riservato. Una proposta non entra in nessun conto finché non è confermata.
- **Pesi TOL**: importo della TOL / importo dei lavori, due decimali che sommano 100. I costi della sicurezza senza TOL restano fuori: divisi in proporzione non cambierebbero i pesi.
  Pesi di un SAL: le voci del SAL meno quelle del SAL prima, senza sicurezza. Serve che entrambi vengano da un file.
- «Usa in Revisione prezzi» apre la finestra della revisione già compilata; niente si salva finché l'utente non salva.
- **Prospetto SOA**: prevalente = importo più alto; scorporabile sopra il 10% o da 150.000 euro; le altre stanno nella prevalente. Sicurezza divisa in proporzione ai lavori, o a parte.
  Manodopera = importo × incidenza; le voci senza incidenza sono fuori dai totali e si elencano.
- «Porta in Nuovi affidamenti» crea una bozza con l'API che c'è già (`POST /contratti/proposte`): solo per chi è RUP e con il prospetto completo.

## Fonti (31/12/2026)
D.Lgs. 36/2023, art. 100, c. 4; allegato II.12, artt. 2 e 30; allegato II.2-bis, art. 4 e tabelle B e C: letti su testi coordinati non ufficiali. Allegato I.7, art. 40, e delibera ANAC 278/2026:
da un commento dell'associazione dei costruttori. Non letti: Gazzetta Ufficiale, art. 28 dell'allegato II.12, delibera originale.

## Limiti
- Le regole di parole sono pensate per lavori di edilizia e impianti; ponti, gallerie e ferrovie si scelgono quasi sempre a mano.
- Nessun controllo della dipendenza fra OG11 e OS3, OS28, OS30: solo un promemoria.
- La TOL 20 si propone per ogni voce di rifiuti: l'allegato la vuole solo per le TOL 4, 9, 10, 18 e 19. L'avviso c'è, la scelta è dell'utente.
