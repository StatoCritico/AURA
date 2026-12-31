# Relazioni guidate (31/12/2026)

Atti → Relazioni, `common/redazione`, `api/src/routers/redazione.py`, migrazione 0248. AURA raccoglie i dati, fa le domande, fa i conti e prepara la bozza; il
modello scrive una sezione per volta. Chi firma rilegge: AURA non firma, non approva e non invia.

## Come lavora
1. **Domande**: il tipo le decide, anche in base alle risposte già date. Un numero ambiguo («1,500») va confermato.
2. **Raccolta**: legge solo ciò che chi chiede può vedere; il resto va in «Dati mancanti». Le ipotesi al posto delle risposte stanno in «Ipotesi usate».
3. **Scrittura**: una sezione per volta, dai soli suoi dati. Se il modello è spento o non risponde restano il testo pronto o l'elenco dei dati.
4. **Controllo** (`controlli.py`): numeri, date, norme (Normattiva) e sentenze che non sono nei dati; in giallo nel documento. Nei pareri la frase con una norma o
   sentenza non trovata si toglie e resta visibile fra le «frasi tolte».
5. **Revisione**: testo modificabile, una sola sezione da riscrivere, fonti da aprire, versioni precedenti. Se il tipo ha `verifica`, i rilievi si rifanno a ogni lettura.
6. **Consegna**: DOCX e ODT sulla carta intestata, foglio di calcolo se il tipo lo ha, archivio nella fase del contratto, bozza di un atto da un modello.

**A passi dal browser, senza coda.** `POST /avanti` fa un passo e salva. Una sezione sta nei tempi di una richiesta; ogni passo ha i permessi di chi lo chiede; chi chiude la
pagina riprende da lì; la macro usa la stessa rotta. Lo svantaggio: a pagina chiusa non avanza.

**Chi vede una bozza**: l'autore, Admin e chi vede quel contratto o quella sede, purché abbia tutte le schede da cui vengono i dati. Se è riservata: solo autore e Admin,
e solo modello interno. Nel motore la transazione si chiude prima di chiamare il modello.

## Tipi in questo ramo
- **Relazione del RUP** (`rup_stato.py`). Criticità solo da regole: fine superata, termine del certificato passato, avvisi del riepilogo economico, fatture scadute,
  date in conflitto, 180 giorni senza eventi, segnali di garanzie e subappalti. La causa di un ritardo la riferisce il RUP, con il documento.
- **Istruttoria per modifica o variante** (`variante.py`, conti in `limiti_modifiche.py`). Sette ipotesi dell'art. 120 (la proroga in attesa di gara, comma 11, non c'è); quelle non escluse si espongono e sceglie il RUP.
  Contratti del D.Lgs. 50/2016 o senza codice: «regole non calcolate», restano fatti, copertura e tempi.
- **Parere motivato** (`parere.py`). A favore e contrari in due passaggi, il secondo contro il primo; idea dal «contraddittorio» di BetterCallClaude Italia (AGPL-3.0).
  Il grado di certezza è a parole e dipende da fonti trovate e fatti conosciuti.
- DOCFAP, DIP e dossier dell'immobile: `aura_redazione_progetto.md`. Per un tipo nuovo: `base.py`.

## Norme (lette il 31/12/2026)
| Regola | Fonte |
|---|---|
| Casi, 50% per ciascuna modifica (lettere b e c), 15% lavori e 10% servizi e forniture in totale, sotto la soglia europea | art. 120, commi 1-7, del D.Lgs. 36/2023, testo in vigore dal 31/12/2024, [Normattiva](https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2023-03-31;36~art120) |
| Quinto, solo se previsto nei documenti di gara; base = contratto + varianti già fatte | art. 120, comma 9; allegato II.14, art. 5, comma 6, [codiceappalti.it](https://www.codiceappalti.it/DLGS_36_2023/Allegato_II_14_Direzione_dei_lavori_e_direzione_dell%E2%80%99esecuzione_dei_contratti__Modalit%C3%A0_di_svolgimento_delle_attivit%C3%A0_della_fase_esecutiva__Collaudo_e_verifica_di_conformit%C3%A0_/12904) |
| Avviso, comunicazioni, errori di progetto | art. 120, commi 13-15-bis; art. 41, comma 8-bis |
| Varianti oltre il 10% sopra soglia europea all'ANAC entro 30 giorni | allegato II.14, art. 5, comma 12; [comunicato ANAC del 30/01/2025](https://www.anticorruzione.it/documents/91439/7977a9bc-a968-9ffd-1c99-06125d63146b) (letto solo nel riassunto della ricerca) |
| Contratti ancora sotto il D.Lgs. 50/2016 | art. 226, comma 2 |
| Soglie europee | già in `common/procedimento/regole.py`: 5.404.000 e 216.000 € dal 1/1/2026 (su Normattiva l'art. 14 riporta ancora i valori originari) |

Percentuali e termini stanno in `limiti_modifiche.LIMITI`, ognuno con il suo «dal».

## Ipotesi da rivedere con l'ufficio
1. L'importo del contratto è quello iniziale e le varianti sono voci a parte del Riepilogo → `variante.raccogli`.
2. Tutte le varianti registrate consumano il 15% o 10%, se il RUP non dice quanto era di altri casi → `limiti_modifiche.calcola`.
3. Soglia europea in vigore il giorno dell'istruttoria, non della gara → `variante.raccogli`.
4. Copertura: imprevisti ed economie da ribasso del quadro vigente, IVA esclusa → `variante._copertura`.
5. Fine del contratto = data scritta nel contratto + proroghe e sospensioni di «CRE e collaudo» → `contratto.fine_aggiornata`.
6. Archivio: relazione e parere in 01, varianti in 43, altre modifiche in 41; si cambia archiviando → `fase` nei tipi.
7. Senza eventi per 180 giorni in esecuzione è una criticità → `rup_stato.GIORNI_LACUNA`.
8. Certezza: alta con norme e documenti, media con sole norme, bassa se manca un fatto → `parere.certezza`.
9. Il destinatario della relazione cambia l'accento, non i capitoli → `rup_stato._ACCENTO`.

## Limiti
- Il caso giuridico e la sua dimostrazione restano al RUP: AURA controlla i conti e le date.
- OpenGA dà gli estremi e l'oggetto delle sentenze, non il testo: non reggono da sole un argomento. Le parole cercate escono dall'ente, quindi le scrive l'utente.
- Il controllo dei numeri vede se una cifra è nei dati, non se è nella frase giusta.
- Non legge il contenuto dei documenti nelle cartelle, solo nome e data. Il prezzario del contratto non entra nell'istruttoria.
- «Crea atto» riporta nell'atto l'oggetto, non il testo della relazione.
