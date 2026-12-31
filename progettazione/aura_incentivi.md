# Incentivi tecnici (Contabilità → Incentivi tecnici)

Prima versione del 31/12/2026, da rivedere con chi segue gli incentivi. Migrazione `0243`, moduli in `common/incentivi`, rotte in
`api/src/routers/incentivi.py`, pagina in `frontend/src/lib/ui/contabilita/incentivi.dart`. Senza IA.

**Il regolamento dell'ente non c'è ancora.** Aliquote, quote e riduzioni di partenza sono inventate (`norme.PROVA`) e si scrivono solo premendo «Valori di prova».
Finché il regolamento ha «Valori di prova: sì», ogni rapporto e il prospetto (Word, ODT e in testa a Excel, ODS e CSV) dicono «da sostituire con il regolamento».

## Come si usa

1. **Regole**: regolamento con validità dal/al, aliquote per fascia, quote per funzione, riduzioni.
2. **Fondi**: dai contratti segnati «incentivi» si crea il fondo. Base, codice applicabile e importo del quadro economico si leggono dal contratto.
3. **Gruppo di lavoro**: AURA propone RUP, DL o DEC, CSE e i ruoli interni. Un incarico affidato a un professionista esterno non si propone. Chi aggiunge dichiara che sono dipendenti.
4. **Attività**: il responsabile attesta a mano periodo e percentuale svolta. La quota si fissa. Nessuno attesta la propria. Una macro non può farlo (`a_mano`).
5. **Liquidazione**: con le quote attestate si prepara il prospetto (Excel, Word, ODT). Dopo il pagamento si scrivono atto e data in «Quote liquidate», dove si importa anche lo storico.
6. **Persone**: totale dell'anno di competenza e controllo del limite.

## Il conto

`fondo = base × aliquota` (al massimo 2%) → 80% al personale, 20% a innovazione e formazione → meno le riduzioni → quota della funzione × parte della persona × percentuale
svolta. La quota **comprende** contributi dell'ente e IRAP: il lordo della persona si ottiene togliendoli. Arrotondamento per difetto, così la somma non supera mai il fondo.

## Norme (lette il 31/12/2026)

| Regola | Fonte | Dove sta |
|---|---|---|
| Fondo fino al 2% della base di gara; servizi e forniture solo con il DEC | D.Lgs. 36/2023, art. 45, c. 2 | `norme.LIMITI`, `analisi.conto` |
| 80% al personale, criteri di riparto e riduzione decisi dall'ente | art. 45, c. 3 | tabelle Regole |
| Il dirigente paga, sentito il RUP che attesta; limite annuo pari al trattamento economico lordo, +15% con il BIM | art. 45, c. 4 | `norme.LIMITI`, `calcoli.limite` |
| 20% a innovazione e formazione, non con fondi europei o vincolati; vi confluiscono le quote non attestate o oltre il limite | art. 45, c. 5 | `calcoli.calcola` |
| Elenco tassativo delle attività, con i «flussi informativi» | allegato I.10; D.Lgs. 209/2024, art. 81 | `norme.FUNZIONI` |
| Anche ai dirigenti, in deroga all'onnicomprensività, per le funzioni svolte dal 31/12/2024 anche in procedure già avviate; importi e numero dei beneficiari agli organi di controllo | D.Lgs. 209/2024, art. 16; D.L. 73/2025, art. 2, c. 1 - 1-quater, conv. L. 105/2025; ANAC, parere 38/2025 | `norme.DIRIGENTI_DAL` |
| Il 2% comprende contributi dell'ente e IRAP: interpretazione autentica dell'art. 45, c. 2, e dell'art. 113, c. 2, D.Lgs. 50/2016. Salvi gli effetti già prodotti a favore del personale; niente recupero a suo carico dell'IRAP già versata dall'ente | L. 242/2026, art. 1, c. 338 | `calcoli.scomponi` |

Testi consultati: codiceappalti.it e brocardi.it (art. 45, allegato I.10), parere ANAC 38/2025 (oice.it).

**Comma 338.** Letto il 31/12/2026 nel dossier dei Servizi studi di Camera e Senato sul disegno di legge (n. 793/6, volume II, pagine 89-91, 21/12/2026) e nel testo approvato dalla Camera
riportato da studiostefanizzi.it. Su Normattiva la pagina non si caricava: il testo in Gazzetta **resta da confrontare**. Le conseguenze in AURA:

- le quote già in un prospetto o liquidate, e lo storico importato, tengono gli importi scritti: cambiare aliquote o IRAP non le tocca e non nasce nessun avviso di recupero;
- le quote attestate ma non ancora in un prospetto si dividono con l'IRAP compresa. Se per quelle maturate prima dell'entrata in vigore valga la salvaguardia lo decide l'ufficio;
- l'IRAP delle amministrazioni pubbliche è l'8,5% (D.Lgs. 446/1997, art. 16, c. 2, citato nel dossier).

I contratti con procedura avviata prima del 1/7/2023 seguono l'art. 113 del D.Lgs. 50/2016: AURA scrive «regole non calcolate». Senza data di avvio vale il codice degli
appalti del contratto; se manca anche quello AURA chiede la data.

## Dati personali

Tutto sta dietro `contabilita.incentivi`, che di partenza vedono solo gli Amministrativi. Le tabelle con le persone (`modelli.CON_PERSONE`) non sono nel catalogo della Chat AI;
c'è solo il fondo per contratto. Lo stipendio non è richiesto: basta «Limite verificato dal personale»; l'importo è facoltativo. Il registro delle attività ha solo i numeri degli incarichi.

## Ipotesi da rivedere con l'ufficio

1. Aliquote per scaglioni, come le imposte (colonna «Aliquote» del regolamento: c'è anche «sull'intero importo»).
2. Base = importo a base di gara + oneri della sicurezza, senza opzioni (`analisi.base_di`; si corregge nel fondo).
3. Contributi dell'ente 23,80%: valore di prova (tabella Regolamenti). L'IRAP all'8,50% è l'aliquota di legge.
4. Il regolamento è quello in vigore alla data di avvio della procedura.
5. Le riduzioni per ritardo e costi si sommano e tolgono solo dalla parte del personale; le percentuali ingiustificate le scrive il responsabile nel fondo.
6. L'anno di competenza è quello in cui l'attività si conclude.
7. Un'attività su più anni è divisa in più incarichi, ognuno con la sua «parte».
8. Una quota che farebbe superare il limite resta ferma per intero: AURA non la divide.
9. Dirigenti: tutta l'attività deve essere dal 31/12/2024; se è cominciata prima si divide in due incarichi e si attesta solo il secondo.
10. Senza verifica del limite il prospetto si può preparare, ma lo dice riga per riga.
11. Per i contratti finanziati con fondi «a destinazione vincolata» (Finanziamenti → Fonti) il 20% non si accantona.
12. Può attestare chiunque abbia «Usa» sulla scheda, tranne il diretto interessato: da limitare ai responsabili, se serve.

## Limiti

- AURA non tiene il conto di come si spende il 20%, né delle quote che vi confluiscono: mostra solo «Non assegnato».
- Non ci sono la quota alla centrale di committenza (comma 8) e gli incentivi del D.Lgs. 50/2016.
- Il quadro economico si legge e si confronta, non si scrive.
