# Computo dal modello IFC, dalla pianta e in Chat AI (31/12/2026)

I computi in preparazione (`contab_bozze`, `aura_contabilita.md`) possono prendere le quantità da un modello IFC, seguire una pianta DXF che cambia e
farsi interrogare e correggere, con conferma, dalla Chat AI. Regola comune: i numeri vengono dai dati; ciò che manca si dice.

## Origine delle misure

Una riga di misura può avere `origine`, che si conserva a ogni salvataggio e nelle copie:

- IFC: `{tipo: "ifc", versione, guid, regola, gruppo?, elementi?, scritto}`. In una riga raggruppata `guid` è il primo elemento ed `elementi` li ha tutti,
  ognuno con la sua quantità;
- DXF: `{tipo: "dxf", pianta, chiave, lavoro, scritto}`.

`scritto` sono i valori messi da AURA: se quelli della riga sono diversi, la riga è stata corretta a mano. «12,50» e «12.5» sono uguali.

`common/contabilita/computo_origini.py` è l'unica meccanica di aggiornamento, per le due origini (`confronta`). Mette a fronte le righe del computo e
quelle che la fonte nuova produrrebbe:

| Caso | Che cosa succede |
|---|---|
| valore diverso, riga non toccata | cambia (una descrizione riscritta dall'utente resta) |
| riga corretta a mano | resta; se la fonte è cambiata si segnala e la voce diventa «Da verificare» |
| non c'è più nella fonte | si toglie; se era corretta a mano resta e si segnala |
| c'è ancora ma non si può misurare | resta il valore di prima, segnalato |
| nuova | si aggiunge dopo le righe dello stesso gruppo |
| tolta a mano in passato | non torna: si riconosce dalle chiavi già prodotte |

La risposta ha una `firma` del risultato: la conferma la rimanda e, se nel frattempo è cambiato qualcosa, l'API risponde 409. Il salvataggio controlla
anche `contab_bozze.versione`.

## Dal modello IFC (funzione 14)

- `computo_ifc.py` (puro), `routers/computi_ifc.py`, tabella `contab_computi_regole` (0278).
- Una **regola** è dell'ente: filtri di BIM → Esplora, voce, misura, raggruppamento (un rigo per elemento, piano o tipo). La voce si ritrova nel prezzario
  di ogni computo dal codice senza edizione (`voce_chiave`); se non c'è, la regola si ferma.
- **Quantità**: solo quelle scritte nel modello (Qto), dall'indice. Chi non ce l'ha, o ce l'ha nulla, negativa o con due valori diversi, si elenca con il
  motivo e non entra nel conto. La geometria serve solo a un avviso: una quantità oltre 20 volte le dimensioni dell'elemento di solito ha l'unità sbagliata.
- **Unità**: la grandezza viene dal nome standard della quantità (schema IFC in `common/bim/dati`) o la dichiara chi scrive la regola. Con il fattore, che può
  avere un'unità (m, kg/m³, m²/cad…), deve arrivare all'unità della voce: altrimenti la regola è bloccata. Voci a corpo, a ore, «mq × cm»: a mano.
- **Riga**: percentuale, quantità, fattore e scala stanno ognuno nella sua colonna, quindi il conto si legge. Quantità con tre decimali (sei sotto 0,1); se
  delle righe si arrotondano a 0,00 si avvisa e si propone di raggruppare.
- **Anteprima**: elementi presi, quantità, importo, elementi senza quantità, presi da due regole con la stessa voce (una detrazione sugli stessi elementi è
  voluta e non conta), copertura per classe. Una regola bloccata ferma l'applicazione: niente computi a metà.
- **Aggiorna** usa le regole come sono adesso; una regola eliminata si usa com'era quando si è applicata (`contab_bozze.dati.origini`); se è cambiato il
  raggruppamento la regola non si aggiorna, perché gli stessi elementi conterebbero due volte.
- **Avanti e indietro**: dalla riga o dalla voce al visualizzatore (`apriNelBim`); nel visualizzatore, con un elemento scelto, «Dove è misurato».
- **Permessi**: Contabilità → Computi e SAL («Mostra» legge, «Usa» scrive e scarica) e «Mostra» su BIM → Esplora o Visualizzatore per ogni lettura dei modelli.

Limiti: l'indice non dice se una quantità ha un'unità propria diversa da quella del progetto (rara); un modello senza sede non si apre nel visualizzatore.

## Dalla pianta DXF (funzione 17)

- `computo_pianta.py` (puro), `routers/computi_piante.py`, tabella `contab_computi_piante` (0279). La lettura resta quella di `planimetria.py`.
- Conservare la pianta è una **scelta** dell'utente, spenta in partenza: senza, il file non si conserva e le misure non hanno origine. Con la scelta il file
  va nell'archivio dell'app con impronta, unità, ruoli dei layer, altezze, lavori, correzioni e ciò che si è riconosciuto.
- **Chiave stabile**: piano e nome del locale (con un numero se si ripete); aperture e muri per tipo. In una pianta nuova la chiave passa a chi corrisponde:
  stesso nome e stesso posto, poi stesso nome, poi stesso posto (1 m per i locali, 0,6 m per aperture e muri, superficie almeno la metà). Se tutta la pianta
  è spostata nel disegno, lo spostamento si ricava dai locali riconosciuti per nome. Un titolo di piano dato da AURA («Pianta 2») non conta.
- **Confronto**: locali e aperture nuovi, tolti, cambiati, rinominati; layer nuovi da controllare o spariti; righe, quantità e importi delle voci. Si possono
  cambiare unità e ruoli dei layer e rileggere. Se il CAD ora dichiara un'altra unità, vale quella nuova.
- Dopo la conferma la pianta nuova si conserva come versione successiva. Una copia del computo segue la pianta per conto suo.
- «Non seguire più» toglie le piante dal computo, non le misure.

Limiti: una porta spostata di oltre 0,6 m è una porta tolta e una nuova (la quantità è giusta, la riga corretta a mano no: si segnala); due locali senza
nome scambiati di posto non si distinguono.

## In Chat AI (funzione 18)

- `computo_chat.py` (puro), `api/src/strumenti_chat_computo.py`, `POST /api/v1/chat-ai/computo`. Strumenti: elenco dei computi, voci (cercate, più pesanti, senza
  misure, righe di una voce), totali per categoria, confronto, SAL, voci del prezzario del computo, proposta di modifica. Li ha chi vede Computi e SAL.
- **Modifiche**: `computo_proponi` non scrive. Prepara una scheda con prima e dopo, calcolati da AURA; l'utente preme «Conferma». Una proposta per risposta.
  Si lavora sempre su una copia fatta dalla chat (`bozze_copia.copia`, segno `copia_chat` nei dati): il computo di partenza non cambia mai. Le modifiche dopo
  vanno nella stessa copia.
- **Controlli nel codice**, non solo nell'istruzione:
  - il codice deve esistere nel prezzario del computo; testo, unità e prezzo li rilegge l'API; lo strumento non ha un campo per prezzo o quantità e ne
    rifiuta uno in più;
  - ogni numero di una misura deve stare in un messaggio dell'utente, una formula com'è scritta. Non contano «voce 3», i codici, le date, i messaggi del modello;
  - per togliere o cambiare servono numero e codice della voce, che devono coincidere;
  - la proposta è firmata (HMAC con la chiave dell'API, un'ora, l'utente che l'ha chiesta) e vale solo sulla versione letta;
  - importi, quantità e percentuali della risposta si confrontano con i dati letti: il modello si corregge una volta, poi il numero si toglie e si avvisa.
- **Riservatezza**: la Chat AI funziona solo con il modello interno, quindi i computi non escono. I testi delle voci passano dal rilevatore delle istruzioni
  ostili: l'avviso compare sotto la risposta e nella scheda da confermare.

Limiti: il controllo dei numeri della risposta riconosce le forme con unità, euro, percentuale o decimali, non un numero intero senza unità.
