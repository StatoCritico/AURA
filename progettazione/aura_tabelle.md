# AURA – Tabelle con i comandi di Excel (28/12/2026)

Richiesta: comandi di Excel nella barra e nel tasto destro (non quelli di formattazione), filtro automatico, doppio clic come nelle celle di Excel, «Vai a
scheda» come pulsante e voce del menu.

## Pezzi

| File | Che cosa fa |
|---|---|
| `ui/comune/excel.dart` | `FoglioExcel` (che cosa sa fare una tabella), `ComandiExcel`, `BarraExcel`, `menuExcel`, `tastoExcel`, copia e incolla in TSV come Excel, serie |
| `ui/comune/filtro_excel.dart` | filtri per colonna: valori, ricerca, condizioni; confronto di numeri e date in formato italiano |
| `ui/comune/tabella_lettura.dart` | gli stessi comandi, senza scrittura, attorno a una `DataTable` |
| `ui/patrimonio/griglia.dart` | adattatore per trina_grid |
| `ui/comune/tabella_scheda.dart` | adattatore per `TabellaScheda` |

## Regole

- Un clic seleziona e battendo si scrive sopra; doppio clic, F2 o un secondo clic sulla cella attiva entrano nel testo.
- Trascinando il quadratino un valore solo si ripete; due o più numeri o date a passo costante continuano la serie.
- Un'incolla o un riempimento è un solo passo di Annulla. Oltre 200 celle si chiede conferma. Le celle non modificabili si saltano.
- Con «Mostra», e negli elenchi di persone, si copia una cella per volta: copiare tutto equivarrebbe a scaricare (vedi `CONTRIBUTING.md`).
- Il filtro guarda il valore come si legge. Le righe filtrate non si toccano incollando o riempiendo. Le righe «Totale» restano in fondo.

## Fuori

Elenchi fatti a mano (non tabelle), Trasparenza → Anticorruzione → Elenco (tabella a pagine), prospetti fissi di Metodologia, versioni del quadro economico e RUP.
