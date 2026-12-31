# Cruscotto della direzione (31/12/2026)

Programmazione → Cruscotto: come vanno tutti i contratti, in una pagina. Sola lettura; con «Usa» si scaricano la tabella (Excel, LibreOffice, CSV) e una pagina PDF per la riunione. Prima versione, da rivedere con la direzione.

## Che cosa mostra
- **Importo totale, contabilizzato, pagato, in ritardo.** Le cifre sono quelle di Contabilità → Riepilogo (`quadro_dati.situazioni`, `quadro.avanzamento`), IVA esclusa. Gli accordi quadro non si sommano: ci sono i loro applicativi.
- **Tre semafori** per contratto, ognuno con il motivo in parole. Senza dati: «non valutabile», mai verde.
- Filtri per ambito, sede, RUP, finanziamento, categoria, fase e livello di un semaforo; i peggiori per primi. I contratti chiusi o revocati solo a richiesta.
- Dal codice si apre il Riepilogo (lavori) o la scheda del contratto, secondo i permessi.

La sede di un contratto è quella dei suoi ordini di lavoro, modelli BIM, interventi antincendio e nuovi impianti, come per i cantieri (`common/patrimonio/cantieri.legami`): un contratto senza questi legami è «senza sede collegata».

**Chi vede che cosa**: in AURA la lettura dei contratti non è limitata per RUP (Contratti, Contabilità e Procedimento li mostrano tutti; per RUP sono limitati documenti, corrispondenza e modifiche). Il cruscotto fa lo stesso: lo
vede chi ha la sua scheda.

## Regole (`common/cruscotto/regole.py`)
| Semaforo | Rosso | Giallo | Verde |
|---|---|---|---|
| Tempi | fine passata senza ultimazione | finisce entro 60 giorni, sospeso, o ultimato in ritardo | in corso nei tempi, o ultimato in tempo |
| Costi | modifiche oltre il 20%; contabilizzato o fatturato oltre l'importo aggiornato | modifiche oltre il 10% | entro l'importo, con almeno un SAL, certificato o fattura |
| Documenti | dai moduli Garanzie e Subappalti (`segnali.py`) | manca CIG, RUP o determina; dai moduli | solo se un modulo ha controllato e va bene |

La **fine** è la più lontana fra la data scritta nel contratto e inizio + durata + sospensioni + proroghe (Procedimento → CRE e collaudo).

**Soglie**: le cambia l'amministratore dalla pagina (`cruscotto_impostazioni`, migrazione 0244); predefinite in `SOGLIE`. Norma: art. 120 D.Lgs. 36/2023 (testo dopo il D.Lgs. 209/2024, letto il 31/12/2026 su codiceappalti.it):
c. 3, modifiche minori fino al 10% per servizi e forniture e al 15% per i lavori; c. 9, quinto dell'importo; c. 2, 50% per ciascun lavoro supplementare o variante imprevista. Il cruscotto conosce solo il totale delle modifiche, non
il caso: **il rosso dice di verificare, non che c'è una violazione**. Le percentuali valgono anche per i contratti del D.Lgs. 50/2016 come segnale, non come verifica del loro limite.

## Prestazioni
Letture a blocchi, mai una per contratto: 500 contratti finti con SAL, fatture, pagamenti, OdL e varianti = 60 interrogazioni, 0,13 secondi su SQLite (`common/tests/test_cruscotto.py`). Su MySQL non è stato misurato. La lettura resta in memoria
60 secondi per processo; «Rileggi adesso» la salta.

## Ipotesi da rivedere con l'ufficio
1. Soglie: 60 giorni, 10% e 20% (dalla pagina).
2. Un contratto già in collaudo, verifica o consegna senza data di ultimazione è «non valutabile», non rosso (`regole.tempi`).
3. Mancanza di CIG, RUP o determina: giallo, e solo dopo l'affidamento (`regole.documenti_di_base`).
4. Il filtro «Finanziamento» usa il campo del contratto (Stato, Regione, Azienda), non ancora il registro di Programmazione → Finanziamenti.
5. Nella pagina per la riunione al massimo 18 contratti, i peggiori (`NELLA_PAGINA`).
