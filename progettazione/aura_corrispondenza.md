# Corrispondenza dei contratti e protocollo

23/12/2026. Procedimento → Corrispondenza ricostruisce gli scambi di un contratto da due fonti: i documenti nelle cartelle e, se collegato, il
protocollo informatico.

## Dalle cartelle

Il worker, ogni `CORRISPONDENZA_MINUTI` (10; 0 = spento), legge i testi già estratti per la ricerca nei documenti (`testi_documenti`) e le e-mail `.eml` e
`.msg`, comprese le buste PEC. Per ognuno `common/corrispondenza/riconosci.py` ricava verso, data (con la fonte: protocollo, testo, nome del file, data del
file), numero, oggetto, corrispondente e protocolli citati. Copie dello stesso scambio (Word, PDF, firmato) fanno una riga sola. Quello che non si capisce
resta vuoto e la riga è «da verificare». Le correzioni a mano restano anche quando il documento si rilegge.

«In risposta a» si scrive solo se il protocollo citato corrisponde a una sola lettera precedente dello stesso contratto.

## Dal protocollo

`common/protocollo/maggioli.py` parla con il web service SOAP «Protocollo Iride compatibile» di Maggioli (J-Iride / Sicr@Web). **Sola lettura**: le
operazioni ammesse sono un elenco chiuso (`SOLO_LETTURA`), le altre sono rifiutate prima di partire.

- Un numero trovato nei documenti si cerca nel protocollo; la registrazione si accetta solo se data e verso o corrispondente concordano, altrimenti
  «dati diversi».
- Una volta al giorno si cercano le registrazioni con la partita IVA dell'operatore: finiscono in **Da collegare**, mai da sole in un contratto.
- Si salvano i metadati, mai gli allegati, che si scaricano al momento.

**Non provato sul servizio vero.** Mancano: conferma del prodotto installato, indirizzo WSDL, utente e ruolo di sola lettura, CID. La prova è in Archivi →
Server MCP → Protocollo; l'interruttore si accende solo dopo una prova riuscita.

## Riservatezza

Il protocollo contiene pratiche di cittadini e dipendenti.

- La corrispondenza la vede chi vede il contratto: Admin, Amministrativi, RUP e suo assistente. Gli altri nulla.
- La ricerca per numero è di tutti quelli che hanno la scheda Protocollo (decisione del 24/12/2026); ogni ricerca va nell'audit. AURA si collega con
  **una sola utenza**: i permessi per unità operativa del protocollo valgono per quella, non per la persona che cerca. Va chiesta un'utenza
  limitata alle unità operative dell'ufficio.
- Il server MCP non dà mai oggetto o nomi di una registrazione che non sia in un contratto: dice solo se il numero esiste e se la data concorda.
- Le registrazioni riservate restano senza oggetto né allegati. Il CID è cifrato e non si rilegge.

## Server MCP `mcp-protocollo`

Sei strumenti: `cerca_corrispondenza`, `cronologia_contratto`, `scheda_protocollo`, `verifica_protocollo`, `lettere_senza_risposta`,
`stato_protocollo`. Nessuna porta sull'host. Come per gli altri server MCP, **chi usa l'assistente legge la corrispondenza di tutti i contratti**, anche
fuori dai propri: accettato il 24/12/2026, la voce nasce attiva.

## Prove

`common/tests/test_corrispondenza.py`, `mcp-protocollo/tests/test_servizio.py`, `worker/tests/test_corrispondenza_worker.py`,
`api/tests/test_procedimento_api.py`; web service finto in `common/tests/protocollo_finto.py`.
