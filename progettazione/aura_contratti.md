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
- Database di AURA, `0050_aura_contratti_extra.sql` (`common/contratti/modelli.py`): `ordini_lavoro`
  (`contratti_aura` tolta dalla 0098 del 10/12/2026: la data di nascita è `contratti.data_avvio_procedura`) (per id e uuid del contratto). Tolte `tipi_ruolo`, `classificazioni_intervento`,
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

## CIG, CUP e proposte dei RUP (10-11/12/2026)

Decisioni dell'utente del 10/12/2026 e dell'11/12/2026 ore 00:39 (contratto comune `SPEC_proposte_contratti.md`,
sezioni 6 e 7; ipotesi in `DOMANDE_contratti.md`, sezioni «10/12/2026 – proposte dei RUP» e «11/12/2026»). Ramo
dedicato `aura/contratti-proposte`, non integrato in `v1`.

**Flusso (11/12):** il RUP (solo chi è già nella tabella `rup`, per sé stesso) compila il modulo RUP, scrive
l'oggetto con parole sue (`oggetto_rup`), salva e preme «Crea» → l'ufficio amministrativo apre «Presa in carico»
(predefinito: le inviate), seleziona la proposta e usa i tre pulsanti «Prendi in carico» (a sé), «Assegna a
collega» (e-mail al collega) e «Crea contratto»; prima di creare conferma l'oggetto esteso (precompilato con
quello del RUP, è l'unico campo che modifica); l'oggetto compatto è generato dall'esteso. Alla creazione: contratto
con la sigla dell'assegnatario, cartella e dichiarazioni di conflitto di interessi di RUP e DEC/DL.

### Schema (migrazioni 0098 e 0099)

- **Una sola tabella dei contratti**: `contratti` del database unico. AURA vi **aggiunge solo colonne NULL**
  (cambio di regola, `aura_nocobase.md`): `oggetto_rup`, `oggetto_esteso`, `proposta_id`, `ambito`,
  `referente_amministrativo`, `dec_nome`, `dec_email`, `importo_base` (l'`importo` esistente è l'aggiudicato),
  `importo_opzioni`, `importo_sicurezza`, `importo_incentivi`, `oneri_percentuale`, `procedura`,
  `operatori_invitati`, `provvedimento_tipo`, `finanziamento`, `finanziamento_dettaglio`, `incentivi`,
  `data_stipula`, `durata_giorni`, `cui`, `data_avvio_procedura` (se mancava). Nell'ORM sono facoltative «v11».
- **Tre oggetti**: `oggetto_rup` (del RUP), `oggetto_esteso` (validato dagli amministrativi; `titolo` = i suoi
  primi 255 caratteri, letto da Bitrix24), `oggetto_compatto` = colonna `oggetto_breve` (sinonimo nell'ORM, 25
  caratteri, nome della cartella; non si rinomina perché la usano trigger, storico e copie notturne).
- **CIG** (`cig`): un contratto ha zero, uno o più CIG; un CIG appartiene a un solo contratto (UNIQUE; 409 se è di
  un altro); al massimo un `principale` (controllo nell'API), che è anche `contratti.cig`. Colonne: tipo
  (principale, lotto, derivato, integrativo, ordinativo), stato (attivo, concluso, annullato), sistema (calcolato),
  piattaforma, id appalto, scheda, numero di gara, CIG dell'accordo quadro, CPV, categoria prevalente, oggetto,
  importi, data di acquisizione, RUP ANAC, registro SATER. Controllo del codice in `common/contratti/cig.py`
  (SmartCIG X/Y/Z, SIMOG numerici, PCP serie A e B, verificato su 1.237 CIG reali) con le correzioni possibili.
- **CUP**: anagrafica `cup` (codice UNIQUE, descrizione, finanziamento) e collegamento `contratti_cup`
  (contratto, CUP, `principale`): un contratto ha più CUP, lo stesso CUP serve più contratti dello stesso
  progetto; il principale è anche `contratti.cup` (testo). Niente `contratti.cup_id`.
- **Niente `contratti_aura`**: la data di nascita è `contratti.data_avvio_procedura` (la 0098 la copia dove è
  vuota e toglie la tabella). `ordini_lavoro` resta.
- **Proposte** (`proposte_contratto`, database di AURA, con `ente_id`): modulo RUP con stato bozza → inviata →
  presa_in_carico → creata (o respinta → di nuovo inviata), oggetti (`oggetto_confermato_il`: conferma
  dell'oggetto esteso), esigenza, importi, procedura, finanziamento, CUP (elenco JSON, il primo è il principale),
  CUI, ambito, DEC, durata, date, note del RUP, chi l'ha presa o assegnata, assegnatario, contratto creato,
  cartella e documenti. `sedi` e `note_amministrativo` restano nella tabella ma non si usano (11/12).
- **Sigla dell'operatore**: `users.sigla_contratti` (2-4 lettere maiuscole, unica), dell'assegnatario del contratto.

### Regole (`common/contratti/proposte.py`)

Elenchi chiusi `PROCEDURE`, `FINANZIAMENTI` (CUP obbligatorio per pnrr, pnc, stato_regione, por_fesr, art20,
misto), `AMBITI` (RA, FC, RN, «RA FC RN», SSD), esportati da `GET /riferimenti`; campi obbligatori del RUP
`OBBLIGATORI` (senza oggetto esteso né compatto); `controlla()` → dizionario campo → messaggio;
`controlla_oggetto_esteso()` per la conferma dell'amministrativo; `proponi_oggetto_compatto()` (parole significative
in CamelCase, sigle fino a 4 lettere intere, ≤ 25; la stessa regola è in `proponiCompatto` del frontend per
l'anteprima); messaggi `NON_RUP`, `PRIMA_PRENDI`, `CONFERMA_OGGETTO`, `RUP_NON_PIU`; accordi quadro e applicativi solo **L o S**, l'applicativo eredita la categoria del suo AQ; cartella
`AA\X\AAXNN_SIGLA_Ogg`, `AQNN_Ogg` nella radice, `AQNN_…\AQNNCANN_Ogg`, con `01_Istruttoria` e `03_Invito`, mai
sovrascritta (se c'è si usa, con un avviso), sempre dentro la radice; senza radice montata il contratto nasce lo
stesso e `percorso_cartella` è scritto (poi «Riprova cartella»). Codice del contratto: lo assegna il trigger; se
resta vuoto (nessun trigger) AURA lo calcola con lo stesso schema (`codice_di_riserva`).

Dichiarazioni di assenza di conflitto di interessi (`common/contratti/moduli_avvio.py`, decisione dell'11/12):
`01_DichiarazioneConflittoRUP_<codice>.odt` e `01_DichiarazioneConflitto<DEC|DL>_<codice>.odt` (DL per la
categoria L) in `01_Istruttoria`, con codice, oggetto esteso, CIG/CUP se ci sono, nome del dichiarante, luogo e
data, firma; **nessun codice fiscale né data di nascita**. Senza modelli: segnaposto con «BOZZA – modello da
sostituire con quello fornito dall'ufficio». Con i modelli dell'ufficio nella cartella `AURA_MODELLI_DICHIARAZIONI`
(`DichiarazioneConflittoRUP.odt`, `…DEC.odt`, `…DL.odt`, quello del DEC vale anche per il DL) AURA li compila
(`common/odt.compila`, segnaposto `{{ codice }}`, `{{ oggetto_esteso }}`, `{{ nome }}`, `{{ ruolo }}`,
`{{ ruolo_esteso }}`, `{{ cig }}`, `{{ cup }}`, `{{ luogo }}`, `{{ data }}`). Un file esistente non si sovrascrive.

### API

`api/src/routers/proposte.py` (prefisso `/api/v1/contratti`): `GET|POST /proposte`, `GET|PUT|DELETE
/proposte/<id>`, `POST /proposte/<id>/invia` (Crea: 422 `{errore, errori}`), `GET /presa-in-carico?stato=`
(predefinito `inviata`), `POST /proposte/<id>/prendi` (assegnatario = chi è collegato), `POST /proposte/<id>/assegna
{assegnatario_id}` (amministrativo attivo con sigla, e-mail al collega), `PUT /proposte/<id>/oggetti
{oggetto_esteso}` (solo quello: conferma, compatto generato), `POST /proposte/<id>/respingi`,
`POST /proposte/<id>/crea-contratto` (senza corpo; 422 se non presa in carico né assegnata, se l'oggetto esteso non
è confermato o se il RUP non è più attivo in `rup`), `POST /proposte/<id>/cartella`, `GET /contratti/assegnatari`,
`PUT /sigle/<user_id>` (solo amministratore). `POST /proposte` e `/invia` solo per chi è nella tabella `rup` (403);
`GET /proposte` dice `sono_rup` e il `messaggio` per chi non lo è. Permessi: `contratti.proposte` (RUP usa, Amministrativi mostra, Admin
usa, altri inattivo) e `contratti.presa_in_carico` (Amministrativi e Admin usa, altri inattivo). E-mail con
`common/posta.accoda` (senza posta configurata: un avviso nella risposta).

`api/src/routers/contratti.py`: campi nuovi in `GET|PUT|POST /contratti` (anche `oggetto_compatto`, `cig_tutti`,
`cup_tutti`, `data_nascita` = `data_avvio_procedura`); `GET|POST /contratti/<id>/cig`, `PUT|DELETE /cig/<id>`
(chiusura e «annullato»), `GET /cig/codice/<cig>` (contratto, controllo e correzioni); `GET|POST /contratti/<id>/cup`,
`PUT|DELETE /contratti/<id>/cup/<cup_id>`, `GET /cup?q=`, `POST /cup`, `PUT /cup/<id>`; `PUT /contratti/<id>` con
`cig` o `cup` cambia il principale e allinea le tabelle. `dati-atto` ha anche `cig_tutti`, `cup_tutti` e i tre oggetti.

Frontend (`frontend/src/lib/ui/contratti/`): `proposte.dart` (modulo RUP senza oggetto esteso, compatto e sedi;
messaggio per chi non è RUP) e `presa_in_carico.dart` (proposta evidenziata, pulsanti «Prendi in carico», «Assegna
a collega», «Crea contratto», «Conferma oggetto», «Respingi»; oggetto esteso con anteprima del compatto; popup se
«Crea contratto» non è ancora possibile).

Test: `common/tests/test_proposte_contratti.py` (CIG veri validi e non validi, correzioni, CUP, obbligatori,
oggetto esteso e compatto generato, cartella su radice temporanea anche AQ/CA, codice di riserva, dichiarazioni
ODT senza codice fiscale, anche da modello), `api/tests/test_proposte_api.py` (percorso completo RUP →
amministrativo → contratto, crea senza presa 422, oggetto non confermato 422, assegna a collega, utente non RUP 403,
RUP tolto 422, permessi, CIG, CUP, L/S, sigle), `frontend/src/test/proposte_contratti_test.dart`.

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
