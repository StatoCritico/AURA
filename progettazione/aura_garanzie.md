# Garanzie e polizze, ed esame delle polizze (M7) – 31/12/2026

Contratti → Garanzie e polizze: sostituisce il foglio Excel dell'ufficio. Quattro sottoschede: **Registro** (griglia di Patrimonio, tabella `garanzie`),
**Calcoli** (dovuto e svincolo con formula e norma), **Controlli** (avvisi), **Esame delle polizze** (M7).

## Dove sta che cosa

| File | Che cosa fa |
|---|---|
| `common/garanzie/norme.py` | percentuali, minimi, termini, schemi tipo: l'unico punto da cambiare quando cambia una norma |
| `calcolo.py` | dovuto e svincolo, puro, in Decimal |
| `dati.py` | legge in blocco contratti, SAL, certificati, varianti, garanzie |
| `avvisi.py`, `scadenze.py`, `segnali.py` | avvisi della pagina, scadenzario unico, cruscotto |
| `esame.py`, `lavoro.py` | lettura del PDF, estrazione, regole dell'esame |
| `testi.py` | bozze delle tre lettere |
| `api/src/routers/garanzie.py` | rotte `/api/v1/garanzie` |
| `worker/src/garanzie.py` | esami sulla coda «strumenti», messaggio `{"esame_garanzia_id"}` |
| `0241_garanzie.sql` | tabelle `garanzie` e `garanzie_esami` |

Importazione dal foglio: il contratto si riconosce da codice, CIG, ID o nome; le colonne anche dai titoli usati di solito (`sinonimi` nel modello). Se una riga è
sbagliata non si scrive niente e l'elenco degli errori dice quale correggere.

## Calcolo del dovuto

Solo per i contratti con il D.Lgs. 36/2023 (scritto nel contratto o, se manca, ricavato dalla data: AURA lo dice). Con il D.Lgs. 50/2016: «regole non calcolate».

| Garanzia | Regola | Norma |
|---|---|---|
| Definitiva sotto soglia | 5%, senza aumenti né riduzioni; si può non chiedere in casi motivati → «da valutare» | art. 53 cc. 4 e 4-bis |
| Definitiva sopra soglia | 10%; +1 punto per ogni punto di ribasso oltre il 10%, +2 oltre il 20%; riduzioni 30% o 50%, 10%, fino al 20%, una sull'altra | artt. 117 cc. 1-3, 106 c. 8 |
| Accordo quadro sopra soglia | al massimo 2% | art. 117 c. 1 |
| Provvisoria | 2% sopra soglia; sotto di regola non si chiede, al massimo 1% | artt. 106 c. 1, 53 cc. 1-2 |
| Anticipazione | importo erogato più interessi legali per il tempo del recupero | art. 125 c. 1 |
| Rata di saldo | rata più interessi legali fino al collaudo definitivo | art. 117 c. 9 |
| CAR e RCT (lavori) | di norma l'importo del contratto; RCT 5%, da 500.000 a 5.000.000 € | art. 117 c. 10 |
| Postuma decennale | lavori oltre il doppio della soglia: dal 20 al 40% del valore; RCT come sopra | art. 117 c. 11 |
| Buon adempimento e risoluzione | 5% e 10% (massimo 100 milioni) | art. 118 cc. 3-4 |

Svincolo della definitiva: avanzamento dell'ultimo SAL (Contabilità o Procedimento) sull'importo aggiornato, al massimo l'80% dell'importo iniziale; il resto con collaudo o
CRE (art. 117 c. 8). Anticipazione: in proporzione al recupero nei certificati emessi. AURA prepara la comunicazione, non svincola.

Fonti lette il 31/12/2026: testi degli artt. [53](https://miolegale.it/codici/codice-contratti-pubblici/art-53/), [106](https://miolegale.it/codici/codice-contratti-pubblici/art-106/),
[117](https://www.codiceappalti.it/DLGS_36_2023/Articolo_117__Garanzie_definitive_/12738), [118](https://miolegale.it/codici/codice-contratti-pubblici/art-118/) e
[125](https://www.codiceappalti.it/DLGS_36_2023/Articolo_125__Anticipazione,_modalit%C3%A0_e_termini_di_pagamento_del_corrispettivo_/12745) (siti di raccolta, non Normattiva);
[parere MIT 2129/2023](https://ance.it/wp-content/uploads/allegati/Parere_Mit_n_2129-2023.pdf) sul sotto soglia; schemi tipo:
[D.M. 16/9/2022 n. 193](https://www.normattiva.it/eli/id/2022/12/14/22G00201/CONSOLIDATED), nessun decreto successivo trovato; interesse legale 2027 al 3,40%:
[D.M. 14/12/2026](https://www.fiscoetasse.com/files/22786/decreto-mef-14122026.pdf). Le soglie europee sono quelle di `common/procedimento/regole.py`.

## Esame di una polizza (M7)

1. Testo del PDF pagina per pagina; le pagine senza testo con Tesseract (fino a 25) o, se manca, con il RAG dell'ente. Fino a 40 pagine.
2. Il modello interno risponde a una domanda per volta su brani brevi (mai quello esterno: ci sono nomi e dati delle imprese) e deve copiare la frase. La frase si cerca nel
   testo (`common/citazioni.py`): se non c'è si scarta, e la pagina è quella vera. In parallelo cercano le regole in Python: senza modello l'esame si fa lo stesso.
3. Le regole danno il colore: **verde** in regola, **giallo** da leggere, **rosso** non va bene, **da controllare** se il testo non si legge o la frase non c'è. Un periodo
   contrario ovunque nel documento vince su uno favorevole. Senza clausole limitative trovate resta «da controllare»: non trovarle non prova che non ci siano.
4. Esito conservato in `garanzie_esami`, collegato alla garanzia; bozza della richiesta di modifiche; «Aggiungi al registro» con i dati da correggere e confermare.

Firma: AURA dice solo se nel file c'è una firma digitale e di chi, mai che è valida. Non accerta che il garante sia autorizzato né che la polizza sia autentica.

## Ipotesi da rivedere con l'ufficio

1. Sotto soglia senza garanzia: avviso «da valutare», che si chiude registrando la garanzia o una riga «Non richiesta» con la motivazione (`avvisi.py`, `_mancanti`).
2. L'aumento per il ribasso è proporzionale anche alle frazioni di punto; il ribasso si calcola senza gli oneri della sicurezza (`calcolo.py`).
3. Contano per l'integrazione varianti, modifiche e opzioni scritte in Procedimento e le modifiche dell'importo del contratto; la revisione dei prezzi no (`dati.py`, `_AGGIUNTE`).
4. Le polizze dello stesso tipo attive sullo stesso contratto si sommano (polizza più appendici). Scarto ammesso: 1 euro (`avvisi.py`).
5. Accordi quadro sotto soglia e applicativi sopra soglia: la misura sta negli atti, si scrive in «Importo dovuto».
6. CAR sotto soglia: «da valutare», non «manca». Sull'accordo quadro non si chiede: si guarda sui contratti applicativi.
7. Svincolo progressivo dell'80% applicato anche sotto soglia.
8. Rata di saldo: interessi per 24 mesi se non si scrive altro. Tasso dell'anno di decorrenza per tutto il periodo.
9. Definitiva o CAR con scadenza fissa: giallo se arriva alla fine prevista ma non a 12 mesi dopo.
10. Si controllano i contratti dalla fase di affidamento alla consegna, tranne utenze e patrimonio (`dati.py`, `FASI`).
11. Soglia europea: quella ordinaria. Per i servizi sociali e sanitari, che ne hanno una più alta, si scrive l'importo a mano.

## Limiti

- I controlli non vedono clausole scritte in modo insolito: danno giallo o «da controllare», non rosso.
- Le lettere si scaricano in Word o LibreOffice: non sono atti di AURA e non si archiviano da sole nella cartella del contratto.
- Il foglio dell'ufficio deve usare i tipi dell'elenco (per esempio «Definitiva», non «Cauzione definitiva»): l'errore li elenca.
