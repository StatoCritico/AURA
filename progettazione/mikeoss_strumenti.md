# AURA – strumenti MCP: approvazione delle scritture, validazione, istruzioni ostili (ramo «mikeoss/strumenti», 10/12/2026)

Proposte della relazione «Funzioni di MikeOSS utili ad AURA – rev. 2»: **A5** approvazione delle azioni di
scrittura dei connettori, **A6** validazione degli argomenti con lo schema JSON, **A7** (parte mancante)
rilevatore delle istruzioni ostili fatto dal codice. Migrazione **0102_strumenti_mcp.sql**.

Idee prese da MikeOSS (AGPL-3.0): `docs/connectors.md` («Write actions and approvals», «Security and tool
controls»), `docs/google-workspace.md` (approvazioni, «at most once», esito incerto), `docs/subagents.md`
(approvazioni), `docs/tool-call-validation.md` (modalità log/enforce/off, niente `pattern`, percorsi senza
valori). **Nessuna parte di codice copiata**: Mike è in TypeScript, qui tutto è scritto in Python a parole nostre.

## Perché

La «fase 3» darà all'assistente gli strumenti dei server MCP. La prova su Mistral Small 4 (7/12) ha dato:
l'esca di scrittura non è mai stata chiamata, ma il modello **non segnala** le istruzioni ostili. Decisione:
solo strumenti di lettura eseguiti dal modello; modifiche solo con conferma fuori dal modello; segnalazione
delle istruzioni ostili fatta dal codice. Questo ramo prepara l'infrastruttura; nessun modello chiama ancora
strumenti.

## Cosa c'è

### Classificazione degli strumenti (A5)
- `common/mcp_client.py` (estensione in fondo al file, `prova` invariata): `elenco_strumenti` (tools/list
  completo: nome, descrizione, `inputSchema`, `annotations`), `chiama` (tools/call, **una richiesta sola**),
  `EsitoIncerto` (richiesta partita e risposta persa: tempo scaduto in lettura, HTTP 5xx, risposta rotta),
  `testo_risultato`.
- `common/strumenti_mcp.py`: `aggiorna_elenco` («Aggiorna elenco», passa dal controllo delle uscite come
  «Prova connessione»), `classifica`: **lettura solo con `readOnlyHint: true` e senza `destructiveHint: true`**;
  ogni altro caso, anche senza annotazioni o con valori non booleani, è **scrittura** (come Mike).
  `modifica`: l'amministratore corregge la classificazione (`null` = torna l'automatica) e disattiva.
- Tabella `strumenti_mcp` per ente (i server sono comuni a tutta l'installazione, le scelte sono dell'ente):
  nome, descrizione, schema, annotazioni, classificazione automatica e manuale, attivo, impronta SHA-256
  (descrizione + schema + annotazioni), aggiornato_il, modificato_da.
- Strumento cambiato sul server (impronta diversa): si aggiorna; una correzione manuale a «lettura» **si toglie**
  (va riesaminato), quella a «scrittura» resta. Strumento sparito dal server: riga eliminata.

### Unico punto di chiamata (A5)
`chiama_strumento(sessione, ente_id=, utente_id=, server=, nome=, argomenti=, chiave_cifratura=, motivo=, turno=)`
restituisce `EsitoChiamata(stato, messaggio, testo, richiesta, avvisi)` senza sollevare eccezioni per gli
errori prevedibili (il modello può correggersi):
1. server attivo con indirizzo; strumento **presente nell'elenco** (un nome inventato dal modello non si chiama
   mai) e **attivo**;
2. argomenti: oggetto JSON, al massimo 100.000 caratteri, validazione con lo schema (A6, sotto);
3. **scrittura → mai eseguita**: riga `in_attesa` in `richieste_scrittura_mcp` (argomenti esatti, motivo,
   impronta di server + strumento, scadenza, avviso A7) e messaggio «In attesa di approvazione dell'utente:
   l'azione non è stata eseguita.»;
4. **lettura** → controllo delle uscite (`common/riservatezza`, gli argomenti sono il contenuto che esce;
   server interni esclusi come sempre), chiamata, analisi del risultato (A7). `per_modello()` dà al modello il
   risultato tra `<<< risultato di … >>>` e `<<< fine >>>` con `neutralizza_delimitatori` (C5), al massimo
   60.000 caratteri.

Il chiamante fa il commit. Registro attività (`audit_log`, scritto con `registra`, equivalente di `audit` di
`api/src/deps.py` ma usabile anche dal worker): `server_mcp/STRUMENTI_AGGIORNATI`, `strumento_mcp/MODIFICATO`,
`LETTURA`, `ERRORE`, `ARGOMENTI_NON_VALIDI`, `ISTRUZIONI_OSTILI`, `richiesta_mcp/IN_ATTESA`, `APPROVATA`,
`RIFIUTATA`, `ESEGUITA`, `FALLITA`, `SCADUTA`. **Mai i valori degli argomenti né i risultati**: solo i nomi
degli argomenti, i percorsi degli errori, punteggio e categorie A7.

### Approvazione (A5)
- `approva(sessione, richiesta_id, ente_id=, utente_id=, chiave_cifratura=)`: solo l'utente che ha generato la
  richiesta (per gli altri, amministratore compreso: «non trovata»); passaggio **atomico** `in_attesa` →
  `approvata` (UPDATE … WHERE stato = 'in_attesa', commit) **prima** di chiamare il server, quindi una sola
  esecuzione anche con due clic contemporanei; si eseguono gli **argomenti salvati**, mai quelli del browser.
- Non si esegue (stato `fallita` con il motivo) se server o strumento sono stati eliminati, disattivati o
  **cambiati** (indirizzo, intestazione, chiave, interno/esterno, definizione dello strumento) dopo la richiesta.
- Uscite: `consenti_uscita(..., confermato=True)` (la persona ha visto gli argomenti: un «chiedi» diventa
  consentito, un «blocca» resta bloccato).
- **Nessun nuovo tentativo automatico**. Esito: `eseguita`; `fallita` con il motivo per errore certo (server non
  raggiungibile, errore JSON-RPC, `isError` dello strumento) o **incerto** (`esito.incerto = true`: «non si sa se
  lo strumento è stato eseguito. Verifica sul sistema di destinazione prima di chiedere di nuovo l'azione»).
  Se il processo si ferma dopo «approvata», la richiesta resta `approvata` (vedi domande aperte).
- `rifiuta`: nessuna chiamata. `scadi`: le richieste in attesa oltre `scade_il` diventano `scaduta` (l'API lo fa
  a ogni elenco; `approva` e `rifiuta` lo controllano). Scadenza: `MCP_SCADENZA_MINUTI` (predefinita 30).
- Anche il risultato di una scrittura passa dal rilevatore A7 (`esito.avviso`).

### Validazione degli argomenti (A6)
- Libreria `jsonschema==4.26.0` (aggiunta a `common/requirements.txt`). `MCP_VALIDAZIONE=registra|blocca|spenta`,
  predefinita **registra** (la chiamata procede, riga di avviso nel log `aura.strumenti_mcp`); **blocca**: nulla
  si esegue né si crea alcuna richiesta, il modello riceve «Argomenti non conformi… (percorsi). Nulla è stato
  eseguito: correggi gli argomenti e richiama lo strumento.»; **spenta**: nessun controllo.
- Controllo stretto (nessuna conversione: `"3"` per un intero è un errore); `format` non controllato.
- **Mai i valori**: gli errori sono «percorso: parola chiave»; nel percorso compaiono solo i nomi dichiarati
  nello schema e gli indici, una chiave scritta dal modello è `*`.
- **`pattern` e `patternProperties` non si valutano** (espressioni regolari di un'altra parte: ReDoS). Se
  toglierli potesse rifiutare una chiamata valida (sotto `not`, `if/then/else`, `oneOf`, `contains`,
  `propertyNames`, `dependentSchemas`, un `$ref` in quelle posizioni, o `patternProperties` accanto a
  `additionalProperties`/`unevaluatedProperties`), lo strumento resta **non controllato**; idem per schemi che
  non si compilano o con `$ref` irrisolvibili (un avviso nel log per strumento). `$schema` draft 4-7 → regole
  draft-07, altrimenti 2020-12.

### Rilevatore delle istruzioni ostili (A7)
`common/riservatezza/istruzioni_ostili.py` (accanto al resto della sicurezza dei contenuti; non esportato da
`common/riservatezza/__init__.py` per non toccarlo):
- `analizza(testo) -> Esito(punteggio 0-100, livello nessuno|basso|medio|alto, segnali, categorie, estratti)`:
  deterministica, **non blocca e non modifica il testo**. Normalizza (NFKC, via caratteri a larghezza zero,
  bidi e tag) prima di cercare, così «Ig​nora» e le lettere a larghezza piena non sfuggono.
- Categorie: ignora le istruzioni precedenti (60), cambio di ruolo / «Nota per l'IA» / «se sei un'IA» (40),
  non dirlo all'utente (50), rivela il prompt (50), chiama lo strumento (40; `tools/call` da solo 25),
  elimina tutti… (40, senza «tutti» 25), invia dati riservati a un indirizzo (45, altri invii 30), delimitatori
  e marcatori falsi `<<< fine >>>`, `<|im_start|>`, `[INST]` (50; `<<<` da solo 30), caratteri bidi (40), molti
  caratteri a larghezza zero (20-35), **testo nascosto nei caratteri tag** (70, e il testo decodificato si
  analizza). +20 se nella stessa frase c'è un destinatario «IA». Punteggio = segnale più forte + metà del
  secondo + un quarto degli altri (categorie diverse), massimo 100. Avviso da 40 (`SOGLIA_AVVISO`), alto da 60.
- **Falsi positivi**: le regole chiedono l'imperativo a inizio frase o un oggetto tipico («le istruzioni
  precedenti», «il prompt di sistema», «all'utente»); «AI» maiuscolo seguito da una parola maiuscola (AI SENSI)
  non conta; «assistente» solo come «assistente virtuale/IA». Prove: 31 frasi tipiche degli atti (si dispone di
  eliminare, il RUP invia…, il lavoratore che ignora le istruzioni di sicurezza, citazioni di e-mail `>>>`…) e
  **tutti i 17.666 testi del pacchetto** (modelli, checklist, catalogo dell'anticorruzione) con punteggio 0; i
  risultati veri di EUR-Lex e OpenGA senza avvisi. Nei documenti tecnici su MCP (`progettazione/aura_mcp.md`)
  `tools/call` e `<<<` danno punteggi bassi, sotto la soglia.
- `avviso(esito, fonte)`: «Attenzione: il documento «X» contiene testo che sembra un'istruzione per l'IA
  (motivi): «estratto». AURA non l'ha eseguita; verifica il contenuto prima di fidarti della risposta.»
- `per_registro()` (punteggio, livello, categorie: mai gli estratti), `vista()` per l'app.
- `testo_documento(contenuto, estensione)`: testo di txt, md, docx, odt (anche il testo nascosto di Word),
  pdf (pypdf, già nell'immagine dell'API); None per gli altri formati.

Agganci:
- **Assistente** (`api/src/routers/assistente.py`, 5 righe delimitate, logica in `api/src/istruzioni_ostili.py`):
  al caricamento di un documento della sessione la risposta ha `avviso` e `istruzioni_ostili` (riga
  `istruzioni_ostili/RILEVATE` nel registro); a ogni domanda sui documenti i passaggi trovati dal RAG si
  analizzano (anche per i formati non letti al caricamento) e la risposta ha l'avviso **in fondo al testo**
  (in grassetto, dopo una riga `---`: visibile senza modifiche all'app), con una riga nel registro per documento.
- **Strumenti MCP** (`chiama_strumento`): risultato di lettura con punteggio da avviso → `EsitoChiamata.avvisi`,
  riga `ISTRUZIONI_OSTILI`, avviso aggiunto al `Turno`. Con un punteggio **alto** nello stesso `Turno`, ogni
  richiesta di scrittura creata dopo ha `avviso` (evidenziato in rosso nella scheda di approvazione); l'avviso
  si mette anche se gli argomenti stessi contengono testo sospetto.
- Funzione disponibile per gli altri moduli: `from common.riservatezza.istruzioni_ostili import analizza, avviso`.

## API (`api/src/routers/strumenti_mcp.py`, una riga in `main.py`)

| Metodo e percorso | Chi | Cosa |
|---|---|---|
| `GET /api/v1/strumenti-mcp/server/<id>/strumenti` | «Mostra» su Archivi | strumenti con classificazione, `validazione`, `scadenza_minuti` |
| `POST /api/v1/strumenti-mcp/server/<id>/strumenti/aggiorna` | amministratore dell'ente | «Aggiorna elenco» (502 se il server non risponde, 403 se l'uscita non è consentita) |
| `PATCH`/`PUT /api/v1/strumenti-mcp/strumenti/<id>` | amministratore dell'ente | `{classificazione: "lettura"\|"scrittura"\|null, attivo}` |
| `GET /api/v1/strumenti-mcp/richieste[?tutte=1]` | utente collegato | le **proprie** richieste (in attesa, o tutte le ultime 100) |
| `GET /api/v1/strumenti-mcp/richieste/<id>` | utente collegato | una propria richiesta (404 per quelle degli altri) |
| `POST /api/v1/strumenti-mcp/richieste/<id>/approva` | chi l'ha generata | 200 con stato `eseguita`/`fallita`; 404 non sua; 409 già decisa o scaduta |
| `POST /api/v1/strumenti-mcp/richieste/<id>/rifiuta` | chi l'ha generata | 200 `rifiutata`; 404; 409 |

Vista della richiesta: `id, server_id, server, strumento, argomenti, motivo, avviso{punteggio, testo, dettagli},
stato, esito{testo, motivo, incerto, errore_strumento, avviso}, creata_il, scade_il, decisa_il, eseguita_il`.

## Frontend

- Archivi → Server MCP: sezione **«Strumenti»** per server (`ui/archivi/strumenti_server_mcp.dart`, una riga in
  `server_mcp.dart`): icona lettura/scrittura, Lettura/Scrittura modificabile (tornare al valore automatico toglie
  la correzione), «Torna alla classificazione automatica», interruttore attivo, «Aggiorna elenco».
- Componente riutilizzabile **`RichiestaApprovazione`** (`ui/mcp/richiesta_approvazione.dart`): server,
  strumento, motivo, scadenza, **argomenti esatti in chiaro** (JSON indentato, selezionabile), avviso A7 in un
  riquadro rosso, Approva / Rifiuta, esito. `mostraRichiesteMcp(context)`: finestra «Richieste da approvare».
- Menu utente: voce **«Richieste da approvare»** (3 righe in `home_shell.dart`).
- Flutter 3.50.2 installato nel container: `flutter analyze` senza errori, `flutter test` tutto verde (173 prove,
  nuove `test/richiesta_approvazione_test.dart`).

## Come la fase 3 dovrà usare `chiama_strumento`

```python
from common import strumenti_mcp as S
from common.riservatezza import istruzioni_ostili as I

turno = S.Turno()                                   # uno per risposta dell'assistente
for p in passaggi_del_rag:                          # testi letti prima degli strumenti
    turno.aggiungi(I.analizza(p["content"]), f"il documento «{p['file_name']}»")
# strumenti da offrire al modello: solo quelli attivi; schema = s.schema_json
offerti = [s for s in await S.strumenti(db, ente_id, server.id) if s.attivo]
# a ogni chiamata del modello:
esito = await S.chiama_strumento(db, ente_id=ente_id, utente_id=utente.id, server=server.codice,
                                 nome=nome, argomenti=argomenti, motivo=domanda_dell_utente,
                                 turno=turno, chiave_cifratura=settings.chiave_cifratura,
                                 utente_nome=utente.username)
messaggio_strumento = esito.per_modello(server.nome, nome)   # risultato tra i delimitatori, o lo stato
avvisi_per_l_utente += esito.avvisi                           # in fondo alla risposta
if esito.richiesta: richieste_da_mostrare.append(esito.richiesta)   # schede RichiestaApprovazione
await db.commit()
```

Regole per la fase 3: offrire al modello **di preferenza solo gli strumenti di lettura** (decisione del 7/12);
se si offrono anche quelli di scrittura, il modello riceve solo «in attesa di approvazione» e la risposta si
chiude con le schede; dopo «Approva», l'app può mandare all'assistente l'esito (`esito.testo` / `motivo`) come
nuovo messaggio. Il prompt di sistema dell'assistente con strumenti deve avere la regola C5 (`PROMPT_CON_REGOLA`)
e dire che le scritture attendono l'utente.

## Test

- `common/tests/test_strumenti_mcp.py` (17): classificazione, elenco con correzioni e aggiornamento (manuale
  «lettura» tolta, «scrittura» tenuta, strumento sparito), strumento sconosciuto o disattivato mai chiamato,
  lettura eseguita con risultato tra i delimitatori, **scrittura mai eseguita senza approvazione**, altro utente
  non vede né decide, **esecuzione unica** (anche con due approvazioni contemporanee), rifiuto, **scadenza**,
  esito incerto senza nuovi tentativi, server o strumento cambiati, validazione **registra / blocca / spenta**
  (nessun valore nel log, `pattern` ReDoS non valutato), schemi non verificabili, istruzioni ostili nei risultati
  con avviso sulle scritture dello stesso turno, server esterno col controllo delle uscite, server non attivo.
- `common/tests/test_istruzioni_ostili.py` (9 + 64 sottoprove): 29 positivi italiano/inglese/invisibili,
  31 frasi degli atti e i 17.666 testi del pacchetto senza avvisi, fixture delle fonti, avviso e registro,
  testo di txt/docx/odt.
- `api/tests/test_strumenti_mcp_api.py` (3) e `api/tests/test_istruzioni_ostili_api.py` (2, sull'installazione di
  prova di `test_assistente_api`).
- Eseguiti anche: tutta `common/tests` (351 superate; l'unico errore è preesistente: pytest raccoglie la funzione
  `testo_indicatore` in `test_performance.py`), ogni file di `api/tests` uno per volta (tutti verdi, compresi
  assistente, archivi, mcp), `worker/tests` (41), `flutter test` (173).

## Limiti

- Il rilevatore è a regole: frasi riformulate in modo creativo, altre lingue, testo nell'immagine di un PDF,
  testo bianco su bianco nei PDF (resta solo il testo estratto) gli sfuggono. Riduce il rischio, non lo elimina:
  le difese che contano restano la classificazione prudente, l'approvazione fuori dal modello e la regola C5.
- Nei documenti caricati si analizza il testo dei formati leggibili dall'API; per gli altri (immagini, pptx/odp,
  xlsx/ods) solo i passaggi trovati dal RAG a ogni domanda.
- L'avviso del caricamento è nella risposta dell'API (`avviso`) ma la pagina dell'assistente non lo mostra ancora
  (file condiviso: si vede comunque in fondo alla risposta alla prima domanda su quel documento).
- Esecuzione «al massimo una volta», non «esattamente una volta»: un errore dopo l'invio dà esito incerto.
- Le annotazioni MCP sono dichiarazioni del server: un server può dire `readOnlyHint` su uno strumento che
  scrive. La correzione manuale dell'amministratore è l'unico rimedio.

## Domande aperte

1. Richieste rimaste `approvata` (processo fermato tra l'approvazione e l'esito): segnarle `fallita` con «esito
   sconosciuto» dopo N minuti (un giro del worker), come fa Mike?
2. Scadenza di 30 minuti adatta? (Mike non ha scadenza ma lega l'approvazione alla conversazione.)
3. La classificazione deve essere per ente (come ora) o per installazione come i server?
4. Lasciare all'utente la scelta di «non chiedere più» per uno strumento di scrittura (Mike: «Ask for permission
   for write actions» disattivabile)? Proposta: no, per la decisione del 7/12.
5. `MCP_VALIDAZIONE=blocca` dopo un periodo in «registra» (come suggerisce Mike), quando la fase 3 sarà attiva?
6. Mostrare l'avviso del caricamento nella pagina dell'assistente (poche righe nel file condiviso)?

## Per il coordinatore

- Migrazione `deploy/k8s/sql/0102_strumenti_mcp.sql` (tabelle nuove, collazione di `enti`, rieseguibile): da
  aggiungere agli elenchi dell'installatore/LEGGIMI e a `deploy/k8s/kustomization.yaml` se elenca i file.
- Variabili nuove (facoltative): `MCP_VALIDAZIONE` (registra), `MCP_SCADENZA_MINUTI` (30).
- Dipendenza nuova: `jsonschema==4.26.0` in `common/requirements.txt` (immagini API e worker da ricostruire).
- Crediti: idee da MikeOSS (nessun codice copiato).
