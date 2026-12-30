# Classi e insiemi di proprietà IFC

`ifc_classi.json.gz`: elenco delle classi di IFC4 (4.0.2.1) e IFC4X3 (4.3.2.0, IFC4X3_ADD2) che discendono da
`IfcRoot`, con classe padre, tipi predefiniti e, per ogni Pset/Qto standard, le classi a cui si applica, i nomi delle
proprietà, il tipo e i valori enumerati. Risorse geometriche, materiali e profili non ci sono (non discendono da
`IfcRoot`): i Pset che si applicano a loro restano nell'elenco dei Pset.

`nomi_it.tsv`: nomi italiani delle classi, solo dove il termine è quello corrente nella pratica tecnica o è pubblicato
in italiano nel dizionario IFC 4.3 di bSDD (colonna `fonte`). Per tutte le altre classi AURA mostra il nome IFC: una
traduzione dubbia farebbe più danno di un nome in inglese. Non sono traduzioni ufficiali di buildingSMART.

## Come si rigenera

    pip install ifcopenshell==0.9.0.post1
    python common/bim/dati/genera_classi.py

ifcopenshell (LGPL-3.0-or-later, https://ifcopenshell.org) serve solo a chi rigenera il file: non è una dipendenza di
AURA e il suo codice non è nel repository.

## Provenienza e licenze

- Schema IFC e modelli dei Pset: © buildingSMART International, https://technical.buildingsmart.org/standards/ifc/,
  licenza Creative Commons Attribuzione - Non opere derivate 4.0 (CC BY-ND 4.0,
  https://creativecommons.org/licenses/by-nd/4.0/). Qui ci sono **solo gli identificatori** dello standard (nomi,
  gerarchia, tipi, valori), che servono a scambiare file conformi: nessuna definizione, figura o testo della
  documentazione è stata copiata o tradotta. Le definizioni si leggono nella documentazione ufficiale:
  https://ifc43-docs.standards.buildingsmart.org/
- Lo schema XSD di IDS 1.0 (CC BY-ND 4.0) non è nel repository: i test usano la copia distribuita con `ifctester`, se
  installato.
- Le classi scaricate da bSDD (https://www.buildingsmart.org/users/services/buildingsmart-data-dictionary/) restano nel
  database dell'installazione, con la licenza dichiarata dal loro dizionario (campo `licenza`): non sono nel repository.

`cartiglio_aura.json` è il cartiglio predefinito delle tavole (copia identica in `bim/src/web/dati/`: lo controlla `bim/tests/foglio.test.js`).
`roboto-*.ttf` e `roboto_larghezze.json` sono un estratto di Roboto (Apache 2.0, vedi `bim/src/web/caratteri/LICENZA.txt`) per l'elenco degli
elaborati in PDF.
