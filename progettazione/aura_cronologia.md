# AURA – Cronologia del contratto (D2)

Funzione D2 della relazione «Funzioni di BetterCallClaude Italia utili ad AURA – rev. 2»: la **cronologia del
contratto con fonte obbligatoria per ogni evento**, ispirata alla skill `legal-chronology` di BetterCallClaude
Italia (BCC, AGPL-3.0 come AURA: `skills/legal-chronology/SKILL.md`, `references/event-schema.md`,
`references/date-normalization.md`, `references/deadline-mapping.md`, `scripts/timeline-render.mjs`). Da BCC si
sono riprese le regole (nessun evento senza fonte, precisione delle date, conflitti registrati e mai risolti in
silenzio, lacune, termini solo indicativi); il codice è nuovo, in Python, adattato ai contratti dell'Ufficio
tecnico (niente stati contestato/allegato, niente registro delle parti: non servono qui).

## Dove si vede

Contratti → scheda del singolo contratto → sottoscheda **Cronologia** (dopo le schede annidate, prima di
Storico). Nessuna voce di menu né scheda di primo livello nuova.

- Elenco cronologico raggruppato per **anno**, una scheda per evento: data (in corsivo se è un mese o un anno),
  **icona per tipo**, tipo, fase v04, descrizione, **fonti** come etichette (tabella.campo e riga, percorso del
  file, atto, calcolo) con affidabilità, data della fonte e nota al passaggio del mouse.
- **Fonte cliccabile**: un file apre il documento (`/cronologia/file`, i PDF nel browser); un atto apre Atti → I
  miei atti filtrato sul contratto (`NavigazioneAura`); i campi delle tabelle non si aprono (si vedono nella
  scheda Dati).
- **Conflitti**: bordo rosso e la riga «Le fonti indicano date diverse: 01/04/2025 (contratti.data_inizio) ·
  10/04/2025 (41_Consegna/…)».
- **Lacune**: banda grigia «Lacuna: nessun evento documentato dal … al … (N giorni)» al suo posto, e in fondo
  quella fino a oggi per i contratti non chiusi. Soglia scelta dall'utente (30, 60, **90**, 180, 365 giorni).
- Riepilogo (eventi, conflitti, lacune, scadenze indicative), **filtro per tipo** (con un filtro le lacune non
  si mostrano: i vuoti non vorrebbero dire nulla), avvisi (cartella mancante, troppi file), avvertenza finale.
- **Esporta CSV** (UTF-8 con BOM, `;`) ed **Esporta DOCX** (HTML convertito dal converter, come le relazioni):
  tabella con le lacune al loro posto, poi i conflitti con date e fonti.
- **Permessi** come la scheda Contratti: «Mostra» basta per consultare; esportazioni e apertura dei documenti
  sono scaricamenti e chiedono «Usa» (regola del 01/12/2026: con «Mostra» i pulsanti restano visibili e
  disattivati, l'API risponde 403 «Solo consultazione»).

## API

`GET /api/v1/contratti/contratti/<id>/cronologia[?soglia_lacune=90][&formato=json|csv|docx]` – calcolo al volo,
**nessuna tabella e nessuna migrazione** (la 0091 assegnata non è servita). Risposta JSON:
`eventi` (id stabile, `data` ISO con la sola parte nota – `2025-04-03`, `2025-04`, `2025` –, `precisione`
giorno|mese|anno, `data_testo`, `dal`/`al` del periodo, `anno`, `tipo`, `tipo_etichetta`, `descrizione`, `fase`,
`fonti[]`, `affidabilita` = la più alta tra le fonti, `conflitto[]` = varianti con data e indici delle fonti,
`indicativa`, `ancorata_a`, `futura`), `lacune[]` (`dal`, `al`, `giorni`, `fino_a_oggi`, `prima_di`),
`tipi[]` (con conteggio, per il filtro), `riepilogo`, `soglia_lacune` (7–3650), `contratto`, `cartella`
(`relativa`, `trovata`, `documenti`, `avviso`: mai il percorso del server), `avvisi`, `avvertenza`.

`GET /api/v1/contratti/contratti/<id>/cronologia/file?percorso=<relativo alla cartella del contratto>` – il
documento di una fonte; rifiuta percorsi assoluti, `..`, collegamenti simbolici e file fuori dalla cartella.

## Codice

- `common/contratti/cronologia.py` (puro, testato): `DataParziale` (precisione, compatibilità tra periodi),
  `data_da_testo` (date nei nomi dei file), `Fonte`/`Candidato`/`Evento`, `unisci` (riconciliazione),
  `lacune`, `RegolaScadenza`/`scadenze`, `documenti_cartella`, `costruisci`, `csv_cronologia`.
- `common/contratti/cronologia_fonti.py`: candidati dai dati strutturati di NocoBase e di AURA.
- `api/src/routers/contratti.py`: le due rotte, il DOCX, la cartella del contratto (con `common/atti_aura.py`:
  `contratto`, `cartella_contratto`, `radici_consentite`, `dentro`).
- `frontend/src/lib/ui/contratti/cronologia.dart` (`CronologiaContratto`, `righeCronologia`, `iconeEventi`),
  `contratti_api.dart` (`cronologia`, `percorsoCronologia`, `percorsoFileCronologia`), `scheda_contratto.dart`.

## Regole (decisioni)

1. **Nessun evento senza fonte.** Ogni candidato porta una fonte che dice dove guardare (tabella e campo, o
   percorso del file, o atto); `unisci` scarta quelli senza. Anche le scadenze calcolate hanno come fonti la
   regola (con la base normativa) e le fonti dell'evento a cui si ancorano.
2. **Fonti e affidabilità** (dalla più affidabile):
   - *alta* – dati strutturati, fonte = tabella.campo (riga): `contratti` di NocoBase (`data_avvio_procedura`
     se c'è, `determina_data` con numero e importo, `data_inizio`, `data_fine`), `contratti_storico` (cambi di
     fase, d'importo, chiusura: è la data della **registrazione**, lo dice la nota), contratti applicativi di
     un AQ, `interventi` e `ruoli` (Bitrix24, anche i ruoli che servono il contratto), `contratti_aura`
     (data di nascita = avvio del procedimento), `ordini_lavoro` (emissione, avvio, fine), `bozze` degli atti
     legate al contratto (data dell'atto indicata, altrimenti la creazione della bozza);
   - *media* – documenti nelle cartelle delle fasi con la **data nel nome** del file;
   - *bassa* – documenti senza data nel nome: **data di modifica del file**, ripiego dichiarato nella nota e
     mostrato in grigio.
3. **Date parziali**: giorno, mese o anno, mai un giorno inventato. Nomi dei file riconosciuti: `2025-04-03`,
   `20250403`, `03.04.2025`/`3/4/25`/`03_04_2025` (sempre giorno/mese/anno), `3 aprile 2025`, `apr. 2025`,
   `aprile 2025`, `2025-04`, `2025`. Date impossibili (31.02.2025) scartate senza riusarne i pezzi. Un numero
   d'ordine prima del giorno (`SAL 1 luglio 2025`, `n. 3 marzo 2025`, `OdL`, `fattura`) non è il giorno: resta il mese.
4. **Tipo dal file**: dalla fase v04 della cartella (`REGOLE_FASI`) e da parole del nome. Gli eventi che
   capitano una volta sola (avvio, affidamento, stipula, inizio/consegna, ultimazione, CRE, collaudo, fine) nascono
   solo dal documento che li nomina (es. in `41_Consegna` «verbale di consegna», non la corrispondenza; in
   `09_Atto` «affidamento/aggiudicazione», non la determina a contrarre). Si leggono i file della cartella del
   contratto e quelli (con le sottocartelle) delle cartelle `NN_Fase`, **tranne 02_Normative e 99_Archivio**;
   le altre sottocartelle (applicativi dentro l'AQ) no; al massimo 2000 file, con avviso.
5. **Conflitti**: per gli eventi unici le fonti affidabili (alta, media) si riuniscono; date compatibili anche
   di precisione diversa («aprile 2025» e 03/04/2025) sono lo stesso evento, date incompatibili diventano
   varianti del conflitto, ciascuna con le sue fonti; la data dell'evento è la più antica (solo per ordinare).
   Le date di modifica dei file **non creano conflitti**: se c'è una fonte affidabile il file resta come
   «documento», altrimenti ogni file è un evento a sé.
6. **Lacune**: periodi senza eventi già avvenuti di almeno `soglia_lacune` giorni (predefinita **90**: BCC usa
   30 per le cause, troppo poco per un contratto), misurati dalla fine del periodo di una data parziale
   all'inizio della successiva; per i contratti non in fase chiusura/revoca anche dall'ultimo evento a oggi.
   Gli eventi futuri (es. scadenza del contratto) e le scadenze indicative non chiudono le lacune.
7. **Scadenze solo indicative**, deterministiche: data dell'evento + mesi/giorni della regola (giorno uguale,
   ultimo del mese se manca; **nessuna proroga per festivi**), solo da un'ancora con data al giorno e senza
   conflitto, e solo se l'evento che la soddisfa non c'è già. Regole predefinite (`REGOLE_SCADENZE`, fonti
   verificate il 06/12/2026):
   - collaudo o verifica di conformità: 6 mesi dall'ultimazione – art. 116 c. 2 D.Lgs. 36/2023 (fino a un anno
     nei casi complessi dell'allegato II.14); art. 102 c. 3 D.Lgs. 50/2016;
   - certificato di regolare esecuzione: 3 mesi dall'ultimazione – art. 102 c. 2 D.Lgs. 50/2016; allegato II.14
     D.Lgs. 36/2023.
   Configurabili con `AURA_CRONOLOGIA_SCADENZE` (JSON: `[{"ancora": "ultimazione", "mesi": 6, "giorni": 0,
   "etichetta": "...", "base": "...", "salvo": ["collaudo"]}]`; `[]` le toglie; un valore non valido si ignora
   con un avviso nel log). La scadenza del contratto (`data_fine`) non è calcolata: è un dato.

## Test

- `common/tests/test_cronologia.py` (14 test): precisione e testo delle date, date nei nomi (e date non
  inventate), aggiunta di mesi, nessun evento senza fonte, conflitto, date compatibili, file con data di modifica
  senza conflitto, doppioni, lacune (anche dentro un mese e con eventi futuri), scadenze e regole configurabili,
  cartelle di fase su una cartella temporanea (fasi escluse, sottocartelle, file temporanei, limite), tipi dai
  file, CSV.
- `api/tests/test_cronologia_api.py` (6 test, campione NocoBase su SQLite + cartella CONTRATTI temporanea):
  fonte sempre presente, conflitto `data_inizio`/verbale di consegna, determina concorde da due fonti, SAL al
  mese, OdL e storico come fonti, scadenze dall'ultimazione, lacune e soglia, documento della fonte e percorsi
  rifiutati, CSV, DOCX (convertitore simulato), contratto senza cartella, «Mostra» (consulta sì, esporta e apre
  documenti no), altro ente.
- `frontend/src/test/cronologia_test.dart` (2 test): righe per anno con le lacune al loro posto e filtro;
  scheda con conflitto, lacuna, data al mese e filtro per tipo.

## Passo successivo: «Cerca date nei documenti» (fonte 3, non fatto)

Progetto per il prossimo giro (la fonte 3 è facoltativa: qui si sono fatte bene la 1 e la 2):
- pulsante «Cerca date nei documenti» nella scheda Cronologia, solo su richiesta esplicita e con «Usa»;
- lavoro asincrono nel worker (coda come le conversioni di Strumenti), sui documenti di testo della cartella
  (PDF con testo, DOCX/ODT; estrazione con `pa_common`/`common/estrazione.py`), divisi in parti come
  `common/dati_personali.py`;
- modello linguistico **interno** (gateway LiteLLM aziendale, mai `PROVIDER_ESTERNI`): per ogni parte chiede
  eventi `{tipo, data testuale, frase esatta}`; un evento si accetta **solo se la frase citata si trova davvero
  nel testo** (stesso principio di `trova_dati_personali`) e se `data_da_testo(frase)` ne ricava una data;
  fonte = documento + frase (tipo `testo`, affidabilità *media*), che entra in `unisci` come le altre e può
  quindi creare conflitti;
- risultati da conservare per documento (impronta del contenuto + data del file) per non rifare il lavoro:
  servirà una tabella (migrazione) e lo stato del lavoro da mostrare nella scheda.

## Domande aperte

- Soglia delle lacune: 90 giorni va bene come predefinita? Serve diversa per categoria (lavori, servizi)?
- Regole delle scadenze: confermare le due predefinite e indicare quali altre servono (es. termini di
  pagamento, svincolo della cauzione) con la loro fonte normativa o contrattuale.
- `REGOLE_FASI`: le parole che riconoscono stipula, consegna, ultimazione, CRE e collaudo vanno provate sui nomi
  reali dei file in CONTRATTI (su datitec) e affinate.
- La tabella `documenti` di NocoBase (indice dei file del servizio di documenti) potrebbe sostituire la lettura
  del disco quando la cartella non è montata: da valutare.

## Da verificare a mano su datitec

- Che `AURA_ARCHIVIO_CONTRATTI` sia montata nel container dell'API e che `percorso_cartella` dei contratti punti
  a cartelle esistenti; tempi di risposta su cartelle grandi (rete) – il limite è 2000 file.
- Apertura dei PDF e dei DOCX dalle fonti nel browser; esportazione DOCX con il converter.
- Aspetto della scheda con contratti veri (molti documenti senza data nel nome = molti eventi «poco affidabili»).

## Per il CHANGELOG

## 06/12/2026 – Contratti: cronologia del contratto con fonte per ogni evento

- **Cronologia** nella scheda del singolo contratto (sottoscheda «Cronologia», prima di Storico): eventi in
  ordine di data raggruppati per anno, con icona per tipo (avvio, affidamento, stipula, consegna, sospensione,
  ripresa, variante, SAL, ultimazione, CRE, collaudo, OdL, cambi di fase, documenti...), filtro per tipo ed
  esportazione CSV e DOCX. Ispirata alla skill `legal-chronology` di BetterCallClaude Italia.
- **Nessun evento senza fonte**: dati di NocoBase e di AURA (fonte = tabella e campo: date del contratto,
  storico, applicativi, interventi, ruoli, ordini di lavoro, atti) e documenti delle cartelle di fase v04
  (fonte = percorso del file, cliccabile: apre il documento). Data nel nome del file o, in mancanza, data di
  modifica dichiarata poco affidabile.
- **Date parziali** con la loro precisione (giorno, mese, anno); **conflitti** segnalati quando due fonti
  datano diversamente lo stesso evento (tutte le date restano visibili); **lacune** oltre una soglia scelta
  (predefinita 90 giorni); **scadenze indicative** per collaudo e CRE dall'ultimazione (regole configurabili con
  `AURA_CRONOLOGIA_SCADENZE`, base normativa citata).
- API `GET /api/v1/contratti/contratti/<id>/cronologia` (calcolo al volo, `formato=csv|docx`) e
  `/cronologia/file`. «Mostra» consulta; esportazioni e apertura dei documenti chiedono «Usa». Nessuna
  migrazione.

## Per il README

- Variabile facoltativa `AURA_CRONOLOGIA_SCADENZE` (API): regole delle scadenze indicative della cronologia dei
  contratti, in JSON; vuota = regole predefinite, `[]` = nessuna scadenza.
- Tabella Crediti (facoltativo, se il coordinatore lo ritiene opportuno: si è ripresa la logica, non il codice):
  «BetterCallClaude Italia – skill `legal-chronology` (AGPL-3.0): regole della cronologia dei contratti».
