# AURA – Energia (23/12/2026)

La voce Energia ha 15 schede. Un documento per area:

| Area | Schede | Migrazione | Documento |
|---|---|---|---|
| codici | Collegamenti → Codici delle sedi | 0140 | qui |
| edifici, interventi, produzione | APE, Diagnosi, Interventi, Clienti nascosti, Autoproduzione, Officine | 0141, 0142, 0150 | `aura_energia_edifici.md`, `aura_energia_mappa.md` |
| forniture | Contatori, Utenze | 0143 | `aura_energia_forniture.md` |
| curve | Curve di carico | 0144 | `aura_energia_curve.md` |
| cer, gse, arera, rendicontazioni | CER, GSE, ARERA, Rendicontazioni | 0145-0147 | `aura_energia_cer.md` |
| collegamenti | Collegamenti (Elyx, Ento), `mcp-energia` | 0148 | `aura_energia_collegamenti.md` |
| tetti (mappa) | vista Modello di ogni mappa | 0149 | `aura_tetti_falde.md` |

## Come è fatta
- `common/energia/registro.py`: `AREE` elenca i moduli; ognuno può avere `TABELLE` (modello, scheda, ordine, etichetta), `prepara` (regole
  prima del salvataggio), `dopo`, `scheda_sede` (sezioni della scheda), `IMPORTATORI`. Una tabella nuova si aggiunge solo nel suo modulo.
- Le tabelle si leggono e si scrivono con le rotte e la griglia del Patrimonio (`/api/v1/patrimonio/<tabella>`): permessi, storico,
  esportazione, mai cancellazioni (`valido_al`).
- Permessi: ogni dato segue la sua scheda. I selettori (`/voci`: id e nome) bastano con una scheda qualsiasi di Energia.
- Importazione: `POST /api/v1/energia/importa`. Un codice sconosciuto non si indovina: AURA propone, l'utente sceglie, la scelta resta in
  `energia_codici_sede`. I codici vecchi trovati nel file valgono subito per le righe seguenti dello stesso file.

## Da decidere o completare
- Comunicazioni annuali alla Regione: contenuto e modello da indicare (oggi solo il registro).
- Elyx ed Ento: servono le API. Formato di caricamento dei consumi: da prendere da EuGEnio.

## Cartella «energia»
APE e diagnosi (deciso dall'ufficio il 23/12/2026): tutti insieme, **una cartella per ambito**, senza sottocartelle; i primi caratteri
del nome sono il codice della sede e la data di emissione, così l'ordine alfabetico è anche quello del tempo.

```
ENERGIA/
  APE_DE/<N>_<ambito>/            1ABC_260519_DE_REV01.pdf   1ABC_250201_APE.pdf   1ABC_260603_DE_<padiglione>.pdf
  curve/                          la scrive AURA: non modificare a mano
```
Le superate restano accanto alle altre: lo stato lo dice AURA. Le altre cartelle (interventi, impianti, officine, convenzioni, GSE, CER,
ARERA, Regione, clienti nascosti) sono da decidere.

## Padiglioni autonomi (0152)
Alcuni padiglioni sono edifici autonomi: contatori, APE e diagnosi loro. In Patrimonio → Padiglioni si segna «Autonomo per l'energia»
con la superficie. Un documento con il padiglione vale solo per quel padiglione, uno senza vale per la sede; nella copertura il padiglione
ha una riga sua sotto la sede (`situazioni` in `common/energia/edifici.py`). La superficie della sede non si riduce di quella dei
padiglioni. Se tutti i padiglioni sono autonomi la sede risulta «valutata per padiglioni». Gli importatori leggono la colonna facoltativa
«padiglione» (codice, ultimi 3 caratteri o nome).
