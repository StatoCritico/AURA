# AURA – S2, registro delle attività svolte con l'IA (ramo `mikeoss/registro`, 11/12/2026)

Decisioni dell'utente (11/12): si registrano **le attività svolte con l'IA** (non tutte le attività di AURA), il
registro è **visibile solo agli amministratori**, la **conservazione predefinita è di sei mesi, 184 giorni** (configurabile; dal 20/12/2026, prima 90 giorni).
Ispirazione: MikeOSS, `backend/src/modules/audit/` e `backend/src/lib/auditExport.ts` (filtri, pagine da 50,
esportazione CSV con le formule neutralizzate, numero di pagina limitato), portati in Python a parole nostre.
Nessuna parte sostanziale di codice copiata.

Migrazione: `deploy/k8s/sql/0104_registro_ia.sql` (tabelle `registro_ia` e `registro_ia_enti`, collazione letta da
`enti.id`, rieseguibile, controllo «non sul database nocobase» come la 0101).

## 1. Censimento dei punti in cui AURA usa un modello di IA

Tutte le richieste ai modelli passano da `LlmClient._chiama` (`common/llm.py`): è lì il **gancio centrale**.
La colonna «compito» è il nome del prompt di `common/prompt/` riconosciuto dal testo (vedi § 2).

| Dove | Chi chiama | Funzione | Compito registrato |
|---|---|---|---|
| Assistente, messaggi (`POST /api/v1/assistente/messaggi`) | `conversa` | `assistente` | `assistente_sistema` (chat libera), `assistente_documenti` (sui documenti) |
| Assistente, azioni sui documenti (worker, coda «assistente») | `elabora` in `common/assistente_azioni.py` | `azione` | `azione_riassunto_parte`, `azione_riassunto`, `azione_unisci`, `azione_scheda`, `azione_confronto`, `azione_estrai_parte`, `azione_estrai` |
| Verifica degli atti: checklist (worker) | `valuta` in `common/verifica.py` | `verifica` | `verifica_utente` (anche il nuovo tentativo, con `nuovo_tentativo`) |
| Verifica: coerenza dei riferimenti | `valuta_coerenza` in `common/coerenza.py` | `verifica` | `coerenza_utente` |
| Verifica: riconoscimento delle norme manuali | `riconosci_citazioni` in `common/riconoscimento.py` | `verifica` | `riconoscimento_utente` |
| Dati personali (verifica e documento con omissis, `api/src/composizione.py`) | `trova_dati_personali` in `common/dati_personali.py` | `dati_personali` | `dati_personali_utente` |
| Redazione: espansione degli appunti (`bozze`) | `espandi_appunti` | `redazione` | `redazione_utente` |
| Trasparenza: estrazione e analisi (worker, coda «trasparenza») | `dati_json` in `common/trasparenza/analisi.py` | `trasparenza` | `trasparenza_estrazione` (prompt `SISTEMA_ESTRAZIONE`), `trasparenza_analisi` (prompt composto nel codice) |
| Anticorruzione: valutazione del rischio proposta dall'IA | `common/anticorruzione/suggerimento.py` | `anticorruzione` | `valutazione_utente`, `valutazione_giudizio` |
| Performance: importazione degli obiettivi dal PIAO | `common/importazione.py` | `performance` | `importazione_obiettivi` |
| Relazioni (RPCT, PIAO, performance) | `api/src/routers/relazioni.py` | `relazione` | `relazione_utente` |
| Monitoraggio normativo: classificazione delle novità (worker) | `common/monitoraggio/temi.py` | `monitoraggio` | `monitoraggio_utente` (ente e tema dal contesto aggiunto in `classifica`) |
| Stato dei servizi: prova del modello | `api/src/routers/stato_servizi.py` | `stato_servizi` | `non_censito` (prompt di prova nel codice) |
| Pseudonimizzazione C4: nomi chiesti al modello interno prima dell'invio all'esterno | `ClientInstradato._nomi_dal_modello` | (riga della richiesta principale) | conteggio in `richieste_ai_modelli` |
| Server MCP di AURA (`POST /api/v1/mcp`, client esterni con chiave personale) | `api/src/routers/mcp.py`, `_registra` | `mcp_server` | nome dello strumento (`converti`, `sede`…); esito OK→riuscito, NEGATO/LIMITE→rifiutato, altri→errore; `esito_mcp` nelle segnalazioni; caratteri del risultato inviato al client |
| Controllo delle uscite (C1/C8, `riservatezza_uscite`) | `consenti_uscita` | — | **collegato**, non duplicato: `uscita_id` della riga |

Un nuovo uso dell'IA che passa da `LlmClient` si registra da solo: se usa un prompt di `common/prompt/` il
compito è il suo nome; se il prompt di sistema è nuovo conviene aggiungerlo a `FUNZIONE_DEL_PROMPT` in
`common/registro_ia.py` (altrimenti la funzione viene dal flusso del worker o dalla rotta dell'API).

**Non sono modelli generativi e non si registrano qui** (vedi § 4): il modello di embedding della ricerca
semantica (`common/embedding.py`), il RAG dell'ente (conversioni, ricerca dei passaggi: la generazione la fa
AURA, ed è registrata), il server MCP esterno Zornade e gli altri client MCP di AURA usati senza modello (Popola:
le uscite restano nel registro delle uscite).

## 2. Come funziona

### Gancio centrale (`common/registro_ia.py`, `chiamata_llm`)

- `LlmClient._chiama` (common/llm.py) apre `registro_ia.chiamata_llm(...)` e chiama `_chiama_modello` (la vecchia
  `_chiama`, rinominata). Una riga per richiesta al modello, scritta alla fine con una sessione propria (lo stesso
  database del registro delle uscite, configurato da `common.riservatezza.configura` all'avvio di API e worker).
  Un errore del registro va nel log e **non fa mai fallire** la richiesta.
- `ClientInstradato` (modello interno + esterno, `common/riservatezza/instradamento.py`) sostituisce ora
  `_chiama_modello` invece di `_chiama`: la riga resta **una** anche quando chiama il modello interno o esterno
  (che a loro volta passano da `_chiama`: la richiesta in corso non apre una seconda riga) e dice quale modello ha
  risposto davvero, la destinazione, il livello C3 e se il testo è partito pseudonimizzato (`_per_il_registro`).
- Collegamento al registro delle uscite: `uscite._registra` ricorda l'id della riga scritta
  (`_ULTIMA_USCITA`, contextvar) e il gancio lo salva in `registro_ia.uscita_id`. L'elenco dell'API riporta esito,
  modalità, categorie e motivo della riga collegata: **una sola vista**, nessun dato copiato.
- Compito: `testo_prompt` chiama `registro_ia.ricorda_prompt(nome, testo)`, che tiene in memoria solo
  l'**impronta SHA-1** del testo composto → nome (al massimo 2048). Il gancio riconosce il prompt di sistema e il
  messaggio dell'utente per impronta esatta; la correzione dopo una risposta non valida (`verifica_correzione`)
  resta sul compito del primo messaggio con `nuovo_tentativo: true`.
- Funzione, nell'ordine: quella indicata con `contesto_ia(funzione=...)`, quella del prompt di sistema
  (`FUNZIONE_DEL_PROMPT`), il flusso del contesto della riservatezza (worker: `verifica`, `trasparenza`,
  `assistente`…), la rotta dell'API (`FUNZIONE_DELLA_ROTTA`), altrimenti `altro`.
- Esito: `riuscito`; `errore` (solo il **tipo** dell'eccezione in `segnalazioni.errore`, mai il messaggio, che può
  contenere pezzi della risposta del modello); `rifiutato` se il controllo delle uscite ha fermato l'invio
  (`UscitaBloccata`/`UscitaNegata`).

### Contesto

- API: `deps.utente_corrente` (una riga) chiama `registro_ia.imposta_richiesta(endpoint, view_args, user.id)`:
  rotta e oggetto della richiesta = primo argomento della rotta che finisce con «id» (es. `bozza_id` → oggetto
  `bozza`). Ente e utente vengono dal contesto della riservatezza già impostato lì.
- Worker: `_contesto` (lavori di trasparenza, assistente, strumenti) aggiunge oggetto `lavoro_<flusso>`, id del
  lavoro e utente che l'ha chiesto (`utente_id`, risolto in username alla scrittura); la verifica aggiunge oggetto
  `verifica` e `richiesta_da`. Il giro dei temi sorvegliati aggiunge ente e tema.
- Altri moduli: `with registro_ia.contesto_ia(funzione=..., compito=..., oggetto=..., oggetto_id=..., utente_id=...)`.

### Eventi espliciti e segnalazioni (per gli altri rami)

- `await registra_ia(funzione, compito, *, esito=..., oggetto=..., oggetto_id=..., segnalazioni=..., sessione=None)`:
  una riga senza chiamata al modello. Con `sessione` la riga entra nella transazione di chi chiama. Non solleva mai.
- `await segnala(**valori)`: aggiunge segnalazioni all'ultima riga registrata nella stessa richiesta o lavoro.
  Già usata in `api/src/routers/assistente.py` (una riga delimitata) con `riepilogo_citazioni(citazioni)` (A1):
  `citazioni`, `citazioni_esiti` per esito, `citazioni_non_verificate`.
- Le segnalazioni accettano solo valori semplici: numeri, booleani, testi di al massimo 120 caratteri (codici,
  categorie), elenchi e dizionari di due livelli. **Mai testo dei documenti né estratti.**

Nomi previsti per i rami in corso (da collegare all'unione; qui non si toccano i loro file):

| Ramo / modulo | Chiamata prevista | Funzione | Compito | Esito | Segnalazioni |
|---|---|---|---|---|---|
| strumenti, `common/strumenti_mcp.chiama_strumento` (lettura eseguita) | `registra_ia(..., sessione=sessione)` | `strumento_mcp` | nome dello strumento | `riuscito` / `errore` | `server` (codice), `classificazione: "lettura"`, `istruzioni_ostili: esito.per_registro()` se da segnalare |
| strumenti, richiesta di scrittura creata | idem | `strumento_mcp` | nome dello strumento | `in_attesa` | `richiesta_id`, `argomenti` (solo i **nomi**) |
| strumenti, `approva` / `rifiuta` / scadenza | idem, `oggetto="richiesta_mcp"`, `oggetto_id=richiesta.id` | `strumento_mcp` | `scrittura_approvata` / `scrittura_rifiutata` / `scrittura_scaduta` | `riuscito` / `rifiutato` / `errore` | `stato` finale |
| strumenti, `api/src/istruzioni_ostili._registra` (documento caricato, passaggi del RAG) | `registra_ia(...)` accanto all'`audit` | `sicurezza` | `istruzioni_ostili_documento` / `istruzioni_ostili_passaggi` | `segnalato` | `istruzioni_ostili: esito.per_registro()` (punteggio, livello, categorie: mai gli estratti) |
| strumenti, avviso nelle risposte dell'assistente | `segnala(istruzioni_ostili=...)` dopo `conversa` | — | — | — | come sopra |
| citazioni (A1, già unito): risultati delle azioni (`stato_azione`) | non registrato (si ricalcola a ogni lettura); eventuale `registra_ia("azione", "citazioni", oggetto="lavoro_assistente", ...)` una volta sola | `azione` | `citazioni` | `riuscito` | `riepilogo_citazioni(...)` |
| ricerca (A2): estratti per l'assistente | nessuna chiamata al modello: la richiesta all'assistente è già registrata; facoltativo `contesto_ia(compito="assistente_ricerca")` attorno a `conversa` | `assistente` | `assistente_ricerca` | — | `documenti_trovati` (conteggio) |

## 3. Tabelle, API, interfaccia

- `registro_ia` (modello `RegistroIa` in fondo a `common/models.py`, blocco «S2»): ente, utente (username; vuoto nei
  giri automatici), `creato_il`, funzione, compito, oggetto e id, modello, provider, destinazione
  (`interno`/`esterno`), livello (`PUBBLICO`/`INTERNO`/`RISERVATO`), pseudonimizzato, caratteri inviati e ricevuti,
  durata in ms, esito, `uscita_id`, segnalazioni (JSON). Indici (ente, creato_il) e (ente, utente, creato_il).
  Nessuna chiave esterna (come `riservatezza_uscite`): la registrazione non deve fallire.
- `registro_ia_enti` (`RegistroIaEnte`): giorni di conservazione per ente (NULL = 184; 0 = mai).
- API `api/src/routers/registro_ia.py` (una riga in `main.py`), **solo ruolo ADMIN** (`amministratore_ente`; il
  gruppo Admin ha il ruolo ADMIN): 403 a tutti gli altri gruppi anche con la scheda «Usa».
  - `GET /api/v1/registro-ia?utente&funzione&destinazione&esito&oggetto&oggetto_id&dal&al&pagina` → 50 righe per
    pagina, dalla più recente, `totale`, `pagine`, etichette di funzioni ed esiti; periodo predefinito: ultimi 30 giorni;
    pagina limitata a 100.000 (come MikeOSS); `dal` dopo `al` → 422.
  - `GET /api/v1/registro-ia/esporta` → CSV con «;», BOM UTF-8 come le altre esportazioni, al massimo 10.000 righe,
    celle che iniziano con `= + - @` precedute da `'` (formula neutralizzata, come `csvCell` di MikeOSS).
  - `GET /api/v1/registro-ia/riepilogo` → totale, caratteri, conteggi per funzione, utente, destinazione, esito.
  - `GET/PUT /api/v1/registro-ia/conservazione` (`{"giorni": n | null}`, 0–3650) con la riga `audit`
    (entità `registro_ia`, azione `CONSERVAZIONE`) e l'avviso per 0.
- Voce `amministrazione.registro_ia` «Registro IA» in `VOCI_MENU` e `vociMenu` (test di confronto aggiornato:
  scheda dopo la 0080) e in `common/configurazione_voci.py` con la limitazione «modello linguistico».
- Frontend `frontend/src/lib/ui/admin/registro_ia.dart` (`RegistroIaPage`), scheda in `admin_page.dart` mostrata solo
  se l'utente è amministratore: riepilogo in alto (periodo, totale, caratteri, conteggi), `TabellaScheda` con i
  filtri in una riga (utente, funzione, destinazione, esito, periodo, id oggetto), pagine, «Aggiorna», «Esporta CSV»
  e «Conservazione: N giorni» (finestra con «Predefiniti» e conferma per 0).

## 4. Cosa NON si registra e perché

- **Il contenuto**: prompt, documenti, risposte, domande dell'utente, estratti, frasi citate, messaggi d'errore
  (possono contenere pezzi della risposta). Il registro deve poter essere consultato ed esportato senza diventare
  un secondo archivio di dati personali (minimizzazione, art. 5.1.c GDPR). Il livello C3 e le categorie della riga
  collegata del controllo delle uscite bastano a capire *che tipo* di dati è passato.
- **Gli argomenti e i risultati delle chiamate MCP** (solo nomi degli strumenti e caratteri inviati).
- **Le attività senza IA** (accessi, modifiche, visure…): restano nel registro attività `audit_log` (decisione
  dell'utente: solo l'IA).
- **Embedding e ricerca nel RAG**: sono ricerche, non attività generative; registrarle una per una (anche le
  ricerche mentre si scrive) moltiplicherebbe le righe senza utilità per l'amministratore. Domanda aperta al DPO.
- **Il prompt di sistema personalizzato**: solo il nome del compito.

## 5. Conservazione

- Predefinita 184 giorni, sei mesi (`CONSERVAZIONE_PREDEFINITA`; avviso sotto i sei mesi), per ente in Amministrazione → Registro IA (0–3650; 0 = non
  cancellare mai, con avviso e conferma).
- Il worker (`Worker.pulisci_registro_ia`, chiamato dal giro orario `pulisci_ricerche`) pulisce **una volta al
  giorno** (la prima volta all'avvio): per ogni ente cancella le righe più vecchie dei suoi giorni, le righe senza
  ente con i giorni predefiniti, e scrive per ogni ente una riga `funzione=pulizia`, `compito=conservazione` con
  `cancellate` e `conservazione_giorni` (anche quando non cancella nulla, così si vede che la pulizia gira).
- Il registro delle uscite (`riservatezza_uscite`) mantiene la sua conservazione in mesi
  (`RISERVATEZZA_CONSERVAZIONE_MESI`): una riga del registro dell'IA può restare con `uscita_id` di una riga già
  cancellata (l'API mostra allora solo i dati propri).

## 6. File toccati

Nuovi: `common/registro_ia.py`, `api/src/routers/registro_ia.py`, `frontend/src/lib/ui/admin/registro_ia.dart`,
`deploy/k8s/sql/0104_registro_ia.sql`, test `common/tests/test_registro_ia.py`, `api/tests/test_registro_ia_api.py`,
`worker/tests/test_registro_ia_worker.py`, `frontend/src/test/registro_ia_test.dart`, questo documento.

Condivisi, a «ganci» delimitati con «S2»:
- `common/llm.py`: import, una riga in `testo_prompt`, `_chiama` → gancio + `_chiama_modello` (corpo invariato);
- `common/riservatezza/instradamento.py`: `_chiama` → `_chiama_modello`, `_per_il_registro` (due chiamate);
- `common/riservatezza/uscite.py`: `_ULTIMA_USCITA` e una riga in `_registra`;
- `common/models.py`: blocco «S2» in fondo (con l'import locale di `Index`);
- `api/src/deps.py` (una riga in `utente_corrente`), `api/src/main.py` (due righe), `api/src/routers/mcp.py`
  (`_registra` e la chiamata con i caratteri), `api/src/routers/assistente.py` (import e una riga dopo le citazioni);
- `worker/src/worker.py`: `_Contesti`, `_contesto`, contesto della verifica, `pulisci_registro_ia`;
- `common/monitoraggio/temi.py` (contesto del tema in `classifica`);
- `common/gruppi.py`, `frontend/src/lib/stato/voci_menu.dart`, `common/configurazione_voci.py`,
  `common/tests/test_gruppi_voci.py`, `frontend/src/lib/ui/admin/admin_page.dart`.

## 7. Test

- `python -m unittest common.tests.test_registro_ia`: richiesta registrata senza contenuto (codice fiscale, nome e
  testo segreto mai nelle colonne), errore senza messaggio, nuovo tentativo sullo stesso compito, compito non
  censito e funzione dalla rotta, prompt della trasparenza, utente del lavoro risolto dall'id, modello esterno
  pseudonimizzato collegato alla riga delle uscite, rifiuto del controllo delle uscite, `registra_ia`/`segnala`,
  riepilogo delle citazioni, registro non configurato, pulizia a 90 giorni / 0 = mai / 10 giorni con le righe
  della pulizia.
- `api/tests/test_registro_ia_api.py`: 403 a Tecnici (anche con la scheda «Usa») e Visitatori, 401 senza accesso,
  righe del solo ente, filtri, pagine, pagina enorme, periodo, 422, CSV («;», formula neutralizzata, filtri),
  riepilogo, conservazione con audit e avviso, righe scritte da una richiesta all'assistente e da una chiamata
  del server MCP senza contenuti.
- `worker/tests/test_registro_ia_worker.py`: pulizia giornaliera (una volta al giorno) e contesto dei lavori.
- `frontend/src/test/registro_ia_test.dart`: riepilogo, righe con il controllo delle uscite, pagina successiva,
  filtro della funzione (torna alla pagina 1, anche il riepilogo), conservazione 0 con conferma.

## 8. Domande aperte (per il DPO e l'utente)

1. 90 giorni bastano per gli scopi del registro (verifica dell'uso dell'IA, risposta a contestazioni, AI Act art.
   26 per i deployer di sistemi ad alto rischio, che chiede di conservare i log per almeno sei mesi *se* il sistema
   è ad alto rischio)? Va valutato se qualche uso di AURA rientra in quella categoria.
2. Il nome utente nel registro è un dato personale del dipendente: va indicato nell'informativa ai dipendenti e
   nel registro dei trattamenti? Serve un accordo sindacale o una valutazione art. 4 dello Statuto dei lavoratori
   (controllo a distanza), visto che il registro mostra chi usa l'IA e quanto?
3. L'amministratore dell'ente vede le attività di tutti: basta il ruolo ADMIN o serve una figura distinta (es. DPO
   o RTD) con accesso in sola lettura?
4. Embedding e ricerche nel RAG vanno registrati (oggi no)?
5. L'esportazione CSV (fino a 10.000 righe) va a sua volta registrata nell'`audit_log`?
6. Per le righe senza ente (lavori senza ente) valgono i 90 giorni predefiniti: va bene?

## 9. Da verificare a mano

- Migrazione 0104 su MySQL 8.4 e su MariaDB di datitec (qui non c'è un database MySQL per provarla).
- Dopo l'avvio: una domanda all'assistente, un'azione sui documenti e una verifica compaiono in Amministrazione →
  Registro IA con utente, compito e modello; con il modello esterno configurato, la colonna «Controllo delle uscite».
- Il giorno dopo: la riga «Pulizia del registro» per ogni ente.
- Pre-esistente, non legato a questo ramo: `api/tests/test_registro_ricerche_api.py::test_consultazione` fallisce
  dopo la mezzanotte locale (ora UTC del database SQLite contro la data locale); fallisce anche sul ramo di base.
