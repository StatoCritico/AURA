# Voce «Procedimento»

23/12/2026. Un contratto alla volta: che cosa è stato fatto, che cosa manca, chi ci lavora, quanto costa. Sta nel menu fra Atti e Manutenzione.

| Scheda | Che cosa mostra | Permesso di partenza |
|---|---|---|
| Quadro economico | il quadro prima dell'appalto e le sue versioni | Contratti → Contratti |
| Fasi | tabella delle fasi v06 con i flag; scelta una fase, il suo contenuto | Contratti → Contratti |
| Attività | atti, lettere, documenti e date in sequenza, per data o per fase, con le fasi saltate | Contratti → Contratti |
| Corrispondenza | lettere in ingresso e in uscita (`aura_corrispondenza.md`) | Atti → I miei atti |
| Protocollo | stato del collegamento, ricerca di un numero, strumenti MCP | Atti → I miei atti |
| Riepilogo | fatture classificate, limiti, avanzamento (la stessa scheda di Contabilità) | Contratti → Contratti |
| CRE e collaudo | certificato dovuto, termine, controlli, redazione | Contratti → Contratti |
| Collegamenti | ruoli professionali di un contratto di lavori | Contratti → Contratti |
| Revisione prezzi | adeguamento, revisione, indici TOL (la stessa scheda di Contabilità) | Contratti → Contratti |

Modifica chi ha «Usa» sulla scheda **e** può vedere il contratto con le regole della ricerca nei documenti: Admin e Amministrativi tutti, RUP e
assistente al RUP i propri. Gli altri guardano.

## Codice

- `common/procedimento/regole.py`: le regole, senza database. Ogni fase è NECESSARIA, NON_NECESSARIA o SECONDO_CASI, con motivo e riferimento.
- `common/procedimento/stato.py`: regole + cartelle + documenti + atti + scelte dell'utente.
- `common/procedimento/economico.py`: i conti.
- `api/src/routers/procedimento.py`, `frontend/src/lib/ui/procedimento/`. Tabelle nella migrazione 0153.

## Stato di una fase

- **Fatta**: c'è almeno un documento o un atto di AURA, oppure l'utente l'ha segnata.
- **Saltata**: necessaria, vuota, con fasi successive già avviate. Il documento può esistere altrove: è un invito a controllare.
- **Da fare**: necessaria, vuota, nessuna fase successiva avviata.
- Una fase vuota e non necessaria **non compare** (decisione del 24/12/2026); «Mostra le non necessarie» la riapre.
- **Secondo i casi** e **Non necessaria**: come dice la regola o la scelta dell'utente, che deve scrivere il motivo.

Le regole dipendono da natura, codice applicabile (D.Lgs. 36/2023 o 50/2016), procedura, importo e manutenzione. Un dato che manca porta a
«secondo i casi», mai a un obbligo inventato. Le cartelle con nomi fuori dallo standard v06 non si leggono e si elencano in un avviso.

**Da controllare con l'ufficio.** Letti il 23/12/2026: D.Lgs. 36/2023 artt. 17, 18, 41, 42, 53, 116 e allegato II.14 artt. 1, 3, 12, 14, 22, 28,
31, 36-38, su riproduzioni non ufficiali. Gli altri riferimenti in `regole.py` non sono stati riletti sul testo vigente.

## Quadro economico e Riepilogo (24/12/2026, decisioni dell'utente)

Prezzari solo in Contabilità; Revisione prezzi in tutte e due le voci con le stesse funzioni; Quadro economico prima scheda di Procedimento, per crearlo prima dell'appalto con una
tabella e un modello Excel; Riepilogo in tutte e due le voci, stessa funzione, che classifica le fatture e verifica i limiti distinti per lavori e somme a disposizione.

- **Quadro**: `common/contabilita/quadro.py` (voci dell'allegato I.7, art. 5: A1-A4 = lettere a-d, Bn = lettera e, numero n), `quadro_modello.py` (foglio con le formule), tabelle
  `quadri_economici` (0172; `contratto_id` facoltativo dalla 0178) e `quadri_voci`. Si scrive con `procedimento.quadro`.
- **Riepilogo**: `common/contabilita/riepilogo.py`, funzioni pure. Ordine della classificazione: voce scelta dall'ufficio, causale di revisione dei prezzi, contratto o applicativo →
  A1, incarico → voce del ruolo. Incarichi da `ruoli.contratto_servito_id` e da `quadri_contratti` (0178), con la percentuale; chi serve più contratti non conta finché la parte non è
  indicata. Le voci affidate si verificano insieme; le economie da ribasso allargano il limite delle somme a disposizione (decisione del 25/12/2026). IVA esclusa, IVA a parte.
- **Importi a mano** (`procedimento_voci`): SAL e pagamenti valgono come gli atti, solo dove mancano SAL e fatture; le varianti solo se il quadro non ha una versione di variante. Il conto
  di `economico.py` resta per il CRE e per la precompilazione degli atti.
- Riletto il 24/12/2026 su una riproduzione non ufficiale: allegato I.7, art. 5, commi 1 e 2.

## CRE e collaudo

Lavori: fino a 1 milione il CRE è una scelta dell'ente; fra 1 milione e la soglia europea solo se non ricorre nessuno dei cinque casi elencati nella
scheda; oltre, collaudo. Servizi e forniture: verifica di conformità o CRE. «Redigi» crea una bozza in Atti con date, importi e ruoli già scritti. I due
modelli sono nel pacchetto `pacchetto/aura_certificati` e sono una base da adattare.

## Collegamenti

Usa i ruoli che ci sono già: `ruoli.contratto_id` è l'incarico, `contratto_servito_id` il lavoro. Si collega dal contratto dei lavori; da un incarico
si vedono i lavori che serve. Prima si propongono gli incarichi con lo stesso CUP. Togliere un collegamento lo passa nello storico.

## Prove

`common/tests/test_procedimento.py`, `api/tests/test_procedimento_api.py`, `frontend/src/test/procedimento_test.dart` (con risposte vere dell'API sui
dati di prova, in `test/dati/procedimento.json`).
