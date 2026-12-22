# AURA – modelli Excel (22/12/2026)

Un modello di atto con il blocco `foglio` produce un foglio di calcolo invece di un testo. Domande, dati, fasi,
cartella di salvataggio e versioni sono quelli di tutti i modelli; cambiano i formati: **xlsx, ods, pdf, pdfa**
(niente ODT/DOCX, niente versione con omissis).

## Il blocco `foglio`

```yaml
foglio:
  celle:
    E4: "{{oggetto_contratto}}"            # solo un segnaposto: conserva il tipo (numero, data, percentuale)
    B63: "{{uo_citta}}, {{data_adozione}}" # testo con segnaposto
    I27: "={{lavori_22}}-I29-I28"          # comincia con «=»: formula, con i dati scritti come numeri
    J27:                                   # casi come nei derivati: vale il primo vero, altrimenti cella vuota
    - {se: ha_iva10, valore: "{{lavori_10}}"}
    - {valore: "=0"}
    "Altro foglio!C7": "{{cig}}"
  elenchi:                                 # campo «elenco» scritto riga per riga
  - {campo: certificati_precedenti, se: ha_precedenti, riga: 25, massimo: 13, colonne: {B: data, C: importo}}
  contenuto: UEsDB...                      # file .xlsx di partenza in base64 (massimo 5 MB)
```

- Ogni campo usato nelle celle deve stare anche in un capoverso delle fasi: è così che AURA lo chiede.
- Dato obbligatorio mancante: `[[campo]]` nella cella, `#N/D` nelle formule; non diventa mai uno zero.
- Il testo scritto da chi compila resta testo anche se comincia con «=».
- Tipo di campo nuovo **percentuale**: si scrive 21,2 e nella cella va 0,212 (formato percentuale nel file).

## Come funziona

`common/foglio.py` modifica l'XML delle sole celle indicate: logo, bordi e stampa restano quelli del file (openpyxl
senza Pillow perde le immagini). Il converter (LibreOffice) calcola le formule: per xlsx i risultati si copiano accanto
alle formule, che restano; ods e PDF sono la conversione. Se il converter non risponde, l'xlsx esce lo stesso e i
calcoli li fa Excel all'apertura. Il converter apre i fogli con le impostazioni italiane (numeri 1.234,56).

## Preparare un file di partenza

1. Togliere i dati veri e lasciare formule, formati e intestazione.
2. Usare solo funzioni che ha anche LibreOffice: niente LAMBDA, LET, CERCA.X, FILTRO. Per gli importi in lettere,
   un foglio nascosto con i numeri da 0 a 999 e INDICE.
3. Le celle da compilare non devono avere formule condivise (AURA lo segnala).
4. `python deploy/manutenzione/foglio_modello.py inserisci MODELLO.yaml FILE.xlsx` (con `estrai` si ottiene il file).
