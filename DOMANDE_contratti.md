# Area contratti – domande aperte e ipotesi

## Domande per l'utente

1. **Esportazione NocoBase**: servono i file (CSV o xlsx) delle tabelle Tipi di contratto, Codici,
   Tipi di ruolo, Classificazione interventi, Contratti, Operatori (e, se esistono, ruoli e ordini
   di lavoro). I nomi delle colonne in `deploy/manutenzione/nocobase_contratti_mappa.yaml` sono
   ipotizzati: con il primo file reale si corregge la mappa (`--prova` elenca le colonne trovate).
2. **Tipi di contratto**: la tabella NocoBase contiene le famiglie (affidamento, accordo quadro,
   contratto applicativo, incarico) o tipi più fini (affidamento diretto, procedura negoziata…)?
   Ipotesi: ogni tipo ha una *famiglia* (`macro`) e i tipi della stessa famiglia sono i sottotipi.
3. **Sottotipi degli incarichi professionali**: quali sono oltre a "Energy" e "Occasionali"? Cosa
   indica esattamente "Energy" (energy manager, diagnosi energetiche, ...)? Seminati provvisori:
   Incarico professionale, Incarico Energy, Incarico occasionale.
4. **"DLL"**: è il Direttore dei lavori (DL)? Seminati: RUP, DL, DO, IC, CSP, CSE, DEC, Progettista,
   Verificatore, Collaudatore.
5. **Classificazione interventi**: nessuna voce seminata (non inventata): arriva da NocoBase.
6. **Data di "nascita" del contratto** che decide il CCNN: ipotesi = data di avvio del procedimento
   (determina a contrarre / avvio), in mancanza la data di stipula. Va bene, o si usa un'altra data
   (pubblicazione del bando, lettera d'invito, CIG)?
7. **D.Lgs. 36/2023**: come inizio di vigenza del CC05 si è usata la data di **efficacia**
   (1/7/2023, abrogazione del 50/2016), non l'entrata in vigore (1/4/2023). Confermare.
8. **Granularità dei codici**: servono anche il correttivo 2017 al 50/2016 (D.Lgs. 56/2017) o
   altri decreti (es. D.L. 13/2023, D.L. 73/2025...) come CCNN separati? Il seme parte dai sei
   indicati.
9. **Ordini di lavoro**: quali campi usate (numero progressivo, progetto, CUP proprio, avvio,
   fine, importo, capitolo contabile, sede)? Un OdL ha un CUP diverso da quello del contratto?
10. **Ruoli mappati negli incarichi**: ipotesi = un incarico professionale affida ruoli (es. CSE)
    su altri contratti; la riga del ruolo sta sul contratto servito con il riferimento
    all'incarico. È così?
11. **Persone dei ruoli**: testo libero oppure collegamento agli utenti AURA/anagrafica del
    personale? Oggi: testo, con utente o operatore (professionista) facoltativi.
12. **Aggiungi contratto**: disattivato come richiesto; quando si attiva, con quale procedura
    (form completo, o nasce dall'atto di avvio)?

## Ipotesi tecniche

- Tabelle di riferimento comuni all'installazione (senza `ente_id`): AURA serve un solo ente.
- Nomi delle tabelle: `categorie_contratto` e `operatori_economici` (invece di `categorie`,
  `operatori`) per non collidere con altre aree.
- `sede_id` di contratti/OdL senza vincolo di chiave esterna verso patrimonio (tabella di un'altra
  area, nome non ancora noto).
- Importi in formato "123.456" senza virgola nei CSV sono letti come migliaia all'italiana.


## Aggiornamento del 29/11/2026 (agente nocobase): contratti sulle tabelle reali di NocoBase

Le domande sull'esportazione e sulla mappa delle colonne sono superate: AURA legge e scrive la
tabella `contratti` di NocoBase (progettazione/aura_nocobase.md). Domande nuove:

1. **Codici degli appalti** (**risolto il 29/11**: tabella unica di NocoBase, voci D163-D36C, codice del contratto in
   `contratti.codice_appalti_id`; vedi progettazione/aura_contratti.md). Testo originale: NocoBase ha una tabella `codici_appalti` creata dal servizio di
   documenti (D73: 5 voci, dal D.Lgs. 163/2006 al 36/2023 con il correttivo) e il campo
   `contratti.codice_appalti_id`; AURA usa i propri CCNN (CC01-CC06, dal D.Lgs. 50/2016, con le
   modifiche del 2019, 2020 e 2021) nella tabella `codici_appalti` del database di AURA, collegati
   al contratto in `contratti_aura`. Si unificano? Se sì: quale elenco vince e chi lo scrive? Oggi
   AURA mostra `codice_appalti_id` di NocoBase in sola lettura (se la colonna esiste) e non lo usa.
2. **Fase e classificazione**: dal 27/10 (D94) e dal 28/10 (D98) le decide Bitrix24: in AURA sono
   di sola lettura. Confermare.
3. **Famiglie (sottovoci)**: Accordi quadro = tipo AQ; Contratti applicativi = tipo CA o con
   l'accordo quadro (`padre_id`); Servizi professionali = categorie I ed E; Affidamenti = il resto
   (AD, BG, senza tipo, utenze comprese). Va bene per le utenze (U) e i bandi di gara (BG)?
4. **Nuovo contratto da AURA**: l'API lo permette (il codice lo assegna il trigger), il pulsante
   nell'app resta disattivato: i contratti nascono in NocoBase come da regole v03 (flusso con la
   cartella e lo specchio in Bitrix24). Va attivato?
5. **Ruoli**: sono lo specchio dei Ruoli di Bitrix24 (D87), in sola lettura; la scheda "Ruoli"
   mostra chi serve il contratto (`contratto_servito_id`, solo dalla migrazione v8) e, per i
   servizi professionali, i ruoli che il professionista copre. La mappatura manuale dei ruoli
   della prima versione di AURA è stata tolta.
6. **Ordini di lavoro**: NocoBase ha solo `interventi.ordine_di_lavoro` (testo); gli ordini di
   lavoro di AURA restano nel database di AURA, collegati al contratto per id e uuid. Servono
   ancora, o bastano gli interventi di Bitrix24?


## 10/12/2026 – proposte dei RUP

Contratto comune `SPEC_proposte_contratti.md` del coordinatore, con le decisioni dell'utente del 10/12 (ore 23:41
e 23:57). Ipotesi fatte nel codice (si cambiano in un punto solo):

1. **Campi obbligatori per «Crea»** (`OBBLIGATORI` in `common/contratti/proposte.py`; dall'11/12 senza l'oggetto
   esteso e il compatto, che non sono del RUP): categoria, oggetto del RUP (almeno 20 caratteri), esigenza, importo stimato > 0, procedura, finanziamento, ambito, DEC;
   accordo quadro se la procedura è «contratto applicativo»; almeno un CUP valido se il finanziamento è PNRR, PNC,
   Stato/Regione, POR FESR, art. 20 o misto; e-mail del DEC valida se scritta. Le utenze (U) non nascono dalle proposte (il codice si scrive a mano). Vanno bene?
2. **Elenchi chiusi** (procedure, finanziamenti, ambiti) e le loro etichette: da confermare, in particolare le
   etichette «Art. 20 L. 67/1988» e «SSD – Servizi sanitari di supporto e direzione» (sigla da spiegare).
3. **Accordi quadro solo L o S** (decisione del 10/12): il controllo è in AURA (proposte e `POST /contratti`). La
   definizione esatta di `trg_contratti_codice_ins` **non è nel repository**, quindi la 0098 non lo ricrea: il file
   di aggiornamento dell'11/12 fa stampare il trigger (`SHOW CREATE TRIGGER`) per correggerlo dopo averlo visto.
   Finché non è corretto, un accordo quadro di categoria S potrebbe essere rifiutato dal database.
4. **Data di nascita del contratto creato** = giorno in cui il RUP ha premuto «Crea» (`inviata_il`), scritta in
   `data_avvio_procedura`: decide il codice degli appalti. In alternativa il giorno della creazione del contratto.
5. ~~**RUP non nella tabella `rup`**~~ **Chiusa l'11/12**: le proposte le scrive solo chi è già RUP (403); se alla
   creazione il RUP non è più attivo nella tabella → 422, nessun contratto senza `rup_email`.
6. **Importi**: l'importo stimato del RUP va in `importo_base`; `importo` resta l'aggiudicato (vuoto alla nascita).
7. **Stato del contratto creato** = `istruttoria` (scritto alla nascita; poi lo decide Bitrix24 come sempre).
8. **DEC o DL**: nella dichiarazione del DEC si scrive «Direttore dei lavori (DL)» per la categoria L, «DEC» per le altre.
9. ~~**Testi dei moduli RUP e DEC**~~ **Chiusa l'11/12**: niente più «moduli RUP e DEC»; si creano le
   dichiarazioni di assenza di conflitto di interessi di RUP e DEC/DL, segnaposto senza codice fiscale né data di
   nascita, in attesa dei modelli dell'ufficio (vedi sotto).
10. **Registrazione dei moduli** in `cartelle`/`documenti`: non fatta (quelle tabelle le scrive il servizio dei
    file, con impronte e stati suoi): i moduli sono solo su disco e nell'elenco `documenti` della proposta.
11. **E-mail**: agli utenti attivi del gruppo Amministrativi con e-mail (non a chi invia); al RUP quando la proposta
    è respinta o il contratto creato; all'assegnatario se è un collega. Non c'è una «copia all'indirizzo
    dell'applicazione»: dove si configura, se serve?
12. **Sigla dell'operatore** (decisione del 10/12): `users.sigla_contratti` (2-4 lettere, unica), assegnata
    dall'amministratore con `PUT /api/v1/contratti/sigle/<user_id>` (la pagina Utenti di atti-pa non è stata
    toccata). Dall'11/12 l'assegnatario si sceglie prima («Prendi in carico» o «Assegna a collega»), non alla
    creazione; senza sigla dell'assegnatario «Crea contratto» dà errore. Le sigle di oggi (DV, AS, BB… in `contratti.sigla_operatore`) vanno assegnate a mano
    agli utenti.
13. **CIG con il controllo che non torna**: rifiutati (con le correzioni possibili); `forza: true` li salva con
    una nota (per i casi che l'algoritmo non conosce). Lasciare la possibilità?
14. **CIG usati da più contratti** (errore nei dati): la 0098 li elenca e mette la riga `cig` sul contratto con
    l'id più basso; gli altri contratti conservano il testo in `contratti.cig`. Da correggere a mano.
15. **Cambio del CIG principale**: il principale precedente resta nel contratto con il tipo vuoto (da indicare).
16. **Installazione nuova** (senza le tabelle dei dati): la 0098 crea `cig`, `cup` e `contratti_cup` senza la
    chiave esterna verso `contratti`; rieseguendola dopo la fusione si aggiungono.

## 11/12/2026 – risposte dell'utente (ore 00:39) e ipotesi nuove

Risposte applicate (sezione 7 di `SPEC_proposte_contratti.md`):

1. **Presa in carico** si apre sulle proposte da prendere in carico (inviate); anche l'API senza `stato` restituisce
   solo le inviate.
2. **Tre pulsanti sulla proposta selezionata** (evidenziata nell'elenco): «Prendi in carico» (assegnatario = me),
   «Assegna a collega» (`POST /proposte/<id>/assegna`, e-mail al collega) e «Crea contratto» (senza corpo, usa
   l'assegnatario della proposta; 422 con popup «Prima prendi in carico la proposta o assegnala a un collega»).
   Riassegnare si può fino alla creazione. Tolto il menu «Assegna a».
3. **Niente sede** nel modulo RUP (la colonna `sedi` resta, inutilizzata; nessun legame col Patrimonio).
4. **Solo chi è già RUP** (e-mail nella tabella `rup`) scrive proposte, per sé stesso: 403 «Il tuo utente non è
   registrato come RUP…», la scheda mostra lo stesso testo al posto di «Nuovo modulo». `rup_email` = e-mail
   dell'utente, non modificabile. RUP non più attivo alla creazione → 422.
5. **Documenti automatici** = dichiarazioni di assenza di conflitto di interessi del RUP e del DEC (DL per i
   lavori): `01_DichiarazioneConflittoRUP_<codice>.odt`, `01_DichiarazioneConflitto<DEC|DL>_<codice>.odt`, con
   «BOZZA – modello da sostituire con quello fornito dall'ufficio», codice, oggetto esteso, nome del dichiarante,
   luogo e data, firma; **nessun codice fiscale né data di nascita**.
6. **Ruoli sui campi**: il RUP scrive solo `oggetto_rup` (oltre agli altri campi del modulo); l'amministrativo
   modifica solo `oggetto_esteso`, precompilato con l'oggetto del RUP, e lo deve **confermare** («Conferma
   oggetto», colonna `oggetto_confermato_il`) prima di creare (422 «Conferma o scrivi l'oggetto esteso»);
   l'oggetto compatto è generato dall'esteso, con l'anteprima. Tolte le note dell'ufficio dall'interfaccia.

Ipotesi nuove (da confermare):

17. **Modelli dell'ufficio**: quando arrivano, si mettono in una cartella indicata da `AURA_MODELLI_DICHIARAZIONI`
    (per esempio `/mnt/contratti/_MODELLI`) con i nomi `DichiarazioneConflittoRUP.odt`, `DichiarazioneConflittoDEC.odt`
    e `DichiarazioneConflittoDL.odt` (senza quello del DL vale quello del DEC), con i segnaposto `{{ codice }}`,
    `{{ oggetto_esteso }}`, `{{ nome }}`, `{{ ruolo }}`, `{{ ruolo_esteso }}`, `{{ cig }}`, `{{ cup }}`, `{{ luogo }}`,
    `{{ data }}`. Va bene la cartella, o meglio dentro AURA (Amministrazione)?
18. **Nome del RUP nella dichiarazione**: `rup.nome_firma` se c'è, altrimenti `rup.nome`, altrimenti il nome
    dell'utente. Il **luogo** resta da compilare a mano: c'è un luogo fisso (es. «Ravenna»)?
19. **RUP «attivo»**: una riga di `rup` con `attivo` vuoto vale come attiva (righe nate in NocoBase); solo
    `attivo = 0` blocca. Il controllo si fa al «Nuovo modulo», al «Crea» del RUP (403) e alla creazione del
    contratto (422).
20. **Conferma dell'oggetto e rifiuto**: se la proposta è respinta e poi rimandata, la conferma dell'oggetto esteso
    resta valida (l'amministrativo può riconfermarlo). Serve invece chiedere di nuovo la conferma?
21. **Prendi in carico senza sigla**: possibile, con un avviso («non ha ancora una sigla»); «Assegna a collega» invece
    accetta solo colleghi con la sigla. «Crea contratto» senza sigla dell'assegnatario: 422.

