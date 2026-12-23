# Voce «Procedimento»

23/12/2026. Un contratto alla volta: che cosa è stato fatto, che cosa manca, chi ci lavora, quanto costa. Sta nel menu fra Atti e Manutenzione.

| Scheda | Che cosa mostra | Permesso di partenza |
|---|---|---|
| Fasi | tabella delle fasi v06 con i flag; scelta una fase, il suo contenuto | Contratti → Contratti |
| Attività | atti, lettere, documenti e date in sequenza, per data o per fase, con le fasi saltate | Contratti → Contratti |
| Corrispondenza | lettere in ingresso e in uscita (`aura_corrispondenza.md`) | Atti → I miei atti |
| Protocollo | stato del collegamento, ricerca di un numero, strumenti MCP | Atti → I miei atti |
| Riepilogo economico | dal contratto al pagato, varianti, incarichi | Contratti → Contratti |
| CRE e collaudo | certificato dovuto, termine, controlli, redazione | Contratti → Contratti |
| Collegamenti | ruoli professionali di un contratto di lavori | Contratti → Contratti |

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

## Riepilogo economico

È una sintesi: quando ci sarà la voce Contabilità i numeri verranno da lì (decisione del 24/12/2026).

IVA esclusa. Importo aggiornato = contratto + varianti + modifiche + opzioni attivate + revisione prezzi. Contabilizzato = SAL progressivo più alto, mai
la somma. Pagato = pagamenti + anticipazione. SAL e certificati di pagamento redatti in AURA entrano da soli; lo stesso pagamento scritto anche a mano
non si conta due volte. Un incarico con più ruoli sullo stesso lavoro si conta una volta.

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
