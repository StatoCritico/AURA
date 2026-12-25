# AURA – area Contratti

Voce del menu `contratti`, pagina radice `ContrattiPage` (`frontend/src/lib/ui/contratti/contratti_page.dart`).
**Dal 29/11/2026 lavora direttamente sulle tabelle reali di NocoBase** (contratti, operatori,
tipi_contratto, classificazioni, ruoli, interventi, rup, contratti_storico: progettazione/aura_dati_ente.md);
le sezioni sotto su schema e importazione sono aggiornate di conseguenza.

## Struttura della pagina

Schede: **Tipi di contratto · Codici · Tipi di ruolo · Classificazioni · Categorie · Contratti · Operatori**
(vocabolari di NocoBase in sola lettura; si modificano solo i Codici, CCNN di AURA)
(si apre su Contratti; `ContrattiPage(scheda: 'Operatori')` apre un'altra scheda).

- Tabelle di riferimento: griglia modificabile, nuova voce, eliminazione solo se non usata (altrimenti si disattiva).
- **Contratti**, con le sottovoci (dal 18/12/2026, richiesta dell'utente; vedi «Famiglie e sottovoci» sotto):
  - *Diretti* (fino al 17/12 «Contratti», pagina unica per imprese e professionisti dell'8/12): affidamenti diretti,
    servizi professionali e contratti senza tipo (`macro=diretto`) – le schede annidate restano quelle della
    famiglia del contratto (Ordini di lavoro e Ruoli per gli affidamenti; Ruoli coperti per i servizi
    professionali, ex Incarichi, D87);
  - *Accordi quadro* – schede annidate Contratti applicativi, Ruoli;
  - *Contratti applicativi* – Ordini di lavoro, Ruoli;
  - *Gare* (tipo BG) – Ordini di lavoro, Ruoli (Ruoli coperti se di categoria I o E);
  - *Global* (global service, tipo GS) – come le gare; **vuota** finché il tipo non c'è in archivio.
  **Filtro rapido per categoria** in tutte: tutte le lettere insieme (F, L, S, U, P, O, R, A, I, E), il nome
  al passaggio del mouse. Ogni lettera è un **interruttore** (un clic accende il filtro, un secondo clic lo spegne);
  le lettere accese valgono **in OR** (`categoria=F|S`: forniture e servizi); «Tutte» le spegne. L'API accetta
  anche più famiglie in OR (`macro=a|b`).
  Famiglie: AQ → Accordi quadro, CA (o con `padre_id`) → Contratti applicativi, BG → Gare, GS → Global,
  I/E → Servizi professionali, il resto → Affidamenti. Schede annidate: Ordini di lavoro (AURA; dal 19/12/2026
  anche al posto degli Interventi, vedi «Ordini di lavoro al posto degli interventi»), Ruoli, **Cronologia** (eventi con fonte obbligatoria, conflitti, lacune,
  scadenze indicative: progettazione/aura_cronologia.md), Storico (trigger di NocoBase).
  Filtri: anno, classificazione, categoria, operatore (campo a ricerca libera con autocompletamento).
  Pulsante **Crea atto** (riga selezionata o scheda) e **Aggiungi contratto** (disattivato).
- **Operatori**: ricerca libera, Importa operatori (CSV/xlsx), Scarica CSV (operatori presenti o modello vuoto).
- Vista doppia **Elenco / Scheda** (`ui/comune/tabella_scheda.dart`, riusabile da patrimonio): griglia con tutte le
  colonne e scorrimento orizzontale, clic sulla riga selezionata per modificare una cella, doppio clic per la scheda
  singola (con precedente/successiva), ordinamento per colonna.

## Famiglie e sottovoci (18/12/2026)

Richiesta dell'utente: «nel menu patrimonio/contratti al posto di contratti (al livello di accordi quadro) ci va
Diretti, aggiungi anche Gare e Global, anche se sono vuoti».

Famiglia di un contratto (`common/contratti.famiglia`, la stessa regola in SQL in `condizione_famiglia`), vale la
prima che si applica:

| Famiglia (`macro`) | Regola | Sottovoce |
|---|---|---|
| `accordo_quadro` | tipo con sigla AQ | Accordi quadro |
| `contratto_applicativo` | tipo CA, oppure con l'accordo quadro (`padre_id`) | Contratti applicativi |
| `gara` | tipo BG (Bando di gara) | Gare |
| `global` | tipo con sigla **GS** (maiuscole o minuscole, spazi ignorati) | Global |
| `servizio_professionale` | categoria I o E | Diretti |
| `affidamento` | tutto il resto: AD, altri tipi, senza tipo | Diretti |

- **Diretti** = `macro=diretto` = affidamenti + servizi professionali, cioè tutto ciò che non è accordo quadro,
  applicativo, gara o global service. `affidamento`, `servizio_professionale` e la forma `affidamento|servizio_professionale`
  restano validi nel filtro (più valori in OR) e nelle classificazioni dei modelli di atto.
- **Global**: la tabella `tipi_contratto` di NocoBase oggi non ha un tipo global service. AURA non lo crea e non
  tocca la struttura di NocoBase (in AURA i tipi di contratto sono in sola lettura): la sottovoce resta vuota, con
  la spiegazione, finché qualcuno non crea in NocoBase un tipo con sigla **GS** (consigliata) o **GL**. Si è scelta
  la sigla e non la denominazione perché la famiglia si calcola dalla sola sigla in tutti i punti (elenco,
  scheda, cartelle, MCP) ed è univoca (`uq_tipi_contratto_sigla`).
- Una gara di **servizi professionali** (BG con categoria I o E) sta in Gare, ma la sua scheda ha i Ruoli coperti come
  i servizi professionali (`schede_annidate`, `servizio_professionale`). Prima stava in Servizi professionali.
- **Ordini di lavoro**: affidamenti, applicativi, gare e global service (`MACRO_CON_ORDINI`).
- **Modelli di atto** (Nuovo atto, `tipoContrattoAdatto`): un modello per `diretto` vale per affidamenti e servizi
  professionali; uno per `affidamento` resta proposto anche per gare e global service, che fino al 17/12 erano
  affidamenti (nessun modello già classificato sparisce).
- `/riferimenti`: `famiglie` (le famiglie di un contratto, come prima, più `gara` e `global`), `sottovoci` (ordine del
  menu), `etichette_famiglie` (anche «Diretti»). Il campo `macro` dei tipi di contratto vale `gara` o `global`
  per BG e GS; nella tabella Tipi di contratto la colonna «Sottovoce di Contratti» mostra Diretti, Gare, Global.
- Contratti senza categoria: prima il filtro `affidamento` li escludeva (in SQL `NULL IN (...)` è sconosciuto); ora
  la categoria vuota vale come «non I/E».

## Doppio clic sulle righe (18/12/2026)

Richiesta dell'utente: «verifica l'apertura della scheda al doppio click con i filtri attivi, sia in contratti che
in sedi, mi pare che non sempre funzioni».

**Causa.** Il doppio clic lo riconoscevano il `DoubleTapGestureRecognizer` di Flutter in ogni cella (`TabellaScheda`:
Contratti, Operatori, RUP, tabelle di riferimento) e la griglia trina_grid (Patrimonio, Sedi). Tutti e due vogliono il
secondo clic entro **300 ms** (Flutter anche **almeno 40 ms** dopo il rilascio del primo; trina misura con l'orologio
e vuole la stessa cella). Con il mouse del PC il doppio clic arriva fino a 500 ms (valore predefinito di Windows):
un doppio clic un po' lento, o rapidissimo, diventava due clic singoli. Il primo selezionava la riga e il secondo,
sulla riga ormai selezionata, apriva la **modifica della cella** (o la finestra del titolo) invece della scheda;
nelle Sedi il clic sulla cella già attiva la apre in modifica. Con i filtri attivi capita di più perché si clicca
una riga per guardarla e poi la si apre. Le altre ipotesi (chiavi delle righe che cambiano alla selezione, dati
ricaricati dal filtro, celle vuote senza area di tocco, scorrimento) sono state provate con i test: non perdevano
il doppio clic.

**Correzione** (componenti comuni): `ui/comune/doppio_clic.dart` (`DoppioClic`) riconosce due clic (pressione e
rilascio del tasto principale nello stesso punto) sulla stessa riga entro **500 ms**, con la riga ricavata al
rilascio. `TabellaScheda`: `Listener` su tutta l'area della cella; il primo clic seleziona subito; un clic sulla
riga già selezionata apre la modifica della cella dopo mezzo secondo, se non arriva il secondo clic; l'InkWell
resta per l'evidenziazione e per la tastiera. Patrimonio (`griglia.dart`): `Listener` attorno alla griglia, riga dal
punto (`getRowIdxByOffset`, con filtri di colonna, ordinamento e scorrimento); il doppio clic di trina non si usa
più. In più la ricerca «Cerca» delle tabelle del Patrimonio resta tornando dalla scheda singola all'elenco (prima la
griglia si ricreava vuota di filtri e mostrava tutto).

## Codici degli appalti — tabella unica di NocoBase (dal 29/11/2026)

**Decisione dell'utente (29/11/2026):** una sola tabella, `codici_appalti` del database `nocobase` (creata dal servizio di
documenti, D73), con le voci **D163, D50, D50C, D36, D36C**; il codice del contratto è `contratti.codice_appalti_id` di
NocoBase. AURA non ha più una sua tabella: la legge in sola lettura (modello `CodiceAppalti` in
`common/dati_ente/modelli.py`; nell'API il campo si chiama ancora `ccnn` e contiene il `codice`), assegna il codice vigente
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

- Tabelle di NocoBase (`common/dati_ente/modelli.py`): `contratti` (codice AAXNN assegnato dal trigger, anno,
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
  (cambio di regola, `aura_dati_ente.md`): `oggetto_rup`, `oggetto_esteso`, `proposta_id`, `ambito`,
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
Dal 21/12/2026 le dichiarazioni nascono dal modello `AURA_DICH_CONFLITTO` (`common/contratti/dichiarazioni.py`), una
per persona: chi è RUP e DEC (o DL e CSE) ne firma una sola.

Bozza della motivazione (`common/contratti/motivazione.py`, 23/12/2026): `POST /proposte/<id>/motivazione/suggerisci`
`{appunti}` → `{testo, da_completare, file}`; solo il RUP sulla sua bozza; non salva; 422 senza preventivo leggibile,
503 senza modello, 502 se il modello non risponde. «[DA COMPLETARE: …]» nella motivazione blocca l'invio.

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

- 18/12/2026: `common/tests/test_contratti.py` (famiglie gara e global, sottovoci, schede annidate),
  `api/tests/test_contratti_api.py` classe `FamiglieContratti` (Global vuota, `diretto` = `affidamento|servizio_professionale`,
  gare anche di categoria I, global service dopo aver creato il tipo GS, OR tra famiglie, ordini di lavoro),
  `frontend/src/test/contratti_test.dart` (sottovoci nell'ordine, Gare con il filtro per lettera, Global vuota,
  modelli adatti), `frontend/src/test/doppio_clic_test.dart` (Sedi e Contratti: doppio clic con ricerca, lettera,
  filtro di colonna, cella attiva o selezionata, cella vuota, doppio clic lento e rapidissimo, dopo lo scorrimento;
  senza la correzione falliscono).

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
- Global service: creare in NocoBase il tipo di contratto con sigla **GS** quando servirà (AURA non lo crea).

## Per il CHANGELOG

```markdown
## 18/12/2026 – Contratti: sottovoci Diretti, Gare e Global; doppio clic sulle righe affidabile

- **Contratti**: la sottovoce «Contratti» diventa **Diretti** (affidamenti diretti, servizi professionali e contratti
  senza tipo); dopo Accordi quadro e Contratti applicativi arrivano **Gare** (tipo BG) e **Global** (global service,
  tipo con sigla GS o GL). Global resta vuota, con la spiegazione, finché il tipo non si crea in NocoBase: AURA non
  lo crea. Filtro rapido per lettera anche nelle nuove; gare e global service hanno ordini di lavoro, interventi e
  ruoli (i ruoli coperti se di categoria I o E). L'API accetta `macro=diretto`, `gara`, `global`; `affidamento` e
  `servizio_professionale` restano validi. I modelli di atto per gli affidamenti restano proposti anche per gare e
  global service.
- **Doppio clic sulle righe** (Contratti, Operatori, RUP, tabelle, Sedi e tutte le tabelle del Patrimonio): ora lo
  riconosce AURA, con due clic sulla stessa riga entro mezzo secondo. Prima i doppi clic un po' lenti del mouse
  (oltre 300 ms) o rapidissimi aprivano la modifica della cella invece della scheda. Il primo clic seleziona subito
  la riga; un clic sulla riga già selezionata modifica la cella dopo mezzo secondo.
- **Patrimonio**: la ricerca «Cerca» resta tornando dalla scheda singola all'elenco.
- Nessuna migrazione.
```

## Per il file di aggiornamento

```markdown
**Contratti (sottovoci) e doppio clic** – nessuna migrazione, nessuna variabile nuova. Si ricostruiscono API e
frontend (`docker compose build api frontend` e `docker compose up -d api frontend`, come gli altri aggiornamenti).

Prove nel browser (Ctrl+F5 dopo l'aggiornamento):
1. **Contratti → Contratti**: le sottovoci sono, nell'ordine, *Diretti · Accordi quadro · Contratti applicativi ·
   Gare · Global*. Diretti mostra gli stessi contratti della vecchia sottovoce «Contratti» tranne i bandi di gara
   (tipo BG), che ora stanno in Gare. Global è vuota con il testo «Nessun global service…»: è giusto.
2. In **Gare** e **Global** ci sono le lettere della categoria; un clic su una lettera filtra.
3. **Doppio clic** in Diretti con una lettera accesa: il doppio clic su una riga apre la sua scheda, anche fatto
   con calma (due clic entro mezzo secondo), anche sulla riga già selezionata e sul titolo. Un solo clic sulla riga
   selezionata apre la modifica della cella dopo mezzo secondo.
4. **Patrimonio → Sedi**: scrivi nella casella Cerca e premi Invio; doppio clic su una riga → scheda singola; torna
   a «Elenco»: la ricerca è ancora lì. Doppio clic anche dopo aver scorso l'elenco e con i filtri per colonna.
5. **Contratti → Tipi di contratto**: la colonna «Sottovoce di Contratti» mostra Diretti per AD, Gare per BG.
6. Facoltativo, quando servirà il global service: in NocoBase si crea il tipo di contratto con sigla **GS**
   (denominazione «Global service»); i contratti di quel tipo compaiono in Global.
```

## Tipi di ruolo – 18/12/2026

**Richiesta:** «i tipi di ruolo non sono stati importati, aggiungiamoli».

**Dove stanno e perché la scheda era vuota.** I tipi di ruolo hanno due posti nell'archivio:
- la tabella **`tipi_ruolo`**, creata da NocoBase con il servizio di documenti 1.2.0 (`estendi_documenti.py`, piano di
  sviluppo D74 del 18/10/2026: 8 tipi iniziali, sigla, fonte, `nomi_bitrix`) e portata nel database di AURA con la
  fusione del 29/11 (`deploy/datitec/fusione/tabelle_dati.txt`). AURA non la leggeva: non c'era nessun modello;
- la colonna **`ruoli.tipo_ruolo`**: il nome del tipo (processo Bitrix24 «Tipi di ruolo», 1042) copiato in ogni ruolo
  dalle copie notturne.

La scheda Contratti → Tipi di ruolo mostrava soltanto i valori distinti di `ruoli.tipo_ruolo`: con lo specchio dei
ruoli vuoto (o senza tipo) la scheda era vuota, anche se la tabella `tipi_ruolo` aveva le sue voci.

**Soluzione (nessuna migrazione).** `tipi_ruolo` è una tabella creata da NocoBase di cui il repository non ha la
struttura (il kit del servizio di documenti non è nel repository; dal piano è certa solo `nomi_bitrix`): una
migrazione di AURA non deve toccarla, e un file SQL di soli dati dovrebbe indovinare i nomi delle colonne. Si è scelto
quindi:
- **lettura adattiva** (`common/contratti/tipi_ruolo.py`): AURA legge le colonne reali della tabella e usa la prima che
  trova per il nome (`denominazione`, `nome`, `titolo`…), per il codice (`codice`, `sigla`), `nomi_bitrix` e `fonte`;
- **elenco della scheda** = voci della tabella + tipi usati nei ruoli che non vi corrispondono + voci dell'elenco di
  riferimento che mancano, con le colonne Codice, Tipo di ruolo, Nomi in Bitrix24, Ruoli (quanti ruoli lo usano),
  Dove (Tabella dell'archivio / Solo nei ruoli / Da importare), Fonte. Il confronto ignora maiuscole, spazi doppi,
  punti e apostrofi tipografici e usa anche codici e `nomi_bitrix` («D.L.» = «DL» = DLL). I menu a tendina
  (`/riferimenti`) ricevono gli stessi nomi;
- **pulsante «Importa i tipi di ruolo…»** (solo amministratore, con «Usa» sulla scheda): anteprima con le colonne
  trovate e le voci che mancano (tutte spuntate, si possono togliere), poi conferma. Si aggiungono solo righe nuove
  (nessuna voce si modifica o si cancella), con `created_at`/`updated_at` (o `createdAt`/`updatedAt`), `sort`/`ordine`
  e l'id successivo se la tabella non ha l'auto_increment; i tipi presi dai ruoli ricevono una sigla dalle iniziali.
  Se la tabella manca o ha colonne obbligatorie sconosciute, l'anteprima lo dice e non scrive nulla. Rieseguibile:
  la seconda volta non c'è niente da aggiungere. Nell'audit: `contratti.tipi_ruolo` / `IMPORTA` con il numero.

Motivo del pulsante invece del file SQL: si adatta alle colonne reali, fa vedere prima cosa scrive, e serve anche in
futuro quando in Bitrix24 compare un tipo nuovo.

**Elenco di riferimento e fonti** (in `RIFERIMENTO`, con la fonte in ogni voce):
- gli 8 tipi iniziali del piano (D74): IMP Impresa affidataria, RUP Responsabile unico del progetto
  (D.Lgs. 36/2023 art. 15), DLL Direttore dei lavori (art. 114 e all. II.14), DEC Direttore dell'esecuzione del
  contratto (art. 114 e all. II.14), CSP e CSE Coordinatore per la sicurezza in progettazione / in esecuzione
  (D.Lgs. 81/2008 artt. 89, 91, 92), PROG Progettista (art. 41 e all. I.7), COLL Collaudatore (art. 116 e all. II.14).
  I nomi di DLL e CSE sono quelli d'esempio del commento di `ruoli.tipo_ruolo` (01_struttura.sql);
- DO Direttore operativo, IC Ispettore di cantiere (all. II.14), VER Verificatore del progetto (art. 42 e all. I.7): i
  tipi che AURA proponeva già (DOMANDE_contratti.md, punto 4).
Non aggiunti (nessuna fonte del piano li prevede): supporto al RUP, verificatore di conformità.

**Domande aperte.** I codici usati dal servizio di documenti per `ruoli.<CODICE>` (es. l'impresa è «IMP»?) e i nomi
reali in Bitrix24 (`nomi_bitrix`, «da verificare» nel D74): con l'anteprima sul server si vedono le colonne e le voci
presenti; se i codici differiscono, le voci già presenti restano come sono (il confronto avviene anche per nome).
La descrizione breve della scheda in `contratti_page.dart` («I tipi di ruolo dei ruoli di Bitrix24…») non è stata
cambiata per non toccare il file dell'altro agente: testo proposto «Tipi di ruolo: tabella dell'archivio, tipi usati nei
ruoli di Bitrix24 ed elenco di riferimento (D74)».

**Test.** `common/tests/test_tipi_ruolo.py` (8: normalizzazione, alias, sigle, unione, importazione con colonne di
NocoBase, tabella assente, colonna obbligatoria sconosciuta); `api/tests/test_contratti_api.py` (`TipiRuolo`:
anteprima che non scrive, conferma con le voci scelte, seconda importazione, audit; 403 per il non amministratore);
`frontend/src/test/tipi_ruolo_test.dart` (colonne, pulsante solo per l'amministratore, scelta e conferma).

### Per il CHANGELOG

## 18/12/2026 – Tipi di ruolo
- Contratti → Tipi di ruolo: la scheda non è più vuota. Mostra la tabella dei tipi di ruolo dell'archivio, i tipi usati
  nei ruoli di Bitrix24 e quelli dell'elenco di riferimento (8 tipi del piano più direttore operativo, ispettore di
  cantiere e verificatore, con la fonte normativa), con codice, nomi in Bitrix24, numero di ruoli, dove si trova e fonte.
- Nuovo pulsante «Importa i tipi di ruolo…» (solo amministratore): anteprima delle voci che mancano, scelta, conferma;
  aggiunge solo righe nuove alla tabella dell'archivio, nelle colonne che trova. Nessuna migrazione.

### Per il file di aggiornamento

Nessuna migrazione e nessun comando SQL. Cambiano le immagini di **api** e **frontend** (passi A e B come gli altri
aggiornamenti: `sudo docker compose build frontend api`, `sudo docker compose up -d`, controllo `ready` = `200`).

**B.x (facoltativo, sola lettura) Guarda la tabella dei tipi di ruolo**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura -e "SHOW COLUMNS FROM tipi_ruolo; SELECT COUNT(*) AS tipi FROM tipi_ruolo; SELECT tipo_ruolo, COUNT(*) FROM ruoli GROUP BY tipo_ruolo;"'
```
- **Esito giusto:** l'elenco delle colonne di `tipi_ruolo`, quante voci ha (8 se il servizio di documenti l'ha
  riempita) e i tipi usati nei ruoli. Mandami l'uscita: serve a controllare i nomi delle colonne.
- **Se va male:** `Table 'aura.tipi_ruolo' doesn't exist`: la tabella non c'è; la scheda mostra comunque i tipi, ma il
  pulsante d'importazione dirà che non può scrivere. Mandami il messaggio.

**C.x Contratti → Tipi di ruolo** (come amministratore, dopo Ctrl+F5)
- Apri **Contratti → Tipi di ruolo**.
- **Esito giusto:** la tabella non è vuota: righe con Codice, Tipo di ruolo, Nomi in Bitrix24, Ruoli, Dove, Fonte. Le
  righe «Tabella dell'archivio» sono quelle già presenti; «Da importare» e «Solo nei ruoli» quelle che mancano.
- Premi **Importa i tipi di ruolo…**.
- **Esito giusto:** la finestra mostra «Colonne trovate: nome = …, codice = …» e l'elenco delle voci da aggiungere,
  spuntate, con la fonte. Togli la spunta a quelle che non vuoi, poi **Aggiungi N tipi di ruolo**: messaggio «Tipi di
  ruolo aggiunti: N»; nella tabella quelle righe passano a «Tabella dell'archivio». Riaprendo il pulsante: «Nessun tipo
  di ruolo da aggiungere».
- **Se va male:** un testo rosso nella finestra (es. «colonne obbligatorie che AURA non sa riempire: …» o «non c'è la
  tabella tipi_ruolo») oppure un errore dopo «Aggiungi»: non riprovare, mandami il testo e l'uscita del passo B.x.
- Un utente non amministratore vede l'elenco ma non il pulsante.

## Tabelle modificabili, Global e Gare – 18/12/2026

### Decisioni dell'utente (18/12/2026)

- 11:09 – «nocobase va lasciato fuori, quindi le tabelle devono essere tutte modificabili in AURA. i GS li numeriamo
  come gli AQ (GS01 ecc. quello attuale è il GS04). le gare le numeriamo come gli affidamenti, con la lettera G
  (27G01 e così via).»
- 11:17 – «aura deve essere autonoma anche da bitrix24 quindi anche le tabelle indicate come derivate da bitrix vanno
  trasferite e rese modificabili dentro aura».
- 11:26 – le copie notturne finora non hanno portato dati da Bitrix24 (tabelle vuote o senza valori da impostare):
  **il flusso si inverte**. AURA è l'unica fonte autorevole per tutto; se ci sarà sincronizzazione sarà solo
  AURA → Bitrix24 (copie notturne dell'utente, da riscrivere da parte sua). In AURA non si costruisce altra
  sincronizzazione oltre a quella dei RUP già esistente (Archivi → Webhook).

Conseguenze: la regola storica «le migrazioni di AURA non alterano le tabelle di NocoBase» è superata (vedi
`progettazione/aura_dati_ente.md` e `COORDINAMENTO_AGENTI.md`): le migrazioni possono cambiare vincoli, trigger e righe,
in modo prudente e rieseguibile. Restano: nessuna cancellazione di righe dove c'è `valido_al` (si chiude la riga),
`origine = 'aura'`, `creato_da`/`modificato_da`, audit di ogni scrittura, permessi «Usa»/«Mostra» per scheda.
Nessun campo è più «di Bitrix24, in sola lettura»: resta tecnico solo `bitrix_id` (e gli id Bitrix24 degli
operatori), visibile ma non scrivibile a mano.

### Cosa era in sola lettura e cosa è cambiato

| Dove | Prima | Ora |
|---|---|---|
| Contratti → **Tipi di contratto** (`tipi_contratto`) | elenco; inserimento/modifica/eliminazione 409 | griglia e scheda modificabili (sigla, denominazione, note, valido), «Nuova voce», «Elimina» = chiude (`valido_al`). Sigle **AQ, CA, BG, GS** fisse (non si rinominano, non si chiudono, nessun altro tipo le prende): decidono il codice nei trigger e la sottovoce; la sigla di un tipo usato da contratti non si cambia (cambierebbe la loro sottovoce). Sigla: maiuscole e cifre, max 10, unica anche tra i chiusi |
| Contratti → **Codici** (`codici_appalti`) | sembrava modificabile ma l'API rispondeva 409 | modificabili (codice, denominazione, vigente dal/al, riferimento normativo e URN se le colonne ci sono, note), «Nuova voce»; la tabella non ha `valido_al`: «Elimina» cancella **solo** se nessun contratto usa il codice (altrimenti si chiude con «Vigente fino al»); un altro collegamento del database (servizio di documenti) che impedisce la cancellazione torna come 409 |
| Contratti → **Tipi di ruolo** (`tipi_ruolo`) | elenco e «Importa» (amministratore) | in più: «Nuova voce» (nome, codice – vuoto: le iniziali –, nomi in Bitrix24), modifica di nome, codice, nomi in Bitrix24, fonte delle voci della tabella; le righe «Da importare»/«Solo nei ruoli» si aggiungono prima; «Elimina»: chiude se la tabella ha `valido_al`, altrimenti cancella solo se nessun ruolo usa quel tipo (nome, codice o nomi in Bitrix24). Doppioni di nome o codice: 409 |
| Contratti → **Classificazioni** (`classificazioni`) | elenco | modificabili (sigla, denominazione, criterio, ordine, note, valida), «Nuova voce», «Elimina» = chiude; sigla fissa se usata da contratti o interventi; `bitrix_id` visibile, tecnico |
| Contratti → **Categorie** | elenco | **resta in sola lettura**: non è una tabella ma il vincolo `ck_contratti_categoria` e la lettera del codice AAXNN nei trigger; una lettera nuova richiede una migrazione (vincolo, trigger, cartelle) |
| Contratti, campo **Fase** (`stato`) | «Fase (Bitrix24)», sola lettura | modificabile in griglia e scheda (menu con i valori del vincolo `ck_contratti_stato`; per i servizi professionali, categorie I ed E, solo affidamento, esecuzione, consegna, verifica, chiusura, revoca); va nello storico |
| Contratti, campo **Classificazione** | «Classificazione (Bitrix24)», sola lettura | modificabile (menu delle classificazioni valide) |
| Scheda del contratto → **Interventi** | specchio di Bitrix24 in sola lettura | «Nuovo intervento» (titolo, categoria lavori/servizi/forniture, codice, classificazione), modifica di tutti i campi (codice, titolo, categoria, fase, classificazione, ordine di lavoro, importo, date, RUP, note), «Elimina» = chiude. `bitrix_id` vuoto per le righe di AURA |
| Scheda del contratto → **Ruoli** e **Ruoli coperti** | specchio di Bitrix24 in sola lettura («si modificano in Bitrix24») | «Nuovo ruolo» (ruolo dai tipi di ruolo, titolo, collega; nei ruoli coperti il contratto servito), modifica di ruolo, titolo, collega, fase, date, compenso, note; «Elimina» = chiude |
| Operatori | già modificabili | invariato; `bitrix_company_id`/`bitrix_contact_id` restano tecnici (come `bitrix_id`) |
| Patrimonio: ambiti, comuni, sedi, padiglioni, catasto, visure | già modificabili | invariato |
| Patrimonio → dati di visura (`catasto_visure`) | sola lettura | **resta in sola lettura**: è calcolata dall'allineamento delle visure (Visure → Allinea dati) e un valore scritto a mano sarebbe sovrascritto alla prossima visura; le correzioni si fanno nella tabella `catasto` |
| Contratti: codice, progressivo, anno, categoria, sigla | fissi | **restano fissi**: li assegna e li controlla il trigger (`trg_contratti_codice_ins`/`_upd`); id, uuid, date di sistema, `origine` sono di sistema |
| «Aggiungi contratto» | disattivato | **resta disattivato** (non va attivato ora); l'API `POST /contratti` c'è e accetta anche il codice di un global service esistente (GSNN) |

API (`api/src/routers/contratti.py`, logica in `common/contratti/vocabolari.py` e `common/contratti/tipi_ruolo.py`):
`POST/PUT/DELETE /tabelle/<tipi|classificazioni|codici|tipi-ruolo>`, `POST /contratti/<id>/interventi`,
`PUT/DELETE /interventi/<id>`, `POST /contratti/<id>/ruoli` (`?mappato=1` per i ruoli coperti),
`PUT/DELETE /ruoli/<id>`; `stato` e `classificazione_id` accettati in `PUT /contratti/<id>`. Scritture con «Usa» sulla
scheda (`contratti.tipi`, `contratti.codici`, `contratti.tipi_ruolo`, `contratti.classificazioni`; interventi e ruoli
con `contratti.contratti`), audit (`contratti.<tabella>`, CREA/MODIFICA/CHIUDE/ELIMINA), `origine='aura'`,
`creato_da`/`modificato_da`; errori dei vincoli come 422, doppioni e voci in uso come 409.

### Codici dei global service e delle gare (migrazione 0109)

- **Global service: `GSNN`** (GS01, GS02…): numero successivo tra i codici GS, **non si azzera ogni anno** (come gli
  AQ); tipo di contratto **GS «Global service»** (la 0109 lo crea se manca). Senza padre, categoria a scelta (non U,
  fissa dalla creazione), progressivo vuoto; l'anno si può correggere (non è nel codice). Un GSNN si può anche
  scrivere a mano, per registrare un global service che esiste già.
- **Il GS04 che esiste oggi**: va registrato **prima** di creare altri GS, con il codice scritto, così il successivo
  sarà GS05 (se si crea prima un GS senza codice, prende GS01). Oggi «Aggiungi contratto» è disattivato: si inserisce
  con una riga SQL (passo B facoltativo qui sotto) o, quando il pulsante sarà attivo, scrivendo il codice GS04 con il
  tipo GS. Con l'API: `POST /api/v1/contratti/contratti` con `{"codice": "GS04", "tipo_contratto_id": <id del GS>,
  "anno": …, "categoria": "S", "oggetto_breve": …, "titolo": …}`.
- **Gare: `AAGNN`** (27G01 = prima gara del 2027): anno a 2 cifre, lettera **G**, progressivo **per anno tra le gare**
  (2 cifre, 3 oltre 99), tipo **BG** «Bando di gara». **Decisione**: la G sta **solo nel codice**; la categoria del
  contratto resta quella vera (L, S, F, I, E…, non U), scelta alla creazione e fissa, così le lettere dei filtri e i
  servizi professionali (ruoli coperti per le gare I ed E) continuano a funzionare; il progressivo resta **vuoto**
  (le gare non consumano i numeri AAXNN: dopo 27G01 il primo lavoro del 2027 è ancora 27L01). Anno fisso (è nel codice).
- I codici GS.. e AAG.. sono riservati ai tipi GS e BG (il trigger rifiuta un AD con 27G05). Per GS e gare AAGNN il
  tipo di contratto e il padre sono fissi dalla creazione (il codice dipende dal tipo).
- **I BG già registrati** con un codice AAXNN restano come sono; un BG inserito con un codice AAXNN scritto a mano
  segue ancora le regole di prima (compatibilità); un BG senza codice prende AAGNN.
- Vincolo `ck_contratti_codice_formato`: `^([0-9]{2}([FLISEPORA][0-9]{2,3}|G[0-9]{2,3}|U(MT|BT|GN|GC|AA))|AQ[0-9]{2}(CA[0-9]{2})?|GS[0-9]{2})$`
  (stesso valore in `FORMATO_CODICE_CONTRATTO`, `common/dati_ente/modelli.py`).

### Famiglie (`common/contratti/__init__.py`)

- **global** = tipo GS **oppure** codice che comincia con `GS`; **gara** = tipo BG **oppure** codice AAGNN
  (terzo carattere `G`, che non esiste negli altri codici). Il tipo vale per primo (un BG con codice GS è una gara).
  Stesse regole in `famiglia(…, codice)` e in `condizione_famiglia` (SQL). `tipo_da_codice` riconosce anche GS e BG.
- Testi: la sottovoce Global non dice più «il tipo si crea in NocoBase»; guida e descrizioni delle tabelle aggiornate.
- **Cartelle CONTRATTI** (`common/atti_aura.py`, `cartella_derivata`, solo quando `percorso_cartella` è vuoto): i GS
  stanno **nella radice come gli AQ** (`GS04_Oggetto\NN_Fase`); le gare come gli affidamenti (`27\G\27G01_SIGLA_Oggetto`).
  Da confermare (domande aperte). `common/fasi_contratti.py` (dell'altro agente) riconosce già `27G01_…` come cartella
  di contratto; i GS stanno nella radice e non dentro un altro contratto.
- MCP: le descrizioni degli strumenti `contratto` e `atti_del_contratto` citano anche GSNN e AAGNN (la ricerca è per
  codice esatto, già compatibile). Cronologia: nessun uso del formato del codice.

### Migrazione 0109 (`deploy/k8s/sql/0109_contratti_global_gare.sql`)

Rieseguibile, MySQL 8 (provata su MySQL 8.0.46 con lo schema 01_struttura + v9 dell'archivio, due volte di seguito, e
su un database vuoto come nella CI, con tutte le migrazioni 0001-0109 in ordine):
1. tipo GS «Global service» (origine `aura`, con `createdAt`/`created_at`… se la tabella li ha) se manca;
2. nuovo `ck_contratti_codice_formato` (solo se non contiene già GS);
3. `trg_contratti_codice_ins` e `trg_contratti_codice_upd` ricreati (stessa struttura della v9, con i rami GS e BG);
4. `interventi.bitrix_id` e `ruoli.bitrix_id` facoltativi (NULL) per le righe create da AURA (restano unici);
5. controlli finali: tipi GS e BG con il numero di contratti, codici GS e di gara, formato, `bitrix_id` facoltativo,
   trigger «OK 0109».

Prerequisito: tabelle alla v9 (si ferma con un messaggio se il codice è più corto di 10 caratteri o il formato non ha
gli AQ). Senza la tabella `contratti` (CI, installazione nuova) crea una tabella provvisoria con le sole colonne usate
dai trigger, vi crea i trigger (così la CI ne controlla la sintassi) e la cancella. Lo storico non cambia; il numero
dei trigger resta 29. Prove fatte sul MySQL 8 (esiti attesi tutti verificati): GS automatico, GS04 a mano e poi GS05;
GS con codice errato, senza tipo, utenza, con padre: rifiutati; 27G01, 27G02 (categoria S), 26G01; 27L01 dopo le
gare; gara con anno incoerente e 27G11 con tipo AD rifiutati; BG con codice AAXNN a mano accettato come prima; AQ01
automatico; utenza; correzione dell'anno del GS sì, della gara no; cambio di tipo di GS, gara e AD→GS rifiutati;
modifica del titolo della gara con storico.

### Test

- `common/tests/test_contratti.py`: famiglie anche dal codice, `tipo_da_codice`, formato del codice, cartelle GS/gare.
- `api/tests/test_contratti_api.py`: `TabelleModificabili` (tipi: nuova, doppione, sigla non valida, sigle di sistema,
  sigla in uso, chiusura e riapertura, origine/creato_da; classificazioni; codici: nuovo, doppione, date, cancellazione,
  codice in uso 409; fase e classificazione del contratto, fasi dei servizi professionali, storico; interventi e ruoli:
  nuovo, controlli, modifica, `bitrix_id` non scrivibile, chiusura; «Mostra» → 403), `TipiRuolo.test_modifica`,
  `CodiciGlobalGare` (27G01, 27G02, 27L01, GS04 a mano e GS05, codice a mano vietato per le gare, famiglie dal solo
  codice). Simulazione SQLite dei trigger GS/gara in `common/dati_ente/prova.py`.
- Flutter: `test/tabelle_modificabili_test.dart` (colonne modificabili, «Nuova voce» con POST, categorie fisse,
  «Mostra»), `test/contratti_test.dart` (fase e classificazione modificabili con le scelte).

### Da fare nelle copie notturne (piano di sviluppo) – flusso invertito

Le copie notturne (servizio esterno dell'utente) **non devono più scrivere da Bitrix24 verso AURA**. Se servirà,
sincronizzano solo **AURA → Bitrix24**. Campi e tabelle che oggi (secondo `aura_dati_ente.md` e `aura_bitrix.md`) vanno
da Bitrix24 all'archivio e che d'ora in poi sono autorevoli in AURA:

| Tabella.campo | Prima (Bitrix24 → archivio) | Da fare (AURA → Bitrix24) |
|---|---|---|
| `contratti.stato` (fase) | dal 27/10 (D94) | scrivere la fase del contratto (1044) da AURA |
| `contratti.classificazione_id` | dalla 1.2 (D98) | scrivere la classificazione da AURA |
| `interventi` (tutta: codice, titolo, categoria, stato, contratto, sede, classificazione, date, importo, ordine di lavoro, `rup_nome` da `ufCrm15Rup`) | specchio dell'entità 1046 | **dal 19/12/2026 superata**: gli interventi sono ordini di lavoro (`ordini_lavoro`, migrazione 0115). Le copie notturne non devono più scrivere `interventi`; se servirà, creare/aggiornare gli Interventi (1046) di Bitrix24 dagli OdL (`ordini_lavoro.bitrix_id` per quelli convertiti) |
| `ruoli` (titolo, tipo di ruolo, contratto del professionista, contratto servito, collega, stato, date, compenso) | specchio dei Ruoli (D87) | come sopra, dal processo dei Ruoli |
| `ruoli.tipo_ruolo` e tabella `tipi_ruolo` (anche `nomi_bitrix`) | nomi dal processo «Tipi di ruolo» 1042 | elenco dei tipi da AURA verso 1042 |
| `classificazioni` (voci) | specchio (con `bitrix_id`) | elenco da AURA |
| `bitrix_id` di tutte le tabelle, `operatori.bitrix_company_id`/`bitrix_contact_id` | scritti dalle copie | **unico ritorno ammesso**: l'id dell'elemento creato in Bitrix24 |
| `contratti.rup_email` → `ufCrm13Rup` + `assignedById` | già AURA → Bitrix24 | invariato (stesse regole di Archivi → Webhook) |

Regole dei codici per Bitrix24 (titoli, cartelle): **GSNN** numerati come gli AQ (non si azzerano), il GS04 esistente
da registrare prima; **AAGNN** per anno tra le gare (lettera G solo nel codice, categoria vera del contratto); i codici
li assegna solo il database di AURA, le copie non devono generarli. Lo storico (`contratti_storico`) registra le
modifiche fatte da AURA con l'utente AURA; quelle delle copie notturne (utente MySQL `flussi_patrimonio`) come
«copie_notturne»: dopo l'inversione non dovrebbero più comparire.

### Cosa manca ad AURA per gestire tutto da sola (da verificare, niente strutture inventate)

- **Fasi di interventi e ruoli** (`interventi.stato`, `ruoli.stato`, VARCHAR(60)): sono i nomi delle fasi delle
  pipeline di Bitrix24 (Interventi 1046, Ruoli) e in AURA non c'è un vocabolario: oggi si scrivono come testo libero.
  Serve l'elenco delle fasi (da Bitrix24, `b24_read_pipelines`) per farne un menu.
- **Codice degli interventi** (`I<AA>-<progressivo>`, commento di `interventi.codice`): lo assegnava Bitrix24; in AURA
  non c'è una regola né un trigger. Va decisa la numerazione (come per i contratti?) o resta testo libero.
- **RUP degli interventi**: `interventi.rup_nome` è solo un nome (nessuna e-mail né collegamento a `rup`): si scrive a
  mano; per collegarlo alla tabella `rup` servirebbe una colonna nuova (`rup_email`), da decidere.
- **`ruoli.tipo_ruolo`** è testo, non un collegamento a `tipi_ruolo`: AURA propone i nomi della tabella, ma non c'è un
  vincolo.
- **Campi dei processi Bitrix24 che l'archivio non ha**: non ho l'elenco dei campi delle entità 1044, 1046 e Ruoli (si
  leggono con `b24_crm_fields`); quelli senza colonna nell'archivio oggi non sono in AURA. Da confrontare prima di
  spegnere Bitrix24 come fonte.
- `ruoli.intervento_id` non è più usato (D87) e resta vuoto.

### Risposte dell'utente (19/12/2026, 00:45)

1. **I servizi professionali non hanno gli OdL, hanno i ruoli** (anche gare e global service di categoria I/E):
   scheda «Ordini di lavoro» assente, POST degli ordini 409, la 0115 non converte i loro interventi (riga di
   controllo dedicata).
2. Contabilizzato/liquidato: confermato.
3. Numero libero per gli interventi convertiti: confermato.
4. Segnaposto `odl_*` solo nei modelli che li hanno: confermato.
5. Riconoscimento degli OdL non collegato all'assistente: confermato.

### Testo delle domande (per memoria)

1. **Cartelle dei GS**: nella radice di CONTRATTI come gli AQ (`GS04_Oggetto`)? E le gare in `27\G\27G01_SIGLA_Oggetto`
   come gli affidamenti, o anche loro nella radice?
2. **Categoria dei GS**: libera (non U) come ho fatto, o sempre S (servizi)?
3. **Fasi di interventi e ruoli**: mi mandi le fasi delle pipeline (o le leggo da Bitrix24) per farne un menu?
4. **Codice degli interventi** creati in AURA: numerazione automatica `I<AA>-<n>` o testo libero?
5. **Tipo GL**: AURA lo tratta ancora come sinonimo di GS (Global); se non serve lo togliamo.

**Risposte dell'utente (18/12, 12:35)**: 1 «stanno come adesso»; 2 categoria libera («di fatto sono appalti misti di
servizi e lavori con prevalenza di servizi»); 3 «l'elenco di fasi è quello dei contratti, per tutti» → la fase di
interventi e ruoli si sceglie dallo stesso elenco dei contratti (`FASI_CONTRATTO`; vuota ammessa; i valori arrivati da
Bitrix24 fuori elenco restano visibili finché non si cambiano); 4 da spiegare meglio (vedi sotto); 5 GL tolto: solo GS.
Per la 4: la tabella `interventi` (scheda del contratto → Interventi) era lo specchio degli Interventi di Bitrix24; il
piano prevedeva il codice `I<AA>-<progressivo>`. Per ora il codice resta libero.

### Per il CHANGELOG

## 18/12/2026 – Tabelle tutte modificabili in AURA, codici dei global service (GSNN) e delle gare (AAGNN)
- Decisioni dell'utente: NocoBase non è più l'interfaccia e AURA è autonoma da Bitrix24 (flusso invertito: solo AURA →
  Bitrix24). Le migrazioni di AURA possono cambiare vincoli, trigger e righe delle tabelle dei dati.
- Contratti → Tipi di contratto, Codici, Tipi di ruolo, Classificazioni: si modificano in AURA (griglia, scheda,
  «Nuova voce», «Elimina»: tipi e classificazioni si chiudono, codici e tipi di ruolo si cancellano solo se non usati).
  Le sigle AQ, CA, BG e GS sono fisse. Le categorie restano fisse (vincolo del database).
- Contratti: fase e classificazione modificabili; interventi e ruoli si aggiungono, si modificano e si chiudono dalla
  scheda del contratto. Nessun campo «di Bitrix24» in sola lettura: resta tecnico solo l'ID Bitrix24.
- Codici nuovi: global service **GSNN** (GS01, GS02…, numerati come gli accordi quadro; tipo GS «Global service»
  creato dalla migrazione) e gare **AAGNN** (27G01: anno, G, progressivo tra le gare dell'anno; la categoria resta
  quella del contratto). Sottovoci Global e Gare anche dal codice. Cartelle dei GS nella radice come gli AQ.
- Migrazione 0109 (vincolo del codice, trigger del codice, tipo GS, `bitrix_id` facoltativo in interventi e ruoli).

### Per il file di aggiornamento

Una migrazione (**0109**). Cambiano le immagini di **api** e **frontend**. Nessun cambio al file `.env`.

**B.a Copia di sicurezza delle tabelle toccate** (prima della migrazione)
```bash
sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --triggers aura contratti tipi_contratto interventi ruoli' > ~/aura_prima_0109.sql && ls -lh ~/aura_prima_0109.sql
```
- **Esito giusto:** l'avviso sulla password (da ignorare) e un file di qualche centinaio di kB.
- **Se va male:** file vuoto o errore: fermati e mandami il messaggio.

**B.b Controllo prima** (sola lettura: i trigger devono essere quelli della v9)
```bash
echo "SELECT TRIGGER_NAME, IF(ACTION_STATEMENT LIKE '%''AQ''%', IF(ACTION_STATEMENT LIKE '%''GS''%', 'gia 0109', 'v9'), 'ALTRO') AS versione FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = 'aura' AND TRIGGER_NAME LIKE 'trg_contratti_codice%'; SELECT sigla, denominazione FROM tipi_contratto ORDER BY sigla;" | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura'
```
- **Esito giusto:** `trg_contratti_codice_ins v9` e `trg_contratti_codice_upd v9` (o `gia 0109` se la rilanci); i tipi AD, AQ, BG, CA (e altri se
  ci sono). Se c'è già un tipo **GL** dimmelo.
- **Se va male:** una riga `ALTRO` o nessuna riga: fermati e mandami l'uscita (i trigger non sono quelli attesi).

**B.c Applica la migrazione 0109**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0109_contratti_global_gare.sql && echo "ok 0109"
```
- **Esito giusto:** `tabelle dell archivio`; una tabella con **BG** e **GS** (GS «Global service», valido, 0 contratti);
  i conteggi dei codici (0 GS e 0 gare la prima volta); `formato_codice_con_GS_e_G OK`; `interventi YES`, `ruoli YES`;
  i due trigger `OK 0109`; poi `ok 0109`.
- **Se va male:** «Tabella contratti non alla v9…» o un altro errore: fermati e mandami il messaggio (la migrazione si
  può rieseguire; la copia di B.a permette di tornare indietro).

**B.d (facoltativo) Registra il GS04 che esiste già** – solo se non è già nella tabella e prima di crearne altri.
Sostituisci anno, categoria, oggetto breve (max 40 caratteri, senza spazi) e titolo con quelli veri; RUP facoltativo
(un'e-mail della tabella RUP):
```bash
echo "INSERT INTO contratti (codice, anno, categoria, oggetto_breve, titolo, tipo_contratto_id, origine, creato_da, modificato_da) SELECT 'GS04', 2024, 'S', 'OggettoBreve', 'Titolo del global service', id, 'aura', 'migrazione 0109', 'migrazione 0109' FROM tipi_contratto WHERE sigla = 'GS'; SELECT id, codice, anno, categoria, titolo FROM contratti WHERE codice LIKE 'GS%';" | sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura'
```
- **Esito giusto:** una riga `GS04` con i dati scritti.
- **Se va male:** `Duplicate entry 'GS04'`: c'è già, va bene così; un altro messaggio: mandamelo.

**B.e** Ricostruisci e riavvia come gli altri aggiornamenti: `sudo docker compose build frontend api`,
`sudo docker compose up -d`, dopo due minuti `sudo docker compose ps` (tutti `Up`, api `healthy`) e `ready` = `200`.

**Parte C – nel browser** (Ctrl+F5; come utente con «Usa» su Contratti)

**C.1 Tipi di contratto**
- Contratti → Tipi di contratto: c'è **GS – Global service** con sottovoce «Global». Pulsanti **Nuova voce** ed
  **Elimina**. Prova: Nuova voce `PROVA` / «Prova», poi clic sulla denominazione e cambiala, poi **Elimina** →
  «Valido» spento (chiusa, non cancellata).
- Su AQ, CA, BG o GS: cambiare la sigla o eliminare dà un messaggio («…non si cambia» / «…non si chiude»).
- **Se va male:** mandami il messaggio.

**C.2 Classificazioni, Codici, Tipi di ruolo**
- Le celle si modificano con un clic (Invio salva); **Nuova voce** crea; **Elimina** sul codice D36C (usato dai
  contratti) dà «Codice assegnato a N contratti: non si elimina».
- Tipi di ruolo: una riga «Da importare» non si modifica (messaggio «aggiungila con Nuova voce o Importa»).
- Categorie: lucchetto «Valori fissi del database», nessun pulsante.

**C.3 Fase e classificazione dei contratti**
- Contratti → Diretti: le colonne si chiamano **Fase** e **Classificazione** e si cambiano dal menu; il cambio compare
  nella scheda → Storico.

**C.4 Interventi e ruoli**
- Scheda di un contratto → Interventi: **Nuovo intervento** (titolo, categoria) → la riga compare con «ID Bitrix24»
  vuoto; si modifica con un clic; **Elimina** la toglie dall'elenco.
- Ruoli: **Nuovo ruolo** (ruolo, titolo, collega) → compare; Elimina lo toglie.

**C.5 Global e Gare**
- Contratti → Global: vuota (o con il GS04 se hai fatto B.d) con il testo «Nessun global service con questi filtri…».
- Contratti → Gare: le gare di tipo BG di prima, con il loro codice di prima.

**C.6 Utente con «Mostra»** (facoltativo): tabelle e schede visibili, nessuna modifica (caselle grigie, pulsanti spenti).

| Passo | Cosa mandarmi |
|---|---|
| B.b | l'uscita (trigger e tipi) |
| B.c | le tabelle di controllo |
| B.d | la riga del GS04 (se l'hai fatto) |
| C.1-C.6 | solo ciò che non va come descritto |

## Ordini di lavoro al posto degli interventi – 19/12/2026

### Decisioni dell'utente (19/12/2026)

- «Come negli affidamenti diretti ci sono gli interventi, così nei contratti applicativi ci sono gli OdL (ogni OdL è
  un intervento a sé stante con un suo importo e un suo inizio e fine lavori). [...] Mentre gli interventi generano
  contabilità separate, gli OdL no (SAL e certificati di pagamento seguono il contratto, cioè il contratto applicativo).»
- Contabilità separata = **importi separati, sottocartella per intervento, atti contabili per intervento**.
- Interventi esistenti: la numerazione nuova vale **solo per i nuovi**.
- Il numero del CA si ripete in ogni AQ (ogni AQ ha il suo CA01 con il suo OdL 01): nel nome c'è anche l'AQ.
  Formato: **«AQ03CA04 OdL 02»**; AURA riconosce le varianti con o senza zeri.
- Poi, visto che AURA aveva già due concetti sovrapposti (scheda «Ordini di lavoro», tabella `ordini_lavoro`, e la
  tabella `interventi` arrivata da Bitrix24 con un campo testo «ordine di lavoro»): «facciamo che gli OdL ci sono
  dappertutto. Nei CA non hanno contabilità propria, negli altri casi sì. A questo punto gli interventi sono superati,
  diventano OdL per tutti.» (La prima idea, interventi I01-I99 per affidamento, è superata da questa.)

### Come è fatto

| Cosa | Dove |
|---|---|
| Un solo oggetto, l'**OdL** (`ordini_lavoro`), in tutte le famiglie tranne gli accordi quadro e i servizi professionali (affidamenti, contratti applicativi, gare e global service non di categoria I/E: `MACRO_CON_ORDINI`, `ha_ordini`) | `common/contratti/__init__.py`, `modelli.OrdineLavoro` |
| Nome `<codice del contratto> OdL NN` («AQ03CA04 OdL 02», «26L05 OdL 01»; fino al 18/12 «AQ03CA04-OdL02»); ogni OdL ha importo, inizio (`data_avvio`) e fine lavori (`data_fine`) | `common/contratti/odl.py` (`nome_odl`) |
| Riconoscimento delle varianti: «AQ3CA4 OdL 2» = «AQ03CA04-OdL02» = «AQ03CA04OdL02»; «OdL 4.02», «04.02», «4.2», «CA4 OdL 2» = CA04 OdL 02 dentro l'AQ (o un suo CA) aperto; «OdL 02» da solo = OdL del contratto aperto; nel testo libero serve la parola «OdL»/«ordine di lavoro» (un «4.02» qualunque può essere una data o un importo); **se ambiguo (lo stesso CA in più AQ) non indovina**: restituisce i candidati e il motivo | `odl.py`: `normalizza_codice`, `trova_odl` (testo libero), `interpreta_odl` (riferimento da solo), `risolvi`, `riconosci_odl`, `chiave_odl`, `stesso_odl`; test `common/tests/test_odl.py` |
| Dove AURA lo usa | `GET /contratti/odl/riconosci?q=&contratto_id=` (risolve e trova l'OdL); ricerca dei contratti (`q`: «AQ3CA4», «AQ3CA4 OdL 2» trovano AQ03CA04); cronologia (OdL con il nome nuovo, atti con il loro OdL, file nelle cartelle «OdL NN» con l'OdL davanti); vista degli interventi (nome dell'OdL che li sostituisce) |
| **Contabilità per OdL** (non nei CA): (a) sottocartella `<cartella del contratto>/49_Contab/OdL 02/`; (b) atti contabili collegati all'OdL (`bozze.ordine_id`), con «Numero dello stato di avanzamento» e «Numero del certificato di pagamento» che ripartono da 1 per ogni OdL (gli atti del contratto senza OdL hanno la loro numerazione; nei CA la numerazione è del contratto); segnaposto `odl_nome`, `odl_numero`, `odl_oggetto`, `odl_progetto`, `odl_importo`, `odl_data_avvio`, `odl_data_fine`, `odl_cup`, `odl_capitolo`, `odl_cartella` (si compilano nei modelli che hanno campi con quei nomi; il CUP dell'OdL prevale su quello del contratto); (c) importi separati nella scheda: importo, **contabilizzato** (importo progressivo più alto tra gli atti collegati = ultimo SAL), **liquidato** (somma degli importi pagati), **residuo** | `common/contratti/contabilita_odl.py`; `api/src/routers/atti.py` (`ordine_dell_atto`, `destinazione`, `GET /atti/ordini`); `bozze.py` (`_precompila_odl`); `contratti.py` (`elenco_ordini`) |
| Nei **contratti applicativi** SAL e certificati seguono il CA: l'atto non si collega all'OdL (422), nessuna sottocartella né numerazione per OdL; l'OdL resta un incarico con importo, inizio e fine | idem |
| Interventi: la migrazione **0115** li copia negli OdL; la tabella `interventi` resta **solo in lettura** (non si cancella: commento «SUPERATA»); `GET /contratti/<id>/interventi` resta (con `odl`, il nome dell'OdL che lo sostituisce), POST/PUT/DELETE rispondono **410**; la scheda «Interventi» non c'è più | `contratti.py`, `0115_interventi_in_ordini_lavoro.sql` |
| Un OdL con atti collegati non si elimina (409: si annulla) | `contratti.py` |

### Conversione degli interventi (migrazione 0115)

- Prima la **0114**: colonne nuove di `ordini_lavoro` (`categoria`, `classificazione_id`, `rup_nome`,
  `codice_precedente`, `intervento_id` unico per ente, `bitrix_id`) e `bozze.ordine_id`.
- Per ogni intervento valido con un contratto, non ancora convertito: se il testo «ordine di lavoro» finisce con un
  numero e il contratto ha già quell'OdL (non legato, e nessun altro intervento del contratto indica lo stesso numero),
  **si collega** l'OdL esistente (prende dall'intervento solo i dati che mancano); altrimenti **nuovo OdL** con il
  successivo numero libero del contratto, in ordine di data di inizio (senza data per ultimi) e id. Il codice
  dell'intervento resta in «Già intervento» (`codice_precedente`), fase e testo «ordine di lavoro» di prima nelle note.
  Stato dalla fase: esecuzione → in corso, sospensione → sospeso, collaudo/verifica/consegna/chiusura → concluso,
  revoca → annullato, altre → emesso.
- Non si convertono gli interventi chiusi (`valido_al`) e quelli senza contratto: le righe di controllo li contano,
  come quelli finiti su un accordo quadro (OdL non visibili: da spostare a mano sul CA giusto) o su un contratto che
  non esiste. Rieseguibile: un intervento non si converte due volte.
- Classificazioni: la sigla di una classificazione usata solo da OdL (non da contratti o interventi) oggi si può
  ancora cambiare (`vocabolari.py` conta contratti e interventi): da sistemare se serve.

### Domande aperte

2. Contabilizzato = importo progressivo dell'ultimo SAL collegato (campo `importo_progressivo` dei modelli), liquidato
   = somma di `importo_pagamento`: se in ufficio si ragiona diversamente (es. certificati di pagamento), si cambia
   in `contabilita_odl.importi`.
3. Un intervento convertito senza un OdL corrispondente prende il successivo numero libero, anche se il suo testo
   «ordine di lavoro» indicava un altro numero (es. «AQ03CA04-OdL02» → OdL 01 se il CA non aveva OdL): così ha detto
   «solo i nuovi»; se si preferisce conservare il numero scritto quando è libero, si cambia la 0115.

## Modulo RUP e «Nuovi affidamenti» (20/12/2026)

Il flusso delle proposte del 10-11/12 (ramo `aura/contratti-proposte`, mai installato) è ripreso e rifatto sul modulo
Word dell'ufficio: una sola scheda **Contratti → Nuovi affidamenti** (`frontend/src/lib/ui/contratti/nuovi_affidamenti.dart`)
per il RUP (modulo, più bozze in parallelo, Salva/Invia) e per gli attivatori (titolo con i simili, CPV, CCNL,
presa in carico, crea contratto). Regole in `common/contratti/proposte.py` (nature e campi per natura, sicurezza,
importi calcolati, soglia di 150.000 €, controllo degli importi con il preventivo, titoli simili), API in
`api/src/routers/proposte.py` (`/api/v1/contratti/proposte`: `/api/v1/proposte` è già delle proposte degli atti),
migrazioni 0120-0122, destinatari delle e-mail per tipo in `common/destinatari_email.py` (primo tipo «Attivatori»,
scelti solo fra gli utenti attivi del gruppo Amministrativi: `solo_gruppo`, 20/12/2026).
CPV e CCNL li sceglie solo l'attivatore con le proposte dei pacchetti `common.cpv` e `common.ccnl` (lavori paralleli,
import protetto). Decisioni e domande aperte: note di lavoro dell'agente RUP.

**Rifiniture del 19/12/2026 sera** (decisioni dell'utente):
- categoria **U (utenze) fuori dal modulo** (`CATEGORIE_ESCLUSE`): non si sceglie nei Nuovi affidamenti, «Invia» e
  «Crea contratto» la rifiutano; le utenze esistenti non cambiano (il codice AAU… si scrive a mano da Contratti);
- **DL e CSE con l'autocompletamento** (`GET /api/v1/contratti/proposte/persone?ruolo=dl|cse`): denominazione
  dell'operatore del contratto dell'incarico (`ruoli.contratto_id` → `contratti.operatore_id` → `operatori`) per i
  ruoli il cui `tipo_ruolo` corrisponde a DLL o CSE (nome, sigla e alias dell'elenco di riferimento e della tabella
  `tipi_ruolo`, `common/contratti/tipi_ruolo.chiavi_tipo`); «attivi» = ruolo con stato non di chiusura e data di fine
  non passata, contratto dell'incarico valido e non in chiusura/revoca, categoria I/E o operatore «professionista».
  La casella resta testo libero; CSE facoltativo con avviso, DEC senza autocompletamento;
- **fase iniziale sempre istruttoria**, anche per gli incarichi I/E: `istruttoria` aggiunta a
  `FASI_SERVIZI_PROFESSIONALI` (il commento della colonna in 0029 non è stato toccato);
- **CPV secondari** uno alla volta con lo stesso dialogo, che si riapre sull'albero posizionato sull'ultimo codice
  scelto (principale o secondario); il CPV dal **repository di AURA** (controllo mensile di
  `common/cpv/dati/versione.json`, `CPV_REPOSITORY_URL`), lo SPARQL solo per chi mantiene il repository;
- **CCNL**: per gli incarichi professionali per primo H442 (studi professionali); «Non applicabile» mai proposto
  (solo il pulsante del dialogo); «principale» = firmato da CGIL-CISL-UIL, la firma datoriale non conta.
- **22/12/2026** (richiesta dell'utente dalle prime prove): suggerimenti anche per il DEC e l'operatore, estesi a tutta
  l'anagrafica (supera «DEC senza autocompletamento»); oneri della sicurezza in % (dell'importo ribassabile: in
  aggiunta se esclusi, a scorporo 100/105 se inclusi) o in euro,
  esclusi o inclusi nella base d'asta: `calcola()` dà `base_ribassabile`, che va in `contratti.importo_base`;
  `confronta_importi` a tre esiti (vero, falso, None = non verificabile); allegati apribili nel browser o scaricabili;
- **22/12/2026, seconda richiesta** (supera quanto scritto sopra dove diverso): CUP mai obbligatorio; CPV proposto dal RUP
  (`cpv_rup`, obbligatorio: `cpv` resta la scelta dell'attivatore); oggetto completo dal RUP e compatto dall'attivatore;
  IVA per tutte le nature; oneri e manodopera solo per `NATURE_ONERI` (L, S, F con posa), mai zero; offerta a PU =
  totale offerto con o senza oneri come la base d'asta (`oneri_inclusi`), sempre senza IVA; `importo_preventivo` = importo contrattuale calcolato, non è più un campo del modulo;
  importi compilati dal preventivo solo nei campi vuoti; `data_completamento` = fine delle prestazioni senza opzioni,
  `data_opzione` = durata totale (proroga se le opzioni si attivano tardi);
- **Da verificare in futuro – codice ATECO**: l'all. I.01 art. 2 del d.lgs. 36/2023 chiede di indicare nei bandi
  anche il codice ATECO dell'attività; per ora **non si salva** (AURA conosce le attività ATECO collegate al CCNL
  scelto, `ccnl_ateco`: si potrà proporre accanto al CCNL e salvarlo nel contratto se servirà).
