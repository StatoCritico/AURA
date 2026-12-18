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
- **Contratti**, con le sottovoci (dal 18/12/2026, richiesta dell'utente; vedi «Famiglie e sottovoci» sotto):
  - *Diretti* (fino al 17/12 «Contratti», pagina unica per imprese e professionisti dell'8/12): affidamenti diretti,
    servizi professionali e contratti senza tipo (`macro=diretto`) – le schede annidate restano quelle della
    famiglia del contratto (Ordini di lavoro e Ruoli per gli affidamenti; Ruoli coperti per i servizi
    professionali, ex Incarichi, D87);
  - *Accordi quadro* – schede annidate Contratti applicativi, Ruoli;
  - *Contratti applicativi* – Ordini di lavoro, Ruoli;
  - *Gare* (tipo BG) – Ordini di lavoro, Interventi, Ruoli (Ruoli coperti se di categoria I o E);
  - *Global* (global service, tipo GS o GL) – come le gare; **vuota** finché il tipo non c'è in archivio.
  **Filtro rapido per categoria** in tutte: tutte le lettere insieme (F, L, S, U, P, O, R, A, I, E), il nome
  al passaggio del mouse. Ogni lettera è un **interruttore** (un clic accende il filtro, un secondo clic lo spegne);
  le lettere accese valgono **in OR** (`categoria=F|S`: forniture e servizi); «Tutte» le spegne. L'API accetta
  anche più famiglie in OR (`macro=a|b`).
  Famiglie: AQ → Accordi quadro, CA (o con `padre_id`) → Contratti applicativi, BG → Gare, GS/GL → Global,
  I/E → Servizi professionali, il resto → Affidamenti. Schede annidate: Ordini di lavoro (AURA),
  Interventi e Ruoli (Bitrix24, sola lettura), **Cronologia** (eventi con fonte obbligatoria, conflitti, lacune,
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
| `global` | tipo con sigla **GS o GL** (maiuscole o minuscole, spazi ignorati) | Global |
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
  per BG e GS/GL; nella tabella Tipi di contratto la colonna «Sottovoce di Contratti» mostra Diretti, Gare, Global.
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
