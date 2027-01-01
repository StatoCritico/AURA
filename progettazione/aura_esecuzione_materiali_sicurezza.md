# Esecuzione: materiali, criteri ambientali e sicurezza di cantiere (31/12/2026)

Due sottoschede di Procedimento → Esecuzione, permesso unico `procedimento.esecuzione`: «Mostra» legge, «Usa» scrive e scarica, solo sui contratti visibili all'utente.

| Parte | File |
|---|---|
| Regole pure | `common/esecuzione/materiali.py`, `sicurezza.py`, `documentazione.py` (documenti mancanti e scaduti) |
| Tabelle | `modelli_materiali.py` (0266), `modelli_sicurezza.py` (0267) |
| CAM | `common/esecuzione/dati/cam_edilizia.yaml` |
| Scadenze per il calendario | `common/esecuzione/scadenze.py` |
| API | `api/src/routers/esecuzione_materiali.py`, `esecuzione_sicurezza.py`, parti comuni in `api/src/esecuzione_documenti.py` |
| Pagine | `frontend/src/lib/ui/procedimento/esecuzione/materiali.dart`, `materiali_cam.dart`, `sicurezza.dart`, `documenti_comune.dart` |

I file caricati vanno nella cartella del contratto, fase 48, sottocartelle `Materiali`, `CAM` e `Sicurezza`. Il database ne conserva il percorso. Togliere un documento da AURA non cancella il file. Ogni salvataggio porta la `versione` letta: se è vecchia l'API risponde 409.

## Materiali

- Decisione: in esame, accettato, accettato con prescrizioni, rifiutato. Una decisione vuole chi e quando; il rifiuto e le prescrizioni vogliono il testo. Tornando «in esame» la decisione si cancella (resta nel registro delle operazioni).
- I certificati devono valere il giorno della posa. Dopo la posa una scadenza non conta più; prima, conta oggi e si avvisa se il certificato scade prima della posa prevista.
- Avvisi: posato senza accettazione, accettato dopo la posa, rifiutato ma con una data di posa, documento registrato senza file.
- La voce di computo si copia (codice, testo, computo e numero): se il computo cambia, il registro non cambia.

## Criteri ambientali minimi (CAM)

- L'archivio ha un'edizione per decreto. L'edizione del contratto si sceglie una volta e resta; cambiarla vuole il motivo e le verifiche dell'altra non si perdono. AURA propone quella in vigore all'avvio della procedura, ma decide l'utente: c'è un regime transitorio.
- Percentuale: criteri chiusi su criteri che contano, arrotondata per difetto. Chiuso vuol dire «non applicabile» con il motivo, oppure «si applica» e verificato con una prova (documento o indicazione di dove si trova). Se il documento di prova si toglie, il criterio si riapre.
- I criteri premianti contano solo se segnati come applicabili, cioè offerti in gara.
- `da_verificare: true` vuol dire che il testo del criterio non è stato letto nel decreto. Per confrontarlo: leggerlo, correggere titolo, verifica e prova, mettere `da_verificare: false`.
- Una `nota` «Valori letti una sola volta» segnala i numeri senza la seconda lettura di controllo. La nota si vede aprendo il criterio e nella tabella scaricata.
- Stato al 31/12/2026: edizione 2025, 87 criteri tutti letti (58 obbligatori, 29 premianti: progettazione 2.6, lavori 3.2, progettazione e lavori insieme 4.3); edizione 2022, 61 criteri, 48 letti e 13 no (2.2.1, 2.2.2, da 2.3.1 a 2.3.5.4, 3.2.2 letto in parte, 3.2.7, 3.2.8). Nell'edizione 2022 mancano i premianti 3.2.3-3.2.6, quelli dopo il 3.2.8 e il capitolo 4.
- Regime transitorio (art. 2 del D.M. 24/11/2025): le regole del 2022 valgono ancora se il progetto a base di gara è stato validato con quelle e il bando o l'invito esce entro tre mesi dalla validazione. Progetto esecutivo per i lavori, progetto di fattibilità per l'affidamento congiunto. AURA lo scrive accanto alla proposta ma non lo calcola.
- Edizione nuova: si aggiunge in `edizioni` con `dal`, si mette `al` alla precedente. I codici e le edizioni usate non si tolgono.

## Sicurezza di cantiere

Le regole contano le imprese esecutrici, cioè le previste o, se sono di più, quelle registrate. I lavoratori autonomi non contano. Una sola impresa registrata senza una previsione dà «non verificabile».

| Domanda | Regola | Riferimento (D.Lgs. 81/2008) |
|---|---|---|
| Notifica preliminare | più imprese, anche non insieme; oppure una sola con almeno 200 uomini-giorno | art. 99 c. 1 |
| CSP e CSE | più imprese esecutrici, anche non insieme. Se la seconda arriva dopo l'affidamento serve solo il CSE, che prepara il PSC | art. 90 c. 3, 4 e 5; art. 92 c. 2 |
| PSC | come i coordinatori | artt. 91 e 100 |

- Documenti di ogni impresa: idoneità tecnico-professionale e DURC per tutti; POS per chi ha lavoratori e lavora in cantiere (non l'autonomo, non l'affidataria che affida tutto). Il POS vuole la verifica del CSE quando il CSE serve. Un POS nuovo va verificato di nuovo.
- DURC: scadenza scritta, oppure 120 giorni dalla data.
- Patente a crediti: numero, punteggio, stato e data del controllo, oppure il motivo per cui non serve. Sotto 15 crediti, sospesa o revocata: impresa in rosso. AURA non si collega al portale dell'Ispettorato.
- Un'impresa con la data di fine passata resta in elenco ma i suoi documenti non si inseguono più.
- Notifica: i 13 contenuti dell'allegato XII, dal contratto dove il dato c'è. Quel che manca è scritto «DA SCRIVERE». Alla data di invio AURA ricorda le imprese: se poi ne entrano altre avvisa di aggiornarla.
- **Persone**: nessun dato dei singoli lavoratori. Di committente, responsabile dei lavori e coordinatori si conservano nome e indirizzo; il codice fiscale si scrive a mano nel documento.

## Scadenze per il calendario

`await scadenze(db, ente_id, contratti, oggi=None)` → elenco in ordine di data di `{contratto_id: int, data: date, tipo, titolo, dettaglio, scaduta: bool, scheda, documento_id}`. `tipo`: `certificato_materiale`, `durc`, `documento_impresa`. Chi chiama passa solo i contratti che l'utente può vedere.

## Norme: che cosa si è letto il 31/12/2026

| Punto | Fonte letta | Esito |
|---|---|---|
| CAM in vigore | circolare del Ministero dell'ambiente del 10/4/2026, in estratto | D.M. 24/11/2025 (G.U. 281 del 3/12/2025), dal 2/2/2026, al posto del D.M. 256/2022. Alcuni siti scrivono 1/2/2026 |
| Articoli e criteri del 2025 | testo del decreto e dell'allegato 1 pubblicato da ANIT | tutti i criteri letti attraverso uno strumento che li riassume, non parola per parola; soglie riviste con una seconda lettura, salvo quelle con la nota |
| Criteri del 2022 | allegato in Gazzetta (copia di bosettiegatti.eu), dal 2.3.5.5 al 3.2.2 | letti una volta con lo stesso strumento. Senza nota i valori uguali a quelli del 2025; con la nota gli altri |
| Modifica del 2024 | estratto della pagina del Ministero sul correttivo | cambia solo il vetro cellulare: dal 60% al 50% |
| Art. 99 e allegato XII | estratti dei risultati di ricerca | confermati i tre casi, i 200 uomini-giorno e il punto 12: codice fiscale o partita IVA e indicazione dei subappalti |
| Patente a crediti | pagina sulla circolare INL 1/2026 | confermati la soglia di 15 crediti e il D.L. 159/2025, convertito in L. 198/2025 |

Non riletti in rete: i criteri CAM del 2022 segnati `da_verificare`, il testo del D.M. 5/8/2024, l'art. 90 e l'art. 92, le esenzioni dalla patente (art. 27 c. 1 e 15), il completamento dei lavori sotto 15 crediti (c. 10), i 120 giorni del DURC, i destinatari della notifica, l'allegato II.14 del D.Lgs. 36/2023. Vanno confrontati prima di farci affidamento.

## Limiti

- L'archivio dei CAM riassume: eccezioni, tabelle complete e prove ammesse si leggono nel decreto.
- La regola sui coordinatori vale per i lavori pubblici: l'eccezione dei piccoli lavori privati non c'è.
