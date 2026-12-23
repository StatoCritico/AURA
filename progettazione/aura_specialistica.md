# AURA – Assistente specialistico per argomenti (backend)

Stato al 11/12/2026, ramo `spec/backend`. Contratto comune: `SPEC_specialistica.md` del coordinatore.
L'interfaccia (Atti → Assistente, Archivi → Argomenti, Archivi → Ricerca web) è del frontend.

## Che cosa fa

L'Assistente può rispondere da **esperto di un argomento** (ambiente, edilizia, lavori pubblici,
antincendio, energia, sicurezza, impianti). Con un argomento:

1. cerca nell'**indice locale delle fonti ufficiali vigenti** dell'argomento (norme per articolo e comma,
   sentenze, pareri, regole tecniche) i passaggi pertinenti alla domanda; le norme abrogate e le novità
   notturne non confermate restano fuori;
2. se richiesto, aggiunge i passaggi del **RAG** (i documenti selezionati nella sessione) e i risultati di
   una **ricerca web** (motore configurabile, domanda pseudonimizzata e registrata);
3. scrive la risposta con il prompt dell'esperto (`common/prompt/specialistica_sistema.md`), che obbliga a
   citare gli estremi (atto, articolo, comma / estremi della sentenza o del parere) con l'etichetta del
   passaggio, e restituisce `fonti_usate`.

Senza argomento il comportamento è identico a prima (stessa risposta `{"testo"}` o `{"testo", "fonti"}`).

## Moduli

| File | Contenuto |
|---|---|
| `common/specialistica/modelli.py` | tabelle `spec_*` (ORM) |
| `common/specialistica/formato.py` | lettura e controllo di `pacchetto/specialistica/*.yaml` (errori e avvisi) |
| `common/specialistica/importa.py` | analisi per argomento e importazione (con `common/pacchetti.py`) |
| `common/specialistica/testo.py` | passaggi per articolo e comma o per paragrafo; HTML e PDF in testo |
| `common/specialistica/indicizza.py` | testo vigente (Normattiva con la libreria normativa, EUR-Lex, indirizzi) e indice |
| `common/specialistica/recupero.py` | BM25 sulle radici + semantica (embedding), filtri |
| `common/specialistica/ricerca_web.py` | Brave, Tavily, web_search di Anthropic, SearXNG (sul server dell'ente), nessuno |
| `common/specialistica/server.py` | server di distribuzione degli elenchi |
| `common/specialistica/raccoglitori/` | novità notturne best effort (4 siti nazionali, 4 dell'Emilia-Romagna) |
| `common/specialistica/regioni.py` | regioni dell'ente, regione dell'ente, domini dei siti regionali |
| `common/specialistica/giro.py` | giro notturno e «Aggiorna ora» |
| `common/specialistica/contesto.py` | contesto dell'assistente con il budget ripartito |
| `common/specialistica/strumenti.py` | strumenti MCP (anche recupero interno di ripiego) |
| `common/specialistica/sorgente.py` | fonti dal server MCP o, se non risponde, dal recupero interno |
| `mcp-specialistica/src/servizio.py` | server MCP dell'assistente specialistico (servizio Docker) |
| `api/src/routers/specialistica.py` | API `/api/v1/specialistica` |
| `api/src/routers/assistente.py` | `argomento` e `fonti` nei messaggi e nelle azioni |
| `worker/src/specialistica.py`, `worker/src/assistente.py` | giro nel worker; azioni con argomento |
| `common/prompt/specialistica_*.md` | prompt dell'esperto, della domanda e delle azioni |

## Tabelle (migrazione `deploy/k8s/sql/0096_specialistica.sql`)

- `spec_argomenti` (per ente): codice, nome, descrizione, ordine, attivo, versione e pacchetto dell'elenco,
  `impronta` dell'elenco importato, `sorveglianza` (le `fonti_aggiornamento` dell'elenco), aggiornato_il.
- `spec_fonti`: categoria `norma`/`documento`, chiave (unica nell'argomento), tipo, estremi, titolo, breve,
  urn, celex, url, fonte, data, stato (`vigente|abrogato|da_verificare`), sostituito_da, etichette,
  tecnodb, **origine** `pacchetto|manuale|notturno`, `confermata`, raccoglitore, `urn_atto` (collegamento
  a `norme_atti` senza chiave esterna), `impronta_pacchetto`, `impronta_testo`, testo_aggiornato_il,
  ultimo_controllo, errore, dettagli (articoli indicizzati, stato su Normattiva/EUR-Lex), **`valido_al`**
  (cancellazione logica: nessuna fonte si cancella).
- `spec_passaggi`: fonte, argomento, ordine, riferimento («art. 3, comma 1», «paragrafo 2», «scheda»),
  testo, `termini` (radici per BM25), impronta, vettore facoltativo (float32 normalizzato) e modello.
- `spec_aggiornamenti`: giri (origine notturno/manuale, stato `IN_CODA|IN_CORSO|COMPLETATO|ERRORE`, inizio,
  fine, esito `OK|PARZIALE|ERRORE`, dettagli per argomento, raccoglitore, server, errori).
- `spec_impostazioni` (per ente): server di distribuzione (url, ultimo controllo, versione disponibile,
  zip, sha256, note, errore, versione installata), ricerca web (provider, **chiave cifrata** con
  CHIAVE_CIFRATURA, domini preferiti, risultati massimi), stato dei raccoglitori.
- Permessi: righe `archivi.argomenti` e `archivi.ricerca_web` in `gruppo_voci` (Admin «Usa», gli altri
  «Inattivo»; INSERT IGNORE). Le voci sono in `VOCI_MENU` (`common/gruppi.py`) e in `voci_menu.dart`.

Una tabella di impostazioni propria (e non `server_mcp`) perché gli elenchi e la ricerca web sono per
ente, mentre i server MCP sono dell'installazione; la chiave si tratta come quelle dei server MCP
(cifrata, mai restituita, `chiave: ""` la toglie, chiave assente la lascia).

## Elenchi e pacchetti

Formato dei file: quello del contratto (`specialistica/argomenti.yaml` e `specialistica/<codice>.yaml`).
In questo ramo `pacchetto/specialistica/argomenti.yaml` è la copia di quello del coordinatore; gli elenchi
veri li scrivono gli agenti «elenchi».

- Il **pacchetto standard** (`pacchetto/`) contiene anche `specialistica/`; un pacchetto con
  `tipo: specialistica` nel manifesto contiene **solo** `specialistica/*.yaml` (server di distribuzione).
  `python deploy/pacchetto.py crea --specialistica` crea quello zip; `prova` e `crea` mostrano conteggi e
  avvisi degli elenchi.
- L'**analisi** di Amministrazione/Archivi → Pacchetti ha una voce `argomento:<codice>` per argomento:
  NUOVO, AGGIORNABILE (con fonti nuove, modificate, tolte, invariate, aggiunte a mano), INVARIATO, RIMOSSO;
  azioni applica/mantieni (disattiva per i rimossi).
- **Regole**: solo le fonti con origine `pacchetto` seguono il pacchetto; le **manuali non si toccano
  mai** (se il pacchetto usa la stessa chiave la voce si salta con un avviso); le notturne con la stessa
  chiave diventano del pacchetto; le fonti tolte dal pacchetto ricevono `valido_al` (e tornano valide se
  ricompaiono); se cambiano URN, CELEX o indirizzo l'indice della fonte si toglie e si rifà al giro.
- Modificare dall'API il contenuto di una fonte del pacchetto la rende `manuale` (la scelta
  dell'amministratore prevale sui pacchetti successivi).
- Versione installata: quella del manifesto per i pacchetti `tipo: specialistica`, di `argomenti.yaml`
  dentro il pacchetto standard.

## Indicizzazione

- **Norme con URN (Normattiva)**: le API danno un articolo alla volta. Alla prima indicizzazione, e poi ogni
  30 giorni (articoli inseriti), si scorrono gli articoli 1, 2, 3… con i -bis…-decies, fino a 4 mancanti di
  fila (al massimo `SPECIALISTICA_MAX_ARTICOLI`). Ogni articolo va nella **libreria normativa**
  (`norme_atti`, `norme_articoli_versioni`, `common/libreria.py`): da lì lo tiene aggiornato ogni notte
  **normattiva-sync** e le notti successive il giro lo rilegge senza chiamare Normattiva. Un passaggio per
  comma (i commi lunghi si dividono). Se nessun articolo è vigente oggi la norma passa ad `abrogato`.
- **Norme UE (CELEX)**: in vigore o no dai metadati di CELLAR (`common/fonti_esterne/eurlex.py`); testo
  dalla pagina HTML di EUR-Lex, a paragrafi/articoli.
- **Altre fonti con indirizzo** (BURERT, VVF, MASE, GSE, sentenze, pareri): scaricamento con la protezione
  SSRF di `common/rete.py`, HTML o PDF (pypdf) in testo. Le scansioni non si leggono (errore registrato).
- Ogni fonte ha il passaggio **«scheda»** (estremi, titolo, breve, etichette): anche le norme tecniche
  UNI/CEI (solo riferimento) si trovano e si citano.
- Vettori: se `EMBEDDING_BASE_URL` è configurato si calcolano con i passaggi (worker).

### Decreti ministeriali e URN senza numero (11/12/2026)

`common/normattiva/urn.py` legge anche la forma NIR dei decreti ministeriali e interministeriali, con
l'autorità del ministero (`urn:nir:ministero.<nome>:decreto:<data>[;<numero>]`, anche più ministeri
uniti da `+`, e `presidenza.consiglio.ministri.dipartimento.*`, `agenzia.*`, `commissario.*`) e le forme
`urn:nir:stato:decreto.ministeriale|decreto.interministeriale:...`: tutte diventano
`urn:nir:stato:decreto:<data>;<numero>`, **l'unica che le API di Normattiva accettano** (prove dell'11/12:
la forma ministeriale risponde HTTP 400 «urn assente o non valido», `decreto.ministeriale` 404). L'autorità
originale resta in `Urn.emettitore` (`Urn.nir` riscrive la URN com'era); negli elenchi la URN si conserva
com'è scritta. Citazione: «D.M. 22 gennaio 2008, n. 37». `Urn.da_metadati` riconosce ora «DECRETO», quindi
normattiva-sync segue anche i DM in libreria.

Il numero è facoltativo (`...:decreto:2015-08-03`): il client cerca allora per data un solo atto dello
stesso tipo senza numero e lo legge con `dettaglio-atto`. Normattiva OpenData però **pubblica solo gli atti
numerati** (la ricerca avanzata per data non trova le NTC 2018 né il D.M. 3 agosto 2015): questi atti
risultano «non presenti» e, se la fonte ha un `url`, l'indicizzazione usa l'indirizzo. Il formato avvisa
delle URN senza numero.

## Recupero

BM25 sulle radici italiane di `common/ricerca.py` (stessi sinonimi) con le radici di estremi, titolo e
breve della fonte; semantica con il coseno se ci sono i vettori; fusione per rango. Filtri: argomento, fonti
valide e confermate, «solo vigenti» (esclude le abrogate), etichette; al più 3 passaggi per fonte. Indice
lessicale in memoria finché l'argomento non cambia.

## Contesto e budget

Budget = `ASSISTENTE_CARATTERI_PASSAGGI`. Solo fonti ufficiali: tutto a loro. Con RAG o web:
`SPECIALISTICA_QUOTA_UFFICIALI` (0,6) alle ufficiali, il resto a RAG e web (metà ciascuno se ci sono
entrambi); la quota non usata passa alle ufficiali. Etichette: [N] norme, [D] documenti, [R] RAG, [W] web.
Il RAG sono i documenti selezionati nella sessione (anche senza il flag) e, con il flag, gli archivi permanenti
dell'ente dai server MCP del RAG (codice `rag` o `rag-…` in Archivi → Server MCP; `contesto.passaggi_rag_topic`,
19/12/2026): vedi `progettazione/aura_rag_mcp.md`.

## Ricerca web

Provider `brave` (Brave Search API), `tavily`, `anthropic` (strumento `web_search_20250305` della Messages
API, solo con `LLM_PROVIDER=anthropic`; chiave propria o `LLM_API_KEY`/`ANTHROPIC_API_KEY`), `nessuno`.
La domanda (al più 400 caratteri) passa da `common/riservatezza.pseudonimizza` e poi da `consenti_uscita`
(registro delle uscite, contesto «assistente specialistico» o «prova della ricerca web»); se il controllo
non la lascia uscire la ricerca non si fa e la risposta lo dice (`avvisi`). Domini preferiti in cima ai
risultati (Tavily: prima solo lì, poi ovunque; Anthropic: indicati nel testo, non vincolanti).
Risultati `{titolo, url, estratto}`; `POST /ricerca-web/prova` risponde `{risultati, domanda_inviata}`.

**SearXNG** (20/12/2026, provider `searxng`, migrazione 0119): metamotore libero (AGPL-3.0) nel contenitore
`searxng` (profilo `ricerca`, `deploy/searxng/settings.yml`, chiave `SEARXNG_SECRET`), gratuito e senza chiave
di un servizio esterno. `GET <indirizzo>/search?q=…&format=json&language=it&safesearch=0&categories=general`,
risultati da `results[]`; domini preferiti come Tavily (prima `site:dominio OR …`, poi ovunque). L'indirizzo
(`spec_impostazioni.ricerca_indirizzo`, es. `http://searxng:8080`) può essere della rete interna di Docker:
lo imposta solo l'amministratore dell'ente (Ruolo ADMIN, non basta «Usa» sulla scheda) e se ne controlla solo
la forma (`common/rete.py: motivo_rifiuto_servizio`); nessun reindirizzamento seguito. Chiave facoltativa
(`ricerca_searxng_chiave_cifrata`, intestazione `Authorization`, «Bearer» aggiunto se manca) per un server
protetto. Per il controllo delle uscite la destinazione resta **esterna**: SearXNG gira la domanda (già
pseudonimizzata) ai motori pubblici. La scheda Archivi → Ricerca web è «non configurata» finché nessun motore è
disponibile (`common/configurazione_voci.py`).

## Giro notturno (worker)

Scelta: **worker**, non normattiva-sync. Serve la coda per «Aggiorna ora», il giro è lungo e usa anche
servizi diversi da Normattiva (siti ufficiali, server di distribuzione, embedding); normattiva-sync resta il
CronJob della libreria e tiene aggiornati anche gli articoli messi in libreria dal giro.

- Ogni minuto la manutenzione del worker chiude i giri interrotti (oltre 8 ore), accoda un giro notturno per
  ogni ente con argomenti attivi passata `SPECIALISTICA_ORA_NOTTURNA` (uno al giorno) e ne avvia uno alla
  volta in un task. `POST /aggiorna` accoda un giro manuale (uno solo in coda o in corso per ente) e manda
  `{"giro_specialistica_id"}` sulla coda «archivi».
- Fasi: (a) testi e vigenza di tutte le fonti valide; (b) raccoglitori indicati negli elenchi
  (`fonti_aggiornamento`), una volta per raccoglitore con le parole chiave di tutti gli argomenti; ogni
  novità va negli argomenti di cui contiene le parole come documento `notturno`, `da_verificare`,
  `confermata = false` (indicizzato, per poterlo valutare); (c) server di distribuzione.
- Ogni errore si registra nei dettagli e il giro prosegue: esito OK / PARZIALE / ERRORE.

## Raccoglitori (best effort)

| Nome | Cosa legge | Limiti noti (prove del 10/12/2026 dal container) |
|---|---|---|
| `mit_pareri` | pareri del Servizio supporto giuridico MIT: `https://www.serviziocontrattipubblici.com/Supportogiuridico/Home/QuestionDetail/<n>`, numeri successivi all'ultimo visto (o al più alto negli elenchi, o `SPECIALISTICA_MIT_PARERE_INIZIALE`), fino a 3 mancanti di fila | senza un parere di partenza il raccoglitore è «saltato»; il certificato TLS del sito risultava scaduto |
| `corte_conti` | sentenze dalla ricerca dei Documenti di corteconti.it (`POST /DesktopModules/CdcWebApi/API/document/Search`, con i campi nascosti della pagina e il filtro «Sentenze»), per parola chiave dalla data dell'ultimo giro | ricerca dietro protezione anti-automazione (403 a curl); AURA si presenta col proprio User-Agent e non aggira la protezione; formato della risposta non documentato (lettura tollerante) |
| `gse_regole_tecniche` | collegamenti a documenti (`/documenti_site/...`, PDF) nelle pagine dei servizi del GSE (conto termico, CER, certificati bianchi, ritiro dedicato; `SPECIALISTICA_GSE_PAGINE`); la prima lettura fa da riferimento | il sito rifiuta spesso le richieste automatiche (403); pagine predefinite da verificare |
| `cassazione_ambiente` | sentenze penali della Terza sezione su SentenzeWeb (indice Solr di italgiure), dall'ultima data di deposito vista | indirizzo e campi dell'indice ricavati dall'applicazione, non documentati; sito non raggiungibile dal container: **da provare su datitec** |
| `vvf_prevenzione` (18/12/2026) | pagine della prevenzione incendi di vigilfuoco.it indicate in `fonti_aggiornamento[].pagine` dell'elenco `antincendio` (norme di prevenzione incendi, Codice, testi coordinati per attività, disposizioni generali, procedure, elenco degli atti amministrativi generali): collegamenti nuovi a file (`/sites/default/files/...`) e a pagine di dettaglio della sezione; la prima lettura fa da riferimento; decreti → norme `dm`/`dpr`/`di` con gli estremi dal titolo, circolari/note/chiarimenti → `circolare_vvf`, testi coordinati e guide → `prassi` | il sito rifiuta le connessioni dal container (reset TLS) e dal recupero web: struttura delle pagine ricavata dall'indice dei motori di ricerca; **da provare su datitec** |

## Server di distribuzione (da creare)

AURA legge `GET <url>/indice.json` (o l'URL stesso se finisce in `.json`):

```json
{"versione": "2026.12.1", "zip": "aura-specialistica-2026.12.1.zip", "sha256": "<sha256 dello zip>", "note": "..."}
```

- `versione`: confronto numerico per parti (2026.12.10 > 2026.12.9); deve coincidere con la versione del
  manifesto dello zip;
- `zip`: indirizzo assoluto o relativo all'indice; `sha256` facoltativo ma consigliato (se non coincide lo
  zip non si applica); `note` mostrate all'amministratore.
- Lo zip: `pacchetto.yaml` con `tipo: specialistica` e `specialistica/argomenti.yaml` +
  `specialistica/<codice>.yaml` (anche dentro una cartella iniziale). Si crea con
  `python deploy/pacchetto.py crea --specialistica`.
- Ogni notte e con «Controlla» AURA aggiorna la versione disponibile; **mai applicata da sola**: con
  «Applica» (`POST /server/applica`) lo zip si scarica, si controlla e si importa con le azioni proposte
  (il pacchetto resta nello storico di Pacchetti). Un server statico (nginx, GitHub Pages interno) basta.

## API (`/api/v1/specialistica`)

| Metodo e percorso | Permesso | Note |
|---|---|---|
| `GET /argomenti` | `atti.assistente` o `archivi.argomenti` mostra | con `conteggi {norme, vigenti, abrogate, documenti, da_verificare, passaggi}` |
| `GET /argomenti/{codice}/fonti?tipo=&stato=&q=` | come sopra | `stato=da_verificare` comprende le non confermate |
| `POST /argomenti/{codice}/fonti` | `archivi.argomenti` usa | `chiave` facoltativa (generata dagli estremi, unica); origine manuale |
| `PUT /fonti/{id}` | `archivi.argomenti` usa | anche `{confermata: true, stato: "vigente"}` |
| `DELETE /fonti/{id}` | `archivi.argomenti` usa | logica (`valido_al`) |
| `GET /stato` | argomenti, ricerca web o assistente mostra | `ultimo_giro {inizio, fine, esito, dettagli}` (in corso = fine null), `server`, `ricerca_web` |
| `POST /aggiorna` | `archivi.argomenti` usa | 202 con il giro |
| `GET/PUT /server`, `POST /server/controlla`, `POST /server/applica` | `archivi.argomenti` | |
| `GET/PUT /ricerca-web`, `POST /ricerca-web/prova` | `archivi.ricerca_web` | |

Assistente: `GET /api/v1/assistente` (e l'alias `/api/v1/assistente/informazioni`) aggiunge `argomenti`
(senza conteggi) e `ricerca_web_disponibile`; `POST /messaggi` e `POST /azioni` accettano `argomento` e
`fonti {ufficiali, rag, internet}`; la risposta dei messaggi aggiunge `argomento`, `fonti_usate`
(`{tipo: norma|documento|rag|web, estremi, titolo, riferimento, url}`) e `avvisi`; lo stato delle azioni con
argomento aggiunge `argomento` e `fonti_usate` (salvate nella richiesta del lavoro). Nelle azioni le fonti
ufficiali (e il web, se chiesto) si cercano con le istruzioni e i nomi dei documenti e vanno nel prompt di
sistema (`specialistica_azioni.md`).

## Configurazione

Variabili nuove (tutte facoltative, in `.env.example` e `deploy/datitec/env.datitec.esempio`):
`SPECIALISTICA_ORA_NOTTURNA`, `SPECIALISTICA_PASSAGGI`, `SPECIALISTICA_QUOTA_UFFICIALI`,
`SPECIALISTICA_MAX_ARTICOLI`, `SPECIALISTICA_PAUSA_SECONDI`, `SPECIALISTICA_RICERCA_WEB_TIMEOUT`,
`SPECIALISTICA_RACCOGLITORI`, `SPECIALISTICA_MIT_PARERE_INIZIALE`, `SPECIALISTICA_GSE_PAGINE`,
`SPECIALISTICA_CASSAZIONE_URL`. Il worker ha in più `pypdf` (requirements). Su datitec: migrazione 0096,
poi importare il pacchetto con gli elenchi e lanciare «Aggiorna ora» (la prima indicizzazione scarica da
Normattiva tutti gli articoli delle norme: può durare a lungo).

## Normativa regionale (11/12/2026)

Richiesta: l'assistente sa **in quale regione** opera l'ente e recupera anche la **normativa regionale**
applicabile. Predefinita l'Emilia-Romagna; per ora ci sono i link nazionali e quelli dell'Emilia-Romagna.
Contratto comune: `SPEC_regioni.md` del coordinatore.

### Pacchetto

- `specialistica/regioni.yaml`: `versione` e `regioni` (19 regioni e 2 province autonome: `codice`, `nome`,
  `ordine`, `elenchi` = esistono gli elenchi regionali, `fonti` = siti ufficiali `{nome, url, raccoglitore}`).
  `elenchi: true` solo per `emilia_romagna`, con BURERT, Demetra, bandi PR FESR, Arpae e il portale della Regione
  (indirizzi aperti dal container l'11/12/2026); per le altre regioni il portale istituzionale (sei non
  raggiungibili dal container, riscontrati con la ricerca sul web: Abruzzo, Basilicata, Friuli Venezia Giulia,
  Molise, Puglia, Umbria).
- `specialistica/regioni/<regione>/<argomento>.yaml`: stesso formato degli elenchi nazionali con in più
  `regione:` (uguale alla cartella; la regione deve essere in `regioni.yaml`). Le norme regionali
  (`legge_regionale`, `regolamento_regionale`, `dgr`, `delibera_assemblea_legislativa`,
  `determinazione_regionale`, `piano_regionale`, circolari e linee guida regionali) stanno **solo** lì: negli
  elenchi nazionali un tipo regionale dà un avviso («va spostata»), come una norma statale o UE in un elenco
  regionale. Un elenco di una regione con `elenchi: false` si importa con un avviso.
- Fonti nuove: `burert`, `demetra`, `arpae`, `fesr_er` (le delibere di Giunta dalla banca dati regionale
  usano `regione_er`); raccoglitori nuovi in `fonti_aggiornamento`: `burert`, `demetra`, `fesr_er_bandi`,
  `arpae_normativa`. `fonti_aggiornamento[].pagine` (indirizzi) indica le pagine da sorvegliare: il giro le
  passa al raccoglitore (`Contesto.pagine`, unione di tutti gli elenchi); le legge `arpae_normativa`, mentre
  `fesr_er_bandi` prende i dati dall'API (le pagine dei bandi e del calendario restano di riferimento).
- **Bandi**: documenti con `tipo: bando`, `url` obbligatorio e in più `scadenza` e `apertura` ("AAAA-MM-GG";
  scadenza null = a sportello senza data), `destinatari` (lista: `enti_pubblici`, `imprese`, `cittadini`,
  `terzo_settore`, `universita_ricerca`, `scuole`, `professionisti`, `altri`), `stato_bando` (`aperto` |
  `chiuso` | `in_arrivo`, predefinito `aperto`), `programma`, `dotazione` (testo). Su altri documenti questi
  campi sono un errore; un bando senza destinatari dà un avviso.
- Importazione (`common/specialistica/importa.py`): `regioni.yaml` è la voce `regioni:elenco` (le righe di
  `spec_regioni` si aggiornano, nessuna si cancella); ogni elenco regionale è la voce
  `elenco_regionale:<regione>/<argomento>` (NUOVO, AGGIORNABILE, INVARIATO, RIMOSSO → disattiva: le sue fonti
  del pacchetto ricevono `valido_al`), con le stesse regole delle fonti degli elenchi nazionali (manuali mai
  toccate, fonti tolte con `valido_al`). Se l'argomento non c'è ancora nasce senza fonti nazionali. Le voci
  hanno i tipi `regioni` ed `elenco_regionale` nell'analisi di Amministrazione → Pacchetti.
- Zip: `da_zip` e `da_cartella` accettano `specialistica/regioni/<regione>/*.yaml`;
  `deploy/pacchetto.py crea --specialistica` li mette nello zip del server con `regioni.yaml`, e `prova`/`crea`
  stampano regioni ed elenchi regionali.

### Database (migrazione 0097, rieseguibile)

- `spec_fonti` + `ambito` (`nazionale` | `ue` | `regionale`), `regione` (codice; **''** per le fonti non
  regionali perché in MySQL un indice unico non vale con NULL: l'API la restituisce `null`), `scadenza`,
  `apertura` (DATE), `destinatari` (JSON), `stato_bando`, `programma`, `dotazione`. Unicità
  `uq_spec_fonti_regione (argomento_id, regione, chiave)` al posto di `uq_spec_fonti (argomento_id, chiave)`:
  la stessa chiave può stare nell'elenco nazionale e in uno regionale (provato su MySQL 8.0). Le fonti già
  importate diventano `ue` se hanno il CELEX o sono atti UE, le altre `nazionale`.
- `spec_regioni` (per ente: codice, nome, ordine, elenchi, fonti JSON, versione, pacchetto, impronta).
- `spec_elenchi_regionali` (argomento, regione, attivo, versione, pacchetto, impronta, sorveglianza).
- `spec_impostazioni.regione` VARCHAR(40) DEFAULT `'emilia_romagna'`.

Prima dell'importazione del pacchetto con `regioni.yaml` valgono le 21 regioni di
`common/specialistica/regioni.py` (senza fonti). `elenchi` nell'API è vero se il pacchetto lo dichiara o se
l'ente ha elenchi regionali importati e attivi della regione.

### Recupero e assistente

- `recupero.cerca(..., regione=)`: fonti nazionali e UE (`regione = ''`) più quelle della regione scelta;
  senza regione solo le nazionali e UE. I bandi entrano solo se `stato_bando` è `aperto` o `in_arrivo`,
  `enti_pubblici` è tra i destinatari e la scadenza non è passata (`SpecFonte.bando_usabile`).
- Contesto: le intestazioni dei passaggi dicono «norma regionale – Emilia-Romagna» e, per i bandi, stato e
  scadenza; `fonti_usate[]` ha sempre `ambito`, `regione` (codice o null) e `scadenza` (bandi; null per gli
  altri). Se la regione non ha l'elenco dell'argomento (né fonti regionali aggiunte a mano) l'avviso lo dice
  e il prompt chiede di dichiararlo e di usare solo le fonti nazionali (più il web se attivo); con la ricerca web
  i domini dei siti ufficiali della regione vanno in testa ai domini preferiti.
- Prompt: `specialistica_sistema.md` e `specialistica_azioni.md` hanno il segnaposto `${regione}` (la frase
  sulla regione in cui si opera) e le regole su norme regionali e bandi.
- API: `GET /api/v1/assistente` aggiunge `regioni [{codice, nome, elenchi}]` e `regione_ente`; `POST /messaggi`
  e `POST /azioni` accettano `regione` (null = quella dell'ente; codice sconosciuto → 422; senza argomento si
  ignora); la risposta dei messaggi e lo stato delle azioni aggiungono `regione`.
- `/api/v1/specialistica`: `GET /regioni` → `[{codice, nome, elenchi, fonti: [{nome, url}]}]`;
  `GET/PUT /impostazioni` `{regione}` (PUT con `archivi.argomenti` usa); `GET /argomenti?regione=` (predefinita
  quella dell'ente): i conteggi valgono per le fonti nazionali e UE più quelle della regione, con in più
  `regionali` e `bandi_aperti`; `GET /argomenti/{codice}/fonti?ambito=&regione=` (regione = fonti di quella
  regione); ogni fonte ha `ambito`, `regione`, `scadenza`, `apertura`, `destinatari`, `stato_bando`, `programma`,
  `dotazione`. `POST` e `PUT` delle fonti accettano gli stessi campi: `ambito: regionale` richiede una regione
  esistente; la chiave è unica nell'elenco (nazionale o della regione); cambiare la regione di una fonte del
  pacchetto la rende manuale; cambiando tipo i campi del bando si tolgono.

### Giro notturno

- Prima di tutto i **bandi**: scadenza passata → `chiuso`; `in_arrivo` con l'apertura raggiunta → `aperto`
  (dettagli `bandi: {chiusi, aperti}`).
- I raccoglitori si chiamano anche per le `fonti_aggiornamento` degli elenchi regionali attivi. Le novità
  hanno `regione` (quelle dei raccoglitori dell'Emilia-Romagna: `emilia_romagna`) e vanno nell'elenco di quella
  regione (`ambito = regionale`); una novità di un'altra regione non entra in un elenco regionale diverso.
- Le novità possono essere **norme** (`categoria` norma: leggi e regolamenti da Demetra, atti dal BURERT) e
  **bandi**: quelli FESR per gli enti pubblici entrano già confermati (`origine: notturno`, `vigente`); un bando
  notturno già presente si aggiorna (stato, scadenza, apertura, destinatari), un bando chiuso non noto non entra.
- **Vigenza**: Demetra riporta le fonti regionali abrogate (`ctx.vigenza`); il giro le segna `abrogato` con
  «abrogata da» in `sostituito_da` (se vuoto) e nei dettagli della fonte.

### Raccoglitori dell'Emilia-Romagna (best effort; siti esaminati dal container l'11/12/2026)

Prova sulla rete reale dell'11/12/2026 (dal container, ammettendo il proxy locale): `fesr_er_bandi` 142 bandi
letti, nessuno aperto agli enti pubblici; `demetra` ultime leggi lette e L.R. 20/2000 riconosciuta abrogata
dall'art. 79 della L.R. 24/2017; `burert` D.G.R. 23 novembre 2026, n. 2050 riconosciuta dall'intestazione;
`arpae_normativa` contenuti di normativa recenti e rubrica «Legislazione news» letti.

| Nome | Cosa legge | Limiti |
|---|---|---|
| `fesr_er_bandi` | API REST del sito (Plone 6/Volto): `GET https://fesr.regione.emilia-romagna.it/++api++/@search?portal_type=Bando&metadata_fields=_all&sort_on=scadenza_bando&sort_order=descending&b_size=200` (Accept: application/json; tutti i 142 bandi all'esame). Campi: `title`, `description`, `getURL`, `apertura_bando`, `scadenza_bando`, `destinatari_bando` («Enti pubblici», «Piccole imprese»...), `bando_state` (`open` → aperto, `scheduled` → in_arrivo, `inProgress`/`closed` → chiuso), `Subject` (programma, temi). Solo bandi con gli enti pubblici; parole chiave in titolo, descrizione e Subject | all'esame 142 bandi, 28 per gli enti pubblici, nessuno aperto; la dotazione non è nei metadati (resta vuota); ci si appoggia ai nomi dei campi di design.plone.contenttypes |
| `demetra` | pagina iniziale `https://demetra.regione.emilia-romagna.it/al/` («Ultime pubblicazioni»: `articolo?urn=er:assemblealegislativa:legge:<anno>;<n>` e `regolamento:`), pagina dell'atto (intestazione «LEGGE REGIONALE 04 dicembre 2026 , n. 21», titolo, «Documento vigente» / «Documento abrogato» con «Legge abrogata da: …»). Novità: atti non ancora visti (la prima lettura fa da riferimento); vigenza: fino a 40 fonti regionali con indirizzo di Demetra per notte, a rotazione | le ultime pubblicazioni sono poche (si vedono solo gli atti degli ultimi giorni: un giro saltato a lungo può perderne); lettura dell'HTML, non di un'API |
| `burert` | ricerca `POST https://bur.regione.emilia-romagna.it/risultati` (`key`, `dal`, `al` gg/mm/aaaa, `titolo=Cerca nel Titolo`) per parola chiave dall'ultimo giro (la prima volta 30 giorni); risultati `div.risultati` (Parte prima e seconda); pagina `dettaglio-inserzione?i=…` con l'intestazione dell'atto (legge, regolamento, DGR, delibera dell'Assemblea, determinazione) | solo gli atti della Regione riconosciuti dall'intestazione nei primi 400 caratteri; avvisi e istanze di enti e privati esclusi; al più 40 pagine di dettaglio per notte |
| `arpae_normativa` | API REST di Plone sotto `/it`: `GET https://www.arpae.it/it/temi-ambientali/@search?sort_on=modified…` (contenuti con «/normativa» nel percorso modificati dall'ultimo giro) e `GET https://www.arpae.it/it/ecoscienza/@search?SearchableText=legislazione…` (PDF della rubrica «Legislazione news», parole chiave cercate nel testo con pypdf; la prima lettura fa da riferimento); in più le `pagine` degli elenchi: collegamenti fuori da arpae.it, a documenti o a pagine di normativa (menu esclusi), la prima lettura fa da riferimento | le pagine di normativa di Arpae cambiano di rado; la rubrica esce con la rivista (alcuni numeri l'anno) |

## Server MCP (18/12/2026)

Richiesta: l'assistente specialistico (argomenti, regioni, fonti ufficiali, bandi) costruito **come un server MCP,
come quello di Normattiva**, usato e configurato nello stesso modo (Archivi → Server MCP).

### Servizio `mcp-specialistica`

- Cartella `mcp-specialistica/` (Dockerfile, requirements, `src/servizio.py`, `tests/test_servizio.py`): applicazione
  ASGI minima servita da uvicorn, **senza SDK e senza framework**; il protocollo è quello già scritto per AURA
  (`common/mcp_server/protocollo.py`: `initialize`, notifiche con HTTP 202, `ping`, `tools/list`, `tools/call`,
  array di messaggi, errori degli strumenti come risultato con `isError`). Trasporto Streamable HTTP con risposte
  JSON su `POST /mcp`, senza sessione (`GET`/`DELETE` 405); `GET /healthz` (controllo di Docker) e `GET /ready`
  (database ed ente: 200 o 503).
- Docker Compose: servizio `mcp-specialistica` (contenitore `aura-mcp-specialistica`, profilo `mcp`, nessuna porta
  sull'host), raggiunto da API e worker sulla rete interna come `http://mcp-specialistica:8000/mcp`. Riceve solo le
  variabili del database e della ricerca (`DATABASE_URL`, `NOCOBASE_ENTE`, `EMBEDDING_*`, `RISERVATEZZA_*`,
  `LOG_LEVEL`): niente `JWT_SECRET` né `CHIAVE_CIFRATURA`. Su datitec `deploy/docker/compose.datitec.yml` gli dà il
  `DATABASE_URL` del database `aura` (MySQL di NocoBase), come all'API.
- **Un server per ente**: `SPECIALISTICA_MCP_ENTE` (codice; vuoto = `NOCOBASE_ENTE` o l'unico ente attivo; con più
  enti e nessun codice gli strumenti rispondono con l'errore). Ogni risultato porta `ente`: l'assistente lo
  confronta con l'ente della domanda.
- **Chiave facoltativa**: con `SPECIALISTICA_MCP_CHIAVE` ogni richiesta a `/mcp` deve portarla nell'intestazione
  `SPECIALISTICA_MCP_INTESTAZIONE` (predefinita `Authorization`, «Bearer» facoltativo), altrimenti 401: è la chiave
  che l'amministratore incolla nella scheda di Archivi. Senza chiave il server è raggiungibile solo dalla rete
  interna di Docker. Un'intestazione `Origin` (richiesta da un browser) è rifiutata con 403.
- Log: strumento, esito e durata di ogni chiamata (`tools/call cerca_fonti OK 50 ms`), mai argomenti né risultati.
- Ricerca semantica se il servizio ha `EMBEDDING_BASE_URL`/`EMBEDDING_MODEL` (altrimenti BM25, come l'assistente).

### Strumenti (`common/specialistica/strumenti.py`)

Sola lettura (`readOnlyHint`), schema JSON degli argomenti validato (parametri sconosciuti rifiutati). Ogni
risultato ha `ente`, `fonte` e `data_ora`. `regione`: codice; se manca vale quella dell'ente (Archivi → Argomenti),
`"nessuna"` = solo fonti nazionali ed europee; una regione sconosciuta è un errore.

| Strumento | Argomenti | Risultato |
|---|---|---|
| `elenca_argomenti` | `regione?` | argomenti attivi con versione, aggiornamento, conteggio delle fonti usabili (norme, documenti, regionali, bandi aperti) e `regione_con_elenchi` |
| `elenca_regioni` | – | `regione_ente`, regioni e province autonome con `elenchi` e siti ufficiali |
| `cerca_fonti` | `domanda`, `argomento`, `regione?`, `solo_vigenti?` (sì), `tipi?`, `etichette?`, `quanti?` (8, max 30) | `passaggi` [{chiave, estremi, titolo, tipo, categoria, stato, riferimento, testo, url, ambito, regione, scadenza, stato_bando, punteggio}] nell'ordine di pertinenza (al più 3 per fonte), `regione_nome`, `regione_con_elenchi`, `avvisi` |
| `fonti_argomento` | `argomento`, `regione?`, `ambito?`, `tipi?`, `testo?`, `solo_vigenti?` (no), `limite?` (100) | `totale`, `fonti` [scheda: chiave, estremi, titolo, stato, sostituito_da, ambito, regione, url, etichette; per i bandi scadenza, apertura, stato, destinatari, programma, dotazione] |
| `testo_fonte` | `argomento`, `fonte` (chiave o estremi esatti), `articolo?` («3», «2-bis»), `regione?` | `fonte_scheda`, `passaggi` [{riferimento, testo}] nell'ordine, `troncato` oltre 30.000 caratteri, `avvisi` (abrogata, articolo assente) |
| `bandi_aperti` | `argomento?` (tutti), `regione?`, `destinatari?` (enti_pubblici) | `bandi` aperti o in arrivo con la scadenza non passata, con gli argomenti in cui compaiono, dalla scadenza più vicina |

`cerca_fonti` è `recupero.cerca` (stessi filtri: fonti valide e confermate, abrogate escluse, bandi solo se usabili
dagli enti pubblici); `recupero.cerca` e `fonti_ammesse` hanno il filtro nuovo `tipi` (tipo o categoria).

### Configurazione (Archivi → Server MCP)

Migrazione **0112** (rieseguibile, solo `INSERT IGNORE`): voce `specialistica` «Assistente specialistico»,
indirizzo `http://mcp-specialistica:8000/mcp`, intestazione `Authorization`, **attiva**, predefinita, **interna**
(la domanda non esce dall'ente). I server MCP sono dell'installazione (`server_mcp` non ha `ente_id`): l'ente lo
sceglie il servizio. La scheda (icona del cappello) permette, come per Normattiva, indirizzo, chiave, attivo e
«Prova connessione» (`tools/list`: i sei strumenti); il server compare anche in Stato dei servizi.

### Assistente (`common/specialistica/sorgente.py`, `contesto.py`)

- Con un argomento, `contesto.costruisci` prende i passaggi da `sorgente.recupera`: se la voce `specialistica` è
  attiva, con l'indirizzo, chiama `cerca_fonti` (con `regione` = quella della conversazione o `"nessuna"`, `quanti` =
  `SPECIALISTICA_PASSAGGI`) e, se la domanda parla di bandi, contributi, finanziamenti, incentivi, PNRR o FESR, anche
  `bandi_aperti`: i bandi che `cerca_fonti` non ha trovato entrano con la loro scheda (programma, dotazione,
  apertura, destinatari). Stesso budget, stesse etichette [N]/[D], stesse `fonti_usate`.
- **Ripiego**: voce assente (0112 non eseguita), disattivata o senza indirizzo, server che non risponde entro
  `SPECIALISTICA_MCP_TIMEOUT` (20 s), errore HTTP o dello strumento, chiave rifiutata, risposta per un altro ente,
  controllo delle uscite che blocca (server segnato esterno) → stesse funzioni chiamate dentro AURA
  (`strumenti.esegui`: risultato identico) e un avviso in `avvisi` della risposta («Server MCP dell'assistente
  specialistico … : fonti ufficiali cercate con il recupero interno.») e nel log (WARNING `common.specialistica`).
- **Azioni nel worker**: stesso percorso (`contesto.costruisci`); l'avviso va nel log del worker e la riga
  «Azione … : N fonti (server MCP | recupero interno)» dice da dove sono venute. Lo stato delle azioni non cambia.
- La chiave si legge dalla voce di Archivi (cifrata con `CHIAVE_CIFRATURA`, `mcp_client.intestazioni`); il client è
  `mcp_client.Connessione` (stretta di mano una volta, poi i `tools/call`). Nessun cambiamento dell'API verso l'app.

### Uso da altri client MCP

Come normattiva-mcp il servizio **non è esposto** fuori dalla rete Docker (nessuna porta, nessuna voce in Caddy o
Apache). Per Claude Desktop degli uffici o LibreChat servirebbe pubblicarlo (es. una regola del proxy verso
`mcp-specialistica:8000/mcp`) **con** `SPECIALISTICA_MCP_CHIAVE`; poi, come per il server di AURA
(progettazione/aura_mcp.md): `claude mcp add --transport http aura-specialistica https://<dominio>/<percorso>/mcp
--header "Authorization: Bearer <chiave>"`, o in Claude Desktop il ponte `npx mcp-remote <indirizzo> --header
"Authorization: Bearer <chiave>"` (i connettori remoti personalizzati chiedono OAuth). Da decidere: oggi lo usa solo
AURA. Gli strumenti di sola lettura dell'API (`/api/v1/mcp`) restano quelli di aura_mcp.md.

### Test

`mcp-specialistica/tests/test_servizio.py` (8: protocollo, chiave, ente, i sei strumenti su SQLite con il pacchetto
finto, client di AURA); `common/tests/test_specialistica_mcp.py` (6: contesto via MCP uguale al recupero interno,
bandi aggiunti, chiave dalla configurazione, ripieghi: muto, HTTP 500, altro ente, non configurato);
`api/tests/test_specialistica_regioni_api.py::test_messaggi_via_server_mcp` (messaggio via server, disattivato,
muto: stesse `fonti_usate`, avvisi). Prova reale: uvicorn con MySQL 8.0.46 e tutte le migrazioni, `curl` di
`tools/list` e `tools/call`.

## Raccolta dai portali e archivio in file (18/12/2026)

Richiesta dell'utente del 18/12/2026: dalle pagine elenco dei portali tematici (ministeri, Vigili del fuoco,
Regione...) AURA ricava **solo gli estremi** degli atti (decreto tal dei tali del giorno tale), li cerca su
**Normattiva** e li classifica negli argomenti dei pulsanti dell'assistente; gli atti si **salvano in cartelle**
gestite da AURA, per funzionare anche con i siti offline, aprirli a mano e applicarci il RAG. Decisioni: atti non
presenti su Normattiva collegati alla pagina del portale; novità **confermate subito**; scansione da datitec;
argomento «Sicurezza» rinominato **«Sicurezza sul lavoro»**. Mappa delle 190 pagine dei 28 enti (nazionali, UE,
Emilia-Romagna) nella Sheet «AURA - Fonti normative ufficiali» del progetto.

### Estremi (`common/specialistica/estremi.py`)

Riconoscimento deterministico (espressioni regolari, nessun modello) di tipo, data, numero e anno da un titolo:
legge, D.Lgs., D.L., D.P.R., D.P.C.M., D.M., D.I., R.D., legge e regolamento regionale, D.G.R., circolare e lettera
circolare, decreto direttoriale, direttiva e regolamento UE, norma tecnica (UNI/CEI, poi scartata). Date in lettere,
numeriche e ISO (anche prima del tipo), «n. 81», «81/2008», «81-08», «152 del 2006», trattini bassi come spazi.
Dagli atti dello Stato la **URN NIR** (`Urn.per_tipo`; i D.M. senza numero `urn:nir:stato:decreto:AAAA-MM-GG`, che
il client cerca per data); dagli atti UE il **CELEX** (3AAAAL/RNNNN; dal 2015 anno/numero, prima per i regolamenti
numero/anno). Un collegamento a Normattiva (URN) o a EUR-Lex (CELEX) vale più del titolo. La stessa logica, autonoma,
è in `deploy/manutenzione/inventario_tecnodb.py`.

### Raccoglitore `portali` (`raccoglitori/portali.py`)

- Pagine dagli elenchi: `fonti_aggiornamento` con `raccoglitore: portali` e `pagine` (più voci per elenco, ciascuna
  con le sue `parole_chiave`: pagine di settore senza parole, pagine generiche con le parole).
- Lettura: HTML (collegamenti con il testo della voce, esclusi `nav`, `header`, `footer`, script e i collegamenti
  alla home), feed RSS/Atom (titolo, collegamento, descrizione) e siti **Plone 6 Volto** (Regione ER: ambiente,
  territorio, Intercent-ER), che mandano HTML vuoto: se l'HTML non ha atti si legge `/++api++/<percorso>` (elementi e
  collegamenti slate dei blocchi) e, se la pagina è un indice, fino a 8 sottopagine (prima quelle di normativa).
- Per ogni collegamento: estremi dal collegamento, dal suo testo o dalla voce (tutta se ≤ 300 caratteri, cioè una
  riga di un elenco; altrimenti solo i primi 100: in un paragrafo l'atto citato più avanti non è il documento
  collegato). Una novità per atto (chiave: URN, CELEX o tipo+data+numero), con `urn`/`celex`, l'indirizzo del
  documento sul portale (che l'indicizzatore usa se Normattiva non ha l'atto), `pagina` e chiave fonte
  `port-<estremi>`; già **confermata**.
- Anche la **prima lettura** dà novità (lo scopo è popolare gli elenchi); al più **150 atti nuovi a notte**
  (`MAX_PER_GIRO`: ognuno si indicizza subito), gli altri le notti seguenti (si segnano come visti solo quelli passati
  al giro). Stato in `spec_impostazioni.raccoglitori.portali.pagine`; errori delle singole pagine in `ultimi_errori`
  (errore del raccoglitore solo se nessuna pagina risponde).
- Prova del 18/12/2026 sulle 27 pagine degli elenchi, scaricate dalla rete italiana (dal cloud molte sono bloccate):
  tutte raggiungibili, **161 atti** riconosciuti (VVF 11, MASE CAM 29 e circolari 14, MIMIT 25, DG ABAP 25,
  Ministero del lavoro 6, AgID 6, Territorio ER 9, Ambiente ER e Intercent-ER via `++api++`...). Tolte perché senza
  atti nell'elenco: CSLP «normative tecniche» (solo sottosezioni), MASE «decreti direttoriali» (archiviazioni),
  ENEA (pagina di banner). **Gazzetta Ufficiale** (`/rss/SG`) tolta: i titoli del feed hanno solo emettitore e data
  («MINISTERO … – DECRETO 11 novembre 2026»), quindi classificazione per argomento e ricerca su Normattiva
  inaffidabili; si può aggiungere a mano in Archivi → Argomenti con parole chiave strette.
- `lavoro.gov.it` dichiara in robots.txt `Content-Signal: ai-train=no, use=reference` e blocca i crawler di IA per
  nome: AURA si presenta come `AURA-assistente-specialistico/1.0` e usa le pagine solo come riferimento (nessun
  addestramento); da rivedere se l'ente preferisce escluderla.

### Giro (`giro.py`)

- Le novità con `pagina` vanno **solo negli elenchi che dichiarano quella pagina**, filtrate con le parole chiave
  della voce che la dichiara (`per_pagina`).
- Leggi e regolamenti regionali e D.G.R. solo negli elenchi regionali; gli atti dello Stato e UE trovati in una
  pagina regionale vanno nell'elenco **nazionale** dello stesso argomento.
- Nessun doppione: oltre a indirizzo e chiave si confronta l'atto (`gia_nell_elenco`: stesso CELEX o stessa
  identità della URN, che non cambia tra `legge:1991;10` e `legge:1991-01-09;10`).
- Nuovo passo **archivio** dopo le novità (sotto).

### Archivio (`archivio.py`)

- Cartella: chiave **`normativa`** di `common/percorsi.py` (Amministrazione → Percorsi, predefinita `NORMATIVA` sotto
  `AURA_ARCHIVIO_CONTRATTI`); se la cartella montata non c'è il passo si salta. `SPECIALISTICA_ARCHIVIO=false` lo
  spegne, `SPECIALISTICA_ARCHIVIO_ORIGINALI=false` non scarica i PDF originali.
- Nomenclatura: `NN_Argomento\Livello\AAAA-MM-GG_SIGLA_NUMERO_Titolo_breve.{md,pdf,json}` (NN = ordine/10; livelli
  1_UE, 2_Nazionale, 3_Regionale_<Regione>, 4_Prassi, 5_Giurisprudenza_e_pareri, 6_Bandi); `_abrogate` e `_storico`
  in ogni livello; `INDICE.csv` per argomento (anche le fonti senza file: norme tecniche, atti senza testo);
  `LEGGIMI.txt` nella radice. Nomi sicuri per le condivisioni Windows (niente caratteri di controllo né `<>:"/\|?*`).
- `.md` dai passaggi dell'indice (articoli vigenti, con estremi, stato, collegamenti, date e attribuzione
  Normattiva); `.pdf` (o altro originale) solo per le fonti senza testo da Normattiva; `.json` scheda.
- Aggiornamento: si riscrive solo se cambia l'impronta del testo (`spec_fonti.impronta_testo`) o il posto (nome,
  livello, stato); la versione precedente va in `_storico\<nome>_fino_al_AAAA-MM-GG`; atto tolto dagli elenchi,
  non confermato o argomento spento → `_storico`; atto che non ha più testo vigente e risulta abrogato → l'ultima
  versione in `_abrogate`. Stato in `spec_fonti.dettagli.archivio` (nessuna migrazione). Scritture atomiche.
- Argomento rinominato: la cartella con lo stesso numero si rinomina (es. `06_Sicurezza` → `06_Sicurezza_sul_lavoro`);
  nome e descrizione degli argomenti seguono ora il pacchetto anche quando l'argomento esiste già (`importa.py`).
- Il RAG sulla cartella non è ancora collegato: i `.md` sono pronti per un topic del RAG esterno (il RAG la legge come
  cartella condivisa; AURA la consulta con il server MCP del RAG, `progettazione/aura_rag_mcp.md`).

### Test

`common/tests/test_specialistica_portali.py`: estremi (casi reali di titoli e collegamenti), pagine HTML, feed,
sito Volto con indice e sottopagine, paragrafi non attribuiti, limite per notte, pagine guaste; giro con pagine per
elenco, parole chiave per pagina, doppioni per URN, leggi regionali escluse dal nazionale, DM senza testo su
Normattiva preso dal portale; archivio (nomi e livelli, `.md` `.json` `.pdf`, indice con norme tecniche e abrogate
senza file, notte senza cambiamenti, testo cambiato → storico, atto tolto → storico, atto abrogato → `_abrogate`,
cartella montata assente, argomento rinominato).

## Documenti dell'ente nella cartella e battito del giro (20/12/2026)

- **Documenti dell'ente** (`cartella.py`, richiesta dell'utente del 20/12: «collegare l'archivio al RAG»): il RAG
  esterno (common/rag.py, RAG di francesco74) non offre ancora la ricerca nei topic né il caricamento permanente,
  quindi il RAG della cartella NORMATIVA è locale: dopo l'archivio di ogni argomento il giro legge i file messi
  dall'utente nella cartella dell'argomento (ricorsivo; esclusi `_storico`, `_abrogate`, file nascosti e
  temporanei, `INDICE.csv`, `LEGGIMI.txt` e i file delle schede di AURA presi da `dettagli.archivio`), ne estrae il
  testo (`versioni.testo_documento` per PDF/DOCX/ODT, `testo.da_html`, testo semplice) e li salva come fonti
  `origine = cartella` (categoria documento, chiave `cart-<sha256 del percorso>`, `dettagli.cartella` con percorso,
  byte e data di modifica) con i passaggi di `Indicizzatore.salva` (parole e vettori). File invariati saltati, file
  cambiati riletti, file spariti → `valido_al`; al più 200 file letti per giro, 30 MB per file; PDF senza testo
  (scansioni) in elenco senza passaggi. Esclusi da `fonti_da_indicizzare`, da `recupero.fonti_ammesse` (quindi dai
  testi ufficiali, dal server MCP e dai conteggi) e dalla scrittura dell'archivio; `recupero.cerca(cartella=True)`
  li cerca da soli. `contesto.costruisci` con `fonti.rag` aggiunge `passaggi_archivio` (al più
  `SPECIALISTICA_PASSAGGI_ARCHIVIO`, etichetta «archivio NORMATIVA: <percorso>») ai passaggi del RAG della
  conversazione. Quando il RAG esterno offrirà la ricerca nei topic (patch rag-mcp), `passaggi_rag_topic` resterà
  il punto di estensione per l'archivio documentale dell'ente.
- **Battito del giro**: un compito parallelo scrive ogni `BATTITO` (60 s) `dettagli.fase` e `dettagli.battito`;
  `chiudi_interrotti` chiude i giri IN_CORSO senza battito da `BATTITO_MASSIMO` (15 min) o più vecchi di 8 ore, tranne
  quello che il worker sta eseguendo (`in_corso_qui`), e ne accoda uno nuovo («ripresa automatica»,
  `dettagli.ripresa_di`) una volta sola; all'arresto del worker (`CancelledError`) il giro torna IN_CODA
  (`dettagli.ripreso`; alla seconda interruzione si chiude). Caso del 20/12/2026: worker ricostruito durante il
  primo giro, rimasto «in corso» senza lavorare.

## Argomento «Sanità» (19/12/2026)

Richiesta dell'utente del 19/12/2026: nelle fonti dell'assistente un **gruppo di leggi «Sanità»** con le norme su
strutture sanitarie, ospedali ed edilizia sanitaria (anche quelle raccolte in TecnoDB) e le **norme regionali su
autorizzazione e accreditamento**. Nessuna migrazione e nessun cambiamento del codice: gli argomenti vengono dal
pacchetto (`argomenti.yaml`), il pulsante dell'assistente e Archivi → Argomenti li leggono dall'API.

- `argomenti.yaml` (versione **2026.12.5**): argomento `sanita` «Sanità», ordine 80 → cartella dell'archivio
  `08_Sanità`. `common/specialistica/__init__.py` (`ARGOMENTI`) e le guide del frontend lo citano.
- `specialistica/sanita.yaml` (nazionale): D.Lgs. 502/1992, D.P.R. 14/1/1997, D.M. 19/12/2022 (efficacia sospesa
  fino al 31/12/2026 dall'art. 36 L. 193/2024), L. 118/2022 e 193/2024, Intese Stato-Regioni 259/CSR 2012 e 32/CSR
  2015, DD.MM. 70/2015 e 77/2022, edilizia sanitaria (art. 20 L. 67/1988, D.M. 321/1989, D.L. 396/1993, L. 135/1990),
  prevenzione incendi delle strutture sanitarie (DD.MM. 18/9/2002, 19/3/2015, 20/2/2020, 29/3/2021, 238/2007, circ.
  99/1964 ossigeno liquido), gas medicinali e dispositivi medici (D.Lgs. 219/2006, Reg. UE 2017/745, D.Lgs. 137/2022,
  D.Lgs. 46/1997 abrogato), tessuti e cellule (D.Lgs. 191/2007), radioprotezione (D.Lgs. 101/2020, 230/1995
  abrogato), risonanza magnetica, rifiuti sanitari, legionella, polizia mortuaria, linee guida ISPESL (sale
  operatorie, camere iperbariche) e norme tecniche di riferimento (UNI 11425, UNI EN ISO 7396-1/-2, UNI 11100,
  UNI EN ISO 9170-1, UNI EN 14931, UNI EN ISO 14644-1, CEI 64-8). Le voci già presenti in altri argomenti sono
  **ripetute con la stessa chiave** (la chiave è unica solo dentro un elenco).
- `specialistica/regioni/emilia_romagna/sanita.yaml`: L.R. 22/2019 (e 34/1998 abrogata), 29/2004, 4/2008, 2/2003;
  autorizzazione (D.G.R. 327/2004, 1919/2023, 2520/2004; 555/2000 superata); accreditamento (requisiti generali
  D.G.R. 1314/2024 confermati dalla 691/2025, che sostituiscono la 1943/2017; disposizioni operative 886/2022;
  2212/2019, 2114/2022, 53/2013, 884/2013, 1604/2015, programmazione 973/2019, 466/2021, 1023/2023, 990/2024;
  determinazioni OTA 10165/2020, 8064/2020, 13713/2021); i **requisiti specifici** per disciplina (23 delibere
  dall'elenco dell'Agenzia sanitaria e sociale regionale); rete ospedaliera (2040/2015); socio-sanitario (564/2000,
  1423/2015, 772/2007, 514/2009, 1638/2024 sospesa dalla 1110/2025, 1076/2026). Estremi e date dalla banca dati
  degli atti della Regione (servizissiir), leggi da Demetra.
- Sorveglianza: raccoglitore `portali` sulle pagine «Normativa regionale» e «Requisiti specifici» dell'Agenzia
  sanitaria e sociale regionale (assr.regione.emilia-romagna.it) e «Autorizzazione e accreditamento sanitario» del
  portale Salute; la pagina della normativa socio-sanitaria con le parole chiave accreditamento, autorizzazione,
  requisiti (esclude le delibere sulla sola remunerazione). Prova del 19/12/2026 dal container con
  `voci_html`/`novita_da`: 17, 27, 5 e 23 atti riconosciuti. BURERT e Demetra con parole chiave dell'accreditamento.
- Nell'elenco regionale `edilizia` la D.G.R. 1943/2017 è ora `abrogato` (sostituita dalla 1314/2024).
- Non raggiungibili dal cloud: le pagine del Ministero della Salute (salute.gov.it risponde 403) e la sezione
  accreditamento di AGENAS (404): non sono tra le pagine sorvegliate, da aggiungere dopo una prova da datitec.

## Censimento del 22/12/2026 (elenchi 2026.12.7)

Richiesta dell'utente: atti nazionali e di tutte le regioni per ogni argomento, categorie nuove `urbanistica` e `fisco`,
controllo della validità fatto da altri, scaricamento, valutazione dei siti da leggere ogni notte.

- **Metodo**: un agente per argomento (più tre per le norme UE di prodotto) e tre per le fonti regionali; poi verificatori
  diversi, divisi per regione, con sei lotti. Vigenza: Normattiva per gli atti con URN, CELLAR per i CELEX, banche dati
  regionali per le leggi. Per delibere e circolari quasi nessuna fonte dichiara la vigenza: etichetta
  `vigenza_non_certificata`. Abrogazioni senza una prova: `da_verificare`.
- **Siti privati**: Reteambiente non si legge con programmi (robots.txt); dalle pagine salvate a mano dall'utente solo gli
  estremi (8.569 riferimenti), poi filtro di pertinenza sui titoli ufficiali e ricerca per data nella Gazzetta Ufficiale; Nextville, Certifico, Bosetti e Gatti e BibLus solo per scoprire
  estremi, mai come indirizzo né nella sorveglianza (un test lo controlla). Da tuttoprevenzioneincendi.it si collegano
  trascrizioni di circolari storiche senza fonte ufficiale, con l'etichetta `trascrizione_non_ufficiale`, sempre da verificare.
- **Regioni deboli**: Bolzano (LexBrowser rifiuta i programmi), Lombardia e Veneto (banche dati dei Consigli chiuse: testi
  originari da bollettino o Gazzetta), Molise, Sicilia, Trento (testo solo con JavaScript).
- **Testi**: `gazzetta.py` (collegamenti ELI `sg` e `s3`), CELLAR con il consolidato (`eurlex.consolidato`),
  `robots.py`, `da_rileggere` (scaglioni di 7 giorni).
- **Sottoargomenti** (0138, `sottoargomenti.py`): regole a parole in `argomenti.yaml`, non classificazione voce per voce,
  perché valga per le fonti che arrivano dopo. Sigle fino a 4 lettere: parola intera. Il sottoargomento dà precedenza,
  non esclude: se i passaggi non bastano si completa con il resto dell'argomento. Un test controlla che ogni
  sottoargomento abbia fonti e che almeno il 75% delle voci ne abbia uno.
- **Sorveglianza**: 293 pagine `portali` (`solo_novita: true` per le nuove) ed `eurlex_novita` (parole chiave = CELEX).

## Atti regionali da Reteambiente (23/12/2026, elenchi 2026.12.8)

- Pagine salvate dall'utente per 19 temi e 17 regioni o province autonome (gli «ultimi aggiornamenti»: al massimo 10 atti a pagina).
  Solo tipo, data e numero; 401 atti nuovi, 564 non trovati, 133 scartati.
- **Dove si cercano gli atti per numero e data**: Veneto `BurvServices/Pubblica/ricerca.aspx` (modulo); Toscana
  `www301…/bancadati/atti/RicercaAttiG.json` (D per i dirigenti; `dataDal`, `dataAl` gg/mm/aaaa, `numero`); Lombardia
  `/bin/seduteportlet?tipo_ricerca=delibere&numero_atto=&id_legislatura=` (11 e 12); Puglia `trasparenza.regione.puglia.it` e Bussola
  normativa; Sardegna `delibere.regione.sardegna.it/archivio?codeDelibera=&year=`; Marche `norme.marche.it/NormeMarche/atto/find.html`;
  Umbria `pubblicitalegale` (modulo JSF, nessun indirizzo per atto); Lazio `sicer…/FrontEnd/RicercaAtto` (idem); Trento
  `delibere.provincia.tn.it` (idem); Friuli Venezia Giulia `asp/delibere/layout2008_2.asp?anno=&num=`; Piemonte indice settimanale del
  Bollettino; Abruzzo `bura.regione.abruzzo.it/cerca?min=&max=`; Basilicata `AD_Elenco_Leggi?Codice=`; leggi di tutte le altre
  nell'archivio annuale della 3a Serie speciale della Gazzetta (`ricercaArchivioCompleto/regioni/<anno>`).
- Marche, Umbria, Friuli Venezia Giulia, Valle d'Aosta e Molise rispondono solo dalla rete italiana.

## Cosa resta

- Provare i quattro raccoglitori su datitec (rete reale) e correggere indirizzi e letture se servono.
- Ricerca nei topic del RAG esterno: lato AURA fatta (server MCP del RAG, 19/12/2026); manca l'API del RAG
  (`progettazione/rag_proposta_api.md`).
- Registro dei requisiti di `common/configurazione_voci.py` per le due schede nuove (es. «Ricerca web» non
  configurata in arancio).
- Normattiva non offre l'indice degli articoli di un atto: l'enumerazione può fermarsi prima di articoli
  isolati dopo lunghe lacune (più di 4 numeri mancanti di fila) e gli allegati senza articoli non si leggono.
- Testo delle regioni (BURERT) e dei siti che pubblicano solo PDF scansionati: senza OCR resta la scheda.
- Server di distribuzione da creare secondo il formato sopra.
- Normativa regionale: elenchi regionali veri dell'Emilia-Romagna (agente degli elenchi) e spostamento delle
  norme regionali dagli elenchi nazionali (coordinatore); provare i quattro raccoglitori regionali su datitec;
  elenchi e fonti delle altre regioni; la regione nel registro dei requisiti di Archivi.
