# AURA – Energia: mappa degli impianti di produzione

Autoproduzione → «Mappa» (23/12/2026): gli impianti di `energia_impianti` si localizzano e si disegnano sull'edificio 3D
della mappa del Patrimonio. Fotovoltaico e solare termico sono **superfici** (tetto, terra, pensilina; più d'una per
impianto), cogenerazione, trigenerazione, fuel cell e altro sono un **punto** (interrato, a terra, in copertura).

## File

| Parte | File |
|---|---|
| Controlli, posa, aree, stima | `common/energia/geometria.py`; gemelli `frontend/src/lib/ui/energia/fv_calcoli.dart` e `frontend/src/web/mappa3d/aura_fv.js`, stessi casi in `frontend/src/test/dati/fv_posa.json` |
| Rotte | `api/src/routers/energia_impianti.py` |
| Mappa | `frontend/src/web/mappa3d/aura_impianti.js` (protocollo in testa al file), moduli in 3D `aura_fv.js`, stile in `mappa.css` |
| Pagina | `frontend/src/lib/ui/energia/mappa_impianti.dart`, finestra di conferma `conferma_disegno.dart` |
| Prove | `common/tests/test_energia_mappa.py`, `api/tests/test_energia_mappa_api.py`, `frontend/src/test/energia_mappa_test.dart` |

## Rotte (`/api/v1/energia/impianti`)

| Rotta | Cosa fa | Permesso su Autoproduzione |
|---|---|---|
| `GET /mappa[?sede_id=]` | impianti con la geometria e quelli da disegnare | mostra |
| `PUT /<id>/geometria` | `{geometria, fv_tipologia?, potenza_kw?}`: controlla, calcola le aree, salva; risponde con gli avvisi | usa |
| `POST /disegna` | `{tipo, sede_id, denominazione, stato?, fv_tipologia?, potenza_kw?, geometria}`: impianto nuovo con il disegno, una transazione, regole della griglia (`registro.prepara`) | usa |
| `DELETE /<id>/geometria` | toglie il disegno (la riga dell'impianto resta) | usa |

`geometria`: `{"tipo": "superfici", "superfici": [{anello, quota_m, altezza_m, posa, inclinazione, azimut, area_m2,
area_moduli_m2}], "area_m2", "area_moduli_m2"}` oppure
`{"tipo": "punto", lon, lat, livello, quota_m}`.

- `quota_m` = metri dal suolo del piano d'appoggio (il tetto; 0 a terra e per le pensiline); `altezza_m` = dal piano
  d'appoggio al filo dei moduli, al bordo più basso se sono inclinati (pensilina: 2,5-5 m; aderente: distacco dalla falda).
- `azimut` = verso in cui scendono i moduli: 0 nord, 90 est, 180 sud.
- Il server rifiuta: lati che si incrociano, meno di 3 o più di 200 vertici, più di 20 superfici, area sotto 1 m²,
  coordinate fuori dall'Italia o a più di 2 km dalla sede, tetto senza quota, forma diversa dal tipo di impianto. Avvisa
  soltanto: superfici sovrapposte, sede senza coordinate (distanza non controllata).
- `area_m2` è l'area **in pianta** (ellissoide WGS84), `area_moduli_m2` quella vera dei moduli. Le calcola il server.
- `potenza_kw` nelle rotte è la potenza **confermata dall'utente**: termica (`potenza_termica_kw`) per il solare termico,
  elettrica per gli altri. Se manca, l'archivio non cambia. `stima_kw` nelle risposte è solo la stima.

## Posa, aree e potenza stimata

| Scelta nella pagina | tipologia | `posa` | Predefiniti | `area_moduli_m2` | kWp stimati |
|---|---|---|---|---|---|
| Tetto piano | tetto | `piano` | orizzontale, 0,3 m | pianta | pianta × 0,2 |
| Tetto piano, inclinazione > 0 | tetto | `file` | verso sud | somma delle file | pianta × 0,1 |
| Aderente alla falda | tetto | `aderente` | letti dalla falda, distacco 0,15 m | pianta ÷ cos i | moduli × 0,2 |
| A terra | terra | `file` | 30° verso sud, 0,8 m | somma delle file | pianta × 0,1 |
| Pensilina | pensilina | `piano` | 5° verso il lato lungo più a sud, 3 m; al più 20° | pianta ÷ cos i | moduli × 0,2 |

- La tipologia è dell'impianto, la posa della singola superficie: sullo stesso tetto possono starci parti piane e aderenti.
- File: moduli lunghi 2,3 m lungo la pendenza; passo tale che a mezzogiorno del solstizio d'inverno (sole a 90° − latitudine
  − 23,44°) una fila non faccia ombra alla successiva, almeno 0,5 m fra due file. Si parte dal bordo a valle; il poligono
  taglia le file.
- Tetto cliccato con falde (vista Modello): si propone «aderente»; altrimenti «piano». Inclinazione e azimut sono quelli
  della falda con la parte più grande del disegno; «Leggi dalla falda» li rilegge, e restano modificabili.
- Disegni senza `posa`: a terra file, pensilina piano, sul tetto aderente se c'è l'inclinazione (o la falda nel Modello).

## Conferma della potenza e «Nuovo disegno»

- La stima non si scrive mai da sola. Al salvataggio la finestra chiede la potenza se quella in archivio è vuota (proposta:
  la stima) o se la stima è cambiata (predefinito: tenere l'archivio).
- «Nuovo disegno» parte senza impianto. Al salvataggio: **nuovo impianto** (sede proposta: la più vicina non dismessa entro
  2 km; nome proposto; stato studio) o **impianto esistente** (elenco cercabile, prima quelli della sede e non disegnati).
- Tracce: `DISEGNATO` (con la potenza nuova e precedente), `CREATO_DALLA_MAPPA`, `TOLTO_DALLA_MAPPA`.
- Cambiando scheda di Energia o sottoscheda di Autoproduzione con un disegno non salvato si chiede conferma
  (`TabControllerGuardato` in `sottoschede.dart`); cambiando voce del menu no.

## Come si disegna

- In 2D sulla foto; in 3D e nel «Modello» sul piano del tetto cliccato. MapLibre legge i clic solo al suolo: con la mappa
  inclinata il tetto risulterebbe spostato di metri, quindi `aura_impianti.js` interseca la visuale con il piano alla quota
  dell'edificio (nel Modello con la falda).
- La quota del tetto è l'altezza del corpo negli archivi 3D; dove manca la scrive l'utente. Se la superficie tocca corpi
  di altezza diversa lo si dice.
- Moduli in 3D: livello «custom» di MapLibre (`imp-fv`, WebGL 2, profondità condivisa con edifici e three.js), con trama dei
  moduli, spessore, faccia sotto e sostegni. Aderente: il disegno è ritagliato su ogni falda di `faldeDi(c)` (anche quelle
  disegnate a mano) e staccato del distacco. Piano o file su un tetto a falde: stanno sopra il punto più alto del tetto.
  Nella vista 3D, dove i tetti sono piatti, i moduli aderenti si vedono inclinati con il bordo basso sul tetto.
- I clic sui moduli si cercano per geometria (MapLibre non interroga i livelli custom). Senza WebGL 2: lastre orizzontali e
  quadretti di 1 m sulle falde, come prima.
- Vertici, lati e segnaposto stanno in un SVG proiettato alla quota giusta sopra la mappa.
- Stato: studio e progetto chiari e tratteggiati, lavori e allacciamento con il bordo arancione, esercizio pieno, dismesso
  grigio.

## Limiti

- Le file sono tagliate dal bordo del disegno: i moduli ai lati possono essere frazioni, e la potenza è una stima d'area.
- Se la quota scritta a mano differisce di oltre 1 m da quella del corpo, nel «Modello» la superficie non segue il tetto.
- Volumi tecnici, camini e lucernari non si evitano: si disegnano più superfici.
- Bordi e segnaposto si vedono anche attraverso gli edifici; un impianto interrato è un disco al suolo.
- Terreno piatto; senza archivio 3D di EuGEnio nella zona non ci sono edifici né quote automatiche.
- L'ortofoto non è corretta per l'altezza degli edifici: un tetto alto può apparire spostato rispetto alla pianta.

## Deciso dall'ufficio (23/12/2026)

Densità 0,2 e 0,1 kWp/m²; potenza sempre con conferma; solare termico come superficie, «Altro» come punto.

## DA VERIFICARE

- Altezze, distacco, inclinazione di partenza della pensilina (5°) e lunghezza del modulo (2,3 m): valori di partenza.
