# AURA – Subappalti (31/12/2026)

Contratti → Subappalti: registro unico al posto del foglio Excel. Permesso `contratti.subappalti` («Mostra» legge, «Usa» scrive e scarica).
Codice: `common/subappalti`, `api/src/routers/subappalti.py`, `frontend/src/lib/ui/contratti/subappalti*.dart`, migrazione 0242, `pacchetto/aura_subappalti`.

## Che cosa fa
- **Registro**: griglia con importazione ed esportazione Excel. Nel foglio basta «Contratto» (o «CIG») con il codice o il CIG; se AURA non lo trova la riga resta, e compare in Controlli come «Contratto non abbinato». L'impresa si completa dagli operatori, con la partita IVA.
- **Istanze**: termine, giorni rimasti, come è calcolato, documenti che mancano per autorizzare.
- **Documenti**: ricevuti per ogni istanza, da spuntare con «Documenti e lettere» nella scheda. L'**Elenco documenti** lo cambia l'ufficio.
- **Somme** per contratto e categoria, con la quota sul contratto e quella delle piccole e medie imprese.
- **Controlli**: documenti mancanti o scaduti prima del pagamento, termine passato, tipo che non torna, pagamento diretto, CCNL, revisione dei prezzi.
- **Lettere**: richiesta di integrazione, autorizzazione, diniego. Sono atti del contratto, modificabili; servono i modelli del pacchetto «Documenti dei subappalti». Non cambiano lo stato e non partono.
- **Certificati di pagamento**: la finestra propone le imprese da pagare direttamente e dice che cosa manca. L'importo si scrive a mano; il calcolo del certificato non è cambiato.
- Scadenzario (termini delle istanze, scadenza dei documenti) e cruscotto (segnali su tempi e documenti).

## Norme
Tutte in `common/subappalti/norme.py`, con «dal/al». D.Lgs. 36/2023, art. 119, letto il 31/12/2026 su [LeggeInChiaro](https://leggeinchiaro.it/articolo-119-cp36-garanzia-buon-adempimento/)
(testo preso da Normattiva il 7/10/2026) e confrontato con [Brocardi](https://www.brocardi.it/nuovo-codice-appalti/art119.html) e una [risposta pubblicata dall'ANCE](https://ance.it/wp-content/uploads/allegati/sgmit-3626-sub_cascata_e_temrini.pdf).
Normattiva non è stata letta direttamente.

| Regola | Comma |
|---|---|
| Fornitura con posa o nolo a caldo = subappalto se supera il 2% o 100.000 €, **e** la manodopera supera il 50% del subcontratto | 2 |
| Almeno il 20% delle prestazioni subappaltabili a piccole e medie imprese, salvo soglia diversa nell'offerta | 2 |
| Clausola di revisione dei prezzi | 2-bis |
| Contratto trasmesso almeno 20 giorni prima dell'inizio | 5 |
| DURC d'ufficio prima dei pagamenti | 7 |
| Pagamento diretto: micro e piccola impresa, inadempimento, richiesta | 11 |
| CCNL uguale o con le stesse tutele | 12 |
| 30 giorni, prorogabili una volta; metà sotto il 2% **o** sotto 100.000 €; poi silenzio-assenso | 16 |

Procedure avviate prima dell'1/7/2023: «regole non calcolate».

## Ipotesi da rivedere con l'ufficio
1. Il termine che cade di sabato o in un giorno festivo **non** si sposta in avanti: data prudente (`analisi.termine`).
2. La proroga non ha una durata di legge: si scrivono i giorni; oltre il termine iniziale AURA lo segnala (`analisi.termine`).
3. La sospensione segue l'art. 2 c. 7 della L. 241/1990: oltre 30 giorni AURA lo segnala (`norme.sospensione_massima`). Se l'ufficio fa invece ricominciare il termine dall'istanza completa, si cambia la data dell'istanza.
4. Senza importo vale il termine breve, 15 giorni.
5. Per l'istanza a cascata il 2% si misura sul contratto principale; la cascata non si somma al totale dei subappalti.
6. La quota PMI è sul totale subappaltato: AURA non conosce le prestazioni subappaltabili e non dice se il 20% è rispettato.
7. Senza data di avvio della procedura conta l'anno del contratto; per il 2023 si ipotizza il codice nuovo e lo si scrive.
8. Elenco iniziale dei documenti (`norme.DOCUMENTI_INIZIALI` e migrazione 0242): poi si cambia da «Elenco documenti».
9. Pagamento diretto proposto se segnato, o se non è indicato e l'impresa è micro o piccola.

## Limiti
AURA non verifica requisiti, DURC o antimafia. Registrare un silenzio-assenso resta una scelta della persona.
