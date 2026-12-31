# AURA – Accesso agli atti (31/12/2026)

Atti → Accesso agli atti: registro delle richieste, termini, controinteressati, copie oscurate, bozze. Permesso `atti.accesso`.
Codice: `common/accesso_atti`, `api/src/routers/accesso_atti.py`, `frontend/src/lib/ui/atti/accesso_*.dart`, migrazione 0247.

## Che cosa fa
- **Registro** con quattro tipi: documentale, civico semplice, civico generalizzato, atti di gara. Numero progressivo nell'anno.
- **Termini** ricalcolati a ogni lettura, con la spiegazione.
- **Controinteressati** proposti: affidatario, consorziata esecutrice, subappaltatori. Gli altri concorrenti della gara non sono in AURA e si scrivono a mano.
- **Documenti** scelti dal fascicolo del contratto, solo se chi lavora può vedere quel contratto (`common/ricerca_documenti.py`); il permesso si ricontrolla ogni volta.
- **Copia oscurata**: vedi sotto.
- **Bozze** (comunicazione ai controinteressati, accoglimento, parziale o differimento, diniego): testo fisso con i dati della richiesta, senza IA; si correggono in AURA e si scaricano in Word. Ciò che manca è scritto «Da verificare: …».
- Nessun invio, nessuna firma, nessuna attestazione.

## Copia oscurata
1. AURA legge il testo del PDF carattere per carattere; un Word diventa prima PDF.
2. Una pagina per volta propone i dati: regole fisse (codici fiscali, IBAN, recapiti) e modello di IA, con il testo dichiarato riservato (`common/riservatezza`). Se il modello non risponde lo dice.
3. Una persona sceglie «Copri» o «Lascia» **per ogni voce**; può aggiungere un testo, coprire o togliere una pagina. Finché resta una voce o una pagina da decidere la copia non si produce.
4. Il file nuovo nasce da zero con le sole immagini delle pagine, già coperte: niente testo, livelli, commenti, allegati o metadati dell'originale. AURA lo riapre e non lo dà se trova anche un solo carattere o un punto non coperto.
5. Se cambiano le scelte la copia si elimina; se cambia l'originale va rifatta l'analisi.

Non si producono, e AURA lo dice: fogli di calcolo, immagini, file `.p7m`, PDF protetti, altri formati, oltre 150 pagine. Una pagina scansionata senza testo si può solo coprire tutta, togliere o dare com'è dopo averla guardata.

## Riservatezza
I dati del richiedente stanno solo nelle tabelle `accesso_*`: fuori dal catalogo della Chat AI, dallo scadenzario e dal registro delle attività. Le bozze non sono atti di AURA per lo stesso motivo.
I dati proposti per l'oscuramento restano nel database finché il documento è collegato alla richiesta.

## Norme
In `common/accesso_atti/norme.py`, lette il 31/12/2026: [D.P.R. 184/2006](https://www.bosettiegatti.eu/info/norme/statali/2006_0184.htm), [D.Lgs. 33/2013, art. 5](https://www.codiceappalti.it/DLGS_33_2013/Art__5__Accesso_civico_a_dati_e_documenti/9890),
D.Lgs. 36/2023, [art. 35](https://brocardi.it/nuovo-codice-appalti/dei-principi-della-digitalizzazione-della-programmazione-della-progettazione/della-digitalizzazione-del-ciclo-di-vita-dei-contratti/art35.html) e [art. 36](https://leggeinchiaro.it/articolo-36-cp36-norme-procedimentali-accesso/).
[L. 241/1990, art. 25](https://www.brocardi.it/legge-sul-procedimento-amministrativo/capo-v/art25.html) (silenzio-rigetto) e [art. 116 c.p.a.](https://leggeinchiaro.it/articolo-116-processo-amministrativo/) (ricorso entro 30 giorni).
Normattiva non è stata letta direttamente.

| Termine | Norma |
|---|---|
| 30 giorni per rispondere, tutti i tipi | D.P.R. 184/2006 art. 6 c. 4; D.Lgs. 33/2013 art. 5 c. 6 |
| 10 giorni per chiedere la correzione, poi i 30 ricominciano (documentale e gara) | D.P.R. 184/2006 art. 6 c. 5 |
| 10 giorni ai controinteressati dalla ricezione | D.P.R. 184/2006 art. 3; D.Lgs. 33/2013 art. 5 c. 5 |
| Sospensione dalla comunicazione all'opposizione, **solo** generalizzato | D.Lgs. 33/2013 art. 5 c. 5 |
| Consegna dopo 15 giorni se accolta nonostante l'opposizione, solo generalizzato | D.Lgs. 33/2013 art. 5 c. 6 |
| Offerte e verbali non prima dell'aggiudicazione | D.Lgs. 36/2023 art. 35 c. 2 e 3 |
| Parti con oscuramento negato non prima di 10 giorni dalla comunicazione | D.Lgs. 36/2023 art. 36 c. 4 e 5 |

Gara avviata prima dell'1/7/2023: «regole non calcolate».

## Ipotesi da rivedere con l'ufficio
1. Il termine che cade in un giorno festivo non si sposta in avanti (`termini._piu`).
2. Per l'accesso documentale e di gara le opposizioni **non** sospendono i 30 giorni; AURA avvisa se non bastano.
3. Alle richieste sugli atti di gara si applicano i 30 giorni della L. 241/1990 (`termini.calcola`).
4. Con più controinteressati la sospensione va dalla prima comunicazione all'ultima opposizione o fine dei dieci giorni.
5. La comunicazione ai controinteressati non dice chi ha fatto la richiesta: c'è un «Da verificare» (`bozze.componi`).
6. Una richiesta conclusa non si elimina.
7. Vedono la scheda, all'inizio, Amministrativi e RUP (`common/gruppi.py`).

## Limiti
L'IA può non vedere un dato: la copia va sempre riletta. Il nero lascia capire quanto era lungo il testo. Il testo aggiunto dall'OCR in una scansione può essere fuori posto rispetto all'immagine: controllare che il nero cada sul punto giusto.
Non c'è la bozza dell'avviso al controinteressato quando si accoglie nonostante l'opposizione. Gli atti scritti in AURA si scelgono solo se sono nel fascicolo come file.
