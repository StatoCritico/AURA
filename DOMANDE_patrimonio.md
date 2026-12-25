# Patrimonio – domande aperte e ipotesi

## Per l'utente

1. **Superato (29/11/2026)**: AURA lavora direttamente sulle tabelle di NocoBase su datitec
   (progettazione/aura_dati_ente.md): niente export né import, niente tabelle parallele.
2. **Ambiti**: i sei ambiti della tabella `ambiti` di NocoBase (numero 1-6 = primo carattere
   del codice sede).
3. **Sottomenu delle sedi (mappatura scelta, da confermare)** sulle colonne reali `tipo`,
   `possesso`, `dismessa`:
   - *Immobili* = `tipo = edificio` e `dismessa = 0` (tutti i possessi);
   - *Terreni* = `tipo = terreno` (anche dismessi: la colonna Dismessa lo dice);
   - *Immobili da reddito* (**risolto il 29/11**: campo apposito `sedi.da_reddito`, migrazione v10
     `deploy/datitec/10_migrazione_v10_immobili_reddito.sql` + `registra_aura_v10.py`; finché manca la sottovoce è vuota).
     Ipotesi superata: `tipo = edificio`, `dismessa = 0`, `possesso = proprieta`
     (patrimonio **disponibile**: il vincolo CHECK prevede `indisponibile` per gli immobili
     istituzionali). **Attenzione**: nei dati del 24/10 nessuna sede è `indisponibile` e 128
     edifici sono `proprieta`, ospedali compresi: finché l'ufficio non segna come
     `indisponibile` gli immobili usati dall'AUSL (o non decide un altro criterio, per esempio
     una colonna nuova in NocoBase o una `destinazione` "da reddito"), questa sottovoce mostra
     tutti gli edifici in proprietà. Quale criterio preferisce?
   - *Fabbricati dismessi* = `tipo = edificio` e `dismessa = 1`;
   - i 6 raggruppamenti territoriali (`nTTT`) non sono in nessuna sottovoce né nella Mappa (entità
     di area, senza luogo fisico): si vedono solo nei selettori.
4. **Più particelle per sede**: ora sono le righe della tabella `catasto` di NocoBase (una per
   unità, `principale` marca quella della sede); le visure si chiedono per ogni particella.
5. **Visure automatiche** – *nuovo stato (19/12/2026)*: niente utenza SISTER automatica. Decisione dell'utente:
   **accesso assistito** con lo SPID o la CIE di chi usa AURA (Patrimonio → Visure → Accedi; il servizio
   `visure-sister` mostra la pagina dell'Agenzia, AURA non vede né conserva le credenziali), canali `sister`
   (convenzione dell'ente) e `personale` (Consultazione personale, per le prove). Resta aperto: **come è
   convenzionata l'AUSL con SISTER** (profilo, chi è abilitato) e la conferma dei termini d'uso dell'Agenzia
   (richiesta del 16/11/2026). Contratto: `progettazione/aura_visure_sister.md`.
6. **Visure storiche** – *nuovo stato (19/12/2026)*: si scaricano con il servizio `visure-sister`
   (documenti `storica_pdf` / `storica_xml`) nella cartella `visure\<ambito>\<sede>\storica`; dove il canale
   non le offre (XML nella Consultazione personale) l'esito è «non disponibile», non un errore. Il percorso
   con visura-api (501 senza `VISURA_API_STORICHE=1`) resta solo per le rotte precedenti.
7. **Codice fiscale dell'ente** per riconoscere le unità intestate all'AUSL
   (`PATRIMONIO_CF_ENTE`, es. 02483810392): confermare.
8. **Mappa di base**: le tessere OpenStreetMap pubbliche hanno una policy d'uso; l'AUSL ha un
   server di tessere o un abbonamento? (`PATRIMONIO_TESSERE_MAPPA`)
9. **LibreOffice nel browser**: la griglia con "Apri in LibreOffice" basta, o si vuole anche
   Collabora Online (vedi progettazione, opzione (a))?
10. **Rendicontazioni**: cosa dovranno contenere?

11. **Codice Belfiore dei comuni**: la tabella `comuni` di NocoBase ha solo il codice ISTAT;
    visure e catasto si abbinano per nome del comune (normalizzato) e il codice Belfiore letto
    dalle visure si conserva in `catasto_visure`. Serve una colonna `codice_catastale` in
    NocoBase (decisione dell'IT/dell'utente, AURA non altera lo schema)?
12. **Unità non più in visura**: AURA chiude la riga del `catasto` (`valido_al`) solo se
    l'utente lo conferma nell'anteprima; va bene, o preferisce solo una segnalazione?
13. **Superficie lorda**: nascosta e non usata (decisione del 28/10); la colonna
    `superficie_scoperta_mq` compare solo dove lo script del 28/10 è stato eseguito.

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
  `AURA_CATASTO_DIR`, `PATRIMONIO_TESSERE_MAPPA(_ATTRIBUZIONE)`, `PATRIMONIO_ORTOFOTO_TESSERE`,
  `PATRIMONIO_ORTOFOTO_ANNI`, `PATRIMONIO_ORTOFOTO_ATTRIBUZIONE`, `PATRIMONIO_CATASTO_WMS`, `PATRIMONIO_EDIFICI3D`
  (dal 01/12/2026 ortofoto AGEA al posto del WMS della Regione)
  (da aggiungere a ConfigMap/compose). L'API deve poter uscire verso i server di tessere/WMS.
- Il frontend è stato provato con Flutter 3.50 (scaricato nel container): con 3.38 verificare
  che `trina_grid 2.4` (dipende da `shadcn_ui`) risolva le dipendenze.
- **29/11 (agente nocobase)**: tabelle del patrimonio = tabelle reali di NocoBase
  (`common/nocobase/modelli.py`); nel database di AURA restano `visure` e `catasto_visure`
  (`0030_aura_patrimonio_extra.sql`). `importa_nocobase.py` e la mappa YAML sono stati tolti.
