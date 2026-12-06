"""Monitoraggio normativo di AURA (progettazione/aura_monitoraggio.md, funzione A6 della relazione
«Funzioni di BetterCallClaude Italia utili ad AURA – rev. 2»):

- `avvisi`: quando normattiva-sync salva un nuovo testo di un articolo, avviso a chi usa la norma
  (autore delle bozze che la citano e RUP del contratto), uno per persona per giro, con le
  differenze tra vecchio e nuovo testo;
- `temi`: temi sorvegliati (articoli e atti collegati, parole chiave) con iscritti; il giro
  periodico del worker raccoglie le novità, le fa classificare dal modello linguistico interno
  («materiale» o no) e manda il riepilogo agli iscritti.

Modelli ORM in `modelli` (deploy/k8s/sql/0089 e 0090), separati da common/models.py per non
intrecciare le modifiche delle diverse aree.
"""
