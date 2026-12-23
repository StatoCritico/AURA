# Sito di documentazione di AURA — aura.statocritico.it

Specifica condivisa da tutti gli agenti. Lingua del sito: **italiano**. Destinazione: cartella `sito/` del
repository `StatoCritico/AURA` (ramo `v1`), pubblicata con Cloudflare Pages come Pseudomania
(riferimento completo in `/home/claude/rif/pseudomania/site/`, da riusare: generatore `_build/genera.py`,
`_build/pubblica.sh`, `_headers`, link checker, carosello, menu ad albero).

## Regole di contenuto (vincolanti)
- AURA = **«Azienda USL Risorse e Automazione»**. Il sito presenta la **versione generale e open source**
  (AGPL, riuso per qualsiasi azienda sanitaria/ente), **non** la versione del primo ente che la usa: nessun
  riferimento a quell'ente, ai suoi server (datitec), alle sue sedi, persone, contratti o codici
  reali. Si parla di «l'ente», «l'azienda sanitaria», «il tuo ente».
- **Dati degli screenshot tutti fittizi** (ente «Azienda USL di Esempio», persone, imprese, CF, sedi, contratti
  inventati ma plausibili). Nessun dato personale reale, nessun segreto, nessun URL interno.
- Codice da documentare = codice in `/home/claude/aura` (v1 + patch visure SISTER) **più le funzioni già
  consegnate ma non ancora pubblicate** (considerarle fatte), descritte nei documenti del progetto «AURA»
  (strumento `Projects`, `project_read` di `claude/AURA_stato_1712.md`, `claude/AURA_specialistica.md`,
  `claude/AURA_visure_sister.md`, `claude/AURA_mikeoss.md`, `claude/AURA_superfici_sedi.md`,
  `claude/AURA_fasi_v05.md`, `claude/AURA_proposte_contratti.md`, `claude/AURA_cig.md`,
  `claude/AURA_active_directory.md`, `claude/AURA_modelli_dichiarazioni.md`): in particolare **Ordini di
  lavoro (OdL)** che sostituiscono gli interventi, **Assistenti al RUP** (Contratti → Assistenti), argomento
  **Sanità** dell'assistente specialistico, **server MCP SISEPS** (posti letto e degenze da ReportER, in Archivi →
  Server MCP), **fonti dello specialistico**, **visure SISTER con SPID/CIE**. Se un documento del progetto non è
  leggibile, usa `CHANGELOG.md`, `progettazione/`, `deploy/datitec/aggiornamenti/` e `README.md`.
- Non inventare funzioni: ogni voce deve corrispondere a codice o a documenti del progetto. Le funzioni
  «in arrivo» (es. Rendicontazioni) si segnano come tali.
- Tono: chiaro, operativo, frasi brevi, nessun gergo interno (niente nomi di agenti, rami, patch, migrazioni).

## Aspetto (uguale ad AURA)
- Material 3 da `ColorScheme.fromSeed(Color(0xFF1F4E79))` (`frontend/src/lib/main.dart`): calcolare la
  palette tonale M3 reale (es. con `pip install material-color-utilities` o porting dell'algoritmo) e metterla
  in variabili CSS. Colori stato dei pulsanti da `ui/colori_voci.dart` (usa #35618E, mostra #0B7A35,
  non configurata #A85200, inattivo #757575). Font **Roboto** (i TTF sono in `frontend/src/assets/fonts`,
  licenza Apache: copiarli in `sito/assets/fonts/`, nessuna risorsa esterna). Solo tema chiaro, come l'app.
- Interfaccia del sito che richiama AURA: barra superiore blu primario, menu laterale sinistro con icone
  Material (SVG in linea, nessun font di icone esterno) come la colonna di AURA, barre di schede
  orizzontali come `BarraSchede`. WCAG 2.1 AA, navigabile da tastiera, responsive (360–1440 px).
- Nessuna risorsa esterna, nessun tracciamento; CSP restrittiva come Pseudomania (no script/stili in linea).

## Architettura delle pagine (navigazione superiore, come la barra di EuGEnio)
`Presentazione · Avvio rapido · Assistente AI · Manuale · AURA per… · Guida · Formazione · Per gli LLM · Installazione · Link · Contatti` (+ `Novità`
nel piè di pagina, generata da `CHANGELOG.md`; + `Licenza` nel piè di pagina).

1. **`index.html` — Presentazione (landing/home)**: hero breve (cos'è AURA, open source, per chi) con
   pulsanti «Inizia dal manuale» e «Installa»; poi **un carosello per voce**, in quest'ordine:
   Assistente (Atti → Assistente), Mappa (Patrimonio → Mappa), Patrimonio, Contratti, Atti, Manutenzione,
   Energia, Archivi, Trasparenza, AURA-Home (escluse Amministrazione e Strumenti). Ogni carosello: 3–6
   diapositive (screenshot + titolo + 1–2 frasi); **l'ultima diapositiva porta alla pagina della Guida** della
   voce (`guida/<voce>.html`). Sotto: riquadro «AURA per il tuo ruolo» (link a per/) e «Open source».
1bis. **`avvio-rapido.html` — Avvio rapido** (voce della barra superiore subito dopo Presentazione): una
   sequenza di caroselli, ogni diapositiva con rimando «Approfondisci» alla pagina dettagliata:
   (a) Prerequisiti hardware e software (CPU/RAM/disco, sistema operativo, Docker e Docker Compose, rete e
   domini in uscita, browser, eventuale GPU per IA interna) → Installazione / AURA per i servizi IT;
   (b) Installare (scaricare, `.env`, `docker compose up`, verifica `/api/v1/ready`) → Installazione;
   (c) Configurare per sommi capi (primo accesso, profilo dell'ente, utenti e gruppi, permessi Usa/Mostra)
   → Guida/Amministrazione; (d) Attivare l'Assistente (collegamento all'IA interna o esterna, argomenti,
   permesso al gruppo) → Assistente AI; (e) Attivare la Mappa (comuni/ambiti, sedi, cartografia catastale,
   permesso) → Guida/Patrimonio; (f) Generare il primo atto (modello, Crea atto, segnaposto, scarica) →
   Manuale/atto da modello; (g) carosello finale **«E ora…»** con rimandi alle parti più complesse:
   Contratti e OdL, Visure e catasto, Trasparenza, Archivi e server MCP, Manutenzione ed energia, ruoli.
2. **`manuale/`** — Manuale utente per flussi di lavoro. `manuale/index.html` con menu dei 5 flussi (schede
   con icona e descrizione) e una pagina per flusso, ciascuna con **un carosello passo-passo** (screenshot
   ritagliati sul punto dell'operazione, con evidenziazione del controllo da usare) seguito dal testo dei
   passi numerati e dai rimandi alla Guida:
   1. Creare e gestire un contratto (dati, codice, RUP e assistenti, ruoli, OdL, fasi e cartelle, storico);
   2. Fare una ricerca con l'assistente (chat, argomenti/specialistico, citazioni verificate, documenti caricati,
      cronologia, feedback);
   3. Gestire il patrimonio di sedi (mappa, sedi, padiglioni, identifica particelle, catasto, superfici);
   4. Redigere un atto da modello (dal contratto a Crea atto, modello, segnaposto, checklist, versioni, controllo);
   5. Visure e catasto (accesso SISTER con SPID/CIE, scarica aggiornate/storiche, allinea dati).
3. **`per/`** — «AURA per…»: indice con 6 ruoli e una pagina per ruolo, ciascuna con caroselli dedicati
   **ordinati secondo il lavoro del ruolo** (non secondo i menu): **RUP**, **Patrimonio**, **Personale
   amministrativo** (fasi 00-29, 44 Ordini, 45 Fatture, atti, RUP), **Manutenzione ed energia**, **Dirigente e
   direzione**, **Ente: trasparenza e anticorruzione** (Verifiche ANAC, art. 35, Performance, pagine pubbliche,
   accessibilità), **Servizi IT** (controlli di sicurezza effettuati: secondo fattore per gli amministratori,
   controllo dei segreti/gitleaks, istruzioni ostili, approvazione delle scritture MCP, Registro IA,
   riservatezza, audit, intestazioni e CSP, dipendenze; integrazione con **Keycloak e Active Directory**
   (`claude/AURA_active_directory.md`, `deploy/`); collegamento con la **rete locale, i server dell'ente e il sito
   dell'ente** (proxy e domini in uscita da consentire, porte, certificati, condivisioni/cartelle CONTRATTI,
   posta in uscita, pagine pubbliche di trasparenza pubblicate sul sito dell'ente, webhook, server MCP,
   Stato dei servizi, copie di sicurezza)). Quindi 7 ruoli. Ogni diapositiva rimanda alla Guida o al Manuale.
4. **`guida/`** — Guida di riferimento completa. Struttura **come il menu di EuGEnio**: un pannello «Menu»
   con le voci principali come titoli in grassetto e sotto l'elenco puntato delle schede; a sinistra (desktop)
   o a cassetto (mobile) lo stesso menu ad albero. `guida/index.html` = il pannello completo; una pagina per
   voce principale (`home, patrimonio, contratti, atti, manutenzione, energia, archivi, trasparenza,
   strumenti, amministrazione`), con **un'ancora per ogni scheda e sotto-scheda** (`#mappa`, `#visure`, ...):
   cosa fa, chi la vede (permessi Usa/Mostra, gruppi), comandi principali, campi, note, screenshot. Elenco
   voci/schede canonico in `frontend/src/lib/stato/voci_menu.dart`, sotto-schede nelle pagine `ui/*`,
   descrizioni in `ui/guida.dart` (suggerimenti e guide delle sezioni). Dati in `_build/dati/menu.json`.
5. **`assistente-ai.html`** — come funziona l'assistente alla redazione degli atti e alla ricerca: chat,
   argomenti e assistente specialistico sulle norme vigenti, citazioni verificate, ricerca nei documenti,
   istruzioni ostili, approvazione delle scritture MCP, Registro IA, riservatezza; **collegamento a IA interna
   (modelli locali, es. via gateway/Ollama/vLLM, RAG) ed esterna (fornitori cloud)**, con la configurazione
   (`.env.example`, Amministrazione → Configurazione → Collegamento al RAG, server MCP). Collegare Pseudomania come gateway di
   pseudonimizzazione verso IA esterne se il codice/documenti lo prevedono, altrimenti come progetto affine.
6. **`installazione.html`** — scaricare (GitHub, release), requisiti, installazione con Docker Compose
   (`manuale/installazione_docker.md`, `docker-compose.yml`, `deploy/`), configurazione (`.env.example` voce
   per voce a gruppi, senza valori segreti), primo accesso e secondo fattore, Keycloak/Active Directory,
   profili opzionali (worker, mcp, normattiva-sync, visure-sister), aggiornamenti e migrazioni, verifica
   (`/api/v1/ready`), copie di sicurezza. Passi numerati con blocchi di comando copiabili.
7. **`link.html`** — piattaforme usate, **raggruppate per tema**, ogni voce = nome con link + breve
   descrizione. Almeno: VisuraAPI, MikeOSS, Atti-PA, Zornade, ISTAT (codici comuni/Belfiore), ANNCSU,
   Agenzia delle Entrate (SISTER, catasto, WMS/WFS cartografia catastale), Normattiva, ANAC (schemi,
   BDNCP), ReportER / SISEPS Emilia-Romagna, Developers Italia / publiccode, Keycloak, Bitrix24, NocoBase
   (storico), EuGEnio (https://eugenio.statocritico.it) e Pseudomania (https://pseudomania.statocritico.it),
   più tutte le altre trovate nel codice (`grep` di URL in api/common/worker/visure-sister/mcp-*,
   `.env.example`, README, progettazione). **Ogni URL verificato** (WebFetch/WebSearch); dati in
   `_build/dati/link.json`.
8. **`contatti.html`** — modulo come https://eugenio.statocritico.it/contatti.html (nome, e-mail di risposta,
   ente e ruolo facoltativi, tipo: Richiesta/Proposta/Errore/Altro, oggetto, descrizione) che apre il
   programma di posta con il messaggio precompilato (`mailto:`), con ripiego «copia il testo»; indirizzo
   `aura@statocritico.it` (alias da creare, costante unica nel generatore, offuscata nell'HTML come EuGEnio), diritti sui
   dati `privacy@statocritico.it`; link al repository GitHub.
8bis. **`formazione.html` — Formazione** (voce della barra superiore, dopo Assistente AI; FASE FINALE, dopo
   che Guida, Manuale e ruoli sono completi): pagina da cui si scaricano **deck di slide in PDF** (16:9,
   stesso aspetto del sito: palette, Roboto, screenshot), in due gruppi:
   (a) **Guide di riferimento** (sulle funzioni): un deck per ciascuna voce del menu (Patrimonio, Contratti,
   Atti e Assistente, Manutenzione ed energia, Archivi, Trasparenza, Strumenti, Amministrazione, AURA-Home),
   generato da `menu.json` + pagine della Guida + screenshot;
   (b) **Guide all'uso** (sui processi): un deck per ciascun flusso del Manuale, per l'Avvio rapido e per
   ciascun ruolo di «AURA per…», generati dai caroselli.
   Generatore `sito/_build/genera_deck.py` (HTML di stampa 1280×720 → PDF con Chrome/Playwright, pagine
   numerate, copertina, indice, slide finale con link al sito), output `sito/formazione/*.pdf`; ogni deck
   nella pagina con titolo, descrizione, numero di slide, dimensione, anteprima della copertina. I deck si
   rigenerano con lo stesso comando quando cambiano i contenuti.
8ter. **`per-gli-llm.html` — Per gli LLM** (voce della barra superiore dopo Formazione): spiega e fa scaricare
   `AURA_PER_AGENTI.md` (file Markdown che insegna a un LLM cosa fa AURA, modello: il file per gli agenti di
   EuGEnio) e `llms.txt`, entrambi generati da `_build/genera_agenti.py` (chiamato da `genera.py`).
9. `novita.html` (dal CHANGELOG, voci riscritte in linguaggio utente, senza dettagli interni), `licenza.html`,
   `404.html`, `privacy.html` (nessun cookie, log del servizio di hosting).

## Componenti comuni
- **Carosello** accessibile (pulsanti precedente/successivo, punti, tastiera, `aria-roledescription`,
  nessuna rotazione automatica, funziona senza JS come elenco), riusato da tutte le pagine.
- **Screenshot**: `<figure>` con `<img loading="lazy" width height alt>` + didascalia; PNG o WebP
  ottimizzati in `sito/assets/img/<pagina>/<id>.webp`, larghezza 1280 (ritagli più piccoli ammessi), con
  versione 2× facoltativa. Clic per ingrandire (dialog accessibile).
- Ricerca nel sito: indice JSON generato + piccolo script (facoltativo ma utile nella Guida).

## Mockup e screenshot
- `sito/_build/mockup/`: replica HTML/CSS/JS **statica** di AURA (stesso shell: colonna sinistra delle voci,
  intestazione con ente e utente, barre di schede, tabelle, schede, mappa con tessere disegnate localmente
  — nessuna tessera esterna: mappa finta in SVG/canvas credibile —, chat dell'assistente, editor degli atti,
  dialoghi). Navigabile via hash: `mockup/index.html#<voce>/<scheda>/<sottoscheda>?stato=<nome>`.
  Dati fittizi in `mockup/dati.js`. Deve riprodurre fedelmente le etichette reali del codice Flutter.
- `sito/_build/scene/*.json`: elenco delle scene (id, url hash, viewport, azioni: click/type/hover,
  evidenzia: selettore da cerchiare, ritaglio). `sito/_build/screenshot.py` (Playwright, Chrome
  `/usr/bin/google-chrome`) le fotografa tutte in `sito/assets/img/`. Ogni agente di contenuti aggiunge le
  proprie scene in un proprio file `scene/<area>.json` e lancia lo script solo sulle sue scene.

## Generatore e pubblicazione
- `sito/_build/genera.py` (solo libreria standard): legge `_build/pagine/**`, `_build/dati/*.json`,
  `_build/scene/*.json`, scrive le pagine HTML in `sito/`, verifica link e ancore interne e immagini
  esistenti (errore se manca qualcosa). Intestazione, menu, piè di pagina scritti dal generatore.
  Parametro `?v=AAAAMMGG` sugli asset per la cache.
- `sito/_build/pubblica.sh`: copia in `dist/` solo i file pubblicabili (Cloudflare Pages: root del repo,
  build command `sh sito/_build/pubblica.sh`, output `dist`). `sito/_headers` con CSP.
- `sito/PUBBLICAZIONE.md`: procedura; i passi umani ridotti al minimo (creazione progetto Pages e dominio
  personalizzato `aura.statocritico.it` una sola volta; poi solo `git push`).
- `sito/AGGIORNARE_IL_SITO.md`: regola «ogni modifica di AURA aggiorna anche il sito», con la tabella
  «se cambi X → aggiorna Y» (menu → menu.json + guida; nuova funzione → guida + manuale/ruoli + novità;
  `.env.example` → installazione; URL esterni → link.json; interfaccia → scene e screenshot) e il comando
  unico `python3 sito/_build/genera.py && python3 sito/_build/screenshot.py --cambiate`.
