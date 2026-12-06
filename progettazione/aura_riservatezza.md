# AURA – Riservatezza dei contenuti (C2, C3, C1, C8, C4)

Area «riservatezza», ramo `aura/riservatezza`, 06/12/2026. Funzioni dalla relazione «Funzioni di
BetterCallClaude Italia utili ad AURA – rev. 2»: C2 riconoscitore deterministico dei dati sensibili,
C3 livello di riservatezza e scelta del modello, C1 controllo delle uscite verso destinazioni
esterne, C8 registro delle uscite. La logica delle modalità e dei «discriminanti» è ripresa
dall'hook `scripts/privacy-check.js` di BetterCallClaude Italia (AGPL-3.0, Federico Cesconi), con
pattern riscritti per i testi di un'azienda sanitaria.

## Cosa fa, in breve

```
testo ──► rileva() ──► livello (PUBBLICO / INTERNO / RISERVATO)
                         │
   modello (crea_llm) ◄──┤ RISERVATO → solo modello interno
                         │ INTERNO / PUBBLICO → esterno solo se consenti_uscita() lo consente
                         ▼
   consenti_uscita(destinazione, contenuto) ──► consenti | chiedi | blocca  ──► registro (mai il contenuto)
                         │ consenti verso il modello esterno
                         ▼
   C4: pseudonimizza() ──► modello esterno (solo segnaposto) ──► ripristina() ──► chiamante
```

## C2 – Riconoscitore (`common/riservatezza/rilevatore.py`)

API stabile (usata anche dalla pseudonimizzazione C4):

- `rileva(testo, *, numeri_lunghi=False) -> list[Rilevamento]`: `categoria`, `forza` (`forte` |
  `debole`), `testo`, `inizio`, `fine`; ordinati, senza sovrapposizioni (vince il forte, poi il più lungo);
- `oscura(testo, *, segnaposto=None, numeri_lunghi=False, solo_forti=False) -> str`: `[CATEGORIA]`
  al posto dei dati forti e deboli;
- `cf_valido`, `iban_valido`, `piva_valida`, `categorie(rilevamenti)`.

| Categoria | Forza | Regola |
|---|---|---|
| `CODICE_FISCALE` | forte se il carattere di controllo è giusto, altrimenti debole | 16 caratteri persona fisica, con omocodia (cifre sostituite da L-V) |
| `IBAN` | forte se il controllo modulo 97 è giusto; debole la forma italiana sbagliata o con «IBAN» vicino | IT/SM anche a gruppi di 4, altri paesi compatti |
| `MARCATURA_RISERVATO` | forte: «strettamente riservato», «riservatissimo», «non divulgare», «segreto d'ufficio», «ad/per uso interno», «documento/nota/comunicazione riservata»; debole: «riservato», «confidenziale», «uso interno» solo con un discriminante (un'altra marcatura o parole come documento, trasmissione, destinatari, divulgazione vicine) | «Il parcheggio è riservato ai disabili» non conta |
| `POD` | debole | `IT\d{3}E\d{7,8}[A-Z]?` |
| `PDR` | debole | 14 cifre solo con «PDR» o «punto di riconsegna» nei 40 caratteri prima |
| `PARTITA_IVA` | debole | 11 cifre (anche `IT`) con la cifra di controllo giusta e «P.IVA / partita IVA / C.F. / codice fiscale / VAT» nei 40 caratteri prima |
| `EMAIL` | debole | indirizzo email |
| `TELEFONO` | debole | con +39/0039, oppure con «tel., telefono, cell., fax, recapito» prima (fissi 0…, cellulari 3…) |
| `SALUTE` | debole | termini clinici (diagnosi, ricovero, patologia, referto, terapia, invalidità, L. 104…) solo se nella stessa frase c'è una persona (titolo o ruolo + nome con la maiuscola, «Nome Cognome, nato a») o un codice fiscale |

Scelte: sono **forti** solo i dati che da soli dicono «questo testo è riservato» (persona
identificata con CF o IBAN, marcatura esplicita). Email, telefoni, POD, PDR e partite IVA sono
**deboli**: nell'ufficio tecnico compaiono di continuo (contatti istituzionali, utenze delle sedi,
operatori economici) e con il forte bloccherebbero quasi ogni testo in modalità bilanciata. I dati
sanitari sono deboli come chiesto, ma solo vicino a una persona («diagnosi energetica» non conta).

`common/registro_ricerche.oscura` ora usa il riconoscitore comune (`segnaposto="[omissis]"`,
`numeri_lunghi=True` per oscurare per prudenza anche gli altri numeri lunghi): uscita identica a
prima, test invariati.

**Limiti.** Le espressioni regolari non trovano tutto: nomi senza titolo, indirizzi, date di nascita,
dati scritti in modi insoliti («RSS MRA…» con spazi), scansioni senza testo. Possono anche sbagliare
nell'altro senso (un numero di 14 cifre dopo «PDR» in un altro contesto). Il riconoscitore riduce il
rischio, non sostituisce la valutazione di chi tratta i dati. La pseudonimizzazione (sostituire i
dati con segnaposto reversibili prima dell'invio e rimetterli nella risposta) è il compito separato
**C4** (sotto), che usa `rileva`.

## C3 – Livelli e scelta del modello (`common/riservatezza/instradamento.py`, `common/llm.crea_llm`)

Livelli: `PUBBLICO`, `INTERNO`, `RISERVATO`. `livello(testo, dichiarato=None)`: il livello
dichiarato se c'è, altrimenti dal rilevatore (forte → RISERVATO, debole → INTERNO, niente → PUBBLICO).
Il livello si dichiara con `with con_livello(RISERVATO): ...` (o `usa_contesto(livello=...)`).

Configurazione (`common/config.py`, `.env`):

- modello attuale `LLM_*`: **interno** se `LLM_PROVIDER` non è in `PROVIDER_ESTERNI` (openai,
  gemini, anthropic);
- modello esterno facoltativo `LLM_ESTERNO_PROVIDER / _MODEL / _BASE_URL / _API_KEY` (openai,
  gemini, anthropic o openai_compatibile di un fornitore esterno); richiede un `LLM_PROVIDER` interno.

`crea_llm(settings)`:

- **nessun modello esterno** (LLM_PROVIDER interno, LLM_ESTERNO_* vuoto): restituisce il client di
  sempre → nessuna differenza nei flussi esistenti (verifica, coerenza, dati personali, assistente,
  trasparenza, relazioni, anticorruzione). È il caso di datitec;
- **interno + esterno**: `ClientInstradato(interno, esterno)`; a ogni chiamata (`_chiama`, quindi
  tutti i metodi: valuta, scrivi, elabora, conversa, dati_json…) guarda il contenuto dei messaggi
  (non il prompt di sistema, che è un modello fisso di AURA) e sceglie: RISERVATO → interno;
  INTERNO e PUBBLICO → esterno solo se `consenti_uscita` dice `consenti`, altrimenti interno (in
  quel caso nulla esce e il registro non ha righe). Quando l'esterno è ammesso si usa l'esterno
  (lo scopo di configurarlo);
- **solo modello esterno** (LLM_PROVIDER esterno, come nell'esempio Docker con Gemini):
  `ClientInstradato(None, esterno)`: RISERVATO → errore chiaro `UscitaBloccata` (sottoclasse di
  `LlmError`: le API rispondono 502 con il messaggio), mai invio; il resto passa da C1. **Questo è un
  cambiamento per le installazioni con un solo modello esterno**: gli atti con codici fiscali o IBAN
  validi non vanno più al modello (vedi «Domande aperte»).

`llm.modello` del client instradato è il modello dell'ultima richiesta del task (così
`modello_llm` dei lavori resta giusto); `llm.provider` è quello del modello interno se c'è. Nessun
chiamante è stato riscritto; l'assistente non è stato toccato (il suo indicatore «LLM esterno»
guarda ancora il provider principale: da rivedere nel suo aggiornamento dedicato).

## C1 – Controllo delle uscite (`common/riservatezza/uscite.py`)

`consenti_uscita(destinazione, contenuto, *, ente=None, contesto=None, sessione=None, livello=None,
confermato=False, alternativa_interna=False) -> Decisione(esito, motivo, rilevamenti)` (asincrona;
`richiedi_uscita` solleva `UscitaNegata`). `contenuto` può essere testo, dizionario o elenco: si
guardano tutte le stringhe (come `walkStrings` di BCC).

Modalità dell'ente (Amministrazione → Riservatezza, tabella `riservatezza_enti`; senza scelta vale
`RISERVATEZZA_MODALITA`, predefinita `bilanciata`):

| Modalità | Forte | Debole |
|---|---|---|
| `rigida` | blocca | blocca |
| `bilanciata` | blocca | chiedi |
| `aperta` | blocca solo marcature, codici fiscali e IBAN (anche deboli) | consenti |

- Un contenuto di livello RISERVATO (dichiarato o ricavato) non esce in nessuna modalità.
- Nei lavori del worker «chiedi» = **blocca** con motivo leggibile («serve la conferma di una
  persona, che nei lavori automatici non c'è»). Il worker si dichiara con `configura(lavoro=True)`.
- `confermato=True` trasforma un «chiedi» in consentito (registrato come `confermato`). Oggi
  nessuna pagina lo usa: le conferme dall'interfaccia arriveranno con l'aggiornamento dell'assistente.
- **Fail-closed**: qualunque errore del controllo (database, configurazione…) → `blocca`.
- **Solo più rigida**: come il file `.privacy-mode` di BCC, un contesto (`ContestoUscita.modalita`)
  può alzare la modalità dell'ente, mai abbassarla (`piu_rigida`). La modalità la cambia solo ADMIN,
  con la riga nell'audit (`audit_log`, entità `riservatezza`, azione `MODALITA`).
- **Destinazioni interne sempre consentite e non registrate**: nomi senza punto (servizi della rete
  Docker), localhost, indirizzi privati/loopback, host in `RISERVATEZZA_HOST_INTERNI` (nomi esatti o
  `.dominio`) e l'host di `LLM_BASE_URL` se il modello principale è interno (il gateway LiteLLM).
  `Destinazione(interna=True/False)` decide esplicitamente (modello esterno, server MCP marcati).
- Contesto: l'API imposta ente e utente dopo l'autenticazione (`deps.utente_corrente` →
  `imposta_contesto`); il worker imposta ente e flusso per ogni lavoro (verifica, trasparenza,
  assistente, strumenti) con `usa_contesto`; senza ente vale la modalità predefinita.

Dove è chiamato oggi:

1. invio al modello esterno (C3, `ClientInstradato`);
2. server MCP **esterni**: prova della connessione (Archivi → Server MCP, nessun testo
   dell'utente ma l'uscita si registra) e richieste a Zornade del worker (Popola da banche dati →
   catasto: comune, fogli, particella);
3. modello di embedding **esterno** (`common/embedding.py`): le domande scritte dall'utente nella
   ricerca per significato; se negato, la ricerca resta per parole (comportamento già previsto per
   gli errori dell'embedding). L'indicizzazione del catalogo (processi, procedimenti) non è
   controllata: non è testo scritto dall'utente.

Server MCP: nuova colonna `server_mcp.esterno` (0084): predefinito **esterno** anche per i server
nuovi; **interno** `normattiva` quando punta al contenitore `mcp-normattiva-adellorto` (se si passa
all'indirizzo pubblico dell'autore va rimesso «Esterno»). Scelta nella pagina Archivi → Server MCP
(pulsante Interno/Esterno, solo amministratore come le altre modifiche dei server).

## C8 – Registro delle uscite (`riservatezza_uscite`, 0083)

Una riga per ogni uscita esterna consentita, ogni blocco, ogni «chiedi» e ogni conferma: data, ente,
utente (vuoto nei lavori), tipo (LLM, MCP, HTTP), destinazione (nome e host: **mai** percorso e
parametri dell'indirizzo), contesto (verifica, assistente, ricerca, popola catasto…), livello,
modalità, categorie dei dati rilevati, esito, motivo. **Mai il contenuto** né i dati trovati: il motivo
è scritto da AURA con i soli nomi delle categorie. Il worker cancella le righe più vecchie di
`RISERVATEZZA_CONSERVAZIONE_MESI` (predefinito 12) nel giro orario di pulizia (come le ricerche).

## C4 – Pseudonimizzazione reversibile (`common/riservatezza/pseudonimi.py`)

Ramo `aura/pseudonimi` (dall'integrazione del 06/12/2026). Quando un testo va al modello esterno,
i dati personali partono sostituiti da **segnaposto** e la risposta torna al chiamante con i valori veri.

API:

- `pseudonimizza(testo, *, rilevamenti_extra=None, tabella=None) -> (testo_pseudonimo, Tabella)`;
- `ripristina(testo, tabella) -> str`; `segnaposto_sconosciuti(testo, tabella) -> list[str]`;
- `ripristina_risposta(testo, tabella, json_atteso=False) -> (testo, sconosciuti)` e
  `ripristina_valori(dato_json, tabella)` per le risposte con schema;
- `con_nomi_noti([...])` (nomi da pseudonimizzare negli invii fatti dentro il blocco) e
  `raccogli_avvisi()` (avvisi del ripristino delle risposte JSON);
- `pseudonimi_ente(ente_id)` (in `uscite.py`): attiva o no per l'ente.

**Segnaposto.** `[CATEGORIA_NN]`, numerati per categoria nell'ordine del testo: `[PERSONA_01]`,
`[CODICE_FISCALE_01]`, `[IBAN_01]`, `[EMAIL_01]`, `[TELEFONO_01]`, `[POD_01]`, `[PDR_01]`,
`[PARTITA_IVA_01]`, e dal modello interno `[INDIRIZZO_01]`, `[DATA_NASCITA_01]`, `[DOCUMENTO_01]`.
Stesso valore → stesso segnaposto anche con maiuscole e spazi diversi (codici senza spazi, punti e
trattini; telefoni senza +39; nomi senza spazi doppi); ogni ripetizione di un valore trovato diventa
lo stesso segnaposto anche dove il riconoscitore da solo non l'avrebbe visto (un telefono ripetuto
senza «tel.»). In ripristino vale la prima forma incontrata del valore.

**Cosa si sostituisce.** I rilevamenti di `rileva()` che riguardano una persona o un'utenza (codici
fiscali, IBAN, email, telefoni, POD, PDR, partite IVA); **non** le marcature «riservato» né i termini
sanitari (non identificano nessuno e servono al modello per capire il testo: si nasconde la persona,
non la diagnosi). Poi i nomi preceduti da un titolo (sig., sig.ra, dott., dott.ssa, dr., prof., ing.,
avv., arch., geom., il/la sottoscritto/a) o seguiti da «nato/a a/il»; i ruoli generici (dipendente,
utente…) sono esclusi perché seguiti spesso da parole maiuscole che non sono nomi. Infine i dati in
più (`rilevamenti_extra`): stringhe (nomi), coppie `(categoria, valore)` o oggetti con `categoria` e
`testo` (`DatoPersonale` di `dati_personali`); `NOME` diventa `PERSONA`; le categorie che sono frasi
(SALUTE, CONDIZIONE_ECONOMICA…) e i valori di meno di 3 caratteri si ignorano.

**Testo intatto.** Sovrapposizioni: vince l'intervallo più lungo (un nome dentro un'email resta
email), mai pezzi spezzati; i nomi si cercano a parola intera («Rossi» non tocca «Rossini»). I
segnaposto che compaiono **già** nel testo originale (un modello di lettera con `[PERSONA_01]`)
restano com'erano, la numerazione li salta e non sono contati come inventati.

**Ripristino e controllo.** Si accettano le piccole alterazioni dei modelli (`[ PERSONA_1 ]`,
`PERSONA_01` senza parentesi). I segnaposto tra parentesi che non sono nella tabella (inventati, o
con un numero che non esiste) restano visibili e si segnalano: nel **testo libero** (scrivi, elabora,
conversa) con una nota in fondo «[Nota di AURA: … segnaposto che non corrispondono a dati del testo
inviato ([PERSONA_04]) …]»; nelle **risposte JSON con schema** (valuta, dati_json…) la nota non si
può aggiungere senza rompere lo schema: si ripristina dentro i valori di testo (e si riscrive il
JSON, così un valore con virgolette non rompe la sintassi), il segnaposto resta nel valore e l'avviso
va nel log (solo i nomi dei segnaposto) e in `raccogli_avvisi()` per chi lo vuole mostrare. Scelta la
via meno invasiva: nessun chiamante è stato cambiato. I segnaposto «mancanti» (dati del testo che la
risposta non cita) sono normali e non si segnalano.

**La tabella resta in memoria.** Vive per una sola chiamata `_chiama` (una richiesta al modello):
non si salva, non si scrive nei log (`repr` mostra solo il numero dei valori, nel log vanno solo i
conteggi per categoria), non si invia, non si serializza (pickle solleva un errore). Il registro
delle uscite riceve solo «testo pseudonimizzato prima dell'invio» nel motivo.

### Dove agisce: `ClientInstradato` (C3)

1. La decisione (livello e `consenti_uscita`) si prende **sempre sul testo originale**: la
   pseudonimizzazione non fa uscire nulla che prima restava dentro. RISERVATO resta solo sul modello
   interno, come prima.
2. Se il testo va al modello esterno e la pseudonimizzazione è attiva per l'ente: tutti i messaggi
   (anche quelli di una conversazione e il tentativo di correzione del JSON) con **una** tabella;
   al prompt di sistema si applica la stessa sostituzione e si aggiunge la nota
   `common/prompt/pseudonimi_sistema.md` («riporta i segnaposto così come sono, non indovinare i
   valori»), solo se qualcosa è stato sostituito. Testi senza dati: invio identico a prima.
3. Si pseudonimizza ogni invio al modello esterno, non solo quelli INTERNO: un testo PUBBLICO non ha
   rilevamenti, ma può avere un nome con titolo.
4. Con `RISERVATEZZA_PSEUDONIMI_MODELLO=true`, per i testi di livello INTERNO, prima si chiedono i
   dati personali al **modello interno** (`dati_personali.trova_dati_personali`, una chiamata in
   più); se non risponde, o non c'è (solo modello esterno), si va avanti con il solo riconoscitore e
   nel log resta l'avviso (senza dati). Predefinito **spento** (raddoppia i tempi di ogni invio).

Quando conta, oggi: in modalità **aperta** (i contenuti INTERNI escono) e per i testi PUBBLICI con
nomi; in modalità bilanciata i contenuti con dati deboli vanno al modello interno (o, con il solo
modello esterno, si bloccano), quindi lì la pseudonimizzazione si vedrà quando arriveranno le
conferme dall'interfaccia (`confermato=True`). Vedi «Domande aperte».

Impostazioni: `RISERVATEZZA_PSEUDONIMI` (predefinita `true`) per gli enti che non hanno scelto;
scelta dell'ente in Amministrazione → Riservatezza (`riservatezza_enti.pseudonimi`, 0092: vuoto =
predefinita), solo ADMIN, audit `PSEUDONIMI`. Senza modello esterno nulla cambia (verificato con i
test esistenti: `crea_llm` restituisce il client di sempre).

### GDPR e limiti

- I dati pseudonimizzati **restano dati personali** (GDPR, art. 4, punto 5, e considerando 26): chi
  ha la tabella può tornare alla persona, e il contesto del testo può bastare a riconoscerla. La
  misura **riduce il rischio** (minimizzazione, art. 25 e 32) ma **non cambia la base giuridica**
  del trattamento né gli obblighi verso il fornitore del modello esterno (nomina a responsabile,
  trasferimenti fuori UE, valutazione d'impatto se serve).
- Nomi: senza il modello interno si trovano solo con un titolo o con «nato a»; il cognome da solo
  dopo il nome completo prende un segnaposto diverso (o nessuno); soprannomi, iniziali, nomi in
  maiuscolo senza titolo, indirizzi e date di nascita restano in chiaro. Il modello interno trova
  molto di più, ma può sbagliare e segue la regola del prompt dei dati personali (non segnala i
  funzionari nell'esercizio delle funzioni: i loro nomi vanno in chiaro).
- Dati indiretti (un ruolo unico, «il direttore del presidio di X», un episodio riconoscibile) non
  si pseudonimizzano.

## Interfaccia e API

- Amministrazione → **Riservatezza** (`frontend/src/lib/ui/admin/riservatezza.dart`, voce
  `amministrazione.riservatezza` in `VOCI_MENU` e `vociMenu`): modalità (tre scelte con la
  spiegazione; conferma, con un avviso se diventa meno rigida), stato dei modelli interno/esterno in
  sola lettura, prova del riconoscitore su un testo (nulla si salva), ultime righe del registro con
  filtri per esito, tipo di destinazione e periodo. Crediti a BetterCallClaude Italia in fondo.
  C4: sezione «Pseudonimizzazione verso il modello esterno» (interruttore, solo l'amministratore, con
  conferma quando si spegne; «Torna all'impostazione predefinita»; avviso se non c'è un modello
  esterno; nota sul GDPR e sui limiti dei nomi) e pulsante **Pseudonimizza** nella prova accanto a
  «Prova», con un campo facoltativo per i nomi noti: mostra il testo come lo riceverebbe il modello
  esterno e i segnaposto con i valori (nulla si salva, nulla si invia, il modello interno qui non si
  chiama).
- API `api/src/routers/riservatezza.py` (`/api/v1/riservatezza`): `GET ""` stato (con `pseudonimi`:
  attiva, scelta_dall_ente, predefinita, con_modello, con_effetto), `PUT /modalita` e `PUT /pseudonimi`
  `{"attiva": true|false|null}` (solo ADMIN, audit), `GET /uscite?esito=&tipo=&giorni=&limite=`,
  `POST /prova`, `POST /prova-pseudonimi` `{"testo", "nomi": []}`. Letture: ADMIN o
  permesso «Mostra» sulla scheda. Le righe della matrice dei gruppi per la nuova scheda le crea
  l'API (`assicura_gruppi`): per i gruppi diversi da Admin nasce «Inattivo» come le altre schede
  di Amministrazione.
- Archivi → Server MCP: scelta Interno/Esterno per ogni server (`esterno` in GET/POST/PUT
  `/api/v1/archivi/mcp`).

## Migrazioni

- `0082_riservatezza.sql`: `riservatezza_enti` (modalità per ente).
- `0083_registro_uscite.sql`: `riservatezza_uscite`.
- `0084_server_mcp_esterno.sql`: `server_mcp.esterno` (rieseguibile, `information_schema`) e
  normattiva interno.
- `0092_riservatezza_pseudonimi.sql` (C4): colonna `riservatezza_enti.pseudonimi` (NULL = predefinita)
  e `modalita` facoltativa (NULL = `RISERVATEZZA_MODALITA`), così scegliere solo la pseudonimizzazione
  non fissa la modalità. Nessuna tabella nuova. Provata su MariaDB 10.11 dopo tutte le precedenti e
  rilanciata due volte.

Provate in questo ambiente su MariaDB 10.11 (non c'era un MySQL 8): tutte le migrazioni 0001-0084 in
ordine, poi 0082-0084 una seconda volta (rieseguibili). Scritte come le esistenti (CREATE TABLE IF NOT
EXISTS, ALTER condizionato con PREPARE); su MySQL 8 le verifica la CI.

## Test

- `common/tests/test_riservatezza.py` (20 test): pattern e falsi positivi, oscura, registro delle
  ricerche invariato, livelli, modalità solo più rigide, decisioni per modalità e per i lavori,
  destinazioni interne, registro senza contenuto, fail-closed, pulizia, scelta del modello
  (riservato solo all'interno, livello dichiarato, solo esterno → errore), `crea_llm` senza esterno =
  client di sempre.
- `api/tests/test_riservatezza_api.py`: permessi (scheda per leggere, solo ADMIN per cambiare),
  audit, registro filtrato per ente, prova, server MCP interno/esterno e registro della prova.
- `frontend/src/test/riservatezza_test.dart`, `server_mcp_test.dart` (scelta Interno/Esterno).
  `home_shell_test.dart`: con la scheda in più la barra di Amministrazione a 1366 px passa alle sole
  icone (comportamento previsto di `BarraSchede`): il test ora cerca l'icona di «Profilo dell'ente».
- `common/tests/test_gruppi_voci.py`: la 0080 (già distribuita) non ha la nuova scheda, le cui righe le
  crea l'API: il confronto la esclude (`dopo_0080`).
- `api/tests/test_riservatezza_api.py` non è nell'elenco di `.github/workflows/ci.yml` (come altri test
  AURA): da aggiungere se il coordinatore lo ritiene.
- Nessun dato vero: codici fiscali costruiti con dati inventati e controllo calcolato, IBAN
  d'esempio delle guide bancarie, partite IVA generate.

- C4: `common/tests/test_pseudonimi.py` (17 test): segnaposto coerenti e stabili, testi puliti,
  sovrapposizioni, segnaposto già presenti, dati in più, ripristino tollerante e inventati, JSON con
  virgolette, tabella non mostrata né serializzabile; con modelli finti: l'esterno riceve solo
  segnaposto e la risposta torna con i valori veri, conversazione e JSON con avviso, nota nel testo
  libero, RISERVATO e PUBBLICO come prima, interruttore per ente e predefinito, nomi dal modello
  interno e nomi noti, modello interno che non risponde, solo modello esterno, impostazioni.
  `api/tests/test_riservatezza_api.py`: interruttore (solo ADMIN, audit, ritorno alla predefinita,
  modalità non fissata) e prova senza righe nel registro. `frontend/src/test/riservatezza_test.dart`:
  interruttore con conferma, ritorno alla predefinita, prova con i nomi.

## Cosa resta

- **Conferma dall'interfaccia** dei «chiedi» (es. nell'assistente: «Il testo contiene un'email:
  inviarlo al modello esterno?») con `confermato=True`: arriverà con l'aggiornamento dell'assistente.
- C4: mostrare all'utente gli avvisi delle risposte JSON (`raccogli_avvisi()`) nelle pagine che le
  usano (verifica, trasparenza); `con_nomi_noti` dai flussi che conoscono le parti (RUP, operatori).
- Controllo delle altre uscite HTTP con testo dell'utente: RAG dell'ente (`common/rag.py`, usato
  dall'assistente: non toccato per non cambiarne la logica), servizio visure (dati catastali),
  Normattiva (solo riferimenti normativi). Basta `richiedi_uscita(Destinazione(...), testo)` prima della chiamata.
- Riconoscimento dei nomi di persona senza titolo (serve un modello o un elenco di nomi).
- Indicatore «LLM esterno» dell'assistente da allineare al client instradato.

## Domande aperte

1. Installazioni con **solo un modello esterno** (es. Docker con Gemini): ora i contenuti con dati
   forti (codici fiscali o IBAN validi, marcature) non vanno al modello e la funzione dà errore
   (es. una verifica di un atto con un codice fiscale). È quanto chiesto («mai invio»), ma cambia il
   comportamento di quelle installazioni: confermare, o prevedere un modello interno anche lì.
2. Forza di email, telefoni, POD/PDR e partite IVA: scelti **deboli** (vedi sopra). Se l'ufficio
   preferisce trattarli come forti basta cambiarli in `rilevatore.py`.
3. Con interno + esterno, il contenuto PUBBLICO va **sempre** all'esterno quando consentito: serve
   un'impostazione per preferire comunque l'interno (costi, prestazioni)?
4. Marcare `normattiva` interno solo se l'indirizzo è il contenitore: va bene, o va sempre esterno
   finché l'amministratore non decide?
5. C4: la decisione resta sul testo originale. Si vuole che in modalità **bilanciata** un testo con
   soli dati deboli possa uscire **se pseudonimizzato** (oggi va al modello interno)? Sarebbe una
   modalità in più, da decidere con il responsabile della protezione dei dati.
6. C4: `RISERVATEZZA_PSEUDONIMI_MODELLO` è spento per non raddoppiare i tempi: accenderlo su datitec
   quando ci sarà un modello esterno?
7. C4: `modificata_da` di `riservatezza_enti` è unico per modalità e pseudonimizzazione (la pagina
   mostra «Scelta da … il …» anche dopo un cambio della sola pseudonimizzazione); la cronologia
   completa è nell'audit.

## Per il CHANGELOG

## 06/12/2026 – Riservatezza: dati sensibili, scelta del modello, controllo e registro delle uscite

- **Riconoscitore dei dati sensibili** (`common/riservatezza`): `rileva(testo)` trova codici fiscali (con
  omocodia e carattere di controllo), IBAN (modulo 97), POD, PDR e partite IVA (solo con la parola che li
  annuncia), email, telefoni, marcature «riservato / uso interno / non divulgare / strettamente riservato» e
  dati sanitari vicino a un nome o a un codice fiscale, ciascuno forte o debole; `oscura(testo)` li sostituisce
  con `[CATEGORIA]`. Il registro delle ricerche lo usa (stesso risultato di prima).
- **Livello di riservatezza e scelta del modello**: livelli PUBBLICO, INTERNO, RISERVATO; nuovo modello esterno
  facoltativo `LLM_ESTERNO_PROVIDER/MODEL/BASE_URL/API_KEY` accanto a quello interno: i contenuti riservati vanno
  solo al modello interno, gli altri all'esterno se il controllo delle uscite lo consente. Con un solo modello
  esterno i contenuti riservati non vengono inviati (errore chiaro). Senza modello esterno nulla cambia.
- **Controllo delle uscite verso l'esterno** (`consenti_uscita`): modalità dell'ente rigida, bilanciata
  (predefinita) o aperta; nei lavori automatici «chiedi» blocca; errore del controllo = blocco; destinazioni
  interne sempre consentite (`RISERVATEZZA_HOST_INTERNI`, gateway del modello interno, rete Docker). Si applica
  al modello esterno, ai server MCP esterni (prova e catasto di Zornade) e all'embedding esterno della ricerca.
- **Registro delle uscite** (mai il contenuto): data, ente, utente, destinazione, categorie, esito, motivo;
  pulizia dopo `RISERVATEZZA_CONSERVAZIONE_MESI` (12).
- **Amministrazione → Riservatezza**: modalità (solo l'amministratore, registrata nell'audit), stato dei
  modelli, prova del riconoscitore, ultime righe del registro con filtri. **Archivi → Server MCP**: scelta
  Interno/Esterno di ogni server (nuovi: esterni).
- Migrazioni `0082_riservatezza.sql`, `0083_registro_uscite.sql`, `0084_server_mcp_esterno.sql`. Nuove variabili
  in `deploy/docker/.env.example` e `deploy/datitec/env.datitec.esempio`. Crediti: BetterCallClaude Italia
  (Federico Cesconi, AGPL-3.0) per la logica di `privacy-check.js`.

## Per il README

- Tabella Crediti: **BetterCallClaude Italia** – Federico Cesconi – AGPL-3.0 –
  https://github.com/fedec65/bettercallclaude_italia – logica del controllo delle uscite (modalità,
  discriminanti) ripresa da `scripts/privacy-check.js`.
- Configurazione: `LLM_ESTERNO_*`, `RISERVATEZZA_MODALITA`, `RISERVATEZZA_HOST_INTERNI`,
  `RISERVATEZZA_CONSERVAZIONE_MESI` (vedi sopra).

## Per il CHANGELOG (C4)

## 06/12/2026 – Riservatezza: pseudonimizzazione verso il modello esterno

- **Pseudonimizzazione reversibile** (`common/riservatezza/pseudonimi.py`): prima dell'invio al modello esterno
  codici fiscali, IBAN, email, telefoni, POD, PDR, partite IVA e nomi (con un titolo, «nato a», dal modello interno
  o da un elenco) diventano segnaposto coerenti (`[PERSONA_01]`, `[CODICE_FISCALE_01]`…: stesso valore, stesso
  segnaposto); la risposta torna con i valori veri, anche dentro le risposte JSON. Segnaposto inventati dal modello:
  nota in fondo ai testi, avviso nel log per il JSON. La tabella resta in memoria per la sola richiesta.
- La decisione su cosa può uscire resta sul testo originale; i contenuti riservati vanno sempre e solo al modello
  interno. Senza modello esterno nulla cambia.
- **Amministrazione → Riservatezza**: interruttore della pseudonimizzazione per l'ente (solo l'amministratore,
  registrato nell'audit) e prova «testo → testo pseudonimizzato» accanto a quella del riconoscitore.
- Nuove variabili `RISERVATEZZA_PSEUDONIMI` (predefinita attiva) e `RISERVATEZZA_PSEUDONIMI_MODELLO` (nomi cercati
  anche con il modello interno, predefinita spenta). Migrazione `0092_riservatezza_pseudonimi.sql`.
- I dati pseudonimizzati restano dati personali: la misura riduce il rischio, non cambia la base giuridica.

## Per il README (C4)

- Configurazione: `RISERVATEZZA_PSEUDONIMI`, `RISERVATEZZA_PSEUDONIMI_MODELLO` (vedi sopra).
