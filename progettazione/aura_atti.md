# AURA – Atti: fasi, "I miei atti", modelli dell'Ufficio tecnico

Area **atti** del fork AURA (branch `aura/atti`). Stato al 29/11/2026.

## Cosa fa

Voce **Atti** del menu (`AttiPage`, `frontend/src/lib/ui/atti_page.dart`), schede:

| Scheda | Chi | Contenuto |
|---|---|---|
| **I miei atti** (era "Le mie bozze") | redattori | atti dell'utente, filtro per contratto / atti liberi, ricerca, **Nuovo atto** |
| **Fasi** (nuova) | tutti gli utenti della redazione; modifica solo l'amministratore | fasi del contratto 01-99 = sottocartelle della cartella del contratto |
| Libreria normativa, Controllo atti, Modelli e checklist | invariate | |

### Fasi
Tabella `fasi` (migrazione `0060_fasi.sql`): `codice` (00-99), `nome`, `nome_sottocartella`
(es. "23_Aggiudicazione"), `descrizione`, `parole_chiave`, `bitrix_lavori`, `bitrix_servizi` (0108), `ordine`,
`attiva`, `provvisoria`, per ente.
**Dal 18/12/2026 le fasi sono le 52 fasi v06** (`progettazione/fasi/fasi_contratti_v06.xlsx`, elenco
`FASI_V06` in `common/fasi_contratti.py`, migrazione `0108_fasi_v06.sql`; vedi «Fasi v06 – 18/12/2026» in fondo).
Prima (29/11): le 39 fasi v04 (`0063_fasi_v04.sql`: alle 37 della v03 si
aggiungono `10_AccessoAtti` e `46_Subaffidamenti`, D108; `47_Subappalti` ora solo subappalti). Prima: le 37 della v03
(`12_CONTRATTI/regole_cartelle_contratti_v03.md`, D74 e fasi aggiunte il 24/10: 01_Istruttoria,
02_Normative, 03_Invito … 09_Atto, 11_Contratto … 43_Esecuzione, 45_Contab … 95_Collaudo,
97_ConsegnaFinale, 98_Revoca, 99_Archivio), confermate dall'utente: non sono provvisorie.
`0062_fasi_v03.sql` sostituisce l'elenco provvisorio nelle installazioni che l'avevano. Se un ente
non ha fasi, l'API inserisce le fasi v06 al primo uso (le stesse della migrazione: un test
verifica che coincidano). Cartella del contratto: `<AURA_ARCHIVIO_CONTRATTI>/<percorso_cartella
di NocoBase senza "CONTRATTI\">/<NN_Fase>` (progettazione/aura_dati_ente.md). Una fase usata da atti non si
elimina: si disattiva. API: `GET/POST /api/v1/fasi`, `PUT/DELETE /api/v1/fasi/<id>`,
`POST /api/v1/fasi/conferma`.

**Gruppi di primo livello** (dal 30/11/2026; intervalli v06 dal 18/12/2026), per la presentazione e per le
regole di eliminazione (le cartelle restano `<NN_Fase>`): `GRUPPI` in `common/fasi_contratti.py` (= `GRUPPI_FASI` di
`common/atti_aura.py`), uguale a `gruppiFasi` in `frontend/src/lib/ui/atti/gruppi_fasi.dart` (un test Python li
confronta). Coprono 00-99 senza buchi: **00-29 Affidamento** (era «Amministrazione» 00-20), **30-39 Progettazione**,
**40-60 Esecuzione**, 61-90 Altre fasi (vuoto, per fasi nuove), **91-98 Chiusura**, **99 Archivio**. Ogni fase
dell'API ha `gruppo`; `GET /api/v1/fasi/gruppi` dà l'elenco. Pagina Fasi: un riquadro espandibile per gruppo;
"Nuovo atto": menu della fase con le intestazioni dei gruppi.

### Filtro per RUP di "I miei atti" (30/11/2026)
`GET /api/v1/atti/filtro-rup` (deciso dal server, `ambito_atti` in `common/atti_aura.py`) e
`GET /api/v1/bozze?rup=<e-mail>|tutti`:
- **Admin, Amministrativi** (`tutti`): atti di tutti gli utenti dell'ente, filtro modificabile con
  "Tutti" predefinito; aprono e modificano gli atti degli altri, li elimina solo l'Admin.
- **RUP** (`rup`): gruppo RUP e/o e-mail dell'utente nella tabella `rup` di NocoBase (anche username uguale
  all'e-mail o alla parte prima della @, se unica): filtro bloccato su di lui, il parametro `rup` è
  ignorato; vede i propri atti e quelli dei contratti con `contratti.rup_email` = la sua (anche chiusi).
  Gruppo RUP senza corrispondenza: solo i propri atti, con un avviso.
- **Tecnici, Energia, Provveditore, Visitatori** (`propri`): come prima, solo i propri atti; il
  filtro per RUP li restringe soltanto.
Il legame contratto-RUP è `contratti.rup_email` (non c'è `rup_id`). Le verifiche (`routers/verifiche.py`)
restano dell'autore dell'atto.

### Nuovo atto e salvataggio nella cartella
"Nuovo atto" (`ui/bozze/nuovo_atto.dart`) chiede:
- **contratto** oppure **atto libero** (se la tabella `contratti` non esiste ancora, solo libero);
- **fase**; il **modello** è filtrato per fase e tipo di contratto (classificazione del modello,
  con "mostra tutti");
- **codice dei contratti pubblici**: predefinito quello **vigente alla data dell'atto** (o oggi)
  secondo `codici_appalti`; se la tabella manca, elenco standard D.Lgs. 163/2006, 50/2016, 36/2023;
- per l'atto libero (o un contratto senza cartella) la **cartella**: un percorso configurato
  dell'archivio + una sottocartella (proposta: quella della fase).

Il documento si salva con "Scarica → Salva nella cartella" (ODT, DOCX, PDF/A) nell'editor:
- contratto: `<cartella del contratto>/<nome_sottocartella della fase>/`
- libero: `<percorso scelto>/<sottocartella>/`

Nome del file `AAAA-MM-GG <oggetto>.<ext>`; non sovrascrive mai (aggiunge " (2)"); la cartella
si crea se manca; si scrive solo sotto i percorsi dell'archivio (controllo di `..` e
percorsi esterni). Colonne nuove su `bozze` (migrazione `0061`): `contratto_id`, `fase_id`,
`codice_id`, `percorso_salvataggio`, `ultimo_file`. API: `POST /api/v1/bozze` (campi nuovi
`contratto_id`, `fase_id`, `codice_id`, `data_atto`, `cartella{chiave,sottocartella}`),
`GET /api/v1/bozze?contratto_id=<id>|libero`, `PUT /api/v1/bozze/<id>/collocazione`,
`POST /api/v1/bozze/<id>/archivia`, `GET /api/v1/atti/contratti|codici|percorsi|destinazione`.
Alla creazione l'atto riceve il codice nel campo indicato dal modello (`campo_codice`), la data
dell'atto in `data_adozione` e CIG/CUP dal contratto, se il modello ha quei campi.

### Ingresso da Contratti
`frontend/src/lib/ui/navigazione.dart`: `NavigazioneAura.apriCreaAtto(contrattoId, {context})`
apre "Nuovo atto" con il contratto preimpostato e poi l'editor. Versione minima: se l'area
Contratti crea lo stesso file, al merge si tiene la loro e si conserva questo metodo.
Senza `context` usa `NavigazioneAura.chiaveNavigatore`, che il coordinatore deve assegnare a
`navigatorKey` di `MaterialApp` (main.dart). In alternativa `AttiPage(contrattoId: …)` e
`BozzePage(contrattoId: …)` (alias `MieiAttiPage`) preimpostano filtro e nuovo atto.

### Dipendenze dalle altre aree (lette in modo tollerante, `common/atti_aura.py`)
- `contratti` (area Contratti): colonne riconosciute per nome – `id`, `ente_id` (se c'è),
  oggetto (`oggetto|titolo|descrizione…`), numero, `cig`, `cup`, tipo (`tipo_percorso|tipo|
  tipologia|tipo_affidamento…` = chiave del percorso), cartella (`percorso_cartella|percorso|
  cartella…`, assoluta o relativa al percorso del tipo), `codice_id`, data.
- `codici_appalti`: `id`, nome (`ccnn|codice|nome…`), `descrizione`, inizio (`vigente_dal|
  data_inizio…`), fine (`vigente_al|data_fine…`, vuota = in vigore).
- `common/percorsi.py` (area Amministrazione): `percorso(chiave)` (sincrona o asincrona, con o
  senza sessione) ed eventualmente `ETICHETTE`/`CHIAVI`; se manca, `AURA_ARCHIVIO_CONTRATTI` +
  sottocartelle predefinite (Affidamenti diretti, Accordi quadro, Gare, Catasto, Energia).
- Gruppi: `richiede_voce('atti', …)` non ancora usato (TODO in `routers/atti.py`): oggi
  valgono i ruoli di atti-pa (ADMIN per le fasi, REDATTORE per gli atti).

**Deploy**: l'API deve vedere l'archivio montato CONTRATTI in scrittura allo stesso percorso di
`AURA_ARCHIVIO_CONTRATTI` (volume nel compose/Kubernetes: da aggiungere dal coordinatore).

## Modelli

### Classificazione nei modelli
Nuova chiave facoltativa `classificazione` nei YAML dei modelli (`common/modelli.py`):

```yaml
classificazione:
  fasi: ["09"]                    # fasi del contratto in cui si usa (cartelle v03; vuoto = tutte)
  tipi_contratto: [affidamenti_diretti]   # chiavi dei percorsi (vuoto = tutti)
  codici: [D.Lgs. 36/2023]        # codici a cui il testo è conforme
  campo_codice: codice_contratti  # campo che riceve il codice scelto
  campo_fase: fase_contratto      # facoltativo: campo che riceve la fase
```

### Pacchetto AURA di partenza (`pacchetto/aura/`)
Quattro modelli **provvisori** scritti su modelli tipici (non sono i modelli dell'ufficio),
adattati a un'azienda sanitaria: adotta il **Direttore di U.O.** (o dirigente delegato) in forza
delle deliberazioni del Direttore Generale (assetto, incarico, tipologie di atti; art. 3 D.Lgs.
502/1992), contabilità economico-patrimoniale (conto del bilancio economico preventivo o piano
degli investimenti, D.Lgs. 118/2011, Titolo II) invece di capitoli/impegni e visto ex TUEL,
piattaforma SATER/MePA, trasmissione al Collegio Sindacale (art. 18 L.R. E-R 9/2018, come negli
atti pubblicati dall'AUSL della Romagna – da confermare).

| Codice | Atto | Fase | Riferimenti verificati (testo vigente dopo D.Lgs. 209/2024) |
|---|---|---|---|
| `AURA_DD_AFFIDAMENTO_DIRETTO_LAVORI` | determinazione a contrarre e affidamento diretto di lavori | 05, 06 | artt. 17 c.2, 50 c.1 lett. a), 49 c.4 e c.6, 11 c.2, 15, 18, 25, 41 c.14, 53, 94, 114 |
| `AURA_NOMINA_RUP` | nomina del RUP e dei responsabili di fase | 02 | art. 15 cc.1, 2, 4, allegato I.2, art. 16, art. 45 e allegato I.10 |
| `AURA_APPROVAZIONE_PROGETTO` | approvazione PFTE o esecutivo e quadro economico | 04 | artt. 41 (allegato I.7), 42, D.Lgs. 81/2008 art. 91 |
| `AURA_LIQUIDAZIONE_SAL` | liquidazione dello stato di avanzamento lavori | 10 | art. 125 c.5 (certificato del RUP entro 7 giorni), art. 11 c.6 (ritenuta 0,50%), art. 119 c.11, L. 136/2010, art. 17-ter DPR 633/1972, art. 48-bis DPR 602/1973 |

Si crea lo zip con `python deploy/pacchetto.py crea --cartella pacchetto/aura` e si carica da
**Amministrazione → Pacchetti** (anche insieme al pacchetto standard: codici `AURA_*` distinti).

### Come l'utente consegna i suoi modelli
1. Una cartella con i modelli in **.docx o .odt** (i .doc vanno salvati come .docx), uno per tipo
   di atto, con il testo standard dell'ufficio.
2. Nei punti variabili un **segnaposto** in uno di questi stili: `{{importo_lavori}}`,
   `«Importo lavori»` (campi unione di Word) o `[[Importo lavori]]`. Nomi che iniziano con
   `data`, `importo`, oppure `cig`, `cup`, `…piva`, `…codice_fiscale` prendono il tipo giusto;
   `codice_contratti` riceve il codice scelto in Nuovo atto. Lo stesso nome = lo stesso dato.
3. Struttura riconosciuta: paragrafo `Oggetto: …`; riga dell'organo (`IL DIRETTORE`); formula
   (`DETERMINA`, anche `D E T E R M I N A`); chiusura (`Il Direttore…`, `Data`, `Firmato`).
4. Capoversi particolari all'inizio del paragrafo: `[facoltativo] …` (si può togliere),
   `[se nome_domanda] …` (solo se la domanda sì/no ha risposta sì).
5. Facoltativo ma consigliato: `metadati.yaml` nella cartella, per file: `codice`, `titolo`,
   `descrizione`, `provvedimento`, `organo`, `fasi` (codici 01-99 della tabella fasi),
   `tipi_contratto`, `codici` (vedi l'intestazione dello script).
6. Conversione e controllo:
   `python deploy/manutenzione/importa_modelli_aura.py CARTELLA pacchetto/aura [--sovrascrivi]`
   (un YAML per modello in `pacchetto/aura/modelli/`, avvisi e errori per file), poi
   `python deploy/pacchetto.py crea --cartella pacchetto/aura`, aumentando `versione` nel
   manifesto, e caricamento da Amministrazione → Pacchetti.
7. Rifinitura nell'editor dei modelli (Atti → Modelli e checklist): domande e condizioni,
   aiuti dei campi, campi con fonte ente/profilo (delibere, U.O., firmatario), riferimenti
   normativi (`norme`) dei capoversi per la verifica.

## File
- `deploy/k8s/sql/0060_fasi.sql`, `0061_atti_contratto_fase.sql` (+ kustomization, README sql)
- `common/models.py` (Fase, colonne di Bozza), `common/modelli.py` (Classificazione),
  `common/atti_aura.py`
- `api/src/routers/atti.py` (nuovo), `api/src/routers/bozze.py`, `api/src/routers/modelli.py`,
  `api/src/main.py` (registrazione)
- `pacchetto/aura/`, `deploy/pacchetto.py` (`--cartella`),
  `deploy/manutenzione/importa_modelli_aura.py`
- frontend: `ui/atti_page.dart`, `ui/atti/fasi_page.dart`, `ui/bozze/bozze_page.dart`,
  `ui/bozze/nuovo_atto.dart`, `ui/bozze/bozza_editor_page.dart`, `ui/navigazione.dart`
- test: `api/tests/test_atti_aura_api.py`, `common/tests/test_importa_modelli_aura.py`

## Resta da fare
- Elenco reale delle fasi e modelli reali dell'ufficio (vedi `DOMANDE_atti.md`).
- Allineare i nomi delle colonne con l'area Contratti dopo il merge (il lettore è tollerante).
- Permessi per gruppi (`richiede_voce`) quando c'è `api/src/auth/gruppi.py`.
- Volume CONTRATTI in scrittura per l'API; `navigatorKey` in main.dart.
- Checklist di controllo per i modelli AURA (non create).
- Compilazione completa del frontend (`flutter build web`) non eseguita: solo `flutter analyze`.

## Fasi v06 – 18/12/2026

Richiesta dell'utente (11/12 e 18/12): applicare le fasi riviste del gruppo amministrazione, rinominare
«Amministrazione» in «Affidamento», salvare il file Excel in AURA (lo modificheranno anche i RUP); poi (18/12)
«rinumera la progettazione da 30 a 39 e l'esecuzione da 40 in poi» e «prima di PFTE ci vanno DOCFAP e DIP».

**File di lavoro**: `progettazione/fasi/fasi_contratti_v06.xlsx` (fogli «Fasi_v06» e «Corrispondenza»), con
`progettazione/fasi/LEGGIMI.md` (a cosa serve, chi lo modifica, come una modifica arriva in AURA, colonne).

**Elenco**: 52 fasi (`FASI_V06`, `common/fasi_contratti.py`): Affidamento 21 (00_Corrisp … 29_Contratto), Progettazione 7
(31_DOCFAP, 32_DIP, 33_PFTE, 34_Esecutivo, 35_Verifica, 36_Validazione, 37_Pareri), Esecuzione 18 (40_Professionisti …
59_Prove_Verifiche), Chiusura 5 (91, 93, 95, 97, 98), Archivio 1 (99). I codici «(libero)» non sono fasi; `_Lavoro` non è
una fase. Nome in AURA = cartella senza numero con gli spazi («Busta Amm»); cartella = nome esatto del file
(`sottocartella_fase` mette il trattino basso nei nomi composti anche per le fasi nuove dell'amministratore). Il codice
00 ora è ammesso (API, classificazione dei modelli).

**Migrazione `0108_fasi_v06.sql`** (rieseguibile, provata su MySQL 8.0.46 con dati v04, due esecuzioni):
1. colonne nuove di `fasi`: `parole_chiave`, `bitrix_lavori`, `bitrix_servizi` (fasi di Bitrix24 delle colonne F-G,
   mostrate nella pagina Fasi; nessun collegamento automatico con Bitrix24);
2. le 39 fasi v04 diventano le v06 corrispondenti **sulla stessa riga** (stesso id): gli atti (`bozze.fase_id`)
   seguono senza essere toccati; i codici si scambiano (09_Atto → 23, 23_Esecutivo → 34…) passando per un codice
   provvisorio A0-J9; le cinque con lo stesso nome (01, 91, 95, 98, 99) restano dove sono;
3. altre righe su un codice v06 (fasi provvisorie v03 disattivate, fasi aggiunte a mano) → codice K0-T9
   (es. 35 → N5) e **disattivate** (non cancellate); le fasi a mano su codici liberi restano come sono;
4. modelli di atto: `classificazione.fasi` dai codici v04 ai v06 nella definizione e nella riga `fasi: [...]` del
   sorgente YAML (solo forma su una riga);
5. inserite le 13 fasi nuove (00, 03, 05, 06, 09, 10, 12, 13, 16, 17, 21, 31, 32) e aggiornate tutte le 52.
Le fasi v04 senza corrispondente: nessuna (tutte le 39 sono nel foglio «Corrispondenza»). Conteggi attesi per ente:
52 attive (21/7/18/5/1), più le eventuali fasi a mano su codici liberi; disattivate = le eventuali righe spostate al passo 3.
Il pacchetto `pacchetto/aura` passa alla versione 2026.12-1 con le fasi v06 nei modelli (23, 36, 49, 01).

**Permessi** (`puo_eliminare`; dal pomeriggio del 18/12 per fase con la colonna «Gestione», vedi «Gestione delle
fasi e cartelle v06»; quella che segue è la regola per gruppo della mattina): gli Amministrativi eliminano gli atti del gruppo
**Affidamento 00-29** (prima «Amministrazione» 00-20), i RUP quelli dei loro contratti nelle altre fasi. Effetti del
nuovo elenco: le fasi che erano 13-20 v04 (Professionisti, Modifiche, Opzioni, Varianti, Ordini, Fatture) ora sono in
Esecuzione 40-45: **i loro atti li elimina il RUP, non più l'Amministrativo**; 18_Verbali e 25_Deroghe, 26_Accesso_Atti,
29_Contratto restano Affidamento.

**Riconoscimento delle cartelle** (superato nel pomeriggio del 18/12: ora solo nomi v06, vedi «Solo cartelle v06»
più sotto; quella che segue è la versione della mattina) (`riconosci_cartella` / `fase_da_cartella`): nome v06 esatto, poi v05, poi v04
(senza badare alle maiuscole, anche con il prefisso `Z_`), poi parole chiave (colonna H: le corte fino a 4 lettere solo
come parola intera, le altre all'inizio di una parola; vince la più lunga). Il solo numero non basta (09_Atto v04 ≠
09_CIG_CUP v06). Non sono fasi: `_Lavoro`, `_Lavoro2`, `Z_LAVORO`, le cartelle dei contratti applicativi (`AQ03CA08_…`).
Lo usa la **cronologia del contratto** (`common/contratti/cronologia.py`, regole per tipo ora con i codici v06): i
documenti delle cartelle v04 esistenti vengono letti con la fase v06 giusta. AURA crea d'ora in poi solo cartelle v06
(un contratto con atti già salvati in `09_Atto` avrà i nuovi in `23_Aggiudicazione`).

**Test**: `common/tests/test_fasi_contratti.py` (file Excel ↔ `FASI_V06` ↔ migrazione, saltato senza openpyxl;
corrispondenza, gruppi, permessi, riconoscimento; migrazione su MySQL vero se `AURA_TEST_MYSQL` indica il client,
es. `AURA_TEST_MYSQL="mysql -h 127.0.0.1 -uroot -proot"`), `common/tests/test_cronologia.py`,
`api/tests/test_atti_aura_api.py`, `api/tests/test_atti_rup_api.py`, `frontend/src/test/atti_gruppi_rup_test.dart`.

### Domande aperte (fasi v06)
1. **Cartelle doppie**: un contratto con la cartella v04 `09_Atto` riceverà i nuovi atti in `23_Aggiudicazione`.
   Va bene così (le vecchie restano finché non si riordinano a mano) o AURA deve salvare nella cartella v04 esistente
   della stessa fase, se c'è?
2. **Eliminazione degli atti**: Modifiche, Opzioni, Varianti, Ordini e Fatture passano da «Amministrazione» a
   «Esecuzione» (le elimina il RUP, non più l'Amministrativo). Confermare.
3. **Progettazione ed esecuzione** le rivedranno i colleghi RUP: 40_Professionisti (progettista, CSE, DL) va in
   Esecuzione o in Progettazione? Le fasi di Bitrix24 (colonne F-G) sono solo informative: servono collegamenti?
4. Le parole chiave molto generiche (`MAIL`, `RICHIESTA`, `NOTA`, `CERTIFICATO`, `PROGETTO`) possono far riconoscere
   come fase una cartella che non lo è: da restringere?

### Per il CHANGELOG
```
## 18/12/2026 – Atti: fasi dei contratti v06, gruppo «Affidamento»
- Fasi dei contratti v06 (52 fasi) al posto delle v04: Affidamento 00-29 (era «Amministrazione» 00-20), Progettazione 30-39 (con DOCFAP e DIP prima del PFTE), Esecuzione 40-60, Chiusura 91-98, Archivio 99; migrazione 0108 (rieseguibile): le fasi v04 diventano le v06 sulla stessa riga e gli atti le seguono, modelli di atto convertiti.
- Il file di lavoro delle fasi è nel repository: progettazione/fasi/fasi_contratti_v06.xlsx (con LEGGIMI.md); un test verifica che file, codice e migrazione coincidano.
- Le cartelle esistenti non si rinominano (la migrazione delle cartelle la fa l'utente fuori da AURA): AURA crea le cartelle v06 e riconosce solo i nomi v06 esatti (decisione dell'utente del 18/12, 11:26).
- Eliminazione degli atti: gli Amministrativi eliminano quelli del gruppo Affidamento (00-29), i RUP quelli delle altre fasi dei loro contratti.
- Atti → Fasi: fase di Bitrix24 corrispondente; codice 00 ammesso; pacchetto AURA 2026.12-1 con le fasi v06.
```

### Per il file di aggiornamento
Cambiano le immagini di **api** e **frontend**; migrazione **0108**; nessun cambio al file `.env`.

**B.x Applica la migrazione delle fasi** (dopo `git pull`, prima di ricostruire le immagini)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0108_fasi_v06.sql && echo "ok 0108"
```
- **Esito giusto:** una tabella con una riga per ente: `affidamento 21`, `progettazione 7`, `esecuzione 18`, `altre 0`,
  `chiusura 5`, `archivio 1`, `attive 52`, `disattivate 0` (se c'erano fasi aggiunte a mano o provvisorie vecchie
  possono esserci qualche attiva in più o qualche disattivata), poi `ok 0108`.
- **Se va male:** mandami il messaggio. La migrazione si può rieseguire.

**B.y Controllo (solo lettura)**: fasi attive per gruppo e atti per fase
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' <<'SQL'
SELECT CASE WHEN codice BETWEEN '00' AND '29' THEN 'Affidamento' WHEN codice BETWEEN '30' AND '39' THEN 'Progettazione'
            WHEN codice BETWEEN '40' AND '60' THEN 'Esecuzione' WHEN codice BETWEEN '91' AND '98' THEN 'Chiusura'
            WHEN codice = '99' THEN 'Archivio' ELSE 'Altro' END AS gruppo, COUNT(*) AS fasi
  FROM fasi WHERE attiva = 1 GROUP BY gruppo;
SELECT f.nome_sottocartella AS fase, f.attiva, COUNT(b.id) AS atti
  FROM fasi f JOIN bozze b ON b.fase_id = f.id GROUP BY f.id, f.nome_sottocartella, f.attiva ORDER BY f.codice;
SQL
```
- **Esito giusto:** Affidamento 21, Progettazione 7, Esecuzione 18, Chiusura 5, Archivio 1; nel secondo elenco gli atti
  stanno nelle fasi v06 (es. `23_Aggiudicazione`, `49_Contab`), nessuno in nomi v04 come `09_Atto`.

**C.x Fasi nel browser** (Ctrl+F5)
- **Atti → Fasi**: i riquadri sono **Affidamento (00-29)**, **Progettazione (30-39)**, **Esecuzione (40-60)**, **Chiusura**,
  **Archivio**; non c'è più «Amministrazione». In Progettazione: 31 DOCFAP, 32 DIP, 33 PFTE … 37 Pareri; sotto 47 Consegna si
  legge «Bitrix24: Lavori «Consegna lavori»».
- **Atti → I miei atti**: un atto che prima era nella fase «09 Atto» ora mostra «23 Aggiudicazione».
- **Nuovo atto** con un contratto: il menu «Fase» ha le intestazioni dei gruppi; scegliendo «23 Aggiudicazione» la
  destinazione finisce con `…\23_Aggiudicazione`.
- **Contratti → scheda di un contratto → Cronologia** (uno con cartelle v04 come `45_Contab`): i documenti compaiono
  come prima (es. SAL dalla contabilità).
- (con un utente Amministrativo) un atto in fase 23 ha il cestino; uno in fase 48 no.


## Gestione delle fasi e cartelle v06 – 18/12/2026

Risposte dell'utente (18/12, 11:09, 11:17 e 11:26) alle domande aperte delle fasi v06:
1. cartelle doppie: «la migrazione la faccio fuori da aura» e poi «aura riconosce solo la versione attuale delle
   cartelle delle fasi, siamo in fase di sviluppo, le vecchie versioni vanno abbandonate finchè non stabilizziamo» →
   AURA non copia né sposta cartelle e riconosce **solo i nomi v06** (sotto);
2. eliminazione: Modifiche/Opzioni/Varianti a gestione mista, Ordini e Fatture agli Amministrativi (sotto);
3. 40_Professionisti resta in Esecuzione;
4. parole chiave: superate dal punto 1; tolte le funzioni da AURA, la colonna resta nel file («per il momento lasciale
   nel file excel, togli solo le funzioni da aura»). Alla domanda «aura gestisce cartelle non inserite
   nel suo elenco delle fasi?» la risposta ora è **no** (sotto).

### Solo cartelle v06
- `common/fasi_contratti.fase_da_cartella(nome)`: codice della fase solo se il nome è **esattamente** quello di una fase
  v06 (maiuscole/minuscole e spazi ai lati indifferenti). Niente nomi v04/v05, niente prefisso `Z_`, niente parole
  chiave: `09_Atto`, `39_PFTE`, `Contabilità`, `Z_23_Aggiudicazione` non sono fasi. Tolti `riconosci_cartella`,
  `Riconoscimento`, le tabelle dei nomi v04/v05 e le funzioni delle parole chiave.
- **Cartelle con altri nomi** (scelta più sobria): non si leggono e non si spostano; la **cronologia del contratto**
  (`common/contratti/cronologia.documenti_cartella`) le elenca in un avviso «Cartelle non nell'elenco delle fasi, non
  lette: 09_Atto, Contabilità…», così l'utente sa che esistono senza che AURA ne inventi la fase. Senza avviso restano
  ignorate, come prima, le cartelle nascoste, `_Lavoro`/`_LavoroN`/`Z_LAVORO` e i contratti applicativi dentro l'accordo
  quadro (`fasi_contratti.cartella_fuori_elenco`). I file sciolti nella cartella del contratto si leggono come prima
  (senza fase). I tipi di documento della cronologia usano solo le fasi v06 (`REGOLE_FASI`, già per codice v06).
- Nuovi atti: come prima, solo nella cartella v06 della fase scelta (`<cartella del contratto>/<NN_Fase>`).
- **Parole chiave**: per decisione dell'utente (11:30) la colonna H «Parole chiave riconosciute nei nomi attuali»
  **resta nel file** come promemoria (stesso contenuto e posizione; nota in fondo al foglio: AURA per ora non le usa).
  In AURA sono tolte le funzioni: il campo `parole` non c'è più in `FaseV06` (soluzione più semplice: un dato non
  usato non si tiene nel codice), il test di coerenza file ↔ codice salta la colonna H, la creazione delle fasi al
  primo uso non la scrive e `/api/v1/fasi` non la restituisce più. La migrazione **0108 non è cambiata**: aggiunge
  ancora la colonna `fasi.parole_chiave` e la riempie, ma il codice non la legge (resta nel database, innocua; il test
  di 0108 salta quel valore).
- Il foglio **«Corrispondenza»** resta come documentazione per la migrazione delle cartelle che l'utente fa fuori da
  AURA; `CORRISPONDENZA` nel codice serve solo alla migrazione 0108 degli atti già classificati e ai test.

### Gestione per fase (colonna «Gestione»)
Chi gestisce, e quindi elimina, gli atti di una fase non dipende più dal gruppo ma dalla nuova colonna J
**«Gestione»** del foglio «Fasi_v06» (`progettazione/fasi/fasi_contratti_v06.xlsx`, convalida a elenco
`Amministrativi` / `RUP` / `Mista`, vuota per i codici liberi e `_Lavoro`, nota in fondo al foglio) e dal campo
`gestione` di `FASI_V06` (`common/fasi_contratti.py`, costanti `AMM`, `RUP`, `MISTA`):

| Gestione | Fasi | Chi elimina |
|---|---|---|
| Amministrativi | Affidamento 00-29 (21 fasi), 44 Ordini, 45 Fatture | gli Amministrativi, di qualunque contratto |
| Mista | 41 Modifiche, 42 Opzioni, 43 Varianti | gli Amministrativi e il RUP del contratto |
| RUP | Progettazione 31-37, 40 Professionisti, 47-59, Chiusura 91-98, Archivio 99 (26 fasi) | il RUP del contratto |

L'amministratore elimina tutto; gli altri gruppi i propri atti (come prima). Chiusura e Archivio restano al RUP come
nella regola precedente. Fasi non v06: un codice libero aggiunto dall'amministratore prende la gestione del suo
gruppo (Affidamento → Amministrativi, altrimenti RUP); gli atti senza fase o in una fase spostata dalla 0108 su un
codice provvisorio (es. `N5`) restano al RUP del contratto / all'autore, come prima.

**Dove**: `common/fasi_contratti.gestione(codice)`, `common/atti_aura.gestione_fase` e `puo_eliminare(…, gestione=…)`
(prima `gruppo=`), `api/src/ambito_bozze.py` (eliminazione) e `api/src/routers/bozze.py` (campo `eliminabile`
dell'elenco, quindi il cestino di «I miei atti»); `/api/v1/fasi` restituisce anche `gestione`. Frontend: riga
«Gestione: …» sotto ogni fase in **Atti → Fasi** e frase nell'introduzione (`testoGestione` in `gruppi_fasi.dart`),
guida di «I miei atti».

**Nessuna migrazione (0110 non usata)**: la regola sta solo nel codice, come i gruppi. Motivi: dipende dal codice
della fase, che è già nel database; la fonte resta una sola (file Excel → `FASI_V06`, confrontati dal test); una
colonna nel database andrebbe tenuta allineata con un'altra migrazione a ogni modifica e mostrata/modificata nella
pagina Fasi senza che l'utente l'abbia chiesto. Conseguenza (scritta nel LEGGIMI): se i colleghi cambiano la colonna
«Gestione», la modifica vale con una **nuova versione del codice** (immagine api), senza migrazione.

### Test
- `python -m unittest common.tests.test_fasi_contratti`: colonna Gestione nel file (intestazione, valori ammessi, vuota
  per liberi e `_Lavoro`, convalida a elenco) e in `FASI_V06`; conteggi 23 Amministrativi / 26 RUP / 3 Mista; codici
  senza fase; regole di eliminazione per Admin, Amministrativi, RUP del contratto, RUP di altri contratti, altri gruppi.
- `api/tests`: `python -m unittest test_atti_rup_api test_atti_aura_api` (eliminazione 41-45 da RUP e Amministrativo,
  campo `gestione` di `/api/v1/fasi`).
- `python -m unittest common.tests.test_fasi_contratti common.tests.test_cronologia`: solo nomi v06 (anche in
  maiuscolo), nomi v04/v05/liberi non riconosciuti e segnalati, `_Lavoro` e applicativi ignorati senza avviso; file
  Excel con le 10 colonne (H, parole chiave, non confrontata), Gestione in J con la convalida; cronologia con l'avviso
  delle cartelle fuori elenco.
- Flutter: `atti_gruppi_rup_test.dart` (testoGestione), tutta la suite e `flutter analyze` senza errori né avvisi nuovi.

### Per il CHANGELOG
```
## 18/12/2026 – Atti: gestione delle fasi (chi elimina gli atti)
- Fasi v06: nuova colonna «Gestione» nel file delle fasi (Amministrativi, RUP, Mista). Gli Amministrativi eliminano gli atti dell'Affidamento (00-29), di 44 Ordini e 45 Fatture; il RUP del contratto quelli di Progettazione, Esecuzione, Chiusura e Archivio; 41 Modifiche, 42 Opzioni e 43 Varianti li eliminano entrambi. L'amministratore tutto.
- Atti → Fasi: sotto ogni fase si legge la sua gestione.
- Cartelle delle fasi: AURA riconosce solo i nomi v06 esatti (niente più nomi v04/v05 né parole chiave; queste restano nel file delle fasi come promemoria); la cronologia del contratto elenca in un avviso le cartelle con altri nomi, che non legge. La migrazione delle cartelle vecchie la fa l'ufficio fuori da AURA.
```

### Per il file di aggiornamento
Cambiano le immagini di **api** e **frontend**; **nessuna migrazione** (0110 non usata); nessun cambio al file `.env`.

**B.x** Nessun passo in più: dopo `git pull`, ricostruisci e riavvia **api** e **frontend** come al solito.

**C.x Atti → Fasi** (Ctrl+F5)
- **Esito giusto:** sotto 23 Aggiudicazione si legge «Gestione: Amministrativi (eliminano gli atti)»; sotto 41 Modifiche,
  42 Opzioni, 43 Varianti «Gestione: mista (…)»; sotto 44 Ordini e 45 Fatture «Gestione: Amministrativi…»; sotto 48
  Esecuzione «Gestione: RUP del contratto…».

**C.y Cestino da Amministrativo** (con un utente del gruppo Amministrativi, **Atti → I miei atti**)
- **Esito giusto:** hanno il cestino gli atti nelle fasi 00-29 e 41, 42, 43, 44, 45; **non** ce l'hanno quelli in 33, 48, 49, 95.

**C.z Cestino da RUP** (con un RUP, su un suo contratto)
- **Esito giusto:** hanno il cestino gli atti nelle fasi 41, 42, 43 e 48; **non** ce l'hanno quelli in 23, 44, 45.
- **Se va male:** mandami fase e utente.

**C.w Cronologia di un contratto con cartelle vecchie** (es. con `45_Contab` o `09_Atto`)
- **Esito giusto:** in alto l'avviso «Cartelle non nell'elenco delle fasi, non lette: …» con i nomi delle cartelle
  vecchie; i documenti delle cartelle v06 (es. `49_Contab`) compaiono come prima, quelli delle cartelle vecchie no.
