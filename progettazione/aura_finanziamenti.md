# Finanziamenti (Programmazione → Finanziamenti)

Prima versione del 31/12/2026, da rivedere con chi segue i finanziamenti. Migrazione `0240`, moduli in `common/finanziamenti`, rotte in
`api/src/routers/finanziamenti.py`, pagina in `frontend/src/lib/ui/programmazione/finanziamenti.dart`. Senza IA.

## Che cosa fa

| Scheda | Che cosa mostra |
|---|---|
| Quadro | Per finanziamento: assegnato, ripartito, impegnato, liquidato, pagato, residuo da impegnare, prossimo termine, avvisi |
| Avvisi | Riparto oltre l'assegnato, termini entro 90 giorni o passati, fatture senza fonte, liquidato oltre la quota, CUP diverso, contratti con Stato o Regione nella scheda ma senza quota |
| Fonti, Quote, Scadenze, Documenti | Le tabelle: si scrivono nella griglia, si importano e si esportano in Excel |
| Contratti | Per quota: costo del contratto, impegnato, liquidato, pagato |
| Fatture | La fonte di ogni fattura; si sceglie solo se il contratto ha più finanziamenti |
| Rendicontazione | Atti, CIG, CUP, SAL, certificati, fatture e mandati di un finanziamento, con «c'è» o «manca» |
| Da Prev. incendi | Copia i finanziamenti antincendio non ancora qui; in Prev. incendi non cambia niente |

Importando un foglio il contratto si riconosce da codice o CIG (colonne «Contratto», «CIG» o «Codice contratto»), il finanziamento da nome o codice.
Le scadenze aperte vanno nello scadenzario unico (`scadenze.py`), al responsabile scritto nella fonte.

## Dati già in AURA, non duplicati

- Contratti, varianti, SAL, certificati, fatture e mandati: letti da `common/contabilita` (`quadro_dati.situazioni`).
- `contratti.finanziamento` (Stato, Regione, Azienda dal modulo del RUP): resta com'è; serve all'avviso «Contratto senza riparto».
- `pi_finanziamenti`: resta in Prev. incendi. La copia tiene il collegamento (`pi_finanziamento_id`), poi i due elenchi si aggiornano ognuno per conto suo.

## Ipotesi da rivedere con l'ufficio

1. **Impegnato** = quota sul contratto, o il suo costo se è più basso, solo dalla fase «affidamento» in poi (`analisi.IMPEGNATI`).
2. **Liquidato** = fatture nello stato «liquidata» o «pagata»; **pagato** = parte coperta dai mandati.
3. Gli importi si contano **con l'IVA**, salvo che il finanziamento dica «IVA esclusa» (colonna «Importi con IVA»).
4. Una fattura di un contratto con più fonti si paga **tutta da una fonte**, scelta a mano. Non si divide in proporzione: l'allegato II.14, art. 12, comma 7, chiede
   documenti contabili distinti per fonte.
5. Preavviso di **90 giorni** (`analisi.GIORNI_AVVISO`).
6. Elenco dei documenti richiesti: lo scrive l'ufficio per ogni finanziamento; determina, contratto, CIG, CUP, SAL, certificati, fatture e mandati si controllano da soli.
7. Importando dall'antincendio la quota del contratto è la somma delle **stime** degli interventi collegati.
8. Chi vede la scheda vede anche numero e importo delle fatture dei contratti finanziati, pure senza il permesso su Contabilità → Fatture.

## Limiti

- Non sostituisce la contabilità aziendale: i mandati sono quelli scritti o sincronizzati nelle fatture di AURA.
- Un accordo quadro conta con il suo importo; le fatture dei contratti applicativi contano solo se la quota è sull'applicativo.
- Le quote delle fatture «da confermare» (PDF) non contano finché non sono confermate.
- AURA non invia niente al finanziatore.
