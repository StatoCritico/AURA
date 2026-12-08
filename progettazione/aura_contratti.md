# AURA – area Contratti

Voce del menu `contratti`, pagina radice `ContrattiPage` (`frontend/src/lib/ui/contratti/contratti_page.dart`).
**Dal 29/11/2026 lavora direttamente sulle tabelle reali di NocoBase** (contratti, operatori,
tipi_contratto, classificazioni, ruoli, interventi, rup, contratti_storico: progettazione/aura_nocobase.md);
le sezioni sotto su schema e importazione sono aggiornate di conseguenza.

## Struttura della pagina

Schede: **Tipi di contratto · Codici · Tipi di ruolo · Classificazioni · Categorie · Contratti · Operatori**
(vocabolari di NocoBase in sola lettura; si modificano solo i Codici, CCNN di AURA)
(si apre su Contratti; `ContrattiPage(scheda: 'Operatori')` apre un'altra scheda).

- Tabelle di riferimento: griglia modificabile, nuova voce, eliminazione solo se non usata (altrimenti si disattiva).
- **Contratti**, con le sottovoci (dall'8/12 una pagina unica per imprese e professionisti, richiesta dell'utente):
  - *Contratti*: affidamenti e servizi professionali insieme (`macro=affidamento|servizio_professionale`) – le
    schede annidate restano quelle della famiglia del contratto (Ordini di lavoro e Ruoli per gli affidamenti;
    Ruoli coperti per i servizi professionali, ex Incarichi, D87);
  - *Accordi quadro* – schede annidate Contratti applicativi, Ruoli;
  - *Contratti applicativi* – Ordini di lavoro, Ruoli.
  **Filtro rapido per categoria** in tutte e tre: tutte le lettere insieme (F, L, S, U, P, O, R, A, I, E), il nome
  al passaggio del mouse. Ogni lettera è un **interruttore** (un clic accende il filtro, un secondo clic lo spegne);
  le lettere accese valgono **in OR** (`categoria=F|S`: forniture e servizi); «Tutte» le spegne. L'API accetta
  anche più famiglie in OR (`macro=a|b`).
  Famiglie: AQ → Accordi quadro, CA (o con `padre_id`) → Contratti applicativi, I/E → Servizi professionali,
  il resto → Affidamenti. Schede annidate: Ordini di lavoro (AURA),
  Interventi e Ruoli (Bitrix24, sola lettura), **Cronologia** (eventi con fonte obbligatoria, conflitti, lacune,
  scadenze indicative: progettazione/aura_cronologia.md), Storico (trigger di NocoBase).
  Filtri: anno, classificazione, categoria, operatore (campo a ricerca libera con autocompletamento).
  Pulsante **Crea atto** (riga selezionata o scheda) e **Aggiungi contratto** (disattivato).
- **Operatori**: ricerca libera, Importa operatori (CSV/xlsx), Scarica CSV (operatori presenti o modello vuoto).
- Vista doppia **Elenco / Scheda** (`ui/comune/tabella_scheda.dart`, riusabile da patrimonio): griglia con tutte le
  colonne e scorrimento orizzontale, clic sulla riga selezionata per modificare una cella, doppio clic per la scheda
  singola (con precedente/successiva), ordinamento per colonna.

## Codici degli appalti — tabella unica di NocoBase (dal 29/11/2026)

**Decisione dell'utente (29/11/2026):** una sola tabella, `codici_appalti` del database `nocobase` (creata dal servizio di
documenti, D73), con le voci **D163, D50, D50C, D36, D36C**; il codice del contratto è `contratti.codice_appalti_id` di
NocoBase. AURA non ha più una sua tabella: la legge in sola lettura (modello `CodiceAppalti` in
`common/nocobase/modelli.py`; nell'API il campo si chiama ancora `ccnn` e contiene il `codice`), assegna il codice vigente
alla nascita se il contratto non ne ha uno e lo cambia solo se richiesto. Si è tenuto l'elenco di NocoBase perché il
servizio di documenti vi collega riferimenti normativi (`riferimenti_normativi.codice_appalti_id`) e modelli
(`modelli_codici_appalti`): voci nuove li lascerebbero scoperti. Le suddivisioni più fini di AURA (CC02-CC04: D.L.
32/2019, 76/2020, 77/2021) diventano note della voce D50C; `riferimento_normativo` e `urn_normattiva` si aggiungono con
`deploy/datitec/registra_aura_v10.py` (via API, D107). La tabella qui sotto resta come documentazione delle fonti.

### Elenco precedente di AURA (CC01-CC06, superato)

Ogni evoluzione del codice aveva un CCNN progressivo; alla creazione (o importazione) il contratto riceve il codice vigente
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

## Schema (29/11/2026)

- Tabelle di NocoBase (`common/nocobase/modelli.py`): `contratti` (codice AAXNN assegnato dal trigger, anno,
  categoria, progressivo, sigla, oggetto breve, titolo, tipo, `padre_id`, fase `stato` e `classificazione_id` decise da
  Bitrix24, operatore, CIG, CUP, importo, determina, date, `rup_email`, `percorso_cartella`), `operatori`,
  `tipi_contratto`, `classificazioni`, `ruoli` (D87, `contratto_servito_id` dalla v8), `interventi`, `rup`,
  `contratti_storico`.
- Database di AURA, `0050_aura_contratti_extra.sql` (`common/contratti/modelli.py`): `contratti_aura` (data di nascita
  per contratto di NocoBase, per id e uuid; il codice degli appalti sta in `contratti.codice_appalti_id` di NocoBase),
  `ordini_lavoro` (per id e uuid del contratto). Tolte `tipi_ruolo`, `classificazioni_intervento`,
  `categorie_contratto`, `operatori_economici`, `contratti`, `contratto_ruoli` e la colonna `cartella` (0052).

## API (`api/src/routers/contratti.py`, prefisso `/api/v1/contratti`)

`GET /riferimenti` (tipi, classificazioni, categorie, fasi, tipi di ruolo, codici, RUP, famiglie);
`GET /tabelle/<tipi|codici|tipi-ruolo|classificazioni|categorie>`, `POST /tabelle/codici`, `PUT|DELETE /tabelle/codici/<id>`;
`GET /operatori?q=`, `GET /operatori/autocompleta?q=`, `GET /operatori/csv[?modello=1]`, `POST /operatori/importa`,
`GET|PUT|DELETE /operatori/<id>`, `POST /operatori`; `GET /contratti?anno=&classificazione_id=&categoria=&operatore_id=&macro=&tipo_contratto_id=&padre_id=&stato=&rup_email=&q=&storico=`,
`GET /contratti/anni`, `GET|PUT|DELETE /contratti/<id>`, `POST /contratti`, `GET /contratti/<id>/applicativi`,
`GET|POST /contratti/<id>/ordini`, `PUT|DELETE /ordini/<id>`, `GET /contratti/<id>/ruoli` (sola lettura),
`GET /contratti/<id>/interventi`, `GET /contratti/<id>/storico`, DELETE dei contratti e degli operatori = chiusura (`valido_al`),
`GET /contratti/<id>/cronologia[?soglia_lacune=&formato=csv|docx]`, `GET /contratti/<id>/cronologia/file?percorso=`
(cronologia del contratto, calcolo al volo: progettazione/aura_cronologia.md),
`GET /contratti/<id>/dati-atto` (dati per preimpostare Crea atto: CCNN, oggetto, CIG, CUP, operatore, importi, ruoli,
accordo quadro). Permessi: `richiede_voce('contratti', 'mostra'|'usa')` importato da `auth/gruppi.py` se c'è
(TODO finché l'agente amministrazione non lo unisce: oggi basta essere autenticati). Ogni modifica va nell'audit.

## Crea atto

`NavigazioneAura.apriCreaAtto(contrattoId, ccnn:)` (`ui/navigazione.dart`) chiede al menu di aprire Atti → scheda
"Crea atto" con i parametri `contratto_id` e `ccnn`; la pagina li prende con `NavigazioneAura.istanza.prendiParametri('atti')`
e legge `/dati-atto`. Da collegare: ascolto in `home_shell.dart` (coordinatore) e lettura in Crea atto (agente atti).
Finché il menu non ascolta, il pulsante avvisa che il collegamento non è attivo.

## Importazione da NocoBase

Tolta (29/11/2026): i contratti sono già in NocoBase e AURA li usa direttamente.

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
