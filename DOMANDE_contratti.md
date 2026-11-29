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
