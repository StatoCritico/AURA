# Coperture a falde nella vista «Modello» (23/12/2026)

Richiesta dell'utente: «occorrono funzioni per modellare le coperture a falde (che vanno riportate anche in manutenzione)».
La mappa è la stessa pagina in Mappa, Identifica, Manutenzione, Prev. incendi ed Energia: il pannello «Coperture» c'è in
tutte, e i tetti salvati si vedono in tutte. Disegna chi ha «Usa» su una di queste voci (o su una loro scheda).

## Uso
- **Tegola** (come prima): forma e inclinazione, clic su un edificio. In più, sull'ultimo edificio cliccato (contornato):
  **Ruota** gira la capanna di 90° o passa la falda unica al lato seguente; **Gronda** corregge la quota di gronda
  dell'archivio (metri dal suolo; vuota = archivio). Si salvano subito.
- **Disegna falde**: clic sull'edificio, poi «Nuova falda» (clic = vertice, doppio clic, Invio o clic sul primo vertice =
  chiude, Backspace, Esc) o «Parti dalla forma» (il tetto che si vede diventa falde modificabili). Aggancio a vertici,
  punti medi e lati della sagoma e alle altre falde (Alt: senza). Per ogni falda: lato di gronda (blu, clic su un lato per
  cambiarlo), pendenza 0-60°, quota di gronda. I vertici in comune si trascinano insieme (con Alt da soli), Canc toglie
  il vertice o la falda, Ctrl+Z torna indietro. Anteprima subito; si salva solo con **Salva**.
- Avvisi (non bloccano): sagoma scoperta, falde sovrapposte. La parte scoperta resta piana.
- Con le falde a mano, la tegola chiede un secondo clic prima di sostituirle.

## Dati
Migrazione **0149**: `tetti_scelti.giro` (0-3), `gronda`, `falde` (JSON); forma nuova `falde`. Senza la 0149 la mappa e la
tegola funzionano come prima e i comandi nuovi sono spenti (dopo la migrazione serve il riavvio dell'API, o 10 minuti).

`GET/PUT/DELETE /api/v1/patrimonio/mappa/tetti`, `POST …/importa`. Un tetto:
`{f, i, g, q, a: [{anello: [[lon, lat, z]], lato, pendenza, gronda}], u, t}` (forma, inclinazione, giro, gronda, falde);
PUT: `{chiave, forma, inclinazione, giro, gronda, falde}`. I file di EuGEnio (`f`, `i`) si importano ancora; con le falde a
mano `i` è la pendenza media pesata, per chi legge solo quella.

Piano di una falda: z(p) = gronda + distanza di p dalla retta del lato di gronda × tan(pendenza), positiva dalla parte della
falda. Controlli e quote dei vertici: `common/patrimonio/tetti.py` (al più 40 falde da 60 vertici, poligono semplice).

## Codice
- `web/mappa3d/aura_tetti.js`: calcoli (`window.AURA_TETTI.calcoli`) ed editor; `aura_modello.js`: pannello, tegola, rotte.
- Usa `window.AURA_IMPIANTI._calcoli` (schermo, suolo, semplice, interno, area): non toglierli. Mentre si modifica un
  impianto (`_I.bozza`) le falde sono sospese; mentre si disegnano le falde `A.stato.tegola` ferma tutto il resto.
- Corpo con un tetto scelto: `c.falde`, `c.falde3d`, `c.colmo`, `c.tetto` («falde» per quelle a mano), `c.fonteTetto =
  "scelto"`; `EUGENIO_VISTA3D._calcoli.faldeDi(c)` dà le falde esatte. `c.base.gronda` è la gronda corretta, `c.archivio`
  quella dell'archivio. Con le falde a mano la gronda del corpo è la quota più bassa delle falde, se è sotto l'archivio.

## Limiti
- Un impianto salvato con la vecchia quota resta a quella quota se la gronda si corregge di oltre 1 m: va aggiornato.
- Cortili: «Ruota» non ha effetto (tetto a distanza dal bordo); le falde a mano sì, disegnandole attorno.
- «Parti dalla forma» su piante a L o a T con la forma automatica dà falde un po' sovrapposte (è la stima di EuGEnio).
