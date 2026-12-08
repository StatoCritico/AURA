"""Archivi → Webhook (progettazione/aura_bitrix.md): webhook in uscita configurati
dall'amministratore. Per ora un tipo, Bitrix24: AURA alimenta il RUP dei contratti in Bitrix24
(l'anagrafica dei RUP autorevole è in AURA), mai il contrario.

- `modelli.py`: tabelle `webhook` e `webhook_giri` (0095), mappatura e valori predefiniti
  (le stesse regole delle copie notturne), `configurato()` per il registro delle funzioni;
- `bitrix24.py`: client REST con limite di velocità e `batch`, prova di connessione;
- `rup.py`: confronto e scrittura dei campi RUP degli elementi;
- `giri.py`: accodamento ed esecuzione dei giri (worker), controllo delle uscite.
"""
