# AURA – area Contratti

Voce del menu `contratti`, pagina radice `ContrattiPage` (`frontend/src/lib/ui/contratti/contratti_page.dart`).
Sostituisce le tabelle NocoBase dell'ufficio tecnico, più la tabella delle categorie.

## Struttura della pagina

Schede: **Tipi di contratto · Codici · Tipi di ruolo · Classificazione interventi · Categorie · Contratti · Operatori**
(si apre su Contratti; `ContrattiPage(scheda: 'Operatori')` apre un'altra scheda).

- Tabelle di riferimento: griglia modificabile, nuova voce, eliminazione solo se non usata (altrimenti si disattiva).
- **Contratti**, con le sottovoci già filtrate per famiglia del tipo:
  - *Affidamenti* (filtro rapido per categoria: lavori, servizi, forniture…) – schede annidate Ordini di lavoro, Ruoli;
  - *Accordi quadro* – schede annidate Contratti applicativi, Ruoli;
  - *Contratti applicativi* – Ordini di lavoro, Ruoli;
  - *Incarichi professionali* (filtro rapido per tipo: Energy, Occasionale…) – scheda Ruoli dove si mappano i ruoli
    che l'incarico copre sui contratti.
  Filtri: anno, classificazione, categoria, operatore (campo a ricerca libera con autocompletamento).
  Pulsante **Crea atto** (riga selezionata o scheda) e **Aggiungi contratto** (disattivato).
- **Operatori**: ricerca libera, Importa operatori (CSV/xlsx), Scarica CSV (operatori presenti o modello vuoto).
- Vista doppia **Elenco / Scheda** (`ui/comune/tabella_scheda.dart`, riusabile da patrimonio): griglia con tutte le
  colonne e scorrimento orizzontale, clic sulla riga selezionata per modificare una cella, doppio clic per la scheda
  singola (con precedente/successiva), ordinamento per colonna.

## Codici degli appalti (CCNN)

Ogni evoluzione del codice ha un CCNN progressivo; alla creazione (o importazione) il contratto riceve il codice vigente
alla sua **nascita** (`data_nascita` = avvio del procedimento, in mancanza la stipula) e lo conserva anche se le date
cambiano (si cambia solo esplicitamente): i modelli di atto lo seguono.

| CCNN | Norma | Vigenza usata | Fonte |
|---|---|---|---|
| CC01 | D.Lgs. 18/4/2016 n. 50 (GU 91 del 19/4/2016) | 19/4/2016 – 18/4/2019 | in vigore dalla pubblicazione; abrogato dal 1/7/2023 (art. 226 D.Lgs. 36/2023) |
| CC02 | D.L. 18/4/2019 n. 32 "Sblocca cantieri", conv. L. 55/2019 | 19/4/2019 – 16/7/2020 | [codiceappalti.it – DL 32/2019](https://www.codiceappalti.it/Home/LeggeAperto?legge=DL_32%2F2019), [ANCE](https://ance.it/wp-content/uploads/archive/35813-Sbloccacantieri.pdf) |
| CC03 | D.L. 16/7/2020 n. 76 "Semplificazioni", conv. L. 120/2020 | 17/7/2020 – 31/5/2021 | [codiceappalti.it](https://www.codiceappalti.it/Home/LeggeAperto?legge=DL_32%2F2019) (in vigore dal 17/7/2020) |
| CC04 | D.L. 31/5/2021 n. 77 "Semplificazioni-bis/PNRR", conv. L. 108/2021 | 1/6/2021 – 30/6/2023 | stessa fonte (in vigore dal 1/6/2021); [ANCI Lombardia](https://anci.lombardia.it/documenti/12233-Nota%20DL%20Semplificazioni%20DEF.pdf) (GU 129 del 31/5/2021) |
| CC05 | D.Lgs. 31/3/2023 n. 36 (nuovo codice) | 1/7/2023 – 30/12/2024 | art. 229: in vigore 1/4/2023, **efficace 1/7/2023** ([ANAC](https://www.anticorruzione.it/documents/91439/0657a8ae-393b-2dea-7077-2b6dd2e6c481), [lavoripubblici.it](https://www.lavoripubblici.it/news/stampa/31368)) |
| CC06 | D.Lgs. 31/12/2024 n. 209 (correttivo) | dal 31/12/2024 | [Normattiva](https://www.normattiva.it/eli/id/2024/12/31/24G00231/CONSOLIDATED): "Entrata in vigore del provvedimento: 31/12/2024" |

L'utente scrive "DL 50/2016": è il **D.Lgs.** 50/2016. Per CC05 si usa la data di efficacia (vedi DOMANDE_contratti.md).

## Schema (migrazioni 0050–0051)

- `0050_contratti_riferimenti.sql`: `tipi_contratto` (con `macro` = famiglia), `codici_appalti`, `tipi_ruolo`,
  `classificazioni_intervento`, `categorie_contratto`, con le voci iniziali (le classificazioni no: vengono da NocoBase).
- `0051_contratti_operatori.sql`: `operatori_economici`, `contratti` (tipo, `parent_id` = accordo quadro,
  `codice_id`, categoria, classificazione, operatore, `sede_id` facoltativo verso patrimonio senza vincolo, anno, numero,
  CIG, CUP, oggetto, importi, date, stato), `contratto_ruoli` (contratto servito, tipo ruolo, `incarico_id` facoltativo,
  persona/utente/operatore, date), `ordini_lavoro` (contratto padre, numero progressivo, progetto, CUP, avvio/fine,
  importo, capitolo contabile, sede).
- Tutte le tabelle importabili hanno `nocobase_id`; operatori e contratti `dati_extra` (JSON) per le colonne
  dell'esportazione non ancora mappate. Modelli ORM in `common/contratti/modelli.py`.
- Decisione sugli OdL: l'oggetto contrattuale resta il contratto (ruoli e contabilità sono del contratto); l'OdL porta
  progetto, avvio e capitolo.

## API (`api/src/routers/contratti.py`, prefisso `/api/v1/contratti`)

`GET /riferimenti`; `GET|POST /tabelle/<tipi|codici|tipi-ruolo|classificazioni|categorie>`, `PUT|DELETE /tabelle/<t>/<id>`;
`GET /operatori?q=`, `GET /operatori/autocompleta?q=`, `GET /operatori/csv[?modello=1]`, `POST /operatori/importa`,
`GET|PUT|DELETE /operatori/<id>`, `POST /operatori`; `GET /contratti?anno=&classificazione_id=&categoria_id=&operatore_id=&macro=&tipo_id=&parent_id=&sede_id=&q=`,
`GET /contratti/anni`, `GET|PUT|DELETE /contratti/<id>`, `POST /contratti`, `GET /contratti/<id>/applicativi`,
`GET|POST /contratti/<id>/ordini`, `PUT|DELETE /ordini/<id>`, `GET|POST /contratti/<id>/ruoli`, `PUT|DELETE /ruoli/<id>`,
`GET /contratti/<id>/dati-atto` (dati per preimpostare Crea atto: CCNN, oggetto, CIG, CUP, operatore, importi, ruoli,
accordo quadro). Permessi: `richiede_voce('contratti', 'mostra'|'usa')` importato da `auth/gruppi.py` se c'è
(TODO finché l'agente amministrazione non lo unisce: oggi basta essere autenticati). Ogni modifica va nell'audit.

## Crea atto

`NavigazioneAura.apriCreaAtto(contrattoId, ccnn:)` (`ui/navigazione.dart`) chiede al menu di aprire Atti → scheda
"Crea atto" con i parametri `contratto_id` e `ccnn`; la pagina li prende con `NavigazioneAura.istanza.prendiParametri('atti')`
e legge `/dati-atto`. Da collegare: ascolto in `home_shell.dart` (coordinatore) e lettura in Crea atto (agente atti).
Finché il menu non ascolta, il pulsante avvisa che il collegamento non è attivo.

## Importazione da NocoBase

`python deploy/manutenzione/importa_nocobase_contratti.py CARTELLA --ente <codice> [--prova] [--solo operatori,contratti]`
con la mappa `deploy/manutenzione/nocobase_contratti_mappa.yaml` (campo AURA → colonna NocoBase, riferimenti per id
NocoBase o per codice/nome/P.IVA/CIG, traduzioni dei valori, predefiniti). Rilanciabile; righe sbagliate scartate con il
motivo; l'accordo quadro che compare dopo i suoi applicativi si risolve con un secondo passaggio.

## Test

- `api/tests/test_contratti_api.py` (8 test): riferimenti e tabelle, operatori (ricerca, autocompletamento, CSV con
  modello vuoto, reimportazione), filtri dei contratti e CCNN alla nascita, accordo quadro/applicativi/OdL, ruoli
  mappati dall'incarico, dati per Crea atto, separazione per ente.
- `common/tests/test_contratti.py` (6 test): voci iniziali dei codici contigue e codice vigente alle date limite,
  conversioni (date, importi all'italiana), CSV/xlsx, importazione NocoBase completa.

## Cosa resta

- Verificare la compilazione Flutter (SDK non disponibile nel container): `ui/contratti/*`, `ui/comune/tabella_scheda.dart`,
  `ui/navigazione.dart`.
- Collegare `ContrattiPage` nel menu e l'ascolto di `NavigazioneAura` (coordinatore); Crea atto preimpostato (agente atti).
- Correggere la mappa NocoBase sui file reali e importare.
- Scelta dell'operatore e della sede nella scheda del contratto (oggi l'operatore si vede ma si cambia solo via API/import).
- Unificare `TabellaScheda` con la vista di patrimonio; `solaLettura` da collegare alla matrice dei gruppi.
- Archivio file (`AURA_ARCHIVIO_CONTRATTI`, sottocartelle affidamenti/accordi quadro) non ancora collegato ai contratti.
