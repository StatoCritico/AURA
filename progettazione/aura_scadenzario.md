# Scadenzario unico (31/12/2026, migrazione 0244)

AURA-Home ha due schede: «Home» e «Scadenzario», un elenco solo delle scadenze sparse nelle pagine di AURA. AURA-Home è di tutti, quindi **ogni riga si vede solo con «Mostra» sulla sua scheda** e si assegna, si rinvia
o si scarica solo con «Usa». È una prima versione, da rivedere con chi segue le scadenze.

## Che cosa fa
- **Viste**: scadute, entro 7, 30, 90 e 180 giorni (le scadute sono a parte); elenco o calendario mensile; «Solo le mie» (responsabile o sostituto); area, ricerca, senza le rinviate. Massimo 500 righe a video, tutte nel foglio.
- **Le scadenze non si copiano**: si rileggono dai moduli e si chiudono da sole quando il dato cambia. Nel database c'è solo ciò che aggiungono le persone (`scadenzario_seguiti`: responsabile, sostituto, rinvio;
  `scadenzario_libere`: quelle scritte a mano).
- **Responsabile**: quello scritto nello scadenzario o, senza, quello che dice il modulo (il RUP del contratto, il responsabile dell'obbligo). Si può scegliere solo chi vede quella scheda.
- **Rinvio**: sposta il promemoria, con un motivo obbligatorio. **La data vera non cambia mai**: la riga resta al suo posto con scritto «rinviata al…». Se nel modulo la data cambia, il rinvio non vale più.
- **Scritte a mano**: le vedono chi le scrive, responsabile e sostituto; se si sceglie una scheda, anche chi vede quella. Si chiudono a mano, con una nota.
- Clic su una riga: si apre la pagina dove si risolve, sulla riga giusta dove la pagina lo permette (`common/collegamenti.py`).

## Da dove vengono
`common/scadenzario/esistenti.py` traduce le funzioni dei moduli, senza riscriverne le regole. I moduli nuovi hanno `scadenze(sessione, dbd, ente_id, entro)` e stanno in `common/scadenzario/base.py`.

| Fonte | Funzione usata | Permesso della riga | Peso alto |
|---|---|---|---|
| Prev. incendi, rinnovi | `attivita.scadenze` | Scadenze | sì |
| Prev. incendi, strutture e date di legge | `sgsa.scadenze_strutture`, `prossime_scadenze_legge` | Adeguamento, Riferimenti | sì |
| Manutenzione | `stato.elenco` | la scheda del registro | sì |
| Affitti | `analisi.scadenze` | la scheda del contratto, condominio o asta | disdetta, registro, prelazione, stipula |
| Energia | `arera.riepilogo`, `edifici.copertura`, registri GSE, rendicontazioni, forniture | la scheda di Energia | solo ARERA |
| Fatture | `fatture.da_pagare` (la stessa di Contabilità → Fatture) | Fatture | sì |
| Trasparenza | `obblighi.situazione` | Obblighi | no |
| Contratti | data di fine, o inizio + durata + sospensioni + proroghe se è più avanti; termine dell'opzione | Contratti | opzione |
| Sedi e padiglioni in costruzione | `cantieri.cantieri_scaduti`, `rup_dei_cantieri` | Sedi, Padiglioni | no |

Un modulo in errore non ferma gli altri: la pagina dice quale manca. La lettura completa (un anno avanti) resta in memoria 60 secondi per processo, uguale per tutti; permessi, responsabili e rinvii si leggono a ogni
richiesta. «Rileggi adesso» salta la memoria.

## E-mail del lunedì (worker, `worker/src/scadenzario.py`)
Due interruttori dell'amministratore, **spenti** all'inizio (ingranaggio nella pagina):
- **Una sola e-mail per persona**: spenta, restano quelle di Prev. incendi, Affitti e Trasparenza. Accesa, quelle tre non partono e ognuno riceve un messaggio con le sue scadenze (passate o entro 30 giorni) e, per chi
  era destinatario di una delle tre, **lo stesso testo di prima**. Lo ricevono anche gli indirizzi scritti negli obblighi che non sono utenti: nessuno perde un avviso. Le scadenze senza responsabile vanno ai
  destinatari «Scadenze senza responsabile» (Amministrazione → Destinatari delle e-mail; senza scelte: Admin).
- **Solleciti**: al responsabile della struttura di chi segue la scadenza, per quelle di peso alto passate e non rinviate. Il responsabile è il nome scritto in Amministrazione → Strutture, cercato fra gli utenti; se
  manca o è la stessa persona si sale di livello. Riceve solo ciò che può vedere. La finestra elenca le strutture senza un responsabile riconosciuto.

## API
`GET /api/v1/scadenzario` (vista, mese, mie, area, q, senza_rinviate, chiuse, aggiorna), `/esporta`, `/persone`; `PUT /persone`, `/rinvio`; `POST /libere`, `PUT /libere/<id>`, `POST /libere/<id>/chiudi` e `/riapri`;
`GET` e `PUT /impostazioni` (amministratore). Ogni modifica è nel registro delle attività.

## Ipotesi da rivedere con l'ufficio
1. Il **peso alto** della tabella qui sopra (`esistenti.py`): decide i solleciti e il segno nell'elenco.
2. Nell'e-mail le proprie scadenze sono quelle passate o entro **30 giorni** (`GIORNI` in `worker/src/scadenzario.py`).
3. Il responsabile di contratti, fatture e cantieri è il **RUP**; l'assistente al RUP non conta finché non lo si scrive come sostituto.
4. Fine del contratto: la più lontana fra la data scritta e il calcolo con sospensioni e proroghe; niente avviso dopo l'ultimazione o nelle fasi di collaudo, verifica, consegna e chiusura (`common/cruscotto/regole.py`).
5. Il testo di un modulo va ai destinatari che l'amministratore ha scelto anche se non hanno «Mostra» su quella pagina, come nelle e-mail di prima.
6. Chi ha «Usa» su almeno una scheda può scrivere scadenze a mano.

## Limiti
- Le scadenze di affitto con una ricorrenza (ISTAT, registro) sono righe nuove ogni anno: il responsabile si scrive di nuovo.
- Non ci sono: termini del collaudo e del CRE (solo indicativi, restano nella cronologia del contratto), date degli OdL, pagine del sito vuote o non lette (restano nell'e-mail e in Trasparenza).
- Le fatture e gli obblighi si aprono sulla pagina, non sulla riga.
