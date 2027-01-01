# Procedimento → Esecuzione

Ciò che succede fra la consegna e l'ultimazione dei lavori, contratto per contratto. Un solo permesso, `procedimento.esecuzione`, per tutte le sottoschede: «Mostra» legge, «Usa» scrive, scarica e prepara documenti; si scrive solo sui contratti che l'utente può modificare. Cronoprogramma, varianti, materiali e sicurezza hanno i loro documenti.

## Verbali e ordini

**Che cosa fa.** Tiene il registro di consegne (totale, parziale, in via d'urgenza), sospensioni (totale, parziale), riprese, proroghe concesse, ordini di servizio, ultimazione, constatazioni e altri verbali. Ogni riga ha tipo, numero progressivo per tipo e contratto, data, oggetto, motivo, riferimento, firmatari, testo, file firmato e, se c'è, la pagina del giornale dei lavori dello stesso giorno. Può riguardare tutto il contratto o un ordine di lavoro.

**Due strade.** «Registra un verbale»: il direttore dei lavori lo ha già fatto, si riportano i dati e si carica il file. «Compila in AURA»: AURA scrive il testo con i dati del contratto (gli stessi di «Nuovo atto», `common/contratti/precompilazione.py`) sulla carta intestata, in Word, ODT o PDF. Quello che manca resta fra doppie parentesi quadre, in giallo nel file da modificare. Il documento si firma fuori e si ricarica: AURA non firma. Il testo di partenza di ogni tipo si può cambiare per tutto l'ente.

**Stati.** Bozza → registrato → annullato. Solo i registrati contano nei termini. Un registrato non si modifica: si annulla con il motivo, resta in elenco e il suo numero non si riusa. Una bozza si elimina (eliminazione logica) e il numero torna libero.

**File.** Vanno nella cartella della fase dentro quella del contratto: 47 consegna, 53 sospensione e ripresa, 52 proroga, 48 ordini e altri verbali, 54 ultimazione. La cartella della fase si crea se manca, quella del contratto no. Un file nuovo non sovrascrive il vecchio. Si accettano PDF, p7m, Word, ODT e le immagini di una scansione, riconosciuti dal contenuto; le firme digitali trovate si mostrano, ma non sono obbligatorie perché molti verbali sono firmati a mano.

**Avvisi, mai blocchi.** Ripresa senza sospensione aperta, seconda consegna totale, date prima della consegna, dopo l'ultimazione o nel futuro, sospensioni oltre un quarto della durata o sei mesi complessivi (contati come 182 giorni), ultimazione oltre la scadenza con i giorni di ritardo (la penale resta fuori), termine scritto nel verbale diverso dal conto di AURA, file firmato mancante. Registrando servono però i dati senza cui il conto sarebbe sbagliato: i giorni di una proroga e il motivo di una sospensione.

Codice: `common/esecuzione/verbali.py` (tipi, testi, controlli), `modelli_verbali.py`, `api/src/routers/esecuzione_verbali.py`, `frontend/src/lib/ui/procedimento/esecuzione/verbali*.dart`. Tabelle `esec_verbali` ed `esec_verbali_testi` (migrazione 0260).

## Termini

`common/esecuzione/termini.py`, funzione `termini(db, ente_id, contratto_id) -> Termini`: il solo posto in cui si calcolano, usato anche da cronoprogramma, varianti, sicurezza e calendario.

    scadenza = consegna + durata + giorni di sospensione + giorni di proroga

- **Consegna**: il verbale di consegna totale; altrimenti l'ultimo parziale; altrimenti quello in via d'urgenza (con un avviso).
- **Durata**: `contratti.durata_giorni`, in giorni naturali e consecutivi. Se manca la pagina la chiede e la scrive nel contratto; se c'è si cambia solo dalla scheda del contratto.
- **Giorno iniziale**: quello della consegna non si conta, come già in «CRE e collaudo». Consegna l'1 gennaio e 100 giorni: scadenza l'11 aprile.
- **Sospensione totale**: dalla sua data a quella della ripresa; due sovrapposte si contano una volta, i giorni prima della consegna no. **Parziale**: non sposta il termine da sola, contano i giorni scritti nel verbale di ripresa.
- **Sospensione aperta**: non è nella scadenza; la pagina mostra anche dove cadrebbe riprendendo oggi, e su quella data conta i giorni che mancano.
- **Ordini di lavoro**: hanno termini propri, dai loro verbali e dalla durata scritta nella consegna. Non toccano quelli del contratto.
- **Dove manca un verbale** si usano le date di `procedimento_dati` (scheda «CRE e collaudo»), e la pagina lo dice.

La scheda «CRE e collaudo» continua a leggere `procedimento_dati`. Quando i verbali dicono altro, un riquadro mostra valore attuale e proposto, campo per campo: scrive solo l'utente, e solo se i valori sono ancora quelli che ha visto. Serve «Usa» anche su «CRE e collaudo».

Un dato che non c'è resta vuoto con un avviso: nessuna data si deduce.

### Norme

Lette il 31/12/2026 su siti che riportano il testo coordinato (non su Normattiva): D.Lgs. 36/2023, art. 121 (sospensione, proroga, decorrenza del termine, ultimazione); allegato II.14, art. 1, comma 2 (compiti del direttore dei lavori), art. 3 (consegna), art. 8 (sospensione e ripresa). Per i contratti del codice precedente si citano D.Lgs. 50/2016, art. 107, e D.M. 49/2018, art. 5: non riletti. Nel testo dell'art. 8 non c'è una formula per i giorni di una sospensione parziale: per questo li scrive l'utente.

## Calendario

AURA-Home → «Scadenze nel calendario»: un file `.ics` da aprire con il proprio calendario. `common/calendario.py` scrive il formato (RFC 5545) e trasforma in eventi le scadenze che le pagine e le e-mail del lunedì calcolano già; `api/src/routers/calendario.py` controlla i permessi.

| Area | Da dove | Permesso «Usa» |
|---|---|---|
| Contratti | fine e termine per l'opzione dei contratti non chiusi | Contratti |
| Lavori in corso | `termini`: scadenza dei lavori, giorno in cui una sospensione aperta supera il limite | Procedimento → Esecuzione |
| Affitti | `common/affitti/analisi.scadenze` | Affitti → Scadenze e la scheda di ogni riga |
| Prevenzione incendi | attività, strutture, scadenze di legge | Scadenze, Adeguamento, Riferimenti |
| Manutenzione | `common/manutenzione/stato.elenco` | la scheda di ogni registro |
| Fatture da pagare | scadenzario delle fatture | Contabilità → Fatture |

- È un'esportazione, quindi vale la regola di tutte: con «Mostra» l'area si vede nell'elenco ma non si scarica; senza permesso non compare.
- Eventi di un giorno intero, promemoria a scelta alle 9, collegamento alla pagina di AURA (se l'ente ha un indirizzo configurato, altrimenti il nome della pagina).
- Ogni evento ha sempre lo stesso UID: riaprendo un file nuovo la maggior parte dei calendari sposta la data invece di aggiungere un doppione. Aggiornamento ISTAT e imposta di registro tornano ogni anno: l'anno è nell'UID.
- Una scadenza superata o annullata in AURA non sparisce dal calendario: il file non contiene cancellazioni.
- Nessun indirizzo da sottoscrivere: vorrebbe un codice segreto nell'indirizzo, che darebbe quei dati a chiunque lo riceva.
