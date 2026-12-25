"""BIM (24/12/2026, progettazione/aura_bim.md): modelli IFC delle sedi, segnalazioni BCF, verifiche, giornale dei lavori.

- modelli.py    tabelle (deploy/k8s/sql/0210_bim.sql)
- archivio.py   file: caricamento a pezzi, versioni, allegati; mai fuori dalla cartella «bim»
- cliente.py    client del servizio `bim` (conversione, clash, confronto)
- esplora.py    ricerche sull'indice degli elementi e loro esportazione
- bcf.py        lettura e scrittura di BCF 2.1 e 3.0
- verifiche.py  parametri, esiti e segnalazioni che ne derivano
- giornale.py   giornale dei lavori (D.Lgs. 36/2023, allegato II.14, art. 12)
"""
