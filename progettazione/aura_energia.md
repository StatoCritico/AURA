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

## Cartella «energia» (proposta del 23/12/2026, da approvare)
Prima l'argomento, poi il codice della sede: ogni archivio ha un solo posto e il percorso scritto in AURA non cambia quando cambia lo stato.

```
ENERGIA/
  APE/<SEDE>/                     attestati, con superati/
  Diagnosi/<SEDE>/                ultima revisione: <SEDE>_DE_REVnn_AAAA-MM-GG.pdf
  Diagnosi/<SEDE>/superate/       revisioni precedenti
  Interventi/<ANNO>_<SEDE>_<nome>/
  Impianti/<SEDE>/<impianto>/     pratiche, GAUDI, collaudi (campo «Cartella dei documenti»)
  Officine/<codice ditta>/
  Convenzioni/<nome>_<lotto>/     moduli di adesione inviati
  GSE/  CER/  ARERA/<ANNO>/  Regione/<ANNO>/
  Clienti nascosti/<SEDE>/
  curve/                          la scrive AURA: non modificare a mano
```
Una diagnosi da verificare sta già al posto dell'ultima revisione: lo stato lo dice AURA, il file non si sposta quando è verificata.
