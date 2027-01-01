# AURA – Cronoprogramma dei lavori (31/12/2026)

Procedimento → Esecuzione → Cronoprogramma. Per la stazione appaltante: registrare il cronoprogramma ricevuto, o prepararlo dal computo, tenerne le versioni e
usarlo per sapere se i lavori sono in ritardo e quanto si pagherà ogni anno. Non è un programma di gestione dei cantieri: niente risorse, squadre o turni.

| Parte | Dove |
|---|---|
| Struttura, date, percorso critico, spostamenti (modulo puro) e `attivita_vigenti` | `common/esecuzione/cronoprogramma.py` |
| Curva, scostamento dai SAL, pagamenti (puro) | `common/esecuzione/cronoprogramma_economia.py` |
| Foglio e XML di MS Project (puro) | `common/esecuzione/cronoprogramma_file.py` |
| Diagramma in PDF | `common/esecuzione/cronoprogramma_pdf.py`, con `common/contabilita/pdf_semplice.py` |
| Tabelle `esec_cronoprogrammi`, `esec_attivita` | `common/esecuzione/modelli_cronoprogramma.py`, migrazione 0262 |
| API | `api/src/routers/esecuzione_cronoprogramma.py` |
| Pagina | `frontend/src/lib/ui/procedimento/esecuzione/cronoprogramma*.dart` |

## Versioni

- Stato: in preparazione, vigente, superato. Una sola vigente; rendendone vigente un'altra, quella di prima diventa superata e non si modifica più (409). Si può
  sempre copiare. Una versione tolta non fa tornare vigente la precedente: lo decide una persona.
- `versione` cresce a ogni modifica; chi scrive con un numero vecchio riceve 409 e la pagina si ricarica.
- Le attività tolte da una versione si cancellano davvero (restano nel registro delle azioni); le versioni si segnano con `eliminato_il`.
- Il cronoprogramma firmato si carica nella cartella `48_Esecuzione` del contratto, senza sovrascrivere.

## Calcolo delle date

- Giorni naturali e consecutivi, come i termini contrattuali. La durata comprende il primo e l'ultimo giorno.
- L'utente scrive durata, legami e, se serve, «non prima del» (`vincolo`); inizio, fine e margine li calcola AURA a ogni modifica, per tutte le attività.
- Un'attività comincia il giorno più lontano fra il suo vincolo e i legami; senza niente, all'inizio della versione. «Data fissa» tiene la data scritta anche se un legame
  non è rispettato, e lo segnala con i giorni mancanti.
- Legami fine-inizio e inizio-inizio, con ritardo anche negativo. Si scrivono con i codici: `3; 5II+10`. Un legame su un gruppo vale per tutte le sue attività; un
  inizio-inizio che parte da un gruppo è rifiutato. I giri si rifiutano con i nomi delle attività che li formano.
- Attività cardine: durata zero. Dopo un'altra cade nel suo ultimo giorno; da sola, nel giorno scritto, e chi la segue comincia quel giorno stesso.
- Margine: giorni di cui un'attività può slittare senza spostare la fine dei lavori. Critica = margine zero. Una data fissa non cambia il margine di chi precede.
- Gruppi: date, importo e avanzamento sono delle attività contenute. L'avanzamento si pesa con gli importi, o con le durate se ne manca anche uno solo. Un'attività che
  diventa gruppo perde il suo importo, e un gruppo rimasto vuoto non tiene la somma di prima: in tutti e due i casi lo si dice.
- Una durata vuota resta vuota: la fine manca, il diagramma mette un cerchio e l'importo resta fuori dalla curva, con un avviso.

## Importi

- Un importo matura in parti uguali sui giorni dell'attività. La curva ha un punto ogni 7 giorni fino a 125 giorni di lavori, poi uno a fine mese.
- Confronto alla data dell'ultimo SAL (progressivo IVA esclusa; con più ordini di lavoro a contabilità propria si sommano gli ultimi di ognuno). Giorni di ritardo: dalla data
  del SAL all'ultimo giorno in cui il programma non chiedeva più di quanto è stato eseguito.
- Gli importi devono essere netti e con la sicurezza, come nei SAL. Dal computo AURA toglie il ribasso ai lavori e non alla sicurezza, categoria per categoria; se la somma
  non coincide con il contratto lo segnala.
- Pagamenti: i lavori di un mese si pagano N giorni dopo la fine del mese (30, modificabile). Anticipazione facoltativa: entro 15 giorni dalla consegna, recuperata in
  proporzione. Fuori: ritenuta dello 0,50%, penali, revisione dei prezzi, saldo trattenuto. Accanto, i certificati emessi in quel mese.

## Sospensioni e proroghe

`termini(db, ente, contratto)` dà i giorni; `giorni_termini` della versione dice quelli già compresi, così non si contano due volte. Le attività finite (100%) restano ferme,
quelle in corso si allungano (l'inizio vero non cambia), le altre partono dopo. Nasce una versione «aggiornato» in preparazione. La norma non dice come spostare le singole
attività: è una proposta, la decide chi dirige i lavori.

## File

- Foglio (xlsx, ods, csv): le stesse colonne in uscita, nel modello e in entrata.
- MSPDI: ordine degli elementi di `Task` dalla documentazione Microsoft; ritardi in decimi di minuto; importi in centesimi. In uscita un calendario di sette giorni su sette,
  8 ore al giorno. In entrata valgono le date del file: con un calendario di cinque giorni la durata si conta in giorni naturali e i fine settimana fra due attività restano come
  «non prima del». Fine-fine, inizio-fine, legami con altri progetti e ritardi in percentuale si tolgono, con un avviso.
- XML letto senza entità esterne né DTD, al massimo 20 MB (e il limite dei caricamenti). Il formato .mpp non si legge: si chiede di salvarlo come XML.

## Norme

- D.Lgs. 36/2023, allegato I.7, art. 30, comma 2: nella durata si tiene conto dei giorni di andamento stagionale sfavorevole (letto in un articolo di commento, non sul testo ufficiale).
- D.Lgs. 36/2023, art. 125, commi 1 e 2: anticipazione del 20% entro 15 giorni dalla consegna, pagamento entro 30 giorni dal SAL (brocardi.it, testo aggiornato al 26/8/2026, e
  codiceappalti.it: letti gli estratti, non l'articolo intero). La sospensione del recupero dell'anticipazione fino al 31/12/2026 (`norme.FINE_SOSPENSIONE`) non è applicata: riguarda mesi
  passati per ogni previsione fatta dal 2027.

## Limiti

2.000 attività per versione. Niente calendari con festivi, risorse, trascinamento delle barre. Il file XML non è stato aperto in Microsoft Project: è provato solo rileggendolo e
controllando l'ordine degli elementi.
