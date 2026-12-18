# Fasi dei contratti – file di lavoro

`fasi_contratti_v06.xlsx` è l'elenco delle **fasi dei contratti** di AURA: le cartelle `NN_Fase` dentro la
cartella di ogni contratto dell'archivio CONTRATTI (`CONTRATTI\AA\X\AAXNN_SIGLA_OggettoBreve\23_Aggiudicazione`).
È la versione **v06 del 18/12/2026**, che sostituisce le v04 (regole del 9/11/2026) e la v05 dell'11/12/2026
(mai applicata in AURA).

## A cosa serve

- In AURA le fasi si vedono in **Atti → Fasi** e nel menu «Fase» di **Nuovo atto**: un atto creato per un
  contratto e una fase si salva in `<cartella del contratto>/<NN_Fase>`.
- I **gruppi** (colonna «Blocco») servono a presentare le fasi.
- La colonna **«Gestione»** decide, fase per fase, **chi gestisce ed elimina gli atti**: `Amministrativi` (gli
  Amministrativi, di qualunque contratto: oggi l'Affidamento 00-29, 44 Ordini e 45 Fatture), `RUP` (il RUP del
  contratto: oggi Progettazione, il resto dell'Esecuzione, Chiusura e Archivio), `Mista` (entrambi: oggi 41 Modifiche,
  42 Opzioni, 43 Varianti). L'amministratore di AURA elimina sempre tutto.
- AURA riconosce **solo** le cartelle con il nome esatto della colonna «Nome cartella» (maiuscole e minuscole
  indifferenti) e crea solo quelle. Le cartelle con altri nomi (v04 come `09_Atto`, v05, varianti come `Contabilità` o
  `Z_ARCHIVIO`) non sono fasi per AURA: la cronologia del contratto non le legge e le elenca in un avviso. Finché le
  fasi non sono stabili le versioni vecchie si abbandonano: le cartelle esistenti le sposta a mano l'ufficio, fuori da
  AURA, con il foglio «Corrispondenza». Le parole chiave della colonna H per ora restano nel file come promemoria,
  ma AURA non le usa.

## Chi lo modifica

L'Ufficio tecnico (fasi di affidamento) e i **colleghi RUP** (fasi di progettazione ed esecuzione). Anche la colonna
«Gestione» la possono cambiare i colleghi (si sceglie dall'elenco della cella). Si modifica il
file in questa cartella, una copia alla volta, e si scrive nella colonna «Contenuto» o in fondo al foglio il motivo
di una modifica non ovvia.

## Come una modifica arriva in AURA

AURA **non legge il file direttamente**. Quando il file cambia:

1. il file modificato si manda al coordinatore (o si mette qui con un commit);
2. il coordinatore prepara una **nuova migrazione** SQL (dopo `deploy/k8s/sql/0108_fasi_v06.sql`) e aggiorna
   l'elenco in `common/fasi_contratti.py` (`FASI_V06`, `CORRISPONDENZA`, `GRUPPI`). Se cambia **solo** la colonna
   «Gestione» non serve una migrazione (la regola sta nel codice, non nel database), ma serve comunque una **nuova
   versione del codice** di AURA (immagine api) perché la modifica valga;
3. il test `common/tests/test_fasi_contratti.py` confronta il file, l'elenco nel codice e la migrazione: se il file
   cambia senza la migrazione, il test fallisce e la differenza si vede subito;
4. la migrazione si applica sul server con le istruzioni dell'aggiornamento (passo B).

Regole da rispettare: un codice per fase (`00`-`99`), nome cartella `NN_Nome` con il **trattino basso** nei nomi
composti (`12_Busta_Amm`), codici non usati segnati `(libero)`; un codice già usato da una fase non si riassegna a
un'altra fase senza dirlo (gli atti esistenti restano legati alla fase, non al numero).

## Colonne del foglio «Fasi_v06»

| Colonna | Significato |
|---|---|
| Codice | numero della fase, 00-99 (`LV` = cartella `_Lavoro`, fuori numerazione: non è una fase) |
| Nome cartella | nome esatto della cartella; `(libero)` = codice libero per una fase futura (non è una fase) |
| Blocco | gruppo: Affidamento (00-29), Progettazione (30-39), Esecuzione (40-60), Chiusura (91-98), Archivio (99) |
| Contenuto | cosa va nella cartella; in AURA è la descrizione della fase |
| Codice v04 | la fase delle regole del 9/11/2026 da cui deriva («01 (parte)» = parte del suo contenuto; «—» = nuova) |
| Fase Bitrix (Lavori) / (Servizi) | la fase di Bitrix24 corrispondente nelle due pipeline, se c'è (in AURA solo informativa) |
| Parole chiave riconosciute nei nomi attuali | parole, separate da virgole, che descrivono i nomi delle cartelle esistenti; dal 18/12/2026 **AURA non le usa** (riconosce solo i nomi v06 esatti): restano come promemoria |
| Codice v05 | il codice della stessa fase nella v05 dell'11/12/2026 |
| Gestione | chi gestisce ed elimina gli atti della fase: `Amministrativi`, `RUP` (del contratto) o `Mista` (entrambi); vuota per i codici liberi e `_Lavoro` |

Il foglio **«Corrispondenza»** dice, per ogni cartella v04, la cartella v05 e la v06: serve all'ufficio per spostare
a mano le cartelle sul disco e alla migrazione 0108, che ha spostato così le fasi già in AURA (e gli atti legati a loro).
