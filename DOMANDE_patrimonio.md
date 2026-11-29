# Patrimonio – domande aperte e ipotesi

## Per l'utente

1. **Export NocoBase**: servono i file (CSV/xlsx) di ambiti, comuni, sedi, padiglioni, catasto.
   *Ipotesi*: titoli di colonna come in `deploy/manutenzione/nocobase_patrimonio.yaml` (da
   correggere); ciò che non è mappato finisce in `extra` e si vede nella colonna "Altri dati".
2. **Ambiti**: sono i quattro territori (Ravenna, Forlì, Cesena, Rimini) o altro (distretti)?
   *Ipotesi*: un comune appartiene a un solo ambito; la sede ha comunque il suo `ambito_id`.
3. **Tipologie**: "Immobili", "Terreni", "Immobili da reddito" sono esclusive? Un fabbricato
   dismesso resta nella sua tipologia? *Ipotesi*: tipologia unica per sede; i dismessi
   compaiono solo in "Fabbricati dismessi" (immobili e da reddito con `dismesso`), i terreni
   dismessi restano in "Terreni".
4. **Più particelle per sede**: *ipotesi* foglio/particella principali + `altre_particelle`
   ("12/45; 12/46"), usate per visure e per assegnare le unità catastali alla sede.
5. **Visure automatiche**: EuGEnio ha lasciato visura-api *non attivo* finché l'Agenzia delle
   Entrate non chiarisce i termini d'uso dell'automazione di SISTER (richiesta del 16/11/2026).
   Va bene attivarlo per l'AUSL, con quale utenza SISTER/SPID e chi approva le notifiche?
6. **Visure storiche**: visura-api non le offre. Si scaricano a mano da SISTER in PDF nella
   cartella del catasto (il lettore le legge) o si estende il servizio?
7. **Codice fiscale dell'ente** per riconoscere le unità intestate all'AUSL
   (`PATRIMONIO_CF_ENTE`, es. 02483810392): confermare.
8. **Mappa di base**: le tessere OpenStreetMap pubbliche hanno una policy d'uso; l'AUSL ha un
   server di tessere o un abbonamento? (`PATRIMONIO_TESSERE_MAPPA`)
9. **LibreOffice nel browser**: la griglia con "Apri in LibreOffice" basta, o si vuole anche
   Collabora Online (vedi progettazione, opzione (a))?
10. **Rendicontazioni**: cosa dovranno contenere?

## Per il coordinatore / altri agenti

- `api/src/auth/gruppi.py` (amministrazione): uso `richiede_voce('patrimonio', 'mostra'|'usa')`
  come **decoratore Flask** applicato dentro `autenticato(modulo=None)` (cioè con `g.utente` già
  impostato). Se è una funzione diversa, adattare `_accesso()` nel router.
- `common/percorsi.py` (amministrazione): attesa `percorso(chiave, *, sessione=None,
  ente_id=None) -> str | Path | None`, anche async; chiave `catasto`. In mancanza: variabili
  `AURA_CATASTO_DIR` → `AURA_ARCHIVIO_CONTRATTI/catasto` → `ARCHIVIO_DIR/catasto`.
- `common/visure.py` (integrazioni): non presente nel mio ramo; uso un client minimale
  (`common/patrimonio/visura_client.py`: `salute()`, `richiedi(...) -> [request_id]`,
  `esito(request_id)`). Da unificare quando c'è.
- `home_shell.dart`: collegare `PatrimonioPage` (`ui/patrimonio/patrimonio_page.dart`,
  costruttore `const PatrimonioPage()`).
- `NOTICE`: aggiungere l'attribuzione di EuGEnio per il lettore delle visure portato
  (`common/patrimonio/lettore_visure/`, AGPL-3.0): «EuGEnio © 2026 Paolo Bianco – Stato Critico –
  https://eugenio.statocritico.it».
- Variabili d'ambiente nuove (API): `VISURA_API_URL`, `VISURA_API_STORICHE`, `PATRIMONIO_CF_ENTE`,
  `AURA_CATASTO_DIR`, `PATRIMONIO_TESSERE_MAPPA(_ATTRIBUZIONE)`, `PATRIMONIO_ORTOFOTO_WMS`,
  `PATRIMONIO_ORTOFOTO_LIVELLO`, `PATRIMONIO_ORTOFOTO_ATTRIBUZIONE`, `PATRIMONIO_CATASTO_WMS`
  (da aggiungere a ConfigMap/compose). L'API deve poter uscire verso i server di tessere/WMS.
- Il frontend è stato provato con Flutter 3.50 (scaricato nel container): con 3.38 verificare
  che `trina_grid 2.4` (dipende da `shadcn_ui`) risolva le dipendenze.
