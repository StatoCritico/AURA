"""Collegamento di AURA con ACDat (ambienti di condivisione dei dati, CDE) esterni secondo OpenCDE di buildingSMART
(24/12/2026, progettazione/aura_acdat.md): Foundation API, Documents API 1.0, BCF API 2.1 e 3.0.

- `rete.py`        richieste HTTP protette (SSRF, host ammessi, limiti), errori;
- `cliente.py`     le tre API; nessuna conoscenza di un prodotto particolare;
- `accesso.py`     credenziali cifrate, OAuth2 con PKCE, rinnovo dei token;
- `capacita.py`    che cosa offre davvero il servizio: solo letture, mai dati di prova;
- `segnalazioni.py`, `documenti.py`  allineamento e invii;
- `modelli.py`     tabelle (deploy/k8s/sql/0213_acdat.sql); `strumenti.py` strumenti del server MCP `mcp-acdat`.

Verso l'esterno va solo ciò che una persona ha visto in un'anteprima e confermato."""
