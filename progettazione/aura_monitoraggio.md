# AURA – Monitoraggio normativo (funzione A6)

Area «monitoraggio», ramo `aura/monitoraggio`, 06/12/2026. Funzione A6 della relazione «Funzioni di
BetterCallClaude Italia utili ad AURA – rev. 2»: monitoraggio normativo per temi con avviso a chi usa la
norma. Ispirata al profilo `monitoraggio-normativo` di BCC (`skills/legal-evaluator/references/
scheduling-monitoraggio-normativo.md`, `loop-profiles.md`): un passaggio di raccolta per giro sui temi
sorvegliati, un passaggio di giudizio «materiale / non materiale», nel riepilogo solo le novità materiali, e
se una fonte non è raggiungibile il riepilogo lo dice. Da BCC si riprende la logica, non il codice (niente
voce nei Crediti).

Migrazioni: `0089_avvisi_normativi.sql`, `0090_temi_sorvegliati.sql` (tabelle nuove, rieseguibili; nessun
dato predefinito; nessuna tabella di NocoBase toccata).

## Cosa c'era e cosa si è esteso

| Esisteva | Estensione |
|---|---|
| `normattiva-sync/` (CronJob delle 03:30, «Aggiorna ora» dal worker): riscarica gli articoli monitorati degli atti modificati, nuova versione solo se cambia l'hash | registra anche il testo precedente e quello nuovo (`norme_modifiche`, stessa transazione) e a fine giro chiama gli avvisi; monitora anche gli articoli collegati ai temi; SQL reso portabile (niente `ON DUPLICATE KEY`, che SQLite non ha) per poterlo provare |
| Archivi → «Aggiornamenti» (`AggiornamentiPanel` in `archivi_page.dart`, API `/archivi/fonti`) | sottoschede «Fonti» (il pannello di prima), «Temi sorvegliati», «I miei avvisi normativi» (`ui/archivi/temi_sorvegliati.dart`). Nessuna nuova scheda di primo livello |
| Monitor convenzioni (`common/archivi/monitor.py`): differenze per righe, email con la coda | gli avvisi usano la stessa funzione `differenze` e la stessa coda `notifiche_email` (`common/posta.py`) |
| Home (`api/src/routers/home.py`): cose da fare con voce e scheda | nuova voce «N avvisi normativi da leggere» (ultimi 30 giorni) |
| Worker: manutenzione ogni minuto (monitor, email) | `controlla_temi()` fa il giro dei temi dovuti |
| LLM (`common/llm.py`, `PROVIDER_ESTERNI`) | due prompt nuovi `common/prompt/monitoraggio_sistema.md` e `monitoraggio_utente.md`; si classifica solo con il modello interno |

Codice nuovo: `common/monitoraggio/` (`modelli.py`, `avvisi.py`, `temi.py`), `api/src/routers/monitoraggio.py`.

## 1. Avviso a chi usa la norma

Flusso (`common/monitoraggio/avvisi.py`, `avvisa_modifiche`):

1. normattiva-sync trova un hash diverso per un articolo già in libreria → salva la versione e scrive una riga
   in `norme_modifiche` (URN, articolo, rubrica, vigenza del nuovo testo e di quello sostituito, testi
   normalizzati dei commi prima e dopo). La prima volta che un articolo si scarica non è una modifica.
2. A fine giro (anche se il giro finisce con errore: si avvisano gli articoli già salvati) prende **tutte** le
   modifiche non ancora avvisate (`avvisata_il` vuota: anche quelle di un giro precedente in cui gli avvisi
   non sono riusciti).
3. Cerca le bozze (atti in lavorazione: in AURA ogni bozza è in lavorazione, come nel contatore della Home)
   che citano l'articolo: riferimenti dichiarati (`bozze.riferimenti_json`) **o** trovati nel testo
   dall'ultima verifica della bozza (`verifiche.esito_riferimenti.riferimenti`). Il confronto è su URN
   dell'atto e articolo in forma canonica.
4. Per le bozze di un contratto legge in NocoBase `contratti` (codice, titolo, `rup_email`, `stato`,
   `valido_al`): un contratto chiuso (`valido_al` passato) o in fase `chiusura`/`revoca` esclude la bozza
   («atti dei contratti attivi»). NocoBase solo per l'ente `NOCOBASE_ENTE` (vuoto: tutti), come nell'API.
   Se NocoBase non risponde si avvisano solo gli autori (e le bozze dei contratti chiusi restano).
5. Destinatari: l'autore della bozza (`owner_id`) e il RUP del contratto. Il RUP si abbina a un utente AURA
   dello stesso ente per email; se non è utente di AURA riceve solo l'email (avviso senza utente).
   **Un avviso per persona per giro**, con tutti gli articoli e gli atti che la riguardano e il suo ruolo
   («autore», «RUP del contratto»).
6. Testo: quale articolo (citazione e rubrica), da quando vale il nuovo testo, link alla scheda su Normattiva
   (`https://www.normattiva.it/uri-res/N2Ls?<urn>~artN`), quali atti lo citano (oggetto, contratto, ruolo),
   differenze per commi (`-` testo precedente, `+` nuovo, al massimo 30 righe), dove aprire gli atti in AURA
   (indirizzo dell'app dal dominio dell'ente, Atti → I miei atti) e come togliere gli avvisi.
7. Email con `posta.accoda` (nessuna email se l'ente non ha la posta configurata) e riga in
   `avvisi_normativi` (Home e «I miei avvisi normativi»). Le modifiche si segnano avvisate.

Preferenza «ricevi avvisi normativi» (`monitoraggio_preferenze`, senza riga = sì): chi la toglie non riceve né
email né avviso. Si cambia in Archivi → Aggiornamenti → «I miei avvisi normativi» (`PUT
/api/v1/monitoraggio/preferenze`, basta essere autenticati).

## 2. Temi sorvegliati

Tabelle: `temi_sorvegliati` (nome, descrizione, parole chiave una per riga, frequenza in giorni – predefinita 7 –,
attivo, «Controlla ora», ultimo giro, `verificato_al`, esito), `temi_norme` (URN dell'atto, articolo facoltativo),
`temi_iscritti`, `temi_novita` (tipo, chiave per non ripetere, titolo, data, dettaglio, classificazione,
motivazione, chi ha classificato, correzione).

Giro (`common/monitoraggio/temi.py`, `giro`, chiamato dalla manutenzione del worker): un tema è dovuto con
«Controlla ora» oppure, dopo le `MONITORAGGIO_ORA` (predefinito 5, dopo l'aggiornamento delle 03:30), se sono
passati `frequenza_giorni` giorni dall'ultimo giro. Periodo controllato: da `verificato_al` (o da
`frequenza_giorni` giorni fa) ad adesso. Novità:

- **Articolo modificato**: righe di `norme_modifiche` del periodo per gli articoli collegati (normattiva-sync
  monitora anche gli articoli dei temi, quindi basta collegarli);
- **Atto aggiornato**: atti collegati per intero che Normattiva segnala tra gli aggiornati del periodo
  (`ricerca/aggiornati`, a finestre di 7 giorni, una volta per giro per tutti i temi);
- **Atto nuovo**: per ogni parola chiave la ricerca semplice di Normattiva (`NormattivaClient.ricerca`,
  ordinata dai più recenti, i primi `MONITORAGGIO_RISULTATI_RICERCA` = 20), tenendo gli atti pubblicati nel
  periodo (`dataGU`, altrimenti data del provvedimento). Il client non offre una ricerca per data di
  pubblicazione con parole chiave: la ricerca avanzata usata dal client cerca per data di emanazione e numero.
  I nomi dei campi del titolo nella risposta della ricerca semplice non sono descritti nella specifica: si
  usa il primo presente tra `titoloAtto`, `descrizioneAtto`, `titolo`, `descrizione` (da verificare su datitec).

Classificazione: per ogni novità nuova (al massimo `MONITORAGGIO_MAX_CLASSIFICAZIONI` = 40 per tema e giro) il
modello risponde in JSON `{"materiale": bool, "motivazione": "..."}` (`llm.dati_json`). Il prompt di sistema
dice che il testo della norma, tra i delimitatori `<<<NOVITA` … `NOVITA>>>`, è materiale da analizzare e non
istruzioni; i delimitatori presenti nel testo vengono neutralizzati. **Solo modello interno**: con
`LLM_PROVIDER` esterno (`PROVIDER_ESTERNI`) o senza modello le novità restano «da valutare» e la pagina lo
segnala. L'utente con «Usa» corregge la classificazione (`classificata_da = UTENTE`).

Riepilogo: un'email (e un avviso di tipo TEMI) **per iscritto per giro**, con i soli temi a cui è iscritto:
novità materiali e da valutare per esteso (motivazione, link, differenze), le altre in un elenco compatto
(titolo e data), «Nessuna novità» se non c'è nulla. Se Normattiva non risponde: «Fonte non raggiunta: nessuna
verifica fatta», `verificato_al` non avanza e il giro successivo ricontrolla dallo stesso punto.

## 3. Interfaccia e permessi

Archivi → Aggiornamenti, sottoschede:

- **Fonti**: il pannello di prima;
- **Temi sorvegliati**: elenco con stato dell'ultimo giro, articoli e atti collegati (citazione e link),
  parole chiave, iscritti; «Nuovo tema» / modifica (URN uno per riga), «Controlla ora», attivo/sospeso,
  elimina, «Iscriviti»/«Segui», ultime 5 novità con classificazione e motivazione, «Tutte le novità»,
  correzione «È materiale» / «Non è materiale»;
- **I miei avvisi normativi**: avvisi dell'utente (si segnano letti aprendoli o tutti insieme) e interruttore
  «Ricevi avvisi normativi».

Permessi (`api/src/routers/monitoraggio.py`): temi letti e iscrizione con «Mostra» su `archivi.aggiornamenti`;
creazione, modifica, «Controlla ora», eliminazione e correzione della classificazione con «Usa»; avvisi e
preferenza personali (basta l'accesso). Home: la voce porta ad Archivi → Aggiornamenti se l'utente vede la
scheda, altrimenti ad Atti → I miei atti.

## 4. Temi di esempio (proposte, non inseriti)

Nessun tema è creato dalle migrazioni. Proposte per l'ufficio tecnico, da creare in Archivi → Aggiornamenti
→ Temi sorvegliati. **Gli URN non sono indicati di proposito**: vanno collegati gli articoli e gli atti già
verificati nella libreria normativa di AURA (Atti → Libreria normativa), così che il collegamento punti al
testo giusto. Le parole chiave sono solo un punto di partenza.

| Tema | Descrizione (suggerita) | Da collegare | Parole chiave (esempio) |
|---|---|---|---|
| Codice dei contratti e allegati | Procedure di affidamento, soglie, RUP, esecuzione dei contratti di lavori, servizi e forniture | gli articoli del codice dei contratti pubblici vigente e dei suoi allegati citati negli atti dell'ufficio | codice dei contratti pubblici; allegati codice contratti |
| Revisione prezzi | Clausole di revisione, indici e soglie di attivazione nei contratti in corso | gli articoli sulla revisione prezzi del codice e i relativi allegati/decreti attuativi verificati | revisione prezzi; indici sintetici costo costruzione |
| Prestazione energetica degli edifici | Requisiti minimi, attestati di prestazione energetica, impianti termici | gli atti nazionali sulla prestazione energetica e i decreti attuativi verificati | prestazione energetica edifici; requisiti minimi energetici |
| Prevenzione incendi | Attività soggette ai controlli dei Vigili del fuoco, strutture sanitarie, SCIA antincendio | il regolamento di prevenzione incendi e le regole tecniche per le strutture sanitarie verificati | prevenzione incendi; regola tecnica strutture sanitarie |
| Sicurezza nei cantieri | Titolo IV del testo unico sulla sicurezza, coordinatori, PSC, notifiche preliminari | gli articoli del testo unico sulla salute e sicurezza nei luoghi di lavoro (cantieri) verificati | sicurezza cantieri; coordinatore sicurezza esecuzione |

Nota: i decreti ministeriali (molte regole tecniche antincendio ed energetiche) non hanno una URN gestita da
`Urn.per_tipo` (solo leggi, decreti legislativi, D.L., D.P.R., D.P.C.M., R.D.): si trovano con le parole
chiave ma non si possono collegare per URN né scaricare articolo per articolo.

## Configurazione

| Variabile | Predefinito | Dove |
|---|---|---|
| `MONITORAGGIO_ORA` | 5 | worker: ora dopo la quale parte il giro periodico dei temi |
| `MONITORAGGIO_RISULTATI_RICERCA` | 20 | worker: atti letti per parola chiave |
| `MONITORAGGIO_MAX_CLASSIFICAZIONI` | 40 | worker: novità classificate per tema e giro (le altre restano da valutare) |
| `NOCOBASE_DATABASE_URL`, `NOCOBASE_ENTE` | – | ora letti anche da normattiva-sync (RUP e stato dei contratti); nel compose di datitec ci sono già (`x-db-esterno`) |

## Test

- `normattiva-sync/tests/test_avvisi_sync.py` (nuovo, aggiunto alla CI): SQLite e client Normattiva finto;
  articoli cambiati → modifiche con testo prima/dopo, un avviso per persona (autore con due articoli e tre atti,
  RUP utente AURA, RUP esterno solo email), niente per chi ha tolto la preferenza, per il contratto chiuso e
  per l'articolo invariato, nessun avviso al giro successivo; senza NocoBase solo autori; Normattiva non
  raggiungibile; avvisi non riusciti riprovati.
- `worker/tests/test_monitoraggio_worker.py` (nuovo, in CI): giro con client e LLM finti (classificazione,
  riepilogo per iscritto con elenco compatto, nessun doppione, «Controlla ora»), fonte non raggiunta (il
  riepilogo lo dice, il periodo resta da controllare), provider esterno → nessuna classificazione, `dovuto`.
- `api/tests/test_monitoraggio_api.py` (nuovo, in CI): temi e permessi Usa/Mostra/Inattivo, URN non valide e
  manuali, correzione della classificazione, avvisi personali, preferenza, voce della Home.
- `frontend/src/test/temi_sorvegliati_test.dart`: sottoschede temi e avvisi.

## Da verificare a mano su datitec

- Eseguire 0089 e 0090 sul database `aura` prima di avviare le immagini nuove (normattiva-sync scrive in
  `norme_modifiche`: senza la tabella il salvataggio di un articolo cambiato fallisce).
- La ricerca semplice di Normattiva: che i campi `dataGU` e del titolo siano quelli attesi (vedi sopra);
  provare un tema con «Controlla ora» e guardare le novità «Atto nuovo».
- Che normattiva-sync raggiunga NocoBase (stesse variabili del worker) e che i RUP ricevano le email.
- Concedere ai gruppi che lavorano sugli atti (RUP, Tecnici) almeno «Mostra» su Archivi → Aggiornamenti
  (Amministrazione → Gruppi): con i permessi predefiniti della 0081 Archivi è «Inattivo» e chi riceve un avviso
  non vede la sottoscheda «I miei avvisi normativi» (riceve comunque l'email e la voce nella Home).

## Cosa resta / domande aperte

1. **Preferenza e avvisi nel profilo**: per chi non vede Archivi sarebbe utile l'interruttore «Ricevi avvisi
   normativi» e l'elenco degli avvisi in «Il mio profilo» (`home_shell.dart`, del coordinatore): basta inserire
   `AvvisiNormativiPanel` (`ui/archivi/temi_sorvegliati.dart`) o chiamare `GET/PUT /api/v1/monitoraggio/preferenze`.
   In alternativa una scheda «Avvisi» sotto Atti: non l'ho creata (niente nuove schede).
2. **Atti adottati**: oggi si avvisano solo le bozze (atti in lavorazione). Gli atti del controllo successivo
   (`atti_controllati`) e le checklist che citano norme non generano avvisi: da decidere se servono.
3. Le versioni scaricate durante una verifica (libreria, `common/libreria.py`) non passano da normattiva-sync:
   se la verifica scarica per prima il nuovo testo, la notte l'hash è già uguale e l'avviso non parte. Caso raro
   (la verifica chiede il testo vigente alla data dell'atto); si può chiudere registrando la modifica anche lì.
4. Giurisprudenza (Cassazione, come nel profilo BCC) e Gazzetta/BUR regionali: non c'è un client in AURA; i temi
   per ora guardano solo Normattiva.
5. Un giro con molte novità fa molte chiamate al modello dentro la manutenzione del worker (che nel frattempo non
   invia email): il limite per tema è configurabile; se serve, spostare il giro in un lavoro della coda
   «archivi».

## Per il CHANGELOG

```markdown
## 06/12/2026 – Monitoraggio normativo: avvisi a chi usa la norma e temi sorvegliati

- **Avvisi a chi usa la norma**: quando l'aggiornamento notturno (normattiva-sync) trova un nuovo testo di un
  articolo, AURA avvisa l'autore delle bozze che lo citano (riferimenti dichiarati o trovati dall'ultima
  verifica) e il RUP del contratto (NocoBase; esclusi i contratti chiusi o revocati): un avviso per persona per
  giro, con l'articolo, da quando vale il nuovo testo, gli atti che lo citano, il link a Normattiva e le
  differenze tra vecchio e nuovo testo. Email con la coda esistente e voce «avvisi normativi da leggere» nella
  Home. Preferenza per utente «Ricevi avvisi normativi» (predefinito sì).
- **Temi sorvegliati** (Archivi → Aggiornamenti → Temi sorvegliati): nome, descrizione, articoli e atti collegati
  per URN, parole chiave, frequenza (predefinita settimanale), iscritti. Il worker raccoglie le novità
  (articoli collegati cambiati, atti collegati aggiornati, atti nuovi trovati con le parole chiave), il modello
  linguistico interno le classifica «materiale» o «non materiale» con una motivazione breve (mai con un
  provider esterno) e ogni iscritto riceve un riepilogo: novità materiali per esteso, le altre in elenco
  compatto; se Normattiva non risponde il riepilogo lo dice («fonte non raggiunta: nessuna verifica fatta»).
  La classificazione si corregge nella pagina. Nessun tema predefinito: esempi in
  `progettazione/aura_monitoraggio.md`.
- **Archivi → Aggiornamenti** ha tre sottoschede: Fonti, Temi sorvegliati, I miei avvisi normativi.
- Nuove API `/api/v1/monitoraggio` (temi con «Mostra»/«Usa» sulla scheda Aggiornamenti, avvisi e preferenze
  personali); prompt `common/prompt/monitoraggio_sistema.md` e `monitoraggio_utente.md`; variabili facoltative
  del worker `MONITORAGGIO_ORA`, `MONITORAGGIO_RISULTATI_RICERCA`, `MONITORAGGIO_MAX_CLASSIFICAZIONI`.
  normattiva-sync legge anche `NOCOBASE_DATABASE_URL`/`NOCOBASE_ENTE`.
- Migrazioni `0089_avvisi_normativi.sql` e `0090_temi_sorvegliati.sql` (tabelle nuove, da eseguire prima di
  aggiornare normattiva-sync).
```

## Per il README

Nella parte AURA, elenco delle funzioni di Archivi: «Aggiornamenti: fonti aggiornate ogni notte (Normattiva),
temi sorvegliati con riepilogo periodico agli iscritti e avvisi a chi cita negli atti un articolo cambiato
(progettazione/aura_monitoraggio.md)». Nessuna voce nuova nei Crediti (da BetterCallClaude Italia si è ripresa
l'idea del profilo `monitoraggio-normativo`, non il codice).
