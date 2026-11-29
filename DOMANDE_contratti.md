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
