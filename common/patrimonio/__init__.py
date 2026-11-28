"""Modulo Patrimonio di AURA (progettazione/aura_patrimonio.md): ambiti, comuni, sedi,
padiglioni, unità catastali e visure dell'AUSL della Romagna.

I modelli ORM stanno in `modelli.py` (tabelle delle migrazioni 0030–0031), separati da
`common/models.py` per non toccare il file condiviso con gli altri moduli; usano la stessa
`Base`, quindi `Base.metadata.create_all` li crea se il modulo è stato importato.
"""
