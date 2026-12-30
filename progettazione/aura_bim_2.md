# AURA – BIM, seconda parte (25/12/2026): contratto fra i lavori

Base: v1 5263b97. Richiesta dell'utente del 25/12/2026: le 15 funzioni proposte dopo l'esame della That Open Platform, più lo
**spazio carta** e la **stampa massiva delle tavole in PDF**. Dalla piattaforma commerciale si prendono solo le idee, mai codice.
Valgono i principi di `aura_bim.md` (libreria esterna mai modificata, usata solo negli adattatori; servizio `bim` senza stato; repository
pubblico senza nomi interni; un controllo non eseguito si dice «non eseguito»).

## Lavori, migrazioni e file propri
| Lavoro | Funzioni | Migrazione | File propri (creati o riscritti) |
|---|---|---|---|
| A coordinamento | 1 raggruppamento, 2 gruppi e matrici, 3 ricontrolla, 4 solo ciò che è cambiato | 0214_bim_coordinamento | `common/bim/coordinamento.py`, `common/bim/modelli_coordinamento.py`, `routers/bim_coordinamento.py`, `bim/src/server/{clash,raggruppa}.js`, `ui/bim/{matrici,verifiche_riquadro,modulo_verifiche}.dart`, `pannelli/verifica.ts` (scheda interferenze) |
| B automazioni | 9 archivio IDS, 11 controlli automatici | 0215_bim_automazioni | `common/bim/{automazioni,ids,modelli_automazioni}.py`, `routers/bim_automazioni.py`, `worker/src/bim_automazioni.py`, `bim/src/server/ids.js`, `ui/bim/{ids_archivio,automazioni}.dart`, `pannelli/verifica.ts` (scheda IDS) |
| C flussi | 5 note e cronologia, 6 segnalazioni, 15 revisione e approvazione | 0216_bim_flussi | `common/bim/{avvisi,flussi,modelli_flussi}.py`, `routers/bim_flussi.py`, `worker/src/bim_avvisi.py`, `ui/bim/{cronologia,approvazioni,segnalazioni,segnalazione_nuova,bacheca}.dart`, parte segnalazioni e versioni di `routers/bim.py` |
| D lenti | 7 lenti, 10 guide | 0217_bim_lenti | `common/bim/{lenti,modelli_lenti}.py`, `routers/bim_lenti.py`, `pannelli/{lenti,guide,colora}.ts`, `dati/{lenti,guide}.ts` |
| E1 spazio carta | editor dei fogli | – | `pannelli/carta.ts`, `adattatore/finestre.ts`, `dati/foglio_modifica.ts` |
| E2 tavole | 8 serie, cartigli, revisioni, stampa massiva | 0218_bim_tavole | `common/bim/{tavole,modelli_tavole}.py`, `routers/bim_tavole.py`, `dati/{foglio_disegno,foglio_pdf,stampa}.ts`, `ui/bim/tavole*.dart` |
| F codici | 12 codici di locali e asset, 13 Chat AI sui modelli | 0219_bim_codici | `common/bim/{codici,modelli_codici}.py`, `routers/bim_codici.py`, `ui/bim/codici*.dart`, strumenti BIM della chat |
| G nuvole | 14 nuvole di punti | 0222_bim_nuvole | `common/bim/{nuvole,modelli_nuvole}.py`, `routers/bim_nuvole.py`, `worker/src/bim_nuvole.py`, `bim/src/server/nuvole.js`, `adattatore/nuvole.ts`, `pannelli/nuvole.ts`, `ui/bim/nuvole.dart` |

I file di altri si toccano solo con aggiunte piccole e indispensabili. Router, sottoschede, pannelli e la scheda `bim.tavole` sono già
registrati (scheletri): si riempiono, non si rinominano.

## Accordi fra i lavori
- **Commento per e-mail** (30/12/2026): `POST /segnalazioni/<id>/commenti/<commento>/email`, solo l'autore; senza `conferma` è l'anteprima. Non è un avviso: parte anche a chi li ha spenti, e lascia `campo = email` nello storico.
- **Avvisi** (C): `common/bim/avvisi.py`, `async accoda(db, *, ente_id, destinatari: list[str] (User.id), tipo, titolo, testo, scheda=None, oggetto_id=None) -> int`, senza commit;
  li manda il worker. B e gli altri la chiamano; finché C non ha finito c'è uno scheletro che non manda niente.
- **Coordinamento** (A): `async avvia_matrice(db, *, ente_id, matrice_id, versioni=None, cambiate_da=None, origine="utente", creato_da=None) -> list[str]` (id delle
  bim_verifiche messe in coda, senza commit). `cambiate_da`: {versione_nuova: versione_precedente}: solo gli elementi aggiunti o modificati.
- **Dopo una conversione riuscita** il worker chiama `worker/src/bim_automazioni.py: async dopo_conversione(sessionmaker, versione_id)`.
- **Lenti** (D): `bim_lenti.dati` = `{formato:1, regole:[{nome, filtri:[Filtro], modo:"tutti|uno", colore:"#rrggbb", opacita:0..1}], altri:{colore|null, opacita}}`: vince la
  prima regola che vale. TS: `dati/lenti.ts: applicaLente(scena, lente)`, `coloriLente(scena, lente): Map<colore, Insieme>`. `DatiVista.lente?: string | null`.
- **Foglio**: `bim/src/web/dati/foglio.ts` (già scritto) è il contratto fra E1 ed E2. E1 offre `adattatore/finestre.ts: calcola(finestra, avanzamento?): Promise<DisegnoFinestra>`
  (apre da sé le versioni mancanti e poi le richiude); E2 offre `dati/foglio_disegno.ts: disegnaFoglio(foglio, disegni, contorno, pittore)` con `contorno = {cartiglio, valori, revisioni,
  immagini}` e `dati/foglio_pdf.ts: pdf(fogli[], opzioni): Promise<Uint8Array>`. Gli scheletri con queste firme li crea chi arriva prima, identici a qui.
- **API delle tavole** (E2, `/api/v1/bim/tavole`): `GET|POST /serie`, `GET|PATCH|DELETE /serie/<id>`; `GET|POST /serie/<id>/tavole`, `GET|PATCH|DELETE /tavole/<id>` (`foglio`,
  `numero`, `titolo`, `aggiornato_il` per il conflitto di modifica: 409), `POST /tavole/<id>/duplica`, `POST /serie/<id>/ordina`; `GET|POST|PATCH|DELETE /cartigli`;
  `POST /tavole/revisioni` (emette una revisione di più tavole, con il PDF di ognuna), `GET /tavole/<id>/revisioni`, `GET /tavole/revisioni/<id>/pdf`; `POST /tavole/stampe` (registro).
- **Messaggi con l'app** in più: verso l'iframe `{tipo:"apri", modo:"carta", tavola:<id>}` e `{tipo:"stampa", tavole:[id], opzioni}`; dall'iframe `{tipo:"tavola", id, salvata}`,
  `{tipo:"stampa", fase, fatte, totale, errore?}`.
- **Approvazioni** (C): generiche, `oggetto_tipo` = `versione|serie`, `oggetto_id`; stati `in_lavorazione|condivisa|in_verifica|approvata|respinta|superata`; le tavole mostrano lo stato della loro serie.
- **Segnalazione su una tavola**: `POST /segnalazioni` accetta `tavola: {tavola_id, x, y}` (colonna JSON della 0216, di C); il segno lo disegna E1.

## Regole comuni
- Permessi: «Mostra» legge, «Usa» scrive, esporta e scarica (`_voce` di `routers/bim.py`). Tutto è dell'ente della richiesta; si elimina solo in modo logico.
- Ogni elenco ha `ScaricaTabella` (CONTRIBUTING.md). Interfaccia in italiano, anche per telefono da 360 px. Mai `late final … = TabController(...)`.
- Migrazioni rieseguibili, collazione dalla colonna `enti.id`, riga di controllo finale OK/MANCA, provate due volte su MySQL 8.0; nessuna transazione lunga durante lavori lenti.
- Repository pubblico: nessun nome di ente, sede, persona, server o indirizzo; i formati dei codici dell'ente sono configurazione, non codice.
- Tabelle nuove anche in `CATALOGO` di `common/chat_dati.py` quando hanno senso per la Chat AI (le aggiunge F).
