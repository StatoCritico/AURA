# AURA come server MCP: strumenti, calcoli deterministici e nuove fonti (06/12/2026)

Funzioni **B3**, **B4** e **A3** della relazione «Funzioni di BetterCallClaude Italia utili ad AURA – rev. 2».
Qui si costruiscono il server e i suoi strumenti; **l'uso degli strumenti dentro l'assistente di AURA non fa
parte di questo lavoro** (verrà dopo: gli strumenti sono già funzioni Python riusabili, vedi «Cosa resta»).

Ramo `aura/mcp`. Migrazioni **0087** (`mcp_chiavi`) e **0088** (`mcp_chiamate` e voce «AURA (questo server)» in
Archivi → Server MCP).

## In breve

- `POST /api/v1/mcp` è un server MCP (Model Context Protocol, trasporto *Streamable HTTP*, risposte JSON) dentro
  l'API esistente: stessa autenticazione degli utenti, stessi permessi dei gruppi, stesso database.
- Si entra con una **chiave personale** (`Authorization: Bearer aura_mcp_...`) creata dall'utente (o dall'ADMIN
  per un utente), mostrata una volta sola, salvata come impronta SHA-256, revocabile, con data di ultimo uso.
- Ogni chiamata agisce con i **permessi dell'utente della chiave**: `tools/list` elenca solo gli strumenti delle
  voci che l'utente vede (almeno «Mostra»), `tools/call` di uno strumento non permesso è rifiutata e registrata.
- 14 strumenti di **sola lettura**: libreria normativa (2), patrimonio (2), contratti e atti (2), calcoli (5),
  fonti esterne EUR-Lex e OpenGA (3). Ogni risultato riporta `fonte` e `data_ora`.
- Registro di ogni chiamata (utente, strumento, esito, durata; **niente contenuto**) e **limite per chiave**
  (predefinito 300 chiamate ogni 15 minuti, configurabile).

## Decisioni

### Dentro l'API, senza l'SDK ufficiale

L'SDK `mcp` per Python offre il trasporto Streamable HTTP come applicazione **ASGI** (Starlette, anyio). L'API di
AURA è **Flask (WSGI)** con le viste asincrone eseguite su un ciclo persistente del processo (`api/src/ciclo.py`).
Per usare l'SDK servirebbe un secondo server ASGI accanto a gunicorn o un contenitore separato, con una seconda
copia di autenticazione, permessi e connessioni al database. Il sottoinsieme di protocollo che serve (una POST
JSON-RPC per messaggio, risposta JSON, nessuno stream, nessuna sessione) sta in poche decine di righe
(`common/mcp_server/protocollo.py`), nello stesso stile del client minimo `common/mcp_client.py`. Il test
`test_9_mcp_client_prova` verifica che quel client si colleghi al server e ne elenchi gli strumenti.

Metodi: `initialize` (versioni 2025-11-25, 2025-06-18, 2025-03-26, 2024-11-05; altrimenti si risponde 2025-06-18),
`notifications/*` (HTTP 202 senza corpo), `ping`, `tools/list`, `tools/call`; `resources/list` e
`prompts/list` rispondono elenchi vuoti. Anche più messaggi in un array (vecchie versioni). `GET` e `DELETE`
rispondono 405 (nessuno stream SSE, nessuna sessione da chiudere): il server è **senza sessione**, ogni
richiesta porta la chiave. Gli errori di uno strumento tornano come risultato con `isError: true` (il modello li
vede e li riferisce); quelli di protocollo come errori JSON-RPC. Il testo del risultato (`content[0].text`) è il
JSON del risultato strutturato (`structuredContent`).

### Autenticazione e permessi

- **Chiave personale** `aura_mcp_` + 43 caratteri casuali (256 bit, `secrets.token_urlsafe`). Nel database
  (`mcp_chiavi`) restano l'impronta SHA-256 (indice unico), i primi 14 caratteri per riconoscerla, chi l'ha
  creata, l'ultimo uso (scritto al più una volta al minuto), la revoca (`revocata_il`, `revocata_da`: la riga
  resta). SHA-256 e non un hash lento perché la chiave è casuale e lunga, non una password scelta da una persona.
  Al massimo 10 chiavi attive per utente. Creazione e revoca vanno nell'`AuditLog` (senza il valore).
- **Il cookie e il token di sessione dell'app non valgono** sull'endpoint MCP, e la chiave non vale sul resto
  dell'API: sono due porte diverse.
- La chiave identifica utente ed ente. Se la richiesta arriva dal **dominio di un altro ente**, la chiave non
  vale; da un nome interno non registrato (es. `http://api:8000` dentro Docker Compose) sì, così LibreChat o la
  prova di Archivi possono usare la rete interna.
- Utente disattivato o con la password da cambiare: rifiutato. Ente disattivato: rifiutato.
- **Permessi degli strumenti** come `controlla_voce`: ogni strumento dichiara una o più voci del menu (basta
  «Mostra» su una); il ruolo ADMIN passa sempre; alcuni chiedono anche un ruolo interno o un modulo:

| Strumento | Voci (una basta) | Altro | Regole di visibilità dei dati |
|---|---|---|---|
| `articolo_vigente`, `verifica_riferimento` | `atti.libreria`, `atti.controllo`, `atti.assistente` | modulo redazione | norme manuali solo dell'ente (come `routers/norme.py`) |
| `cerca_sedi`, `sede` | `patrimonio.sedi` | | dati di NocoBase solo per l'ente `NOCOBASE_ENTE` |
| `contratto` | `contratti.contratti` | | come la scheda di Contratti (stessa vista `_vista_contratto`) |
| `atti_del_contratto` | `atti.miei_atti` | ruolo REDATTORE, modulo redazione | **ambito di «I miei atti»** (`ambito_bozze`): Admin e Amministrativi tutti, il RUP i contratti di cui è RUP, gli altri i propri |
| `calcola_termine`, `revisione_prezzi` | `strumenti` | | |
| `energia_fasce`, `converti_gas`, `converti` | `energia`, `strumenti` | | |
| `eurlex_atto`, `eurlex_cerca`, `giustizia_amministrativa_cerca` | `atti.libreria`, `atti.controllo`, `atti.assistente` | | fonte esterna (`openWorldHint`) |

  Con i permessi predefiniti (`PREDEFINITI_VOCI`) tutti i gruppi hanno Strumenti «Usa»: i calcoli sono per tutti,
  anche per Visitatori; il resto segue la matrice dei Gruppi.
- **Protezione dal DNS rebinding** (richiesta dalla specifica): un'intestazione `Origin`, se presente, deve essere
  l'host stesso o una delle `CORS_ORIGINI`; altrimenti 403. Un'intestazione `MCP-Protocol-Version` sconosciuta: 400.

### Registro e limite

- Tabella `mcp_chiamate` (0088): ente, utente, chiave, strumento, esito (`OK`, `ERRORE`, `NEGATO`,
  `NON_RAGGIUNTA`, `LIMITE`), durata in millisecondi, ora. **Nessun argomento, nessun risultato** (possono
  contenere dati personali). Non si usa l'`AuditLog` perché le chiamate sono molte e servono anche al conteggio
  del limite (indice per chiave e ora).
- Limite per chiave: `MCP_LIMITE_CHIAMATE` (300) `tools/call` ogni `MCP_FINESTRA_MINUTI` (15), contati sul
  registro, quindi validi anche con più processi gunicorn. Oltre: **HTTP 429** con `Retry-After` e un errore
  JSON-RPC leggibile. La stretta di mano e `tools/list` non contano (come il limite di BetterCallClaude).
  `MCP_LIMITE_CHIAMATE=0` toglie il limite.
- L'ADMIN vede le ultime 200 chiamate dell'ente con `GET /api/v1/mcp/chiamate` (nessuna pagina dedicata per ora).
- Un registro che non si riesce a scrivere non fa fallire la risposta (si scrive nel log dell'API).

### Configurazione (variabili d'ambiente dell'API)

| Variabile | Predefinito | Uso |
|---|---|---|
| `MCP_SERVER_ATTIVO` | `true` | `false` spegne l'endpoint (404); le chiavi restano |
| `MCP_LIMITE_CHIAMATE` | `300` | chiamate agli strumenti per chiave nella finestra (0 = senza limite) |
| `MCP_FINESTRA_MINUTI` | `15` | ampiezza della finestra del limite |

## API

- `POST /api/v1/mcp` – endpoint MCP (solo chiave personale).
- `GET /api/v1/mcp/chiavi` – le proprie chiavi; `?utente_id=` quelle di un altro utente (solo ADMIN); `?tutte=1`
  tutte quelle dell'ente (solo ADMIN). Mai il valore. Anche `indirizzo` (l'URL da dare ai client) e `attivo`.
- `POST /api/v1/mcp/chiavi` `{nome, utente_id?}` – crea; **la risposta contiene `chiave` una volta sola**.
- `DELETE /api/v1/mcp/chiavi/<id>` – revoca (la propria; l'ADMIN anche quelle degli altri).
- `GET /api/v1/mcp/info` – indirizzo, intestazione, limite e strumenti che l'utente collegato può usare.
- `GET /api/v1/mcp/chiamate` – registro (solo ADMIN).

## Interfaccia

- `frontend/src/lib/ui/mcp/chiavi_mcp.dart`: finestra «Chiavi per strumenti MCP» (`mostraChiaviMcp(context)`):
  spiegazione, indirizzo con «copia», creazione con il nome (la chiave appare una volta sola, con «copia» e
  l'avviso), elenco con inizio, data, ultimo uso, revoca con conferma; per le proprie chiavi anche gli strumenti
  disponibili e il limite. Test: `frontend/src/test/chiavi_mcp_test.dart`.
- **Amministrazione → Utenti**: nuovo pulsante con la chiave accanto a ogni utente (`mostraChiaviMcp(context,
  utente: u)`): l'ADMIN crea e revoca le chiavi di quell'utente (la chiave creata si consegna all'utente).
- **Menu utente: da collegare dal coordinatore** (`home_shell.dart` non è stato toccato). Aggiungere una voce
  «Chiavi per strumenti MCP» (icona `Icons.vpn_key_outlined`), per tutti gli utenti autenticati, che chiama:

  ```dart
  import 'mcp/chiavi_mcp.dart';
  // ...nel menu utente, accanto a «Cambia password» / «Informazioni»:
  onTap: () => mostraChiaviMcp(context),
  ```

## Strumenti

Tutti di sola lettura (`readOnlyHint: true`). Argomenti validati sullo schema dichiarato (tipi, obbligatori,
valori ammessi, limiti; parametri sconosciuti rifiutati).

**Libreria normativa** (`api/src/strumenti_mcp.py`)
- `articolo_vigente(urn | estremi, comma?, lettera?, data?)`: testo dell'articolo vigente alla data dalla libreria
  (`common/libreria.articolo_alla_data`: cache o Normattiva), con URN, citazione, rubrica, intervallo di vigenza,
  avviso e `abrogato: true` se il testo vigente è solo la dicitura di abrogazione, link a Normattiva
  (`/uri-res/N2Ls?<urn>!vig=<data>`), fonte «Normattiva, CC BY 4.0» con l'attribuzione. Gli estremi
  («art. 50, comma 1, lett. b) del d.lgs. 36/2023») si riconoscono come nella verifica degli atti
  (`estrai_riferimenti` + risoluzione degli estremi incompleti). Testo oltre 30.000 caratteri: troncato con avviso.
- `verifica_riferimento(testo, data?)`: `common/verifica.verifica_riferimenti`, la stessa verifica formale di
  Controllo atti (esistenza, vigenza, comma, lettera; norme manuali dell'ente), **senza LLM**. Testo fino a
  5.000 caratteri.
- Come la consultazione nell'app, i due strumenti possono aggiungere alla cache della libreria (tabelle
  `norme_atti`, `norme_articoli_versioni`) i testi scaricati da Normattiva: è l'unica scrittura, ed è la stessa
  che fa la pagina Libreria normativa.

**Patrimonio, contratti, atti**
- `cerca_sedi(testo, comune?)`: sedi valide di NocoBase con il testo in codice, denominazione, indirizzo,
  località o destinazione; filtro per comune; al massimo 25 (con il totale).
- `sede(codice)`: scheda (colonne presenti, senza campi tecnici), comune, padiglioni validi, `chiusa` se la sede
  ha `valido_al` passato.
- `contratto(codice)`: la vista della scheda di Contratti (fase, operatore, importo, CIG, CUP, RUP, codice degli
  appalti, date, padre per gli applicativi).
- `atti_del_contratto(codice)`: bozze collegate al contratto con l'ambito di «I miei atti» e una frase che dice
  quale regola si è applicata; oggetto, modello, fase, data di adozione prevista, autore, ultimo file salvato.

**Calcoli (B4)** – `common/calcoli/`, nessun LLM, test in `common/tests/test_calcoli.py`. Ogni risultato:
`valore`, `formula`, `parametri` (nome, valore, **fonte**), `versione_modello`, `avvertenza` sempre presente
(«Calcolo di supporto: verificare…»), più `dettagli` e `altre_avvertenze`. Ispirati a
`legal-persona-ita_compute_deadlines` di BetterCallClaude Italia (AGPL-3.0): ripresa l'idea (regole fisse,
avvertenza sempre presente, parametri dichiarati), codice scritto da capo.

- `calcola_termine(data_inizio, giorni, tipo='naturali'|'lavorativi', regola_scadenza_festiva=True,
  sabato_lavorativo=False, santo_patrono=None, sospensione_feriale=False)`:
  - giorno iniziale escluso (art. 2963, secondo comma, c.c.; art. 155, primo comma, c.p.c.);
  - naturali: tutti i giorni; con `regola_scadenza_festiva` la scadenza in un giorno non lavorativo va al primo
    giorno lavorativo seguente (art. 2963, terzo comma, c.c.; per il sabato non lavorativo come l'art. 155,
    quinto comma, c.p.c.); lavorativi: si contano solo i giorni lavorativi;
  - festività (`common/calcoli/festivita.py`, versione `festivita-2026.1`): 1/1, 6/1, Pasquetta (Pasqua
    gregoriana), 25/4, 1/5, 2/6, 15/8, 1/11, 8/12, 25/12, 26/12, domeniche; **dal 2026 il 4 ottobre** (legge
    8 ottobre 2025, n. 151); patrono facoltativo «GG/MM»;
  - **sabato non lavorativo per impostazione predefinita** (scelta: gli uffici lavorano dal lunedì al venerdì;
    con `sabato_lavorativo=true` il sabato conta ed è valida la proroga del solo art. 2963 c.c.);
  - sospensione feriale 1-31 agosto (legge 742/1969) **solo** con `sospensione_feriale=true`; nessun'altra regola
    processuale; niente termini a ritroso (giorni da 1 a 3650).
- `revisione_prezzi(importo, indice_base, indice_corrente, tipo='lavori'|'servizi_forniture', soglia?, quota?)`:
  variazione = (corrente − base) / base; se |variazione| > soglia, importo = segno × quota × (|variazione| −
  soglia) × importo, al centesimo (in aumento e in diminuzione). Predefiniti dall'art. 60, comma 2, del D.Lgs.
  36/2023 come modificato dal D.Lgs. 209/2024: **lavori 3% e 90%, servizi e forniture 5% e 80%**, in
  `revisione_prezzi.PREDEFINITI` con la fonte; soglia e quota si cambiano con i parametri (frazione o
  percentuale). Avvertenza fissa: indice e modalità sono nell'Allegato II.2-bis e li sceglie il RUP.
- `energia_fasce(serie, minuti=15, riferimento='inizio', numerazione_ore='1-24', unita='kWh')`: totali, percentuali e
  righe per F1/F2/F3 (delibera ARERA 181/06: F1 lun-ven 8-19; F2 lun-ven 7-8 e 19-23, sabato 7-23; F3 il resto,
  domeniche e festivi). **Convenzione dell'ora** (non c'era codice energetico esistente da cui ricavarla, quindi
  è decisa e dichiarata qui): `data_ora` è l'**inizio** dell'intervallo, in ora locale, come nelle curve
  quartorarie di e-distribuzione (00:00 = 00:00-00:15); con `riferimento='fine'` si sottraggono i minuti
  dell'intervallo; in alternativa `data` + `ora` numerata **1..24** (ora 1 = 00-01, come i dati orari di Terna e
  GME) o 0..23 con `numerazione_ore='0-23'`; un'ora fuori dalla numerazione è un errore, mai un'ora indovinata.
  Ore ripetute (cambio dell'ora legale) si sommano con un avviso. Festivi: quelli del calcolo dei termini, senza
  patrono (avviso: verificare con il calendario ARERA dell'anno, in particolare il 4 ottobre). Fino a 40.000 righe.
- `converti_gas(pcs_kwh_per_smc, smc | kwh, fonte_coefficiente?)` e `converti(valore, coefficiente, unita_da,
  unita_a, fonte_coefficiente?)`: **solo con il coefficiente passato** (nessun potere calorifico o fattore
  predefinito); la fonte del coefficiente è quella dichiarata da chi chiede.

**Fonti esterne (A3)** – `common/fonti_esterne/`, test in `common/tests/test_fonti_esterne.py` con le risposte
registrate il 06/12/2026 in `common/tests/fixture_fonti/`.

- Regole comuni (`rete.py`): GET con la **protezione SSRF** di `common/trasparenza/rete.py` (aggiunto il
  parametro facoltativo `intestazioni` per l'`Accept` delle API JSON), **8 secondi** per tentativo, **un solo
  nuovo tentativo** (errori di rete, tempo scaduto, 5xx, 429; non sui 4xx), poi `FonteNonRaggiunta` → lo
  strumento risponde «Fonte non raggiunta: … Nessun risultato inventato» con esito `NON_RAGGIUNTA`. Un elenco
  vuoto vuol dire che la fonte ha risposto senza risultati.
- `eurlex_atto(celex)` e `eurlex_cerca(testo, tipo?, limite?)`: endpoint SPARQL pubblico di CELLAR
  (`https://publications.europa.eu/webapi/rdf/sparql`, ontologia CDM), come il connettore `eur-lex-ita` di BCC
  (nel clone c'è solo `CONNECTORS.md`, non il sorgente del server: le query sono scritte da capo e provate dal vivo).
  Atto: titolo italiano (`expression_title` con lingua ITA), data, tipo di risorsa, in vigore
  (`resource_legal_in-force`), fine validità (senza il 9999-12-31), ELI, link EUR-Lex. Ricerca: tutte le parole
  (da 3 lettere, senza accenti né parole comuni, al massimo 6) nel titolo italiano con la ricerca a testo pieno
  di Virtuoso (`bif:contains`), tipo facoltativo (regolamento, direttiva, decisione, raccomandazione, sentenza,
  testo_consolidato), dal più recente, al massimo 25. I valori nella query sono controllati (CELEX con soli
  caratteri ammessi, parole di sole lettere e cifre): nessuna iniezione SPARQL. Nota: nei risultati compaiono
  anche le rettifiche (CELEX con «R(..)»), come nei dati di CELLAR.
- `giustizia_amministrativa_cerca(testo, anno?, sede?, limite?)`: catalogo CKAN di OpenGA. **Verificato il
  06/12/2026**: per ogni sede (Consiglio di Stato, CGA, TAR e sezioni staccate: 31 organizzazioni) c'è il dataset
  `<sede>-sentenze` con una risorsa per periodo (es. «2017-2024», «2025», «2026») in CSV, JSON e ODS, caricata
  nel DataStore. Le righe sono i **metadati** dei provvedimenti (sede, sezione, numero del provvedimento e del
  ricorso, date, tipo di udienza e di ricorso, esito, **oggetto del ricorso**): **il testo delle sentenze non
  c'è**. Si fa quindi ciò che l'API permette: `package_show` del dataset e `datastore_search` con `q` (ricerca
  a testo pieno nei campi, in pratica l'oggetto del ricorso) sulla risorsa CSV del periodo (filtro
  `ANNO_PUBBLICAZIONE` se c'è l'anno; senza anno i tre periodi più recenti). Sede: codice o parte del nome
  («bologna», «Consiglio di Stato»); **senza sede: TAR Emilia-Romagna Bologna e Consiglio di Stato** (scelta per
  la Romagna, `SEDI_PREDEFINITE`). Numero «202300432» → «432/2023». Il risultato dice quali risorse ha letto e
  quali non ha raggiunto, con la nota sui soli metadati. Il testo della sentenza si legge sul sito della
  Giustizia amministrativa partendo da sede, numero e anno (nessun link profondo inventato).
- Licenze (in `crediti.dart`): EUR-Lex «riuso consentito con citazione della fonte (Decisione 2011/833/UE)»,
  avviso legale di EUR-Lex; OpenGA **CC BY 4.0**, dichiarata nella pagina «Informazioni» del portale («salvo ove
  diversamente indicato») e nelle risorse (`license_type` = A21_CCBY40 di DCAT-AP_IT; il campo `license_id` dei
  dataset è vuoto).
- **Raggiungibilità**: dall'ambiente di sviluppo entrambe le fonti hanno risposto in circa un secondo (prove del
  06/12/2026). Da datitec non è garantita: vedi le prove sotto.

## Come si collega un client esterno

- **Indirizzo**: `https://<dominio di AURA>/api/v1/mcp` (passa da Caddy/Ingress come il resto di `/api`); dalla
  rete interna di Docker Compose `http://api:8000/api/v1/mcp`. L'indirizzo esatto lo mostra la finestra delle
  chiavi.
- **Intestazione**: `Authorization: Bearer <chiave personale>`.
- **Trasporto**: Streamable HTTP (in alcuni client «HTTP» o «streamable-http»), non SSE.

LibreChat (`librechat.yaml`; con `customUserVars` ogni utente inserisce la propria chiave, da verificare con la
versione di LibreChat in uso):

```yaml
mcpServers:
  aura:
    type: streamable-http
    url: https://<dominio di AURA>/api/v1/mcp
    headers:
      Authorization: "Bearer {{AURA_MCP_CHIAVE}}"
    customUserVars:
      AURA_MCP_CHIAVE:
        title: "Chiave AURA per strumenti MCP"
        description: "Creala in AURA: menu utente → Chiavi per strumenti MCP"
    timeout: 60000
```

Claude Code: `claude mcp add --transport http aura https://<dominio di AURA>/api/v1/mcp --header "Authorization: Bearer aura_mcp_..."`.

Claude Desktop: i connettori remoti personalizzati di Claude chiedono OAuth, che AURA non offre (solo chiavi);
si può provare il ponte `mcp-remote` (`npx mcp-remote https://<dominio>/api/v1/mcp --header "Authorization:
Bearer ${AURA_MCP_CHIAVE}"`) nel file di configurazione dei server locali. Da verificare.

Prova a mano:

```bash
curl -s https://<dominio>/api/v1/mcp -H "Authorization: Bearer $CHIAVE" -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"calcola_termine","arguments":{"data_inizio":"2026-12-07","giorni":30}}}'
```

## Archivi → Server MCP

La 0088 aggiunge (INSERT IGNORE, spenta) la voce **«AURA (questo server)»** con indirizzo
`http://api:8000/api/v1/mcp` e intestazione `Authorization`: incollando nel campo chiave una chiave personale e
premendo «Prova connessione», `common/mcp_client.prova` si collega e mostra gli strumenti che quell'utente può
usare. Serve da prova end-to-end e, più avanti, all'assistente di AURA. Attenzione: gli strumenti visti sono
quelli dell'utente della chiave incollata. (La pagina di Archivi mostra l'icona generica per questa voce.)

## Altri server MCP di AURA: assistente specialistico (18/12/2026)

Oltre all'endpoint dentro l'API, AURA ha un **server MCP separato** per le fonti ufficiali dell'assistente
specialistico: servizio `mcp-specialistica` (contenitore proprio, profilo `mcp`, come normattiva-mcp), stesso
protocollo (`common/mcp_server/protocollo.py`), indirizzo interno `http://mcp-specialistica:8000/mcp`, voce
«Assistente specialistico» in Archivi → Server MCP (migrazione 0112). Strumenti: `elenca_argomenti`,
`elenca_regioni`, `cerca_fonti`, `fonti_argomento`, `testo_fonte`, `bandi_aperti`. Differenze dall'endpoint
dell'API: un ente per server (`SPECIALISTICA_MCP_ENTE`), nessuna chiave personale né permessi dei gruppi (dati di
sola lettura non personali; chiave unica facoltativa `SPECIALISTICA_MCP_CHIAVE`), nessun registro `mcp_chiamate`
(solo il log del servizio), non esposto fuori dalla rete Docker. L'assistente di AURA lo usa per le fonti ufficiali,
con il recupero interno di ripiego. Dettagli: progettazione/aura_specialistica.md, sezione «Server MCP».

Dal 19/12/2026 anche `mcp-siseps` (dati ospedalieri SISEPS: posti letto, giornate di degenza e dimessi
dell'azienda dalla copia locale aggiornata dal worker; voce «Dati ospedalieri SISEPS», migrazioni 0117),
con la stessa impostazione (un ente per server `SISEPS_MCP_ENTE`, chiave facoltativa `SISEPS_MCP_CHIAVE`) e la
parte ASGI comune in `common/mcp_server/asgi.py`. Strumenti: `elenca_strutture`, `posti_letto`,
`giornate_degenza`, `stato_aggiornamento`. Dettagli: progettazione/aura_siseps.md.

Dal 22/12/2026 anche `mcp-anac` (contratti pubblici dell'ente dagli open data di ANAC e confronto con i contratti di
AURA; voce «Contratti pubblici (ANAC)», migrazione 0135), stessa impostazione. Dettagli: progettazione/aura_anac.md.

Dal 23/12/2026 anche `mcp-energia` (archivi dell'energia in sola lettura; voce «Energia», migrazione 0148, disattivata),
stessa impostazione: la legge chi usa l'assistente, anche senza permessi sulla voce Energia (deciso dall'ufficio). Dettagli:
progettazione/aura_energia_collegamenti.md.

Dal 24/12/2026 anche `mcp-istat`: server di terzi [istat_mcp_server](https://github.com/ondata/istat_mcp_server) (onData, MIT), scaricato alla
costruzione (`deploy/mcp/istat-mcp`), voce «ISTAT», migrazione 0200. Indirizzo con la barra finale (`/mcp/`). Lo chiama il worker con
`common/affitti/foi.py`; i suoi strumenti non dichiarano la sola lettura, quindi nell'elenco risultano «scrittura».

## Prove su datitec, passo per passo

1. Aggiornare le immagini e applicare le migrazioni **0087** e **0088** sul database di AURA (non su quello di
   NocoBase): `mysql ... aura < deploy/k8s/sql/0087_mcp_chiavi.sql`, poi 0088. Sono rieseguibili.
2. Riavviare l'API. Facoltativo: `MCP_LIMITE_CHIAMATE`, `MCP_FINESTRA_MINUTI`, `MCP_SERVER_ATTIVO` nel `.env`.
3. Fonti esterne dal contenitore dell'API (stessa rete e stessa protezione SSRF degli strumenti):
   `docker compose exec api python deploy/manutenzione/prova_fonti_mcp.py`. Atteso: tre righe `OK` (EUR-Lex
   atto, EUR-Lex ricerca, OpenGA). Una riga `NO … fonte non raggiunta (…)` dice il motivo:
   - «nessuna risposta entro 8 s» o `ConnectError`: firewall in uscita; chiedere all'IT di aprire
     `publications.europa.eu` e `openga.giustizia-amministrativa.it` (https, 443);
   - «indirizzo non consentito: Connessione a un indirizzo non pubblico»: datitec esce da un **proxy** con
     indirizzo privato (variabili `HTTPS_PROXY`), che la protezione SSRF blocca come per la trasparenza: da
     decidere con l'IT (domanda aperta sotto);
   - `HTTP 4xx/5xx`: la fonte ha cambiato API o è in manutenzione.
4. In AURA (Amministrazione → Utenti, pulsante con la chiave, o il menu utente quando collegato) creare una
   chiave per sé; copiarla.
5. Server MCP: `docker compose exec api python deploy/manutenzione/prova_fonti_mcp.py --url
   http://api:8000/api/v1/mcp --chiave aura_mcp_...` → riga `OK Server MCP … aura 1.0, N strumenti`.
6. Dall'esterno, con `curl` (sopra) su `https://<dominio>/api/v1/mcp`: `tools/list`, poi un `tools/call` per
   gruppo di strumenti: `calcola_termine`, `articolo_vigente` (`{"estremi":"art. 50 d.lgs. 36/2023"}`),
   `cerca_sedi` (`{"testo":"ospedale"}`), `contratto` (un codice reale), `atti_del_contratto`, `eurlex_atto`
   (`{"celex":"32016R0679"}`), `giustizia_amministrativa_cerca` (`{"testo":"appalto","anno":2025}`).
7. Permessi: creare (da ADMIN) una chiave per un utente di Visitatori e verificare che `tools/list` mostri solo i
   cinque calcoli; per un utente del gruppo RUP che `atti_del_contratto` mostri gli atti dei suoi contratti.
8. Archivi → Server MCP → «AURA (questo server)»: incollare la chiave, «Prova connessione».
9. Registro: `GET /api/v1/mcp/chiamate` da ADMIN (dal browser collegato) mostra le chiamate con l'esito; la tabella
   `mcp_chiamate` non contiene argomenti.
10. Revocare la chiave e verificare che `curl` risponda 401.

## Test eseguiti

- `api/tests/test_mcp_api.py` (nuovo, aggiunto alla CI): 9 test – chiavi (una volta sola, impronta, ADMIN per gli
  altri, revoca), protocollo (initialize, notifiche 202, errori, array, Origin, versione, domini), strumenti per
  gruppo (Visitatori solo calcoli, NEGATO registrato), libreria (URN, estremi con comma e lettera, Normattiva non
  raggiunta), patrimonio, contratti, ambito degli atti (RUP 3, tecnico 1, admin 3), calcoli, fonti esterne con
  fixture e fonte muta (due tentativi, NON_RAGGIUNTA), limite (429 al 21° con limite 20), `mcp_client.prova`.
- `common/tests/test_calcoli.py` (16) e `common/tests/test_fonti_esterne.py` (12, con protocollo e chiavi).
- Tutti i test della libreria comune (200), `test_archivi_api`, `test_trasparenza_api`,
  `test_trasparenza_worker` (toccato `common/trasparenza/rete.py`): passano.
- Flutter 3.50.2 installato in /tmp: `flutter analyze` senza errori né avvisi nuovi (solo le info già presenti
  nel progetto), `flutter test` completo: 150 test passano, compreso il nuovo `chiavi_mcp_test.dart`.
- Migrazioni 0087/0088: **non eseguite su MySQL 8** (non disponibile qui): scritte come le esistenti
  (`CREATE TABLE IF NOT EXISTS`, `INSERT IGNORE`), le esegue la CI.

## Cosa resta

- **Uso degli strumenti nell'assistente di AURA** (fuori da questo lavoro): `strumenti_mcp.STRUMENTI` sono
  descrittori con schema e funzione; l'assistente potrà chiamarli direttamente (stessi permessi, senza HTTP) o
  tramite la voce «AURA» di Archivi → Server MCP.
- Voce del menu utente (coordinatore, sopra).
- Pagina per il registro delle chiamate (oggi solo `GET /api/v1/mcp/chiamate`).
- Scadenza facoltativa delle chiavi (oggi valgono fino alla revoca o alla disattivazione dell'utente).
- Pulizia periodica di `mcp_chiamate` (es. oltre 12 mesi) nel giro di manutenzione del worker.
- Altri strumenti possibili: ordini di lavoro di un contratto, catasto di una sede, ricerca nei contratti.

## Domande aperte

1. **Proxy in uscita su datitec?** Se le richieste esterne passano da un proxy con indirizzo privato, la protezione
   SSRF (pensata per la trasparenza) le blocca. Serve una regola comune (es. elenco di proxy fidati) da decidere
   anche per la trasparenza.
2. Il 4 ottobre nelle **fasce ARERA**: la legge lo rende festivo dal 2026, ma il calendario delle fasce
   pubblicato da ARERA va controllato; oggi è incluso, con un avviso nel risultato.
3. **Sabato non lavorativo** come impostazione predefinita di `calcola_termine`: va bene per l'Ufficio tecnico o
   si preferisce il solo codice civile (sabato lavorativo)?
4. Sedi predefinite di OpenGA senza `sede` (TAR Bologna e Consiglio di Stato): aggiungere Parma o altre?
5. Le chiavi create dall'ADMIN per un utente: serve avvisare l'utente (email) alla creazione?

## Per il CHANGELOG

```markdown
## 06/12/2026 – AURA come server MCP: strumenti per i client esterni, calcoli deterministici, EUR-Lex e OpenGA

- **Server MCP dentro l'API** (`POST /api/v1/mcp`, Streamable HTTP con risposte JSON, senza SDK): LibreChat,
  Claude o un altro client MCP usano gli strumenti di AURA con l'intestazione `Authorization: Bearer <chiave>`.
  Ogni chiamata agisce con i permessi dell'utente della chiave: si vedono e si usano solo gli strumenti delle voci
  che il suo gruppo vede (almeno «Mostra»); gli atti seguono l'ambito di «I miei atti».
- **Chiavi personali per strumenti MCP**: create dall'utente o dall'ADMIN (Amministrazione → Utenti, pulsante con
  la chiave), mostrate una volta sola, salvate come impronta SHA-256, revocabili, con l'ultimo uso (migrazione
  0087). Finestra `ui/mcp/chiavi_mcp.dart` con l'indirizzo da dare ai client e gli strumenti disponibili.
- **Registro e limite**: ogni chiamata registrata con utente, strumento, esito e durata, senza contenuto
  (`mcp_chiamate`, migrazione 0088); al massimo 300 chiamate ogni 15 minuti per chiave (`MCP_LIMITE_CHIAMATE`,
  `MCP_FINESTRA_MINUTI`; `MCP_SERVER_ATTIVO` spegne il server). La voce «AURA (questo server)» compare in
  Archivi → Server MCP per la prova di connessione.
- **14 strumenti di sola lettura**, ognuno con fonte e data/ora: articolo vigente alla data e verifica formale dei
  riferimenti (libreria normativa, Normattiva CC BY 4.0, senza IA); cerca sedi e scheda della sede; scheda del
  contratto e atti del contratto; calcoli; EUR-Lex e sentenze OpenGA.
- **Calcoli deterministici** (`common/calcoli/`, senza IA, avvertenza sempre presente, parametri con la fonte):
  scadenza di un termine a giorni naturali o lavorativi (festività nazionali, dal 2026 anche il 4 ottobre,
  patrono facoltativo, sabato lavorativo o no, sospensione feriale solo se chiesta); revisione prezzi dell'art. 60
  del D.Lgs. 36/2023 (lavori 3% e 90%, servizi e forniture 5% e 80%, modificabili); consumi per fasce ARERA F1, F2,
  F3 da serie orarie o quartorarie; conversione del gas e conversioni con il coefficiente passato.
- **Nuove fonti**: EUR-Lex (endpoint SPARQL di CELLAR: atto per CELEX e ricerca nei titoli in italiano) e OpenGA
  (metadati delle sentenze di TAR e Consiglio di Stato: oggetto del ricorso, esito, numeri, date; il testo delle
  sentenze non è negli open data). Richieste con la protezione SSRF, 8 secondi, un solo nuovo tentativo, «fonte
  non raggiunta» dichiarata. Prova da datitec: `deploy/manutenzione/prova_fonti_mcp.py`.
```

## Per il README

- **Variabili** dell'API: `MCP_SERVER_ATTIVO` (predefinito `true`), `MCP_LIMITE_CHIAMATE` (300),
  `MCP_FINESTRA_MINUTI` (15).
- **Crediti** (tabella): «EUR-Lex (CELLAR) – Ufficio delle pubblicazioni dell'UE – riuso consentito con citazione
  della fonte (Decisione 2011/833/UE) – strumenti MCP eurlex_atto ed eurlex_cerca»; «OpenGA – Giustizia
  amministrativa – CC BY 4.0 – metadati delle sentenze, strumento MCP giustizia_amministrativa_cerca». BetterCallClaude
  Italia (AGPL-3.0) come ispirazione dei calcoli con avvertenza e delle fonti EUR-Lex/OpenGA: nessun codice copiato,
  quindi nessuna voce in `crediti.dart`; il coordinatore valuti se citarlo comunque nel README.
- **Server MCP di AURA**: rimando a `progettazione/aura_mcp.md`, sezione «Come si collega un client esterno».
