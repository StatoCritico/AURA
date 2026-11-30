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
Tabella `fasi` (migrazione `0060_fasi.sql`): `codice` (01-99), `nome`, `nome_sottocartella`
(es. "09_Atto"), `descrizione`, `ordine`, `attiva`, `provvisoria`, per ente.
**Dal 29/11/2026 le fasi sono le 39 cartelle di fase delle regole v04** (`0063_fasi_v04.sql`: alle 37 della v03 si
aggiungono `10_AccessoAtti` e `46_Subaffidamenti`, D108; `47_Subappalti` ora solo subappalti). Prima: le 37 della v03
(`12_CONTRATTI/regole_cartelle_contratti_v03.md`, D74 e fasi aggiunte il 24/10: 01_Istruttoria,
02_Normative, 03_Invito … 09_Atto, 11_Contratto … 43_Esecuzione, 45_Contab … 95_Collaudo,
97_ConsegnaFinale, 98_Revoca, 99_Archivio), confermate dall'utente: non sono provvisorie.
`0062_fasi_v03.sql` sostituisce l'elenco provvisorio nelle installazioni che l'avevano. Se un ente
non ha fasi, l'API inserisce le fasi v03 al primo uso (le stesse della migrazione: un test
verifica che coincidano). Cartella del contratto: `<AURA_ARCHIVIO_CONTRATTI>/<percorso_cartella
di NocoBase senza "CONTRATTI\">/<NN_Fase>` (progettazione/aura_nocobase.md). Una fase usata da atti non si
elimina: si disattiva. API: `GET/POST /api/v1/fasi`, `PUT/DELETE /api/v1/fasi/<id>`,
`POST /api/v1/fasi/conferma`.

**Gruppi di primo livello (30/11/2026)**, solo per la presentazione (le cartelle restano `<NN_Fase>`):
`GRUPPI_FASI` in `common/atti_aura.py` (intervallo di codici, chiave, nome, contenuto), uguale a
`gruppiFasi` in `frontend/src/lib/ui/atti/gruppi_fasi.dart` (un test Python li confronta). Coprono 00-99
senza buchi: 00-20 Amministrazione (01-20), 21-40 Progettazione (21-29), 41-60 Esecuzione (41-59),
61-90 Altre fasi (vuoto, per fasi nuove), 91-97 Chiusura e collaudo (91, 93, 95, 97), 98-99 Revoca e
archivio. Ogni fase dell'API ha `gruppo`; `GET /api/v1/fasi/gruppi` dà l'elenco. Pagina Fasi: un
riquadro espandibile per gruppo; "Nuovo atto": menu della fase con le intestazioni dei gruppi.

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
