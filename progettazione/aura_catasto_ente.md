# Catasto dell'ente e Identifica in tre schede (22/12/2026)

Richiesta dell'utente (22/12/2026, 04:55): «l'archivio catastale non sbaglia»: il Catasto di AURA si popola con
tutte le unità che l'Agenzia intesta all'ente; le sedi (importate e geolocalizzate dagli indirizzi) si collegano
alle unità sulla mappa, in tabella e con i controlli; planimetrie e mappe in PDF accanto all'ortofoto; nuova sede da
una particella quando manca. Decisioni: unità non associate nella stessa tabella, sulla sede di ambito NXXX del
comune; forme delle particelle di notte e con un pulsante per comune; documenti su richiesta e scarico massivo;
associando: contorno della sede, cartella dei documenti, proposte dalla posizione.

## Dati (migrazione 0133)
- `catasto`: colonne della visura per soggetto, `associata` (0 = sede di ambito), `sede_proposta_id` e motivo,
  `agenzia_visto_il` (ultima lettura dell'elenco che la contiene), `rif_particella` (WFS); `sede_id` facoltativa solo
  per le unità fuori dai comuni dell'ente.
- `catasto_fogli`, `catasto_particelle`, `catasto_ricerche` (ente_id, come `catasto_mappa`).

## Popolamento (`common/patrimonio/catasto_agenzia.py`)
Unità dell'elenco (`abbinati` + `da_abbinare` del confronto salvato): identificativo normalizzato (comune, foglio,
particella, subalterno; zeri e sezione a parte) → aggiornamento dei soli dati dell'Agenzia; altrimenti riga nuova
sulla sede di ambito (creata se manca: tipo raggruppamento, categoria ambito, codice NXXX), con la proposta del
confronto. Idempotente; `non_piu_presenti` = righe dell'Agenzia che l'ultimo elenco non ha più.

## Forme (`common/patrimonio/catasto_ricerca.py`)
WFS INSPIRE dell'Agenzia: niente filtro per riferimento (500), riquadri grandi vuoti, alcuni riquadri «Richiesta non
valida» (troppi oggetti: si dividono in quattro). Fogli a tessere di 0,04° sul riquadro del comune (confini ISTAT in
`dati/riquadri_comuni.json`), poi particelle per foglio. Proposta: punto della sede nella particella o entro 30 m.
Worker di notte (dopo i contorni), API su richiesta (loop persistente, `ciclo.py`).

## Identifica (`api/src/routers/patrimonio_catasto.py`, `frontend/src/lib/ui/patrimonio/identifica_schede.dart`)
Filtri: tipo (immobili = edifici non da reddito, da reddito, terreni), possesso, regione, provincia, ambito, comune.
Mappa (livello del catasto in `aura_identifica.js`, Ctrl per il WFS), Tabelle (sede → unità associate, proposte, da
associare nello stesso comune), Controlli (sedi senza catasto, aree nel contorno non nel catasto, unità non più
intestate o assenti dall'Agenzia, lontane, sedi senza punto, proposte, da associare, fuori ente).
Documenti: `VisuraDocumento` con `catasto_id` (mappa: anche di un'altra unità della stessa particella); lavori
«catasto_ente» del canale personale archiviati nelle cartelle delle sedi.

## Prossimi passi
Validazione delle differenze (categoria, superficie) dalla scheda dell'unità; scarichi periodici con le differenze;
rendicontazioni (IMU) dai dati delle unità associate.
