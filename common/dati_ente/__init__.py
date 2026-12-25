"""Tabelle di patrimonio e contratti dell'ente, nel database di AURA (fonte autorevole; progettazione/aura_dati_ente.md).

- `db.py`: colonne presenti nello schema reale
  (v7 o v8, colonne aggiunte con script successivi);
- `modelli.py`: modelli ORM su una Base separata, fedeli a 01_struttura.sql (schema v6) con le
  migrazioni 07 (v7) e 08 (v8): AURA non crea né altera mai queste tabelle;
- `scrittura.py`: regole di scrittura (nessuna riga cancellata: si chiude valido_al; origine
  "aura"; modificato_da = utente AURA; codici dei contratti assegnati dai trigger);
- `prova.py`: tabelle su SQLite e un piccolo campione realistico, per i test.
"""
